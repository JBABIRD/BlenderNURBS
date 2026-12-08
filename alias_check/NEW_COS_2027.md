# New Curve on Surface (Alias 2027.1, UI, 2026-12-08)

Option window "New Curve on Surface Options": Curve Degree 1 / **3**, Knot Spacing **Chord** / Uniform. Prompts:
"Select a surface to build a curve on.", then "Select surface or enter new curve on surface edit point position
(u,v)". Edit points can be typed as "u v" in the prompt line (exact inputs; also without clicking the surface first:
then the last surface is used). A click on the surface also adds an edit point.

Surface `pj2_srf` (bicubic, knots 0 .. 2 both ways). Results read over the API (uv CVs, knots without end piles):

| inputs (u, v) | spacing | knots | uv CVs |
|---|---|---|---|
| (0.3,0.4) (0.8,0.9) (1.3,0.7) (1.7,1.5) | Chord | 0 0.707107 1.245623 2.14005 | (0.3,0.4) (0.444924,0.65846) (0.700218,1.113758) (1.486589,0.427821) (1.617985,1.087953) (1.7,1.5) |
| click (0.002476,0.814045), then (0.2,1.6) (1.0,1.2) (1.8,1.7) | Chord | 0 0.810396 1.704823 2.648221 | (0.002476,0.814045) (0.022917,1.189523) (0.065918,1.979413) (1.069027,0.865794) (1.552052,1.417035) (1.8,1.7) |
| as the first | Uniform | 0 1 2 3 | (0.3,0.4) (0.464444,0.651111) (0.793333,1.153333) (1.326667,0.386667) (1.575556,1.128889) (1.7,1.5) |

Rule: a clamped cubic through the points at its knots, the knots the cumulative chord lengths in (u, v) (Chord) or
0, 1, 2 ... (Uniform), with **natural ends** (second derivative zero at both ends): all three within 5e-7. Alias'
New Edit Point Curve instead uses circle tangents at the ends (Surfcore's `curve_interpolate`, checked earlier);
the curve-on-surface tool does not. Not measured: degree 1, 2 or 3 points, closed curves.

## Surfcore (v0.182.0)

`cos.uv_curve` builds degree 3 with natural ends (`natural_cubic`); before, it used the Edit Point curve's circle
tangents (uv CVs up to 0.12 off). Smoke test "New COS Alias".
