# M1 progress and evidence — 2026-11-01

## Final acceptance packet — conditional owner acceptance

Current recommendation: **CONDITIONAL PASS**, not the historical FAIL below.
Final candidate `07a87687d2b4bd4fae962522cccddf75a1249294` passed all four
[Windows/Linux PR jobs](https://github.com/JBABIRD/BlenderNURBS/actions/runs/41357913864).
The [final acceptance summary](../M1_ACCEPTANCE.md) records the evidence, numerical
and host limits, baseline screenshot qualifications and remaining packaging risks.
The owner conditionally accepted M1 on 2026-11-01 for an experimental development
prototype, retaining all limits and risks. Final documentation-head CI, PR #1 merge,
annotated `v0.1.0-m1` tagging, Windows Blender 5.2 packaging and exact-ZIP tests are
authorized in that order. They do not authorize M2. The records below describe earlier
checkpoints and do not supersede this current status.

## Historical checkpoint: Python tooling repair and PR verification

The owner authorized `dev/m1-acceptance-tooling` and
[PR #1](https://github.com/JBABIRD/BlenderNURBS/pull/1), which remains unmerged.
Ruff formatting/lint and strict mypy now pass with concrete first-party boundary
stubs and runtime validation. No strictness/rule relaxation or Rust mathematics
change was made. Rust tests/fmt/Clippy, 17 Python tests, independent numerical
probes, four mutation checks, Blender create/reopen/undo/redo, runtime typing and
all 14 adversarial phases passed. The actual PR Windows and Linux jobs passed
for `540870a`; final-head CI must also pass. See the controlling updated
[acceptance report](../M1_ACCEPTANCE.md) for exact evidence and retained limits.
Current recommendation is CONDITIONAL PASS pending final-head CI and owner
review; the historical rejection below is retained. M2 remains prohibited.

## Historical independent acceptance update: FAIL before tooling repair

The independent acceptance review is complete. See
[M1_ACCEPTANCE.md](../M1_ACCEPTANCE.md) for the controlling recommendation and
the three reviewer reports. New feature work remains frozen; M2 is not approved.

Independent reviewers reproduced the original passing tests but found two major
kernel conditioning defects, five major Blender boundary/isolation defects and
two minor binding classification defects. Acceptance-only corrections were made
and independently retested: 11 Rust tests, 17 project Python tests, 190 independent
high-precision centered probes, 21 adverse probes, 135 contract checks and 14
Blender phases pass within their documented scopes. All seven original screenshots
were independently inspected and their hashes/linkage checked. Original evidence
is retained; corrected evidence is under artifacts/acceptance.

The mandatory quality gate is still red: the latest local check found 18 Python
files needing formatting, 127 Ruff lint errors and 51 strict mypy errors. An isolated
Python environment and hash-locked tooling now exist; these gates were not disabled
or silently marked passed. Remote Windows CI is configured but **not run**: no
repository/ref/publication destination has been supplied. No commits/push occurred.
The overall recommendation is FAIL, not acceptance of the component conditional passes.

### Reviewed corrective contracts

- Kernel calculations use local-origin/extent scaling and active-support weight
  normalization. Nonconstant f64 coordinate spacing must fit the existing
  1e-11 times maximum coordinate displacement from P[0]; unsafe underflow/subnormal
  active arithmetic is explicitly Unsupported. No residual threshold was relaxed.
- Blender cache replacement validates the target scene's actual collection membership
  and supports the active scene in Object Mode only. Unsupported contexts/ranges fail
  before allocation/publication. Float32 display over/underflow cannot silently clamp.
- Partial allocations are cleaned. After successful publication, an old disposable
  cache cleanup failure is a successful commit with a returned/stored warning, not a
  raised rollback claim. Console I/O failure cannot erase that warning or raise a
  postcommit failure. Deferred owned resources remain available for investigation.

## Pre-acceptance functional handoff record (superseded by review above)

## Current status: remaining functional work implemented; acceptance still open

The owner accepted the binding/evaluator foundation as intermediate milestones and
requested the five remaining functional steps in order. Those steps are implemented
and locally tested below. Rust IEEE 754 f64 in millimeters remains authoritative.
No M2 work, commits, publishing or changes to the user's live Blender scene occurred.
All new Blender runs used separate factory-startup processes and workspace fixtures.

| Requested step | Implemented behavior | Executed evidence |
|---|---|---|
| 1. Endpoint diagnostics | Gap in mm, oriented tangent angle in radians; explicit normalized-speed floor; singular derivatives retain gap and omit angle/pass | Rust diagnostics plus independent/analytic Python cases, including 0.1–20,000 mm dimensions, rational weights, zero/near-zero derivatives and exactly coincident endpoint control edges |
| 2. Lossless versioned storage | Native curve/document schema v0, exact f64 bits, full knots/weights, canonical mm, source-unit provenance, CRC-32 and SHA-256 envelope | Bit-exact round trips including signed zero/subnormal; truncated/corrupt/unknown-version rejection; safe handling of malformed JSON and units |
| 3. Immutable revisions/transactions | Stable IDs, immutable entity/document snapshots, revision increments, private staging, rollback/context manager, exact-base stale checks | Rust/Python tests for successful commits, late invalid update, rollback, exception cancellation and same-revision divergent branches |
| 4. Viewport display | Rust-evaluated POLY display paths with bevel geometry; separate orange cages/cross markers; dedicated ownership tags/collections | Four fixtures, repeated-knot discontinuities, cache edit isolation, regeneration, shared/unrelated-content refusal, selection preservation; seven inspected viewport screenshots |
| 5. Persistence and undo | Scene-owned native-byte envelope, load/undo/redo refresh, single undo-enabled create/refresh operators | Actual Blender undo/redo restores exact bytes; save and fresh-process reopen; disable/enable; late staging failure leaves original state; actual dialog Escape cancellation |

Storage choice and schema: [ADR-0001](ADR-0001-M1-PERSISTENCE.md).
Reproduction commands: [BUILDING.md](BUILDING.md).

## Final local checks

Verified environment: Rust/Cargo 1.99.1, PyO3 0.27.1, maturin 1.16.0,
Windows 11 build 26300, Blender 5.2.3 LTS (e13b728c6880), bundled CPython 3.13.13
AMD64/GIL enabled. The wheel is cp313-cp313-win_amd64; no abi3 claim.

- **Pass:** 9 Rust tests across kernel/domain; cargo fmt --all --check; workspace
  Clippy with all targets and -D warnings; Python source syntax/license/import checks.
- **Pass:** 16 Python analytic/independent-reference/diagnostic/serialization/
  transaction tests, both in bundled Python and a separate Blender process.
- **Pass:** real operator undo/redo, save/reopen, cache refresh, selection and
  unrelated-object preservation, staging failure rollback, unit-scale/nonuniform
  transform checks and dialog Escape cancellation in a disposable UI.
- **Detected:** four real seeded Rust defects in isolated crate copies: wrong
  weights, wrong knot side, incorrect quotient derivative and final endpoint bug.
  Their intentionally failing tests are evidence of detection, not unresolved failures.
- **Measured:** 10,000 serial PyO3 order-two nonplanar-cubic evaluations after 100
  warmups: 0.004981 seconds in the recorded run (~0.498 microseconds/call), including
  Python call/allocation overhead. CPU reports Intel64 Family 6 Model 186 Stepping 2.
  This is a baseline, not an interactive performance guarantee.

Observed normalized residual maxima remain position/L 2.5579538487363605e-16,
first/L 2.9103830456733704e-14 and second/L 1.1175870895385742e-11, below the unchanged
1e-11/1e-9/1e-7 evaluator budgets on the recorded corpus. L is in millimeters.
Finite-difference step sweeps supplement analytic/reference tests; they are not the
production derivative method or a global proof.

Display is assessed separately: across metric scales 1 and 0.001 and imperial
scale 0.3048, the maximum observed float32 centerline vertex deviation was
0.00011500943868972179 mm. The maximum observed Rust midpoint-to-displayed-segment
distance was 0.17801071408039257 mm for the four-fixture corpus. This is finite
sampling of a uniform 128-segment-per-span preview, not a certified chord bound or
a kernel residual. Scene scale_length itself is stored at Blender precision; tests
use the actual value. Display stroke radii are visual decoration.

## Artifacts and visual inspection

All generated artifacts are under artifacts/m1-completion and ignored by Git:

- checks.json; numerical.json; numerical-blender.json; blender-numerical-smoke.json.
- integration-create.json; integration-reopen.json; ui-dialog-cancel.json.
- fixture.blend; expected_document.bin; unrelated_inventory.json.
- mutations/report.json and per-defect logs; benchmarks.json; build.log and wheels/.
- screenshots.json with fixture/view/environment/source/wheel/report hashes,
  screenshots/ and inspection.md. Seven final images were inspected by the lead.

Representative views: [rational arc](../artifacts/m1-completion/screenshots/arc_full.png),
[nonplanar detail](../artifacts/m1-completion/screenshots/nonplanar_detail.png),
[straight endpoint](../artifacts/m1-completion/screenshots/line_detail.png).
The arc and cage are distinct; the straight line/cage coincide as expected with
endpoint markers visible in detail. The nonplanar full view is thin at overview
scale; the detail resolves the cyan path and orange cage. Repeated-knot cyan strips
are disconnected across the discontinuity; the orange control polygon is not geometry.

First screenshot attempts were **failed** because the splash obscured fixtures and
contrast was insufficient. Those images remain in screenshots-failed-first; the
startup splash was disabled and display styling corrected before final recapture.
The build wrapper initially failed to print maturin's emoji under Windows cp1252;
output encoding handling was corrected, and the full build reran successfully.
The mutation runner initially lacked an executable search path; it now uses the
explicit Cargo executable. No failed attempt is counted as a pass.
The initial disposable UI launches used Blender's default temporary recovery area;
the final capture launcher isolates TEMP/TMP and Blender user settings under the
workspace. No existing user .blend was opened or saved by these tests.

## Classifications, limitations and unresolved acceptance gates

- **Pass:** all checks listed above. No unresolved local test failure remains.
- **Unsupported/invalid, expected:** periodic/unclamped curves, derivatives above
  two, malformed knots/weights/data, corrupt/unknown schemas, guessed unitless scene
  scale, exhausted display resources and stale candidates are rejected explicitly.
- **Singular, expected:** zero or below-policy endpoint derivatives; gap remains
  observable while tangent angle and tangent pass/fail are absent. Exact coincident
  endpoint control edges are treated analytically as stationary rather than using
  quotient cancellation noise as a tangent.
- **Inconclusive/not run:** remote Windows/Linux CI and independent kernel/QA review
  of the remaining numerical/domain work. WSL discovery reports not installed;
  no Linux run was substituted or claimed. No publishing/commit was authorized to
  trigger remote CI. Initial CI definitions include both Rust crates and reference tests.
- Developer follow-up: the suite uses stdlib unittest. Dedicated pytest/Ruff/mypy
  version pins, an isolated Python developer environment and strict Python type/lint
  checks remain outstanding from DEV-01; they were not silently marked complete.
- Accuracy evidence covers finite automotive-scale fixtures, not all ill-conditioned
  f64 inputs. Existing underflow/overflow/collapsed-normalization checks remain;
  no numerical acceptance threshold was relaxed. Preview sampling is not adaptive
  or certified; the UI labels it sampled. Native format is a bounded M1 feasibility
  schema, not a promised release migration ecosystem. Native/backend portability
  beyond the tested Windows/Blender combination remains unclaimed.

The remaining functional request is implemented, but **M1 is not marked accepted or
closed** while those acceptance/review/tooling gates remain. M2 requires M1 acceptance
and the owner's separate explicit approval; nothing in this evidence authorizes it.

## Accepted intermediate foundation record

Status: binding gate passed; initial Rust evaluator implemented and tested. M1 is
in progress, not accepted or complete. No changes were made to the user's scene.

## Binding gate, completed before evaluator implementation

- maturin 1.16.0, Rust/Cargo 1.99.1 and PyO3 =0.27.1 produced
  nurbs_native-0.1.0-cp313-cp313-win_amd64.whl for Blender's actual CPython 3.13.13.
- Generated a local python313.lib from 1656 named exports in the installed
  python313.dll; used explicit interpreter, extension suffix and import-library
  configuration. No generated-import-lib crate feature or Python fallback used.
- Minimal module had only unit/precision metadata and a finite f64 coordinate probe.
  Seven finite fixtures round-tripped bit-exactly, including signed zero, a
  subnormal, a float64-only increment and large/small coordinates. Three nonfinite
  inputs and a string were rejected. Maximum round-trip residual: 0 mm.
- The same test passed in the bundled executable and through live Blender MCP.
  Checked object names, selection, active object and scene scale matched before/after.
- PE dependency inspection confirmed python313.dll and Windows/runtime dependencies.
  The module was not installed into Blender. No viewport behavior was added.

Local artifacts: artifacts/binding-20261101/{standalone.json,blender.json,
minimal-binding.rs,Cargo.lock,dll-dependencies.txt,import-lib/,wheels/}. The minimal
source/lock snapshots preserve the pre-evaluator state. These generated artifacts
are ignored by Git, not ordinary source additions.

## Implemented foundation

- std-only Rust kernel: immutable owned rational curves, explicit full knots,
  positive weights, degrees 1..5 and millimeter control points.
- Analytic positions and derivatives through order two; exact endpoint/knot-side
  selection, typed invalid/unsupported/numerical failures, no silent clamping.
- Separate frozen PyO3 Curve/Jet interfaces with copied inputs/getters.
- Independent Python scalar homogeneous de Boor oracle and analytic line,
  cubic polynomial and exact rational quarter-circle fixtures.
- Native parameter chain rules, repeated/discontinuous knot sides, weight scaling,
  ownership isolation, nonfinite/malformed inputs and conditioning rejection checks.
- Versioned Windows/Linux CI workflow written; not run remotely.

The geometry value type intentionally has no identity or mutable document state;
domain entities/IDs/revisions and transactions are subsequent M1 work.

## Executed checks

| Check | Result |
|---|---|
| Standalone cargo test -p nurbs-kernel --offline | 4 tests passed |
| Python analytic/reference suite against release wheel | 9 tests passed |
| Same suite inside disposable factory-startup Blender | 9 tests passed; scoped scene metadata preserved |
| cargo fmt --all --check | Passed |
| cargo clippy --workspace --all-targets --locked --offline -- -D warnings, explicit PyO3 config | Passed |
| Original Python source syntax/license/import boundary checks | Passed; core std-only manifest verified |
| Locked archive intake | 19 crate archives hashed against Cargo.lock; upstream SPDX/notices recorded |

Maximum observed normalized residuals across the current analytic/oracle corpus:

| Quantity | Maximum | Approved budget |
|---|---:|---:|
| Position / L | 2.5579538487363605e-16 | 1e-11 |
| First normalized-parameter derivative / L | 2.9103830456733704e-14 | 1e-9 |
| Second normalized-parameter derivative / L | 1.1175870895385742e-11 | 1e-7 |

L is in millimeters. Fixed random seed: 20261101. Reports record fixture geometry,
hashes, parameters/sides, physical and normalized residuals, source hashes,
wheel hash, OS/interpreter and elapsed time under artifacts/kernel-20261101.
These are finite-sample observations; independent human numerical review remains
pending. No global accuracy guarantee or Class-A claim is made.

Invalid and unsupported inputs were deliberately rejected as expected. Conditioning
checks reject nonfinite domain widths, collapsed normalized spans/parameters and
underflowed normalized weights; they do not yet constitute a reviewed condition
number/accuracy envelope. Singular endpoint diagnostics and inconclusive solver
reports are not implemented/tested in this slice. No residual gate was relaxed.

Early failed attempts were corrected: Cargo initially needed the binding source
file; a Windows inline-Python quoting error was replaced with a script; maturin
required ext_suffix in explicit PyO3 configuration; two Clippy iterator findings
were fixed. The successful checks above ran after those corrections. License text
fetching from GNU failed; the complete GPL text was retrieved from the versioned
SPDX dataset. No failed attempt is counted as a passing check.

## Remaining work recorded at the foundation handoff (superseded above)

Domain identity/revisions and atomic transactions; schema-v0 mm serialization and
unit transforms; endpoint gap/tangent diagnostic with singular status; Blender
panel/preview/cage; storage ADR and persistence/undo/cancel/cache tests; scoped
scene-preservation checks; actual inspected viewport screenshots and display-error
measurements; benchmarks; expanded conditioning/adversarial and seeded-defect
tests; independent numerical review; full Python lint/type/test tooling; real
Windows/Linux CI runs and distribution audit. Later milestones remain gated.
