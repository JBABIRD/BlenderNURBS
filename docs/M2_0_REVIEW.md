# Prototype 0.2.2: M2.0 owner review candidate

2026-11-02. Implementation authorized by the owner's current work request.
Status: owner-confirmed functionality (2026-11-02); full F-01–F-10 acceptance and independent review pending.
Do not merge, tag a release, or begin M2.1 from this packet.

Owner-confirmed 0.2.2 functionality; right-select and foreign-conflict GUI trials also pass.
Industry Compatible remains partial (Pick/Transform blocked, Display verified).
The confirmed runtime/ZIP is unchanged. Owner confirmation and remaining gates: [M2_0_ACCEPTANCE.md](M2_0_ACCEPTANCE.md).

## Release-to-close patch (0.2.2)

The owner explicitly approved replacing native pies with custom release-to-close
menus. The default NURBS profile now opens a public GPU/modal menu instead of a
Blender popup. No competing native popup is open and no simulated input/OS hook is
used in production. Palette commands and native fallback menu definitions remain.

Hold Ctrl+Shift and press LMB/MMB/RMB for Pick/Transform/Display. Releasing either
Ctrl or Shift closes the menu without selecting anything. The initial mouse release
is consumed and never selects an item. To execute an enabled command, release the
opening button, keep Ctrl+Shift held and explicitly click the item. Tab then Enter
is also available after the opening release. Disabled tools show a reason; Pick and
Transform tools are still future work. Only the existing M1 Display Refresh leaf
executes in these three roots. The Palette still offers the four M1 fixture variants.

The short-lived controller owns one draw handler and one timer while a menu is open.
Cancellation hides the drawing immediately and drains owned mouse releases for up
to 0.5 seconds; timeout only cancels. Esc, non-invoking secondary presses, sidebar
entry, delivered window deactivation, mode/scene/area/viewport-bound changes, file
load and extension disable cancel safely. One shared registry action dispatches at
most once, after the menu resources are removed. No geometry draft exists here.

Menu placement reserves the sidebar/toolbar and clamps the center without changing
sector order. Edge clamping is labeled. Very small viewports decline with a Palette
message; there is no claim of all-DPI/tiny-viewport compatibility. GPU depth/blend
state is restored. Root labels use public font metrics. The original rendering is
project code; no Alias artwork/code/assets are copied.

Checks: 19 pure ownership/event tests include 100 traces per button family; GUI
trials cover 20 openings/root with both release orders and no click-through/native
byte/selection/view changes. Additional real GUI events check exactly-once enabled
confirmation, disabled items, Escape, delivered deactivation, sidebar entry, edge
placement, active-menu disable/re-enable, ordinary orbit parity and native dolly
outside the profile. These are scripted events, not supervised physical-device or
OS Alt-Tab acceptance. Missing OS release/focus notifications cannot be guaranteed;
physical-device, alternate-keyconfig, all-DPI/themes and independent review remain
pending. Blind flick/release-to-select and M2.1 geometry remain unimplemented.

## Historical owner-feedback patch (0.2.1)

The owner's recording showed a LINE fixture in the Outliner but no readable viewport
curve. Read-only inspection confirmed an existing native line from -2200 to 2200 mm,
visible objects, Metric units and a view distance of about 18.388. The original
beveled preview became subpixel under the red X-axis grid overlay. Earlier visual
fixtures used closer views and object-color shading, so they missed this normal-view
failure. This was a preview defect, not a failed native document transaction.

An additional cyan 3-pixel in-front overlay now draws the same sampled Rust curve.
It respects host overlay visibility and hidden/local-view objects, owns one public
SpaceView3D draw handler and restores changed GPU depth/blend state. It writes no
scene data or native bytes and captures no input. The width is a display style;
physical geometry and tolerances stay unchanged. It is not a depth/occlusion analysis.
The existing M1 display/cages and rendering geometry remain available unchanged.

In 0.2.1, native pie menus stayed open after Ctrl+Shift release. Version 0.2.2
replaces them with the explicitly approved custom controller described above. Pick/Transform and future geometry commands remain disabled.
Only four preset test curves (Line/Arc/Nonplanar/Repeated) can be created; drawing new
curves or editing their CVs is outside this foundation.

The new m2_visibility.py check reproduces the default Solid/grid failure at the
recorded zoom, captures before/after/hidden images, verifies unchanged native bytes,
object matrices and selection, tests hidden-curve behavior, and cycles the owned draw
handler 100 times. See artifacts/m2.0-feedback/visibility.json and captures.
No user scene or installed extension was altered during diagnosis.

## Behavior

The NURBS sidebar contains all observed top-level categories, in the requested order:
Pick, Transform, Paint, Curves, Curve Edit, Object Edit, Surfaces, Surface Edit,
Subdivision, Mesh, View, Construction, Locators, Evaluate. Expand categories for
commands, nested fixture variants and options. The fixture parent opens a fixture options dialog; variant buttons dispatch a fixed fixture kind. Future Move profile
choices are displayed as metadata, with disabled X/Y/Z entries. They cannot move CVs.

