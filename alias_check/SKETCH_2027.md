# New Sketch Curve (Alias 2027.1, 2026-12-16)

`DE_CurveSketch`, prompt "Sketch a curve."; drag with the left button. Options (New Sketch Curve Options): Curve Degree 1 / 2 / 3 /
5 / 7 (3), Tolerance 3.0, Maximum Spans 2, Pivot Position Origin / Curve Center / First CV (default) / Bounding Box Center / Last CV.

Strokes driven with the mouse, one point every 30 ms, Top view (0.874 mm per pixel), curves read over the API; the same stroke
gives the same curve each time.

## Pivot Position
Quarter-circle stroke, CVs (-480.953,-128.716) (-345.134,-138.966) (-255.238,-247.211) (-223.239,-313.175) (-218.749,-390.920), knot 0.5448014:
- Curve Center: pivot (-295.19373, -205.27646): half way along the curve's length.
- Bounding Box Center: (-349.85081, -259.81764).
- Rotate and scale pivot are the same point. The default, First CV, and Origin / Last CV were not read (taken by name).
New CV Curve, New Edit Point Curve and Blend Curve have the same option in Alias' preferences (mo_newcrv_cvs_pivot, _eps_pivot, _blend_pivot).

## The fit
| stroke (points) | options | result |
|---|---|---|
| 2 or 3 points | default | no curve |
| 4 points | default | 1 span, interpolates the points at chord-length parameters (0.01 mm, the sampling used) |
| 5 points (zigzag) | default | 1 span, 1.07 mm off; parameters of the nearest points 0.174 0.368 0.706 (chord 0.301 0.487 0.740) |
| 6, 7, 8 points | default | 2 spans, 30 / 65 / 77 mm off; knot 0.559 / 0.503 / 0.541 |
| quarter circle (31) | default | 2 spans, 1.8 mm off, knot 0.5448 |
| S (41) | default | 2 spans, 5.7 mm off, knot 0.5514 |
| three waves (61) | default | 2 spans, 84 mm off, knot 0.5 |
| quarter circle, S, waves | Maximum Spans 8 | 4, 6, 8 spans; some knots half way between their neighbours |
| all | Tolerance 500, 1 span | no curve: the tolerance also seems to thin the stroke |

Tried and ruled out: least squares at chord-length, centripetal or uniform parameters (also weighted, or thinned by the tolerance), with
Newton or nearest-point corrections of the parameters from the chord start (passes 16 mm beside the 5-point curve), least squares for any parameters
(5 points: 0.09 mm off at best with the default options, 0.87 mm with Tolerance 50 and one span). Not followed further: the iteration is Alias' own.

As Alias since 2026-12-16: no curve from 2 or 3 points, 4 points interpolated at chord-length parameters (smoke test "Sketch").
Surfcore fitted longer strokes by least squares with the fewest uniform spans within the tolerance until v0.433; now: the end of this file.

### The raw strokes tried offline (2026-12-16 night, `sketch_2027.json`)
- Stroke E (5 points, one span): the differences stroke point - curve at the points' chord-length parameters are exact multiples (1e-5) of
  one vector, so the fit is linear in the points at chord-length parameters, keeps the ends and reproduces cubics. It is not plain least
  squares: as weighted least squares the three inner points would count 0.8137 : 1 : 0.7936.
- Quarter circle (31 points, one span): 1.65 mm from plain least squares at chord-length parameters, nearer to the stroke in the middle, farther
  near the ends. The weights of stroke E as a function of the parameter (0.41 + 0.59 x 4u(1-u)) do not give it.
- Stroke B, one span: not from chord-length parameters (340 mm off), so the parameters were changed there.
- Ruled out on both one-span strokes: least squares over every symmetric choice of the 31 points, weights by the chords' lengths, a dense
  fit of the interpolating spline (not-a-knot, natural, pchip, Akima) or of the polyline, repeated nearest-point parameters (moves the other way).
