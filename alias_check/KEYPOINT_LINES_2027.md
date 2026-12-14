# Keypoint line and arc tools in Alias 2027.1 (recorded 2026-12-07; UI run, results read over the Alias MCP)

Keypoint Curve Toolbox (Curves > Keypoint Curve Toolbox): circ, ellips, rect, arc3pt, line, ltan, arc, break,
drag. Holding an icon shows its flyout, which stays open after the release:
- line: ang (Line at Angle), para (Parallel Line), poly (Polyline), line (Line);
- ltan: lnperp (Line Perpendicular, has an option box), lntanf (Line Tangent From/to Curve), lntan (Line Tangent to Curve).

## Line at Angle (prompt `ang`)

Line Angle Options: Degree 1 (nothing else).
1. "Select curve to make line at angle to." A click on a curve: the line starts at the curve point nearest the click.
2. "Use mouse to specify end point OR enter relative angle:". The typed angle is measured from the curve's tangent
   there, counter-clockwise seen from above (Top-like view, +z towards the viewer). With nothing typed the angle
   is 0 (the line runs along the tangent; a dashed tangent line is shown); the angle is not kept for the next
   line. A click then sets the end on that direction (as a projection of the click, within the reading
   accuracy of 0.5 mm in the first test; 4 mm short in the second, not explained).
3. The result is a line of degree 1, 1 span (named `line`), and the tool returns to step 1.

Reference curve `la_ref`: cubic Bezier (100,20) (200,20) (300,60) (400,40) (mm, z = 0).
- Pick near t = 0.5, angle 45 typed, end click at about (609.3, 407.1): line (250.17082, 37.52561) -
  (553.46019, 447.76243). Direction 53.52 deg = 45 + the tangent's 8.53 deg.
- Pick near t = 0.8, nothing typed, end click at about (637.8, 441.3): line (340.2087, 45.5999) -
  (633.9641, 45.5999) (the tangent there is horizontal).

## Line Tangent to Curve (lntan), Line Tangent From/to Curve (lntanf)

lntan: "Use mouse or enter line start point (x, y, z):", then "Select curve to make line tangent to.". A free
cubic curve is refused: "Selected curve was not valid." lntanf ("Select curve to make line tangent from.")
ignored clicks and drags on free cubic curves. Both accept only keypoint curves (arcs, circles); not tested on
those. Surfcore accepts any curve (the tangent from a point to an arc is unique geometry, so not measured).

## Arc (three Point) (arc3pt) and Concentric arc (arc con)

The arc3pt flyout holds arc con / arc tan / arc2pt / arc3pt. Arc (3 Point) Options and Concentric Arc Options:
Degree 6, Spans 1 (default). arc3pt prompts "Use mouse or enter arc first point (x, y, z):", then the point
the arc passes through, then the end. Results are non-rational, degree 6, 1 span (CVs, mm, z = 0):

| typed points | CVs |
|---|---|
| (100,0) (92.387953,38.268343) (70.710678,70.710678) (45 deg) | (100,0) (100,13.118153) (97.934969,26.20234) (93.824956,38.863569) (87.778332,50.722628) (79.986613,61.434743) (70.710678,70.710678) |
| (400,0) (370.710678,70.710678) (300,100) (90 deg) | (400,0) (400,26.410771) (391.62966,52.539669) (375.223942,75.223942) (352.539669,91.62966) (326.410771,100) (300,100) |
| (100,0) (200,100) (270.710678,70.710678) (135 deg, clockwise) | (100,0) (100,41.245195) (120.413557,79.862516) (156.378316,105.312061) (199.804786,112.74744) (241.545921,99.875435) (270.710678,70.710678) |
| (700,0) (600,100) (500,0) (180 deg) | (700,0) (700,54.239139) (664.696342,106.06726) (600,128.355779) (535.303658,106.06726) (500,54.239139) (500,0) |
| (1000,0) (829.289322,70.710678) (900,-100) (270 deg) | (1000,0) (1000,86.153818) (910.881927,160.807196) (777.014459,122.985541) (739.192804,-10.881927) (813.846182,-100) (900,-100) |

