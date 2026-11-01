# Agent instructions

## Scope and approval

Architecture and M1 are approved in principle, subject to the owner's Rust-first and millimeter corrections recorded in docs/ROADMAP.md. Update the design and verify Rust, Windows build dependencies, PyO3 compatibility and Blender Python before implementation; report the revised plan and blockers first. M1 functionality remains unchanged. Later phases require separate approval.

M1 remains feature frozen. The current recommendation is CONDITIONAL PASS; the historical FAIL is superseded. The owner conditionally accepted M1 for the first experimental Windows Blender 5.2 prototype with all documented risks retained. Final documentation commit, passing mandatory CI, PR #1 merge, annotated v0.1.0-m1 tag, packaging and exact-ZIP tests are authorized. No new geometry algorithms or tolerance relaxation. M2 requires separate explicit owner approval.

Read README.md, docs/ARCHITECTURE.md, docs/CODING_STANDARDS.md, docs/TESTING.md and the current milestone before work. Follow the user's current instructions if they override these project defaults. Keep patches bounded and preserve unrelated work. No commits, publishing or scene cleanup are implied by a planning task.

## Boundaries

- Kernel and domain code must import without Blender; no bpy, mathutils, GPU, Blender IDs or Blender operators outside adapters.
- Authoritative geometry is float64, explicit rational data with full knot vectors. Display meshes are disposable approximations.
- The authoritative kernel is standalone Rust using IEEE 754 `f64`, without Blender or Python dependencies. Expose it through a separate PyO3 binding built with maturin. Python handles Blender integration, automation and an independent numerical test reference; never substitute it for the production kernel.
- Canonical geometry coordinates, domain entities and length tolerances use millimeters. All authoritative modeling calculations use this convention. Angles use radians, curvature uses inverse millimeters, and knots/weights remain dimensionless. Convert explicitly at Blender and exchange boundaries, honoring scene scale and preserving physical dimensions and unit metadata. Never silently substitute meters.
- Every operation declares supported domains, units, tolerances, failure modes and invariants.
- Avoid silent repairs, implicit unit conversion, automatic tolerance relaxation and unreported approximate results.
- No proprietary implementation copying or unlicensed datasets. Record dependency version, provenance, SPDX identifier, notices and redistribution obligations before adoption.

## Delegation and live Blender ownership

The coordinating agent owns the live Blender scene by default. Maintain one explicit owner in the active session task log; this planning session's owner is the lead coordinating agent.
Only that owner may call live Blender MCP, including screenshots and read-only queries. Subagents use source review, numerical fixtures or separate disposable Blender processes.
To transfer ownership: current owner stops calls and pending jobs, records handoff to a named agent, new owner acknowledges, then resumes. Never infer ownership from silence or a stale filesystem lock.
For future automation use a coordinator-managed lease/lock with session identity and expiry; a stale lock must be investigated before takeover.
Assign disjoint file scopes. Subagents report evidence and assumptions. The lead reviews and integrates their work. Do not allow parallel edits to a shared live .blend file.

Preserve existing user objects, data, selection and view state. Put authorized test objects in a dedicated collection and tag ownership. Scene deletion or cleanup requires the relevant authorization. Prefer disposable fixture .blend files; do not overwrite the user's file. Live scene actions require a before/after inventory and scoped change report.

## Evidence and completion

- Geometry changes require numerical validation against analytic and independent references. Screenshots cannot prove accuracy or continuity.
- Visible changes require actual Blender viewport screenshots, inspected by an agent, with fixture, view and environment metadata. Headless unit tests cannot replace these.
- Report pass, fail, unsupported, singular and inconclusive separately. Finite samples are observations, not global proofs.
- Run checks appropriate to the change. Record commands, versions, residual maxima and failures. Never say a test passed if it was only proposed or unavailable.
- Save reproducible numerical reports and screenshot artifacts for milestones. Keep generated bulk data outside ordinary source commits.
- Do not relax an acceptance threshold to make a failing case pass without a reviewed rationale and explicit approval.