- Largest distance of a stroke point from the curve, Alias / Surfcore (defaults): A 118 / 40 mm, B 66 / 47, C 5.0 / 2.9, D 15 / 18, E 104 / 0.1 (2.4 mm
  per pixel). Surfcore's curve mostly stays nearer to the stroke; Alias' stays smoother on zigzags.

## Raw data (2026-12-16, night)
`sketch_2027.json`: five strokes (A - E, 5 to 31 points, in mm) with the resulting degree, knots and CVs, defaults and Tolerance 0.5 - 30, Maximum Spans 1 - 8,
Curve Degree 1 and 5 (19 cases), for a fit to be tried without Alias. Stroke B: Tolerance 0.5, 1 and 10 give the same curve, 3 and 5 another, 30 a third;
Maximum Spans 3, 4 and 8 the same three spans, the knot added half way between the 2-span knot and the end.

## Found offline on the 21 fits (2026-12-17)
- **One span:** least squares of all four CVs at chord-length parameters, the end CVs free too, and only then the end CVs put on the stroke's ends. Stroke E: the CVs to 7e-5 mm.
- **The tolerance thins the stroke first.** Quarter circle C, one span: of all 32768 symmetric choices of its 31 points exactly one gives Alias' CVs, to 4e-5 mm (the next misses by 0.004): points
  0 1 5 7 10 12 14 16 18 20 23 25 29 30. One rule keeps just these, with any limit from 2.40 to 3.05 mm, so with the Tolerance of 3: going along the stroke, point i stays when the step i .. i+1 leaves the
  direction of the step after the last point kept by more than the tolerance (measured square to that direction). With Tolerance 500 fewer than 4 points stay: no curve, as recorded.
  Checked on one thinned stroke only; on the others (tolerances 0.5 to 30) the rule drops nothing, so they do not test it. Also possible on this stroke: a limit on the angle between 3.7 and 4.8 degrees.
