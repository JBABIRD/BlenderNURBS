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
