# M2.1 P3a: constrained CV Move

Owner explicitly requested the next step after the 0.4.0 numeric editor. This is
within approved M2.1; no merge or later surface milestone is authorized. Branch
`dev/m2.1-constrained-move` is stacked on unmerged PR #5. Lead /root retains live
Blender ownership; all trials use disposable scenes/processes and preserve the
owner's scene, installation and unrelated repository changes.

## Prototype 0.5.0 workflow

Disable the previous extension, restart Blender, then install the new ZIP. Pick
one or more CVs, then choose Transform > Move in the Palette or Ctrl+Shift+MMB
Transform marking menu. The menu release cannot start a move. An explicit Move
workspace tool retains selection; it does not move Blender objects/cache geometry.

In Move, unmodified LMB/MMB/RMB drags latch document X/Y/Z at press. Cross the
4-logical-pixel threshold to preview; release the same button commits once. RMB is
Z here and never cancels its own drag. Esc cancels and consumes held releases before
returning to idle; a bounded 0.5-second drain handles missing releases. Outside a
held gesture, wheel/modified navigation stays native. Pick mode keeps native MMB.

G invokes a separate keyboard profile: initial view plane through the native primary
CV; X/Y/Z selects a document axis, Shift-X/Y/Z selects YZ/XZ/XY respectively. Constraint
changes recompute from the original immutable base. Enter or an explicit LMB click
confirms; Esc/RMB cancels the keyboard profile. Mouse XYZ never changes its latched
axis because an axis key was pressed. Esc while Move idle returns to CV Pick.

The committed curve/CV hull stays visible and a magenta sampled ghost is private.
Invalid latest pointer geometry keeps any last good ghost red/stale and prevents
commit. Nearly parallel views are rejected with advice to change view or use the
existing numeric editor. Numeric fields remain available while Move is idle. View,
units, payload, eligibility or context loss cancels without overwriting newer data.
Native undo during a drag tears down first and passes the original event once;
no shortcut synthesis. Saving cancels the private drag and stores committed bytes.

## Native and transaction contract

The new standalone editing pointer module receives the captured f64-promoted Blender
world-BU-to-clip matrix, logical viewport dimensions and mm/BU factor. Rust inverts
and checks it, unprojects rays, derives constraints and calls the existing immutable
CV translation. There is no authoritative Python/mathutils transform arithmetic.
Pointer precision inherits the captured view's precision and pixel granularity;
use typed mm input for exact targets. All M1 geometry/kernel/domain, schema, tolerance
budgets, old API methods and publication semantics remain unchanged.

Axis movement uses the closest ray/axis construction; planes use ray intersection
through the native primary pivot. Total current-minus-start displacement is evaluated
from the immutable base, never accumulated. Excluded axis/plane components retain
exact bits. Captured primary must be inside clipping; forward-ray, finite, overflow,
nonzero-underflow and resolution checks reject instead of silently clamping.
New interaction guards (not kernel tolerances): squared sine <=1e-8 for ray/axis,
absolute normalized plane dot <=1e-8, two-sided matrix inverse residual <=1e-8,
and infinity-norm matrix condition estimate <=1e12. These bounds define the currently
admitted view envelope and have explicit rejection tests.

One owned modal exists only while a drag/keyboard move/drain is active. Motion is
coalesced to the latest pointer at <=60 preview evaluations/second; confirmation
synchronously flushes the newest endpoint and samples/range-checks it. One unchanged
M1 exact-envelope publication follows only after exact base/context checks. No-op
and cancellation add no geometry undo. Native draft/candidate bytes remain private
until publication. Cleanup warnings retain committed-with-warning semantics.
Load/save/undo/redo and extension teardown close owned sessions/timers. No global
shortcut is added; the tool owns its contextual keymap. Future handle variants,
rotation/scale and surface tools remain visibly disabled. Industry Compatible's
M2.0 blocked Pick/Transform root limitation is retained.

## Evidence and remaining work

Evidence: artifacts/m2.1-move and artifacts/prototype-0.5.0-move. Final reports contain
source/wheel/ZIP hashes and actual results. Native analytic orthographic/pinhole tests,
independent Decimal-100 determinant/Cramer reference and one-versus-1,000-event
checks qualify pointer math separately from unchanged M1 evaluator budgets. GUI
trials cover all buttons, seven keyboard constraints, native history, same-revision
external branches, cross-entity selection, navigation and persistence/teardown.

The initial comparison with Blender's float ray helper differed by 0.0793 mm in a
perspective fixture; the failed trial is retained. An independent Decimal-100
reference adjudicates the f64 matrix path. This is a pointer/reference qualification,
not a change to M1 numerical budgets or a claim of typed-input accuracy for a mouse.
The corrected native-pivot Decimal comparison observed 2.46e-10 mm residual in the
source fixture. The float helper does not meet the initial 0.02 mm observation;
it is retained as inconclusive for exact reference use, not relabeled as passing.
Final measured residuals and comparison status are in perspective-oracle.json.

Preview CPU measurements are observations for the small scripted fixture, not
end-to-end latency or 60 Hz certification. Handles/manipulators, snapping, physical
input/DPI/multiwindow/quad-view and alternate-keymap/performance matrices remain
unqualified/deferred. This is P3a, not full M2.1 acceptance or owner approval of a
finished editor. Independent owner review is pending and all PRs remain unmerged.
