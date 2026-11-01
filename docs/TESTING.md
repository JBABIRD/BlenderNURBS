# Numerical, integration and visual testing plan

Status: initial Rust/analytic/independent-reference and binding tests have run; see M1_PROGRESS.md for exact commands/results and remaining gates. The broader suite below remains the acceptance plan. No viewport change or screenshot acceptance is claimed for the foundation slice.

Remaining-M1 update: diagnostics, bit-exact native storage, immutable revisions and
transactions, native Blender undo/redo, fresh-process save/reopen, display error and
actual viewport capture/inspection have now run. See M1_PROGRESS.md, ADR-0001 and
artifacts/m1-completion. Final local checks pass; independent review/remote CI and
Python developer-tooling acceptance remain unfulfilled, so M1 is not closed.

## Evidence hierarchy

Analytic geometry and independently derived references are primary numerical evidence. Production is Rust IEEE 754 f64; the independent oracle is a Python scalar homogeneous de Boor evaluator. They share no span/basis/derivative helpers; the oracle must not call Rust to compute expected values. Differential library tests are supplementary. Higher precision arbitrates difficult cases; finite differences alone are insufficient.

Every report stores source revision (or working-tree content hash before the first commit), fixture ID/hash, backend, OS, Python/Blender/library versions, units, local frame, tolerance profile, parameters, knot sides, seed, status, maximum residual/location, conditioning, iteration limits and elapsed time. Geometry and screenshot evidence share a run ID.

## Fixture matrix

| Family | Checks |
|---|---|
| Analytic curves | Line and polynomial Bezier; exact weighted quarter/full-circle pieces; known first/second derivatives and curvature |
| Analytic surfaces (M3+) | Plane, rational cylinder and regular sphere patches; positions, normals, principal curvatures; sphere poles explicitly singular |
| Representation | Full knot counts, multiplicities, endpoint convention, shape/degree mismatch, malformed/nonfinite data |
| Rational conditioning | Unequal positive weights, uniform weight scaling invariance, very small/large ratios, denominator diagnostics |
| Knots | Nonuniform/narrow spans, exact endpoints, repeated knots with left/right limits, maximum valid multiplicity and discontinuities |
| Transform/unit | Canonical millimeters; explicit external-unit conversion; Blender METRIC/IMPERIAL and scale_length; explicit NONE policy; scene-scale changes; object transforms/local origins; parameter derivative chain rules |
| Exact edits (M2+) | Knot insertion/split/elevation preserve geometry; reverse preserves locus with expected derivative sign |
| Approximation | Fit/rebuild residual budget, outliers, rank-deficient constraints, infeasible constraints and nonconvergence |
| Degeneracy | Zero-speed curve, collapsed control net, nearly parallel surface partials, undefined normals and curvature |
| Continuity | Deliberately passing/failing joins; reversed orientation and seam correspondence; narrow defects between initial probes |
| Persistence | Round trip, unknown version, migration, truncated/corrupt payload, no code execution |
| Topology/exchange (M5+) | Trim pcurve/3D consistency, loop orientation, seam duplication, gaps, lost units and STEP/IGES round-trip deviations |

Include property-based tests with fixed reproducible seeds and persist minimized regressions. Sample all nonzero knot spans, endpoints and explicit one-sided neighborhoods. Run deterministic smoke fixtures in each PR and a larger randomized/adversarial corpus nightly.

## Numerical budgets

For well-conditioned centered fixtures use characteristic length L > 0 measured in millimeters and normalized parameters [0,1]. Report normalized residuals and physical residuals in millimeters (derivatives per dimensionless normalized parameter). The approved normalized budgets are unchanged:
- Position: 1e-11 * L.
- First derivative with respect to normalized parameter: 1e-9 * L.
- Second derivative: 1e-7 * L.

These are evaluator targets to validate against a test corpus, not a guarantee for arbitrarily ill-conditioned inputs. Record coordinate magnitude, knot spacing, weight ratio and reference precision; return a diagnostic or unsupported status when documented conditioning limits are exceeded.

Check derivative quotient identities independently. For S=A/W:
W*S_u = A_u - W_u*S;
W*S_uv = A_uv - W_uv*S - W_u*S_v - W_v*S_u.
Use the analogous pure second derivatives and curve equations. Mixed partial agreement applies only where derivatives exist. Finite-difference checks sweep step sizes and stay within smooth spans.

