# Independent M1 kernel/domain acceptance review

Reviewer: `/root/kernel_acceptance`, newly assigned for acceptance and not an
implementer of the reviewed components. Date: 2026-11-01. No production files,
original wheel/extracted module or original evidence were edited. No live Blender
MCP access occurred. Scope: Rust geometry, numerical algorithms, units/tolerances,
native serialization, immutable domain transactions and the PyO3 public boundary.

## Current scope recommendation: CONDITIONAL PASS after verified corrections

The baseline findings below were corrected by the coordinating agent, not by this
reviewer. I reviewed the correction policy/code and independently reran the new
tests in a fresh Python process against the separate corrected extension. K-01
through K-04 are resolved in that build. No critical or major kernel/domain finding
remains open from this review. This is conditional on the overall acceptance report
including actual CI, Blender review/reproducibility and remaining tooling evidence;
it is not owner acceptance of M1 or approval for M2.

Corrected wheel SHA-256 (independently hashed):
fc1b3f144a0d2d904a67e6d8dadb34b0e4eec27a0518823333cb2f3456b8a6fa.
Corrected native extension SHA-256:
1eb081110e8b0a823aa3f8f1c3557f9684456b1fb2a5361805f6b7dcc0c8f3dd.

Reproduction:

```powershell
& 'C:/Program Files/Blender Foundation/Blender 5.2/5.2/python/bin/python.exe' tests/acceptance_kernel.py artifacts/acceptance/corrected/extracted artifacts/acceptance/kernel/corrected
```

This command exits 0 for the corrected build. The reference algorithm, 100-digit
precision, random seed and acceptance budgets were unchanged. Additional subnormal
active-span fixtures were added after the first finding; none of the original
failing evidence was removed. Output and logs are under
artifacts/acceptance/kernel/corrected; the original baseline files remain intact.

### Corrected-build results

- All 190 independent Decimal centered/repeated-knot accuracy probes pass. Observed
  normalized maxima: position 7.239554360041238e-16, first 1.530804154090081e-14,
  second 8.24501589106393e-13. Budgets remain 1e-11, 1e-9 and 1e-7.
- No added adversarial input returns success outside the corresponding budget.
  The tiny weighted endpoint is now computed accurately. The locally benign
  subnormal-active-span fixtures are accurate after per-support normalization.
  The large-offset fixture is explicitly Unsupported, not silently inaccurate.
- All validation, corruption, version, degeneracy and transaction contract probes
  pass, including the two originally leaking generic exceptions.
- Existing/new project tests independently rerun: seventeen Python tests and eleven
  Rust tests pass. The corrected project's recorded maxima reproduce exactly:
  2.842170943040401e-16, 5.820766091346741e-14, 2.980232238769531e-11.
  These differ from the frozen baseline because the arithmetic changed; both sets
  are retained and remain below the unchanged acceptance budgets.

### Finding resolution and reviewed policy

| Finding | Correction independently reviewed | Corrected disposition |
|---|---|---|
| K-01 | Local-origin/extent-scaled coordinates, active-support weight normalization, exact nonzero-to-zero product/division checks and explicit subnormal active coefficient/weight rejection | Resolved by accurate result or explicit Unsupported; no success-zero regression |
| K-02 | Nonconstant-curve coordinate spacing must fit the existing 1e-11 times maximum displacement from P[0]; otherwise require a document local frame | Resolved by explicit Unsupported for the reported large world offset |
| K-03 | Point-shape conversion is validated before conversion to Rust fixed-size triples | Resolved: InvalidGeometryError |
| K-04 | Signed derivative order is checked before usize conversion | Resolved: InvalidGeometryError |

The admission policy narrows supported conditioning; it does not relax a residual
threshold. It has a valid exact-constant-curve exception. Signed derivative
cancellation is still permitted; only unsafe intermediate values are rejected.
Storage continues to preserve all input f64 bits, even if that geometry's evaluator
request is explicitly unsupported. Serialization alone does not promise numerical
admission for every possible stored subnormal component/scale combination.

### Remaining limits within this scope

