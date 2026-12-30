# Security review of Surfcore Surfacing and Surfcore Exchange (v0.495.0, 2026-12-30)

Goal: Surfcore stays free open-source software (GPL-3.0-or-later add-on, Apache-2.0 core). Companies
should be able to use it professionally without taking on risk. This review checks the code for the
practical risks: untrusted files, hidden network access, unsafe code, vulnerable dependencies and an
unclear package content. It replaces the review of v0.115.0 (2026-11-25).

**This is the project's own review, made with an AI assistant and the tools named below. It is not an
independent audit and not a certificate.**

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
| IGES and STEP readers against hostile files | Mutation fuzz test `surfcore/tests/fuzz_readers.rs`, 5000 mutations of each seed file | No finding. |
| Known vulnerabilities in Rust dependencies | `cargo audit` (RustSec database, 1711 advisories), 16 crates in the lock file | 0 vulnerabilities. |
| Python code of both add-ons | `bandit`, 138,927 lines of code | No issues. One exception is marked in the code (random numbers for display colours). |
| Network access | search for sockets, HTTP, URL opening | None. The manifests declare only the `files` permission. |
| Code execution from data | search for `exec`, `eval`, `pickle`, `subprocess`, `os.system`; every place where a command is started by a stored name | **One finding, fixed in v0.495.0.** An imported Surfcore marking menu file could hold any Blender command behind any label, also one that runs a script; it would have started when the user chose that entry. Now only Surfcore's own commands and a short fixed list of Blender's are taken, and none with a path; everything else is left out and named in a message. No case of misuse is known. |
| Commands stored in `.blend` files (construction history, Query Edit) | review of every call | Started only for Surfcore's own tools: the stored data is passed in an option only those have. Data is read with `json.loads` only. |
| Settings files from others (marking menus, Alias profiles, Surface Checker phases, history presets) | review; about 8,900 damaged phase and profile files in a test; prepared menu files in the smoke test | Refused with a message or read as valid settings; no other error. Packed profiles are limited in size. |
| Unsafe Rust | search for `unsafe` in `surfcore` and `surfcore-py` | None in the core. Two short blocks in the Python bridge (new since the last review), both only reinterpret plain numbers as bytes or back, with the length and alignment checked. |
| Windows calls (`ctypes`) | review | Title, size and place of Surfcore's own window, the outlines and names of installed fonts, and which program is in front. Nothing is written to other programs or the registry. |
| Files read without a click | review | Its own settings, and the profile of an installed Alias for the marking menus (only names of known commands are taken from it). Nothing leaves the computer. |
| File writes | review | IGES and STEP export, reports, tables, presets and menu exports to the path the user picks; settings and the optional shader library in Blender's user folders; one small picture for a display shade in the temp folder; the verified copy of the native module. |
| Native module loading | review of `coreload.py` | The copy is named after its SHA-256 and only loaded when the hash matches the shipped file; written atomically, in a per-user folder. |
| Data passed from Python to the core | review of `surfcore-py/src` | Surfaces and curves are built through validating constructors; invalid data is a Python error. The file readers run inside `catch_unwind`. |
| Personal data in the packages | automatic search before every release | The release stops if the maintainer's user name, computer name, paths or email are found. |

**Since v0.496.0:** beside each package lies the list of its software parts (`.cdx.json`, CycloneDX 1.6). At every push GitHub runs the
tests that need no Blender and the security checks, and builds the packages from the published source
(`.github/workflows/build.yml`). The packages in `releases/` are still the ones built on the maintainer's computer.

## Dependencies shipped in the native module

Runtime crates (`cargo tree -e normal`): `surfcore` (own, no dependencies), `surfcore-py` (own),
`pyo3` 0.30.1, `pyo3-ffi` 0.30.1, `once_cell` 1.21.4, `libc` 0.2.191; build-time only:
`pyo3-macros` / `pyo3-macros-backend` 0.30.1, `pyo3-build-config` 0.30.1, `target-lexicon` 0.13.5,
`portable-atomic` 1.15.0, `syn` 3.0.10, `quote` 1.0.47, `proc-macro2` 1.0.107, `unicode-ident` 1.0.27,
`heck` 0.5.0. The Python side uses only Blender's own modules (`bpy`, `bmesh`, `gpu`, `mathutils`,
`numpy`) and the Python standard library. Licence texts: `LICENSES/`.

## Remaining risks and recommendations

- A hostile file can still be slow to import (a valid but huge model). Fuzzing covered the readers,
  not every modelling tool.
- `.blend` files from other people: Blender itself can run scripts stored in them when "Auto Run
  Python Scripts" is on. Companies should keep it off (Blender's default). Surfcore adds no such path.
- The package and the native module are not code-signed. Each release lists the SHA-256 of the zip
  (`*.zip.sha256`) so a company can check it received the published file.
- The packages in `releases/` are built on the maintainer's computer, not by a public build service; nobody else has
  confirmed yet that they come from the published source.
- No independent person or company has checked the code.
- Repeat with every release: `cargo audit`, the fuzz test (`SURFCORE_FUZZ_ITERS=5000 cargo test
  --release --test fuzz_readers`), `bandit` on both add-ons.

## Certificates

Surfcore has none today. What exists, and what fits a free open-source add-on:

| | What it covers | State |
|---|---|---|
| OpenSSF Best Practices Badge | how an open-source project is run (free, own statement, public) | not applied for |
| Code signing | who published a file, and that it was not changed | not signed |
| Independent audit or penetration test | the code, by somebody else | not done |
| EU Cyber Resilience Act, article 25 | voluntary security attestation for open-source software | programme not in place in the sources found (April 2026) |
| BSI BSZ (EN 17640), Common Criteria | one version of a product with security functions, by a recognised laboratory | not planned |
| ISO/IEC 27001, TISAX, SOC 2 | an organisation, not a piece of software | does not apply to the add-on |

## Sources

- [EU Commission: CRA reporting](https://digital-strategy.ec.europa.eu/en/policies/cra-reporting)
- [CMS: the CRA's reporting regime is here](https://cms.law/en/lux/legal-updates/ready-respond-report-the-cyber-resilience-act-s-reporting-regime-is-here)
- [Travers Smith: CRA reporting requirements are now live](https://www.traverssmith.com/knowledge/knowledge-container/the-eu-cyber-resilience-acts-vulnerability-and-incident-reporting-requirements-are-now-live/)
- [Pinsent Masons: CRA compliance](https://www.pinsentmasons.com/Out-Law/Analysis/Cyber-Resilience-Act-major-shift-EU-cybersecurity-compliance)
- [RustSec RUSTSEC-2026-0176](https://rustsec.org/advisories/RUSTSEC-2026-0176), [RUSTSEC-2026-0177](https://rustsec.org/advisories/RUSTSEC-2026-0177)
- [OpenSSF Best Practices Badge criteria](https://www.bestpractices.dev/criteria)
- [CRA article 25](https://www.springlex.eu/en/packages/cra/cra-regulation/article-25/), [ORC statement on attestations, April 2026](https://newsroom.eclipse.org/node/43783)
- [BSI: BSZ](https://www.bsi.bund.de/dok/bsz-en)
