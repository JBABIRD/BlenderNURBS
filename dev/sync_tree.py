# SPDX-License-Identifier: GPL-3.0-or-later
"""Copy every tracked file of this working copy that differs into another folder (the project folder a release runs from):

    python dev/sync_tree.py FOLDER [--dry]

Compares all files, not a git diff. Left alone: the version, the built libraries, what a release writes itself, notes, CLAUDE.md, dev/UI_TESTING.md (edited in the project)."""
import subprocess
import sys
from fnmatch import fnmatch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP = ["notes/*", "AGENT_BRIEF.md", "CLAUDE.md", "dev/UI_TESTING.md", "*/blender_manifest.toml", "*surfcore_py.abi3.so", "*surfcore_py.pyd", "dev/uitools/al_state.json",
        "README.md", "dev/board_rows.json", "docs/tool_status.md", "docs/status/*"]


def main(args):
    dry, to = "--dry" in args, Path([a for a in args if a != "--dry"][0])
    if not (to / "blender_addon").is_dir():
        sys.exit(f"not a Surfcore folder: {to}")
    names = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout.decode("utf-8").split("\0")
    n = 0
    for name in filter(None, names):
        src, dst = ROOT / name, to / name
        if any(fnmatch(name, s) for s in SKIP) or not src.is_file():
            continue
        data = src.read_bytes()
        if dst.is_file() and dst.read_bytes() == data:
            continue
        n += 1
        print("  " + name)
        if not dry:
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(data)
    print(f"{n} file(s) {'differ' if dry else 'copied'}")


if __name__ == "__main__":
    main(sys.argv[1:])