These finite probes do not certify all positive-weight ratios, narrow spans or
extreme parameter scales. The evaluator can conservatively reject mathematically
valid geometry outside its arithmetic conditioning envelope. A future richer
document-origin representation could support large absolute offsets while retaining
small local geometry; that feature is not required or silently added by this review.
Overall M1 CI/Blender/owner approval remains outside this kernel-only recommendation.

## Frozen baseline recommendation: FAIL pending acceptance corrections

The original nine Rust tests and sixteen Python tests pass independently, and the
reported numerical maxima reproduce exactly. A new Decimal-100 corpus also passes
all 190 centered/multiknot accuracy probes. Nevertheless, the baseline can return
success with a completely wrong finite position after homogeneous multiplication
underflow. A large-offset success also has no conditioning diagnostic despite an
unattainable world-coordinate accuracy budget. These are acceptance findings, not
grounds to relax budgets. Minor binding validation leaks were also reproduced.

The coordinating agent has been notified and is preparing acceptance-only
corrections. This file first records the baseline; any corrected-build verification
will be added separately without overwriting the original evidence.

## Evidence and reproduction

Run from repository root with the original extracted wheel kept read-only:

```powershell
& 'C:/Program Files/Blender Foundation/Blender 5.2/5.2/python/bin/python.exe' tests/acceptance_kernel.py
```

Evidence under artifacts/acceptance/kernel:

- adversarial.json: fixtures, exact f64 inputs, Decimal reference values, side,
  derivative order, scale, residuals, classifications and Rust source hashes.
- verification.json: independent rerun counts and exact report-maxima comparison.
- existing-python.log and rust-tests.log: complete reproduced test output.

Original native extension binary SHA-256:
570a24d5637f71522a888e839b544b0a170bd1708c147ea2c8c9ac2c7ee1394d.
The wrapper package is loaded from artifacts/m1-completion/extracted, never pip
installed or re-extracted by this reviewer.

### Independently reproduced reported results

- `cargo test -p nurbs-kernel -p nurbs-domain --locked --offline`: exit 0, nine tests.
- Original `test_curves` and `test_m1` suites: sixteen tests, zero failures/errors.
- Report maxima recomputed from every stored observation and reproduced by executing
  the original tests: 2.5579538487363605e-16, 2.9103830456733704e-14,
  1.1175870895385742e-11 for position/first/second normalized residuals respectively.
- New independent reference: Decimal precision 100, exact `Decimal.from_float`
  inputs, independently written recursive polynomial/product-rule derivatives.
  It imports no production numerical helpers or existing scalar oracle.
- New centered corpus: degrees 1–5, dimensions 0.1/1000/6000/20000 mm, unequal
  weights 0.5–2, non-unit knot domain [-3,3], nonuniform spans and sided knots.
  Maximum interior multiplicity p+1 was tested for every degree. Seed 420261101.
  All 190 probes pass the unchanged 1e-11/1e-9/1e-7 budgets; new observed maxima:
  7.239554360041238e-16, 1.7490828825155836e-14, 9.227270168978692e-13.

## Findings

### K-01 — Major: successful zero position after unchecked homogeneous underflow

Baseline location: crates/nurbs_kernel/src/lib.rs, homogeneous accumulation around
lines 235–254. The weight normalization checks only whether weight/scale becomes
zero, not whether a subsequent nonzero coefficient-coordinate product underflows.

Reproducer:

```python
c = native.Curve(1, [[1e-300, 0, 0], [2e-300, 0, 0]],
                 [1.0, 1e-100], [0, 0, 1, 1])
c.evaluate(1, order=0)  # baseline success: position_mm == [0, 0, 0]
```

The exact clamped endpoint is the final stored control point [2e-300,0,0].
The expected value is representable; normalized error using L=1e-300 is 2.0.
This is an adversarial input outside ordinary automotive scales; the defect is
unreported gross error, not a claim that all extreme inputs must meet the ordinary
well-conditioned budget. Scaled arithmetic or explicit unsupported rejection is
acceptable. Success with zero is not.

