# SPDX-License-Identifier: GPL-3.0-or-later
"""Independent CI reviewer intake and tooling runner. Never edits production code."""

from __future__ import annotations

import argparse
import email
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, TypedDict

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts/acceptance/ci"


class Check(TypedDict):
    command: list[str]
    exit_code: int
    status: str
    output: str


def intake() -> None:
    """Download/inspect wheels before installing development-only tools."""
    OUT.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, Any]] = []
    for name, version in re.findall(
        r"^([A-Za-z0-9_-]+)==([^\s\\]+)", (ROOT / "requirements-dev-lock.txt").read_text(), re.M
    ):
        source = f"https://pypi.org/pypi/{name}/{version}/json"
        with urllib.request.urlopen(source, timeout=30) as response:
            package = json.load(response)
        wheels = [
            item
            for item in package["urls"]
            if item["filename"].endswith(".whl")
            and (
                item["filename"].endswith("-none-any.whl")
                or item["filename"].endswith("-none-win_amd64.whl")
                or "-cp313-cp313-win_amd64.whl" in item["filename"]
            )
        ]
        if not wheels:
            raise RuntimeError(f"No reviewed Windows CPython 3.13 wheel for {name} {version}")
        item = wheels[0]
        destination = OUT / "wheels" / item["filename"]
        destination.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(item["url"], timeout=60) as response:
            content = response.read()
        digest = hashlib.sha256(content).hexdigest()
        if digest != item["digests"]["sha256"]:
            raise RuntimeError(f"Hash mismatch: {name}")
        destination.write_bytes(content)
        with zipfile.ZipFile(destination) as archive:
            metadata = email.message_from_bytes(
                archive.read(
                    next(p for p in archive.namelist() if p.endswith(".dist-info/METADATA"))
                )
            )
            notices = [
                p
                for p in archive.namelist()
                if p.upper()
                .split("/")[-1]
                .startswith(("LICENSE", "LICENCE", "NOTICE", "COPYRIGHT"))
            ]
            notice_dir = OUT / "notices" / f"{name}-{version}"
            for path in notices:
                target = notice_dir / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.read(path))
            record = dict(
                name=name,
                version=version,
                source=source,
                url=item["url"],
                filename=item["filename"],
                sha256=digest,
                license_expression=metadata.get("License-Expression"),
                spdx=metadata.get("License-Expression")
                or {"colorama": "BSD-3-Clause", "pathspec": "MPL-2.0", "ruff": "MIT"}.get(name)
                or metadata.get("License"),
                license=metadata.get("License"),
                license_classifiers=[
                    c for c in metadata.get_all("Classifier", []) if c.startswith("License ::")
                ],
                requires_python=metadata.get("Requires-Python"),
                requires_dist=metadata.get_all("Requires-Dist", []),
                notices=notices,
                purpose="development-only CI tools, not runtime or wheel payload",
                obligations="retain applicable upstream copyright/license notices if redistributed",
                modified=False,
                upstream_project_urls=package["info"].get("project_urls"),
            )
            records.append(record)
    (OUT / "dev-tool-intake.json").write_text(json.dumps(records, indent=2) + "\n")
    print(
        json.dumps(
            [
                dict(
                    name=r["name"],
                    version=r["version"],
                    license=r["license_expression"] or r["license"] or r["license_classifiers"],
                    notices=len(r["notices"]),
                )
                for r in records
            ],
            indent=2,
        )
    )


def run(python: str, wheel_dir: Path | None) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [str(ROOT / "artifacts/m1-completion/extracted"), str(ROOT / "tests")]
    )
    if wheel_dir is not None:
        env["PYTHONPATH"] = os.pathsep.join([str(wheel_dir), str(ROOT / "tests")])
    commands = [
        [python, "-m", "ruff", "--version"],
        [python, "-m", "mypy", "--version"],
        [python, "-m", "pytest", "--version"],
        [python, "-m", "ruff", "format", "--check", "adapters", "tests", "tools", "typing_stubs"],
        [python, "-m", "ruff", "check", "adapters", "tests", "tools", "typing_stubs"],
        [python, "-m", "mypy", "--strict", "typing_stubs"],
        [python, "-m", "mypy", "--strict", "adapters/blender_nurbs", "--exclude", "testing"],
        [
            python,
            "-m",
            "pytest",
            "-q",
            "tests/test_curves.py",
            "tests/test_m1.py",
            "tests/test_m2_registry.py",
            "tests/test_m2_menus.py",
            "tests/test_m21_selection.py",
            "tests/test_m21_editing.py",
            "tests/test_m21_session.py",
            "tests/test_m21_pointer.py",
        ],
    ]
    checks: list[Check] = []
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
            Check(
                command=command,
                exit_code=result.returncode,
                status="pass" if result.returncode == 0 else "fail",
                output=result.stdout + result.stderr,
            )
        )
    report = dict(
        status="pass" if all(c["exit_code"] == 0 for c in checks) else "fail",
        python=python,
        checks=checks,
    )
    (OUT / "python-tooling.json").write_text(json.dumps(report, indent=2) + "\n")
    print(
        json.dumps(
            [
                dict(command=c["command"], status=c["status"], summary=c["output"][-1600:])
                for c in checks
            ],
            indent=2,
        )
    )
    if report["status"] != "pass":
        raise SystemExit(1)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["intake", "run"])
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--wheel-dir", type=Path)
    options = parser.parse_args()
    if options.action == "intake":
        intake()
    else:
        run(options.python, options.wheel_dir)


if __name__ == "__main__":
    main()
