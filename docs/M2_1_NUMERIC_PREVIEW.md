# M2.1 P2b: numeric fields and private curve preview

Owner requested continuation after restarting the laptop. Prior M2.1 authorization
and the next numeric/session/preview step remain active; no merge is authorized.
Branch dev/m2.1-numeric-preview is stacked on unmerged native-draft PR #4. Lead
/root retains live Blender ownership. All checks use disposable scenes/processes;
no owner installation or scene is changed. Original planning documents and unrelated
owner edits are preserved.

## User workflow

Prototype 0.4.0 is an experimental numeric CV editor for Windows Blender 5.2.
Disable the previous extension and restart Blender before installing this ZIP:
Windows can retain a loaded native DLL. Select Pick > CV inspection (read only),
pick the CVs, then Begin numeric CV edit at the top of the NURBS Palette. The Pick
label describes selection; the explicit numeric session is the geometry edit action.
Collapse the old Precision NURBS M1 panel if more room is needed.

Relative delta translates the selected CVs by entered millimeters. Primary target
moves the selection by the primary CV target, assigning the primary directly in Rust.
Blank components are unchanged. Decimal/scientific ASCII text only; no units or
expressions. Enter/field confirmation updates the preview; Apply is the one geometry
commit. Original cyan curves and committed CV markers/hulls remain visible; the
magenta curve is a private sampled ghost. Draft coordinates show copied native f64
round-trip values, never RNA float geometry. Invalid latest input retains the last
good ghost in red, says STALE PREVIEW and blocks Apply. Cancel discards the session.

Selection, box picking and marking menus are locked while numeric editing owns the
selection. Navigation is not captured: view/context/unit changes cancel the numeric
session. Escape from a text field first belongs to Blender's text editor; use Cancel
for explicit session cancellation. Escape in the viewport leaves the CV tool and
cancels the session. No mouse-axis drags or object transformations are enabled.

## Contracts and integration

cv_session.py is a pure native-backed typed session reducer, colocated with the
existing pure adapter selection registry to avoid a second embedded package root.
It imports no Blender API and performs no authoritative coordinate arithmetic.
Intent is immutable; every update calls Rust against immutable base data. A failed
latest field/sample invalidates Apply. Confirmation flushes the current field strings
synchronously, resamples/range-checks the latest draft, compares exact native base
bytes, then delegates to the unchanged M1 expected-envelope publication. No-change
returns CANCELLED to avoid a geometry undo entry; success ends the owned session.
Cleanup warnings after publication are reported as committed-with-warning.

One global owner holds window/area/region/scene/view-layer, view matrix/region size,
units, exact scene envelope, native bytes and CV selection. Selected entities must
remain visible/eligible. A persistent main-thread watchdog checks the context;
load/undo/redo/save-pre invalidate sessions before RNA/history replacement. Teardown
removes properties, handlers, timers and ghost buffers idempotently. No permanent
modal operator or shortcut synthesis is used. Saving cancels the private preview;
only committed bytes enter the .blend.

Settings use WindowManager StringProperty/EnumProperty with SKIP_SAVE. Native Rust
CV edit drafts/evaluation are reused unchanged from P2a. Geometry, schemas, M1 tests,
M1 transaction/publication and the f64/mm baseline remain unchanged. The additive
editing wheel is pinned by SHA256 and exact native-source baseline in the new package
recipe; old 0.2.2/0.3.0 package guards remain intact. No new external dependency.

## Validation and limits

Reports, inspected actual Blender screenshots, retained failed runs and packaging
checks live under artifacts/m2.1-numeric and artifacts/prototype-0.4.0-numeric.
Final statuses/counts and package provenance are recorded in review-evidence.json.
Local tests include pure session invalid/latest/cancel/stale/no-op cases, the frozen
Rust suite and 10 editing contracts, full Python/style/types/boundary checks, M1
Blender integration, actual numeric entry, stale-preview display, Apply, cancel,
one native undo/redo and no extra undo on cancel/no-op, save/reopen, failure injection
and resource teardown. Screenshots distinguish original and private ghost paths.

This is numeric P2, not finished M2.1 acceptance. P3 constrained mouse movement,
manipulators, physical-input/DPI/multiwindow qualification, extensive performance
budgets and the alternate-keymap matrix remain later. Industry Compatible retains
the documented M2.0 blocked Pick/Transform roots. Through selection and existing
10,000 document / 2,000 selected CV limits remain. Preview sampling is the unchanged
M1 finite 128-segments-per-nonzero-span policy, not certified tessellation. Independent
owner review remains pending and all PRs stay unmerged.
