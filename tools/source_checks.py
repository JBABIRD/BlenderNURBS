# SPDX-License-Identifier: GPL-3.0-or-later
"""Check original-source boundaries and syntax without importing Blender."""

import ast
import tomllib
from pathlib import Path

root = Path(__file__).resolve().parents[1]
manifest = tomllib.loads((root / "crates/nurbs_kernel/Cargo.toml").read_text())
assert not manifest.get("dependencies"), "Core must remain std-only for initial M1 slice"
count = 0
for scope in ("crates", "bindings", "tools", "tests", "adapters"):
    for path in (root / scope).rglob("*"):
        if path.suffix == ".rs":
            content = path.read_text()
            assert "SPDX-License-Identifier: MIT" in content, path
            if "nurbs_kernel" in path.parts:
                assert "pyo3::" not in content and 'extern "Python"' not in content, path
        if path.suffix != ".py":
            continue
        content = path.read_text()
        tree = ast.parse(content, filename=str(path))
        assert "SPDX-License-Identifier:" in content, path
        if "adapters" not in path.parts:
            for node in ast.walk(tree):
                modules = (
                    [a.name for a in node.names]
                    if isinstance(node, ast.Import)
                    else [node.module or ""]
                    if isinstance(node, ast.ImportFrom)
                    else []
                )
                assert not any(m.split(".")[0] in {"bpy", "mathutils", "gpu"} for m in modules), (
                    path
                )
        count += 1
print(f"PASS: syntax/license/import boundary checks for {count} Python files; std-only Rust core")
