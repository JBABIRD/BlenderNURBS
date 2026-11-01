# Phased roadmap and approval gate

## Conditional owner acceptance of M1 for Prototype 0.1

On 2026-11-01 the owner explicitly conditionally accepted M1 for the first experimental
development prototype, retaining all documented limits and release risks in
M1_ACCEPTANCE.md. Authorized scope: commit the final acceptance packet on the
existing development branch, pass all final mandatory CI jobs, merge PR #1, annotate
`v0.1.0-m1` on verified main, package the compatible Rust/PyO3 wheel in a Windows
Blender 5.2 extension, and test the exact ZIP in clean Blender with creation, control
cages, save/reopen and undo/redo plus screenshots and installation guidance.
This is bounded M1 development distribution approval, not production certification.
No new geometry algorithms, relaxed numerical gates or M2 work are authorized.
The historical planning/review checkpoints below remain audit records.

Status: architecture and unchanged M1 functionality approved in principle, with mandatory Rust-first and millimeter corrections from the owner on 2026-11-01. Documentation and environment verification precede implementation; see M1_IMPLEMENTATION_PLAN.md for findings and blockers. Milestones are capability gates, not calendar promises. Staffing, budgets and measured throughput are not established.

| Phase | Deliverable | Exit gate / dependency |
|---|---|---|
| M0 (this packet) | Environment inventory, architecture, standards, validation policy, dependency review and backlog | Owner reviews packet; no runtime implementation |
| M1 | Reproducible standalone rational curve foundation and a minimal Blender display slice | Numerical and screenshot gates below; approve architecture first |
| M2 | Exact curve edits, fit/rebuild, projections, control-point interaction and curve diagnostics | Shape invariance; bounded approximation reports; reliable undo/save |
| M3 | Untrimmed tensor-product surfaces: ruled/extrude/revolve/loft, explicit degree/knot policies | Analytic surface fixtures; regularity checks; directional curvature evidence |
| M4 | Patch matching and fairing, G0/G1/G2 analysis, zebra/reflection and curvature maps | Independent tensor-based seam validation and reviewed highlight panels |
| M5 | Intersection/trimming/topology backend, sewing, STEP/IGES and later 3DM | Conversion audit, topology consistency, round trips and failure corpus |
| M6 | Automotive patch networks, blend/fillet/rebuild workflows and performance work | Representative public/licensed panel suite; designers review stability and fairness |
| M7+ | Production hardening, compatibility, documentation, installer and release operations | Multi-platform support evidence, compliance manifest and external pilot feedback |

Surface matching may begin before exchange, but trimmed patch matching cannot ship before robust trim/topology support. Rust is the authoritative kernel from M1; later optimization is driven by profiling. Later phases need renewed design review and acceptance budgets.

## M1: approve this bounded implementation

Objective: evaluate and edit the data of one open clamped rational curve independently of Blender, then display and inspect that same kernel geometry in Blender.

Included:
- Rust toolchain and Windows linker/SDK verification, PyO3/maturin packaging, isolated Python build/test environment, pinned tools and initial CI.
- Blender/Python-free Rust IEEE 754 f64 immutable curve representation, full knot vectors, millimeter units/tolerance/result contracts and schema v0.
- Degree 1..5 open clamped curves, positive weights, position and first/second derivatives; explicit one-sided behavior at repeated knots.
- Analytic fixtures plus an independent Python scalar homogeneous evaluator; optional geomdl differential check. Python is test reference and integration/automation only, never a fallback production kernel.
- A minimal curve endpoint gap/tangent diagnostic showing residuals and singular status; full seam/G2 surface checking belongs later.
- Minimal Blender registration/panel and one operator producing a kernel-authored curve preview/control cage in a dedicated test collection.
- Versioned serialization round trip and a small persistence/undo feasibility test; establish the storage ADR before broad feature work.
- Reproducible numerical JSON report and actually inspected Blender screenshots.

Excluded: surfaces, trimming, STEP/IGES, alternate geometry backends, general constraint solving, Class-A certification, broad UI, OCCT installation or modifying the existing live test object. Rust and its PyO3/maturin binding are required M1 infrastructure, not a later native-backend feature.

## M1 acceptance

