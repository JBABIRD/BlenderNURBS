# SPDX-License-Identifier: GPL-3.0-or-later
"""Capture native stdout/stderr together without PowerShell treating progress as errors."""

import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(errors="backslashreplace")

output = Path(sys.argv[1])
process = subprocess.run(
    [
        "maturin",
        "build",
        "--release",
        "--locked",
        "--offline",
        "--interpreter",
        sys.executable,
        "--out",
        str(output / "wheels"),
    ],
    stdout=subprocess.PIPE,
    stderr=subprocess.STDOUT,
    text=True,
    encoding="utf-8",
)
(output / "build.log").write_text(process.stdout, encoding="utf-8")
print(process.stdout, end="")
raise SystemExit(process.returncode)
