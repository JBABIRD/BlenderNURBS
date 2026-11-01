# Dependency and licensing strategy

Updated 2026-11-01: Rust 1.99.1, PyO3 =0.27.1 and maturin 1.16.0 are selected for the initial M1 foundation. Cargo.lock and DEPENDENCY_INTAKE.json record the binding's 19 locked crate archives, checked SHA-256 hashes, upstream SPDX identifiers, source URLs and unmodified notices. Other matrix entries remain candidates. This is a development intake record, not release clearance.

## Approved project licensing

- Original standalone kernel/domain value layer: MIT, to support use outside Blender.
- Blender adapter and application/modeling/analysis code: GPL-3.0-or-later.
- Fixture and screenshot assets: prefer project-created CC0 assets with explicit provenance.
- Owner approved this license split on 2026-11-01; see ROADMAP.md. Complete license texts, file-level SPDX identifiers and a directory license map are still required before accepting code. No dependency is approved solely by the project license decision.

The separation is architectural and enables kernel reuse; it is not a mechanism to avoid copyleft obligations. Distribution of the Blender extension must satisfy GPL obligations for the combined work. A standalone MIT kernel does not make the Blender adapter proprietary.

The official Blender Extensions terms require uploaded add-ons to be GPL v3 or later compliant, specify CC0 for binary/assets, and require bundled copyright attribution in the manifest. The exact interpretation for compiled library artifacts and packaging must be resolved before a native release. Avoid assuming all bundled binaries qualify automatically.
Source: https://extensions.blender.org/terms-of-service/
Product naming also needs review: the listing name should not contain Blender.

## Candidate matrix

| Candidate | Role and recommendation | Upstream license / distribution concerns |
|---|---|---|
| Rust toolchain | M1 compiler, Rust/Cargo 1.99.1, x86_64-pc-windows-msvc; pinned in rust-toolchain.toml | Host/build tool, not redistributed; broader platform/distribution audit remains before release |
| PyO3 | =0.27.1 adopted; actual Blender CPython 3.13.13 import passed | MIT OR Apache-2.0; MIT option for dual-licensed crates; archive hashes/notices and all transitive SPDX data in DEPENDENCY_INTAKE.json |
| maturin | 1.16.0 user-installed build tool, pinned in pyproject.toml; actual wheel build passed | Host tool, not bundled; executable SHA-256 E65704FC01FAA6F77C9A9121464E2672F13EB286B0F6ABB0715C8B2AC53DDAD7; upstream https://github.com/PyO3/maturin/tree/v1.16.0 |
| NumPy | Optional Python test/reference tooling only; not the authoritative kernel or a fallback | BSD-3-Clause; retain notices; binary builds may contain BLAS/LAPACK and other notices |
| Python stdlib | Basic model/serialization; no extra runtime JSON library initially | Python/stdlib licensing belongs in runtime distribution audit; normally use host runtime |
| geomdl / NURBS-Python | Optional test oracle and algorithm comparison; not authoritative topology engine | MIT; preserve copyright/license; pin exact release; no assumption of Class-A capability |
| SciPy | Later fitting/optimization/projection prototype; keep optional until measured | Modified BSD; wheel/transitive notices and Blender Python/platform compatibility matter |
| OCCT | Preferred later candidate for B-rep, trims/intersections and STEP/IGES behind an adapter | LGPL 2.1 with additional OCCT exception; notices, license and corresponding-source/relinking obligations need a concrete packaging review; exception is limited, not blanket permissive licensing |
| Eigen / pybind11 | Not M1 dependencies; Rust/PyO3 replaces the earlier C++ acceleration/binding proposal | Any future use requires separate review and intake |
| pytest | M1 test runner | MIT, development-only; retain notice if redistributed |
| Hypothesis | Proposed property-based QA | Verify exact pinned release license/transitives during M1 dependency intake; not yet approved to bundle |
| openNURBS | Optional later 3DM exchange candidate | Toolkit has its own upstream terms and bundled zlib notices; inspect all selected source/license files and exact release before approving; not assumed to provide Rhino's full modeling kernel |

Do not choose a Python OCCT binding based on OCCT's license alone: pythonocc-core, OCP and other distributions have independent licenses, dependencies and wheel matrices. Select a binding only after a dedicated compatibility/provenance spike. Direct C++ integration also creates maintenance/packaging cost.

SISL can be investigated as a separate independent reference if needed; its licensing must be reviewed before incorporation. It is not approved as an M1 dependency. CGAL and other dual/copyleft libraries require package-by-package license review and are not baseline requirements.

## Verified primary sources

- NumPy license: https://numpy.org/doc/stable/license.html
- geomdl license: https://github.com/orbingol/NURBS-Python/blob/master/LICENSE
- SciPy license statement: https://scipy.org/about/
- OCCT overview/license obligations: https://occt3d.com/dev/doc/overview/html/
- OCCT exception text: https://occt3d.com/dev/doc/overview/html/occt_public_license.html
- Eigen licensing FAQ: https://libeigen.gitlab.io/pages/faq/
- pybind11 license: https://github.com/pybind/pybind11/blob/master/LICENSE
- pytest license: https://github.com/pytest-dev/pytest/blob/main/LICENSE
- openNURBS license entry and embedded zlib notice: https://github.com/mcneel/opennurbs/blob/8.x/LICENSE
- Hypothesis testing documentation (functionality, not license verification): https://hypothesis.readthedocs.io/en/latest/

These are upstream moving references, not a release lockfile. Capture source archive hashes, license files and exact tags/commits during intake. No complete openNURBS license clearance is asserted from a single file.

## Dependency intake and release gate

For each adopted component record: name, version/tag/commit, source URL, checksum, purpose, runtime/dev status, direct/transitive relationship, SPDX/exceptions, copyright notices, modifications, source offer/location, binary platform/ABI and security maintenance status. Generate SBOM and THIRD_PARTY_NOTICES from approved records.

Prefer minimal dependencies and GPL-compatible terms. Do not auto-download packages at extension import time. Build extension artifacts reproducibly; review bundled wheels and native libraries, not just PyPI classifiers. Keep standalone test extras outside the extension.

Current crate intake retains MIT/Apache notices, target-lexicon's Apache-2.0 WITH
LLVM-exception terms and unicode-ident's additional Unicode-3.0 notice. No upstream
source was modified. third_party/licenses contains notices only, not implementation
code. The wheel includes these notices and project MIT terms. No source/relinking
obligation is asserted for these permissive components beyond their applicable
notice/license requirements. Host Blender/Python/MSVC runtime and build-tool
distribution are not included; audit any future bundled payload separately.

Before shipping: owner confirms project license; dependency reviewer clears all binaries/assets and source obligations; supply notices, corresponding source where required, install documentation and the chosen Blender Extensions compliance approach. No commercial Alias SDK, proprietary algorithm source, benchmark assets or trademark assets are needed or authorized.
