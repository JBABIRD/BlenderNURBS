# SPDX-License-Identifier: GPL-3.0-or-later
"""Record locked crate archives, upstream license metadata and unmodified notices."""

import hashlib
import json
import shutil
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
registry = Path.home() / ".cargo" / "registry"
lock = tomllib.loads((ROOT / "Cargo.lock").read_text())
records = []
for package in lock["package"]:
    if "source" not in package:
        continue
    name, version = package["name"], package["version"]
    source = next((registry / "src").glob(f"*/{name}-{version}"))
    archive = next((registry / "cache").glob(f"*/{name}-{version}.crate"))
    sha = hashlib.sha256(archive.read_bytes()).hexdigest()
    assert sha == package["checksum"], f"Archive mismatch: {name}"
    metadata = tomllib.loads((source / "Cargo.toml").read_text())["package"]
    dest = ROOT / "third_party" / "licenses" / f"{name}-{version}"
    dest.mkdir(parents=True, exist_ok=True)
    notices = []
    for path in source.rglob("*"):
        if path.is_file() and path.name.upper().startswith(
            ("LICENSE", "LICENCE", "COPYRIGHT", "NOTICE")
        ):
            target = dest / path.relative_to(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
            notices.append(target.relative_to(ROOT).as_posix())
    assert notices, f"No license notice found: {name}"
    records.append(
        {
            "name": name,
            "version": version,
            "sha256": sha,
            "source": f"https://crates.io/api/v1/crates/{name}/{version}/download",
            "repository": metadata.get("repository"),
            "spdx": metadata.get("license"),
            "relationship": "direct" if name == "pyo3" else "transitive/target-conditional",
            "purpose": "standalone Python binding/build support",
            "modified": False,
            "notices": notices,
        }
    )
(ROOT / "docs" / "DEPENDENCY_INTAKE.json").write_text(json.dumps(records, indent=2) + "\n")
lines = [
    "# Third-party notices",
    "",
    "Unmodified upstream notices and archive hashes for the locked PyO3 dependency graph.",
    "Dual MIT/Apache crates may be used under MIT; preserve all supplied notices.",
    "Unicode/BSD components retain their respective notices. No dependency source is vendored.",
    "The interpreter, Rust toolchain and maturin are host/build tools, not bundled in the wheel.",
    "",
]
for record in records:
    lines += [
        f"- {record['name']} {record['version']} — {record['spdx']}; "
        f"[notices]({record['notices'][0]})"
    ]
(ROOT / "THIRD_PARTY_NOTICES.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
print(json.dumps([{k: r[k] for k in ("name", "version", "spdx")} for r in records], indent=2))
