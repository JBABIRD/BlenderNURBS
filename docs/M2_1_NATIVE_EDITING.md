# M2.1 P2a: standalone native edit drafts

2026-11-02. Owner approved M2.1 and then requested the next step after the
P0/P1 inspection candidate. This record supersedes the supplied planning packet's
historical PROPOSED/no-implementation wording for this bounded native layer.
Branch dev/m2.1-native-edit-drafts is stacked on unmerged PR #3. No merge is authorized.
Lead /root retains live Blender ownership; all integration uses disposable processes.

## Implemented contract

New MIT std-only nurbs-editing crate depends only on the unchanged M1 domain/kernel.
Existing kernel/domain, schema, thresholds, publication and M1 tests remain frozen.
Binding changes are additive registration/dependency plus a new editing module;
existing classes, methods and error mappings are unchanged. No new external dependency.

CvEditBase accepts exact native document bytes, ordered unique (entity_id, index)
references and a primary that belongs to the selection. It copies validated immutable
base data. Limits are 10,000 CVs in the whole document and 2,000 selected CVs; references,
duplicates and bounds are checked. Bytes imply the document/revision/entity/topology
snapshot, without adding persistent CV IDs or changing schema v0.

translate(delta_mm, mask) and text(fields, mask, absolute=False) always recompute
from the base. Numeric text is at most 128 ASCII bytes/component, decimal/scientific
notation, ASCII whitespace, dot separator, no expressions or units. NaN/Inf,
overflow and nonzero underflow to zero fail. None/ASCII-blank text means unchanged;
nonempty off-mask text is rejected. Direct f64 delta input rejects nonfinite and
nonzero off-mask values. Parsing rounds directly to f64; text remains caller-owned.

Absolute mode means move selection by the primary CV target, rather than collapsing
all CVs to one point. The primary is assigned directly, avoiding subtract/add loss;
other selected points receive its f64 delta. Nonzero deltas lost to coordinate spacing
fail explicitly. Zero deltas preserve original bits, including signed zero. Normal
f64 non-associativity is disclosed; rigid pairwise distances are not bitwise promises.
Unselected CVs/components, knots, weights and metadata are preserved exactly.

CvEditDraft exposes no_change and copied immutable replacement curves. These use the
existing Rust evaluator for sampling; the draft is not a committed entity/revision.
prepare(current_bytes) compares the exact base (including same-revision branches),
then stages each changed entity once through the unchanged M1 transaction and returns
private candidate bytes. No-change returns identical current bytes without a revision
increment. Repeated preparation is pure; it is not a scene commit. Drop drafts to
cancel. Preparing does not write Blender data, claim display readiness or push undo.

CvEditError.args is (code, message), where code is Invalid, Resource, Range,
Resolution, Stale or Geometry. Wrapped geometry messages retain the existing Status;
M1 exception mapping remains unchanged for native document decoding and old APIs.
Negative indices/type/array-shape failures use the binding's Python conversion errors.

## Integration boundary and remaining work

This is P2a native arithmetic/draft infrastructure, not completed P2 or M2.1.
Move/numeric editing remain disabled in the shipped 0.3.0 inspection build. No new
installable extension is issued in this slice; its development wheel has a different
hash from M1 and is isolated under artifacts/m2.1-p2. Do not replace the frozen wheel
or present the development wheel's unchanged 0.1.0 package metadata as a new release.

Next: typed interaction/session ownership, latest-input validity, Rust-sampled ghost
preview and explicit string numeric UI; then one undoable adapter publication with
context/scene-envelope/display checks. Private prepare alone is insufficient for
publication: the adapter must verify lease/context, evaluate required display paths,
validate range and compare captured scene envelope through existing sync_document.
Mouse constraints, handles and the physical/DPI/alternate-keymap matrix remain later.
Industry Compatible retains its M2.0 Pick/Transform limitations.

## Evidence

Local validation: 10 new Rust edit contract tests plus frozen Rust suite; binding
build for actual Blender CPython 3.13; all Python/source/style/type checks; independent
Decimal coordinate expectations and homogeneous de Boor checks for edited rational
curve positions/derivatives using the original M1 numerical budgets. Reports are
under artifacts/m2.1-p2; final counts/results are recorded in its review-evidence.json.

Disposable Blender 5.2.3 checks use the new wheel through unchanged M1 publication:
private target draft at 6000.001 mm; Rust sampling; injected display staging failure
leaves original bytes; stale envelope rejection; one native undo and exact-byte redo;
fresh-process save/reopen/refresh and unrelated scene inventory preservation. The
unchanged M1 integration create/reopen checks also ran with the new native wheel.
No production UI change in this slice, so no new viewport appearance claim is made.
User files/installation and unrelated planning edits remain untouched. Independent
owner review is pending; no numerical algorithm self-acceptance or merge is claimed.
