# Security review of Surfcore Surfacing (v0.115.0, 2026-11-25)

Goal: Surfcore stays free open-source software (GPL-3.0-or-later add-on, Apache-2.0 core). Companies
should be able to use it professionally without taking on risk. This review checks the code for the
practical risks: untrusted files, hidden network access, unsafe code, vulnerable dependencies and an
unclear package content.

## EU Cyber Resilience Act (CRA)

- Free, non-monetised open-source software is outside the CRA's manufacturer obligations. Surfcore is
  not sold and has no paid support, so the CRA does not apply to it as a product.
- A company that builds Surfcore into a product it sells becomes the manufacturer of that product and
  must do its own due diligence on components. This report, the dependency list and `SECURITY.md` are
  meant to make that easy.
- Dates: in force since 10 Dec 2024; reporting of actively exploited vulnerabilities by manufacturers
  since 11 Sep 2026; most other obligations from 11 Dec 2027. (This is not legal advice.)

## What was checked, and the result

| Check | Tool / method | Result |
|---|---|---|
| IGES and STEP readers against hostile files | New mutation fuzz test `surfcore/tests/fuzz_readers.rs` (no dependencies; 4 seed files, 5000 mutations each: replaced characters, extreme numbers such as 1e308 / NaN / -1, deleted, duplicated, swapped and truncated lines). Each read must finish within 20 s, never panic, and return only well-formed geometry. | **Fixed.** 15,000 mutated IGES files: no finding. Mutated STEP files: 38 of 5,000 gave trim loops with non-finite numbers or a surface whose evaluation overflowed. Both readers now pass every face and curve through one check (`iges_read::sanitize`): wrong counts, non-finite or absurd numbers (beyond 1e9 file units) and non-finite trim loops are dropped with a warning. Afterwards: 20,000 mutated files, 0 findings. |
| Known vulnerabilities in Rust dependencies | `cargo audit` (RustSec database, 1567 advisories) | **Fixed.** pyo3 0.27.2 had RUSTSEC-2026-0176 (out-of-bounds read in `PyList`/`PyTuple` iterator `nth`) and RUSTSEC-2026-0177 (missing `Sync` bound on `new_closure`). Surfcore calls neither, but pyo3 is now 0.30.1: 0 vulnerabilities. |
| Python add-on code | `bandit` (19,939 lines) | No issues. |
| Unsafe Rust | search for `unsafe` in `surfcore` and `surfcore-py` | None in our code. |
| Network access | search for sockets, HTTP, URL opening | None. The add-on never connects to a network; the manifest declares only the `files` permission ("Import and export IGES and STEP files"). |
| Code execution from data | search for `exec`, `eval`, `pickle`, `subprocess`, `os.system` | None. Data in `.blend` files (custom properties) is read with `json.loads` only. |
| File writes | review | Only the IGES export (to the path the user picks) and a copy of the native module in the extension's user folder. |
| Native module loading | review of `_load_native` in `__init__.py` | The copy of `surfcore_py.pyd` is named after its SHA-256 and only loaded when the hash matches the shipped file; written atomically, in a per-user folder. |
| Data passed from Python to the core | review of `surfcore-py/src/lib.rs` | Every surface and curve is built through validating constructors (knot counts, net size, finite points, positive weights); invalid data is a Python error. The file readers run inside `catch_unwind`. |

Regression tests after the changes: all Rust tests (`build5.cmd`), `dev/smoke_test.py` 155 passed / 0
failed, `dev/smoke_test_mm.py` 155 passed / 0 failed.

## Dependencies shipped in the native module

Runtime crates (`cargo tree -e normal`): `surfcore` (own, no dependencies), `surfcore-py` (own),
`pyo3` 0.30.1, `pyo3-ffi` 0.30.1, `once_cell` 1.21.4, `libc` 0.2.191; build-time only (proc macros):
`pyo3-macros` / `pyo3-macros-backend` 0.30.1, `syn` 3.0.10, `quote` 1.0.47, `proc-macro2` 1.0.107,
`unicode-ident` 1.0.27, `heck` 0.5.0. The Python side uses only Blender's own modules (`bpy`, `bmesh`,
`gpu`, `mathutils`) and the Python standard library.

## Remaining risks and recommendations

- A hostile file can still be slow to import (a valid but huge model); it cannot run code or crash
  the importer's checks. Fuzzing covered the readers, not every modelling tool.
- `.blend` files from other people: Blender itself can run scripts stored in them when "Auto Run
  Python Scripts" is on. Companies should keep it off (Blender's default). Surfcore adds no such path.
- The package and the native module are not code-signed. Each release lists the SHA-256 of the zip
  (`*.zip.sha256`) so a company can check it received the published file.
- Development only: the "Blender MCP" add-on used for automated testing runs any Python sent to
  `127.0.0.1:9876`. It is not part of Surfcore; never install it on production machines.
- Repeat with every release: `cargo audit`, the fuzz test (`SURFCORE_FUZZ_ITERS=5000 cargo test
  --release --test fuzz_readers`), `bandit -r blender_addon/surfcore_surfacing`.

## Sources

- [EU Commission: CRA reporting](https://digital-strategy.ec.europa.eu/en/policies/cra-reporting)
- [CMS: the CRA's reporting regime is here](https://cms.law/en/lux/legal-updates/ready-respond-report-the-cyber-resilience-act-s-reporting-regime-is-here)
- [Travers Smith: CRA reporting requirements are now live](https://www.traverssmith.com/knowledge/knowledge-container/the-eu-cyber-resilience-acts-vulnerability-and-incident-reporting-requirements-are-now-live/)
- [Pinsent Masons: CRA compliance](https://www.pinsentmasons.com/Out-Law/Analysis/Cyber-Resilience-Act-major-shift-EU-cybersecurity-compliance)
- [RustSec RUSTSEC-2026-0176](https://rustsec.org/advisories/RUSTSEC-2026-0176), [RUSTSEC-2026-0177](https://rustsec.org/advisories/RUSTSEC-2026-0177)
