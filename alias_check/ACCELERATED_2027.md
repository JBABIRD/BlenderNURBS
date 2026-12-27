# Accelerated Surface: recorded in Alias 2027.1 (2026-12-13)

Units mm. Surfaces palette > Accelerated Surface (prompt "Select Surface Edge(s) or Curve on Surface(s)."), the
plate's edge at x = const picked; option window Accelerated Surface Control: Length 20, Normal Distance 5,
Continuity G2 Curvature, Form Factor 5, Explicit Control off; Flow Control Start / Interior / End Default; Surface
Type Multiple Surfaces, Bezier off, Short Edge Tolerance 0.1 (prefs mo_accelerated_surface_shift 2.0 cm,
offset 0.5 cm, conti 2, shape 5.0). The surface updates live when an option changes (history).

## Flat plate (bicubic Bezier, CVs (1250 + 40 i, -460 + 80/3 j, 0), the edge x = 1250 picked)

Result `accelerated#2` (in `Accelerated_Group#2`): degree 3 along the edge with 1 span (the edge's own), across
degree continuity + 1, 1 span. CVs across (each row the same at y = -460, -433.33, -406.67, -380), as (x, z):

| options                    | CVs across                                                                     |
|----------------------------|--------------------------------------------------------------------------------|
| G2, f 5, h 5 (defaults)    | (1270, 0) (1256.18034, 0) (1250, 0) (1250, 5)                                   |
| G2, f 5, h 10              | (1270, 0) (1256.18034, 0) (1250, 0) (1250, 10)                                  |
| G2, f 2, h 10              | (1270, 0) (1258.28427, 0) (1250, 0) (1250, 10)                                  |
| G1, f 2, h 10              | (1270, 0) (1250, 0) (1250, 10)  (degree 2)                                      |
| G3, f 2, h 10              | (1270, 0) (1261.748021, 0) (1255.198421, 0) (1250, 0) (1250, 10)  (degree 4)    |
| G3, f 1, h 10              | (1270, 0) (1263.333333, 0) (1256.666667, 0) (1250, 0) (1250, 10)                |
| G3, f 0.5, h 10            | (1270, 0) (1264.987258, 0) (1258.671599, 0) (1250.714368, 0) (1250, 10)         |
| G2, f 0.5, h 10            | (1270, 0) (1264.181271, 0) (1255.952346, 0) (1250, 10)                          |
| G2, f 0.5, h 5             | (1270, 0) (1265.154417, 0) (1258.301728, 0) (1250, 5)                           |

Found:
- The surface leaves the plate at O, Length (20) across from the picked curve, and ends Normal Distance above
  the curve (last CV p + h n); the CV before the last one is p itself (the end tangent is the normal).
- CVs 0..g (g = 1, 2, 3 for G1 / G2 / G3) lie on the line O -> p with gaps in the ratio f^(-1/g) (f = Form
  Factor): fractions (1 - r^k) / (1 - r^g), r = f^(-1/g). G2 f 5: 1 - 1/(1 + sqrt 5) = 0.690983; G2 f 2:
  2 - sqrt 2; G3 f 2: gaps 2^(-1/3) apart; f 1: even.
- Form Factor below 1: the gaps keep the ratio f^(-1/g), but CV g stops short of p by a factor that depends on
  the Normal Distance (G2 f 0.5: 0.702377 of the f >= 1 places with h 10, 0.584914 with h 5; G3 f 0.5:
  0.964282 with h 10). Rule: see the end.

## Curved plate (CVs (1100 + 40 i, -460 + 80/3 j, 2 (i in 1, 2) + 1 (j in 1, 2)), the edge x = 1100, defaults)

Result `accelerated`: degree 3 x 3, 1 x 1 span, CVs (rows along the edge):

    (1119.98268, -460, 0.83276) (1106.17192, -459.98267, 0.37285) (1100.00808, -459.96601, -0.0705) (1099.75049, -460.15583, 4.99144)
    (1119.98265, -433.33333, 1.83275) (1106.17171, -433.32761, 1.37197) (1100.00779, -433.32207, 0.92778) (1099.75025, -433.38545, 5.99454)
    (1119.98265, -406.66667, 1.83275) (1106.17171, -406.67239, 1.37197) (1100.00779, -406.67793, 0.92778) (1099.75025, -406.61455, 5.99454)
    (1119.98268, -380, 0.83276) (1106.17192, -380.01733, 0.37285) (1100.00808, -380.03399, -0.0705) (1099.75049, -379.84417, 4.99144)

In the frame at O (the surface's tangent toward the curve, its normal): CV 1 on the tangent 13.8184 from O
(0.690983 x D), CV 2 lifted by exactly 1.5 kappa a^2 (G2 with the plate's normal curvature at O), the last CV
p + 5 n. The first and last rows start where the offset line meets the plate's edge (y = -460 exactly), 0.031 mm
along the curve from the section through the curve's end.

Surfcore v0.306.0 (accelsurf.py, the same rule: geometric spacing, curvature lift at O, last CV p + h n, the
edge's degree and knots along, end stations slid until O is on the surface, the side into the surface on an edge):
the flat cases with f >= 1 exact (1e-6), the curved plate's 16 CVs within 0.0057 mm (CV 2's place along the
tangent: Alias 19.99358, Surfcore D = 19.99931; rule not found). Form Factor below 1: see the end. Not built: Flow
Control, Bezier, Surface Type, Short Edge Tolerance. (Since 2026-12-26 edges are picked themselves with Pick > Edge,
natural and trim edges.)

## Form Factor below 1 (2026-12-13, more runs on the flat plate, G2, f 0.5, Length 20)

The CVs on the line keep the ratio 1 + sqrt 2 (X2 / X1 = 2.41421 in every run) but the whole set is scaled by s
(X_g = s L; the CV before the last one is then (1 - s) L short of the curve):

| Normal Distance | X1 (from O) | X2      | s        |
|-----------------|-------------|---------|----------|
| 2               | 4.580876    | 11.059212 | 0.552961 |
| 5               | 4.845583    | 11.698272 | 0.584914 |
| 10              | 5.818729    | 14.047654 | 0.702383 |
| 15              | 7.55192     | 18.231949 | 0.911597 |
| 20              | 8.284271    | 20        | 1        |

(G3 f 0.5 h 10: s = 0.964282.) Not the rule: monotone curvature, the smallest curvature maximum over s, a
geometric progression continued into the last leg.

**Rule found (2026-12-26).** The last leg, from CV g to the end at p + h n, is never shorter than f^(-1/g) times the gap before it: CV g sits on the
curve when that holds there (s = 1), else s makes the last leg exactly that long. All six rows above within 5e-7, G1 with f 0.5 too (CV 1 at
6.97559 of 20, last leg 13.9512 = 2 x that). It is not tied to a Form Factor below 1: f 1 with Normal Distance 5 stops 5.4 mm short as well.

On a curved bicubic patch (accelerated_form_2027.json, G2, f 0.5 and 1) the end rows are within 0.08 mm, the inner rows within 0.28 mm (0.2 of it along the
edge: Alias spreads the start line's CVs evenly there; not looked into). Surfcore: accelsurf.reach, history rule "ALIAS2027B".
Before: up to 5.4 mm off.

## The inner rows on a curved patch (looked into 2026-12-27; not built)

From the recordings above (accelerated_form_2027.json f 0.5 and 1, and the curved plate with f 5), at the two end rows:
- The CVs leave the surface at O toward the **last CV** p + h n (within 0.0002 degrees), not toward p (up to 0.32 degrees apart).
- The ratio f^(-1/g) holds for the CVs' distances **in space**, curvature lift included (1.41421, 1.00000, 1 / 2.23607), not for their places along the tangent.
- Open: the whole row's length is 19.9209 / 20.0479 where a flat plate has 20 (the same for f 0.5 and 1; 19.9982 on the curved plate). Not the distance or the tangent places of p
  or of the last CV, nor p seen square to its own normal.
- Between the ends the end line runs evenly along the picked edge (as Surfcore), the start line evenly along the patch's own v: its CVs are 0.22 mm further along the edge.
Tried with the first two: end rows 0.10 -> 0.05 mm, but the surfaces' distance stayed (largest 0.017 -> 0.018 and 0.024 -> 0.027 mm), because the spacing along the edge
is what is left. So Surfcore keeps its rule: its surface is within 0.024 mm of Alias' on this patch, the CVs within 0.35 mm.
