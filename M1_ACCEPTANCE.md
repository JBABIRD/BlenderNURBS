# M1 independent acceptance review

## Final M1 acceptance summary — current decision packet

**Recommendation: CONDITIONAL PASS. Owner conditionally accepted M1 for the first
development prototype on 2026-11-01, retaining every documented limitation and
risk.** This is the
current recommendation; the historical FAIL reproduced later in this document
is superseded and is retained for audit. Passing CI is evidence, not owner approval.

Reviewed candidate: `07a87687d2b4bd4fae962522cccddf75a1249294` on
`dev/m1-acceptance-tooling`, [PR #1](https://github.com/JBABIRD/BlenderNURBS/pull/1).
The final [PR run 41357913864](https://github.com/JBABIRD/BlenderNURBS/actions/runs/41357913864)
completed successfully for that exact head: standalone Rust and Python/non-Blender
integration on **both Windows and Linux**, all four jobs passing. This supersedes
the earlier pending-final-head statements in the repair checkpoint below.

The delivered M1 scope is standalone Rust IEEE 754 f64 rational curves in canonical
millimeters, degree 1–5 open clamped evaluation and first/second derivatives,
endpoint gap/tangent diagnostics with singular handling, bit-exact versioned
storage, immutable entity revisions and atomic transactions, and disposable
Blender curve/control-cage display with undo/redo and save/reopen persistence.
Python remains integration/automation/reference tooling through PyO3/maturin.
No M2 scope or acceptance-threshold relaxation is included.

Acceptance evidence includes 11 Rust and 17 project Python tests, 190 independent
Decimal-100 centered probes, 21 adverse probes, 135 contract probes, four detected
seeded defects, 14 Blender adversarial phases, corrected-wheel combined Blender
create/reopen/undo/redo tests, and a real-host typing/RNA probe. Rust formatting,
Clippy with warnings denied, Ruff and strict mypy pass. Three independent component
reviewers supplied the linked reports below. Seven original viewport screenshots
were independently inspected; they remain baseline visual evidence.

Normalized Decimal position/first/second residual maxima were
`7.239554360041238e-16`, `1.530804154090081e-14`, and
`8.24501589106393e-13`, against unchanged budgets `1e-11`, `1e-9`, `1e-7`.
Finite automotive-scale samples do not prove accuracy for every possible input.
No unresolved demonstrated critical or major defect remains within the tested
supported scope. Historical CI-01 (Python gates) and CI-02 (remote Windows
execution) are resolved by the repair and final-head run.

### Conditions, known limitations and release risks

- **Numerical envelope:** periodic/unclamped curves, derivatives above two and
  other excluded domains remain unsupported. Valid but ill-conditioned inputs,
  extreme weights/parameters, unsafe subnormal arithmetic or excessive coordinate
  spacing may reject explicitly. Large absolute offsets require a suitable local
  frame; serialization preserving bits does not promise evaluability. Zero-speed
  endpoints retain gap diagnostics but cannot receive a tangent pass.
- **Host scope and resources:** display publication supports the active scene in
  Object Mode. Wrong/shared caches and unrepresentable float32 display values
  reject before publication. There is a per-curve cap, but no independently verified
  aggregate memory budget or exhaustive memory-pressure/GUI-context coverage.
  Successful native publication followed by cache cleanup failure returns/stores
  a warning and may leave disposable resources; this is not rollback or permission
  to purge user data.
- **Display evidence:** fixed 128-segment-per-span sampling is neither adaptive nor
  a certified geometric bound. Observed display vertex error is about 0.00011501 mm
  and sampled midpoint-to-segment discrepancy 0.1780107141 mm. Thin overview strokes,
  overlapping straight cages and cages bridging discontinuities remain visual limits.
  The seven screenshots were not recaptured for the typing repair; original GUI
  Escape-cancel evidence was inspected rather than independently replayed in review.
  Meshes/viewport curves never become mathematical authority.
- **Compatibility and storage:** actual Blender coverage is Windows x64 Blender
  5.2.3 LTS with bundled CPython 3.13.13. Linux CI checks the standalone/binding
  path, not Linux Blender. No other Blender/platform matrix is certified. Native
  schema v0 has no implemented migration ecosystem. Boundary stubs describe only M1.
- **Development distribution:** the reviewed wheel/manual-loading path is not yet
  a validated installable Blender package. Native ABI/platform compatibility,
  packaging layout, clean install/enable/disable/reinstall, bundled licenses/notices
  and artifact hashes must be checked for the development build. No automatic
  dependency download, extension-store publication, production stability, latency
  guarantee, Class-A certification or manufacturing suitability is claimed.

### Owner gate and post-acceptance sequence

The owner explicitly accepted only the bounded M1 candidate with these limits for
the first experimental development prototype. Authorized actions are committing
this packet, final-head CI verification, merging PR #1 only after passing checks,
annotated tag `v0.1.0-m1` on verified main, and packaging/testing the Windows Blender
5.2 extension ZIP. These actions do not authorize M2 or production release claims.

After explicit owner acceptance: record the accepted scope and candidate in the
roadmap, ensure PR #1's then-current mandatory checks pass, merge it, and tag the
approved merged baseline. Record the tag and exact merge SHA. Then prepare
**Blender NURBS Prototype 0.1** as an installable development build with its supported
Blender/Python/platform requirements, license notices, installation instructions,
checksums and reproducible build/test evidence. Test installation and persistence
in disposable Blender environments before describing the package as usable.
Any packaging correction must preserve M1 and rerun affected gates; no M2 feature
work is authorized by acceptance, merge, tagging or development packaging.

## Tooling blocker repair, 2026-11-01

Current candidate branch: `dev/m1-acceptance-tooling`, based on `53801e1`.
The historical review below is retained as the record of the original rejection.
Remote repository is now configured as `JBABIRD/BlenderNURBS`; the first main-branch
[Windows/Linux run](https://github.com/JBABIRD/BlenderNURBS/actions/runs/41354971623)
failed its Python tooling gates. The owner authorized a development branch and PR.
No M2 work or Rust/kernel/domain/binding mathematics changes are included.

Ruff formatting and safe fixes were applied to adapters, tests and tools, with
remaining import/line-length/unused-binding errors corrected manually. Strict
mypy remains enabled and Ruff rules are unchanged. The adapter now has explicit
types and checked boundaries for host metadata and curve data. First-party narrow
Blender/mathutils and PyO3 declarations in `typing_stubs` contain no `Any` escape
hatches or blanket ignores. They affect static analysis only. Runtime RNA property
registration is preserved and tested against actual Blender.

Actual local evidence (`artifacts/tooling-repair`, not source-controlled bulk data):

| Check | Result and evidence |
|---|---|
| Rust tests / fmt / workspace Clippy / source boundaries | PASS, `rust-source-checks.json`; 11 Rust unit tests, warnings denied |
| Ruff format / lint / mypy strict / pytest | PASS, `python-tooling.json`; 30 Python/stub files formatted, zero lint/type errors, 17 tests; all eight stub files also pass strict mypy |
| Independent numerical review rerun | PASS, `numerical/adversarial.json` and `verification.json`; recorded project residual maxima reproduced exactly |
| Seeded kernel defect detection | PASS, all four mutants detected; `mutations/report.json` |
| Decimal-100 centered position/first/second normalized residual maxima | 7.239554360041238e-16 / 1.530804154090081e-14 / 8.24501589106393e-13; no failed contracts or adverse successful result outside budget |
| Blender native/host typing contract | PASS, `typing-runtime.json`; 36 native members, real RNA enum, concrete value types and preserved scene objects |
| Blender combined corrected-wheel create/reopen | PASS, `artifacts/acceptance/corrected/blender-combined/{create,reopen}.json`; embedded 17 numerical tests, undo/redo, rollback, save/reopen, scale and isolation |
| Blender adversarial phases | PASS, all 14 process exits zero in `blender-adversarial.json`; individual `blender-*.log` files |

Environment: Rust/Cargo 1.99.1, Ruff 0.14.3, mypy 1.18.2, pytest 8.4.2,
Blender 5.2.3 LTS / bundled CPython 3.13.13. Corrected native wheel hash remains
`fc1b3f144a0d2d904a67e6d8dadb34b0e4eec27a0518823333cb2f3456b8a6fa`.
The initial source-check invocation used system Python 3.10 and failed to import
`tomllib`; rerunning with bundled Python 3.13 passed. This was an interpreter
selection error, not a waived gate.

Reproduce source/Rust checks with bundled Python running `tools/run_m1_checks.py`;
run `tools/acceptance_ci_checks.py run --wheel-dir artifacts/acceptance/corrected/extracted`
using the hash-locked dev environment. Run Blender with `--background --factory-startup
--python-exit-code 1 --python` and `adapters/blender_nurbs/testing/typing_runtime.py`,
then `acceptance_combined.py -- create` and `-- reopen`. Each phase listed in
`blender-adversarial.json` is independently runnable with `acceptance_adversarial.py
-- PHASE`. All use disposable fixtures; the user's live scene was untouched.

[PR #1](https://github.com/JBABIRD/BlenderNURBS/pull/1) is open and unmerged.
The actual [PR workflow run 41357616242](https://github.com/JBABIRD/BlenderNURBS/actions/runs/41357616242)
for `540870a606dadf0aaba902d47f51ff4289b5b18e` passed all four jobs: standalone
Rust and Python/non-Blender integration on both Windows and Linux. Windows job
`125000957019` reports success for wheel build, binding Clippy, analytic/reference
and transaction integration, source boundaries, Ruff, strict mypy and pytest;
job `125000957006` passed Rust formatting, tests and standalone Clippy. Logs and
numerical/tooling artifacts were uploaded successfully. The follow-up extends
the same quality gates to the stub files and records this evidence; its final
head must also pass CI before merge.

**Current recommendation: CONDITIONAL PASS**, superseding the historical FAIL
below for the repaired candidate, subject to final-head CI and owner review of
the already documented conditioning, host-context and baseline visual-evidence
limitations. No unresolved critical or major tooling defects were found in the
reruns. Stubs cover the M1 boundary only and are not a complete SDK. The original
GUI screenshot evidence was not recaptured by this typing-only correction.
Only the owner can accept M1; M2 still requires explicit approval.

## Historical review — superseded FAIL, retained verbatim below

The following report describes the pre-repair state. Its red tooling gates,
missing remote, and required-next-action statements are historical, not current.
Use the final summary above for the current recommendation and owner gate.

Date: 2026-11-01. **Historical recommendation: FAIL — M1 was not accepted.**

The independent kernel and Blender component reviews conditionally pass the bounded
corrected implementation, but mandatory Python quality gates fail and remote
Windows CI has not executed. These are blocking acceptance gaps, not evidence of a
green milestone. No production feature development, M2 work, commits or publishing
was performed during this review; production edits were limited to reproduced
acceptance findings.

## Independence and reviewed revisions

Three newly assigned agents did not implement the reviewed components:

| Reviewer | Scope | Independent report |
|---|---|---|
| `/root/kernel_acceptance` | Rust geometry/domain, algorithms, units, tolerances, serialization, transactions, binding | [Kernel review](docs/reviews/KERNEL_REVIEW.md) |
| `/root/blender_acceptance` | Display, persistence, undo/redo, scene isolation, all seven screenshots | [Blender review](docs/reviews/BLENDER_REVIEW.md) |
| `/root/ci_acceptance` | Windows/Linux workflow and isolated Python tooling | [CI review](docs/reviews/CI_REVIEW.md) |

The lead implemented the original components and coordinated corrections; it is not
the sole numerical reviewer. Reviewers independently verified corrections without
editing production. Reviewer turns briefly hit a session usage limit, then resumed;
the final kernel and Blender reports include completed corrected-build retests.
No agent called live Blender MCP during acceptance. All Blender tests used separate
factory-startup processes and disposable files; the lead retained live-scene ownership.

There are no Git commits or configured remotes. Revisions are identified by hashes:

- Frozen baseline wheel: `364b97f9bba82be6b1af0df83c221aeb07124c2fffc8c0dbed2cc01def8b282e`.
- Corrected wheel: `fc1b3f144a0d2d904a67e6d8dadb34b0e4eec27a0518823333cb2f3456b8a6fa`.
- Final corrected adapter: `9b429b2df6ad90de973be6bc528d8aa1488348fe881b32be65a17d4538ed2903`.

Original artifacts remain under artifacts/m1-completion. Frozen source copies and
the source/hash manifest are under artifacts/acceptance/baseline and
artifacts/acceptance/manifest.json. Corrected evidence is separate; it does not
overwrite the baseline reports, wheel, extracted extension or screenshots.

## Acceptance criteria and evidence

The [roadmap](docs/ROADMAP.md) and [testing contract](docs/TESTING.md) remain the
acceptance standard. Their normalized numerical thresholds were not relaxed.

| Criterion | Result | Evidence |
|---|---|---|
| Blender/Python-independent Rust f64 kernel and domain | PASS | std-only kernel; domain depends only on kernel; independent Cargo tests and source review |
| Validated full knots, positive weights, degree/domain/side rules and typed failures | PASS for tested supported inputs after corrections | 135 independent contract/corruption/transaction probes and project regression tests |
| Analytic lines, polynomial/rational curves, first/second derivatives, repeated knots and degenerate endpoints | PASS on recorded corpus | 17 project Python tests, 11 Rust tests and independent Decimal-100 probes |
| Approved position/first/second budgets | PASS on admitted centered fixtures | Numerical table below; unsupported conditioning is classified explicitly |
| Independent references, seeded-defect detection and finite-difference supplements | PASS on recorded cases | Independent Decimal product-rule reference; existing scalar de Boor oracle; four corrected-source mutants detected; step sweep |
| Lossless versioned storage and units | PASS on recorded cases | f64 bit round trips, CRC/version/corruption/unknown-unit tests, mm/source-unit metadata, physical scale checks |
| Immutable revisions and atomic modeling behavior | PASS under documented contract | Exact-base stale/branch rejection, immutable snapshots, rollback/context cancellation and Blender publication tests |
| Blender enable/disable, create, cancel, undo/redo, save/reopen and cache isolation | CONDITIONAL PASS | Fourteen independent phases plus corrected-wheel/adapter combined Blender tests; supported-context/range limits apply |
| Seven actual viewport views inspected with linked metadata | PASS as baseline visual evidence | All seven independently opened; PNG dimensions and fixture/wheel/report hashes match |
| Benchmark baseline | PASS as measurement only | Original 10,000-call report retained; no latency promise or performance threshold |
| Formatting, Clippy, unit/reference tests and Python quality tooling | FAIL overall | Rust checks pass; Python format/lint/strict types fail |
| Actual remote Windows CI | NOT RUN / acceptance blocked | Workflow configured; no repository destination/ref or authenticated dispatch path established |

Passing samples are observations, not global geometry proofs or Class-A certification.

## Numerical accuracy and tolerance review

Independent references use 100-digit Decimal arithmetic on exact f64 inputs and
separately written piecewise polynomial/product-rule derivatives. They import no
production numerical helpers or the existing scalar oracle. The centered corpus
covers degrees 1–5, nonuniform/non-unit domains, sided repeated knots (including
multiplicity p+1), rational weights and characteristic dimensions
0.1/1000/6000/20000 mm. There are 190 centered accuracy probes and 21 additional
adversarial probes. No corrected adversarial input returned success outside its
tested corresponding budget.

| Normalized quantity | Approved maximum | Frozen project report, independently reproduced | Corrected project report, independently reproduced | Corrected independent Decimal corpus |
|---|---:|---:|---:|---:|
| Position / L | 1e-11 | 2.5579538487363605e-16 | 2.842170943040401e-16 | 7.239554360041238e-16 |
| First normalized-parameter derivative / L | 1e-9 | 2.9103830456733704e-14 | 5.820766091346741e-14 | 1.530804154090081e-14 |
| Second normalized-parameter derivative / L | 1e-7 | 1.1175870895385742e-11 | 2.980232238769531e-11 | 8.24501589106393e-13 |

L and physical residuals use millimeters. The independent reviewer recomputed every
stored maximum and reran the project tests; neither report was accepted merely
because its status field said pass. Corrected values differ because the arithmetic
changed. Evidence: artifacts/acceptance/kernel/corrected/{adversarial.json,
verification.json,existing-python.log,rust-tests.log}.

The reviewed corrective policy uses first-control-point local-origin arithmetic,
coordinate scaling, and weights normalized over the active support. Nonconstant
curves reject when adjacent f64 coordinate spacing exceeds the existing position
budget of 1e-11 times the maximum coordinate displacement from P[0]. Unsafe
normalizations/products/divisions and subnormal active weights/coefficients reject
explicitly. Exactly constant geometry has a documented exception. This narrows the
supported conditioning envelope; it does not change a residual threshold or repair
stored data. Serialization still preserves all bits even when evaluation is unsupported.

Gap/tangent policy is separate: gap in mm, oriented angle in radians, and a caller
speed floor for dC/dt with t normalized to [0,1]. Singular endpoints retain their
gap, omit angle/tangent-pass, and cannot earn a tangent pass. Missing thresholds
produce observations only. No universal automotive tolerance was invented.

## Independent findings and dispositions

No critical defect causing loss of authoritative native geometry was demonstrated.
The following major defects existed in the frozen baseline and required correction:

| ID / severity | Reproduced defect | Corrected disposition |
|---|---|---|
| K-01 Major | Nonzero homogeneous products underflowed to successful zero; inactive global weights also caused automotive-scale active-span errors up to 0.11855578 mm | Resolved in independent retest: scaled local arithmetic, active-support normalization and explicit conditioning rejection |
| K-02 Major | Large-offset input returned success without a conditioning diagnostic; at 1e14 mm, f64 spacing 0.015625 mm exceeds a 2e-8 mm position gate for L=2000 mm | Resolved: explicitly Unsupported; no false world-space precision claim |
| B-01 Major | A scene cache pointer could cause deletion of another scene's display | Resolved: target-scene root membership/shared-use validation before allocation/removal |
| B-02 / B-02a Major | Cleanup failure, then failed console reporting, could raise after native data had already committed | Resolved: successful publication returns/stores an explicit deferred-cleanup warning; console I/O is best effort; selection publication remains inside rollback scope |
| B-03 Major | Float32 display silently clamped 1e300 mm or underflowed 1e-300 mm while publishing canonical data | Resolved: range/shape validation before allocation/RNA assignment; rejected display leaves canonical scene state unchanged |
| B-04 Major | Late display allocation/RNA failure leaked an owned Curve datablock | Resolved: validation first and per-allocation cleanup; independent malformed and post-allocation cases pass |
| B-05 Major | Refreshing an inactive scene lost its owned selection | Resolved by explicit supported-context rejection before mutation; active-scene selection mapping is retained |
| K-03 Minor | Malformed point shape leaked generic ValueError | Resolved: InvalidGeometryError |
| K-04 Minor | Negative derivative order leaked OverflowError | Resolved: InvalidGeometryError |

Independent reviewers conditionally pass their corrected component scopes. There
are no remaining demonstrated major kernel/Blender correctness defects in those
tested scopes. This is not a claim that arbitrary input, memory pressure or all UI
contexts are proven safe.

**Open major acceptance defects/gaps:**

- **CI-01:** mandatory Python tooling is red. Final local run reports 18 files
  requiring Ruff formatting, 127 Ruff lint errors and 51 strict mypy errors in the
  public adapter (including missing/insufficient external/native typing and untyped
  interfaces). pytest passes 17 tests. No blanket ignores, lowered gates or fake
  type coverage were introduced. Full logs are in artifacts/acceptance/ci/python-tooling.json;
  the original 19/148/48 baseline is preserved separately.
- **CI-02:** remote Windows execution is missing. Configuration and local Windows
  results cannot satisfy this requirement.

**Minor limitations:** full-view strokes can be thin and straight cages overlap
their paths; details complement them. Fixed preview sampling is not adaptive or
certified. These do not change the f64 source or justify a precision claim.

## CI status and reproducibility

[Workflow](.github/workflows/kernel.yml) now includes push/PR/manual dispatch,
Windows and Linux Rust jobs, Python 3.13 binding builds, full workspace Clippy,
hash-locked Python tools, pytest/reference/serialization/transaction checks, source
boundaries, Ruff and strict mypy. Later checks and artifact upload run despite an
earlier failed gate; the aggregate remains red. Blender is not required by these jobs.

Selected development tools: maturin 1.16.0, Ruff 0.14.3, mypy 1.18.2 and pytest 8.4.2.
The independent CI reviewer created an isolated environment, verified 12 wheel
hashes/licenses/notices before installing, and preserved intake evidence. Neither
system Python nor Blender's Python was mutated.

**Remote Windows status: NOT RUN. Run URL/ID: none.** This repository has no
commits or remote; gh is absent from PATH. No configured target/authenticated
dispatch route was established. The owner was asked for repository URL/ref and
review-commit/push scope; no destination was supplied. No repository was guessed,
created, published or pushed. That input is required to execute the configured CI.

Local commands and complete output are recorded in the three reviewer reports.
Examples, from the repository root:

```powershell
cargo fmt --all --check
cargo test -p nurbs-kernel -p nurbs-domain --locked --offline
cargo clippy --workspace --all-targets --locked --offline -- -D warnings
```

Clippy for the local bundled interpreter uses the explicit generated PyO3 config
under artifacts/acceptance/corrected; a normal CI development interpreter supplies
its own development library. No Blender program-directory installation is needed.

## Separate Blender acceptance and screenshots

Environment: Blender 5.2.3 LTS/e13b728c6880, bundled CPython 3.13.13 AMD64/GIL enabled,
Windows build 26300; Rust/Cargo 1.99.1 and PyO3 0.27.1. Reproduction details,
phase names and reviewed adapter hashes are in the independent Blender report.
Each phase uses a new `--background --factory-startup --python-exit-code 1` process,
not the user's live session. Baseline create precedes baseline reopen.

The independent reviewer ran all 14 phases after corrections, including ownership,
shared caches, cleanup/reporting failures, real RNA failure cleanup, extreme/tiny
display, inactive/Edit contexts, malformed envelopes, metadata and original
create/reopen/undo tests. They pass on the final adapter hash. The lead additionally
tested the corrected native wheel and corrected adapter together, including 17
numerical tests inside Blender and fresh-process reopen:

```powershell
& 'C:/Program Files/Blender Foundation/Blender 5.2/blender.exe' --background --factory-startup --python-exit-code 1 --python adapters/blender_nurbs/testing/acceptance_combined.py -- create
& 'C:/Program Files/Blender Foundation/Blender 5.2/blender.exe' --background --factory-startup --python-exit-code 1 --python adapters/blender_nurbs/testing/acceptance_combined.py -- reopen
```

Combined artifacts are under artifacts/acceptance/corrected/blender-combined.
Exact native bytes restore on undo/redo/reopen. Measured display centerline error
is approximately 0.00011501 mm and sampled midpoint-to-segment discrepancy
0.1780107141 mm across the fixtures/scales; neither is a certified global maximum
or the evaluator accuracy threshold. POLY/bevel displays remain disposable.

All seven original 1178×857 viewport PNGs were independently inspected:

| Image | Observation |
|---|---|
| [line full](artifacts/m1-completion/screenshots/line_full.png) | Complete straight path; coincident cage is largely occluded |
| [line detail](artifacts/m1-completion/screenshots/line_detail.png) | Endpoint and orange control cross coincide |
| [arc full](artifacts/m1-completion/screenshots/arc_full.png) | Rational quarter arc visibly distinct from angular cage |
| [arc detail](artifacts/m1-completion/screenshots/arc_detail.png) | Smooth path/cage corner resolved; intentional crop |
| [nonplanar full](artifacts/m1-completion/screenshots/nonplanar_full.png) | Complete oblique shape, with thin overview strokes |
| [nonplanar detail](artifacts/m1-completion/screenshots/nonplanar_detail.png) | Distinct cyan path and orange cage |
| [repeated knot](artifacts/m1-completion/screenshots/repeated_full.png) | Cyan strips disconnected; control polygon may bridge the gap |

Fixture, view, environment, wheel and numerical-report hashes match the frozen
baseline. These are baseline visual evidence; they are not recaptured corrected-build
images and do not prove numerical accuracy. The original GUI Escape-cancel report
was inspected, not independently repeated as a new GUI test in this review.

## Required next actions

1. Correct the reported Python format/lint/public typing defects without suppressing
   mandatory gates, then rerun all local quality checks and affected integration tests.
2. Supply the intended remote repository/ref and permitted publication scope; execute
   the Windows workflow and inspect its actual job logs/artifacts. Preserve Linux status separately.
3. Review the explicit conditioning/context/cleanup-warning contracts and confirm the
   final candidate's remaining visual/release limitations before owner acceptance.

No acceptance threshold was relaxed. The feature freeze stays in force except
for acceptance corrections. **FAIL is the overall recommendation until the open
gates have evidence. Only the owner can accept M1; M2 requires separate explicit approval.**
