# Surfcore Surfacing

Open-source NURBS surfacing for Blender 5.2, in the style of Autodesk Alias: the same palette, tool
names, option defaults, picking and mouse behaviour, so that Class-A style modelling works in Blender
like in Alias. Alias is used only as a reference (results compared side by side); no Alias code or
files are part of this project.

Status: v0.120.0, Windows x64. Tools include curves (CV / EP, keypoints, sketch, curve on
surface, edit, align G0–G3), surfaces (rail, skin, draft, extrude, revolve, square, multi blend,
fillets, flange, tube, panel gap ...), surface edit (trim / untrim / trim convert as in Alias,
intersect, project, offset, extend, rebuild), evaluation (continuity, curvature, zebra, gap check,
deviation), IGES / STEP import, IGES export with structure, marking menus. The full list with status
is in [docs/alias-tool-catalogue.md](docs/alias-tool-catalogue.md); the status of every tool as cards, green
(built and checked against Alias) to red (not built), is in [docs/tool_status.md](docs/tool_status.md),
regenerated for every release.

[![tool status](docs/status/summary.svg)](docs/tool_status.md)

## Layout

| Folder | Contents | Licence |
|---|---|---|
| `surfcore/` | Rust NURBS core, no dependencies: evaluation, fitting, surfaces, trimming, fillets, IGES / STEP reading, IGES writing; tests in `surfcore/tests/` | Apache-2.0 |
| `surfcore-py/` | PyO3 bridge (`surfcore_py`) between the core and Python | Apache-2.0 |
| `blender_addon/surfcore_surfacing/` | The Blender extension | GPL-3.0-or-later |
| `dev/` | Smoke tests run inside Blender, trim-region tests, UI test drivers | GPL-3.0-or-later |
| `alias_check/` | Reference values recorded in Alias, IGES test parts | |
| `docs/` | Tool catalogue, gap analysis, security review | |

## Build

1. Rust toolchain and the Visual Studio build tools (Windows).
2. `build_release.cmd`: runs the Rust tests, builds the bridge and copies it to
   `blender_addon/surfcore_surfacing/surfcore_py.pyd`.
3. Zip the files of `blender_addon/surfcore_surfacing/` (at the zip root) and install the zip in
   Blender (Edit > Preferences > Get Extensions > Install from Disk).
4. In Blender, run `dev/smoke_test.py` and `dev/smoke_test_mm.py` in the Python console or text editor;
   both must report 0 failed.

## Security

The add-on has no network access, runs no code from data, and checks imported files (the IGES / STEP
readers are fuzz-tested). See [SECURITY.md](SECURITY.md) and the
[security review](docs/security_review_2026-11-25.md). Please report vulnerabilities privately through
GitHub's "Report a vulnerability".

## Contributing

Contributions are welcome. Every tool should behave like the Alias tool of the same name: compare in
Alias where possible, keep Alias' option defaults, and add a check to `dev/smoke_test.py`.