Future example seam profile for discussion: gap <= 1e-5 * L, oriented tangent/normal angle <= 0.05 degrees, curvature mismatch <= 1e-3/L + 0.01*max(abs(kA),abs(kB)). With L=1000 mm the gap is 0.01 mm and curvature residuals use mm^-1. These are illustrative budgets requiring later review, not a universal automotive standard or an M1 evaluator tolerance.

For surfaces compare second fundamental forms in a common orthonormal tangent frame with consistent normal and seam orientation; record a tensor residual norm. C1/C2 comparisons require declared parameter mapping and chain rules. Matching just mean and Gaussian curvature is insufficient for G2.

## Sampled versus certified results

Finite probes report maximum observed residual at tested locations. Adaptive subdivision helps discover narrow defects but cannot alone certify global continuity, error bounds or absence of self-intersection. A certified result needs conservative interval or Bezier bounds and subdivision. Exhausted iteration/subdivision limits yield inconclusive, never pass. A singularity yields undefined/singular, never a green continuity badge.

A change must detect deliberately seeded defects above its supported threshold. Validate the tests by perturbing weights, quotient formulas, spans and seam orientation; reserve actual mutation tooling for when valuable.

## Blender integration and scene preservation

Use disposable .blend fixtures for enable/disable, UI registration, units/transforms, selection mapping, undo/redo, modal cancel, save/reopen, stale-worker rejection and cache invalidation. Inventory object/data IDs, transforms, geometry, materials, links, selection and active state before/after; compare unrelated content. Check partial failure does not commit a candidate document.

Blender adapter coordinates and display buffers may have lower precision than kernel float64. Measure display deviation independently, including large world offsets. A native Blender preview mismatch must not alter canonical geometry to hide it.

## Screenshot requirements

Every visible milestone/change needs actual viewport screenshots and inspection:
1. Fixed fixture, named view, shading, lighting, resolution and Blender version.
2. Full object/control cage plus detail views; for analysis later include zebra/reflection and curvature scales.
3. Expected observations, actual observations and reviewer result.
4. Link to numerical report and source revision; keep failed examples too.

Image comparisons use pinned environments and masks/thresholds for GPU variability, with human inspection for meaningful differences. Never update golden images solely to make CI green. Screenshots do not prove Class-A quality, continuity or numeric accuracy.

## Execution plan

M1 adds standalone cargo tests and Python analytic/reference tests through the PyO3 binding, with pinned Rust/Python tooling and boundary checks. The core crate must build/test without Python or Blender. Run rustfmt/Clippy and Python lint/types. Record rustc/cargo, target, compiler/linker/SDK, PyO3/maturin versions/features and wheel tags in evidence. Isolate Python build/test dependencies; do not mutate Blender's Python. Developer commands become supported only after execution.

Before geometry implementation, complete the environment preflight in M1_IMPLEMENTATION_PLAN.md. After it, a minimal disposable PyO3/maturin binding spike must build a Windows x64 CPython 3.13 wheel and import in the actual Blender interpreter before full kernel work. Verify interpreter selection explicitly; shell Python 3.10 must not silently determine the wheel ABI. Documented upstream support alone is not a passing local build/import test. Avoid an abi3 promise until that mode is explicitly selected and tested.

Test binding copies/immutability, status and exception mapping, f64 preservation and missing/incompatible-extension errors. A 1000 mm fixture must remain physically 1000 mm at scale_length 1 and 0.001 (1 and 1000 Blender units respectively), including save/reopen and scale changes. Check native mm metadata, external meter/mm conversion round trips, invalid/unknown units and transforms. Keep display error in millimeters separate from kernel residuals. Unitless scenes require explicit policy; no guessed conversions.

CI proposal: Windows/Linux standalone kernel tests and lint/types per PR; actual Blender smoke tests against the installed/selected version; nightly extended corpus. Add macOS and additional releases before claiming support. Native backends require compiler/ABI matrix, sanitizers and backend differential checks. Performance tests initially collect baselines with stated hardware and sample counts; set regression budgets after stable measurements.

Milestone evidence layout: artifacts/<run-id>/numerical.json, environment.json, screenshots/, inspection.md, benchmarks.json. Keep bulky artifacts in CI storage; publish small redistributable regression fixtures with provenance. First milestone cannot close with only mockups or a passing test count.
