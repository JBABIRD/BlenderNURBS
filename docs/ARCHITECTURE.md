# Architecture proposal

Status: architecture and M1 approved with the owner's Rust-first and canonical-millimeter corrections. The minimal binding passed in actual Blender before evaluator implementation; M1 foundation is now in progress. See M1_PROGRESS.md for implemented scope and unfulfilled acceptance gates.

## Goals and constraints

Develop precision curve and surface modeling incrementally, progressing toward automotive patch networks, constrained matching, fairness analysis and reliable exchange. Class-A is a workflow and quality target, not a single continuity flag. G2 joins can still have poor highlight flow; manufacturing suitability also needs external validation.

Start with a small auditable evaluator, not a new complete B-rep engine. The authoritative kernel is standalone Rust using IEEE 754 `f64`. A separate PyO3 binding exposes immutable kernel values to Python; maturin builds platform/interpreter-specific wheels. Python serves Blender integration, automation and a numerically independent scalar reference for tests. NumPy is optional test tooling, not a production geometry engine. Evaluate OCCT behind an adapter for later intersection, trimming, topology and STEP/IGES; adoption remains a later milestone decision.

## Module layout and dependency direction

Proposed layout (directories below are future code boundaries, not implemented packages):

| Boundary | Responsibility | May depend on |
|---|---|---|
| crates/nurbs_kernel | Authoritative Rust f64 basis functions, rational evaluation and derivatives; later geometry operations | Rust standard library; explicitly reviewed crates only; no Python, PyO3 or Blender |
| crates/nurbs_domain | Immutable document entities, stable IDs, revisions, units, tolerance profiles, schema | Kernel value types; no backend handles |
| bindings/nurbs_python | PyO3 extension; checked value conversion, status mapping and immutable Python interface; maturin packaging | Rust kernel/domain; PyO3; no bpy or mathutils |
| packages/nurbs_modeling | Commands, constraints, preview/commit, operation history and invalidation | Domain and kernel interfaces |
| packages/nurbs_analysis | Continuity residuals, curvature, fairness metrics and sampling reports | Domain and kernel |
| packages/nurbs_exchange | Versioned native format; later STEP, IGES and 3DM adapters | Domain and backend interfaces |
| adapters/blender_nurbs | bpy registration, operators, panels, gizmos, GPU drawing, selection, undo and persistence bridge | Public modeling/analysis/exchange APIs |
| backends/occt | Optional later topology/exchange engine and explicit unit conversions | Public kernel protocols; no Blender |
| tests, benchmarks, tools | Analytic fixtures, independent references, integration runners and evidence | Public interfaces; test-only oracles |

Flow: Blender UI -> application commands -> domain and kernel.
Python application orchestration calls Rust through the binding; authoritative geometric calculations and numeric analysis algorithms stay in Rust. The binding owns no scene state, retains no borrowed Python buffers across calls, and exposes no mutable aliases into snapshots. Map typed Rust failures explicitly; never expose a panic or NaN as success. Pin toolchain, PyO3 and maturin after intake; a missing or incompatible extension fails clearly without a Python fallback.
Analysis consumes geometry snapshots; it does not mutate the document. Exchange converts at a boundary. No layer beneath the Blender adapter imports bpy or mathutils, retains Blender objects, or assumes an active scene. Automated import-boundary checks enforce this.

## Authoritative representation

Curve: degree p, N Cartesian control points P[i] in R3, N positive weights w[i], full nondecreasing knot vector U of length N+p+1. Domain is [U[p], U[N]]. Degree at least one, N at least p+1, nonempty active domain; validate multiplicities and array shapes. Public data stores Cartesian points plus weights, never ambiguous weighted coordinates.

Surface: degrees p,q; rectangular control net P[i,j]; positive weights; two full knot vectors with the corresponding counts. Specify u-major ordering in the schema. Untrimmed tensor-product surfaces first. M1 covers open clamped curves, degrees 1 through 5; periodic and general unclamped inputs return unsupported until explicitly added.

Calculations use homogeneous H=(w*x,w*y,w*z,w), stable span search and local basis/de Boor evaluation. C(u)=sum(N[i,p](u)*w[i]*P[i])/sum(N[i,p](u)*w[i]); surfaces use the tensor-product equivalent. Analytic homogeneous derivatives and quotient recurrences produce Euclidean derivatives, including mixed partials. Do not finite-difference the production evaluator.

Handle the final endpoint explicitly, repeated knots with requested left/right derivatives, and zero denominators or nonfinite results as errors. Normalize common weight scale for conditioning without changing geometry. V1 rejects zero/negative weights; future signed-weight support needs an explicit denominator safety policy. Near-degenerate knots or extreme weight ratios require diagnostics or a documented rejection, never silent knot merging.

Store authoritative coordinates, domain length quantities, tolerances and modeling calculations in millimeters in a local document frame. Angles are radians, curvature is mm^-1, and knots/weights are dimensionless. Preserve source units and conversion scale on import. Keep knot parameters dimensionless with declared affine maps. For testing normalize local coordinates by characteristic length L in millimeters and parameters to [0,1], and apply the chain rule on return. Large world offsets use local origins without changing tolerances.

