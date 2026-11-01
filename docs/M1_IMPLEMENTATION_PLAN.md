# Revised M1 plan and pre-implementation verification

Date: 2026-11-01. Current status: the owner subsequently instructed verification
and implementation. The minimal binding gate passed in bundled Python and live
Blender, then initial Rust curve work began. See M1_PROGRESS.md and BUILDING.md.
The observations/blockers below are the historical preflight snapshot; maturin
absence, import-library setup and local binding compatibility are now resolved
for the tested Windows/CPython combination. M1 functionality remains unchanged.

## Implementation sequence

1. Finish license texts/map and dependency intake. Pin Rust, PyO3, maturin and test
   tools with provenance/notices and lockfiles. Use explicit tool/interpreter paths.
2. Resolve the Windows Python import-library route. In a disposable fixture build
   a minimal PyO3/maturin extension for GIL-enabled CPython 3.13, Windows x64. Inspect
   its wheel tag and dependencies, then import/call it in actual Blender. Keep all
   build/install outputs outside Blender's program directory. Stop on failure.
3. Freeze immutable Rust curve/domain/result contracts in millimeters, including
   IDs/revisions, knot-side semantics, conditioning policy and unit-tagged schema.
   Implement standalone Rust f64 validation/evaluation and analytic derivatives
   through order two. Develop the independent Python homogeneous oracle separately
   from production algorithms; require independent numerical review.
4. Add endpoint gap/tangent diagnostics, f64/mm serialization and explicit unit
   conversions. Verify analytic, adverse, one-sided, singular, binding and round-trip
   fixtures against the unchanged normalized acceptance budgets.
5. Add the minimal Blender panel/preview/control cage and persistence ADR, atomic
   commit/cancel/undo and stale-revision checks. Use disposable scenes; measure
   display deviation in millimeters. Capture/inspect actual viewport screenshots.
6. Assemble numerical JSON, environment/source hashes, benchmarks and Windows/Linux
   CI evidence. M1 closes only after every required gate and review passes.

## Verified local observations

| Component | Observation | Evidence classification |
|---|---|---|
| Rust | rustc 1.99.1 (58cf8f9c3, 2026-10-13), LLVM 23.1.1 | Version query passed |
| Cargo | 1.99.1 (5f94df478, 2026-08-27) | Version query passed |
| rustup | Active stable-x86_64-pc-windows-msvc; matching target installed | Inventory passed; stable alias not yet project-pinned |
| Shell PATH | rustc/cargo/rustup/MSVC/maturin not discoverable by Get-Command | Configuration gap; absolute Rust paths work |
| MSVC | VS 2019 BuildTools; compiler 19.29.30159, linker 14.29.30159.0; files under VC/Tools/MSVC/14.29.30133 | Discovery/banner checks; no C++ project built |
| Other VS | VS 2026 BuildTools registered; x64 C++ component query returned only VS 2019 | Do not assume newer C++ tools installed |
| Windows SDK | 10.0.19041.0 x64 kernel32.Lib and ucrt.lib present | File checks passed |
| Native Rust smoke | Tiny std-only program compiled, linked and ran, reporting f64 size 8 | Passed; no geometry accuracy or PyO3 claim |
| Blender | Live MCP reports 5.2.3 LTS | Read-only runtime query passed |
| Blender Python | CPython 3.13.13, MSC v.1944, AMD64, GIL enabled | Live and bundled-executable queries agree |
| Extension ABI | win-amd64, SOABI cp313-win_amd64, suffix .cp313-win_amd64.pyd | Runtime query; initial target is version-specific |
| Blender Python dev files | Python.h and libs/python313.lib absent at reported include/lib paths; python313.dll exists beside blender.exe | Expected import-library build route unresolved |
| maturin | Not on PATH; absent in shell Python pip and bundled Python module lookup | Setup blocker; not installed by this task |
| PyO3 | 0.27.1 documentation supports this CPython generation and requires Rust >=1.74 | Upstream compatibility evidence only; not installed/pinned or locally built |