- **Spans = points left / 3, rounded down, Maximum Spans at most:** right in all 21 (5 points 1; 6 and 7 points 2; 9 points 3, also with Maximum Spans 4 and 8; 14 points 4, also with 8), and in the table above for 4 to 8 points.
- **Open: two and more spans, and stroke B with one span.** Ruled out:
  - Fit Curve's fitter on the stroke as polyline, on the interpolating spline or on the one-span fit (stages A, B, blocks; 1 and 2 spans): 16 mm (C, one span) to some 100 mm off.
  - D (6 points, 5 CVs) is not the least-squares fit of its 6 points for any increasing parameters found by a search from many starts, ends free or fixed, knot as recorded, at 0.5 or free (best: the normal equations miss by 1.5 to 4 mm);
    degree 5 (7 points, 7 CVs) does not pass through the points, as every least-squares fit at different parameters would.
  - B, one span: no choice of its points and no weights at chord-length parameters; not on the way of Newton, Gauss-Newton or nearest-point corrections (steps times 0.25 to 3, starts from lengths to the power 0 to 2 and Foley's) nor their end.
  - Smooth strokes are changed too: C with 2 spans is 5 mm off the stroke where the least-squares fit is 0.4 mm off; C and D have nearly the same knot (0.5448, 0.5442), and all curves of two and more spans run about twice as fast at
    the ends as in the middle.
Surfcore since v0.434.0: the thinning, the number of spans and the one-span fit; two and more spans by least squares with uniform knots as before.
Over the 21 fits: spans as Alias 14 before, 21 now; largest distance from Alias' curve, mean 53 before, 44 mm now (the strokes are about 1.1 m long); two curves exact (before none).

## Dense strokes (2026-12-17, `sketch_dense_2027.json`)
- Half circle of radius 100 in 1 mm and in 5 mm steps: 2 spans, knot exactly 0.5, CVs within 0.07 mm of each other. Plain least squares of all points at chord-length parameters (Surfcore): CVs within 0.5 mm of Alias', the stroke at most 1 mm from Alias' curve.
- S of 300 x 40 mm in 2 mm steps, point-symmetric: Alias' result is not symmetric (knot 0.4897832) and up to 3.02 mm off the stroke; its second and third CV lie 14 and 24 mm from the least squares fit's. Steps shorter than the tolerance do not empty the stroke, so the thinning found
  on 40 mm steps is not the whole rule.
- Ruled out on the S: seven ways to thin the stroke (strip, step, cone, next point, chord, distance, Douglas-Peucker) at 3, 1.5 and 0.3 mm with chord-length parameters, ends kept or free: all 23 to 26 mm off. Closest-point passes from the chord start
  (1 to 400) move away from Alias' curve. Against the arc length its parameters run ahead by up to 0.035 in the first half, so they were changed by something else. Open.

## The knots of 2 and more spans, found (2026-12-24, offline from the recordings above)

Alias does not fit by least squares there. It picks spans + degree points X of the stroke (ends included) as control polygon, and:

- **Knots, exact** (1e-8, no constants): w_0 = 0, w_i = w_(i-1) + sqrt|X_i - X_(i-1)|, scaled to 0..1; each inner knot is the mean of `degree` consecutive inner w. Picks
  (by trying every subset): D 0 2 3 4 5; A 0 2 3 5 6; B with tolerance 3 and 5 0 2 4 6 8, with 0.5, 1 and 10 0 2 5 6 8; C 0 10 18 25 30, 3 spans also 5, 4 spans also 5 and 14; A with degree 1
  0 3 6; the dense stroke s2 0 34 60 128 156 (6e-8, one hit in 600,000). Not so in h1, h5, B with tolerance 30, A with degree 5: the knot is 0.5 there;
  B with 3, 4, 8 spans: the knot of 2 spans and halves after it. Probably too few points were left and spans were halved.
- **CVs, close, not exact:** the CVs start at X; again and again each inner CV moves by a share of (nearest place on the stroke - point of the curve nearest to the CV). Every move
  recorded on the zigzags is square to one leg of the stroke (4e-6). Share 0.5, ten times: within 0.7 to 8 mm of Alias' CVs on 600 mm strokes (before: 65 to 325 mm), but 42 mm on C and
  nothing for degree 1.
- **Which points it picks: not found.** Leaving out points near the chord of their neighbours, with a limit that grows from pass to pass, gives 7 of 8 sets with tuned numbers and the wrong
  ones on dense strokes.

Not built: with the points picked wrongly the curve gets worse on dense strokes, the usual case by hand (h1 0.26 -> 10 mm, h5 0.21 -> 8, s2 2 -> 6).
What would tell: 5 points at degree 2 with 2 spans (two inner CVs only); one 9-point zigzag at tolerances 0.5 to 30 in mixed order.

## Some 560 more strokes (2026-12-25, `sketch_spans_2027.json`: the last 95)

- **Number of spans, found:** go along the stroke; a point counts when the next one lies more than about 2.5 x Tolerance beside the line of the first step after the last point counted (2.5 to 2.7
  fit alike). Points counted (ends included) / 3, rounded down, Maximum Spans at most. 116 of 119 recorded fits (the rule of 2026-12-17: 94). **Built in v0.470.0.**
- **Which points are kept, short strokes (6 to 14 points, 439 cases):** 432 right with passes over the list in which every second inner point is tested and dropped when its height over the
  chord of its two neighbours is below a limit: first at about 29 x Tolerance (1.05^69) until nothing changes, used if degree + 1 points stay, else all points again from Tolerance; then the limit grows
  by 5 % per pass until spans + degree points are left. Fewer left than wanted: the longest spans are halved.
- **Longer strokes: not that rule.** Of 47 strokes of 8 to 45 points (degree 1, where the knots name the points directly) it gives 17. The kept points are not always among those counted for the spans.
  No single way of thinning (nine tried, each at every limit) gives more than 18 of the 47.
- **Not built, on purpose:** with that rule and the CVs' moves of 2026-12-24 the curve is no nearer to Alias' than the least-squares fit: where it gives a curve, mean 19 mm against 17 on strokes as drawn by hand
  (6 strokes), 77 against 74 on rough ones (21).
