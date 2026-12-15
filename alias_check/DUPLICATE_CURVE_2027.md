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

## Names, and the Curvature rule searched (Alias 2027.1, 2026-12-15, over the MCP)

A picked free curve `dup_a` (cubic, real knots 0 1 2 3, CVs (0,3150,0) (30,3170,5) (60,3140,0) (90,3180,-5)
(120,3150,0) (150,3170,0) mm), `alias_api.execute("DuplicateCurve")` with the defaults: a new top-level curve
`rebuilddup_a`, an exact copy (degree, knots and CVs). So Alias names a duplicated curve "rebuild<name>"; the
duplicates of a curve on surface, an edge, an isoparm and a trim edge (no names of their own) are "rebuildCurve".
Surfcore v0.407.0: the same names (Blender adds .001 to repeats); `sc_duplicate` on the new curve keeps the source
and its kind (curve, curve on surface, edge, isoparm, trim edge).

Curvature on the trim edge above, Rebuild Curve's exact Curvature rule (REBUILD_2027.md) tried on three curves; none
gives Alias' 2 / 4 / 11 spans and knots:
- the true trim edge in the trim curve's parameter (reversed): 2 / 6 / 12 spans, knot -10.547944 at 1 mm, middle
  CV z 16.583 (Alias -10.549992, z 16.95783);
- Alias' No-rebuild duplicate: 2 / 2 / 2 spans, knot -10.545968, middle CV z 16.95845;
- the true edge at the No-rebuild duplicate's parameters: 2 / 6 / 12 spans.
Alias' 1 mm result is near the rebuilt duplicate, its 0.01 mm knots (fractions .2667 .5333 .7666) are not bisections.

## Duplicate Types on picked curves (Alias 2027.1, 2026-12-15, option box in the UI, results over the MCP)

Curves built over the API: `rbn` (Rebuild Curve's 3D test curve: cubic, real knots 0 1 2 3, CVs (60,-30,0) (80,-10,15)
(105,-60,-10) (130,0,20) (150,-40,5) (160,-20,-15)), `dmk` (cubic, real knots 0 1 1 2 3, CVs (60,40,0) (80,60,10)
(100,20,0) (120,50,-10) (140,30,5) (150,55,0) (165,40,-5)), `rbr` (Rebuild's Match reference: knots 0 .5 2 5).
Duplicate Curve, a type chosen, the curve picked, Go (the next type with Update, or Next and a new pick):
- Curvature, 1 mm (factor 5 Relative): 8 spans, knots 0 .525765 .9414722 1.2465675 1.5619019 1.8904761 2.1334168
  2.4735724 3, the CVs of Rebuild Curve > Curvature (REBUILD_2027.md) to the printed digits.
- Reduce spans, 1 mm: rbn unchanged (3 spans, the same CVs).
- Uniform knots, 5 spans: knots 0 1 2 3 4 5 (numbered 0 .. spans, not the curve's 0 .. 3), CVs (60,-30,0)
  (72.005307,-17.846109,9.093651) (90.560726,-27.538797,6.506981) (109.458893,-44.692662,-2.229146)
  (125.263994,-14.999874,12.104779) (141.947973,-26.170765,12.072168) (154.007031,-32.139086,-3.009752)
  (160,-20,-15): Rebuild's Uniform rule (cv_space_fit) to 7e-7 mm.
- Del multi-knots on dmk: knots 0 1 2 3, CVs (60,40,0) (81.333333,49.333333,11) (113.333333,33.333333,-15)
  (139.333333,35.333333,4.5) (150,55,0) (165,40,-5): Rebuild's Del multi-knots to 5e-7 mm.
- Match knots: rbn picked, Go, then "Select a curve from which to get the knots/parameterization for duplicate."
  (the second pick runs it). Reference rbr: knots 0 .5 2 5 and exactly Rebuild's Match result. Reference dmk (a
  double knot): knots 0 1 1 1 2 3 (8 CVs: rbn with the knot 1 inserted twice, shape unchanged); Surfcore's
  match_knots gives 0 1 1 2 3 (the same shape, one knot fewer): not explained.
- Names: every rebuilt duplicate was `rebuildCurve` (`#2`, `#3` for repeats); only No rebuild gives "rebuild<name>".
- A click on overlapping curves opens a chooser with their names.

Surfcore v0.407.0: a picked curve's Curvature, Reduce spans and Uniform knots use Rebuild Curve's exact functions
(before: fits to sample points); Uniform knots (also of fitted duplicates) are numbered 0 .. spans; names as above.
Smoke test "Duplicate Curve types on a picked curve as Alias". Not compared: which isoparm a click takes with
Isoparm Auto, dragging the isoparm (Interactive). The option box was set back to No rebuild (Uniform 3 spans); test
curves deleted, Pick > Object active.
