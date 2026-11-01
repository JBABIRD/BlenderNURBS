# Coding standards proposal

## General

Use small cohesive modules, typed public APIs and explicit exports. Python modules/functions use snake_case, types PascalCase, constants UPPER_SNAKE_CASE. Format with Ruff at 100 columns; lint with Ruff and type-check public packages with mypy strict mode after versions are pinned in M1. Document algorithm references, units, array shapes, domains, error behavior and numerical conditioning.

M1 should choose and test Python compatibility explicitly: current shell is 3.10 and current Blender uses 3.13. Avoid promising compatibility solely from syntax; dependency support and real interpreter tests matter. Keep developer dependencies outside the shipped extension.

Use dataclasses/value objects and typed status enums. Inputs are validated at public boundaries. Do not mutate caller arrays, use global document state, catch exceptions without actionable context, or import Blender outside its adapter. Keep logs structured and avoid proprietary model contents.

## Numerical code

Rust IEEE 754 f64 is authoritative; canonical length is millimeters. Conversions to float32 are explicit display boundaries. Angles use radians, curvature inverse millimeters and knots/weights are dimensionless. Names distinguish degree from order, Cartesian from homogeneous coordinates, and physical from parametric derivatives. Use full knot vectors and explicit knot-side behavior. Python reference algorithms are independent test code, never a runtime fallback.

No unexplained epsilon, default allclose, blanket coordinate rounding, tolerance inflation or silent clamping. A tolerance object supplies units and algorithm-specific scales. Use stable linear algebra and check rank/convergence. Any approximation reports deviation and evidence level. Unsupported or singular cases must remain observable.

Document algebra and a reference for nontrivial formulas; review derivative/continuity code with the kernel and QA specialists. Never translate proprietary SDK code. Benchmark before vectorization or native rewrites; retain deterministic fixtures.

## Changes and reviews

One backlog outcome per bounded patch where practical. Include problem, behavioral change, tests, residuals, screenshots for visible changes and known limits. Reviewers check module boundaries, scene preservation, cancellation/undo, numerical evidence and license provenance. Add regression cases for substantive defects; avoid tests that merely duplicate an implementation formula without independent evidence.

Use separate numerical, integration and visual checks. Update public contracts and schema migrations alongside changes. Do not approve one's own numerical algorithm as the only reviewer. Require kernel+QA review for tolerance changes and architecture review for new runtime dependencies.

## Rust kernel and Python bindings

Use a standalone Rust core without Python/PyO3/Blender dependencies and a separate PyO3 binding built with maturin. Pin Rust, crate dependencies and build tooling after intake; use rustfmt, Clippy and cargo tests. Prefer safe Rust and immutable private fields/read-only accessors; isolate and justify any unsafe FFI. Validate copied inputs and map typed failures without panic-based public control flow. Document allocator/thread rules; no Python or scene references in core workers. Build reproducible target/interpreter wheels and compare against independent Python references. C++/pybind11 is not the M1 kernel strategy.

## Licensing and contribution hygiene

Approved SPDX split: MIT for standalone original kernel/domain value code; GPL-3.0-or-later for Blender adapter and application tooling. Record the binding directory in the license map before contributions. Add full license texts and correct file headers; preserve upstream notices. A contributor sign-off/DCO policy may be adopted; no CLA is assumed.