1. Rust kernel builds/tests without Python or Blender installed. The separate PyO3 binding imports without Blender. Dependency checks prevent bpy/mathutils leakage and prevent Python/PyO3 dependencies in the core crate.
2. Input validation rejects malformed knots, invalid degree/count, nonfinite values, nonpositive weights and unsupported periodic data without partial state changes.
3. Lines, polynomial curves and an exact rational quarter circle pass analytic position/derivative fixtures; repeated-knot one-sided and zero-speed cases are explicit.
4. On centered well-conditioned fixtures with characteristic L and normalized parameters, maxima satisfy position/L <= 1e-11, first derivative/L <= 1e-9, second derivative/L <= 1e-7. These are proposed evaluator gates, not industrial Class-A limits. Adversarial conditioning is separately diagnosed, not forced into these budgets.
5. Independent scalar algorithm agrees within declared fixture budgets; seeded wrong weights, bad span selection, wrong quotient derivatives and endpoint bugs are detected. Finite-difference step sweeps supplement analytic tests.
6. Serialization preserves full f64 knot/weight/point data, canonical length_unit="mm" and physical dimensions; rejects unknown schema safely. Explicit Blender scene-scale and external-unit transforms are tested without changing authoritative units. Length tolerances use mm, curvature uses mm^-1, angles use radians and knots/weights remain dimensionless.
7. Blender enable/disable, create, cancel, undo/redo, save/reopen and cache refresh work in a disposable fixture. User-scene integration checks prove unrelated data is preserved.
8. Capture and inspect full-view and detail screenshots of straight and rational arc fixtures plus a nonplanar curve/control cage. Metadata links screenshots to the numerical report and source revision. Display deviations are measured separately from float64 kernel residuals.
9. Record reproducible benchmark measurements (fixture, sample count, wall time, hardware, interpreter); do not impose an invented interactive latency promise before baseline measurement.
10. Verify Rust/MSVC/Windows SDK and PyO3 compatibility before implementation; pin selected versions after intake. Build/import a maturin Windows x64 CPython 3.13 wheel in the actual installed Blender before full geometry work. Add Windows/Linux Rust and binding/reference CI first; additional platforms/releases remain unclaimed until tested.

Current decisions: architecture boundaries; Rust-first/PyO3/maturin strategy; canonical millimeters; MIT standalone kernel/domain and GPL-3.0-or-later adapter/application split; unchanged M1 functionality and normalized numerical gates. Broader implementation remains gated.

## Owner decision record (initial approval, superseded in part below)

Approved on 2026-11-01 in the active conversation. Following the explicit approval
question listing the architecture, Python/NumPy-first strategy, license split, M1
scope and numerical gates, the owner stated: "roadmap is approved".

Authorized scope:
- Architecture boundaries and authoritative standalone float64 rational representation.
- Python/NumPy-first strategy, with Blender dependencies confined to adapters.
- MIT standalone kernel/domain value layer and GPL-3.0-or-later adapter and
  application/modeling/analysis tooling, as detailed in DEPENDENCIES.md.
- M1 included work and acceptance criteria above, including the stated numerical
  gates, isolated development setup and minimal Blender display/persistence slice.

Approval permits implementation; it does not assert acceptance or completion.
Record dependency intake and complete license texts/file mapping before code
contributions. M1_CONTRACT.md remains a working draft requiring the specified
technical reviews. M2 and later implementation require separate scope approval;
this decision does not authorize commits, publishing, scene cleanup, or modification
of the existing live test object.

### Mandatory owner corrections, 2026-11-01

The owner subsequently approved architecture/M1 in principle subject to two
corrections: authoritative standalone Rust IEEE 754 f64 geometry exposed through
PyO3/maturin, and canonical millimeters throughout geometry, domain tolerances and
modeling. These replace the earlier Python/NumPy-first and meter decisions. Python
is restricted to integration, automation and independent numerical reference tests.

Preserved: immutable entities, stable IDs/revisions, atomic modeling transactions,
strict result classifications, independent numerical verification and disposable
viewport meshes. M1 functionality, exclusions and normalized error budgets do not
expand or relax. Preserve physical dimensions at explicit Blender/serialization/
exchange boundaries. No Python or meter fallback is authorized.

Requested pre-implementation deliverable: corrected architecture/roadmap/testing/
agent instructions, verified toolchain and Python compatibility, short revised
implementation plan and technical blockers. That report is in
M1_IMPLEMENTATION_PLAN.md; unresolved binding setup is not a passing build gate.

### Binding gate and implementation start, 2026-11-01

The owner explicitly instructed PyO3/maturin verification followed by Rust/mm M1
work, requiring a minimal binding before the evaluator. The minimal cp313 Windows
x64 wheel built and passed f64/unit/error tests in bundled CPython 3.13.13 and live
Blender 5.2.3. Only after that gate passed was the Rust evaluator implemented.
See M1_PROGRESS.md for evidence, commands and remaining acceptance work. M1 is in
progress; subsequent phases remain unauthorized.

### Remaining M1 functional work, 2026-11-01

The owner accepted the binding/evaluator as intermediate milestones and explicitly
authorized diagnostics, lossless serialization, immutable revisions/transactions,
viewport displays/cages, then save/reopen and undo/redo, with automotive-scale,
degenerate/repeated/rational tests and inspected screenshots. Those functional
steps are implemented and locally tested; see M1_PROGRESS.md for exact evidence
and unresolved CI/review/developer-tooling gates. This is not M1 acceptance.
The owner explicitly requires M1 to pass and receive separate approval before M2.

### Independent acceptance review, 2026-11-01

Owner authorized independent reviewer agents, frozen feature development except
acceptance corrections, adversarial/Blender checks and remote Windows CI.
M1_ACCEPTANCE.md records **FAIL**: corrected kernel/Blender scopes conditionally
pass independent retests, but Python quality gates fail and remote Windows CI has
not executed because the repository destination/ref is absent. No owner acceptance
or M2 approval is recorded. No commits or publication were performed.
