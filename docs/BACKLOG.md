# Initial backlog

Status update 2026-11-01: binding gate passed before Rust evaluator implementation.
GOV-01 has the approval/license-map/text groundwork; DEV-01 has local toolchain,
binding and initial CI configuration; API-01/QA-01/KER-01/KER-02 have an initial
implementation and passing local fixtures, with contract/independent review still
pending. These rows are in progress, not accepted complete. Other implementation
items remain unstarted. See M1_PROGRESS.md. P0 blocks M1 acceptance; P1 follows
approved foundations; P2 is later scope. Workstreams are planned owners.

Remaining-M1 continuation: ANA-01, DOC-01, immutable domain transactions and
BLD-01/BLD-02 now have local implementations and passing tests. QA-02 has numerical,
mutation, benchmark and inspected viewport artifacts. ADR-0001 records the storage
choice. These are implemented/evidenced, not owner-accepted milestone closure.
Independent review, remote Windows/Linux CI and DEV-01 Python developer tooling
remain open; M1_PROGRESS.md is the current acceptance record. No M2 item started.

| ID | Priority / phase | Stream | Task | Depends on | Acceptance |
|---|---|---|---|---|---|
| PLAN-01 | P0 / M0 | Lead | Inspect environment, scene and repository; draft review packet | None | Complete: packet plus session screenshot/structural checks; owner approved with Rust/mm corrections |
| GOV-01 | P0 / M1 | Lead + QA | Record architecture/scope/license approval; establish ADR and license map | PLAN-01, owner decision | Explicit decision; full license texts and SPDX map before code contributions |
| DEV-01 | P0 / M1 | QA | Rust/MSVC/SDK preflight, PyO3/maturin wheel/import spike, isolated setup, pins and CI | GOV-01 | Windows/Linux Rust jobs and independent Python reference tests; actual Blender cp313 import verified |
| API-01 | P0 / M1 | Kernel + lead | Curve/domain/result/unit/tolerance and fixture schema contracts | GOV-01 | Full knots, ownership, endpoint/side behavior and typed failures reviewed by QA |
| QA-01 | P0 / M1 | QA | Analytic curves and independent scalar oracle | API-01, DEV-01 | Quarter circle, lines, derivative and adverse fixtures; no shared production numerical helpers |
| KER-01 | P0 / M1 | Kernel | Rust f64 immutable rational curve data in millimeters | API-01 | Reject invalid knots/counts/weights/nonfinite/unsupported inputs; build/test without Python or Blender |
| KER-02 | P0 / M1 | Kernel | Span/basis/evaluation and derivatives through order two | KER-01, QA-01 | M1 maximum residual budgets; endpoint and knot-side tests |
| ANA-01 | P0 / M1 | Analysis | Curve endpoint gap/tangent diagnostic | KER-02 | Physical units, orientation and singular/unsupported status; positive and negative fixtures |
| DOC-01 | P0 / M1 | Kernel + integration | Serialization and .blend storage feasibility ADR | API-01 | Exact data round trip, unknown version and corruption behavior; no executable deserialization |
| BLD-01 | P0 / M1 | Blender integration | Registration, panel and owned-collection preview operator | API-01, KER-02 | Canonical kernel data drives preview; existing scene remains unchanged |
| BLD-02 | P0 / M1 | Blender integration + QA | Undo/cancel/persistence/cache precision smoke tests | DOC-01, BLD-01 | Disposable fixture tests and unrelated-object inventory checks pass |
| QA-02 | P0 / M1 | QA | Assemble numerical reports, screenshots and benchmark baseline | KER-02, ANA-01, BLD-02 | Inspected screenshots tied to reproducible numeric run; exact environment included |
| REL-01 | P0 / M1 | QA + lead | Dependency/license and installed Blender compatibility review | DEV-01, QA-02 | Exact versions/notices; architecture boundary check; no unsupported release claims |
| KER-03 | P1 / M2 | Kernel | Knot insertion, split, reverse and degree elevation | KER-02 | Shape/derivative invariance and correspondence fixtures |
| MOD-01 | P1 / M2 | Modeling + integration | Preview/commit control-point editing and snapping | BLD-02, KER-03 | Atomic edits, cancel, selection mapping, undo and screenshot evidence |
| MOD-02 | P1 / M2 | Modeling | Fit/rebuild and closest-point curve operations | KER-03 | Rank/convergence/deviation diagnostics and infeasible cases |
| SUR-01 | P1 / M3 | Kernel | Tensor-product surface model/evaluation/derivatives | KER-02 | Plane/cylinder/sphere fixtures; mixed partial and singularity behavior |
| SUR-02 | P1 / M3 | Modeling | Ruled/extrude/revolve/loft tools | SUR-01, MOD-02 | Degree/knot policies, approximation limits and numerical/visual evidence |
| ANA-02 | P1 / M3-M4 | Analysis | Curvature, continuity and fairness reports | SUR-01 | Common-frame tensor residuals, one-sided seams, inconclusive sampled limits |
| BLD-03 | P1 / M4 | Blender integration | Curvature combs/maps, zebra/reflection overlays | ANA-02 | Numeric/display separation, reproducible lighting/views and screenshots |
| MOD-03 | P2 / M4 | Modeling | Constrained patch match and fairing | ANA-02, SUR-02 | G1/G2 constraints, rank diagnostics, preserved boundaries and highlight review |
| EXT-01 | P2 / pre-M5 | Exchange + QA | OCCT/binding and licensing feasibility spike | API-01, SUR-01 | Exact round trips, tolerance behavior, packaging/ABI/license decision |
| TOP-01 | P2 / M5 | Kernel/exchange | Oriented topology, pcurves, intersections and trimming | EXT-01 | Trim/3D consistency, loop orientation, defects and convergence corpus |
| EXT-02 | P2 / M5 | Exchange | STEP/IGES import/export; assess 3DM separately | TOP-01 | Units, topology and geometric deviation report; unsupported features disclosed |
| PERF-01 | P2 / measured need | Kernel + QA | Profile and optimize authoritative Rust hot paths | QA-02, representative workloads | Measured improvement with the same conformance suite and platform/ABI evidence |
| AUTO-01 | P2 / M6+ | All + designer reviewers | Public/licensed automotive panel benchmark suite | MOD-03, TOP-01 | Owner-approved tolerances, fairness/highlight review and robust edit workflows |

Do not start every row in parallel. Critical path for M1: approval -> contracts/setup -> independent fixtures and evaluator -> Blender slice -> integrated evidence. Separate test fixture preparation, coding-standard/tool configuration and adapter mocks may proceed in parallel after their contracts and scope are approved.

Current owner decisions require Rust f64, PyO3/maturin and canonical millimeters, preserving the license split and M1 functionality. Initial pins/intake, license map, Windows import-library route and actual Blender wheel import are recorded in M1_PROGRESS.md. Remaining work includes API/domain/storage decisions, independent review and the other M1 acceptance gates. Later decisions remain separately gated. No item is complete merely because its preflight or plan exists.