For a scene with explicit physical scale s meters per Blender unit, convert world coordinates by x_mm = 1000*s*x_BU and x_BU = x_mm/(1000*s). Apply object transforms and document origin/frame explicitly in the declared direction; prevent double application of scale. METRIC and IMPERIAL display labels do not replace scale_length. For unit system NONE, require an explicit document-to-scene scale rather than guessing physical units. Reject invalid scales. Changing scene scale preserves canonical millimeters and regenerates preview coordinates. Nonuniform transforms require explicit geometric treatment; do not scale normals or curvature as positions.

Native schema v0 records canonical length_unit="mm", source-unit provenance and conversion factors. Serialization must preserve f64 data and physical dimensions independently of scene settings. Unit-tagged external data converts once into millimeters; export converts once to declared target units without modifying the document. Missing/ambiguous units require a stated user policy or rejection. STEP/IGES implementation remains outside M1.

Immutable entity revisions and typed operation results carry provenance, warnings, units, error estimates, convergence and supported-domain status. Result categories include success, approximate, unsupported, invalid, singular, inconclusive and failed. No NaN-as-success convention.

## Kernel strategy and progression

1. Standalone Rust f64 evaluator with analytic fixtures and an independent Python scalar homogeneous oracle. Do not share span/basis/derivative helpers or call the production binding to compute reference values.
2. Exact knot insertion, split/reverse and degree elevation; measure shape invariance. Fitting and degree reduction are approximate operations with explicit deviation budgets.
3. Tensor-product surfaces, first/second derivatives, normals and curvature on regular patches. Rank-deficient Jacobians and zero-speed curves yield undefined local properties.
4. Least-squares fitting via QR/SVD, constraint rank/conditioning diagnostics, fairing with meaningful scale-normalized energies. Never use normal equations as the default solver.
5. Closest-point solving with span-aware initialization, bounded iterative solves and residual/termination reports. Later intersections require subdivision and conservative bounds, not one Newton start.
6. OCCT feasibility spike for topology, trimming, sewing and exchange: conversion loss, failure modes, tolerances, distribution size and ABI tests decide adoption.
7. Profile and optimize the authoritative Rust implementation after conformance baselines exist. Retain the independent Python reference. Do not introduce C++/pybind11 as an alternate M1 kernel or promise ABI-independent wheels.

Bounded approximation requires a stated method and error bound. Adaptive tessellation should control chordal and angular error per knot span, with resource limits reported. A sampled deviation is not a certified Hausdorff bound.

## Topology and continuity

Reserve IDs for vertices, edges, faces, oriented loops and coedges; surfaces and trims are separate geometry entities. A trim comprises a 2D parameter curve and a corresponding 3D boundary with a recorded consistency tolerance. Add explicit seam orientation and parameter correspondence; never infer topology from tessellation proximity. B-rep support is deferred.

C0/C1/C2 are parameterization-sensitive. G1 compares oriented tangents or regular tangent planes. G2 requires compatible curvature behavior under reparameterization: curve curvature vectors and surface second fundamental forms in a common tangent frame. Mean/Gaussian curvature equality alone does not establish G2. Matching operators minimize residuals subject to design constraints; reports include maxima, locations, knot sides, conditioning and the sampling/bounding method.

Expose separate user profiles for evaluator accuracy, modeling gap, tangent angle, curvature residual, fitting deviation, tessellation and display. No universal Class-A threshold is asserted. Client/OEM criteria and reference panels must be agreed in later phases.

## Blender integration

M1 stores versioned Rust document bytes in a Scene-owned ID-property JSON/base64 envelope with explicit mm units, SHA-256, IDs and revisions (ADR-0001-M1-PERSISTENCE.md). Native f64 curve/document payloads include CRC-32 and bounded readers. Geometry is never serialized through display coordinates or JSON float numbers. Never deserialize pickle or execute document content. Unknown versions fail clearly while preserving original bytes; no migrations are implemented in M1.

Display tessellation and control cages are generated caches linked by IDs/revisions, never authoritative edits. Native Blender NURBS may be an optional preview/import bridge; their knot/precision semantics must be measured and cannot constrain the kernel.

Modeling commands compute a candidate document first, validate it, then commit atomically through one Blender operator/undo step. Cancel restores prior state. Blender remains on its main thread; expensive pure geometry work may run in isolated workers using immutable snapshots. Apply results only if document revision still matches; stale results are discarded. No worker accesses bpy. Cache keys include geometry revision, transforms, tolerances and backend version.

GPU overlays draw control cages, isoparameters, curvature combs and later zebra/reflection analysis. Separate numerical curvature data from shaders and display color maps. Explicitly label sampled or display-only analysis.

## Risks and decisions

Largest risks: robust intersections and trims, global continuity claims, nonlinear fairing, interactive performance, Blender persistence/undo fidelity, binary packaging, and lack of public automotive acceptance datasets. Mitigate with narrow gates and independent reviewers. STEP/IGES do not preserve every feature/history semantic.

Owner decisions: Rust-first authoritative rational kernel, PyO3/maturin binding, canonical millimeters, existing module direction and unchanged M1 functionality. Verify the toolchain/binding build route before implementation (M1_IMPLEMENTATION_PLAN.md). Deferred decisions: OCCT binding, solver library, final storage representation, broader Blender release matrix and product name. Immutable entities, IDs/revisions, atomic transactions, error categories and disposable display geometry remain required.
