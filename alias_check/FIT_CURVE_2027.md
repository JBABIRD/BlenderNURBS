# Fit Curve: recorded in Alias 2027.0.1 (2026-11-11)

Fit Curve Control window (opens with the tool, the tool runs on the picked curve at once): Curve Name
"fit_curve", Curvature off, Deviation on (shows "max=" at the curve), Degree 3, Spans 1, Create History
on, Modify target off, Reset. Prompt: "Select the segment curve to fit or manipulators to change the
range." Result: a new curve fit_curve#N.

Test: CV curve (620,420) (680,500) (740,420) (800,500) (860,420) (900,480), degree 3, 3 uniform spans.
Fit Curve with the defaults: degree 3, 1 span, max=9.7744; first CV (620,420), last CV (900,480), start
tangent (0.1455, 0.9894), arc length 316.4247, bounding box (620, 409.6414)-(921.8381, 517.1337).

Comparison (same 4-CV result shape, ends fixed):
- least squares on the old parameter (Surfcore Rebuild Uniform / curve_rebuild): tangent (0.8251, 0.565),
  arc 298.44, deviation 14.83: far from Alias.
- arc-length parameters (Surfcore Fit Curve's curve_fit): tangent (0.5515, 0.8342), deviation 11.92.
- geometric least squares (parameters corrected until converged): tangent (0.217, 0.976), arc 313.31,
  deviation 10.15.
- minimax geometric fit: deviation 9.03 (smaller than Alias' 9.77).
Alias' fit is a geometric fit between these two; its exact rule is not known.

Not built in Surfcore: Alias' Fit Curve on one curve with range manipulators, the deviation display and
history. Surfcore's Fit Curve fits through picked curves or mesh vertices (arc-length parameters).

Surfcore v0.56.0: Fit Curve fits geometrically (20 parameter corrections by default, option): on the test
10.91 mm two-sided deviation, start tangent (0.224, 0.975) (before: 11.92 mm, (0.552, 0.834); Alias 9.77 mm,
(0.1455, 0.9894)). Still not Alias' rule.

2026-11-11, Alias' CVs reconstructed from the record (P0 and P3 fixed; P1 on the start tangent at the CV
box's top y; P2 at the box's x max / y min): P1 = (634.28, 517.13), P2 = (921.84, 409.64) (their
two-sided deviation 10.01, Alias reports max=9.7744). Candidate rules, distance of P1/P2 from these:
- least squares with fixed parameters on 7..301 samples: uniform 154 mm, chord length 95 mm,
  centripetal 124 mm (far: Alias' end tangents are much longer);
- geometric least squares (parameters corrected to convergence, Surfcore's Fit Curve): (640.64, 518.13),
  (906.53, 409.03), 15.3 mm;
- orthogonal distances in the L4 norm: (627.45, 513.30), (923.48, 413.55), 7.8 mm (closest);
  L6 13.2 mm, L8 16.0 mm, minimax (L-infinity, deviation 9.01) 17.4 mm.
None reproduces Alias; its rule lies between L2 and L-infinity (about L4). Not changed.

## Alias 2027.1, CVs read over the API (2026-12-07)

The test curve built over the API (`fc_crv`, knots 0 1 2 3), picked, Fit Curve from the palette (defaults):
`fit_curve` degree 3, knots 0 3 (the source's range), CVs (620, 420) (634.286076, 517.133725)
(921.838177, 409.641342) (900, 480); the deviation display shows max=10.0114 (2027.0.1 showed 9.7744). The
reconstruction above (634.28, 517.13) (921.84, 409.64) was right to 0.01 mm.

Fit Curve keeps history: moving the source's CVs over the API (send_geometry_modified_message, do_updates)
refits at once, so the response can be probed without the UI.
- A straight source (CVs 0, 33.3, 100, 200, 266.7, 300 on a line) gives (100.0003, 0) (199.9997, 0): an iterative
  fit stopping near 3e-4 mm; 1 mm bumps move the CVs along the line by up to 37 mm (the line's parameterisation
  is free).
- A source that is a single cubic Bezier (0,0) (60,120) (250,110) (300,0) with knots 1 and 2 inserted is
  reproduced to 3e-5 mm. Bumps of 0.1 and 0.2 mm on each inner source CV in x and y respond linearly (data in
  dev history: scratchpad lin2_alias.json, e.g. source CV 1 y + 0.2: fit CV 1 (59.781145, 120.160102),
  CV 2 (250.051552, 109.886587)). With a y bump on CV 1 the fit keeps the new start tangent direction exactly;
  with an x bump it does not.
- Not reproduced by the linearised geometric least squares (normal residuals; samples uniform in parameter or
  arc length, continuous or 4..120 points): 1.7 to 1.9 off in the response; nor by fixed-parameter point
  least squares (1.72) or the control-point rule of Rebuild (cv_space_fit, 1.87); a search over sample counts,
  initial parameters (same, chord, uniform) and 0..11 parameter corrections gets no closer than 57 mm on the
  original test.
The rule stays open; Surfcore's Fit Curve is unchanged.

## Fit study 2 (2026-12-09, fit_curve_2027.json: the original plus 40 smooth sources; helper agent, no rule)
- End tangents are not kept: P1 - P0 is not parallel to the source's start tangent (sine typically 1e-2, up to 0.09).
- The converged geometric least-squares fit (orthogonal distances from 201 source samples) equals Alias within 0.005
  .. 0.03 mm in four cases and 0.1 mm in three more, elsewhere 1 .. 105 mm off; Alias' RMS deviation is up to 80 %
  above the optimum's, its max deviation usually lower (not always). So not L2, Lp or minimax.
- A tangential (reparameterising) perturbation of the source moves Alias' CVs by about 57 % of what a fixed-parameter
  fit does (geometric fits: 0): the rule depends on the parameterisation.
- Exact property: bumping source CVs 2 / 3 in y (across the chord, which lies along x) changes only the tangent
  lengths, the end tangent directions stay the source's to 1e-6; bumping them in x turns the tangents (-2 mrad/mm).
- Ruled out (response matrix error against Alias' about 5.5, or CV error): fixed-parameter least squares (4.3),
  geometric (7.5), Rebuild's control-point rule (4.4), vertical distance (6.8), arc-length matching, alternating
  fits (1..100 iterations, any start), mixed objectives (2.27), reparameterisation families, tangent-constrained
  fits, fairing or parameter penalties (the weight would vary by case), |C'|^a weights, L4, minimax, damped
  Gauss-Newton stopped early.- Rotation (2026-12-09): the original source rotated 30 deg about the origin gives the rotated fit exactly (CVs
  rotated back equal the original fit to 1e-6 mm, max = 10.0114 again): the fit does not depend on the world axes, so
  the x / y asymmetry above follows the source's own frame (its chord or CV hull), not x and y.

## Rule found (2026-12-16, offline from the data above and probes over the API)

Project > Create Curves > Curve Fit runs over the API (AlToolProject) and is the same fitter, so it was used as the
probe: a straight curve projected onto a strip z = f(x) gives any planar source (project_curve_fit_2027.json, 150
cases: heights from 0.01 mm, degrees 2 to 7, 1 to 5 spans). Built in `curvefit.py`, tested by `dev/test_curvefit.py`.
1. 25 samples of the source, uniform in its parameter (Fit Curve) or in the parameter of the curve on surface
   (Project, see there). Ends fixed, uniform knots.
2. Stage A: least squares with the source's end tangent directions kept (only the handle lengths and the CVs
   further in are free), then 10 times "parameters to the closest points, least squares again".
3. Stage B: 10 passes of a pull: at the peak of every inner basis function b_i (rounded to 0.01 span: 0.33, 0.67 for a
   cubic) e = closest source point - curve; CV i += 0.5 / b_i * e, all CVs from the same state. Exact to 1e-9.
4. A and B run from three sets of start parameters: the source's own; its arc length; and, when the source turns by
   1 degree or more (measured: between 0.99 and 1.00), an arc length weighted with the turning: over nine equal
   parameter steps W = cumsum(step + 0.1 per degree of tangent turning), the arc lengths at W = the fit's Greville
   points are the CVs of a function in the fit's own basis, its inverse gives the start parameters.
5. The result with the smallest largest distance (25 samples, closest points) is kept. If the last start's result is
   farther than 0.1 mm, blocks of 500 passes (all inner CVs free, then closest points) follow from the best result
   of B, each followed by a B; a block counts only if it lowers the distance by more than 0.005 % (bracketed by ten
   cases between 0.00486 and 0.00503 %); the end is 0.1 mm or a block without gain.
   (Corrected 2026-12-29, last section: a pass is one Gauss-Newton step, the end is Curve Fit Distance, 500 blocks at most.)
The earlier impression of "a fit between L2 and L-infinity" comes from the slow convergence of plain parameter
correction: 500 passes are far from converged for most sources.

Results (mm, largest CV difference): the original test 0.0015 (before 15); of the 41 recorded curves 15 within 0.01,
29 within 0.1, 36 within 0.42 (before 1 to 105). Project, cubic, 1 span: 60 of 78 within 0.001, 73 within 0.01,
largest 0.21. Degrees 2 to 7 and 1 to 4 spans: 0.01 mm bump within 0.0003, 1 mm bump within 0.016 (not degree 2).
Independent check, not used for the search: 49 projections of three curves onto a plane and two curved surfaces
(project_curve_fit_3d_2027.json), fitted from Alias' own curve on surface: 14 within 0.01 mm, 24 within 0.5 mm; the others
end in one of the open points below (largest 158 mm, for 2 spans through four bends).

Open:
- Smooth sources 5, 8, 39 and 40: Alias went on from another start (the source's parameter or its arc length) although
  our weighted start's result is nearer (errors 6.0, 2.0, 321, 0.24; with Alias' start 0.023, 0.019, 0.29, 0.047).
  Excluded as the criterion: rms, mean, curve-to-source distance, distance at equal parameters. 25: one block too many
  (2.5; a block less: 0.26).
- A small offset of stage A (6e-5 mm in the handle lengths of a 300 mm curve) grows in slowly converging fits.
- Strong turning (a step of 30 degrees or more) with 2 and more spans: the weighted start differs; capping the angle
  per step brings single cases near (25, 36 or 38 degrees, not one value). Not the sine, chord, tangent or integral
  of the turning.
- Not planar sources whose fit stays farther than 0.1 mm: Alias runs one more stage. Height series (same curve, the
  surface's heights times 0 .. 1): equal to ours to 1e-4 mm while the distance is below 0.1 mm (scale 0 to 0.05);
  above it (cubic, 1 span) the CVs slide along the curve by 5.82 mm x scale^2 (0.058 at 0.1, 0.233 at 0.2, 5.42 at 1),
  the heights stay the least-squares ones. The largest distance falls by 0.3 % at 0.1 and is 2 % larger at 1. Planar
  sources show no such stage. Excluded as its rule: another number of samples (8 to 501, by parameter or arc
  length), closest points seen in the plan view or square to the source, parameters of equal arc length, terms in
  |r|^2, r.C', r.C''.
- Degree 2 (1 span), found 2026-12-16: with its one inner CV Alias makes no pulls at all (no stage B, neither before nor between
  the blocks); the blocks of 500 free passes and their 0.005 % rule are the same. Seven of the eight recorded cases are
  within 0.1 mm (1e-5, 2e-7, 0.0006, 0.002, 0.004, 0.017, 0.091), among them two that only fit after 138 and
  about 215 blocks (before: 97 and 33 mm off). The eighth (0, 3, 8, 2, -4, 5, 9, 0) is 1.28 mm off: Alias'
  weighted start lies elsewhere. Measured in Project only; not compared: Fit Curve with degree 2, degree 2 with more spans.
- The four other starts again (2026-12-16, offline, 32 cases with one clear start). The largest distance after B at the 25
  samples stays the best criterion (5 of 32 wrong: the four, and degree 3 with 3 spans on 0, 0, 10, 10, 0 ..: 0.183 against
  0.188 mm). Worse or equal: A's result, the first block's, the end results, rms, 5 to 101 samples from either side, and
  Combine Curves' check at 1/5 .. 4/5 (9 to 21 wrong), so that is not the same mechanism. If instead the weighted start
  differs: steps of arc length instead of parameter would turn 5 and 8 to Alias' choice, but the strips exclude them
  (0, 0, 0, 0.4, -0.4, 0 ..: 4e-7 mm with parameter steps, 3.5e-5 with arc steps); 6 to 27 steps, other turning weights
  and caps on the turning fit no better. 39 and 40 (steps of 12 to 19 degrees) keep the weighted start in every variant tried
  without losing others.
- Several curves joined, mesh vertices, and more than 7 inner CVs (4 samples per CV assumed) were not compared.
- The choice among the three starts, third round (2026-12-17, offline; 147 recorded fits where the three starts end clearly apart: Fit Curve 41 sources,
  Project planar and on surfaces, degrees 3 to 7, 1 to 5 spans). A trap worth knowing: on the 126 planar ones the power mean of order 4.25 to 4.75 of the
  distances from the fit to the source, after B, is wrong only for 39 and 40 (the largest distance: 5, 8, 25, 39, 40 and one projection), whatever
  the number of points (20 to 201). On the fits made through curves on surfaces it fails (14 of 147 wrong, the largest distance 12), so it is
  not the rule; tried in the fitter it repaired 5, 8 and 25 but put eight recorded projections 0.2 to 22 mm further off. Not built. Largest distance measured from the
  fit to the source, 25 points per span: 11 of 147 wrong, no real gain. Also worse: means of order 1 to 10 in either direction, after A or after the blocks,
  a margin for a later start, length, bending, speed, the pull left over, the fit's end directions.

## The choice among the starts, fourth round: a better measure found (2026-12-17, offline, built in v0.434.0)
- Alias seems to measure a start's result, after its ten pulls, from closest points it looks for with only **two Newton steps from the samples' own even parameters** (Fit Curve: the source's; Project: those
  of the curve on surface). A fit that runs unevenly along its source then counts as far although it lies near. Everything after the choice (0.1 mm, 0.005 %) keeps the true distance: with the new measure
  there too, the recorded curves are missed by up to 60 mm.
- Found on the 41 Fit Curve sources, where it repairs 39 and 40; then tested on the recorded projections, not used for the search: 150 planar ones unchanged, of the 94 made through a curve on surface three more
  right (95.5 to 0.407, 8.10 to 0.237 and 86.5 to 0.008 mm). Of all 285 fits five change, all five for the better.
| | fits | within 0.01 mm | 0.1 | 0.5 | 5 | largest |
|---|---|---|---|---|---|---|
| Fit Curve, before / after | 41 | 15 / 15 | 29 / 30 | 36 / 37 | 39 / 40 | 321 / 6.0 mm |
| Project, planar strips | 150 | 95 / 95 | 115 / 115 | 135 / 135 | 149 / 149 | 23 / 23 mm |
| Project, through a curve on surface | 94 | 23 / 24 | 32 / 33 | 40 / 43 | 72 / 75 | 158 / 158 mm |
  (120 blocks at most in this table; Fit Curve itself allows 200: 38 of the 41 within 0.42 mm.)
- Two steps are the best of 1 to 5; started from each start's own parameters instead of the even ones hardly anything is gained (13 of 147 clear cases wrong; true distance 14, the new measure 11). Gauss-Newton steps and other step limits are no better.
- Still wrong: sources 5 (1.141 against 1.106 mm) and 8 (0.646 against 0.608), both near ties, and 25 (a block too many).
- A margin for a later start, measured with the new measure (2026-12-17, offline, all 41 sources, each start run to its end): no margin fits. Source 2 (test case 2) takes the weighted start although it is only 2.98 % below the arc length start's (1.0753 against 1.1084 mm; err 0.071 against 44.9), while source 5 keeps the source's parameters against a weighted start 3.05 % lower (1.1058 against 1.1406) and source 8 keeps parameter / arc length against one 5.9 % lower (0.6078 against 0.6459). The three numbers exclude any fixed margin, relative or absolute (0.033 / 0.035 mm). Source 8's weighted start also ends lower than the others after its blocks (0.3033 against 0.3173 mm), so the end distance is not Alias' choice either.
- A trap: the distance after 8 instead of 10 pulls repairs 8 and 39, but makes a recorded projection wrong (0.005 to 5.6 mm). Also looked at: the distance after every one of the 20 passes, the least over the
  passes, the pull left, 9 to 101 points from either side.

## Several picked curves (2026-12-25)
Alias' help (Fit Curve): "You can also select additional curves to fit"; each picked curve gets its own fit, edited on its own. Surfcore joined several picked curves into one until v0.469.0; since v0.470.0 it makes a fit for
each, and joining is an option of its own (Join Curves, off; not in Alias). Histories with several curves stay joined. In Alias 2027.1 itself two curves picked before the start over the API gave no fit, so this is from the help, not recorded.

## The three curves that are left, described exactly (2026-12-28)

No new round of searching; nothing in the fitter was changed. By the measure used so far (largest difference of a CV) 38 of the 41 recorded curves are within 0.42 mm, as before. For the other three the same fits were also compared as curves
(4001 points each way, distance to the other curve's chords):

| Source (number in `smooth`, from 1) | Length | Largest CV difference | Curves apart, largest | mean | Farthest from the source, Surfcore / Alias | Why |
|---|---|---|---|---|---|---|
| 5: CVs (0, -21.1) (99.9, -7.9) (173.3, -3.9) (259.7, -2.1) (362.9, 3.9) (479, 21.1) | 481 mm | 5.96 mm | 0.055 mm | 0.027 | 0.162 / 0.143 | another start, near tie (1.141 against 1.106) |
| 8: (0, -29.7) (80.1, 10.3) (177.9, 29.9) (243.7, 35.5) (358.4, 33.3) (395.2, 29.7) | 406 | 1.97 | 0.020 | 0.011 | 0.310 / 0.322 | another start, near tie (0.646 against 0.608) |
| 25: (0, 17.1) (101.2, -18.6) (256.9, -26.9) (378.8, -20.8) (406.7, -13.2) (561.9, -17.1) | 567 | 2.49 | 0.047 | 0.016 | 1.053 / 1.055 | one block of passes too many |

So the CVs slide along nearly the same curve: a user sees the inner CVs of the fit up to 6 mm from where Alias puts them, the curve itself does not visibly change. Compared as curves, 28 of the 41 are within 0.001 mm of Alias', 38 within 0.01 and all
within 0.055. This says nothing about sources unlike these (planar, one or two bends, degree 3, one span): the projections above differ by more.

## The passes, the end distance and the number of blocks (2026-12-29)

Three parts of the rule were wrong. New fits use the ones below (history keys "fit_rule" and "fit_tol"); a history without them keeps the older
fitter, which gives the same CVs as before bit for bit (285 of 285 recorded fits).

1. **A pass is one Gauss-Newton step** of every sample's parameter (no second-derivative term, no limit of the step), then least squares. Before, the closest
   point was sought. A block is 501 least squares (the first and 500 passes).
2. **The end distance is no constant.** Alias stops at Construction Options > Curve Fit Distance: 0.01 mm now. Project > Curve Fit stops at the same distance.
   The recordings of early December ended at 0.1 mm (between 0.1000008, ended, and 0.1000037, went on). Source 33 fitted again today gives other CVs than on
   2026-12-09 (423.729 against 418.574); the rule with 0.01 mm is 0.059 mm from today's, with 0.1 mm 5.05 mm. Object Edit > Offset had shown the same change
   between 2026-12-16 and 2026-12-26 (OFFSET_2027.md). *That it is this setting is concluded from the value and from three tools changing together; the setting was not changed for a
   test, and its value in early December was not written down.* Surfcore takes the scene's position tolerance (0.01 mm by default), as Offset does. The distance is the true largest one,
   measured between the samples too; the gain of a block (0.005 %) is measured at the 25 samples.
3. **500 blocks at most** (before: 200, for degree 2 twice that). Six gentle sources are met exactly at block 500 (0.0000 to 0.0021 mm), which goes on changing for up to 4000 blocks.

Three sets were predicted and committed before they were recorded; "with 0.1 mm" = part 1 alone.

| Largest CV difference | fits | within 0.003 mm | 0.1 | 5 | largest |
|---|---|---|---|---|---|
| 32 sources, bends, near ties (26 Fit Curve, 6 Project): before / with 0.1 mm / all three* | 32 | 2 / 10 / 10 | 8 / 13 / 18 | 28 / 28 / 31 | 213 / 150 / 128 mm |
| 24 gentle sources: before / with 0.1 mm / all three* | 24 | 2 / 7 / 11 | 9 / 10 / 15 | 12 / 12 / 19 | 97 / 82 / 37 mm |
| 20 more gentle sources: before / with 0.1 mm / all three | 20 | 0 / 2 / 10 | 3 / 4 / 13 | 5 / 5 / 15 | 74 / 74 / 15 mm |

*) Parts 2 and 3 were found on these two sets, so only the last row is a blind test of them. The six Project cases: 1.1 to 26 mm before, 0.003 to 0.07 mm now, one 4.0.

The 285 older recordings (scored with 0.1 mm, as they were made): Fit Curve within 0.003 mm 12 to 23 of 41, Project on strips 92 to 99 of 150, through a curve on surface 15 to 23 of 94; the largest differences
are the same as before. Worse by more than 0.05 mm among those that were right: source 34 (0.023 to 0.101 mm) and a strip of degree 2 (0.091 to 0.234); both take very many slow blocks, where a
difference of the start of 1e-4 grows.

Time: since 2026-12-29 the Rust core makes the whole fit (`surfcore/src/curve_alias_fit.rs`; `curvefit.py` stays as the reference and for older histories). The 361 recorded sources, one after the other:
0.007 s on average, 0.0014 s in the middle, 0.11 s at most (before 0.15, 0.021, 2.3). The CVs are the numpy version's within 1e-6 mm in 360 of 361 fits; the one other (strip 130, 3.9e-6 mm) moves as
much in numpy when the source is changed by 1e-13 mm. What limits the slowest: 500 blocks are 250 000 least squares one after the other, each needs the one before; 0.2 us each with degree 3 and one span,
0.7 us with degree 5 and three spans (0.2 s for such a fit that runs to the last block).

Still open:
- Sources 5, 8 and 25 are as before (5.96, 1.97, 2.50 mm). In 5 and 8 Alias goes on from the source's own parameters: from there our CVs are its CVs to 0.0003 and 0.003 mm. In 25 a block fewer is right.
- What is left everywhere is **which start is taken**, and the start by arc length and the weighted one, which are not exact: they would have to change by 1e-5 to 3e-2 along one direction.
- Excluded for the arc length start: chords, tables, cubic interpolation and quadrature of any order (whole, per span, between samples), a fixed mixture with the source's parameter, powers of the speed, terms in the turning,
  a function on the Greville points, samples at equal arc lengths, 8 to 12 passes in stage A.
- Excluded for the choice (139 clear cases, exact states): the true largest distance (9 wrong), the 25 samples' (10), rms, mean, from the fit to the source, after A, after each pull, after the blocks, steps from other
  parameters, a fixed margin. The present measure stays the best (7 wrong).
- A way to see the start without the slow passes: scale the source by 0.01. The fit then ends after stage B or the first block (`fit_curve_small_2027.json`: 67 sources at 0.01, 14 nearly straight lines, 6 at other scales).
  Source 8 takes the arc length start there and the source's parameters at full size: the choice depends on the end distance too, in a way not found.

- The setting's value, read from the preference file Alias saved on 2026-12-24 (`mo_tol_crv_fit`, mm): the Construction Options box holds 0.01, which agrees with part 2; the entry among the global symbols of the same
  file holds 0.001, as one of the user's presets (it was 0.01 in the older copy of the file). Which of the two the running Alias uses cannot be read through its API without opening a window. The fits recorded end at 0.01.

Data: `fit_curve_blind_2027.json`, `fit_curve_gentle_2027.json`, `fit_curve_gentle2_2027.json` (predictions and results), `fit_curve_small_2027.json`.
