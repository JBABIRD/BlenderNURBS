# NURBS surfacing project

Status: independent M1 acceptance review recommends **FAIL**. Numerical and Blender findings have reviewed corrections, but mandatory Python quality gates are red and remote Windows CI has not run. M1 remains unaccepted, new feature work is frozen except for acceptance corrections, and M2 has not started.

Goal: an open-source, Blender-integrated precision NURBS modeling system growing toward automotive surfacing workflows. Autodesk Alias is a scope reference, not a parity commitment or a source of code or proprietary test data. Class-A readiness requires explicit customer tolerances, fairness, usable tools, and independently reviewed evidence.

## Review packet

- [Independent M1 acceptance report](M1_ACCEPTANCE.md)
- [Environment inspection](docs/ENVIRONMENT.md)
- [Architecture and mathematical kernel](docs/ARCHITECTURE.md)
- [Roadmap and first milestone approval](docs/ROADMAP.md)
- [Specialist workstreams](docs/WORKSTREAMS.md)
- [Initial backlog](docs/BACKLOG.md)
- [M1 curve contract draft](docs/M1_CONTRACT.md)
- [Revised M1 implementation plan and blockers](docs/M1_IMPLEMENTATION_PLAN.md)
- [M1 foundation evidence and remaining work](docs/M1_PROGRESS.md)
- [Build and test instructions](docs/BUILDING.md)
- [M1 storage and undo decision](docs/ADR-0001-M1-PERSISTENCE.md)
- [Active session task log](docs/SESSION_LOG.md)
- [Coding standards](docs/CODING_STANDARDS.md)
- [Testing and evidence](docs/TESTING.md)
- [Dependency and licensing review](docs/DEPENDENCIES.md)
- [Agent operating rules](AGENTS.md)

The standalone Rust IEEE 754 f64 kernel uses canonical millimeters. Python handles Blender integration, automation and independent reference tests through a separate PyO3/maturin binding. The approved module boundaries, license split and M1 functionality/numerical gates remain unchanged. Larger milestones need separate review. License texts, a directory map and pinned crate provenance/notices are recorded; no release is implied.

The repository directory is C:/Projects/BlenderNURBS. A product name remains undecided; the directory name is not a proposed Blender Extensions listing name.
