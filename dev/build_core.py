# SPDX-License-Identifier: GPL-3.0-or-later
"""Build this working copy's native core for Windows and put it into its add-on (release.py does it with all tests):
    python dev/build_core.py [--test]      --test: the Rust tests first"""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
cargo = shutil.which("cargo") or str(Path.home() / ".cargo" / "bin" / "cargo.exe")
if "--test" in sys.argv:
    subprocess.run([cargo, "test", "--release", "-q"], cwd=ROOT / "surfcore", check=True)
# (this copy's folder kept out of the .pyd, beside the paths of surfcore-py/.cargo/config.toml)
subprocess.run([cargo, "build", "--release", "-q", "--config", f"build.rustflags=['--remap-path-prefix={ROOT}=surfcore']"], cwd=ROOT / "surfcore-py", check=True)
shutil.copyfile(ROOT / "surfcore-py" / "target" / "release" / "surfcore_py.dll", ROOT / "blender_addon" / "surfcore_surfacing" / "surfcore_py.pyd")
print("surfcore_py.pyd updated")
