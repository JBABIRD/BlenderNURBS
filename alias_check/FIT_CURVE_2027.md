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
