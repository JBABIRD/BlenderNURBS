# Evaluate > Highlights / Contour / Horizon (Alias 2027.1, 2026-12-21)

Recorded through the UI (tool started with `alias_api.execute("Highlights" / "Contour" / "Horizon")`, the surface picked over the
API while the tool waited, Go clicked, values typed into the tool's Control window) and the curves on surface read over the API.

Test surface sev_b: a biquadratic Bezier, x, y -50 .. 50 mm, z = 0.01 (x - 20)^2 + 0.005 (y + 10)^2 (exact), CVs z -33 .. 67 mm.

## Where the tools start
Light Origin (Highlights), Plane Origin (Contour) and View Point (Horizon) are put at the centre of the picked surfaces' **CV box** when
the surfaces are picked: (0, 0, 17) here (the surface's own box would give z 33.5). Alias' stored default (0, 0, 100 mm) is not used.
A paraboloid symmetric about z gave (0, 0, 0). Before anything is picked the Control window shows (0, 0, 0).

## Highlights (Width 0)
- The light is the **line through Light Origin along Light Direction**; a highlight curve is where the surface normal, as a line,
  meets it. Default direction (0, 0, 1): Alias' curve (2 pieces, degree 3, 7 and 22 spans) has every point's normal line within
  1.3e-6 mm of the z axis. Direction (1, 0, 1): 41 points of the fitted curve within 6e-3 mm of the line (0, 0, 17) + t (1, 0, 1).
- On a surface of revolution about the light (the paraboloid) every normal meets it: Alias builds nothing.
- Number of Lights 3 (Light Spacing appears in place of Light Width): the first light at Light Origin, the others **one side only**,
  Light Spacing apart along **-X of the least turn that takes Z onto Light Direction**: (1, 0, 1), spacing 100: offsets 0 / 99.98 /
  199.8 mm along (-0.7071, 0, 0.7071); (1, 1, 1), spacing 20: offsets 0 / 20.00 / 40.00 mm along (-0.78873, 0.21154, 0.57719)
  (least turn: (-0.78868, 0.21132, 0.57735); a frame with X kept near world X would give (-0.8165, 0.4082, 0.4082)).
- (1, 1, 1), spacing 20: three curves; their ends on the edges (u, v): (0.32383959, 0) .. (0.99739583, 0.99826764) [light 0],
  (0.24983441, 0) .. (0.45815162, 1) [light 1], (0.20908011, 1) .. (0.17733152, 0) [light 2]; each end's normal meets its light
  within 2e-6 mm. Alias' first curve ends inside the surface near the corner (0.26 mm from both edges); Surfcore's runs to the edge.
- Control window: Light Origin, Direction Type (Vector), Light Direction, Number of Lights, Light Width (one light) / Light
  Spacing (more), Vector/Plane/Point, Visual, Subdivisions 6, Display Tolerance 0.1 (greyed), Auto Update on, Create History on;
  buttons Reset, Update, Undo All, Next.

Not recorded: Light Width > 0 (where the two edge curves lie), Direction Type Rotation, Visual, Subdivisions, the Curvature tool.
Surfcore (v0.444.0) follows all of the above; smoke test "Surface Evaluate as Alias".

## Contour (2026-12-21, sev_c: the same surface; Alias' tool through the UI: the surface clicked in the view, Go)
Control window: Plane Origin (starts at the CV box centre, 0, 0, 17), Direction Type (Vector), Plane Normal (0, 0, 1),
Vector/Plane/Point, Auto Update on, Create History on; Reset, Update, Undo All, Next. No number of planes, no spacing.
A surface picked over the API is not taken by the tool: it has to be clicked in the view (a click toggles it), then Go.
Plane Origin (0, 0, 20): two curves on surface ("2 picked cos"), both **rational cubics, an exact conic** (the plane meets this
separable surface in an ellipse in uv): 7 CVs, 2 spans (listed knots 0, 4.1595 x 3, 11.1425), u v from (0.35358984, 0) to
(0.55857864, 1); 4 CVs, 1 span (11.1425, 13.2131), from (0.84142136, 1) to (1, 0.86904158); weights 0.96131, 0.87416, 0.98580.
On the plane within 1.1e-8 and 1.1e-6 mm. The knot values go on from one piece to the next (one ellipse cut by the edge).
Surfcore (v0.444.0): the same two pieces with the same ends (1e-8 in uv), within 2e-6 mm of the plane, but non-rational cubics
with many spans (23 and 10 knots). 
Bicubic, sev_e (2026-12-21): CVs x, y at -45, -15, 15, 45 mm, z = 20 + Z[i][j] mm with
Z = [[0, 8, 5, 12], [6, -4, 3, 9], [-3, 10, -6, 4], [7, 2, 11, -2]] (i along x = u, j along y = v).
- Plane Origin (0, 0, 20), normal (0, 0, 1): one curve (the corner (0, 0) only touches the plane, no curve there), a rational
  cubic with 1 span, listed knots 0, 1.14962, from (1, 0.94347819) to (0.8866673, 1), weights 1, 1.02008, 1.02008, 1; within
  4.8e-5 mm of the plane. Surfcore: the same curve and ends, the other way round (from (0.8866673, 1)), non-rational, 9 knots.
- Plane Normal (0, 0.5, 1) (typed into the field; Auto Update rebuilt the curve): one curve, rational cubic, 3 spans, every inner
  knot triple (Bezier pieces), listed knots 0, 4.54439 x 3, 6.81658 x 3, 9.08878: the stretch halved and its second half
  halved again, as Intersect (INTERSECT_2027.md); the knot range is about the length in cm (91.14 mm). From (0, 0.37798037) to
  (1, 0.38022865), weights 1 .. 1.0715. Off the plane up to 0.0029 mm (Intersect: up to 0.0044 mm). Surfcore: the same ends
  and length (91.1413 mm), non-rational, 9 spans, 4e-7 mm off the plane, 7.5e-5 mm off the surface.
So Contour builds its curves as Intersect does (rational Bezier pieces where the section is no conic, halved by a tolerance not
yet known; one exact conic on the biquadratic). Surfcore's curves lie on the same section with the same ends; their
parametrisation (spans, rational weights) differs, as for Intersect. Raw data: data/contour_2027.json.

## Horizon (2026-12-21, sev_e, the bicubic above)
Horizon Control: Horizon Type (Perspective), View Point, Point, Auto Update, Create History; Reset, Update, Undo All, Next.
The View Point field showed (0, 0, 17) when the tool started: the value left from the Contour on sev_c (that surface's CV box
centre), not sev_e's (0, 0, 23); the fields seem to keep the last value. Picked by a click on the surface in the view, Go, then
View Point typed as (0, -200, 100) (Auto Update rebuilt it).
One curve on surface: rational cubic, 1 span, listed knots 0, 0.92679 (about its length in cm: 9.27 mm), from (1, 0.92074747)
to (0.93690994, 1), weights 1, 1.00339, 1.00339, 1; the view ray lies in the tangent plane within 7e-7 degrees along it.
Surfcore (v0.445.0): one curve, the same ends (other way round: from (0.93690994, 1)), non-rational, 1 span, 9.2735 mm long.
Direction: Alias' and Surfcore's curves run the same way on the biquadratic and on the tilted bicubic contour, the other way
round on the level bicubic contour and this horizon; no rule seen (Alias started once at the u = 1 edge, once at v = 1).

## Curvature (2026-12-21, sev_e)
The tool ("crvatr") has no control window: pick, Go; options from its option box (defaults mo_surface_cos_eval_curvType 1,
mo_surface_cos_eval_curvValue 0: Gaussian, value 0, the parabolic lines). Three curves on surface, non-rational cubics:
- a loop from the u = 0 edge back to it: 7 CVs, 4 uniform spans (listed knots 0, 0.4222 .. 1.6888), ends (0, 0.55008985) and
  (0, 0.57846514); exact: (0, 0.54943736), (0, 0.57880355). Up to 0.057 in uv (about 5 mm) off the exact K = 0 line.
- from (0.27024707, 0) to (0.3839086, 0) (exact 0.27022254, 0.3839089) and from (1, 0.35156508) to (1, 0.24515745) (exact
  0.35156547, 0.24512712): 13 CVs, 4 Bezier pieces each (triple knots); the joints lie where the line crosses a 1/32 grid
  line in u or v (u 0.34375, 0.9375, v 0.09375, 0.0625, 0.28125 ...), on the exact line within 6e-6; between them up to 0.002
  and 0.005 in uv off. The knot values run on from one curve to the next (1.6888 ends the loop, starts the second).
So Alias finds the line on a 32 x 32 grid of the surface and joins the crossings roughly. Surfcore (v0.445.0): the same three
curves with the same topology, ends on the exact line (1e-8 in uv), on it all along (160, 28 and 18 spans); kept so, as more
exact than Alias. Raw data: data/contour_2027.json ("curvature_gauss_0").

## Highlights Light Width (2026-12-21, sev_e)
Highlights Control (2027.1): Light Origin, Direction Type, Light Direction, Number of Lights, then Light Spacing, or **Light
Width when Number of Lights is 1** (as Surfcore), Vector/Plane/Point, Visual, Subdivisions (6), Display Tolerance (0.1, grey
while Visual is off), Auto Update, Create History. With a width the light is drawn as a cylinder of that diameter around its line.
Light Origin (0, 0, 17) (the value left from before), Light Direction (1, 1, 1), 1 light:
- Width 0: one curve, 11 CVs, uniform knots, from (0.0220587, 0) to (1, 0.87450394). Surfcore: the same ends (1e-8).
- Width 10: two curves, (1, 0.93359375) -> (0, 0.03125052) (13 CVs) and (0.0859375, 0) -> (1, 0.81640625) (8 CVs); the knot
  values run on from one to the other. Their normals' lines pass the light's line at +4.12 .. +5.24 and -5.04 .. -4.26 mm
  (mean +-4.7): the edges of the cylinder, half the width each side, as Surfcore defines it; Alias' lines are rough (the ends
  on a 1/256 grid in u or v, up to 0.8 mm off; the width-0 line up to 0.09 mm). Surfcore: (0, 0.03435004) -> (1, 0.93393397)
  and (0.08654151, 0) -> (1, 0.81605771), exact; the first runs the other way round.

## Horizon Orthogonal (2026-12-21, sev_e)
Horizon Type Orthogonal shows Direction Type (Vector) and View Direction (starts (0, 0, 1)), Vector. Seen along (0, 0, 1) this
surface has no horizon. View Direction (0, 1, 0) (typed): two curves on surface, rational cubics of Bezier pieces (triple
knots), 21 spans from (0.740803, 1) to (1, 0.5) and 3 spans from (1, 0.27777778) to (0.87456684, 0); the knot values run on
from one to the next (9.9158). Exact (z_v = 0 on the edges): (0.740803, 1), (1, 0.5) (a double root there), (1, 0.27777778),
(0.87456684, 0). Surfcore (v0.445.0): the same two curves with the same ends (1e-8); the second runs the other way round.

## Run direction (2026-12-21)
Tested on the 13 Alias curves of sev_e: on which side of the run the condition grows (Surfcore's conditions: (P - O) . n, N . d,
N . (P - V), the highlight's signed distance less the offset, K - value; N = S_u x S_v). Left in 10, right in 3 (Perspective
Horizon, one of the two Light Width curves, one Gaussian curve); with N . (V - P) for Perspective it would be 11 of 13. No rule
found that fits all; Surfcore's direction (the same as Alias' in 8 of 13) left as it is.

## Curvature's window and types (2026-12-22)
Curvature Control (as the tool runs): Curvature Type Principal max / Principal min / Gaussian (default) / Mean, Curvature Value 0, Subdivisions 6, Auto
Update and Create History on, Reset, Update, Undo All, Next. Bicubic dome, CVs x, y -60 / -20 / 20 / 60 mm, z 0 / 20 / 20 / 0, 20 / 50 / 50 / 20 and
back, its normal up (all curvatures negative, 1/mm: mean -0.0115 .. -0.0065, Gaussian 0.0000135 .. 0.000131, principal -0.0119 .. -0.0011):
- **The value is per cm (Gaussian per cm2), also with mm as the unit**: Mean -0.009 draws nothing, -0.09 one ring; +0.09 nothing.
- **Principal max is the one larger in size**: max -0.04 nothing, min -0.04 four curves at the corners; max -0.1 four curves, min -0.1 one ring.
- Gaussian 0.005: one ring.
Surfcore: the same sign, order by size and numbers of curves; its value is in 1/mm (Alias' number / 10, Gaussian / 100), as its curvature shade.
