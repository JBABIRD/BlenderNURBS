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

## Trim, Segment, Insert Edit Points, Insert Points, Parameter (Alias 2027.1, 2026-12-07, read over the Alias MCP)

Top view, cs_A degree 3, knots 0 1 2 3, CVs (0,0) (30,40) (60,-20) (90,30) (120,0) (150,10) mm; lines cs_L x = 75 and
cs_M x = 40 (y -50 .. 60). Flow for every mode: the option box, Go, click the curve(s) ("Select/drag select curve(s) to
section (Trim)."), the Go button (bottom right), then "Select geometry to section (Trim) with." and the line.
- Trim, picked left of x = 75: cs_A in place, knots [0, 1, 1.5], CVs (0,0) (30,40) (52.5,-5) (69.375,2.5) (75,5.9375)
  (a plain split; the crossing is at u = 1.5).
- Trim, picked right of x = 40: cs_A in place, knots [0, 0.4100548, 1.4100548, 2.4100548] (the original spacing,
  shifted to start at 0), CVs (40,16.869369) (46.828268,12.724113) (65.899452,-10.16758) (90,30) (120,0) (150,10).
- Segment at x = 40: the first piece stays cs_A (knots [0, 0.5899452], CVs (0,0) (17.698356,23.597808)
  (30.176182,22.833142) (40,16.869369)); the other piece is a new curve "CrvSection" (capital C; Slice's curve is
  "crvSection"), knots shifted to start at 0 as above, CVs as the right piece above.
- Slice > Insert Edit Points at x = 40: cs_A keeps its knots plus 0.5899452 (knots [0, 0.5899452, 1, 2, 3]), CVs
  (0,0) (17.698356,23.597808) (38.849178,22.301644) (65.899452,-10.16758) (90,30) (120,0) (150,10).
- Slice > Insert Points at x = 40: cs_A unchanged; a curve point (AlCurvePoint, a construction entity on the
  curve, drawn with N1 / N2 / du labels) at the crossing. Not a DAG node.
- Parameter (Segment): the curve is cut at once after the first Go + pick, at the middle of its parameter range
  (u = 1.5 of 0..3; the curve is not symmetric, so not the arc-length middle): cs_A (0,0) (30,40) (52.5,-5)
  (69.375,2.5) (75,5.9375), CrvSection (75,5.9375) (80.625,9.375) (97.5,22.5) (120,0) (150,10), knots [0, 0.5, 1.5].
  The option box has no value field and no handle to drag was found (a drag over the curve only toggled picks).
- Distance (Segment), after an Alias restart (Alias crashed at 23:35 while the user worked in it; the stage was
  reopened from its emergency save): the same as Parameter: the first Go + pick cut cs_A at once at u = 1.5 (x = 75,
  not the arc-length middle at x = 70.24), and two cross markers appeared at the pieces' parameter middles
  (x 47.46 and 102.54; their arc-length middles would be 36.64 and 111.50). The markers can be dragged along the
  curve (the prompt shows "Point Position: 115.1948, 8.5135, 0.0000"); the next Go cut the pieces at the markers
  (and new markers appeared at the new pieces' middles). Read from screenshots only: the Alias MCP was not connected,
  so these pieces stayed in the reopened stage (cs_A cut into several pieces).
- Parameter shows the same markers (the cross markers seen after its first cut): dragging them was not tried
  there, a drag on the cut point itself only toggled picks.

Surfcore (v0.169.0): the same CVs (smoke test); Segment names the new pieces CrvSection; Parameter is a fraction of
the parameter range, default 0.5 (the middle, as Alias); Distance 0 (the new default) cuts at the parameter middle as
Alias, a length cuts at that arc length from the start (in place of dragging Alias' marker); Insert Points makes points that keep the curve and its
parameter and follow the curve when it moves or changes. Surfcore's split pieces keep the knot ratios but not Alias'
absolute knot values (Alias: the original spacing shifted to 0).

## Surfaces as section geometry (Alias 2027.1, 2026-12-12, Top window made over the API)

Test objects built over the API (mm): csS_A degree 3, knots 0 1 2 3, CVs (0,0,0) (30,40,10) (60,-20,20) (90,30,30)
(120,0,10) (150,10,0) (a space curve); csS_P1 a bilinear plane x = 75 + 0.5 z, corners (65,-50,-20) (65,60,-20)
(105,-50,60) (105,60,60) (in Top it covers x 65 .. 105); csS_P2 a vertical plane x = 40, y -50 .. 60, z 100 .. 200
(above the curve: crossed only as seen from Top). The curve pierces P1 in 3D at u = 1.8546 (87.191, 12.920, 24.382).

Trim (default options), Top window: palette Curve Section, click csS_A at u = 0.3, Go, then P1 clicked ON ITS EDGE
x = 105 (the z = 60 edge, at y -28.8): csS_A kept 0 .. u = 2.3052228 (knots [0 0 0 1 2 2.3052228 x3], end CV
(105, 11.6657, 18.6075)): cut where the curve crosses x = 105 as seen from Top, NOT at the 3D intersection (u 1.8546),
and not at the other edge x = 65.

Continued the same day (same tool, still waiting for the section geometry):
- P1 clicked on its x = 65 edge (z = -20): csS_A cut again, now at u = 1.2074144 (end CV (65, 1.847, 21.5997)):
  where the curve crosses x = 65 as seen from Top.
- P2 (above the curve, no contact in 3D) clicked: Alias opened a chooser "csS_P2.U=1 / csS_P2.U=0" (the surface's
  edge isoparms under the click); U=0 chosen: cut at u = 0.5899452 (40, 16.8694, 13.3333), the crossing as seen.
- csS_P3 (rebuilt curve; a plane z = -30, x 100 .. 140, y -40 .. 40, degree 1 with an interior isoparm at x = 120):
  clicked on the interior isoparm: cut at u = 2.5933110 (120, 7.4574, 11.7522), although the curve crosses the
  x = 100 edge first.
- Perspective window (AlWindow Perspective made over the API, rebuilt curve, P1 clicked on its edge): cut at
  u = 1.8546140 (87.1912, 12.9196, 24.3824) = the 3D intersection with the surface (computed 1.8546140216).

Rule: in an orthographic window the picked surface stands for the isoparm (or edge) under the click (Alias' pick
returns `surface.U=..` / `.V=..` isoparms, a chooser when several are under the cursor), and the curve is cut
where it crosses that isoparm as seen in the view; in a perspective window the curve is cut at its 3D
intersections with the surface. Test objects deleted; the Top#2 and Persp#2 windows made for the test were left
open (no API to find windows again).

## Sort Sections

Two ordinary curves picked (curve#5 in the XY plane, the line curve#4): the tool ran without a
message and no layers appeared. The help says it sorts section lines into X_sections, Y_sections,
Z_sections, Other_sections; it probably needs section data from Alias' section tools. Surfcore sorts
any picked curve by the coordinate that is constant over its CVs (Other when none or two are).
