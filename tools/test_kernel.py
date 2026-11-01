# SPDX-License-Identifier: GPL-3.0-or-later
"""Extract the kernel wheel and save reproducible finite-sample numerical evidence."""

import hashlib
import importlib
import json
import platform
import sys
import time
import unittest
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
run_dir = (
    Path(sys.argv[1]).resolve() if len(sys.argv) == 2 else root / "artifacts" / "kernel-20261101"
)
wheel = next((run_dir / "wheels").glob("*.whl"))
extracted = run_dir / "extracted"
with zipfile.ZipFile(wheel) as archive:
    assert "-cp313-cp313-" in wheel.name
    assert any("LICENSE-UNICODE" in name for name in archive.namelist())
    archive.extractall(extracted)
sys.path[:0] = [str(extracted), str(root / "tests")]
test_curves = importlib.import_module("test_curves")
test_m1 = importlib.import_module("test_m1")

start = time.perf_counter()
suite = unittest.TestSuite(
    unittest.defaultTestLoader.loadTestsFromModule(module) for module in (test_curves, test_m1)
)
result = unittest.TextTestRunner(verbosity=2).run(suite)
observations = test_curves.OBSERVATIONS
maxima = [
    max((row["normalized_residuals"][i] for row in observations), default=0) for i in range(3)
]
report = dict(
    status="pass" if result.wasSuccessful() else "fail",
    tests_run=result.testsRun,
    failures=len(result.failures),
    errors=len(result.errors),
    seed=20261101,
    unit="mm",
    backend="Rust f64 / PyO3 0.27.1",
    python=sys.version,
    os=platform.platform(),
    elapsed_seconds=time.perf_counter() - start,
    normalized_residual_maxima=maxima,
    budgets=list(test_curves.BUDGETS),
    observations=observations,
    fixtures=test_curves.FIXTURES,
    m1_events=test_m1.EVENTS,
    evidence="finite sampled observations; independent review pending",
    wheel_sha256=hashlib.sha256(wheel.read_bytes()).hexdigest(),
    source_sha256={
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for folder in ("crates", "bindings", "tests", "tools", "adapters")
        for p in (root / folder).rglob("*")
        if p.is_file() and p.suffix in (".rs", ".py", ".ps1", ".toml")
    },
)
report_path = run_dir / ("numerical-blender.json" if "bpy" in sys.modules else "numerical.json")
report_path.write_text(json.dumps(report, indent=2) + "\n")
print(
    json.dumps(
        {
            k: v
            for k, v in report.items()
            if k not in ("observations", "source_sha256", "fixtures", "m1_events")
        },
        indent=2,
    )
)
if not result.wasSuccessful():
    raise SystemExit(1)
