# SPDX-License-Identifier: GPL-3.0-or-later
"""The tests that need no Blender (numpy only), several at a time:
    python dev/run_plain_tests.py [--at-once N] [word ...]        ends with 1 when one fails"""
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
NEEDS_MORE = {"test_exchange", "test_wire"}           # Blender; an installed Alias


def one(path):
    t = time.time()
    r = subprocess.run([sys.executable, str(path)], cwd=HERE.parent, capture_output=True, text=True, encoding="utf-8", errors="replace")
    lines = (r.stdout + r.stderr).strip().splitlines() or [""]
    print(f"{'ok  ' if r.returncode == 0 else 'FAIL'} {path.stem} ({time.time() - t:.0f} s): {lines[-1]}", flush=True)
    if r.returncode:
        print("\n".join("    " + s for s in lines[-40:]), flush=True)
    return r.returncode


def main():
    args = sys.argv[1:]
    n = 4
    if "--at-once" in args:
        i = args.index("--at-once")
        n = int(args[i + 1])
        del args[i:i + 2]
    tests = [p for p in sorted(HERE.glob("test_*.py")) if p.stem not in NEEDS_MORE and (not args or any(a in p.stem for a in args))]
    with ThreadPoolExecutor(n) as pool:
        bad = sum(map(bool, pool.map(one, tests)))
    print(f"{len(tests) - bad} passed, {bad} failed")
    return int(bool(bad) or not tests)


if __name__ == "__main__":
    sys.exit(main())