The arcs are symmetric, have curvature 1/r at the ends, and lie on the circle within 4.5e-7 mm (45, 90 deg),
6.7e-5 (135), 8.2e-5 (180), 0.016 mm (270). End handle / r: 0.13118, 0.26411, 0.41245, 0.54239, 0.86154
(arc length / 6 would be 0.1309, 0.2618, 0.3927, 0.5236, 0.7854). The angle runs nearly uniformly in t, with a
bulge that does not grow smoothly with the sweep (135 deg more than 180 deg): probably pieces refitted to one
span. Not explained: uniform-angle interpolation / least squares, the rational arc times a quartic for 1/w,
symmetric G2 fits exact in radius at chosen parameters. Surfcore's degree-6 arc is the same circle (1e-4 mm)
with CVs up to about 1.2 mm (135 deg) from Alias'.

Offline study of the seven degree-6 arcs (2026-12-08, no rule found): the concentric arcs have radius 140 (not 100) and
sweeps 134.1955 / 224.7564 deg. The end curvature is NOT exactly 1/r for large sweeps (the third CV is off the exact
G2 position by 3e-7 mm at 45 deg, 4e-4 at 135, -1e-3 at 180, -0.014 at 225, -0.048 at 270), so Alias fits these arcs.
The middle point lies on the circle; the angle runs as phi (t + c t (1 - t)(1 - 2t)) with c about phi^2 / 288 at 45,
90, 180, 225 (and roughly 270), but about 2.5 times that at 135 deg (also 134.2): a different solution branch (one
complex root of the curve in the other half-plane), not a smooth function of the sweep. Ruled out: every fit on
uniform-angle parameters (Line-arc's quintic pieces or rational quadratics refitted, degree reduction, least squares
with exact G2 ends), foot-point / radial parameter correction, radial Gauss-Newton, high-contact error polynomials,
mixed radial / parametric weights, other arc parameterisations. Data that would settle it: arcs every 15 deg from 15
to 345 (plus 120 / 150 / 160 around the 135 jump), and the same arcs with Spans 2.

Second study on arc6_2027.json (29 one-span arcs 15..345 deg, r 100, and 2 spans at 45/90/135/180/270; helper
agent, 2026-12-09; no exact rule). With h the end arm and H = 6h / (r sweep) - 1, H / sweep^2 falls into three
families picked erratically by the sweep: A (H about 1.03 sweep^2 / 288: 15, 30, 60, 75, 120, 125, 155, 210..240),
B (about 2.6 times that: 105, 130..150, 160, 165, 195), C (255 and up: near the radial optimum but up to 0.028 mm
inside the circle). Family A at small sweeps: h = r sweep / (6 (1 - sweep^2 / 280.74)) fits 15..120 deg to the data's
rounding; given h, the inner CVs by least squares of the radial error are within 7e-6 mm at 60, 2e-5 at 75, 1e-4 at
120 deg. 45 and 90 deg (recorded 2026-12-08) lie 5e-5 off that formula. Ruled out: geometric optima (L2 / minimax
radial, orthogonal fits, G2-constrained fits, interpolation: H ratio 1.18..1.31), uniform-angle / rational / chord
parameterisations, parameter corrections, energy minima (|C^(k)|^2, k 1..6), closed forms. The approximate model
(scratchpad, not built): 7e-7 mm at 15 / 30 deg, 1e-4 at 120, 0.02 at 155, 0.2..0.6 at 210..240, 0.6..5.4 mm for
families B and C. Data that might help: one sweep at several positions and radii, 1-deg steps 100..110.

