# M1 curve contract draft

Status: working API-01 contract with an initial Rust/PyO3 implementation under the
owner's M1 authorization. Independent contract/numerical review and domain/result
completion remain pending; this is not an API freeze or M1 acceptance.

Implementation update: Curve remains a pure Rust geometry value; the immutable
Entity wraps it with ID/revision, and Document owns its own ID/revision and source
unit provenance. Endpoint policy uses a caller-supplied normalized derivative speed
floor in mm and optional gap/angle limits. Native schema v0 and resource limits are
specified in ADR-0001-M1-PERSISTENCE.md. See M1_PROGRESS.md for executed checks and
pending review; earlier open questions below are historical planning inputs.

## Representation and ownership

A Rust-owned immutable curve snapshot contains degree, Cartesian control points in millimeters, positive
weights, the full knot vector, and an entity ID/revision. Points have shape (N, 3),
weights (N,), knots (N+p+1,). Authoritative numeric storage is float64. Construction
copies caller data; neither caller mutation nor returned array access may modify a
snapshot. Serialization preserves numeric values and the full representation.

M1 supports degrees 1 through 5, open clamped, nonperiodic curves. There must be at
least p+1 control points. Knots must be finite and nondecreasing, the active domain
[U[p], U[N]] must have positive length, and each endpoint must have multiplicity
p+1. Interior multiplicity may be at most p+1; multiplicity p+1 permits a positional
discontinuity and therefore requires explicit side selection at that knot.

Malformed shapes, nonfinite data, invalid counts, nonpositive weights and excessive
multiplicity are invalid. Otherwise valid periodic or unclamped representations
are unsupported. Validation returns diagnostics without partially creating an entity.

## Evaluation request

An evaluation request names a snapshot, parameter, maximum derivative order (0, 1
or 2), and optional knot side. Parameters use the stored dimensionless knot domain.
Results contain position and requested derivatives with respect to that parameter;
units are millimeters per parameter to the corresponding power. A normalized parameter
t maps to u=a+(b-a)t, so first and second derivatives multiply by (b-a) and (b-a)^2.

Outside-domain parameters are invalid; do not clamp them. At the first endpoint use
the inward right limit; at the final endpoint use the inward left limit. An explicit
outward side is invalid. At interior knots, derivatives through order p-m are
continuous for multiplicity m. If the requested order exceeds this guaranteed
continuity, require an explicit left or right side, even when a particular control
net happens to have matching limits. Never choose a side using a tolerance or move
the parameter by an arbitrary epsilon.

A zero-speed curve still has valid positions and derivatives. Its tangent direction
and curvature are singular local properties. Unsupported derivative orders produce
an unsupported result, not zero-filled derivatives. Any nonfinite arithmetic or
unsafe denominator produces a diagnostic failure, never a successful partial tuple.

## Result and tolerance policy

Use the architecture's explicit result categories: success, approximate,
unsupported, invalid, singular, inconclusive and failed. Diagnostics identify the
operation, entity revision, parameter/side, units and relevant conditioning data.
Evaluation does not claim certified global accuracy from sampled evidence.

Keep evaluator error budgets separate from modeling gaps, angular diagnostics and
display tolerances. No tolerance silently merges knots or repairs data. Before
implementation, review explicit conditioning rejection rules for narrow spans,
weight ratios and homogeneous overflow/underflow. No numerical limits are selected
by this draft and no thresholds may be inferred from machine epsilon alone.

## Endpoint diagnostic

Compare two explicitly selected endpoints in the same millimeter-based document frame.
Report gap in millimeters and the angle in radians between explicitly oriented unit
tangents. The caller supplies orientation signs; do not infer seam orientation or
silently take an absolute dot product. Report each residual and its applicable
threshold independently. A zero-speed endpoint returns singular for the angle while
preserving the observable gap. An absent threshold permits measurement but no pass
claim. This operation makes no G2 or surface-continuity claim.

## Review and evidence checklist

- Kernel and independent QA review representation, side semantics and failure cases.
- Analytic fixtures include a line, polynomial Bezier and rational quarter circle.
- Repeated knots cover both sides, including positional discontinuities and endpoints.
- Parameter rescaling checks derivative chain rules on a non-unit domain.
- Input ownership checks establish snapshot isolation and serialization round trips.
- Conditioning fixtures distinguish rejected, singular and inconclusive outcomes.
- The independent oracle shares no production span, basis or derivative helpers.

Open before API freeze: exact public types/names, batched-request failure semantics,
conditioning limits and evidence for them, tolerance profile schema, serialization
resource limits, and endpoint diagnostic threshold ownership. Resolve these in
approved M1 work; this document does not adopt dependencies or select storage.
