# SPDX-License-Identifier: GPL-3.0-or-later
"""Some checks of dev/smoke_test.py, or a script, in a Blender of its own, with the add-on of THIS working copy:

    python dev/run_checks.py "Curve Fillet" t_smooth_alias ...     checks by name or function (--mm: in a millimetre scene;
                                                                   --both: one after the other in metres and millimetres)
    python dev/run_checks.py --list word                           the names of the checks with the word in them
    python dev/run_checks.py --script file.py                      run a script (globals: M, root, sc, TREE)
    python dev/run_checks.py --events file.py                      the same in a window that takes simulated input: the script's
                                                                   generator steps() sends win.event_simulate(...) and yields
                                                                   the seconds to wait (the real mouse is not touched)

--exchange: with Surfcore Exchange instead (--script and --events; globals M, root).
In the background (no window) unless --window is given: what moves or reads the view needs a window. Every run has its own settings,
extension and temp folder, so several may run side by side. SC_BLENDER=5.2: in that version of Blender (5.3 otherwise).
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SMOKE = ROOT / "dev" / "smoke_test.py"

RUNNER = """
import bpy, addon_utils, os, sys, traceback
M = "bl_ext.user_default.%(edition)s"
TREE = %(tree)r
addon_utils.enable(M, default_set=True)
bpy.context.preferences.view.show_splash = False
def go():
    try:
        for o in [o for o in bpy.data.objects if o.name == "Cube"]:
            bpy.data.objects.remove(o)
        root = sys.modules[M]
        for scale in %(scales)r:
            bpy.context.scene.unit_settings.scale_length = scale
            if len(%(scales)r) > 1:
                print("--- unit scale", scale)
            g = {"__name__": "__smoke__", "SMOKE_ONLY": %(only)r, "M": M, "root": root, "sc": root.sc, "TREE": TREE}
            with bpy.context.temp_override(window=bpy.context.window_manager.windows[0]):
                exec(compile(open(%(path)r, encoding="utf-8").read(), %(path)r, "exec"), g)
        if %(events)r:
            return drive(g["steps"]())
    except BaseException:
        traceback.print_exc()
        print("RUN FAILED")
    print("RUN ENDED", flush=True)
    if not bpy.app.background:
        bpy.ops.wm.quit_blender()
def drive(it):
    def tick():
        try:
            return next(it)
        except StopIteration:
            pass
        except BaseException:
            traceback.print_exc()
            print("RUN FAILED")
        print("RUN ENDED", flush=True)
        bpy.ops.wm.quit_blender()
    bpy.app.timers.register(tick, first_interval=0.5, persistent=True)          # (a script may open a file)
if bpy.app.background:
    go()
else:
    bpy.app.timers.register(go, first_interval=3.0)
"""


def checks():
    return dict(re.findall(r'\("([^"]+)", (t_\w+)\)', SMOKE.read_text(encoding="utf-8")))


def main(args):
    sys.stdout.reconfigure(errors="replace")        # (a status text with an arrow, written into a file on Windows)
    flags = {a for a in args if a in ("--mm", "--both", "--window", "--list", "--script", "--events", "--exchange")}
    words = [a for a in args if a not in flags]
    have = checks()
    if "--list" in flags:
        for n, f in have.items():
            if all(w.lower() in (n + " " + f).lower() for w in words):
                print(f"{n}  ({f})")
        return 0
    if flags & {"--script", "--events"}:
        path, only = Path(words[0]).resolve(), []
    else:
        by_fn = {f: n for n, f in have.items()}
        only = [by_fn.get(w, w) for w in words]
        missing = [w for w in only if w not in have]
        if missing or not only:
            print("no such check:", missing or "(name some, or use --list)")
            return 2
        path = SMOKE
    exe = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Blender Foundation" / ("Blender " + os.environ.get("SC_BLENDER", "5.3")) / "blender.exe"
    with tempfile.TemporaryDirectory(prefix="surfcore_checks_", ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        edition = "surfcore_exchange" if "--exchange" in flags else "surfcore_surfacing"
        ext = tmp / "ext" / "user_default" / edition
        if edition == "surfcore_exchange":
            sys.path.insert(0, str(ROOT / "dev"))
            import release
            for name, f in release.exchange_files().items():
                (ext / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f, ext / name)
        else:
            shutil.copytree(ROOT / "blender_addon" / "surfcore_surfacing", ext, ignore=shutil.ignore_patterns("__pycache__", "*.so"))
        (tmp / "cfg").mkdir()
        (tmp / "t").mkdir()
        run = tmp / "run.py"
        scales = [1.0, 0.001] if "--both" in flags else [0.001] if "--mm" in flags else [1.0]
        run.write_text(RUNNER % {"edition": edition, "tree": str(ROOT), "scales": scales, "only": only, "path": str(path), "events": "--events" in flags}, encoding="utf-8")
        env = dict(os.environ, SC_TREE=str(ROOT), SURFCORE_ROOT=str(ROOT), BLENDER_USER_CONFIG=str(tmp / "cfg"), PYTHONUNBUFFERED="1",
                   BLENDER_USER_EXTENSIONS=str(tmp / "ext"), TEMP=str(tmp / "t"), TMP=str(tmp / "t"), PYTHONIOENCODING="utf-8")
        show = ["--no-window-focus", "--window-geometry", "100", "100", "1700", "1100"] if flags & {"--window", "--events"} else ["-b"]
        show += ["--enable-event-simulate"] if "--events" in flags else []
        out = subprocess.run([str(exe), *show, "--python", str(run)], env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
        log = tmp / "t" / "surfcore_smoke.log"                  # the checks as they were started
        last = log.read_text(encoding="utf-8", errors="replace").splitlines()[-1:] if log.exists() else []
    text = out.stdout + out.stderr
    print(text)
    if "RUN ENDED" not in text and last:
        print("BLENDER ENDED DURING:", last[0])
    ok = "RUN ENDED" in text and "RUN FAILED" not in text and "\nFAIL " not in text
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
