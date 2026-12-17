# Combine Curves: recorded in Alias 2027.0.1 (2026-11-10)

Units mm. Plan curve (Top, XY): CV curve degree 3, 1 span, CVs (0,3000,0) (100,3060,0)
(200,2940,0) (300,3000,0). Elevation curve (XZ plane at y = 3300): CV curve degree 3, 1 span,
CVs (0,3300,0) (80,3300,90) (250,3300,40) (300,3300,0).

Alias: Curve Edit > Create > Combine Curves (options: Automatic Direction on, Create History on;
prompts "Select the first profile curve", "Select the second profile curve"), picked the plan
curve, then the elevation curve. Result `combine` (in `combine_group`): degree 3, 11 spans,
CV box (0, 2982.0444, 0) .. (300, 3018.5159, 51.0349).

Exact combined curve (x shared, y from the plan, z from the elevation): y 2982.6795 .. 3017.3205,
z max 50.4378. So Alias fits the exact curve within its construction tolerance (0.01 mm).

Surfcore 0.20.0 (exact points sampled along the first curve, least-squares degree 3 fits with
uniform knots and chord-length parameters, spans 1, 2, ... until within 0.01 mm): degree 3,
11 spans (deviation 0.0092 mm; 10 spans give 0.012), CV box (0, 2982.2076, 0) ..
(300, 3017.7598, 50.9201). Same degree and spans; the CVs differ by up to 0.76 mm (Alias'
own fitting rule is unknown; uniform knots on the first curve's parameter or on x give 0.53 mm).
Both curves lie within 0.01 mm of the exact curve.

Not recorded: Automatic Direction off, curves of different extent along the shared axis.

## Alias 2027.1 (2026-12-09): CVs read over the API

The same two curves built over the API, Combine Curves from the palette (Curve Edit > Create > Combine Curves; plan
curve first): `combine` (in `combine_group`), degree 3, 11 spans, knots 0 0.072073669 0.178828646 0.281876983
0.438973163 0.569458141 0.764155135 0.843058077 0.937649252 1.000564732 1.064571657 1.107810327 (clamped), 14 CVs
(0,3000,0) (4.3982033,3002.7720166,4.9917801) (16.520219,3008.9467162,16.711991) (39.5377987,3016.3632807,31.8772933)
(74.1795223,3018.515873,45.2542979) (112.845798,3011.2882136,51.034877) (158.9764215,2997.2157912,50.1648724)
(197.6472367,2985.8862921,43.6430191) (232.9422922,2982.0443349,33.4872818) (255.2476979,2983.2924745,25.2014604)
(274.9165161,2988.0621059,16.0188827) (288.9343114,2993.8001671,8.1254556) (296.9254087,2998.1287063,2.3960328)
(300,3000,0).

Found:
- Not a fit: the curve passes exactly through the exact combined curve at its 12 knots (within 5e-8 mm; between
  them up to 0.044 mm away). It is a cubic interpolation of 12 points of the exact curve.
- Its knots are the cumulative chord lengths between those points divided by 300 (the ratio is 300.0000 on every
  span; 300 = the curves' common extent, also the end-to-end chord).
- End derivatives have length exactly 300 (unit speed in the chord parameter); their directions are not the exact
  tangents (0.0069 off) but almost the tangent of the parabola through the first (last) three points: a parabola
  with the middle point at parameter ratio 0.405163 (start) / 0.403900 (end) matches to 5e-7, the chord ratio
  0.403032 / 0.403174 gives 1.5e-3, arc length 0.402529 / 0.403075 too.
Not found: which points Alias samples (x = 14.5723, 40.5336, 69.2629, 115.1939, 152.837, 208.751, 231.3842,
257.9206, 274.6196, 290.3446; not dyadic in x, in the inputs' parameters or in the chord parameter; a simulation that
bisects the worst span, at its middle or at its largest error, with exact or parabola end tangents, gives 13 to 16
spans at other places), and the exact end-tangent rule. Surfcore's Combine Curves (uniform least-squares fit,
within 0.01 mm of the exact curve) is unchanged.

## Construction found (2026-12-14, offline from the data above)

Given Alias' 12 points Q_i (the exact combined curve at the x values above), its curve is reproduced to 3e-5 mm in
every CV (the x values are rounded to 4 decimals) and its knots to 2e-7:
- knots: the cumulative chord lengths |Q_i Q_i+1| divided by 300 (no extra points), clamped cubic, 14 CVs;
- interpolation through the 12 points plus two end-derivative conditions;
- end derivative: 300 x the unit tangent at Q0 of the parabola through Q0, Q1, Q2 with parameters 0, r, 1 where
  r = |Q0 Q1| / |Q0 Q2| (0.405163 at the start, 0.403903 at the end: the recorded ratios); likewise at the end.
Still open: which points Alias takes. Ruled out with this construction (tolerance 0.01 mm): bisection in x of every
segment over the tolerance (20 / 22 spans from 2 / 3 starting spans) or of the worst only (18 / 20); insertion at the
largest error, in every segment (21) or the worst (18). Alias' curve is up to 0.044 mm from the exact one between its
points, so its point rule does not hold the tolerance in between; insertion at the largest error with 0.044 gives 11
or 12 spans but at other places. Step length against curvature: neither c^2 k (sagitta) nor c k (turning angle) is
constant along Alias' points. Surfcore's Combine Curves (fewest uniform spans within 0.01 mm: 11 as Alias) unchanged.


## A straight plan line (Alias 2027.1, 2026-12-15)

Plan curve a straight line (0,3000,0) .. (300,3000,0) (cubic, CVs at x 0 / 100 / 200 / 300), elevation curve as above
(CVs (0,3300,0) (80,3300,90) (250,3300,40) (300,3300,0)); Combine Curves started with `alias_api.execute("CombineCurves")`,
both curves clicked, projection directions typed (Alias asks for them here: "[x or y or z]" for the line: z, then
"[x or y]" for the elevation: y). Result `combine`: degree 3, 9 spans, knots 0 0.069572169 0.17394788 0.435543163
0.590163043 0.6931664 0.877593687 0.999938143 1.045842326 1.076448473, CVs (0,3000,0) (4.6281276,3000,5.1945454)
(17.1981929,3000,17.3292573) (54.1437198,3000,41.1028653) (106.9244649,3000,52.0635854) (158.8424242,3000,49.7771763)
(202.5356173,3000,42.6254955) (242.0503336,3000,31.1316888) (274.3340348,3000,16.6527063) (291.4144396,3000,6.4168248)
(297.5900675,3000,1.886687) (300,3000,0).
The same construction: the curve passes through the elevation curve at every knot (within 4e-8 mm), knots = chord
lengths / 300. The points (x): 15.0327, 41.3003, 117.5411, 163.8969, 194.3985, 247.4947, 280.8291, 292.5858
(elevation parameter 0.0589, 0.1498, 0.3768, 0.5075, 0.5957, 0.7647, 0.8964, 0.9553). Segment chords 20.9 / 31.3 /
78.5 / 46.4 / 30.9 / 55.3 / 36.7 / 13.8 / 9.2 mm: neither chord x curvature nor the sagitta is constant, and the
interpolant is up to 0.027 mm off the exact curve in the long third span (over the 0.01 mm tolerance), so the
points are not placed by an error test on the result. Probably the points of an intersection marcher (the two
curves' extrusions intersected); not reproduced. Surfcore unchanged.

## Rule found (2026-12-16, offline from the two recorded results), except one point

Alias' points come from a comparison in the two views, not from the 3D distance:
1. Points start with the two ends of the common extent. Interpolation as above (chord knots, parabola end tangents;
   with two points a straight line).
2. In every span the curve is evaluated at 0.2, 0.4, 0.6, 0.8. Each point's distance to the first picked curve is
   measured in that curve's view (2D, closest point). Where a span's largest distance exceeds 0.1 mm, the exact
   combined point above that closest point is added; all spans in one pass. Repeat until no span is over 0.1 mm.
3. Then the same against the second curve, in its view.
Straight plan (2026-12-15 test): all 8 points to 1e-7 mm, the 12 CVs to 5e-8 mm. Curved plan (2026-12-09 test): all
CVs to 1e-7 mm once its first point, x = 115.19386561, is given.
Open: that first point. On the straight line between the ends the largest distance to the plan curve is a tie (17.274 mm
at 0.2 and 0.8; closest points x = 59.5266 and 240.4734; 0.4 / 0.6 give 122.1688 and 177.8312). Excluded: the 3D
closest point (120.36), the elevation's (117.54), alternating projections (119.8 to 120.4), other fractions,
compositions of these, unfinished Newton / Gauss-Newton searches. With either tied point the rule gives 10 spans
instead of 11. Surfcore therefore uses the rule only when the first curve is straight (there it is complete) and
keeps the uniform fit otherwise (11 spans on the test, CVs within 0.76 mm).

### The start, measured again (Alias 2027.1, 2026-12-16)

The four plan curves named before (y CVs 0, 60 s, -60 s, 0 for s = 0.01, 0.1, 0.5; and 0, 60, 0, 0), the same elevation
curve, both picking orders: 8 results by clicks. Then 48 more results by moving the CVs of one clicked pair over the API (Create
History rebuilds the curve). 56 different results with CVs, inputs and start in `combine_2027.json`.
- The rule above holds in every one: given the start, all knots and CVs come out to 1e-7 mm (49 of 49 curves with inner
  points; 7 results have none). Only the start is open, and it is not always one point:
  - 4 start from the two ends (one of them skips the first curve), 12 from the "fifths" (the exact points at the parameters
    0.2, 0.4, 0.6, 0.8 of both curves, all kept), 33 from one inner point.
- Found: before the first curve is followed, Alias tests one cubic span between the ends whose end directions are those of the
  interpolation through the fifths. When it lies within 0.1 mm of the first curve at 1/5 .. 4/5, the first curve counts as
  followed and the second one starts from the plain ends. This decided all results with no inner point and s = 0.01. Side
  effect in Alias: plan y CVs 0, 6, 6, 0 with a flat elevation gives a straight line, 4.5 mm off the plan curve.
- Open: which of fifths / one point is taken otherwise, and where the one point lies. It is near a fifth but not on it (flat
  elevation: plan 0, 6, -6, 0: 60.02597509; 0, 60, 0, 0: 239.60258162; 0, 60, 60, 0: 181.71242994) and turns over with
  rounding: the same inputs moved from x = 1500 to 1000 gave 60.026 / 239.974 (mirrored), or fifths / 244.215.
- Excluded for the one point (two rounds of searches on all results at once): the point closest to the chord's, to one
  cubic span (least squares, through any of the fifths, with exact or interpolated end directions and chord, arc or polygon
  length), to interpolations through 2 to 23 points equal in x, parameter or arc, to the fifths with some left out, and the
  stages of the Fit Curve rule; best median error 0.02 mm, never all cases.
Surfcore therefore still uses the rule only when the first curve is straight, and keeps the uniform fit otherwise (11 spans on the
first test, CVs within 0.76 mm). With a straight first curve the start is the two ends, except that Alias broke three ties
between mirrored points the other way and twice started from the fifths (flat line first, the other curve 0, 60, 60, 0; and a
straight plan first, elevation 0, 60, 0, 0).
Looked at again for a straight first curve (2026-12-16): no condition on the shapes can decide it. A flat first curve with
0, 60, 0, 0 as the second gives the two ends when the elevation is the flat one and the fifths when the plan is, the
same pair seen from the side; and the tie of 0, 60, -60, 0 goes to 240 with a flat line and to 60 with a sloped one. Not built.

### The start once more, and the choice of rule (2026-12-16 night, offline on the 56 results)
- If the one point is the foot of the one-span test curve at 1/5 or 4/5, that curve's end tangents must be a little longer than the
  polygon through the fifths in some cases and shorter in others: for a plan with inner CVs 0, h by -1.3e-5 h^2 of their length, for
  h, -h by +6.1e-5 h^2. Not the chord, the polygon, the arc length, nor these times the length of the end parabola's
  derivative (with the chord or the polygon to its third point; median misses 0.9 to 3.2 mm).
- Surfcore's uniform fit against Alias' construction from one fixed start, over all 56 (number of spans equal to Alias' / sum of the differences
  in spans / CVs within 0.01 mm): uniform fit 19 / 86 / 0; from the two ends 35 / 34 / 3; from the fifths 19 / 75 / 12; from the foot at
  1/5 22 / 46 / 1, at 4/5 22 / 54 / 2. From the two ends is better on the whole but has the worse span count in 15 of the 56, so no
  fixed start is right throughout: the uniform fit stays for a curved first curve. All of them lie on both input curves within the
  tolerance; only the spans and CVs differ.

### The start, third round (2026-12-17 night, offline on the 56 results; the fitting habits found on Blend Curve and Profile tried)
- Confirmed: if the one point is the foot of a one-span cubic at 1/5 .. 4/5, that cubic's end directions are those of the interpolation through
  the fifths, not the exact tangents: with them the length of its handles follows one law for a flat and a sloped elevation (the excess over a third of the chord
  divides by 1 + slope^2 to 2e-4 of itself), with the exact tangents it does not.
- What the handles must be, for small heights h (plan CVs 0, p h, q h, 0 over 300 mm; a0, a1 = the excess of their x parts over 100 mm, relative): p, q = 1, -1:
  a0 = a1 = 2.5804e-5 h^2; p, q = 0, 1: 4 a0 - a1 = 9.87e-7 h^2. Any candidate can be tested on these two numbers.
- Excluded with them: least squares with the directions kept through the fifths, or 6 to 101 samples of the exact curve or of the interpolation, with even, chord or
  arc parameters, with 0 to 12 passes of closest points; the same with free CVs or with the ends weighted 10 (Profile's habit); every state of
  the Fit Curve stages A and B (0 to 10 passes each) from three starts; the least of |C'|^2, |C''|^2, |C'''|^2 and Blend Curve's two mixes of them; equal speed at the ends and
  the middle; the polygon, chord, arc and parabola lengths. The nearest (even least squares, two pulls of stage B) misses by 40 to 100 % of the excess.
Unchanged: Alias' rule for a straight first curve, the uniform fit otherwise.

### The start, fourth round: no test on the shapes can decide it (2026-12-17, offline on the 56 results)
- Two pairs of recorded cases have the same two curves and the same picking order but another start: plan 0, 60, 60, 0 with a flat elevation gives one point (181.712) at x 1500 and the fifths at x 0; plan 0, 6, -6, 0 with the curved
  elevation gives one point (244.215) when clicked and the fifths when the result was rebuilt by history. So degree, spans, planarity, length ratio, deviation and picking order cannot separate them; tabulated all the same, for the
  one-span curve and for the interpolation through the fifths, against both curves:
  - the interpolation's largest distance from the first curve: fifths taken at 0.007 to 0.50 mm, one point at 0.007 to 1.13 mm; 0.1 mm does not separate them (0, 6, -6, 0: 0.097 and still one point);
  - the mirrored pair 0, 6, 0, 0 (fifths) and 0, 0, 6, 0 (one point) differs in no such quantity at all.
- New: the fifths were taken in 12 of the 48 results rebuilt by history and in **none of the 8 clicked ones** (7 one point, 1 plain ends). That may be chance (about one in ten), or the fifths come from the rebuild.
- The one point itself is exact under mirroring (0, 60, 0, 0: 239.602581625; 0, 0, 60, 0: 60.397418375), so it follows from the shapes. If it is the foot of a one-span cubic with the end directions of the interpolation, the
  handles of the symmetric cases must be longer than a third of the chord by (flat elevation): 0, h, -h, 0: 0.0022 (h = 6), 0.0241 (20), 0.1984 (60), 0.5998 (120); 0, h, h, 0: 0.0639 (60), 0.2680 (120).
  Excluded with these: the least of the integrals of k^2 ds, (dk/ds)^2 ds, of the speed's variance, of the tangential acceleration, the least largest curvature, the most even speed, arc length nearest to the parameter.

**One measurement would decide how to go on** (Alias, Create History on, 100 mm grid as before). Build by clicks, plan picked first, each pair new: a) plan 0, 60, 60, 0, flat elevation, at x 0 and at x 1500; b) plan 0, 6, 0, 0,
flat elevation, at x 1500; c) plan 0, 60, 30, 0, flat elevation, at x 1500; d) plan 0, 6, -6, 0 with the elevation 0, 90, 40, 0 (x 0, 80, 250, 300), built twice. Then move one plan CV by 1 mm and back in each.
- If the fifths come from the rebuild by history: no clicked result holds points at x = 60, 120, 180, 240 exactly; some do after moving and back.
- If rounding decides: a) at x 0 and b), c) have those points at once, as recorded by history, and d) gives the same curve both times.
In the first case only the one point is left to find for a fresh Combine Curves. In the second no rule on the shapes exists and the choice can be closed as rounding.

