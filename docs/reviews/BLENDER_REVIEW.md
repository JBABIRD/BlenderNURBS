# Independent Blender M1 acceptance review

Reviewer: `/root/blender_acceptance`, spawned specifically for acceptance; no role
in implementing these components. Date: 2026-11-01. No production source, live
Blender MCP, user scene, original accepted wheel or original M1 artifact was edited.
Only the assigned reviewer runner, this report and independent artifact directory
were written. The lead retains live Blender ownership.

## Scope and evidence

Reviewed the complete Blender adapter, persisted envelope, display generation,
selection/context handling, cache ownership, load/undo/redo handlers and provided
integration/visual runners. Independently reran the reported integration procedure
and fresh-process reopen, redirecting its RUN directory to the review artifacts.
Added separately authored adversarial checks rather than relying only on the
implementer's original passing cases.

Commands use a separate factory process per phase:

```powershell
& 'C:/Program Files/Blender Foundation/Blender 5.2/blender.exe' --background --factory-startup --python-exit-code 1 --python adapters/blender_nurbs/testing/acceptance_adversarial.py -- PHASE
```

Phases: baseline_create, baseline_reopen (in that order), cross_scene_pointer,
shared_cache, cleanup_failure, late_allocation_failure, post_allocation_failure,
extreme_display, tiny_display, inactive_scene_selection, edit_mode_refresh,
malformed_envelopes, evidence_metadata, cleanup_warning_io.

