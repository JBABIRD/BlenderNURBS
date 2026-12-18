# Surfcore Surfacing

Open-source NURBS surfacing for Blender 5.2, in the style of Autodesk Alias: the same palette, tool
names, option defaults, picking and mouse behaviour, so that Class-A style modelling works in Blender
like in Alias. Alias is used only as a reference (results compared side by side); no Alias code or
files are part of this project.

Status: v0.441.0, Windows x64 and macOS (Apple silicon, built on Windows; a user reports that it works on a Mac). Many tools are compared with Alias 2027.1 result by result (CVs,
knots, degrees and spans read from both programs; the reference values are in `alias_check/`).

- **Curves:** CV / EP, keypoint curves (lines, arcs, circles, rectangles ...), sketch, text, curve
  on surface; blend curve (degree 1 to 7, G0–G3) and freeform curve blend; offset (connected curves,
  blends, cusps, curves on surface); fillet, trim (Geometry / Range, projected cutters), section,
  rebuild, fit, duplicate, project tangent, stretch, transform curve, edit points.
- **Surfaces:** rail, skin, profile, draft, extrude, revolve, square, multi blend (3 to n sides),
  surface fillet (constant and variable), bridge fillet, symmetric fillet, ball corner, fillet and
  tube flange, freeform and profile blend, panel gap, tubular offset, stitch and seam.
- **Surface and object edit:** trim surface as in Alias (projection, intersection, Keep / Discard /
  Divide), untrim, trim convert, intersect, project, surface offset (walls, continuity, explicit
  control), extend, rebuild, align, attach / detach, planarize hull, geometry mapping, arrays,
  shell stitch and shell booleans, place, mirror.
- **Evaluation:** continuity, deviation, curvature combs, zebra, isophotes, iso-angle, orientation,
  curvature evaluation and draft angle shades, gap check, locators, mass properties.
- **Mesh palette:** NURBS to mesh, cut, merge, project, collar, patch, bridge, edge
  reconstruction, positioning, cloud to mesh.
- **Exchange:** IGES / STEP import; IGES export with levels, groups, colours and shells as B-rep. Alias `.wire`
  import and export on Windows through an installed Alias (2027.1 or newer) and its licence, with
  layer folders, subfolders and layers as collections in collections; files saved by the
  Learning Edition cannot be imported (Autodesk's interface refuses them). Only need the file formats? **Surfcore Exchange**
  (`surfcore_exchange-*.zip`) imports and exports them without the tools: [its README](blender_addon/surfcore_exchange/README.md).
- **Working like Alias:** the palette, marking menus, picking while a tool waits, mouse transforms,
  snapping, Controls ON/OFF, status-bar prompts, a floating Tool Options window.

The full list with status is in [docs/alias-tool-catalogue.md](docs/alias-tool-catalogue.md); the
status of every tool as cards, green (built and checked against Alias) to red (not built), is in
[docs/tool_status.md](docs/tool_status.md), regenerated for every release.

[![tool status](docs/status/summary.svg)](docs/tool_status.md)

## Layout

| Folder | Contents | Licence |
|---|---|---|
| `surfcore/` | Rust NURBS core, no dependencies: evaluation, fitting, surfaces, trimming, fillets, IGES / STEP reading, IGES writing; tests in `surfcore/tests/` | Apache-2.0 |
| `surfcore-py/` | PyO3 bridge (`surfcore_py`) between the core and Python | Apache-2.0 |
| `blender_addon/surfcore_surfacing/` | The Blender extension | GPL-3.0-or-later |
| `blender_addon/surfcore_exchange/` | Surfcore Exchange, import and export only: what differs from the extension; `dev/release.py` adds the shared modules when it packages it | GPL-3.0-or-later |
| `surfcore-wire/` | Helper program for Alias `.wire` files; links the interface of the installed Alias at run time, contains none of it. Building it needs an installed Alias | Apache-2.0 |
| `dev/` | Smoke tests run inside Blender, trim-region tests, UI test drivers | GPL-3.0-or-later |
| `alias_check/` | Reference values recorded in Alias, IGES test parts | |
| `docs/` | Tool catalogue, gap analysis, security review | |

## Build

1. Rust toolchain and the Visual Studio build tools (Windows).
2. `build_release.cmd`: runs the Rust tests, builds the bridge and copies it to
   `blender_addon/surfcore_surfacing/surfcore_py.pyd`.
3. Zip the files of `blender_addon/surfcore_surfacing/` (at the zip root) and install the zip in
   Blender (Edit > Preferences > Get Extensions > Install from Disk). For Surfcore Exchange add the modules listed as
   `SHARED` in `dev/release.py` and the native core to the files of `blender_addon/surfcore_exchange/`.
4. For macOS (Apple silicon; Blender 5 runs on no other Mac): `python dev/build_macos.py` builds
   `surfcore_py.abi3.so` on Windows, Linux or a Mac (needs uv and `rustup target add aarch64-apple-darwin`).
5. In Blender, run `dev/smoke_test.py` and `dev/smoke_test_mm.py` in the Python console or text editor;
   both must report 0 failed.

## Security

The add-on has no network access, runs no code from data, and checks imported files (the IGES / STEP
readers are fuzz-tested). See [SECURITY.md](SECURITY.md) and the
[security review](docs/security_review_2026-11-25.md). Please report vulnerabilities privately through
GitHub's "Report a vulnerability".

## Contributing

Contributions are welcome. Every tool should behave like the Alias tool of the same name: compare in
Alias where possible, keep Alias' option defaults, and add a check to `dev/smoke_test.py`.
