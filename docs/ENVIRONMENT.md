# Environment inspection

Observed 2026-11-01, Windows 11 (reported build 26300), Europe/Berlin session.

The table below is the original planning observation, not the current build
inventory. The later Rust-first preflight found installed Rust tools outside PATH,
VS 2019 MSVC tools and Windows SDK files, and reverified Blender/Python. See
[M1 implementation plan](M1_IMPLEMENTATION_PLAN.md) for commands, versions and
unresolved binding setup. Current scene selection differs from the historical
baseline below; no correction or scene edit was performed.

| Item | Observation |
|---|---|
| Repository | C:/Projects/BlenderNURBS; initialized Git; master; no commits, files or remotes before planning |
| Git | 2.56.0.windows.4 |
| Shell Python | C:/Program Files/Python310/python.exe, Python 3.10.11 |
| pip | 23.0.1 for Python 3.10 |
| Shell packages | NumPy, SciPy, pytest, Hypothesis, geomdl, Ruff and mypy not importable |
| Native tools | cmake, ninja, cl, clang, gcc and blender not found on shell PATH; this does not prove absence elsewhere |
| Blender executable | C:/Program Files/Blender Foundation/Blender 5.2/blender.exe |
| Blender runtime | MCP reports Blender 5.2.3 LTS, bundled Python 3.13.13, AMD64; NumPy import discoverable |
| MCP | Connected; add-on 1.8, protocol 15 matches server; reports up to date |
| External assets | Libraries and generators disabled; telemetry consent false |
| Ancestor instructions | No AGENTS.md found at C:/, C:/Projects or repository root before creation |

No packages installed or native compiler configuration changed. Python environments are distinct: never install into the system or Blender Python implicitly. Select compatible tool versions in M1; test the actual bundled interpreter, not just the shell interpreter. Support for this installed Blender build is a target pending smoke tests, not an established release support claim.

## Live scene baseline

Scene contains Camera, Light and NURBS_Test_Curve; collections Collection and NURBS_TEST. Curve is active/selected in object mode. Current dimensions reported as approximately 6 x 5 x 2.74 Blender units (includes object display geometry effects).

Read-only spline inspection: NURBS, four control points, order 4 (degree 3), endpoint enabled, noncyclic; all coordinates finite and all weights 1.
Coordinates (x,y,z,w):
- (-2, 0, 0, 1)
- (-1, 1.5, 0.7351744174957275, 1)
- (1, -1.5, 0, 1)
- (2, 0, 0, 1)

The curve differs from the planar curve created in an earlier session. Treat the current scene as user-owned; no correction attempted.

A 1000-pixel viewport screenshot was captured through MCP and inspected in the conversation: selected curved geometry is visible near the origin, with camera and light present. The image is session evidence, not a repository artifact or a geometry certification. No scene edits, object creation, deletion, save or selection change were performed during this architecture inspection.

Only structural numerical checks were run. No evaluator, derivative, curvature, tolerance, performance or add-on installation tests exist yet. Git's initial log query correctly reported no commits; missing optional commands were discovery results, not successful build checks.
