# SPDX-License-Identifier: GPL-3.0-or-later
"""Surfcore release in one command: the release steps of CLAUDE.md, stopping at the first failure.

    python dev/release.py                      all stages, no push (shows what would be committed)
    python dev/release.py --push -m "v0.137.0: ..."   all stages and push to GitHub
    python dev/release.py --bump minor ...     raise the manifest version first (minor / patch)
    python dev/release.py --only smoke         one stage (repeatable: --only build --only deploy)
    python dev/release.py --from package       from a stage onwards
    python dev/release.py --skip security      leave a stage out (repeatable)
    python dev/release.py --live-smoke         smoke tests in the running Blender instead of a window of their own

    python dev/release.py --smoke-parts 3      in how many Blenders each smoke test (metres, millimetres) is split
    python dev/release.py --smoke-at-once 3    no more than so many of them at a time (the others wait)

Stages: check, build, security, deploy, smoke, package, drive, board, github.
On GitHub a published release replaces the ones before it (user decision 2026-12-22): github takes their packages out of releases/.
The packages in the project folder and the Drive folder are all kept.
Afterwards the status board's card data (dev/board_rows.json) still has to be uploaded to the Data
artifact (CLAUDE.md step 9); the script prints that reminder.

Machine-specific settings live in dev/release_local.json (never published), all optional:
    {"drive": "<folder for package copies>", "clone": "<git clone of the surfcore branch>",
     "private": ["<extra strings that must never be published>"], "blender": "5.3"}
The Windows user name, the home folder, the computer name, the Drive folder and git's user.email are
always treated as private: the github stage refuses to commit a file containing any of them, and the
package stage refuses a zip whose files contain the user name or the home folder.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADDON = ROOT / "blender_addon" / "surfcore_surfacing"
MANIFEST = ADDON / "blender_manifest.toml"
CATALOGUE = ROOT / "docs" / "alias-tool-catalogue.md"
MODULE = "bl_ext.user_default.surfcore_surfacing"
REPO_URL = "https://github.com/JBABIRD/BlenderNURBS.git"
BRANCH = "surfcore"
STAGES = ["check", "build", "security", "deploy", "smoke", "package", "drive", "board", "github"]

# What goes to GitHub: local files matching these patterns (relative to ROOT). Anything else
# (CLAUDE.md, alias_ref/, .blend, logs, local build scripts, dev/*.json, dev/*.md) stays local.
PUBLISH = [
    "README.md", "SECURITY.md", "CONTRIBUTING.md", "LICENSE", "build_release.cmd", ".github/workflows/*.yml", ".github/ISSUE_TEMPLATE/*.md",
    "blender_addon/surfcore_surfacing/*.py", "blender_addon/surfcore_surfacing/blender_manifest.toml",
    "blender_addon/surfcore_surfacing/icons/*.png",
    "blender_addon/surfcore_exchange/*.py", "blender_addon/surfcore_exchange/blender_manifest.toml", "blender_addon/surfcore_exchange/README.md",
    "surfcore/Cargo.toml", "surfcore/Cargo.lock", "surfcore/README.md", "surfcore/src/*.rs", "surfcore/src/*/*.rs", "surfcore/examples/*.rs",
    "surfcore/tests/*.rs", "surfcore/tests/data_*", "surfcore/tools/*.py",
    "surfcore-py/Cargo.toml", "surfcore-py/Cargo.lock", "surfcore-py/build.rs", "surfcore-py/src/*.rs",
    "surfcore-wire/*.cpp", "surfcore-wire/*.cmd", "surfcore-wire/README.md", "surfcore-wire/addon/*.py",
    "dev/*.py", "dev/uitools/*.py",
    "docs/*.md", "docs/status/*.svg",
    "alias_check/*.md", "alias_check/*.igs", "alias_check/*/*",
    # (recordings the tests without Blender read: dev/run_plain_tests.py runs from the published files)
    "alias_check/combine_2027.json", "alias_check/fit_curve_*2027.json", "alias_check/project_curve_fit_*2027.json", "alias_check/surface_from_subdiv_2027.json",
    "alias_check/sketch_*2027.json",
    "alias_check/align_curved_2027.json",            # (read by surfcore/tests/align_alias.rs)
]
NEVER = {"dev/board_rows.json", "dev/release_local.json"}
# Of alias_check's subfolders only readable test data: an Alias scene saved there (packed, so find_private cannot look
# into it) was published with v0.424.0 by mistake.
SUBFOLDER_TYPES = (".igs", ".iges", ".stp", ".step", ".md", ".json", ".csv", ".txt")


# ---------------------------------------------------------------- helpers
class Failed(Exception):
    pass


def say(msg):
    print(msg, flush=True)


def run(cmd, cwd=None, env=None, log=None):
    """Run a command; stream its output (and append it to log); fail on a non-zero exit."""
    say(f"  $ {' '.join(str(c) for c in cmd)}")
    p = subprocess.Popen([str(c) for c in cmd], cwd=cwd, env=env, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    out = []
    for line in p.stdout:
        out.append(line)
        sys.stdout.write("    " + line)
    p.wait()
    text = "".join(out)
    if log is not None:
        with open(log, "a", encoding="utf-8") as f:
            f.write(f"$ {' '.join(str(c) for c in cmd)}\n{text}\n")
    if p.returncode != 0:
        raise Failed(f"{Path(str(cmd[0])).name} exited with {p.returncode}")
    return text


def git(*args, cwd, check=True):
    p = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    if check and p.returncode != 0:
        raise Failed(f"git {' '.join(args)}: {p.stderr.strip()}")
    return p.stdout


def tool(name):
    """A cargo-installed tool, from PATH or ~/.cargo/bin."""
    found = shutil.which(name)
    if found:
        return found
    p = Path.home() / ".cargo" / "bin" / (name + ".exe")
    if p.exists():
        return str(p)
    raise Failed(f"{name} not found")


def read_version():
    m = re.search(r'^version\s*=\s*"([^"]+)"', MANIFEST.read_text(encoding="utf-8"), re.M)
    if not m:
        raise Failed("no version in blender_manifest.toml")
    return m.group(1)


NATIVE = {"windows-x64": "surfcore_py.pyd", "macos-arm64": "surfcore_py.abi3.so"}      # one package for each system


# Surfcore Exchange (import / export only): its own folder and these modules of Surfcore Surfacing
EXCHANGE = ROOT / "blender_addon" / "surfcore_exchange"
SHARED = ["blender_nurbs", "breptopo", "cadshare", "coreload", "grouping", "icons", "iges_info", "iges_write", "layertree", "nametable", "shaderassets", "shaderdrop",
          "shaderlib", "shadernodes", "stepfile", "switches", "system", "trimshow", "units", "variants", "viewmath"]
# Alias .wire import / export: kept in the sources, not part of the add-ons (user decision 2026-12-18; surfcore-wire/README.md)
WIRE = ROOT / "surfcore-wire" / "addon"
WIRE_FILES = {"surfcore_surfacing": ["wirefile.py", "wireio.py", "surfcore_wire.exe"],
              "surfcore_exchange": ["wirefile.py", "exchange_wireio.py", "surfcore_wire.exe"]}
EDITIONS = ("surfcore_surfacing", "surfcore_exchange")


def zip_name(version, system="windows-x64", edition="surfcore_surfacing"):
    return f"{edition}-{version}-{system}.zip"


BESIDE = ("", ".sha256", ".cdx.json")          # what lies in releases/ for each package: itself, its checksum, the list of its parts (dev/sbom.py)


def all_packages(version):
    return [zip_name(version, system, edition) for edition in EDITIONS for system in NATIVE]


def load_local():
    p = ROOT / "dev" / "release_local.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def private_strings(local):
    out = set(local.get("private", []))
    for v in (os.environ.get("USERNAME"), os.environ.get("COMPUTERNAME"), local.get("drive")):
        if v and len(v) >= 3:
            out.add(v)
    home = str(Path.home())
    out |= {home, home.replace("\\", "/")}
    try:
        mail = subprocess.run(["git", "config", "user.email"], capture_output=True, text=True).stdout.strip()
        if mail:
            out.add(mail)
    except OSError:
        pass
    return sorted(out, key=len, reverse=True)


def find_private(data, strings):
    """The private strings found in bytes (case-insensitive; UTF-8 and UTF-16-LE, as in a .dll)."""
    low = data.lower()
    hits = []
    for s in strings:
        for enc in ("utf-8", "utf-16-le"):
            if s.lower().encode(enc) in low:
                hits.append(s)
                break
    return hits


# ---------------------------------------------------------------- Blender over the MCP socket
def blender(code, timeout=1800):
    """Run Python in the live Blender (Blender MCP add-on, 127.0.0.1:9876); return what it printed."""
    try:
        s = socket.create_connection(("127.0.0.1", 9876), timeout=10)
    except OSError as e:
        raise Failed(f"Blender MCP socket not reachable ({e}): start Blender and the MCP server")
    with s:
        s.settimeout(timeout)
        s.sendall(json.dumps({"type": "execute_code", "params": {"code": code}}).encode("utf-8"))
        buf = b""
        while True:
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
            try:
                reply = json.loads(buf.decode("utf-8"))
                break
            except (ValueError, UnicodeDecodeError):
                continue
        else:
            raise Failed("Blender closed the connection without a reply")
    if reply.get("status") != "success":
        msg = reply.get("message", "")
        try:
            msg = json.loads(msg).get("traceback", msg)
        except (ValueError, AttributeError):
            pass
        raise Failed("error in Blender:\n" + str(msg))
    return reply["result"].get("result", "")


SCENE_INFO = """
import bpy
print(bpy.context.scene.name, "|", bpy.context.scene.unit_settings.scale_length)
"""

RELOAD = """
import bpy, sys
M = %r
busy = sorted({op.bl_idname for w in bpy.context.window_manager.windows
               for op in getattr(w, "modal_operators", []) if "surfcore" in op.bl_idname.lower()})