Evidence: artifacts/acceptance/blender/*.json and per-phase logs. Every new phase
report records Blender/Python and reviewed adapter SHA-256. The runner exits nonzero
on a finding or runner error. Original finding reports used JSON `status: finding`
even though the first harness returned zero; the harness was corrected to make
failure status unambiguous for automation. No finding was interpreted as passing.

Environment independently observed: Blender 5.2.3 LTS build e13b728c6880, Python
3.13.13 win-amd64. Adapter tests deliberately use the original accepted extracted
wheel from artifacts/m1-completion/extracted, read-only, so later kernel changes
cannot hide Blender boundary failures. Kernel/numerical acceptance is reviewed
separately by another independent agent.

## Baseline findings and corrections

Original adapter SHA-256:
`f8db89381d425e5d464945eda19437afd8b07054be770f13eb014a9ac1875f6b`.
Its source and original reports are preserved in artifacts/acceptance/blender/original.

| ID | Severity | Reproduction and impact | Independent correction result |
|---|---|---|---|
| B-01 | Major | Active scene B references scene A's unshared cache name and same document ID. Refresh of B globally deletes A's preview/cage collection while A's native payload remains. Cache ownership tags alone do not establish scene ownership. | Corrected guard rejects the cross-scene pointer before mutation. Shared linked cache also rejects without mutation. |
| B-02 | Major | `_remove_owned(old)` raises after publication. sync_document raises while a new canonical revision remains committed, contradicting reported failure/rollback. | Final correction returns/stores/prints a successful-commit cleanup warning instead of raising. Direct and closed-console tests pass, including Python warnings promoted to errors. |
| B-03 | Major | Native line ending at 1e300 mm is published but RNA silently clamps its display endpoint to 3.4028234663852886e41 mm. At 1e-300 mm it silently becomes zero. Both returned success with no diagnostic. | Corrected upper/lower float32 display checks reject before publishing; canonical and Blender inventories remain unchanged. |
| B-04 | Major | Refreshing inactive scene B uses active scene A's view layer for selection queries; B's selected owned object is lost. | Corrected API rejects inactive-scene/non-Object-mode refresh without mutation. Explicit supported-domain restriction must remain documented. |
| B-05 | Minor | Injecting malformed sampled coordinates causes real RNA assignment failure after Curve datablock allocation; original cleanup leaks an orphan Curve. | Prevalidation now rejects malformed shape before allocation; independent post-validation RNA conversion fault also leaves no resources leaked, exercising per-function cleanup. |

First correction tested SHA-256:
`b843fdafa1b2790ae397c541ec2d1aae09638614944d154dfc15b5ba232fd51e`.
Thirteen phases passed against this version. Unsupported cases were recorded as
expected rejection, not successful display operations.

B-02a follow-up: an injected closed console pipe raises BrokenPipeError from the
postcommit warning print, again after committing the canonical revision. The stored
warning exists but no warning is returned. Reproduction: cleanup_warning_io phase;
the first-correction source/report are preserved in artifacts/acceptance/blender/
first-correction. The lead added guarded best-effort console output. Independent
cleanup_warning_io rerun now passes: no exception, canonical publication succeeds,
and the same warning is both stored and returned despite the broken console.

Final reviewed adapter SHA-256:
`9b429b2df6ad90de973be6bc528d8aa1488348fe881b32be65a17d4538ed2903`.
All **14 phases** were rerun in fresh factory processes against this exact version;
all returned exit 0 and JSON status pass. The final regression suite includes both
RNA shape validation before allocation and an actual post-validation RNA conversion
failure after allocation; no orphan Curve remains in either case. The latter
produces a caught Blender SystemError under fault injection, with original native
payload and complete object/curve/collection inventory unchanged.

No critical defect causing loss of authoritative native data was demonstrated.
The original cross-scene deletion and postcommit error are nevertheless acceptance
blockers, not cosmetic issues.

## Reported Blender tests independently verified

The supplied create/reopen procedure passes when independently run against both
the original and first-corrected adapter. It verifies actual operator undo/redo
with undo enabled, not merely calling the Rust rollback function. Exact native
bytes restore after undo and redo, and save/reopen runs in a new process. Own
artifacts are under artifacts/acceptance/blender/baseline.

The procedure also confirms selected/active unrelated factory objects and geometry,
materials/collection links, unit conversions and cache regeneration. Display edits
do not change native document bytes. Malformed JSON, unknown schemas and invalid
checksum/data types are preserved and rejected. Enable/disable preserves payload.
An unrelated mesh in Edit Mode originally remained unchanged; corrected M1 now
rejects refresh in that context before allocating. These passing baseline checks
did not cover the original cross-scene pointer, postcommit cleanup or range defects.

## Seven screenshots independently inspected

All seven PNG files were personally opened with the image inspection tool; no new
render or synthetic image was substituted. evidence_metadata.json records current
PNG hashes and checks all dimensions (1178 x 857), fixture hashes and the original
wheel/numerical report hashes. All checked hashes match. The original capture uses
Blender UI screenshot_area, with view/shading/environment metadata recorded.

| Image | Independent observation | Assessment |
|---|---|---|
| line_full.png | Full cyan straight path; cage coincides and is mostly occluded | Usable overview; cannot independently establish two representations from this view alone |
| line_detail.png | Cyan endpoint with orange control cross at the same location | Pass as visual endpoint/cage evidence |
| arc_full.png | Cyan quarter arc distinct from angular orange three-point cage | Pass as full rational-arc display evidence |
| arc_detail.png | Enlarged smooth cyan path and orange cage corner/cross; intentional crop | Pass as detail view |
| nonplanar_full.png | Complete oblique curve/cage, but strokes are thin/dark at overview scale | Pass with legibility limitation, complemented by detail |
| nonplanar_detail.png | Distinct cyan path and angular orange control polygon in oblique view | Pass as control-cage detail |
| repeated_full.png | Two disconnected cyan strips; orange polygon bridges the gap | Pass: display does not falsely connect the discontinuous curve |

The header's Cube is the hidden selected factory object. It does not show that
Blender mesh geometry was used as source. Screenshot pixels do not prove f64
accuracy, exact rationality, continuity, global chord bounds or Class-A quality.
They are evidence for the original accepted display path; corrected guard/cleanup
code does not alter normal preview geometry, but new visible behavior would require
new captures. The agent did not independently rerun GUI dialog cancellation;
the original UI report and capture source were inspected, not counted as a new GUI test.

## Accuracy and units observations

The independent baseline rerun reproduced the recorded maximum centerline float32
vertex discrepancy 0.00011500943868972179 mm across the tested metric/imperial scales,
and maximum observed Rust midpoint-to-display-segment distance
0.17801071408039257 mm. These are observed sampled preview differences, not the
kernel's evaluator tolerances or certified global maxima. Radius 3.5 mm path strokes
and 2 mm cage strokes are decorations; their beveled surfaces are not precision
geometry. Source units, canonical millimeters and f64 document bytes are separate
from those display coordinates.

The numerical report's normalized position/first/second maxima are approximately
2.56e-16 / 2.91e-14 / 1.12e-11. This reviewer inspected report linkage and the Blender
boundary, not independently certified all mathematical residuals; the independent
kernel reviewer supplies those checks.

## Limitations and recommendation

- Scope is M1 active-scene Object Mode display; shared/wrong-scene cache and
  unrepresentable float32 coordinates must reject explicitly without mutation.
- Cleanup may leave unlinked owned cache resources for investigation only when
  the native commit succeeded and an explicit stored/returned warning is available.
  This is not rollback, a geometry approximation or permission to purge user data.
- Fixed 128-segment-per-span display is not adaptive or certified. There is a
  per-curve display cap but no independently verified aggregate memory budget.
- Background integration tests cannot prove every interactive GUI/view state.
  Actual screenshot inspection complements, rather than replaces, those tests.
- Remote CI and kernel acceptance belong to the lead/other reviewer; this report
  does not claim they ran or approve M1 as a whole. M2 is outside scope.

Final component recommendation: **CONDITIONAL PASS** under the explicit supported
contexts, range restrictions and preview limitations above. All five original
findings plus the B-02a reporting follow-up have independently passing regressions
on the final hash. No unresolved critical or major Blender defect was demonstrated
by this review. This recommendation is for the Blender component only, not M1
acceptance: the overall decision must still include mandatory Python tooling,
remote CI and the separate numerical review. M2 remains unauthorized.
