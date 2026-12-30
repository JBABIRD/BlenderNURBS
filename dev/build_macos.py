# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the core for macOS (Apple Silicon) on any computer, with zig as the linker, and check the file.

    python dev/build_macos.py [--out FILE]        (default: blender_addon/surfcore_surfacing/surfcore_py.abi3.so)

Needs `rustup target add aarch64-apple-darwin`; cargo-zigbuild and zig are fetched by uv into an environment of their own."""
import argparse
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = "aarch64-apple-darwin"
OLDEST = "11.0"                   # (the first macOS on Apple Silicon; Blender 5.2 itself asks for a newer one)
# cargo-zigbuild asks the first `python3` on the path for zig: another one than uv's where python3.exe exists (GitHub's Windows)
RUN = ("import os, subprocess, sys; os.environ['CARGO_ZIGBUILD_PYTHON_PATH'] = sys.executable; "
       "sys.exit(subprocess.call(['cargo-zigbuild'] + sys.argv[1:]))")
OUT = ROOT / "blender_addon" / "surfcore_surfacing" / "surfcore_py.abi3.so"


def build(say=print):
    """Build it; return the path of the library."""
    cargo = shutil.which("cargo") or str(Path.home() / ".cargo" / "bin" / "cargo")
    uv = shutil.which("uv") or str(Path.home() / ".local" / "bin" / "uv")
    env = dict(os.environ, MACOSX_DEPLOYMENT_TARGET=OLDEST)
    env["PATH"] = str(Path(cargo).parent) + os.pathsep + env["PATH"]
    # no path of this computer in the library (these replace the flags of surfcore-py/.cargo/config.toml)
    home = Path(os.environ.get("CARGO_HOME") or Path.home() / ".cargo")
    env["CARGO_ENCODED_RUSTFLAGS"] = "\x1f".join(f"--remap-path-prefix={a}={b}" for a, b in (
        (Path.home(), "home"), (Path.home() / ".rustup", "rustup"), (home, "cargo"), (ROOT, "surfcore")))
    cmd = [uv, "run", "-q", "--no-project", "--with", "cargo-zigbuild", "--with", "ziglang", "python", "-c", RUN, "zigbuild",
           "--release", "--target", TARGET]
    r = subprocess.run(cmd, cwd=ROOT / "surfcore-py", env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        text = (r.stdout + r.stderr).strip()[-3000:]
        if os.environ.get("GITHUB_ACTIONS"):          # (shown on the run's page, which everybody can read; the log needs a login)
            say("::error title=macOS build::" + text.replace("%", "%25").replace("\r", "").replace("\n", "%0A"))
        raise RuntimeError("the macOS build failed:\n" + text)
    return ROOT / "surfcore-py" / "target" / TARGET / "release" / "libsurfcore_py.dylib"


def inspect(data):
    """What a Mach-O library holds: {"arch", "libs", "exports", "needs", "signed", "minos"}; raises ValueError when it is none."""
    magic, cpu, _sub, kind, ncmds, _size, _flags, _res = struct.unpack_from("<8I", data)
    if magic != 0xFEEDFACF:
        raise ValueError("not a 64-bit Mach-O file")
    out = {"arch": {0x0100000C: "arm64", 0x01000007: "x86_64"}.get(cpu, hex(cpu)), "kind": kind, "libs": [], "exports": [], "needs": [],
           "signed": False, "minos": None}
    at = 32
    for _ in range(ncmds):
        cmd, size = struct.unpack_from("<2I", data, at)
        if cmd & 0x7FFFFFFF in (0x0C, 0x18, 0x1F):                  # LOAD_DYLIB, LOAD_WEAK_DYLIB, REEXPORT
            off = struct.unpack_from("<I", data, at + 8)[0]
            out["libs"].append(data[at + off:at + size].split(b"\0")[0].decode())
        elif cmd == 0x1D:                                          # CODE_SIGNATURE
            out["signed"] = True
        elif cmd == 0x32:                                          # BUILD_VERSION
            v = struct.unpack_from("<I", data, at + 12)[0]
            out["minos"] = f"{v >> 16}.{v >> 8 & 255}"
        elif cmd == 0x02:                                          # SYMTAB
            symoff, nsyms, stroff, _ = struct.unpack_from("<4I", data, at + 8)
            for i in range(nsyms):
                strx, typ, sect, _desc, _val = struct.unpack_from("<IBBHQ", data, symoff + 16 * i)
                if typ & 0xE0 or not typ & 1:                      # debug or local
                    continue
                end = data.index(b"\0", stroff + strx)
                name = data[stroff + strx:end].decode("utf-8", "replace")
                out["needs" if typ & 0x0E == 0 else "exports"].append(name)
        at += size
    return out


def check(path):
    """The reasons why the library would not load in Blender for macOS; empty when all is well."""
    data = Path(path).read_bytes()
    m = inspect(data)
    bad = []
    if any(str(p).encode() in data for p in (Path.home(), Path.home().as_posix())):
        bad.append("holds paths of this computer")
    if m["arch"] != "arm64":
        bad.append(f"built for {m['arch']}")
    if "_PyInit_surfcore_py" not in m["exports"]:
        bad.append("PyInit_surfcore_py is not exported")
    if not m["signed"]:
        bad.append("not signed (Apple Silicon loads no unsigned code)")
    other = [x for x in m["libs"] if not x.startswith(("/usr/lib/", "/System/Library/"))]
    if other:
        bad.append(f"needs libraries a Mac does not have: {other}")
    return bad


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=OUT)
    a = p.parse_args()
    lib = build()
    bad = check(lib)
    if bad:
        sys.exit("surfcore for macOS: " + "; ".join(bad))
    shutil.copyfile(lib, a.out)
    m = inspect(lib.read_bytes())
    print(f"{a.out.name}: {m['arch']}, macOS {m['minos']} or later, {lib.stat().st_size // 1024} KB, libraries {m['libs']}, "
          f"{sum(n.startswith('_Py') for n in m['needs'])} symbols from Python")


if __name__ == "__main__":
    main()
