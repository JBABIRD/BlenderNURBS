# SPDX-License-Identifier: GPL-3.0-or-later
"""Run against an extracted wheel; callable inside Blender without touching its scene."""

import json
import math
import struct
import sys
import sysconfig
from pathlib import Path


def run():
    import nurbs_native as native

    assert native.CANONICAL_LENGTH_UNIT == "mm"
    assert native.PRECISION == "IEEE 754 f64"
    fixtures = [0.0, -0.0, 1000.0, math.nextafter(1.0, 2.0), 5e-324, 1e300, -123.45678901234567]
    for value in fixtures:
        actual = native.probe_coordinate_mm(value, value, value)
        assert len(actual) == 3
        assert all(struct.pack("d", x) == struct.pack("d", value) for x in actual)
    for value in (float("nan"), float("inf"), -float("inf")):
        try:
            native.probe_coordinate_mm(value, 0.0, 0.0)
        except ValueError as error:
            assert str(error).startswith("invalid:")
        else:
            raise AssertionError("Nonfinite input accepted")
    try:
        native.probe_coordinate_mm("1000mm", 0.0, 0.0)
    except TypeError:
        pass
    else:
        raise AssertionError("Implicit string conversion accepted")
    return {
        "status": "pass",
        "finite_f64_fixtures": len(fixtures),
        "nonfinite_rejections": 3,
        "max_roundtrip_residual_mm": 0.0,
        "unit": native.CANONICAL_LENGTH_UNIT,
        "python": sys.version,
        "soabi": sysconfig.get_config_var("SOABI"),
        "module": native.__file__,
        "pyo3": native.PYO3_VERSION,
    }


if __name__ == "__main__":
    if len(sys.argv) > 1:
        sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
    print(json.dumps(run(), indent=2))
