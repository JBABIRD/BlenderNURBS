# Independent M1 CI and Python tooling review

Reviewer: `/root/ci_acceptance`, 2026-11-01. This agent did not implement the M1
kernel, domain, binding or adapter. Scope was CI/developer tooling only; no production
code was formatted, type-suppressed or otherwise changed. No live Blender/MCP access,
commit, push, repository creation, login or secret-value inspection occurred.

Recommendation for these gates: **FAIL / not ready for M1 acceptance**. The
non-Blender functional test gate passed independently, but the required Python
tooling gates fail and remote Windows CI has not executed.

## Remote CI status

`git remote -v` produced no remote. The repository has no commits; the lead's
`git log -1` reports an unborn master branch. `Get-Command gh` found no executable.
An environment-name-only check found GH_PAGER, but no GH_TOKEN/GITHUB_TOKEN variable.
These observations do not prove every possible credential store is empty; they
provide no configured target or authenticated dispatch path for this review.

**Remote Windows result: NOT RUN / inconclusive.** No remote run ID or URL exists.
Do not describe the local Windows environment as remote CI. The owner/lead must
identify the remote repository and permitted source publication/ref before a real
run can be dispatched and its jobs/artifacts inspected.

The revised `.github/workflows/kernel.yml` preserves Windows/Linux matrices and adds:

- Manual workflow_dispatch as well as push/pull_request triggers; read-only repository
  permissions and finite job timeouts.
- A standalone Rust job running pinned-toolchain metadata, fmt, both Rust crates'
  unit tests and Clippy without installing Python/Blender dependencies.
- Separate Python/binding jobs with Python 3.13, hash-locked dev dependencies,
  maturin wheel build, **full workspace/binding Clippy after interpreter setup**,
  analytic/reference/serialization/transaction tests and boundary checks.
- Ruff format/lint, strict mypy on the public adapter and pytest via a recorder that
  runs every Python gate even if another one fails. The aggregate exits nonzero on
  any failure; there are no blanket ignores, continue-on-error or lowered thresholds.
- Rust checks after formatting, and binding/non-Blender/Python checks after build,
  use `!cancelled()` so an earlier failed gate does not hide subsequent results.
  Failed Rust log files and Python numerical/tooling JSON are uploaded with always().

This is configuration, not execution evidence. The workflow has not been validated
by GitHub's runner/service because no remote execution was possible.

Primary service references inspected:
[GitHub workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax)
and [manual workflow dispatch](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow).
Manual dispatch requires a workflow on the default branch and repository write access.

## Isolated local tooling and provenance

Environment: artifacts/acceptance/ci/venv, CPython 3.13.13, created with user-installed
uv 0.13.5 from the bundled interpreter; include-system-site-packages=false. No package
was installed into Blender or system Python. The venv intentionally has no pip;
offline installation used uv pip against reviewed local wheels.

Direct pins in requirements-dev.txt:

| Tool | Version | Upstream license |
|---|---|---|
| maturin | 1.16.0 | MIT OR Apache-2.0 |
| Ruff | 0.14.3 | MIT |
| mypy | 1.18.2 | MIT |
| pytest | 8.4.2 | MIT |

requirements-dev-lock.txt locks 12 direct/transitive packages with SHA-256 hashes
and platform markers. `tools/acceptance_ci_checks.py intake` downloaded each Windows
CPython 3.13/universal wheel from its versioned PyPI JSON URL, verified the published
SHA-256, and extracted/recorded declared license metadata and unmodified notices
**before installation/use**. Artifacts:

- artifacts/acceptance/ci/dev-tool-intake.json: versions, source/project URLs, wheel
  hashes, SPDX expressions/metadata, requires-Python/dependencies and obligations.
- artifacts/acceptance/ci/wheels/ and notices/: exact downloaded wheels and notices.
- Transitive licenses include colorama BSD-3-Clause, iniconfig/mypy-extensions/pluggy
  MIT, packaging Apache-2.0 OR BSD-2-Clause, pathspec MPL-2.0, Pygments BSD-2-Clause,
  and typing-extensions PSF-2.0. Preserve their respective notices if redistributed;
  modified MPL-covered sources require applicable source availability. No tools are
  bundled into the application wheel and no upstream source was modified.

This is development-tool intake, not a full release/binary supply-chain clearance.

## Independently executed results

The command was:

```powershell
& 'C:/Program Files/Blender Foundation/Blender 5.2/5.2/python/bin/python.exe' tools/acceptance_ci_checks.py run --python 'C:/Projects/BlenderNURBS/artifacts/acceptance/ci/venv/Scripts/python.exe'
```

The runner only reads artifacts/m1-completion/extracted, sets a subprocess Python
path to that binding and tests/, and never rewrites the accepted wheel/extraction.
Full commands, exit codes and stdout/stderr are preserved in
artifacts/acceptance/ci/python-tooling-baseline.json (initial snapshot) and
python-tooling.json. The baseline did not silently pass red gates:

| Check | Independent result |
|---|---|
| Ruff version | Pass: 0.14.3 |
| mypy version | Pass: 1.18.2 |
| pytest version | Pass: 8.4.2 |
| Ruff format --check adapters tests tools | Fail: 19 files requested reformatting at that snapshot |
| Ruff check adapters tests tools | Fail: 148 findings at that snapshot |
| mypy --strict adapters/blender_nurbs --exclude testing | Fail: 48 errors in the public adapter |
| pytest -q tests/test_curves.py tests/test_m1.py | **Pass: 16 tests, 0.12 seconds**, no Blender process/import required |

Counts include two newly authored independent-review test scripts in the workspace;
the production adapter/tests/tools already exhibit formatting, long-line/import and
other style issues. Counts are snapshots, not a claim that concurrently corrected
source will have identical counts. The original baseline JSON is retained unchanged.

The CI recorder itself was formatted/linted independently and passed strict mypy;
that fact does not imply the production adapter passed. The initial venv resolution
attempt warned about a managed Python download and a fallback build interpreter;
the lock was then regenerated with the explicit installed CPython 3.13 interpreter,
no Python downloads, universal target resolution and hashes before installation.

## Findings and severity

- **Critical:** none established in this tooling-only review.
- **Major CI-01:** mandatory remote Windows CI execution is absent. Configuration and
  local test results cannot satisfy the requested remote gate. Resolve target/ref/
  authentication and inspect an actual run plus artifacts before acceptance.
- **Major CI-02:** strict public Python type gate fails (48 errors): untyped public
  functions/calls, missing native typing information and missing Blender/mathutils
  stubs. Do not fix this with broad Any, ignored imports or disabled strictness.
  Provide accurate binding/adaptor annotations/stubs and retest separately.
- **Minor CI-03:** Python Ruff formatting/lint gates fail. Apply bounded corrections
  under the acceptance freeze and independently rerun; do not present a rewritten
  style baseline as previously passing evidence.

The lead is correcting numerical/scene-isolation findings separately. This review
does not certify those components. No M2 work is authorized by this report.
