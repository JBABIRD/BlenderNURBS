# SPDX-License-Identifier: GPL-3.0-or-later
"""Seed real implementation defects in isolated crate copies; never mutate source tree."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = (
    Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "artifacts/m1-completion/mutations"
)
OUT.mkdir(parents=True, exist_ok=True)
source = ROOT / "crates/nurbs_kernel"
mutations = {
    "wrong_weights": ("let weight = self.weights[i] / scale;", "let weight = 1.0_f64;"),
    "wrong_knot_side": (
        "let use_left = u == b || side == Some(Side::Left);",
        "let use_left = u == b;",
    ),
    "wrong_quotient": (
        "product(2.0 * h[1][3], result[1][axis])?",
        "product(1.0 * h[1][3], result[1][axis])?",
    ),
    "final_endpoint": (
        "let use_left = u == b || side == Some(Side::Left);",
        "let use_left = side == Some(Side::Left);",
    ),
}
results = []
env = dict(os.environ)
env["PATH"] = str(Path.home() / ".cargo/bin") + os.pathsep + env["PATH"]
for name, (before, after) in mutations.items():
    destination = OUT / name
    shutil.copytree(source, destination, dirs_exist_ok=True)
    manifest = destination / "Cargo.toml"
    manifest.write_text(
        '[package]\nname="nurbs-kernel"\nversion="0.1.0"\nedition="2021"\n[workspace]\n'
    )
    implementation = destination / "src/lib.rs"
    content = implementation.read_text()
    assert content.count(before) == 1, name
    implementation.write_text(content.replace(before, after))
    cargo = Path.home() / ".cargo/bin/cargo.exe" if os.name == "nt" else "cargo"
    completed = subprocess.run(
        [str(cargo), "test", "--offline", "--manifest-path", str(manifest)],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    log = completed.stdout + completed.stderr
    (OUT / (name + ".log")).write_text(log, encoding="utf-8")
    detected = completed.returncode != 0 and "test result: FAILED" in log
    results.append(
        dict(
            mutation=name, status="detected" if detected else "fail", exit_code=completed.returncode
        )
    )
(OUT / "report.json").write_text(json.dumps(results, indent=2) + "\n")
print(json.dumps(results, indent=2))
if not all(x["status"] == "detected" for x in results):
    raise SystemExit(1)
