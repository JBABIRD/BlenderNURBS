# SPDX-License-Identifier: GPL-3.0-or-later
"""Capture Rust/source checks and exact local toolchain metadata; stop on failure."""

import json
import os
import platform
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "artifacts/m1-completion"
env = dict(os.environ)
env["PYO3_CONFIG_FILE"] = str(RUN / "pyo3-config.txt")
cargo = str(Path.home() / ".cargo/bin/cargo.exe") if os.name == "nt" else "cargo"
rustc = str(Path.home() / ".cargo/bin/rustc.exe") if os.name == "nt" else "rustc"
commands = [
    [rustc, "-vV"],
    [cargo, "-V"],
    [cargo, "test", "-p", "nurbs-kernel", "-p", "nurbs-domain", "--locked", "--offline"],
    [cargo, "fmt", "--all", "--check"],
    [
        cargo,
        "clippy",
        "--workspace",
        "--all-targets",
        "--locked",
        "--offline",
        "--",
        "-D",
        "warnings",
    ],
    [sys.executable, "tools/source_checks.py"],
]
checks = []
for command in commands:
    result = subprocess.run(
        command,
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    checks.append(
        dict(
            command=command,
            status="pass" if result.returncode == 0 else "fail",
            exit_code=result.returncode,
            output=result.stdout + result.stderr,
        )
    )
report = dict(
    status="pass" if all(x["status"] == "pass" for x in checks) else "fail",
    python=sys.version,
    os=platform.platform(),
    checks=checks,
)
(RUN / "checks.json").write_text(json.dumps(report, indent=2) + "\n")
print(
    json.dumps(
        dict(
            status=report["status"],
            checks=[dict(command=x["command"], status=x["status"]) for x in checks],
        ),
        indent=2,
    )
)
if report["status"] != "pass":
    print("\n".join(x["output"] for x in checks if x["status"] == "fail"))
    raise SystemExit(1)