Spans 2 (arc6_2027.json, 2026-12-12 study): Alias' 2-span arcs are ONE degree-6 B-spline (8 CVs, simple interior
knot, knots in radians), symmetric, near-uniform in angle (angle - u up to 0.01 rad at 180 deg). A symmetric fit of
the radial distance (ends and end tangents exact) comes within 0.03 / 0.15 / 0.05 / 0.34 / 2.5 mm of Alias' CVs at
45 / 90 / 135 / 180 / 270 deg; adding any weight on angle - u makes it worse (0.2 .. 8 mm); plain least squares at
uniform angles 0.03 .. 9.4 mm. Built that way in Surfcore v0.288.0 (Alias' exact rule still not known).

Concentric arc: needs an orthographic window ("You cannot use the PERSP window.", tested in a Top window made
over the API, deleted afterwards). Prompts: "Select arc to make arc concentric to." (a curve that is not an
arc: "No arc was picked."), "Use mouse or enter start point of concentric arc (x, y, z): (ABS):", "Use mouse or
enter end point of concentric arc (x, y, z):". The start point sets the radius and the start, the end point
(clicked) the end angle; the new arc turns the same way as the picked one, even the long way round. A typed end
point gave an end near 28 deg whatever was typed (not understood); clicked ends work. Arc centre (-1500,-800),
r 100, from 180 deg clockwise to 45 deg; start (-1640,-800):
- end clicked at 45 deg: (-1640,-800) (-1640,-742.627332) (-1611.78687,-688.872994) (-1562.011573,-653.214057)
  (-1501.746549,-642.385073) (-1443.538936,-659.629878) (-1402.404734,-699.624884);
- end clicked at -45 deg (the arc goes over the top, 225 deg): (-1640,-800) (-1640,-703.4111) (-1560.0199,-613.4729)
  (-1421.0856,-608.3323) (-1326.0469,-709.8054) (-1332.5774,-829.9847) (-1400.585,-898.5731).
Degree 6, 1 span (the option box).

## Line-arc (arc, the toolbox icon after lntan)

No option box (a double-click starts the tool). Prompts: "Use mouse or enter linearc start point (x, y, z):",
then "Use mouse or enter end of line (x, y, z) (ABS):" and "... end of arc (x, y, z) (ABS):" in turn. Each arc is
tangent to the segment before it; a line runs straight to its point (no tangency: a kink if the point is off the
tangent). The whole path is ONE curve `linearc`, rebuilt at every point: degree 5, non-rational; a line has
parameter width 1 with its 6 CVs evenly spaced; an arc has width = its angle in radians, made of 8 equal pieces
(knot multiplicity 3, C2); multiplicity 5 between segments. 8 pieces whatever the angle (45, 90, 180 deg seen).
Alias' arc pieces lie within 2e-4 mm of the circle and of quintic Hermite pieces (position, first and second
derivative of the circle in the angle), not exactly on them.

Typed points (mm): (0,0) (100,0) (150,50) (150,150) (100,200) (0,250) (-44.72136,160.55728) (44.72136,115.83592)
(82.892786,113.122993): line, 90 deg arc, line, 90 deg arc, line (not tangent), 180 deg arc, line, 45 deg arc;
125 CVs. Full CVs and knots: alias_check/LINEARC_2027.json.

Test objects deleted, camera restored, Top window deleted, toolbox closed, Pick > Object active.

## Drag Keypoints (drag) (recorded 2026-12-14, Alias 2027.1)

Prompt "Use mouse to select and drag a keypoint or enter position (x, y, z) (REL):"; after a click on a keypoint
it reads "... (ABS):" and a typed position moves that keypoint there. The keypoint stays picked: the next typed
position moves it again (no new click needed). The curve is rebuilt from its keypoints with the tool's options.

Arc (three Point) (0,-400) (40,-370) (80,-400) mm, the middle keypoint typed to (40,-360), then (40,-350)
(Construction Options > Rational Flags > Curves & Surfaces OFF, Alias' default):

| keypoints | knots | CVs (mm) |
|---|---|---|
| (0,-400) (40,-370) (80,-400), 147.4 deg | 0 x7, 2.574 x7 | (0,-400) (5.1248,-382.4291) (19.3612,-368.0759) (40,-362.4287) ... symmetric |
| (0,-400) (40,-360) (80,-400), 180 deg | 0 x7, 3.1416 x7 | (0,-400) (0,-378.3043) (14.1215,-357.5731) (40,-348.6577) ... |
| (0,-400) (40,-350) (80,-400), 205.4 deg | 0 x7, 3.5842 x7 | (0,-400) (-5.6271,-374.9907) (7.8384,-347.2123) (40,-334.187) ... |

Degree 6, 1 span, non-rational, the ends kept; the knots run over the sweep in RADIANS also with one span.
Surfcore (v0.324.0): the same keypoints and knots; inner CVs within 0.16 mm (180 deg) and 0.31 mm (205 deg), the
known gap of the degree-6 circle fit (section above).

With Rational Flags > Curves & Surfaces ON (the user's preset "User Defined#2" on 2026-12-14) Arc (three Point)
makes RATIONAL arcs instead: degree 6, 2 spans for 147 and 180 deg, 3 spans for 205 deg, interior knots of
multiplicity 6 (Bezier pieces), weights 1 / 0.933 / 0.893 / 0.88 ... (13 CVs for 2 spans), and its option box shows
only Degree (no Spans). The flag was switched off for the table above and back on afterwards.
