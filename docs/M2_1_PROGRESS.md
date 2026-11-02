# M2.1 precision CV editor: P0/P1 implementation

2026-11-02. Owner explicitly approved: "Yes, begin M2.1 CV editor" after a question
specifying contracts and read-only CV inspection first, with PRs kept unmerged.
This supersedes the historical no-M2.1 instruction. It does not authorize merging,
G2 Align, Ball Corner or later surface milestones. Industry Compatible's blocked
Pick/Transform roots remain a documented M2.0 limitation.

Branch: dev/m2.1-cv-inspection, based on unmerged dev/m2.0-ui-foundation at 4e97624.
Lead /root retains live Blender ownership; implementation/tests use disposable
Blender processes. Existing owner planning changes and _TESTING/ remain untouched.
Local M2.1 planning reference was read, including architecture, boundaries and P0/P1
gates. This record is the current authorization/evidence source; the prior planning
packet is preserved as supplied rather than rewritten or represented as implemented.

## Current slice

P0 contracts and P1 read-only inspection: explicit CV workspace tool in Object Mode;
project authoritative native CVs, through-pick, hover, replace/add/remove selection,
primary index, overlap cycling, box selection, native-mm coordinate text, incident
hulls, per-entity edit visibility, and owned lifecycle/undo qualification.
The Palette and marking-menu pick.cv use one shared registry action. Tool activation
and selection are not undoable geometry commands. Only the M1 modeling actions still
publish native document data. Transform/Move and numeric editing remain disabled.

M1 Rust evaluator/domain, bindings, schema, tolerances and publication implementation
stay unchanged. No new dependency is introduced. Native values remain f64 millimeters.
Display projection uses Blender matrices/mathutils only as a display/hit-test boundary;
no projected or RNA float value is used to create authoritative geometry.

## Frozen read-only contracts

CVRef is entity_id + index, qualified by Snapshot(document ID, revision, exact native
base bytes, entity revisions and immutable native points/weights/full knots).
Topology comparison uses degree, CV count and exact f64 knot bits/order. Selection is
transient and not written into the document or .blend. It rebinds only for matching
document/topology; otherwise refs are dropped. Same revision does not replace exact
base comparison for future edits. Limits: 10,000 document CVs and 2,000 selected CVs;
exceeding a limit fails explicitly before replacing the selection.

Picking ranks projected native positions by screen distance, depth and stable ID/index.
It never reads cache spline coordinates. Through picking is explicit, and points behind
the camera/outside clip space are excluded. Markers are square; primary is a diamond;
colors/labels distinguish hover and selected refs. Exact coordinate text uses copied
native Python f64 values with round-trip representation, not RNA FloatProperty fields.

A box owns a short-lived modal controller; idle selection has no persistent modal.
Ctrl-Z during a box must tear down then pass the original keyboard event to native
history, with actual GUI proof. No shortcut synthesis. Scene/view/unit/payload loss,
file load and extension disable cancel owned resources. This host feasibility must
pass before future geometry gestures reuse the pattern.

## Later M2.1 stages

P2 adds a separately reviewed MIT Rust editing crate and additive binding API for
checked decimal f64 parsing, immutable drafts, selected-CV deltas/primary targets and
exact-base publication. P3 adds X/Y/Z mouse-axis and plane/view constraints with Rust
preview, followed by adversarial/performance and exact-ZIP acceptance stages.
No Python arithmetic or Blender object transforms will substitute for that editing
layer. The current read-only build is not a finished M2.1 editor or acceptance claim.

## Validation and review

Source validation passed on Blender 5.2.3 LTS / Windows x64: 56 Python tests,
Rust tests, formatting, Clippy, source boundaries, Ruff and strict typing. The
100-cycle registration test and unchanged M1 Blender create/save/reopen checks passed.
The disposable GUI run passed native-CV picking, additive/subtractive selection,
overlap cycling, box commit/cancel, eligibility, one-step undo during a box and exact
redo. Native 6000.001 mm f64 bits and visible round-trip text were checked; changing
display cache points did not change picking or native bytes. Screenshots were inspected.
Reports/screenshots: artifacts/m2.1-p1. No user installation or scene was changed.

Candidate: Prototype 0.3.0 inspection, a separate review build. Disable the previous
extension and restart Blender before installing the new ZIP, because Windows can keep
the old native DLL loaded. Enable the NURBS input profile, then Pick > CV inspection
(read only). Click replaces, Shift-click adds, Ctrl-click removes; repeated clicks
cycle overlaps. B starts through-box selection; Escape cancels or leaves the tool.
The Palette shows native-mm coordinates and transient entity eligibility controls.

Limitations: scripted default-profile qualification; physical mouse/keyboard, DPI,
multiple windows and alternate-keymap matrices are not fully qualified. Industry
Compatible retains the M2.0 Pick/Transform conflict limitation. Selection is transient,
Object Mode only, through-pick rather than occlusion-aware; 10,000 document / 2,000
selected CV limits apply. No coordinate edit, Move, Rust draft transaction or full
M2.1 acceptance is claimed. PRs stay unmerged.


## Subsequent native step

Owner requested the next step after this inspection delivery. P2a is tracked on
separate branch dev/m2.1-native-edit-drafts; see [native editing contracts and evidence](M2_1_NATIVE_EDITING.md). It adds private Rust drafts and an additive binding,
without enabling Move/numeric editing in the 0.3.0 inspection ZIP. Both prior PRs
remain unmerged.

## Numeric session continuation

After the owner resumed following a laptop restart, the next numeric UI/session step
is tracked on dev/m2.1-numeric-preview. See [numeric preview workflow and contracts](M2_1_NUMERIC_PREVIEW.md). The separate 0.4.0 candidate enables explicit numeric edits;
0.3.0 remains the historical read-only inspection build. Mouse-axis movement remains
unimplemented, and PRs remain unmerged.

## Constrained mouse step

Owner requested the next step after 0.4.0. Branch dev/m2.1-constrained-move adds
explicit Move with latched mouse X/Y/Z and keyboard axis/plane constraints. See
[Move workflow, native guards and qualification](M2_1_CONSTRAINED_MOVE.md).
This remains a review candidate with handles/snapping and acceptance matrices
pending. Existing PRs remain unmerged.