if busy:
    print("BUSY", busy)
else:
    bpy.ops.preferences.addon_disable(module=M)
    for k in [k for k in sys.modules if k == M or k.startswith(M + ".")]:
        del sys.modules[k]
    bpy.ops.preferences.addon_enable(module=M)
    print("ENABLED" if M in bpy.context.preferences.addons else "NOT ENABLED")
""" % MODULE


# Which Blender answers at the MCP port ("5.2")
WHICH = """
import bpy
print("%d.%d" % bpy.app.version[:2])
"""


# Run in the background by a version of Blender that is not open: the add-on switched on in the user's settings (saved only when it was off)
SWITCH_ON = """
import bpy, sys, traceback
M = %r
try:
    prefs = bpy.context.preferences
    if M not in prefs.addons:
        bpy.ops.preferences.addon_enable(module=M)
        bpy.ops.wm.save_userpref()
    m = sys.modules.get(M)
    print("SWITCHED ON" if M in prefs.addons and m and m.sc else "NOT ENABLED")
except Exception:
    traceback.print_exc()
""" % MODULE


# Run by a Blender of its own (own window, settings and copy of the add-on): the user's Blender stays free, and a
# closed connection cannot lose the results.
WINDOW_RUNNER = """
import bpy, addon_utils, contextlib, io, traceback
addon_utils.enable(%(module)r, default_set=True)
def go():
    buf = io.StringIO()
    try:
        for o in [o for o in bpy.data.objects if o.name == "Cube"]:
            bpy.data.objects.remove(o)
        with bpy.context.temp_override(window=bpy.context.window_manager.windows[0]), contextlib.redirect_stdout(buf):
            exec(compile(open(%(path)r, encoding="utf-8").read(), %(script)r, "exec"), {"__name__": "__smoke__", "SMOKE_ONLY": %(only)r})
    except BaseException:
        buf.write(traceback.format_exc())
    with open(%(out)r, "w", encoding="utf-8") as f:
        f.write(buf.getvalue())
    bpy.ops.wm.quit_blender()
