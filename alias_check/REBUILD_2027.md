# Rebuild Curve: recorded in Alias 2027.0.1 (2026-11-11)

Option window (Curve Edit > Rebuild Curve): Rebuild Type Curvature / Reduce spans (default) /
Del multi-knots / Uniform knots / Match knots. Reduce spans: Tolerance 1.0000 (mm). Uniform knots:
Change Number of CVs (off; when on: Number of Spans, showing 3), Change Degree (off). Control Options:
Auto Update off, Interactive off, MinMax Display off, Smoothing off, Keep Originals on (the result is a
new curve "rebuildcurve", the original stays). Buttons Update, Undo All, Next; pick the curves, Go.

Test curve curve#3: degree 3, 3 uniform spans, CVs (0,200) (100,208.3333) (200,315.7407)
(300,299.0741) (400,169.4444) (500,150).

1. Reduce spans, tolerance 1 mm: "'Reduce spans' rebuild completed", the curve keeps its 3 spans
   (no knot can go within 1 mm). Surfcore: the same (3 spans); with 10 mm: 2 spans.
2. Uniform knots, Number of Spans 2, Update: degree 3, 2 spans. CVs read off the screen (2.036 px/mm,
   calibrated on curve#3's CVs; about +-0.5 mm): (0,200) (143.9,219.0) (250.0,407.3) (356.1,185.8)
   (500,150); edit point at the middle (250, 304.6) (the old curve passes (250,300) there).
   Least squares with fixed ends (Surfcore): (143.21,220.93) (250,400.69) (356.79,187.60), edit point
   302.5, largest deviation 2.5 mm. Alias' result deviates up to 4.8 mm, so it is not a least-squares
   or minimax fit; interpolation at Greville points, speed-weighted least squares, fixed end tangents,
   a one-span fit with an inserted knot were all 4 mm or more away. Alias' rule is still unknown.
   Also tried (2026-11-11): inserting the knot 1.5 and removing 1 and 2 by Piegl-Tiller knot removal (any
   order, averaged or one-sided): 21.9 mm away.
   2026-11-11 (largest CV difference to Alias' (143.9,219.0) (250.0,407.3) (356.1,185.8)): interpolation
   at 5 uniform parameters 18.8 mm, at chord-length parameters 79 mm, at equal arc lengths 58 mm; least
   squares with uniform parameters 6.6 mm (n = 9..301 samples), with the old end derivatives kept 6.6 mm
   (middle CV y 413.3), with the end tangent directions kept 7.7 mm, position + derivative least squares
   (H1, lambda 0.01..1) 6.4..4.5 mm (middle CV y tends to 403, Alias 407.3). Alias lies between plain
   least squares and derivative matching; still no rule within the reading accuracy.

Surfcore: Reduce spans removes interior knots one at a time (the one that moves the curve least)
while the curve stays within the tolerance (exact when a knot is removable: a 1-span curve refined to
4 spans comes back to the original CVs, 0.000000 mm); Del multi-knots fits onto simple knots; Uniform
knots is a least-squares fit with the ends kept. Curvature and Match knots are not built.

## Uniform knots: the rule (Alias 2027.1, CVs read over the API, 2026-12-07)

curve#3 built over the API (`rb_crv`, real knots 0 1 2 3), Rebuild Curve > Uniform knots, Change Number of
CVs on, Number of Spans 2, picked, Go: `rebuildCurve` degree 3, knots 0 1 2, CVs (0, 200) (143.75, 218.990318)
(250, 407.051324) (356.25, 185.657012) (500, 150) (the screen reading above was within 0.5 mm).

Unit CVs (x = 100 i, y = 100 at CV 1, z = 100 at CV 2, else 0), Update: CVs (0,0,0) (143.75, 114.302885,
31.370192) (250, -72.115385, 95.192308) (356.25, 20.552885, -24.879808) (500,0,0). The map is linear with
rational weights over 832: new CV1 = [-276, 951, 261, -207, 171, -68] / 832 of the old CVs, the middle CV
[224, -600, 792, 792, -600, 224] / 832.

The rule (exact, 0.000000 mm): write the old curve and the new uniform curve on the union of both knot
vectors (knot insertion; here 1/3, 1/2, 2/3) and fit the new curve's CVs so that its inserted control points
are closest to the old curve's (least squares over control points, ends kept). Not a fit of the curves
themselves (continuous or sampled least squares differs by 5 to 7 mm).

Change Degree to 5 (2 spans): CVs (0,0,0) (91.090799, 96.09459, -5.416879) (196.525119, 32.906725, 97.68967)
(250, -43.405961, 76.459697) (303.474881, 19.180658, -23.584263) (408.909201, -3.722604, 4.400314) (500,0,0):
the same rule with the old curve degree-elevated to 5 first (the union then holds 1/3 and 2/3 three times):
exact. Change Degree to 2: CVs (0,0,0) (191.294643, 60.484702, 80.838189) (308.705357, -29.917084, 2.489975)
(500,0,0); not found (the new curve elevated to 3 and the same rule: 3.06 mm; a degree-2 union, two steps,
continuous L2: 6 to 27 mm).

Del multi-knots on a curve with a double knot (real knots 0 0 0 1 1 3 3 3, unit CVs): Alias returned the
same curve with the knot inserted to full multiplicity (0 0 0 1 1 1 3 3 3, CVs unchanged plus (233.333, 0,
66.667)), not a curve with simple knots. Not understood; Surfcore keeps its own Del multi-knots.
(2026-12-07, later: repeated with the same curve, Del multi-knots gives simple knots, see below; the triple knot
is what Reduce spans does with a double knot it cannot remove, so that first run was most likely Reduce spans.)

Fit Curve (alias_check/FIT_CURVE_2027.md) is not this rule: the control-point fit gives 20 mm deviation,
Alias 9.77 mm.

Surfcore v0.160.0: Rebuild Curve > Uniform knots uses this rule (curveedit.cv_space_fit); Duplicate Curve's
Uniform knots of a free curve too. Smoke test: both cases above to 0.0001 mm. The option box was restored
(Reduce spans; Uniform: Change Number of CVs off, 3 spans, Change Degree off, degree 3).

Match knots (2026-12-07): curve `mk_a` (x = 100 i, z = 100 at CV 1, real knots 0 1 2 3) and reference `mk_ref`
(x = 0 60 150 260 380 500 at y = 300, real knots 0 1 3.5 5). Rebuild Type Match knots, pick mk_a, Go; prompt
"Select a curve from which to get the knots/parameterization for rebuild.", pick mk_ref. Result: degree 3,
real knots 0 1 3.5 5 (the reference's values), CVs (0,0,0) (61.082176, 0, 69.592515) (201.278089, 0, 30.453824)
(277.346272, 0, -20.130829) (410.181605, 0, 3.922041) (500,0,0). The same rule with the reference's knots
mapped onto the curve's range (0 0.6 2.1 3): exact (0.000000 mm); a least-squares fit of the curve was
5.96 mm off (Surfcore before v0.160.0). Surfcore v0.160.0 uses the rule and the reference's knot values.

## Reduce spans: the rule (Alias 2027.1, 2026-12-07, exact)

Test curves built over the API (degree 3, a knot inserted into the 3-span curve #3 and a CV moved), Reduce spans
with Update at different tolerances, spans and CVs read back:
- curve 1 (knot 1.5 inserted, CV 3 y + 0.5): 4 spans up to tolerance 3.0, 3 spans from 3.01; at 10 mm the CVs
  (0,200) (100,208.3333) (200,315.740633) (300,300.074167) (400,169.4444) (500,150).
- curve 2 (knot 1.3, CV 2 y + 0.4, CV 3 y - 0.2): 4 spans at 7.0, 3 spans at 7.5 (CVs as the rule at 8 mm).
- curve 1 with CV 3 y + 1.0: removed between 5.9 and 6.1 (linear).
- two inserted knots 1.3 and 1.7 (errors 1.141 and 0.680, the curve in dev/smoke_test.py): at 1.64 mm Alias
  removes both (3 spans); removing the smaller error first would keep 4.

The rule: Piegl & Tiller's knot removal run from the left only. For the knot u = k[r] (multiplicity s),
first = r - p, last = r - s, Q[first-1] = P[first-1], Q[i] = (P[i] - (1 - a_i) Q[i-1]) / a_i with
a_i = (u - k[i]) / (k[i+p+1] - k[i]) for i = first..last; the new CVs are Q[first..last-1]; the error is
|Q[last] - P[last+1]| (curve 1: 3.0, curve 2: 7.18). A knot goes when its error is within the tolerance
(curve 1 at exactly 3.0 stays: equality or rounding). The interior knots are tried from the left; after a
removal the sweep starts again from the left. Not tested: multiple knots, rational curves.

Surfcore since v0.161.0: curveedit.reduce_spans / alias_remove_knot (rational curves: the old refit).

## Double knots (2026-12-07, exact)

Curves built over the API: curve #3 with the knot 1.5 inserted twice (`dm_exact`), the same with CV 4 y + 0.3
(`dm_bump`, dev/smoke_test.py ALIAS_MULTI), the 4-span test curve (knot 1.5, error 3.0) with 1.5 inserted once
more (`dm_half`), and the unit-CV curve with knots 0 1 1 3 (`dm_old`).

Reduce spans:
- dm_exact, 1 mm: both copies go, the original curve #3 comes back.
- dm_bump: the first copy's error (the rule above, s = 2) is 1.2. At 1.21 mm both copies go (3 spans); at 1.19 mm
  Alias returns the knot raised to triple: knots 0 1 1.5 1.5 1.5 2 3, CVs as before plus (250, 300.149991), the
  midpoint of its neighbours (plain insertion, shape unchanged).
- dm_half, 1 mm: one copy goes (error 0), the simple knot stays (error 3.0): the 4-span curve with its CVs.
So: the left-to-right sweep removes copies one at a time; a knot left with multiplicity between 2 and degree - 1
is then raised to full multiplicity (Surfcore v0.162.0: curveedit.reduce_spans).

Del multi-knots (no options besides the Control Options): dm_bump gives a simple knot 1.5 with CVs (175, 288.853556)
(250, 307.6074) (325, 266.701969): Rebuild's rule (cv_space_fit onto the same knots with the double knot simple)
to 0.000000 mm; dm_half gives curve #3 back exactly; dm_old gives knots 0 1 3 and CVs (119.354839, 74.193548,
38.709677) (274.193548, -32.258065, 48.387097) (395.16129, 6.451613, -9.677419), the same rule to 5e-7 mm.
Surfcore v0.162.0: curveedit.delete_multi_knots uses cv_space_fit (before: a fit on samples).

## Curvature (Alias 2027.1, UI + API, 2026-12-08)

Options for Rebuild Type Curvature: Tolerance 1.0, Max Spans Type Relative, Max Spans Factor 5.0, Change Degree off;
Keep Originals on. Curve `rbc`: cubic, real knots 0 1 2 3, CVs (300,-100) (320,-80) (345,-130) (370,-70) (390,-110)
(400,-90). Results (`rebuildCurve`, knots without end piles):
- tol 2: 7 spans, knots 0 .555612 1.012974 1.349836 1.68829 2.033139 2.305916 3
- tol 1: 8 spans, knots 0 .553723 1.009532 1.345248 1.682552 2.026229 2.298078 2.617697 3
- tol 0.5: 11 spans
- tol 0.1, factor 5: "Curvature rebuild failed"; factor 10: 21 spans.
(All CVs in the dev data, smoke test "Rebuild Curvature Alias".)

Rule (all four results: knots within 5e-7, CVs within 5e-6 mm; the failure reproduced):
- Points of the curve, starting with its two ends only (the curve's own knots play no part). Each pass builds the
  cubic below, measures for every segment the largest distance of the curve's points inside the segment (its end
  points not counted) to the cubic, and bisects (in the curve's parameter) every segment over the tolerance, all
  in the same pass. Spans per pass at tol 1: 1, 2, 4, 8. More than factor x the curve's spans: failed.
- The cubic: the points Q_i plus one extra point a third into each end segment; parameters by chord length over
  all of them, scaled to the curve's range; knots at the Q_i only (m spans, m + 3 CVs); interpolation through all
  points; then the second and second-last CVs are projected orthogonally onto the curve's end tangent lines.
- Ruled out: least squares at the curve's parameters (8 to 10 mm off), least squares to the arc-length curve,
  natural / not-a-knot / Bessel ends, knots from curvature integrals.
Not measured: other degrees (Surfcore builds a cubic), 3D curves, Change Degree, Absolute max spans.

Surfcore v0.183.0: Rebuild Curve > Curvature (`curveedit.curvature_rebuild`), Max Spans Type / Factor as Alias.

## Closed (periodic) curve (2026-12-08)

c1 of CLOSE_2027.md built periodic over the API (7 CVs, uniform knots, real -2 .. 9, range 0 .. 7), picked, Rebuild
Curve (a tool window with Update / Undo All / Next; Keep Originals on: the result is a new curve "rebuildCurve#2").
- Curvature, Tolerance 0.5 (the window's values), Go: "rebuild completed", the curve unchanged.
- Uniform knots, Change Number of CVs, Number of Spans 5: still periodic (form 2), 5 spans, 5 CVs, real knots
  -2 .. 7 (range 0 .. 5: integer knots, not the old range), CVs (-8.8972, 5.84254, -0.52619)
  (34.82889, -24.10838, 0.2024) (115.06899, 13.31522, 5.67582) (63.85013, 90.50968, -6.50812)
  (-11.80555, 50.04044, 1.11614).
- 4 spans: (-22.1876, 10.67046, 1.53226) (35.47626, -32.27107, 0.61414) (129.19935, 39.48978, 2.86211)
  (11.83389, 90.64538, -5.07019), real knots -2 .. 6.
- 7 spans: the original CVs again (to 1e-5).

Fit rule, tried offline (scratchpad perfit*.py): the old period maps linearly onto the new one from their starts
(t = 7 s / S; best anchor of every search). The new CVs are not an interpolation (at the knots or mid-spans: 1.3 to
6 mm off). A least-squares fit of the dense curve comes within 0.41 mm (5 spans) / 0.16 mm (4); the CV-space fit on the
union of the knots (Alias' rule for open curves) within 0.59 / 0.39 mm. Alias' exact rule for closed curves is still
unknown.
- Curvature, Tolerance 0.01: an open curve (form Open), 31 spans, 34 CVs, knots clamped over 0 .. 7: Alias opens a
  closed curve when Curvature has to change it.

Surfcore before v0.204.0: Uniform knots on a closed curve counted the spans of the unrolled knot vector (13 instead
of 7) and returned an open 13-span curve that did not even close (from (0,0,0) to (90,0,5)); Curvature's Max Spans
counted 13 too. v0.204.0: curveedit.uniform_rebuild_periodic (periodic result, integer knots, Alias' anchor, the
dense least-squares fit: 0.41 / 0.16 mm from Alias' CVs, 7 spans gives the curve back) and periodic_spans (the
period's spans) for the default and for Curvature's limit. Smoke test.

## Non-planar curve, Curvature and Match knots (Alias 2027.1, 2026-12-12; UI in a Top window, results over the MCP)

Curve `rbn`: cubic, real knots 0 1 2 3, CVs (60,-30,0) (80,-10,15) (105,-60,-10) (130,0,20) (150,-40,5) (160,-20,-15) mm.

Curvature (Max Spans Relative, factor 5):
- tol 1: 8 spans, knots 0 .525765 .9414722 1.2465675 1.5619019 1.8904761 2.1334168 2.4735724 3
- tol 0.5: 11 spans, knots 0 .3170449 .5276063 .9404996 1.2435298 1.5567297 1.7325176 1.8839864 2.0037104
  2.1392825 2.4771357 3
Surfcore: the same knots and CVs (5e-7 mm): the rule found on the planar curve holds in 3D.

Match knots: the picking order is: pick the curves to rebuild ("Select/deselect curve(s) to rebuild or GO button."),
Go, then "Select a curve from which to get the knots/parameterization for rebuild."; picking the reference curve
runs the rebuild at once ("\"Match knots\" rebuild completed. Recalculate or choose next curve."). Reference `rbr`:
cubic, real knots 0 .5 2 5, planar CVs (60,-90) (75,-70) (100,-100) (125,-75) (145,-95) (160,-80). Result
rebuildCurve: knots 0 .5 2 5 (the reference's values, not mapped onto rbn's 0 .. 3), CVs (60,-30,0)
(65.971052,-22.351657,4.95987) (87.514214,-28.397738,9.196959) (118.728456,-32.054336,-7.58121)
(140.85191,-19.096211,28.12993) (160,-20,-15). Surfcore's match_knots: the same (4e-7 mm).

Surfcore v0.291.0: Match knots waits for the reference after Enter as Alias (a second pick step in the pick wait,
prompts._second_step; the picked reference runs the tool); scripts name it in the hidden `reference` option or pick
it last as before. Tested in the live Blender (invoke with one curve picked, the reference picked, timer events:
the rebuild ran with Alias' result); the real mouse click not tested. Smoke test "Rebuild 3D Alias".

Test objects deleted; Rebuild Type set back to Reduce spans, Tolerance 1; Pick > Object active.
