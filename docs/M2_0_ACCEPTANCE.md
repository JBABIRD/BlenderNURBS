# M2.0 acceptance record

2026-11-02. Owner-confirmed functionality for Prototype 0.2.2.
Candidate source: 5181c5d85bfe8d992b1449131ee194eec97386d8.
ZIP SHA-256: a9442e382f7edba6128379a5e2ab364b1e45e8ded30c538c5014bc2e8e3a9989.
The confirmed candidate is preserved; subsequent documentation/tests do not rebuild it.

The owner stated "I confirm the functonality" and then "we can continue" after
receiving 0.2.2. This records functional confirmation of the delivered prototype.
No test counts, alternate profiles, DPI, focus-loss sequence or hardware metadata
were supplied with that confirmation. Do not convert it into quantified gate results
or an independent review. Existing no-merge/no-M2.1 instructions remain in force.

## Evidence by gate

| Gate | Current evidence | Outstanding qualification |
|---|---|---|
| F-01 Palette | Requested 14 categories, fixture variants/options, disabled future tools; actual screenshots inspected | Full narrow/wide/DPI walkthrough |
| F-02 registry | Validation, variants/options and shared action IDs pass isolated tests | Independent catalogue/availability review |
| F-03 three roots | 20 scripted openings/root pass; owner functionality confirmed | No owner-supplied 20/20 physical-trial counts |
| F-04 confirm/dismiss | Release orders, one enabled click, disabled clicks, Escape, sidebar and edge-clamp trials pass | Complete device/DPI/context matrix and future submenu qualification |
| F-05 traces | 100 traces/button family plus cancellation/duplicate tests pass | No replacement for physical-device trials |
| F-06 profiles/conflicts | Default and right-select: 20 scripted openings/root pass; pre-existing and late foreign conflicts route safely | Industry Compatible is partial: Display passes 20 trials; Pick/Transform are blocked by the conservative conflict guard |
| F-07 host navigation | Scripted ordinary orbit parity and native dolly outside profile pass | Repeated pan/zoom/context-menu/text/sculpt/other-editor matrix |
| F-08 lifecycle | 60 scripted menu cycles, active disable/re-enable, delivered deactivation, 100 registration cycles and owned cleanup pass | Real OS Alt-Tab/window/area-loss and full repeated lifecycle matrix |
| F-09 M1 preservation | Frozen Rust/bindings/original M1 tests unchanged; native bytes and scene/selection/view invariants, exact-ZIP undo/redo/save/reopen pass | Independent review |
| F-10 visual evidence | Actual installed 0.2.2 roots, Palette and clamped-menu screenshots inspected | Remaining widths/DPI/themes/conflict-explanation set |

Performance p95 and OS-wide notification guarantees are not established. The custom
release-to-close interaction is approved; blind flick/release-to-select remains out
of scope. Only existing M1 commands execute. Future modeling tools stay disabled.
M2.1 geometry/editing and a merge require a separate explicit owner decision.

## Post-confirmation compatibility qualification

Runtime hashes still match the confirmed 0.2.2 package; no new binary/install is
required. `M2_TEST_KEYCONFIG=right-select` in m2_release_gui.py passed 20 trials for
each root with both release orders and unchanged scene/selection/view/native bytes.
The foreign-conflict GUI fixture passed: an existing conflicting LMB chord was not
bound by the profile, and a later-added MMB conflict received its own operator
instead of the NURBS menu or a native dolly. No default/user keymap was rewritten.

Industry Compatible initially failed the all-three-root trial. Diagnostics showed
Pick and Transform omitted from the owned keymap because the conflict guard flags
those bindings under Industry_Compatible; only Display remains bound. A separate
subset trial passed 20 Display openings. This is PARTIAL/UNSUPPORTED for Pick and
Transform, not a full F-06 pass. The initial and diagnostic failures are retained.
Default/right-select users can keep the confirmed candidate; Industry Compatible
users retain Palette access. Deliberate Industry-specific remapping/override needs
review rather than silently broadening the collision policy.

Local Ruff format/lint and strict mypy pass; all 44 Python tests pass with the
established native-wheel PYTHONPATH. An initial direct pytest invocation omitted
that test path and failed collection; the configured rerun passed. Evidence is in
artifacts/m2.0-qualification. Physical OS focus and the other outstanding matrix
items above remain pending. No merge or M2.1 work was performed.
