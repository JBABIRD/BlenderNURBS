# Curve Section and Sort Sections: recorded in Alias 2027.0.1 (2026-11-11)

Units mm, Top view (orthographic).

## Curve Section options (the option window, not the raw prefs)

- Sectioning Mode: Trim (default) / Segment / Slice.
- Slice Creation Mode (only with Slice): Create Curve (default) / Insert Edit Points / Insert Points.
- Sectioning Criterion: Geometry (default) / Parameter / Distance.
(tool_option_defaults.json has mo_crvSection_mode 1, criterion 0, slice_type 0; the window shows Trim
selected, so the window is taken as the truth.)

## Slice > Create Curve

Section line: curve#4, degree 1, (150,-100,0)-(150,450,0). Curves to slice, picked in this order where
they cross the line: curve#5 (CVs (0,380) (200,420) (400,380) (500,400)), curve#3 and curve#2 (from
the Stretch test). Go, then the line. Result: "crvSection", degree 3, 2 spans (5 CVs) through the three
crossing points (all on the line). Positions along the line, read off the screen (pixels, top down):
crossings 401.2, 683.8, 1208.2; CVs 401.2, 478, 622.6, 1015.6, 1208.2.

Fits (same three points): uniform parameters with zero second derivative at both ends gives CVs
475.3, 623.3, 1013.3 (within the reading error, about 3 px); chord parameters give 495.4, 764.4,
1033.4; centripetal 488.2, 693.6, 1020.0. Surfcore uses the uniform, natural-end interpolation
(curveedit.natural_interp). Not recorded with points that are not on a line.

Trim, Segment, Insert Edit Points / Points, Parameter and Distance were not run in Alias; Surfcore
follows the help: Trim keeps the part where each curve was picked (Surfcore records the pick point;
without one it keeps the longest piece), Segment splits, orthographic views section where the curves
cross as seen in the view, perspective views need real 3D intersections.

## Slice > Create Curve, exact (Alias 2027.1, 2026-12-07, results read over the Alias MCP)

Section line cs_L (-200,-100) - (-200,450), straight curves from x -250 to -150 crossing it, picked bottom up
("Click on first curve to slice." / "Click on the next curve (in sequence) to Slice."), the Go button (bottom
right), then "Select geometry to section (Slice) with." and the line. Result "crvSection", knots in unit steps
(one span between neighbouring crossings), all CVs on the line (x -200); the y values:

| sliced curves | crossings y | crvSection |
| --- | --- | --- |
| 4 lines, degree 1 | 0 40 160 400 | degree 1, CVs = the crossings |
| 4 cubics (straight) | 0 40 160 400 | degree 3, CVs 0 9.346405 26.688453 132.570806 312.875817 400 |
| 1 line + 3 cubics | 0 40 160 400 | degree 3, the same CVs |
| 4 quadratics | 0 40 160 400 | degree 2, CVs 0 13.333333 66.666667 253.333333 400 |
| 4 quadratics | 0 100 160 400 | degree 2, CVs 0 93.333333 106.666667 213.333333 400 |
| 5 cubics | 0 40 160 250 400 | degree 3, CVs 0 7.504946 14.17682 179.123711 229.328335 345.484744 400 |

Rule found (all six exactly, 4e-7 mm): the degree is the highest degree of the sliced curves; the curve passes
through the crossings at parameters 0, 1, 2, ... and among those curves has the least integral of
D2^2 + 60/11 D1^2 (D1, D2: first and second derivative in that parameter). Not natural end conditions (those gave
8.889 / 26.667 / 133.333 / 311.111 for the first cubic case). The 2026-11-11 screen reading (3 crossings) agrees
within its 3 px. Not tested: sliced curves of degree above 3, crossings not on a line (a curved section
geometry).

Option box restored to Trim afterwards; test objects deleted.

## Sort Sections

Two ordinary curves picked (curve#5 in the XY plane, the line curve#4): the tool ran without a
message and no layers appeared. The help says it sorts section lines into X_sections, Y_sections,
Z_sections, Other_sections; it probably needs section data from Alias' section tools. Surfcore sorts
any picked curve by the coordinate that is constant over its CVs (Other when none or two are).
