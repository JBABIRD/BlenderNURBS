# SPDX-License-Identifier: GPL-3.0-or-later
"""Extract and test the built wheel with the executing interpreter, without pip install."""

import hashlib
import json
import runpy
import sys
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
run_dir = root / "artifacts" / "binding-20261101"
wheel = next((run_dir / "wheels").glob("*.whl"))
assert wheel.name.endswith("-cp313-cp313-win_amd64.whl"), wheel.name
extracted = run_dir / "extracted"
with zipfile.ZipFile(wheel) as archive:
    metadata = archive.read(
        next(n for n in archive.namelist() if n.endswith(".dist-info/WHEEL"))
    ).decode()
    assert "Tag: cp313-cp313-win_amd64" in metadata
    archive.extractall(extracted)
sys.path.insert(0, str(extracted))
smoke = runpy.run_path(str(root / "tests" / "binding_smoke.py"))["run"]
report = smoke()
report["wheel"] = wheel.name
report["wheel_sha256"] = hashlib.sha256(wheel.read_bytes()).hexdigest()
report["source_sha256"] = {
    path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
    for path in [
        run_dir / "Cargo.lock",
        run_dir / "minimal-binding.rs",
        root / "tests/binding_smoke.py",
    ]
}
(run_dir / "standalone.json").write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report, indent=2))
