# Contact Analysis (Alias 2027.1, Evaluate > Contact Analysis [ContactAnalysis]), 2026-12-22

## The rules (found 2026-12-24; `contact_analysis_2027.json`, smoke check "Contact Analysis as Alias")

- **Fit**: a sphere of Sphere Radius rests on the point (centre one radius along the normal); blue-gray when another part is nearer to its centre than the radius.
  The same as Surfcore.
- **Alias looks only at the vertices of its display triangulation** and blends the colours between them (blue-gray or red reaches 2/3 of the way to a green vertex).
  A flat floor has four vertices whatever its spans, so all of the cases below follow from its corners: a ceiling near a corner turns the floor blue-gray
  as far as 2/3 of its width (the "boundary x = 2200"), a plate over the middle does nothing (even 300 x 300 mm). On a mesh floor with points 5 mm apart six
  plates at 60 to 210 mm: 98.5 % of the picture within 5 mm of the resting sphere's border, the rest spikes of blue-gray outside it.
- **Radius**: red where the smaller principal radius is at most Radius (caps z = -(x^2/ra + y^2/rb)/2: the red disc ends at 24 mm where that radius reaches the value). A 61 mm cap still
  showed a speck of red with Radius 60, 61.5 none. **Cylinders are never red** (r 5 to 80 with Radius 60), nor caps whose rise along the second direction is below 0.01 mm
  (12 of 12 cases): the triangulation has no point inside them. A blind spot of Alias; Surfcore measures there and shows them red.
- **Triangulation Angle Tolerance** is in **radians**: 0.0035 = 0.2 degrees (bends of 0.1 and 0.19 degrees green, 0.21 and 0.3 red), outwards and inwards. Two borders are
  close up to about 0.01 mm (0.008 red, 0.012 green).
- Inward bends of 0.5 to 0.9 degrees: red (the sphere fits, overlap up to 0.012 mm); 1.5 to 10 degrees: patches of red, green and blue-gray without a rule; 60: blue-gray.

Surfcore since then: angle default 0.2 degrees (was 0), an overlap up to 0.01 mm fits; every display point is measured, not only Alias' few.
Not recorded: Alias' colours of trimmed surfaces.

## Radius on meshes (2026-12-25; `contact_mesh_radius_2027.json`, smoke check "Contact Analysis mesh radius"): solved

Four runs on two bumpy meshes seen from above (441 points in a regular net with Radius 45, 60, 85; 289 points, irregular triangles, Radius 60), every point red or not:

- **An inner point** is red where its larger principal curvature k reaches 1 / Radius: k = H + sqrt(max(H^2 - K, 0)), H = |sum of cot weights x sides| / (4 A), K = (2 pi - angles) / A,
  A the **mixed Voronoi area** (Meyer, Desbrun, Schroeder, Barr 2002). Not signed: hills and hollows alike.
- **A border point** takes the mean k of its inner neighbours; a corner without one is never red.
- 1589 of 1589 readable points, the constant exactly 1. Tried and wrong: a third of the triangles as the area (35 of 1308 inner points wrong), the area by Voronoi alone (12), bends over the sides, normals' change, border points
  by the largest, nearest or median neighbour.
- So a mesh of a cylinder is red (r 40 with Radius 60), and a sharp bend is red along it: 5 and 30 degrees over triangles of 2.5 mm; how sharp counts by the triangles' size.
- **All red is no result**: a mesh that has not been analysed yet is shown red while the tool is open.
- The first Go on objects that already carry colours asks "Existing contact analysis results on the selected nodes will be deleted. Proceed?".

Surfcore measures the same (meshcore.curvature; 980 000 triangles in 0.8 s), on the mesh as shown with its modifiers.

## First recordings (2026-12-22), explained by the above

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

Next to record: a trimmed floor and a trimmed ceiling (does the part cut away still block, are the trim's border points looked at).
