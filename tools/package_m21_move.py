# SPDX-License-Identifier: GPL-3.0-or-later
"""Package the committed M2.1 constrained Move candidate with the tested pointer editing wheel."""

import hashlib
import json
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.5.0"
OUT = ROOT / ("artifacts/prototype-" + VERSION + "-move")
OUT.mkdir(parents=True, exist_ok=True)
WHEEL = next((ROOT / "artifacts/m2.1-move/native/wheels").glob("*.whl"))
REV = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
SCOPE = [
    "adapters/blender_nurbs",
    "typing_stubs",
    "tests/test_m21_selection.py",
    "tools/package_m21_move.py",
    "crates/nurbs_editing",
    "bindings",
]
assert not subprocess.check_output(["git", "diff", "HEAD", "--", *SCOPE], cwd=ROOT), (
    "Commit candidate runtime source before packaging"
)
assert not subprocess.check_output(
    ["git", "diff", "v0.1.0-m1", "--", "crates/nurbs_kernel", "crates/nurbs_domain"], cwd=ROOT
), "Frozen M1 kernel/domain changed"
stamp = json.loads((ROOT / "artifacts/m2.1-move/native/build-info.json").read_text())
assert hashlib.sha256(WHEEL.read_bytes()).hexdigest() == stamp["wheel_sha256"], (
    "Native wheel differs from tested pointer build"
)
for path, expected in stamp["sources"].items():
    assert hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == expected, (
        f"Native source changed after build: {path}"
    )
source = OUT / f"prototype-{VERSION}-source.zip"
subprocess.run(["git", "archive", "--format=zip", "-o", str(source), REV], cwd=ROOT, check=True)
manifest = f"""schema_version = "1.0.0"
id = "blender_nurbs_prototype"
version = "{VERSION}"
name = "Blender NURBS Constrained CV Move {VERSION}"
tagline = "Constrained CV mouse movement with native mm geometry"
maintainer = "BlenderNURBS contributors"
type = "add-on"
website = "https://github.com/JBABIRD/BlenderNURBS"
tags = ["Modeling"]
blender_version_min = "5.2.0"
blender_version_max = "5.3.0"
license = ["SPDX:GPL-3.0-or-later"]
platforms = ["windows-x64"]
wheels = ["./wheels/{WHEEL.name}"]
"""
files = {
    "blender_manifest.toml": manifest.encode(),
    "wheels/" + WHEEL.name: WHEEL.read_bytes(),
    "source/" + source.name: source.read_bytes(),
    "README.md": (ROOT / "docs/M2_1_CONSTRAINED_MOVE.md").read_bytes(),
}
for name in (
    "__init__.py",
    "palette.py",
    "tool_registry.py",
    "preview.py",
    "menu_state.py",
    "radial.py",
    "cv_selection.py",
    "cv_view.py",
    "cv_overlay.py",
    "cv_tool.py",
    "cv_session.py",
    "cv_numeric.py",
    "cv_move.py",
):
    files[name] = (ROOT / "adapters/blender_nurbs" / name).read_bytes()
for folder in ("LICENSES", "third_party/licenses"):
    for path in (ROOT / folder).rglob("*"):
        if path.is_file():
            files[path.relative_to(ROOT).as_posix()] = path.read_bytes()
files["THIRD_PARTY_NOTICES.md"] = (ROOT / "THIRD_PARTY_NOTICES.md").read_bytes()
provenance = {
    "source_commit": REV,
    "status": "M2.1 constrained mouse Move review candidate; handles/snapping pending",
    "wheel_sha256": hashlib.sha256(WHEEL.read_bytes()).hexdigest(),
    "native_sources": stamp["sources"],
    "files": {name: hashlib.sha256(data).hexdigest() for name, data in files.items()},
}
files["BUILD_INFO.json"] = json.dumps(provenance, indent=2).encode()
package = OUT / f"blender_nurbs_prototype-{VERSION}-windows-x64.zip"
with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED) as archive:
    for name, data in sorted(files.items()):
        archive.writestr(name, data)
provenance["zip_sha256"] = hashlib.sha256(package.read_bytes()).hexdigest()
(OUT / "provenance.json").write_text(json.dumps(provenance, indent=2))
print(json.dumps({"zip": str(package), "sha256": provenance["zip_sha256"]}, indent=2))