bpy.app.timers.register(go, first_interval=4.0)
"""


def blender_exe(local):
    ver = local.get("blender", "5.3")
    exe = Path(local.get("blender_exe") or Path(os.environ.get("ProgramFiles", "C:/Program Files"))
               / "Blender Foundation" / f"Blender {ver}" / "blender.exe")
    if not exe.is_file():
        raise Failed(f"Blender not found: {exe} (set blender_exe in dev/release_local.json, or use --live-smoke)")
    return exe


def smoke_in_window(script, local, timeout=5400, edition="surfcore_surfacing", wire=False, own_temp=False, only=()):
    """Run a smoke test in a new Blender window with one of the add-ons (wire: with the .wire files in it;
    own_temp: a temp folder of its own, for runs side by side; only: the names of the checks to run); return what it printed."""
    exe = blender_exe(local)
    with tempfile.TemporaryDirectory(prefix="surfcore_smoke_", ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        parked = {n: WIRE / n for n in WIRE_FILES[edition]} if wire else {}
        for name, f in {**package_files(edition), **parked}.items():
            target = tmp / "ext" / "user_default" / edition / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, target)
        (tmp / "cfg").mkdir()
        out, runner = tmp / "out.txt", tmp / "runner.py"
        runner.write_text(WINDOW_RUNNER % {"module": MODULE.replace("surfcore_surfacing", edition), "path": (ROOT / "dev" / script).as_posix(),
                                           "script": script, "out": out.as_posix(), "only": list(only)}, encoding="utf-8")
        env = dict(os.environ, SURFCORE_ROOT=str(ROOT), SC_TREE=str(ROOT), BLENDER_USER_CONFIG=str(tmp / "cfg"), BLENDER_USER_EXTENSIONS=str(tmp / "ext"))
        if own_temp:
            (tmp / "t").mkdir()
            env.update(TEMP=str(tmp / "t"), TMP=str(tmp / "t"))
        with open(tmp / "blender.log", "wb") as log:
            try:
                code = subprocess.run([str(exe), "--no-window-focus", "--window-geometry", "100", "100", "1700", "1100",
                                       "--python", str(runner)], env=env, stdout=log, stderr=log,
                                      timeout=timeout).returncode
            except subprocess.TimeoutExpired:
                keep_log(tmp, own_temp)
                raise Failed(f"{script}: not finished after {timeout} s (progress: surfcore_smoke.log in the temp folder)")
        keep_log(tmp, own_temp)
        if not out.exists():
            say((tmp / "blender.log").read_text(encoding="utf-8", errors="replace")[-2000:])
            raise Failed(f"{script}: Blender ended without a result (exit code {code}; progress: surfcore_smoke.log "
                         "in the temp folder)")
        return out.read_text(encoding="utf-8")


SMOKE_LOG = Path(tempfile.gettempdir()) / "surfcore_smoke.log"
SMOKE_TIMES = ROOT / "dev" / "smoke_times.json"       # {check: seconds} of the last run (local), to split the next one evenly
_log_lock = threading.Lock()


def keep_log(tmp, own_temp):
    """The progress of a run with a temp folder of its own, added to the log in the usual place."""
    log = tmp / "t" / SMOKE_LOG.name
    if own_temp and log.exists():
        with _log_lock, open(SMOKE_LOG, "a", encoding="utf-8") as f:
            f.write(log.read_text(encoding="utf-8", errors="replace"))


def smoke_names():
    """The checks of dev/smoke_test.py in their order."""
    text = (ROOT / "dev" / "smoke_test.py").read_text(encoding="utf-8")
    found = re.findall(r'\("([^"]+)", (t_\w+)\)', text)          # (also several on one line: until v0.468.0 only the first of a line ran)
    names, left = [n for n, _f in found], set(re.findall(r"^def (t_\w+)\(", text, re.M)) - {f for _n, f in found}
    if left:
        raise Failed(f"checks in dev/smoke_test.py that are not in its list: {', '.join(sorted(left))}")
    if len(names) < 600 or len(set(names)) != len(names):
        raise Failed(f"the list of checks in dev/smoke_test.py was not read ({len(names)} names, {len(set(names))} different)")
    return names


def smoke_parts(n):
    """The checks in n runs of neighbours that take about as long as each other (a check that is new counts 2 s)."""
    names = smoke_names()
    try:
        known = json.loads(SMOKE_TIMES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        known = {}
    cost = [known.get(x, 2.0) + 0.2 for x in names]
    parts, total, done = [[] for _ in range(n)], sum(cost), 0.0
    for name, c in zip(names, cost):
        parts[min(n - 1, int(n * (done + c / 2) / total))].append(name)
        done += c
    return [q for q in parts if q]


def times_since(offset):
    """{check: seconds} the smoke log got after the byte offset (the longest, of metres and millimetres)."""
    out = {}
    with open(SMOKE_LOG, "rb") as f:
        f.seek(offset)
        for line in f.read().decode("utf-8", "replace").splitlines():
            m = re.match(r"\d\d:\d\d:\d\d (.*?) \| ([\d.]+) s \| \d+ objects", line)
            if m:
                out[m.group(1)] = max(out.get(m.group(1), 0.0), float(m.group(2)))
    return out


def run_smoke(script, local, live=False, edition="surfcore_surfacing", own_temp=False, only=(), label=""):
    t = time.time()
    if live:
        path = (ROOT / "dev" / script).as_posix()
        out = blender(f"_src = open({path!r}, encoding='utf-8').read()\n"
                      f"exec(compile(_src, {script!r}, 'exec'), {{'__name__': '__smoke__'}})\n")
    else:
        out = smoke_in_window(script, local, edition=edition, own_temp=own_temp, only=only)
    m = re.search(r"(\d+) passed, (\d+) failed; objects left: (\[.*?\])", out)
    fails = [ln for ln in out.splitlines() if ln.startswith("FAIL ")]
    if not m:
        say(out[-3000:])
        raise Failed(f"{script}: no result line")
    say(f"  {script}{label}: {m.group(1)} passed, {m.group(2)} failed, objects left {m.group(3)} "
        f"({time.time() - t:.0f} s)")
    for ln in fails:
        say("    " + ln)
    if m.group(2) != "0" or m.group(3) != "[]":
        raise Failed(f"{script}{label} did not pass cleanly")
    return int(m.group(1))


# ---------------------------------------------------------------- stages
def st_check(a, local):
    v = read_version()
    say(f"  version {v}")
    if a.push and not (a.message or "").strip():
        raise Failed('--push needs a commit message (-m "v{0}: ...")'.format(v))
    if (ROOT / zip_name(v)).exists() and not a.rebuild:
        raise Failed(f"{zip_name(v)} exists already: bump the version (--bump minor) or pass --rebuild")
    if f"v{v}" not in CATALOGUE.read_text(encoding="utf-8"):
        say(f"  WARNING: docs/alias-tool-catalogue.md does not mention v{v} yet")


def st_build(a, local):
    log = ROOT / "build5.log"
    log.write_text("", encoding="utf-8")
    cargo = tool("cargo")
    import build_macos
    from concurrent.futures import ThreadPoolExecutor

    def libraries():                                    # both in surfcore-py/target: one after the other
        run([cargo, "build", "--release"], cwd=ROOT / "surfcore-py", log=log)
        try:
            return build_macos.build()
        except (RuntimeError, OSError) as e:
            raise Failed(str(e))
    with ThreadPoolExecutor(2) as pool:                 # the tests have a target folder of their own: beside the builds
        tests, libs = pool.submit(run, [cargo, "test", "--release", "-q"], cwd=ROOT / "surfcore", log=log), pool.submit(libraries)
    tests.result()                                      # (raises what failed; nothing is copied then)
    lib = libs.result()
    shutil.copyfile(ROOT / "surfcore-py" / "target" / "release" / "surfcore_py.dll", ADDON / "surfcore_py.pyd")
    say("  surfcore_py.pyd updated")
    bad = build_macos.check(lib)
    if bad:
        raise Failed("the macOS core: " + "; ".join(bad))
    shutil.copyfile(lib, ADDON / NATIVE["macos-arm64"])
    say("  surfcore_py.abi3.so (macOS, Apple silicon) updated")


def st_security(a, local):
    env = dict(os.environ, SURFCORE_FUZZ_ITERS="5000")
    uvx = shutil.which("uvx") or str(Path.home() / ".local" / "bin" / "uvx.exe")
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(3) as pool:                 # nothing in common: side by side
        runs = [pool.submit(run, [tool("cargo-audit"), "audit"], cwd=ROOT / "surfcore-py"),
                pool.submit(run, [tool("cargo"), "test", "--release", "--test", "fuzz_readers"], cwd=ROOT / "surfcore", env=env),
                pool.submit(run, [uvx, "bandit", "-q", "-r", str(ADDON), str(EXCHANGE), str(WIRE)])]
    errors = [str(r.exception()) for r in runs if r.exception() is not None]
    if errors:
        raise Failed("; ".join(errors))


def addon_files(system="windows-x64"):
    files = [p for p in ADDON.glob("*.py")] + [MANIFEST, ADDON / NATIVE[system]]
    files += sorted((ADDON / "icons").glob("*.png"))
    return files


def exchange_files(system="windows-x64"):
    """{name in the package: file} of Surfcore Exchange."""
    out = {f.name: f for f in sorted(EXCHANGE.glob("*.py")) + [EXCHANGE / "blender_manifest.toml", EXCHANGE / "README.md"]}
    out.update({m + ".py": ADDON / (m + ".py") for m in SHARED})
    out.update({"icons/" + f.name: f for f in sorted((ADDON / "icons").glob("shader_*.png"))})
    out[NATIVE[system]] = ADDON / NATIVE[system]
    return out


def package_files(edition, system="windows-x64"):
    if edition == "surfcore_exchange":
        return exchange_files(system)
    return {f.relative_to(ADDON).as_posix(): f for f in addon_files(system)}


def st_deploy(a, local):
    ver = local.get("blender", "5.3")
    home = Path(os.environ["APPDATA"]) / "Blender Foundation" / "Blender" / ver
    dest = home / "extensions" / "user_default" / "surfcore_surfacing"
    if not home.is_dir():
        raise Failed(f"no settings of Blender {ver}: {home} (start it once)")
    try:
        running = blender(WHICH, 60).strip().splitlines()[-1:] == [ver]
    except Failed:
        running = False
    n = 0
    for f in addon_files():
        target = dest / f.relative_to(ADDON)
        target.parent.mkdir(parents=True, exist_ok=True)
        if not (target.is_file() and target.read_bytes() == f.read_bytes()):      # (a running Blender may hold the same .pyd)
            try:
                shutil.copyfile(f, target)
            except PermissionError:            # a loaded library can be moved away, not overwritten
                os.replace(target, Path(tempfile.mkdtemp(prefix="surfcore_old_")) / target.name)
                shutil.copyfile(f, target)
        n += 1
    for name in WIRE_FILES["surfcore_surfacing"]:       # (v0.436.0 to v0.441.0 had them)
        (dest / name).unlink(missing_ok=True)
    say(f"  {n} files copied to the extension folder")
    if not running:                    # (another version is open, or none)
        run = subprocess.run([str(blender_exe(local)), "--background", "--python-expr", SWITCH_ON], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=300)
        if "SWITCHED ON" not in run.stdout:
            raise Failed(f"add-on not switched on in Blender {ver}:\n{(run.stdout + run.stderr)[-1500:]}")
        say(f"  switched on in Blender {ver} (it is not open)")
        return
    out = blender(RELOAD).strip()
    say("  " + out)
    if not (out.splitlines() or [""])[-1].startswith("ENABLED"):     # a notice may come first
        raise Failed("add-on not reloaded (a Surfcore modal tool still running? finish it first)")


def st_smoke(a, local):
    if a.blender:
        local = {**local, "blender": a.blender}
    if not a.live_smoke:
        say("  side by side, each in a Blender window of its own (they close by themselves)")
        from concurrent.futures import ThreadPoolExecutor
        parts = smoke_parts(max(1, a.smoke_parts))
        say(f"  {sum(map(len, parts))} blocks of checks in {len(parts)} part(s), each in metres and millimetres")
        start = SMOKE_LOG.stat().st_size if SMOKE_LOG.exists() else 0
        with ThreadPoolExecutor(a.smoke_at_once or 1 + 2 * len(parts)) as pool:
            ex = pool.submit(run_smoke, "test_exchange.py", local, edition="surfcore_exchange", own_temp=True)
            runs = {script: [pool.submit(run_smoke, script, local, own_temp=True, only=q, label=f" part {i + 1}/{len(parts)}")
                             for i, q in enumerate(parts)] for script in ("smoke_test.py", "smoke_test_mm.py")}
        every = [ex] + [r for rs in runs.values() for r in rs]
        errors = [str(r.exception()) for r in every if r.exception() is not None]
        times = times_since(start)
        missed = [x for x in smoke_names() if x not in times]
        if missed:
            errors.append(f"{len(missed)} block(s) of checks did not finish: {', '.join(missed[:8])}")
        if errors:
            raise Failed("; ".join(errors))
        for script, rs in runs.items():
            say(f"  {script}: {sum(r.result() for r in rs)} passed, 0 failed, all parts")
        SMOKE_TIMES.write_text(json.dumps(times, indent=0), encoding="utf-8")
        return
    info = blender(SCENE_INFO).strip()
    scene = info.split("|")[0].strip()
    say(f"  active scene: {info}")
    if a.scene and scene != a.scene:
        raise Failed(f"active scene is {scene!r}, expected {a.scene!r} (another session may be using Blender)")
    run_smoke("smoke_test.py", local, live=True)
    run_smoke("smoke_test_mm.py", local, live=True)


def st_package(a, local):
    for edition in EDITIONS:
        for system in NATIVE:
            package(system, edition)


def manifest_for(system, manifest=MANIFEST):
    """The manifest naming the one system its package is for (every edition has Surfcore Surfacing's version)."""
    text = re.sub(r'^version\s*=\s*"[^"]+"', f'version = "{read_version()}"', manifest.read_text(encoding="utf-8"), count=1, flags=re.M)
    new, n = re.subn(r"^platforms = .*$", f'platforms = ["{system}"]', text, flags=re.M)
    if n != 1:
        raise Failed("blender_manifest.toml has no platforms line")
    return new.replace(NATIVE["windows-x64"], NATIVE[system]).encode("utf-8")


def package(system, edition):
    v = read_version()
    z = ROOT / zip_name(v, system, edition)
    files = package_files(edition, system)
    strings = [s for s in (os.environ.get("USERNAME"), str(Path.home())) if s]
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, f in files.items():
            data = f.read_bytes() if f.name != MANIFEST.name else manifest_for(system, f)
            hits = find_private(data, strings)
            if hits:
                zf.close()
                z.unlink()
                raise Failed(f"{f.name} contains private data ({len(hits)} string(s)); package not written")
            zf.writestr(name, data)
    digest = hashlib.sha256(z.read_bytes()).hexdigest()
    (ROOT / (z.name + ".sha256")).write_text(f"{digest}  {z.name}\n", encoding="utf-8", newline="\n")
    import sbom
    bad = sbom.check(sbom.write(z))
    if bad:
        raise Failed(f"list of parts of {z.name}: " + "; ".join(bad))
    say(f"  {z.name} ({z.stat().st_size // 1024} KB, {len(files)} files), sha256 {digest[:16]}...")


def st_drive(a, local):
    drive = local.get("drive")
    if not drive:
        raise Failed('no "drive" folder in dev/release_local.json')
    if not Path(drive).is_dir():
        raise Failed("Drive folder not reachable (Google Drive running?)")
    for z in all_packages(read_version()):
        for name in (z + x for x in BESIDE):
            shutil.copyfile(ROOT / name, Path(drive) / name)
    say("  packages copied to the Drive folder")


def st_board(a, local):
    run([sys.executable, str(ROOT / "dev" / "board_data.py")], cwd=ROOT)


def publish_list():
    out = set()
    for pat in PUBLISH:
        for p in ROOT.glob(pat):
            rel = p.relative_to(ROOT).as_posix()
            if p.is_file() and rel not in NEVER and "__pycache__" not in rel and not rel.endswith(".bak"):
                if pat == "alias_check/*/*" and not rel.lower().endswith(SUBFOLDER_TYPES):
                    say(f"  not published (file type): {rel}")
                    continue
                out.add(rel)
    return sorted(out)


def st_github(a, local):
    v = read_version()
    clone = Path(local.get("clone") or Path(os.environ.get("LOCALAPPDATA", Path.home())) / "surfcore-release" / "BlenderNURBS")
    if not (clone / ".git").is_dir():
        clone.parent.mkdir(parents=True, exist_ok=True)
        run(["git", "clone", "-b", BRANCH, REPO_URL, str(clone)])
    if git("rev-parse", "--abbrev-ref", "HEAD", cwd=clone).strip() != BRANCH:
        raise Failed(f"the clone is not on branch {BRANCH}")
    if git("status", "--porcelain", cwd=clone).strip():
        raise Failed(f"the clone has uncommitted changes: {clone}")
    git("pull", "--ff-only", "origin", BRANCH, cwd=clone)
    if not git("config", "user.email", cwd=clone).strip().endswith("@users.noreply.github.com"):
        raise Failed("the clone's commits would publish a private email address: set user.email in the clone to the GitHub "
                     "noreply address (git config --local user.email ...)")

    # the README's status line names the version being published (it stood at v0.120.0 for 120 releases)
    rd = ROOT / "README.md"
    rtext = rd.read_text(encoding="utf-8")
    rnew = re.sub(r"^Status: v\d+\.\d+\.\d+", f"Status: v{v}", rtext, count=1, flags=re.M)
    if rnew != rtext:
        rd.write_text(rnew, encoding="utf-8", newline="\n")
        say(f"  README.md: status line set to v{v}")

    if a.push and a.message:
        note_release(v, a.message)
    changed, new = [], []
    for rel in publish_list():
        src, dst = ROOT / rel, clone / rel
        data = src.read_bytes()
        if dst.exists() and dst.read_bytes().replace(b"\r\n", b"\n") == data.replace(b"\r\n", b"\n"):
            continue        # same apart from line endings (git's autocrlf)
        (changed if dst.exists() else new).append(rel)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
    readme = clone / "releases" / "README.md"
    text = before = readme.read_text(encoding="utf-8")
    for z in all_packages(v):
        for name in (z + x for x in BESIDE):
            if not (clone / "releases" / name).exists():
                shutil.copyfile(ROOT / name, clone / "releases" / name)
                new.append("releases/" + name)
        if f"[{z}]" not in text:
            digest = (ROOT / (z + ".sha256")).read_text(encoding="utf-8").split()[0]
            row = f"| {v} | [{z}]({z}) | `{digest}` |"
            text = text.replace("|---|---|---|\n", "|---|---|---|\n" + row + "\n", 1)
    old = old_packages(clone / "releases", v)           # replaced by this release; they stay in the branch's history
    for f in old:
        f.unlink()
    text = "".join(ln for ln in text.splitlines(keepends=True)
                   if not ((m := re.match(r"\| (\d+\.\d+\.\d+) \|", ln)) and number(m.group(1)) < number(v)))
    if text != before:
        readme.write_text(text, encoding="utf-8", newline="\n")
        changed.append("releases/README.md")
    gone = [rel for rel in git("ls-files", cwd=clone).splitlines()
            if not rel.startswith(("releases/", "LICENSES/", ".git")) and not (ROOT / rel).exists()]

    say(f"  {len(changed)} changed, {len(new)} new file(s), {len(old)} package file(s) of earlier versions taken out of releases/")
    for rel in new:
        say(f"    new: {rel}")
    for rel in gone:
        say(f"    WARNING: in the repo but gone locally (not deleted): {rel}")

    strings = private_strings(local)
    bad = []
    for rel in changed + new:
        if rel.endswith(".zip"):
            continue        # checked when packaged
        hits = find_private((clone / rel).read_bytes(), strings)
        if hits:
            bad.append(f"{rel} ({len(hits)} private string(s))")
    if bad:
        git("checkout", "--", ".", cwd=clone)
        git("clean", "-fdq", cwd=clone)
        raise Failed("private data found, nothing committed:\n    " + "\n    ".join(bad))

    if not changed and not new and not old:
        say("  nothing to commit")
        return
    if not a.push:
        say(git("status", "--short", cwd=clone).rstrip())
        git("checkout", "--", ".", cwd=clone)
        git("clean", "-fdq", cwd=clone)
        say('  dry run: nothing committed, clone restored; rerun with --push -m "..." to publish')
        return
    if not a.message:
        raise Failed('--push needs a commit message (-m "v{0}: ...")'.format(v))
    git("add", "-A", cwd=clone)
    git("commit", "-q", "-m", a.message, cwd=clone)
    run(["git", "push", "origin", BRANCH], cwd=clone)
    say("  pushed " + git("rev-parse", "--short", "HEAD", cwd=clone).strip())


def note_release(version, message):
    """Write a release's text into docs/release_notes.md (once), without the trailer lines of the commit."""
    path = ROOT / "docs" / "release_notes.md"
    text = path.read_text(encoding="utf-8")
    if f"## v{version} (" in text:
        return
    title, _, body = message.strip().partition("\n")
    title = re.sub(r"^v\d+\.\d+\.\d+:\s*", "", title)
    lines = [ln for ln in body.strip().splitlines() if not re.match(r"(Co-Authored-By|Claude-Session|Signed-off-by):", ln)]
    lines = "\n".join(ln if not ln or ln.startswith(("-", " ")) else "- " + ln for ln in lines).strip()
    new = f"## v{version} ({time.strftime('%Y-%m-%d')})\n\n**{title[:1].upper()}{title[1:]}**\n\n" + (lines + "\n\n" if lines else "")
    at = text.index("## v")
    path.write_text(text[:at] + new + text[at:], encoding="utf-8", newline="\n")


def number(version):
    return tuple(int(x) for x in version.split("."))


def old_packages(folder, version):
    """The packages (and their .sha256 and .cdx.json) of versions before this one in a folder. Nothing else there is touched."""
    name = re.compile(rf"(?:{'|'.join(EDITIONS)})-(\d+\.\d+\.\d+)-(?:{'|'.join(NATIVE)})\.zip(?:\.sha256|\.cdx\.json)?")
    return sorted(f for f in Path(folder).iterdir()
                  if f.is_file() and (m := name.fullmatch(f.name)) and number(m.group(1)) < number(version))


# ---------------------------------------------------------------- main
def bump(kind):
    v = read_version()
    major, minor, patch = (int(x) for x in v.split("."))
    nv = f"{major}.{minor + 1}.0" if kind == "minor" else f"{major}.{minor}.{patch + 1}"
    text = MANIFEST.read_text(encoding="utf-8")
    MANIFEST.write_text(re.sub(r'^version\s*=\s*"[^"]+"', f'version = "{nv}"', text, count=1, flags=re.M),
                        encoding="utf-8", newline="\n")
    say(f"version {v} -> {nv}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", action="append", choices=STAGES)
    ap.add_argument("--from", dest="start", choices=STAGES)
    ap.add_argument("--skip", action="append", choices=STAGES, default=[])
    ap.add_argument("--bump", choices=["minor", "patch"])
    ap.add_argument("--rebuild", action="store_true", help="allow repackaging an existing version")
    ap.add_argument("--push", action="store_true", help="commit and push to GitHub")
    ap.add_argument("-m", "--message", help="commit message for the github stage")
    ap.add_argument("--live-smoke", action="store_true", help="run the smoke tests in the running Blender")
    ap.add_argument("--smoke-at-once", type=int, default=0, help="no more Blenders than this at a time (short of memory: --smoke-parts 5 --smoke-at-once 3)")
    ap.add_argument("--blender", help="the version for the smoke stage (5.2: the oldest one supported, before every release too)")
    ap.add_argument("--smoke-parts", type=int, default=3, help="Blenders for each smoke test (metres, millimetres)")
    ap.add_argument("--scene", help="refuse the smoke test (--live-smoke) unless this scene is active")
    a = ap.parse_args()

    if a.only:
        stages = [s for s in STAGES if s in a.only]
    elif a.start:
        stages = STAGES[STAGES.index(a.start):]
    else:
        stages = list(STAGES)
    stages = [s for s in stages if s not in a.skip]
    if a.bump:
        bump(a.bump)
    local = load_local()
    t0 = time.time()
    for name in stages:
        say(f"== {name}")
        t = time.time()
        try:
            globals()["st_" + name](a, local)
        except Failed as e:
            say(f"FAILED in {name}: {e}")
            say(f"(fix it, then continue with: python dev/release.py --from {name} ...)")
            return 1
        say(f"   ok ({time.time() - t:.0f} s)")
    say(f"done in {time.time() - t0:.0f} s: {', '.join(stages)}")
    if "board" in stages:
        say("reminder: upload dev/board_rows.json to the status board artifact (CLAUDE.md step 9)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