## The start found (2026-12-17, Alias 2027.1; combine_clicked_2027.json)
The measurement asked for above: the same pair at x 0 and x 1500, and the same pair built twice, give the same points; moving a CV by 1 mm and back restores the curve exactly. So there is a rule.
- **The fifths are an exception, not the start.** 54 shapes, each on two pairs: the pair at the origin never had them (75 results), the others now and then (about 1 in 10, also for shapes that give one point on the other pair).
  Probably a step that fails on rounding. Surfcore leaves them out. The mirrored results of symmetric plans (60.026 / 239.974, 118.288 / 181.712) are a tie decided by rounding.
- **The rule.** Before the first curve is followed, one cubic span between the two ends is compared with it at 0.2, 0.4, 0.6, 0.8 (in its view). Its end directions: those of the interpolation through the exact points at the fifths of both
  curves (up to 8). Its handles: as long as those of the cubic through the ends and the exact points at 1/3 and 2/3, chord-length parameters. Within 0.1 mm everywhere: the first curve counts as followed, the second one starts from the plain
  ends. Else the one start point is the exact point above the closest point at the largest distance.
- How well: the heights at which Alias stops leaving the straight line (bisected to 0.00006 mm for ten shapes): the trial curve's distance there is 0.1 mm within 0.0017 for eight of them (0.007 and 0.014 for the two arches nearest to a symmetric one). Start points within 0.004 mm up to a height of 20 mm on 300, 0.06 at
  60, 0.1 to 1.1 at 120 (S-shapes of 6 mm: 0.000007). What is missing is of the third order in the height; tried without success: thirds on the interpolation, other end conditions, least squares.
- Over all 98 results without the fifths: the number of spans in 95 (before 19 of 56), all knots within 0.1 mm in 80, within 0.01 in 60. The three others have a height of 120 on 300.
- Not copied: Alias leaves a shallow plan with a straight elevation as a straight line (0, 6, 6, 0: 4.5 mm off the plan). Surfcore follows the plan when the result would be more than 0.5 mm off; 11 of the 98 results differ for that.
Surfcore since v0.435.0; histories of older files keep the uniform fit. Curves that do not run one way along the shared axis: the uniform fit, not compared.
