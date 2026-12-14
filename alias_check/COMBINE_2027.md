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

