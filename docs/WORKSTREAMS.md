# Specialist workstreams

These are planned roles, not claims that five agents are staffed. The lead owns architecture, contracts, milestone scope and integration. Independent contributors may work in parallel against versioned fixture/API contracts.

| Stream | Owned scope | First deliverable | Review / dependency |
|---|---|---|---|
| Kernel | crates/nurbs_kernel, crates/nurbs_domain; separate bindings/nurbs_python | Rust f64 millimeter curve model, evaluator/derivatives and PyO3/maturin contract | Independent Python reference verification; domain/API review before freeze |
| Modeling tools | packages/nurbs_modeling and application commands | Preview/commit/cancel command contract; M2 exact edits | Consumes kernel results, never owns bpy state |
| Analysis | packages/nurbs_analysis | Curve endpoint gap/tangent residuals; later surface curvature and G2 | Kernel derivatives and QA defect fixtures; Blender only draws reports |
| Blender integration | adapters/blender_nurbs | Minimal registration/display, local/world units, undo and persistence spike | Lead scene lease; numerical model contract required first |
| QA / release | tests/reference, fixtures, CI, evidence and license inventory | Analytic fixtures, independent evaluator, negative cases, evidence schema | Must not share production basis/derivative implementation |

QA defines fixtures while kernel defines representation; lead reconciles the fixture exchange contract first. Blender and modeling contributors can build mocks after the command/data contracts are reviewed. Surface analysis starts when derivative contracts are stable. Exchange/topology becomes its own specialist stream before M5.

## Collaboration rules

- Assign unique file ownership and a bounded deliverable before delegation. Shared contracts go through the lead.
- Numerical PRs need a kernel reviewer and independent QA reviewer. Visible behavior needs an inspected screenshot.
- All live MCP access is serialized through one owner, including reads and screenshots. In this planning session the lead is the sole owner; the research subagent was explicitly barred from Blender access.
- Separate disposable Blender processes are allowed for isolated QA, with unique files and no connection to the user's scene. Heavy geometry workers receive immutable data, never bpy handles.
- Review small increments; report unresolved numerical cases rather than masking failures.
- Attach test commands, versions, seeds, residuals and artifact paths to each delivered task. Failed and inconclusive cases block any related quality claim.

## Delegation performed for this packet

A research subagent independently reviewed numerical QA, tolerances, continuity and first-milestone criteria. It recommended independent homogeneous evaluation, analytic derivatives through order two, one-sided knot checks, singularity handling, tensor-based surface G2, adversarial fixtures and explicit limits on sampled claims.

The lead incorporated those findings. The subagent suggested a broader evaluator/seam-checker first milestone; this proposal narrows M1 to curves and endpoint diagnostics, deferring surface seam analysis. No subagent edited repository files or controlled Blender.