Executable paths:
- Rust tools: C:/Users/jba13/.cargo/bin/
- Blender: C:/Program Files/Blender Foundation/Blender 5.2/blender.exe
- Bundled Python: C:/Program Files/Blender Foundation/Blender 5.2/5.2/python/bin/python.exe

Shell Python remains 3.10.11. It must not implicitly select a cp310 wheel for Blender.
Select Blender Python explicitly through maturin's interpreter option and the PyO3
configuration as applicable; verify the printed build configuration.

## Technical blockers and limits

- **Build setup:** maturin and project dependency intake/version pins are missing.
  Install only into an isolated build environment after recording provenance.
- **Windows binding link route:** Blender's reported development paths lack its
  import library. Prefer a compatible external x64 CPython 3.13 development
  installation/library for the build, followed by actual Blender import testing.
  PyO3 also documents experimental generated import libraries; that option requires
  its own intake/configuration test. Missing Python.h alone is not proof that a
  Rust-only PyO3 build cannot work. No workaround is silently enabled here.
- **Local binding compatibility:** no PyO3/maturin wheel has been compiled/imported.
  The successful Rust executable does not establish extension/DLL compatibility
  with Blender's newer MSVC-built Python. Verify the chosen combination before
  full kernel work; upgrade build tools only if evidence requires it.
- **Review/evidence:** no geometry, integration, screenshot, benchmark or Linux CI
  gates have run. Independent review remains required; preflight is not M1 acceptance.

These are setup/verification blockers, not grounds to replace Rust or millimeters.
No product implementation or package installation was performed in this revision.

## Commands and artifacts

Ran Get-Command for tool discovery, rustup show, rustc -vV, cargo -V, vswhere with
the Microsoft.VisualStudio.Component.VC.Tools.x86.x64 requirement, explicit SDK/dev
file checks, shell pip show maturin and bundled Python sysconfig/module queries.
MSVC tools invoked without arguments printed their banners/usage (nonzero exit);
these were discovery results, not passing C++ compilation tests.

Rust smoke commands (executed from repository root):

```powershell
& "$env:USERPROFILE\.cargo\bin\rustc.exe" artifacts\preflight-20261101\rust_smoke.rs -o artifacts\preflight-20261101\rust_smoke.exe
& .\artifacts\preflight-20261101\rust_smoke.exe
```

Both exited successfully; output: `Rust f64 bytes: 8`. Source and executable remain
in artifacts/preflight-20261101 for local reproduction, not ordinary source delivery.
This is a toolchain probe, not a kernel implementation or an IEEE conformance test.

## Primary compatibility sources

- [PyO3 0.27.1 requirements](https://pyo3.rs/v0.27.1/): documented Rust/Python support;
  inspected as a compatibility baseline, not asserted to be latest or adopted.
- [PyO3 build configuration and Windows linking](https://pyo3.rs/v0.27.1/building-and-distribution):
  interpreter selection, extension packaging and import-library options.
- [PyO3 changelog](https://pyo3.rs/v0.27.1/changelog.html): Python 3.13 support recorded
  from 0.22.0; this does not select that older release.
- [maturin installation](https://www.maturin.rs/installation) and
  [bindings](https://www.maturin.rs/bindings): build tooling/interpreter/ABI options.
- [Rust MSVC prerequisites](https://rust-lang.github.io/rustup/installation/windows-msvc.html):
  linker, libraries and SDK requirements.

Live scene query observed METRIC, scale_length=1, length_unit=METERS, objects Camera,
Light and NURBS_Test_Curve, no selected objects and active NURBS_Test_Curve. The
adapter will convert 1000 canonical mm to 1 Blender unit at this scale. Existing
scene settings are user-owned; no unit, object, selection, view or file changes made.
The final read-only query returned the same object names, selection/active state
and unit settings. This is a scoped metadata comparison, not a full geometry hash.