Only existing M1 Create Fixture and Refresh Display commands execute. Disabled tools
show their reason and cannot dispatch, including through direct operator calls. The
catalogue is a bounded original inventory, not a complete list of every Alias tool.
Category names and mouse chords are owner-supplied behavioral observations. No Alias
artwork, icons, implementation or geometry is distributed. Referenced chat recordings
were not used to infer unobserved release/flick behavior; no screenshot files were
available in the repository (the existing _TESTING/1.blend was left untouched).

Select **Enable marking-menu profile** to opt into the Object Mode workspace tool.
Ctrl+Shift+LMB/MMB/RMB opens the custom Pick/Transform/Display menus. Choose Blender
Select to exit. Ordinary navigation bindings are inherited; the exact MMB chord
replaces Blender dolly only in the active profile. No global mouse keymap is installed.
Foreign/user conflicts detected on registration leave affected chords unbound;
conflicts added afterward are checked again at invocation and pass through. Such
conflicts require disabling/re-enabling after removal to reinstall omitted bindings.
M1 commands remain accessible through the Palette and Blender operator search.

The pure immutable catalogue lives in tool_registry.py within the packaged adapter so
it can ship without a second Python package. It imports no bpy/mathutils/GPU/native
extension. Panels and pies resolve the same action IDs; the dispatcher uses a fixed
M1 allowlist and validates options again. Its undoable wrapper groups nested M1
publication into one history action so redo replays the same registry request. No new dependency or geometry schema.

## Install and use the candidate

Use Windows x64 Blender 5.2 (tested: 5.2.3 LTS / CPython 3.13.13). In Preferences >
Get Extensions > menu > Install from Disk, select the intact Prototype 0.2 ZIP.
Disable an earlier manually loaded adapter first; this candidate shares the Prototype
0.1 extension ID and is an experimental update. Restart Blender for native DLL updates.
Use a disposable scene, Object Mode, Metric units and scale 1.0. Open N > NURBS.
The native wheel is bundled; offline installation requires no Rust or pip.

Rust f64 millimeters remain authoritative. Display geometry is approximate and cannot
be edited as NURBS. M1 limitations, tolerance budgets, transaction behavior and unit
policy remain. This UI does not implement selection/CV editing, transform, surfaces,
Align G2, Ball Corner, display modes or later tools.

## Verification and limits

Local check logs and screenshots are under artifacts/m2.0. Checks include unchanged
Rust/domain tests, formatting/Clippy, source boundaries, Ruff, strict mypy including
first-party Blender stubs, all 17 M1 Python tests plus 8 registry tests, Blender M1
create/undo/redo/transaction/save and fresh-process reopen, 100 registration/teardown
cycles, foreign-conflict detection and exact owned-keymap count restoration.
The Rust crates, bindings and original M1 test files remain unchanged.

m2_gui.py runs actual public Blender event simulation in a separate factory process;
it logs the root/button and checks selection/view preservation after release/Escape
sequences. It also checks shared M1 dispatch with one undo/redo, fixture variants and
an options-dialog screenshot. Direct execute calls do not certify popup input routing.
See gui.json for the actual outcome; no supervised-trial claim is made.

Known failed development runs: a startup splash swallowed the first Pick event;
a later runtime conflict check mistook owned workspace-tool bindings for foreign
entries and allowed click-through. Splash disabling and owned-binding exclusion fix
those causes. The latter failed JSON and capture remain in the evidence folder.
Regression coverage now checks both foreign and owned bindings explicitly. A later
scripted redo check omitted Blender's explicit undo flag; the final test uses the
established M1 protocol. The dispatcher owns its undo lifecycle and options dialog
to support one grouped history action. The failing report is retained.

Pending acceptance: supervised physical-device trials; alternate keyconfigs and
right-select; focus/Alt-Tab/window/area loss; edge placement and DPI/narrow-width
walkthroughs; timing measurements; ordinary navigation comparison across profiles;
independent review. The release-to-close menus are an adaptation. Exact Alias flick/release-to-select
parity, blind marking strokes and OS-wide focus guarantees remain unsupported.

## Reproduce

Run pytest tests/test_m2_registry.py using the reviewed development environment.
Use Blender --background --factory-startup --python-exit-code 1 with
adapters/blender_nurbs/testing/m2_foundation.py for host lifecycle checks, and
m2_m1_regression.py -- create then -- reopen for unchanged M1 integration fixtures.
The GUI runner requires --factory-startup --enable-event-simulate --python
adapters/blender_nurbs/testing/m2_gui.py in a new process with isolated BLENDER_USER_*
and TEMP/TMP directories. It modifies only that disposable factory scene and exits.

Run tools/package_m2.py after committing runtime source. It packages that commit's
source with the existing frozen M1 Windows wheel, licenses, notices and SHA-256
provenance; it rejects uncommitted runtime edits or Rust/binding baseline changes.
The generated archive is a review candidate, not an accepted release.