The same finding includes **nonzero subnormal rounding**, not only zero underflow.
An automotive-scale, locally benign second span demonstrates this: degree 1,
P=[[-1000,0,0],[-500,0,0],[0,0,0],[1000.123456789,0,0]], weights
[1,1,1e-320,2e-320], knots [0,0,0.5,0.5,1,1], order 0. At u=0.61, 0.7, 0.83 and
0.99 baseline success position errors are 0.07301624799725488,
0.050475904747771846, 0.05741617352042932 and 0.11855577828381639 mm respectively.
The active weights have ratio 2; the dominant weight is outside the active span.
Normalizing by an inactive global weight drives otherwise well-conditioned active
arithmetic into the subnormal range. Merely testing whether a product equals zero
will not detect these cases. Evidence: coefficient_cases.json. Per-support weight
normalization or explicit subnormal-conditioning rejection is needed.

### K-02 — Major: missing local-frame/conditioning diagnostic for large offsets

Baseline location: crates/nurbs_kernel/src/lib.rs, homogeneous rational quotient.

Fixture: degree 2, points [[99999999999000,0,0], [100000000000000,1500,200],
[100000000001000,0,0]], weights [1,0.7,1], full knots [0,0,0,1,1,1], u=0.37,
L=2000 mm. Baseline success residuals are 0.0048763864021962346 mm in position,
0.0032210264852653493 mm/parameter first derivative and
0.02218513575631144 mm/parameter^2 second derivative.

This is not a well-centered acceptance fixture, so those numbers do not disprove
the declared centered-fixture budget. The issue is that the documented local-frame
and conditioning policy does not appear in the API result: it still says success.
Local-origin arithmetic should remove avoidable derivative cancellation. Absolute
world position cannot achieve the ordinary budget here because f64 spacing near
1e14 mm is 0.015625 mm, greater than 1e-11*L = 2e-8 mm. A correction must report
unsupported/conditioning limits, or supply an approved separate local-origin value
representation; merely claiming the rounded world coordinate meets the budget is
not acceptable.

### K-03 — Minor: malformed shape bypasses typed invalid classification

`native.Curve(1, [[0,0],[1,0]], [1,1], [0,0,1,1])` raises generic ValueError,
not InvalidGeometryError. The Rust boundary remains safe and no partial state is
created, but Python callers cannot uniformly classify invalid geometry. Baseline
binding signature `points_mm: Vec<[f64;3]>` fails before the typed validation code.

### K-04 — Minor: negative derivative order leaks OverflowError

`line.evaluate(0.5, order=-1)` raises OverflowError from extraction into usize,
not InvalidGeometryError. No partial result is returned. Use a signed argument
with explicit classification or equivalent public validation.

## Positive review findings

- Kernel is std-only Rust f64, with no PyO3/Python/Blender imports; domain depends
  only on the kernel. The separate binding owns copied inputs and frozen snapshots.
- Full knots, positive finite weights, endpoint conventions and explicit knot sides
  are preserved. No production finite differences, epsilon-side offsets or numerical
  tolerance inflation were found.
- Native serialization preserves original f64 bit patterns and full knot/weight
  data; bounded readers validate CRC, versions, canonical mm and resource counts.
  Independent byte-flip probes reject every corrupted byte of a line payload.
  CRC-32/SHA envelope integrity is not represented as authentication.
- Domain snapshots/IDs/revisions are immutable. Exact-byte base comparison protects
  same-revision divergent branches, not only monotonically different revisions.
  Late invalid IDs poison staged transactions; rollback does not mutate the current
  document. Independent contract probes confirm these behaviors.
- Unit provenance is explicit and canonical geometry remains mm after serialization.
  Angles use radians and derivative-speed thresholds use normalized parameter scale.
- Degenerate endpoints return singular, retain gap, and omit tangent angle/pass.
  Exactly coincident endpoint control edges are handled analytically.

## Limits of this review

No global NURBS error bound, certified continuity, Class-A quality or arbitrary-f64
conditioning guarantee follows from finite tests. No production change was made by
this reviewer. Blender UI/scene-isolation and remote CI are separate review scopes.
The final M1 recommendation must include those reports and actual CI evidence.
