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
