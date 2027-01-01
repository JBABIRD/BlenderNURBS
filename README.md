# Surfcore Surfacing

Open-source NURBS surfacing for Blender 5.3 and 5.2, in the style of Autodesk Alias: the same palette, tool
names, option defaults, picking and mouse behaviour, so that Class-A style modelling works in Blender
like in Alias. Alias is used only as a reference (results compared side by side); no Alias code or
files are part of this project.

Status: v0.499.0, Windows x64 and macOS (Apple silicon, built on Windows; a user reports that it works on a Mac). Many tools are compared with Alias 2027.1 result by result (CVs,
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
  shell stitch and shell booleans, place, mirror, soft proportional modification, twist / bend /
  lattice / conform rigs, query edit, history visualizer, information window, duplicate object.
- **Evaluation:** continuity, deviation, curvature combs, zebra, isophotes, iso-angle, orientation,
  curvature evaluation and draft angle shades, gap check, locators, mass properties, angular
  deviation, deviation table, cross section editor, contour / horizon / highlight / curvature curves.
- **Advanced switches and variants:** flip between versions of a part or whole models, and connect several switches to one
  button or key ([more below](#advanced-switches-and-variants)). **Shader Library:** 78 automotive materials to click or drag onto surfaces.
- **Fill Surface:** one smooth surface for a hole with any number of sides, G0, G1 or G2 at each edge, with guide curves and as few CVs
  as the tolerances allow.
- **Finished parts:** pick the whole B-side of a part with one click, unify all normals of an object, and check it for gaps,
  kinks and curvature (G0 to G3), mini edges, duplicates and inversions (shallow hollows) against the limits of a phase.
- **Design Helper:** the lines of the pedestrian rules on a car's front, live on the model: bonnet side line, wrap around distances,
  bumper lines and head areas; the pendulum test (mm until it touches a lamp or the bonnet), the angles in which lamps have to be seen,
  and areas that suit a corner radar. A design aid, no proof of approval.
- **Mesh palette:** NURBS to mesh, cut, merge, project, collar, patch, bridge, edge
  reconstruction, positioning, cloud to mesh.
- **Exchange:** IGES and STEP import and export with layers, groups, names, colours and shells. STEP (AP242 / AP214) keeps
  groups in groups, and collections in collections through the layers' names; no Alias needed.
  Only need the file formats? **Surfcore Exchange**
  (`surfcore_exchange-*.zip`) imports and exports them without the tools, with switches (Variants) and the Shader Library: [its README](blender_addon/surfcore_exchange/README.md).
- **Working like Alias:** the palette, marking menus, picking while a tool waits, mouse transforms,
  snapping, Controls ON/OFF, status-bar prompts, a floating Tool Options window.

The full list with status is in [docs/alias-tool-catalogue.md](docs/alias-tool-catalogue.md); the
status of every tool as cards, green (built and checked against Alias) to red (not built), is in
[docs/tool_status.md](docs/tool_status.md), regenerated for every release.

[![tool status](docs/status/summary.svg)](docs/tool_status.md)

## Advanced switches and variants

An advanced switch solution for versions and variants of a model, more than showing and hiding objects:

- a switch shows one of its children at a time, in the view and in renders: versions of a part, or whole models;
- switches work inside switches;
- Variant Sets connect several switches, and materials if wanted, to one button or key;
- New Version copies the shown version with its construction history, so that each one can be changed on its own;
- an IGES or STEP export of what is visible writes the shown versions only;
- everything is stored in the .blend file.

In Surfcore Surfacing and in Surfcore Exchange.

In Surfcore Surfacing the button **Variants** at the top of the sidebar tab Surfacing opens the panel (**Shaders** beside it the Shader Library).
A version of several surfaces is grouped first (Edit > Group): each picked object or group becomes one state.

| Command | What it does |
|---|---|
| Create Switch | The picked objects or groups become the states of a switch |
| Click on a state | Shows this version and hides the others; the arrows go to the previous or next one |
| !All, !None, !Next, !Previous | All versions, none, the next or the previous one |
| Set as Default, Defaults | The state a switch goes back to; Defaults sets all switches back at once |
| New Version | A copy of the shown version as a further state, with its construction history (Surfcore Exchange has none) |
| Variant Sets | A set keeps a state for every switch, and materials if wanted: one click brings the combination back |
| Hotkey | A key for a state or a set, stored in the file |
| Export | Visible writes the shown versions, All writes every version |

Example: a switch for the bumper and one for the wheels; the set "Base" shows the base bumper with 18 inch wheels, the set "Performance" the performance
bumper with 20 inch wheels.

## Layout

| Folder | Contents | Licence |
|---|---|---|
| `surfcore/` | Rust NURBS core, no dependencies: evaluation, fitting, surfaces, trimming, fillets, IGES / STEP reading and writing; tests in `surfcore/tests/` | Apache-2.0 |
| `surfcore-py/` | PyO3 bridge (`surfcore_py`) between the core and Python | Apache-2.0 |
| `blender_addon/surfcore_surfacing/` | The Blender extension | GPL-3.0-or-later |
| `blender_addon/surfcore_exchange/` | Surfcore Exchange, import and export only: what differs from the extension; `dev/release.py` adds the shared modules when it packages it | GPL-3.0-or-later |
| `surfcore-wire/` | Import and export of Alias `.wire` files through an installed Alias; not part of the add-ons since v0.442.0 ([README](surfcore-wire/README.md)) | Apache-2.0 (helper program), GPL-3.0-or-later (Python) |
| `dev/` | Smoke tests run inside Blender, trim-region tests, UI test drivers | GPL-3.0-or-later |
| `alias_check/` | Reference values recorded in Alias, IGES test parts | |
| `docs/` | [Release notes](docs/release_notes.md), tool catalogue, gap analysis, security review | |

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

Each package in `releases/` has its checksum (`.sha256`) and the list of its software parts (`.cdx.json`, SBOM in the CycloneDX format)
beside it. GitHub also builds the packages from this source at every push (`.github/workflows/build.yml`).

The add-on has no network access, runs no code from data, and checks imported files (the IGES / STEP
readers are fuzz-tested). See [SECURITY.md](SECURITY.md) and the
[security review](docs/security_review_2026-12-30.md). Please report vulnerabilities privately through
GitHub's "Report a vulnerability".

## Contributing

Questions, bug reports and ideas: [issues](https://github.com/JBABIRD/BlenderNURBS/issues), in English or German.
Contributions are welcome; how changes, tests and pull requests work is in [CONTRIBUTING.md](CONTRIBUTING.md).
