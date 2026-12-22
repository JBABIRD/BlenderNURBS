# Contact Analysis (Alias 2027.1, Evaluate > Contact Analysis [ContactAnalysis]), 2026-12-22

Recorded in the Learning Edition through the UI (screenshots); geometry made over the API, picked over the API, then Go.

Control window "Contact Analysis Control": Sphere Radius 100.0000, Radius 1.0000, Triangulation Angle Tolerance **0.0035**
(Surfcore: 0, taken from the prefs mo_contact_*; the window shows 0.0035). A Go button at the bottom right of the view runs it on
the picked surfaces (it needed a second click: the first one only activated it). Colours: bright green (fits), light blue-gray
(cannot fit); the shade stays on the surfaces; Shader Settings shows "Surface Evaluation: Draft Angle" in the Control Panel after a run.

Case of Surfcore's smoke check, moved by 2000 mm along x: floor 300 x 300 mm (x 2000 .. 2300, z 0, normal +z), ceiling 100 x 300
mm (x 2000 .. 2100, normal +z) at height h, sphere 100 mm. Positions read against curves drawn on the floor at known x.
- h 150, floor one span (bilinear): floor blue-gray from the ceiling's edge to x = 2200 (the boundary on the line x = 2200 within
  about 1 mm), green beyond; the ceiling green. Surfcore (sphere resting on the point, centre 100 mm above it, nothing nearer
  than 100 mm): boundary x = 2186.60.
- h 150, floor 30 spans along x (10 mm): the same boundary x = 2200: not the triangulation.
- h 190: boundary still x = 2200 (resting sphere: 2143.6).
- h 210: everything green (resting sphere: also green beyond the ceiling).
- h 300: everything seen green.
So far as if the ceiling blocked a point when it lies inside the cylinder of radius R and height 2R above the point. But:
- a 5 x 5 mm patch at h 150 over a 30 x 30 span floor: everything green, also right under the patch;
- a 5 mm wide strip at h 150 across the whole floor (x 2147.5 .. 2152.5): everything green.
So small or thin parts do not block at all; neither a solid cylinder nor rays along the normal from a ring of radius R explain
both. Alias' rule is open (perhaps the obstacle's size against the sphere, or its own triangulation's vertices / triangles in some
test). Not recorded: Radius (red), the angle tolerance, meshes, other normals.
