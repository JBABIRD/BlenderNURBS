# SPDX-License-Identifier: GPL-3.0-or-later
"""Reproducible first runtime baseline; no performance acceptance promise."""

import importlib
import json
import platform
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "artifacts/m1-completion"
sys.path.insert(0, str(RUN / "extracted"))
native = importlib.import_module("nurbs_native")

curve = native.Curve(
    3,
    [[-2200, 0, 0], [-1000, 1200, 700], [800, -900, 1100], [2200, 0, 100]],
    [1, 0.65, 1.4, 1],
    [0] * 4 + [1] * 4,
)
count = 10000
for i in range(100):
    curve.evaluate(i / 99)
start = time.perf_counter()
for i in range(count):
    curve.evaluate(i / (count - 1))
elapsed = time.perf_counter() - start
report = dict(
    status="measured",
    fixture="automotive_nonplanar_cubic",
    samples=count,
    derivative_order=2,
    elapsed_seconds=elapsed,
    microseconds_per_call=elapsed / count * 1e6,
    method="serial Python-to-PyO3 calls including call/allocation overhead; 100 warmup calls",
    os=platform.platform(),
    machine=platform.machine(),
    cpu=platform.processor(),
    python=sys.version,
    units="mm",
    performance_threshold=None,
)
(RUN / "benchmarks.json").write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report, indent=2))
