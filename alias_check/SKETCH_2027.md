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
Surfcore fits longer strokes by least squares with the fewest uniform spans within the tolerance. Its CVs, knots and sometimes the number of spans
differ from Alias'.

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
