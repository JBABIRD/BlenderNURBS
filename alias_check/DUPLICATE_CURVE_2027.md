# Duplicate Curve in Alias 2027.1 (recorded 2026-12-06 over the Alias MCP)

Option box (Curve Edit > Create > Duplicate Curve): Duplicate Type "No rebuild" (default; preference
`mo_dupl_fit` 2), Control Options: Auto Update off, Interactive on, MinMax Display off, Smoothing off,
Chain Select off. Preference `mo_dupl_fit_tol` 0.01 cm = 0.1 mm (not shown with No rebuild, but the curve
on surface below is fitted to it). Alias names the results `rebuildCurve`.

Input (mm, built over the API): `dc_surf`, bicubic Bezier 4 x 4 CVs, x = 200 i / 3, y = 100 j / 3,
z = 30 at the four inner CVs, 10 at the other CVs of the rows i = 1, 2, else 0. `dc_crv` cubic Bezier
(20, 20, 60) (80, 80, 60) (130, 20, 60) (180, 70, 60), projected along -Z onto `dc_surf` (a curve on
surface: degree 3, 28 CVs, 9 Bezier spans, parameter -17.6988 .. 0).

Run by the user with the defaults:

1. The curve on surface: `rebuildCurve`, degree 3, 4 spans (7 CVs), real knots
   [-17.698787 x3, -13.270047, -9.378788, -4.713267, 0 x3] (the curve on surface's parameter range kept;
   interior knots at 0.250 / 0.470 / 0.734 of it), CVs (20, 20, 5.292) (29.448571, 29.448571, 8.432705)
   (52.548104, 46.897745, 15.788692) (96.684473, 50.587713, 19.839117) (141.548157, 44.841378, 16.913417)
   (167.826174, 57.826174, 10.192406) (180, 70, 6.102). Within 0.083 mm of the exact projection.
2. The surface edge y = 100 (v = 1): degree 3, 1 span, exactly the edge's CVs (0, 100, 0) (66.667, 100, 10)
   (133.333, 100, 10) (200, 100, 0).
3. An isoparm clicked near the middle: v = 0.52018788 (y = 52.018788), degree 3, 1 span, the exact isoparm:
   (0, y, 0) (66.666667, y, 24.975547) (133.333333, y, 24.975547) (200, y, 0).

Surfcore v0.151.0 (`surfcore.curve_duplicate`): the edge and the isoparm identical; the curve on surface
degree 3, 4 spans within 0.073 mm (the fewest spans within 0.1 mm, each fit with parameter correction; a
plain chord-length fit needs 5). Alias' knot placement (0.250 / 0.470 / 0.734) is not reproduced: Surfcore's
knots are uniform. Smoke test "Duplicate Curve ... as Alias" (three checks).

Not compared: the other Duplicate Types, Interactive dragging of an isoparm, trim boundaries, Chain Select,
which isoparm direction Alias takes for a click (Surfcore: the drawn isoparm nearest to the click).

Surfcore v0.155.0: trim edges. A click on a trimmed surface within the pick radius of a trim edge duplicates
the edge (loops split at turns above 20 degrees; fitted like a curve on surface, fewest spans within the Fit
Tolerance). Not yet compared with Alias: which trim edges Alias offers for a click (its trim curves between
vertices) and how it fits them.

## Trim edges and Duplicate Types (Alias 2027.1, through its UI, 2026-12-06)

Input (built over the API): `dt_floor`, bicubic Bezier, x = 200 i / 3, y = 300 j / 3 mm, z = 30 mm at the four inner
CVs; trimmed by a Circular fillet (radius 10 mm, trim Automatic) against a vertical wall from (80, -20) to
(240, 220) mm (wall and fillet then deleted). The floor's trim curve on surface: degree 3, 37 CVs, parameter
0 .. 21.0926159, from (u 1, v 0.5777856) to (u 0.4136718, v 0) (CVs and knots in dev/smoke_test.py,
t_duplicate_curve_types).

Duplicate Curve (palette Curve Edit > Duplicate Curve), one click on the trim edge's middle:
- No rebuild (Alias' default): `rebuildCurve`, degree 3, 2 spans, knots in the trim curve's parameter (reversed):
  [-21.092616 x3, -10.548069, 0 x3]; CVs (82.73437, 0, 0) (101.57958, 28.82647, 6.29261)
  (140.79086, 87.06026, 16.95783) (180.57495, 144.89361, 6.39728) (200, 173.33568, 0). 0.088 mm from the true
  trim edge. Surfcore: 2 spans, 0.049 mm from the edge, 0.076 mm from Alias' curve.
- The option box: Duplicate Type No rebuild / Curvature / Reduce spans / Del multi-knots / Uniform knots /
  Match knots; Control Options Auto Update, Interactive, MinMax Display, Smoothing, Chain Select (all off);
  buttons Reset, Update, Undo All, Next. Curvature: Tolerance 1.0, Max Spans Type Relative, Max Spans Factor 5.0,
  Change Degree (off). Reduce spans: Tolerance 1.0 (shared with Curvature). Uniform knots: Number of Spans 3,
  Change Degree. Del multi-knots and Match knots: no options.
- Update with each type (the duplicate rebuilt):
  - Curvature, 1 mm: 2 spans, knot -10.549992 (CVs within 0.2 mm of No rebuild). 0.01 mm: 4 spans, knots
    -15.466753, -9.843969, -4.923073. 0.001 mm: 11 spans, knot fractions 0.1117 0.2234 0.3107 0.3979 0.4741
    0.5504 0.6272 0.704 0.7948 0.8856 (pairs: an uneven 6-span base 0 .2234 .3979 .5504 .704 .8856 1 with five
    spans halved; the base is not arc length nor curvature^p weighted arc length, p = 1/4 .. 1).
  - Reduce spans, 1 mm: 1 span.
  - Del multi-knots: 3 spans, knots -13.756922, -6.838463 (Alias rebuilds its raw trim curve, whose triple knots
    become simple, and reduces; the rule is not known).
  - Uniform knots, 3 spans: knots 0 1 2 3; CVs (82.73437, 0, 0) (95.327, 19.26166, 4.19901)
    (121.06454, 57.9003, 11.9813) (160.75112, 116.01194, 12.10243) (187.08349, 154.42285, 4.25588)
    (200, 173.33568, 0).

Surfcore v0.159.0 (Duplicate Type): No rebuild 2, Reduce spans 1, Curvature 2 / 4 / 8 spans at 1 / 0.01 /
0.001 mm (spans halved where the deviation exceeds the tolerance, starting from the No-rebuild knots), Uniform
knots a geometric fit on uniform knots to the edge points: 0.0095 mm from Alias' curve (a rebuild of the 2-span
duplicate was 0.047 mm). Del multi-knots keeps the duplicate (its knots are simple). Match knots: the last
picked curve gives the knots (not compared). The option box was restored to No rebuild, Tolerance 1.0.
