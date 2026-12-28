# Mesh tools (Alias Learning Edition 2027.1, measured 2026-12-16)

Test mesh: 9 x 7 vertices about 10 mm apart on a bumpy height field, 90 triangles, an L-shaped hole of three cells
(8 border edges). Mesh, results and triangles: `mesh_tools_2027.json` (mm). Smoke test "Mesh tools as Alias".

## Option defaults
The length prefs (`mo_mesh_*`, `mo_meshOffset_distance` ...) are in **cm**; the windows show mm. Surfcore had taken them
as mm, ten times too small, until v0.417.0.

| tool | Alias' window |
|---|---|
| NURBS to Mesh | Accurate, Tolerance 1, Limit edge length on, Max edge length 50, Tessellate shells on, Merge Type Modeling |
| Cloud to Mesh | Vertex Tolerance 0, Grouping Tolerance 2, Unify Normals on, Limit edge length off (5), Max hole edges 30 |
| Displacement Map to Mesh | Mesh Tolerance (cm) 0.05, Displacement Detail 40 |
| Mesh Smooth | Preserve Features on, Radius 5, Fix Boundaries on, Iterations 4, Restrict off, Selection Normal Angle 3 |
| Mesh Reduce | Mode Chordal deviation, Max Deviation 0.05 |
| Mesh Hole Fill | Quality Faired (or Taut), Maximum Hole Size 150 |
| Mesh Collar | Width 25, Spans Per Segment 1, Periodic off, Create History and Auto Update on |
| Mesh Offset | Distance 10, Output Solid (or Offset) |
| Mesh Stitch | Tolerance 0.5 |
| Mesh Patch | Max edge length 10, Stitch tolerance 0.5 |
| Mesh Edge Reconstruct | Surface edge distance 10, Sampling factor 0.5, Create Fillet off |
| Extract Theoretical Intersection | Tangent line distance 20, Sampling factor 0.1, the three outputs on |

## Mesh Offset
A new mesh `MeshOffset`, the picked one stays. The vertices move along their normals to the side the triangles face
**away** from (against the right-hand rule). The vertex normal is the sum over the edges between two triangles of the
angle between their normals x (normal + normal): all 63 vertices within 0.0001 mm. Solid: the mesh, its offset turned
round, two triangles per border edge: 126 vertices, 252 triangles.

## Mesh Smooth
In place. Each iteration moves all vertices at once:
- Preserve Features off: every vertex to the mean of its neighbours (border vertices too with Fix Boundaries off).
- On: along the mean of its triangles' normals (equal weights), by the mean height h of the other vertices within the
  Radius r, weighted exp(-d^2 / 2r^2) exp(-h^2 / 2s^2), s the standard deviation of those heights. With no vertex within
  the Radius nothing moves (the default 5 mm on 10 mm edges).
Surfcore's results are within 0.0001 mm of Alias' in every case. Restrict (the smoothing stops when a vertex has moved by
Maximum Permitted) and regions are built from the help page, not compared. The deviation map (2026-12-17) is
Evaluate > Deviation Map's with Auto Ramp: the smoothed mesh measured to the mesh before; its colours in Mesh Smooth not compared.

## Mesh Boundaries
Pick a mesh, then a boundary and Extract, or Extract All: curves `boundary`, degree 1 through the border's vertices in the
triangles' direction, closed by the first vertex again, knots 0, 1, 2 ... Surfcore extracts all.

## Mesh Hole Fill
Alias fills the hole clicked; Fill All was not tried. Taut: 6 triangles between the border's vertices, the same six in
Surfcore. Faired: 4 new vertices, 14 triangles. Surfcore also makes 4 and 14 (vertices 1 / sqrt 2 of the mean border edge
apart on a patch following the mesh round the hole); Alias' four lie within 0.1 mm of it. The patch is a harmonic
surface over the border; a thin plate (tangent to the mesh round the hole) was 0.77 mm off Alias' vertices, so it is used
by Mesh Patch only, where it follows a sphere, a cylinder and a cubic 5 to 20 times more closely than the harmonic one.

## Mesh Intersect
"Select meshes or surfaces to intersect.", Go after each of the two sets. Two meshes: the same curve twice, `meshCrv`, once
per mesh, each in a group `isect`: degree 1, knots 0, 1, 2 ..., a CV at every triangle edge of either mesh it crosses; a closed
loop repeats its first CV. An open one had its last point twice (not copied). All 17 points of an open and 22 of a
closed crossing agree with Surfcore's within 0.005 mm. A mesh and a surface: a polyline on the mesh and a degree 3
curve on surface; the ends agree within 0.05 mm, the polyline's points follow each program's own tessellation. A mesh and
a surface together in one set: only the mesh was intersected. Not built: history.

## NURBS to Mesh
A single degree 3 patch, 150 x 90 mm (z of its CVs, rows along u: 0 12 12 0 / 6 30 24 4 / -4 10 16 8 / 0 2 0 6), Tolerance 1, Max
edge length 50: `fromNurbs`, 58 vertices, 88 triangles; the surface stays. The vertices are corners of cells of the parameter
rectangle halved again and again. The rule is in NURBS_TO_MESH_2027.md. Several
surfaces give a mesh each, also when they share an edge (their vertices along it differ). Not compared: trimmed surfaces,
stitched shells, the other options.

## Mesh Stitch
Pick a mesh, its boundaries, Stitch. Vertices within the Tolerance of an earlier boundary's vertex move onto it and become
one (three plates with gaps of 0.3 and 0.8 mm: 33 -> 30 vertices, the second gap stays). Staggered by 3 mm: vertices are put
into the border edges opposite, the later part moves onto the first (24 vertices, 28 triangles; in Surfcore too). One vertex
Alias put at the middle of the edge (y 15), Surfcore at its foot (y 13), both on the straight border.

## Mesh Repair
Step by step with Repair, or Repair All: (1) degenerate and duplicate triangles deleted, (2) at an edge with three triangles
the fin deleted with its vertex, (3) a vertex where two parts only touch doubled, the new one last, (4) "try to orient the
mesh": each part follows its first triangle, not the majority. Nothing is welded; a vertex unused from the start stays.
Surfcore gives the same vertices and triangles on both test meshes. The window's checks (Action Check only) and the two
stereolithography checks (crossing triangles, folded edges under 15 degrees) are built from the help page, not compared: what
Alias deletes then is not recorded.

## Mesh Subset
Selection by Normal Angle (3 degrees), Brush or Lasso; Grow, Invert, Hide, Delete, Subset. Subset moves the triangles into a
new mesh `subset`: the picked mesh keeps the rest (Surfcore left a copy behind until v0.418.0). From the help page: Normal
Angle takes the connected triangles within Max Angle of the clicked one's normal, a right-click takes them out; Brush 25
pixels; Lasso: points, then Select, with Select Visible Only. Hide / Unhide (2026-12-17): the picked triangles go out
of sight and reach and stay picked (help page, not compared).

## Reverse Mesh Orientation
Reverse Component turns the clicked part only, Reverse Mesh all. The vertices stay.

## Mesh Reduce
75 x 50 mm bumpy height field, 651 vertices, 1200 triangles, Chordal deviation 0.05: 457 vertices, 812 triangles, deviation
0.049999, all kept vertices in place. The rule: "Second part" below.

## From the help pages, not compared
- Mesh Positioning: Transform Mode, Translate Direction, Rotational Axis, one pivot point or an axis of two (then Rotate Only),
  Feature Points (pairs in order; everything else ignored), several destinations, average / standard deviation / maximum.
- Cloud to Mesh: Vertex Tolerance 0 keeps every point; Grouping Tolerance is how far apart points of one cloud may be.
- Displacement Map to Mesh: Mesh Tolerance is the tessellation's distance from the surface before the displacement.
- Mesh Project Curve: degree 1 curves that follow their input; curves, isoparms and surface edges; along the view or a vector.

# Second part (Alias 2027.1, 2026-12-17)
Results in `mesh_tools_more_2027.json`. Meshes: waves = 31 x 21 vertices 2.5 mm apart, z = 3 sin(x / 12) cos(y / 9), cells cut from (i, j) to (i+1, j+1);
bumps = 10 x 10 vertices 10 mm apart, flat but for z 0.04, 0.2, -0.04, -0.2 at (3, 3), (6, 3), (3, 6), (6, 6); tube = radius 30, z 0 .. 40, 72 x 20 cells;
rounded edge = profile swept 90 degrees round z, faces 40 degrees down from the edge at radius 100, rounding radius 5.

## Mesh Reduce
(Alias 2027.1, 2026-12-17) `mesh_data/reduce_result.json` holds the four results (vertices mm, triangles). The window showed:

| case | triangles | vertices | Deviation |
|---|---|---|---|
| waves, Chordal 0.05 | 1200 -> 1010 | 651 -> 556 | 0.048534 |
| waves, Chordal 0.5 | 180 | 141 | 0.497733 |
| waves, Fraction 50 | 548 | 325 (= floor(651 x 0.5): the percentage counts vertices) | 0.166138 |
| bumps, Chordal 0.05 | 162 -> 84 | 61 | 0.040000 |

All remaining vertices are vertices of the original (to 1e-5 mm: nothing is moved or placed new), **every border vertex stays** in all four; their order is changed.
In place (the mesh keeps its name). Fraction's field is "Reduction %", default 75. API: no reduce tool class.

The rule as far as it shows (offline, from the four results):
- The deviation is the distance of the vertices taken out from the new triangles (0.048534, 0.497733, 0.166138, 0.040000 come out of the
  recorded meshes with it).
- The tool takes out the cheapest vertex first and **stops at the first one that would break the limit**: in the recorded results dozens of
  other vertices could still go within it (bumps: 80 of 116 possible moves keep 0.05, waves 0.05: 1133 of 2600).
- What "cheapest" means is fitted, not found: the greatest turn of a triangle's normal (1 - cos) + 0.009 x the longest side of the new
  triangles / the mesh's diagonal gives 558, 141, 325 and 60 vertices (Alias 556, 141, 325, 61) and for waves 0.05 the same deviation 0.048534.
  Which vertices go differs (the same: 56 of 95 in waves 0.05, 474 of 510 in 0.5, 201 of 326 in 50 %, 32 of 39 in bumps). Quadric costs give 554 / 135 / 49. The count for
  0.5 mm jumps by some per cent with the smallest change of the weight (133 to 154 for 0.008 to 0.01).
Surfcore: this rule (`surfcore/src/meshops.rs`, `reduce`).

## Mesh Project Normal, Mesh Collar
(Alias 2027.1, 2026-12-17) `mesh_data/collar_result.json`, mm.
1. Project Normal ("Select meshes to project onto.", Go, "Select curves to project.", Go): group `meshProjNormGrp` with one curve `meshCrv`, **degree 1**, 50 CVs, knots
   0, 1, 2 ...: one CV at every triangle edge the line crosses, from (29.88584, 2.61467, 15) to (2.61467, 29.88584, 25). History on. The tool starts over afterwards.
2. Collar: after the mesh its borders AND the curves on it light up; "Select two points on a boundary or curve." Two clicks on the top border: surface `collar`, degree
   5 along x 3 across, one span each, not trimmed, 25 mm **down** the tube (z 40 -> 15), straight columns at both ends; CVs at z 40, 31.667, 23.333, 15. Ends at
   (29.9921, -0.1812) and (0.1101, 29.9952): the clicks, on the polygon of the border. Built at once after the second click (Auto Update on).
3. On the curve of 1. (clicked at its y end, then its x end): the first result goes to the one side, Reverse to the other. With Width 25 the strip leaves the mesh on
   both sides (z below 0 / above 40) and Alias gives a crumpled surface (end rows folded back to the border's point); no message. With **Width 10** both are clean: `curve_width10`
   goes down (z 25.1 -> 15.6 at the end), `curve_width10_reversed` up; reversing also turns the direction along the border round. The strip runs across the curve (square to it on
   the tube), straight distance about 10 (9.99). First column's CVs 1 and 2 not exactly on the thirds.
Offline: Project Normal takes the curve at **16 equal parameter steps per span**, each point to its closest point on the mesh, and goes straight over the triangles
between them (all 17 points exact); about the middle of each step stands one more CV up to 0.026 mm off that straight line (not explained, not followed). Surfcore the same
without those (35 CVs, within 0.026 mm). Collar: Surfcore's CVs within 0.2 mm on the border, the surfaces within 0.3 mm at Width 10 on the curve (Alias' strip is turned by up to
2 degrees more at its ends). Surfcore does not crumple with Width 25 there.

## Extract Theoretical Intersection, Edge Reconstruct
(Alias 2027.1, 2026-12-17) `mesh_data/theoretical_result.json`, mm.
1. Extract Theoretical Intersection. Window defaults: Theoretical Intersection on, Feature Curve Approximation on, Show Curvature Evaluation on (the mesh is shaded), Tangent line distance
   20, Sampling factor over tangent 0.1, Control Options > Auto Update off. Steps: "Pick a mesh.", "Click on feature edge in mesh or pick a curve that approximates the feature curve.",
   Update, Next. Made: **one** curve `theoretical`, **degree 1**, 33 CVs, knots 0 .. 32: on the sharp edge (r 100, z within 0.0001). The CVs stand at 32 equal steps of the guide's
   PARAMETER (distances 3.34 at the ends, 3.24 in the middle). Two yellow lines at the tangent distance on either side and the feature curve are only drawn.
   With Sampling 0.1 and the first result (degree 1) as the guide: again 33 CVs, but noisier (z up to 0.0017): the factor changes the tangents' sampling, not the number of points.
2. Edge Reconstruct (Surface edge distance 10 and Sampling 0.5 are the defaults): `MeshEdgeSurface1` (outside) and `MeshEdgeSurface2`, degree **5 across x 3 along, 1 x 32 spans**, 6 x 35 CVs, knots along
   0 .. 32 (the same 32 steps). They meet in the **guide curve** (r 100, z -1.527 on the rounding's top), NOT in the sharp edge, and reach over the rounding to the cones: ends at r 108.31 / 91.68, z -6.97 at the
   guide's ends and r 106.60 / 93.15, z -5.53 / -5.75 in the middle (10 mm along the chord at the ends, less in the middle). First and last columns at 10.07 / 69.93 and 9.91 / 70.09 degrees. No curves.
   The mesh `re2` is changed in place: 4823 / 9360 -> 3926 vertices, 7310 triangles: the part under the surfaces is cut out along their edge, 255 new vertices: most along the
   cut, some strays far from it (up to r 68 and 133; not explained).
3. Create Fillet (Constant Radius 5 is the window's default): group `MeshEdgeFillet` with 10 pieces, each degree 3 x 3, 1 x 1 span, 4 x 4 CVs, parameters along -0.008 .. 10.552 (in cm of length) with
   breaks 0.3766, 0.7532, 1.3809, 2.6780, 5.2724, 7.8668, 9.1639, 9.7916, 10.1682. Both edge surfaces are trimmed to it.

Offline: the sections of the edge surfaces stand at 32 equal steps of the guide's LENGTH (those of the theoretical curve at steps of its parameter). Each section is **Alias' default blend
with G2 at the tangent line and G0 at the guide**: along the flank's line the six CVs are a fifth apart, off it they are 0, 0, 0, 0.2043, 0.5254, 1 x the guide's distance from that
line (the same numbers as the G2 / G0 rows found for Blend Curve); all 70 columns agree to 0.001. Along: cubics through the 33 sections. Not explained: how far the surfaces reach. At the
guide's ends it is the Surface edge distance (9.93, 9.95), towards the middle it falls smoothly to 7.70 and 8.07. Surfcore keeps 10 all along, so the middle is up to 2.3 mm wider than
Alias' and the cut there too (9360 -> 7608 triangles, Alias 7310). The fillet: radius 5.000 in both, Surfcore's within 0.14 mm of Alias' (the surfaces below differ by the width), one
surface of degree 5 x 5 instead of ten of degree 3 x 3.
Surfcore's theoretical curve: 33 CVs within 0.015 mm of Alias'.
The width's course: the mean of both sides falls from 9.94 to 7.89 in the middle with no slope at the ends and in the middle, symmetric within 0.004, close to a smoothstep
(0.482 where that is 0.5). The help page of the Theoretical Intersection says that clicks along the curve make further radius manipulators, the tube's radius
changing between them: a second one in the guide's middle with about 7.9 mm would give this. A guess, and not a full one: in the middle the two sides differ by 0.35 mm,
which no ball round the guide gives, and the course is too symmetric for a hand-placed one.
Second recording (`edge_reconstruct_2027.json`, request mesh_7): there is only one manipulator, so the guess above is wrong.
- Sections along the guide: 32 on 60 degrees of radius 100, 16 on 30 degrees, 1 on a straight guide of 100 mm. That fits halving until the chords are close enough to the guide (0.0134 mm
  accepted, 0.0535 not); a limit on the angle per step (1.9 degrees accepted, 3.75 not) fits as well. Surfcore halves down to 0.025 mm (before: always 32).
- Width: straight guide, distance 10: 9.945 all along. 30 degrees at 10: the middle 0.22 mm narrower outside, 0.15 wider inside. 60 degrees at 8: 1.82 and 1.54 narrower (at 10: 2.23, 1.88).
  Leaving out the part that differs between the sides (0.13 to 0.19 in all three) the loss is 0.03 mm at 30 degrees and 1.7 (8) and 2.05 (10) at 60. It depends on the whole guide, not on the
  distance from its end: 15 degrees from the end the 60 degree surfaces have already lost about half. No rule found; Surfcore keeps the distance.
- The straight guide ended at y 110, Alias' surfaces run on to y 120 (the mesh's end; as far as the distance). Not explained either; the curved ones end at the guide's ends.
- Distance 6 is refused there ("Sharpened region cannot have holes."), 8 works. Surfcore builds 6.
Surfcore against these: ends within 0.08 mm; all CVs of the 30 degree surfaces within 0.30 mm, the straight ones' section within 0.06 mm, the 60 degree ones' middle 1.9 mm off.
The point method (points clicked along the edge, "feature curve approximation" as a second curve) is built from the help page, not compared.

## Mesh Edge Reconstruct, more cases (requests/mesh_7, numbers under edge_reconstruct2)
(Alias 2027.1, 2026-12-17 02:42) `mesh_data/edge_reconstruct2_result.json` {"d8", "straight", "short"}: both surfaces, 6 CVs across x n_along, u then v.
1. **Distance 6 is refused**: Confirm "Sharpened region cannot have holes.", no surfaces (the two border lines are still drawn). With the same pick **8** works, so the key is "d8". Distance between the border's and the
   guide's CVs at 10 / 23 / 40 / 57 / 70 degrees: outside (Surface2) 7.94, 7.10, **6.12**, 7.10, 7.94; inside (Surface1) 7.95, 7.38, **6.39**, 7.38, 7.95. At distance 10 it was 9.93 .. 7.70 / 9.95 .. 8.07: the middle loses 1.8 / 1.6 at 8 and
   2.2 / 1.9 at 10, about 0.2 x the distance.
2. Straight edge, distance 10: **not narrower**. Degree 5 x 3, 1 x 1 span (4 CVs along): border at (8.31726, y, -6.97901), 9.945 from the guide everywhere, y 10 .. 110.
3. Short guide (20 .. 50 degrees), distance 10: 1 x 16 spans (19 CVs along). Outside 9.93, 9.78, **9.71**, 9.78, 9.93; inside 9.92, 10.04, **10.07**, 10.04, 9.92: outside a little narrower, inside a little wider.
   So the loss grows much faster than the guide's angle (30 degrees: 0.03 on average, 60 degrees: 2.0). I did not find the rule.
- Spans along: 32 for 60 degrees, 16 for 30 degrees, 1 for the straight guide.
- Where clicked: on the guide near its middle in every case. There is ONE manipulator: a blue dot on the guide with a circle round it in the guide's normal plane, at the guide's start at first; the circle's radius is the distance (it follows the
  window's value at once). The dot can be dragged along the guide; the borders did not change by that. No second value, no variable distance (Create Fillet off; with it on I did not look).

## Subdiv to Mesh (requests/mesh_5, subdiv_to_mesh_2027.json)
(Alias 2027.1, 2026-12-17 03:00) 2. SUBDIV TO MESH, `mesh_data/cloud_subdiv_result.json` "subdiv_box_level3". Box with corners at +-50 mm (made over the API as a cage of 8 vertices, 6 quads, not with the Subdiv Box primitive).
- With the box picked the tool runs at once; prompt "Created 1 meshes."; the mesh is called `from` + the subdiv's name (`fromsd_box`), the subdiv stays. Option box "Subdiv to Mesh Options": one option, Subdivision Levels, default **3** (a slider).
- Level 3: 386 vertices, 768 triangles (8 x 8 cells per cube side), closed, shared vertices, outward.
- **The vertices are the plain Catmull-Clark points after 3 steps, NOT on the limit surface**: all 386 equal my own Catmull-Clark (edge points with the face points, vertex rule (Q + 2R + (n - 3)P) / n) within 6e-6 mm; the limit points are up to
  0.589 mm away. Every triangle is half of one Catmull-Clark quad.
- The diagonals (worked out from the JSON): all 64 quads of a cage face are cut the same way, in the direction from the face's first corner to its third.
- Surfcore (v0.431.0): the same 386 points (within 0.0001 mm) and the same 768 triangles. Before it made quads on the limit surface, 0.589 mm off. Cages with open borders or creases were not recorded;
  there Surfcore follows Catmull-Clark's usual rules (Blender's modifier with Limit Surface off, equal to an own Catmull-Clark within 0.00002 mm for 1 to 4 levels).
1. CLOUD TO MESH: **not measured.** File > Import > Cloud accepted the 400 points as `.asc` (x y z per line) without any message, but no cloud came into the scene: Cloud to Mesh says "You must pick a cloud to convert to mesh.", Pick > Cloud
   with a box over the place finds nothing, nothing to see with the Clouds display toggled. The API cannot make or read clouds (`retrieve` of .asc: status 17). What the file would have to look like I do not know. The defaults in
   `tool_option_defaults.json` (recorded earlier): grouping tolerance 0.2, vertex tolerance 0, limit edge length off (max 0.5), max hole edges 30, unify normals on, estimate off.

## Mesh Subset, Bridge, Patch, Positioning (second recording, 2026-12-17)
(Alias 2027.1, 2026-12-17 03:55) Data: mesh_subset_bridge_2027.json. OBJ files: 1 unit = 1 cm in Alias, so I made the meshes ten times smaller over the API.
1. MESH SUBSET, Normal Angle, Max angle 10 (default 3), click at (20, 10): `subset` 141 triangles, the mesh keeps 1059. **Within Max angle of the CLICKED place, connected; not of the neighbour** (the neighbour rule would take nearly
   everything). My own flood over shared edges from the clicked triangle's face normal, comparing face normals: best 136 of 141, none too many (seed (8,4) (8,5) (9,5)); no face-normal or vertex-normal rule I tried gives all 141, so
   Alias' exact reference is open (the click lay within 0.2 mm of a vertex). No Curvature mode: Normal Angle, Brush, Lasso. Buttons in the view: Select, Grow Once, Grow All, Invert, Hide, Delete, Subset; window: Make subsets invisible, Max angle. Grow not recorded.
2. MESH BRIDGE: click the mesh (its borders turn green), prompt "Pick the first end point of the bridge.": a click picks the nearest **border edge** (yellow, the border it belongs to white), the same on the other side (the first edge turns green),
   prompt "Press Go to build the bridge.", button **Go**; then the next bridge at once. No option window. Both edges may lie on the same border; borders made by earlier bridges can be used.
   **The bridge is cut into rows: rows = floor(distance / mean length of the two edges), at least 1**: 12.5 mm between 2.56 mm edges: 4 rows; 35 mm between 10 and 10: 3; between 10 and 4: 5; 5.2 mm between 2.5 and 3.1: 1 (all four fit; distance =
   between the edges' middles, not checked for skew ones). The new vertices lie evenly on the two straight lines between the edges' ends (z linear too, no curvature from around). Two triangles per row. It becomes part of the mesh, vertices shared.
   Surfcore (since 2026-12-17) builds the same: the recorded 8 and 2 triangles, vertices within 0.002 mm. The diagonals: in every row from the start of one edge to the start of the
   other, both taken in the new triangles' direction; so the order of the clicks does not matter.
   SUBSET: settled by the third recording, below.
3. MESH PATCH is another tool than we assume: **not "click the hole"**. Click the mesh, then "Place or move first profile end point", "... second profile end point": a green profile line across the hole; then the two end points of a second profile; then
   a rail with 5 points appears between the two profiles' middles, prompt "Move points or press Build"; all points can be dragged. Buttons Patch View, Build, Stitch. Window "Mesh Patch Control": Max edge length 10 (as it stood, default not
   known), Stitch tolerance 0.5. **Build did nothing** in three tries (profiles at x 28 and 47, y 15 to 37.5, round the hole; no message), so there are no patch vertices. Cause unknown.
4. MESH POSITIONING: "Select a mesh to transform.", then Pick Destination ("Select destination mesh(es) and/or surface(s) ..."), Go; then the mode buttons Feature Points (click corresponding points on the mesh, then on the destination), Match Region, Select Region, Add Pivot Constraints, Go, Clear Input. Window: Deviation Average / Standard Deviation / Maximum, Transform Mode "Translate and rotate", Show Deviation Map off, Acceptable Distance 1.0; Advanced: Sample Density Automatic,
   Percentage of Vertices 1.0, Increase Overlap by Sliding Low, Consider Local Features Medium; Go, Undo All.
   One Go: the scan gets a transform on its node (vertices unchanged): turned -1.639, 1.026, -0.194 degrees, moved (-0.051, 0.148, 0.568) mm. Distance to the sheet: rms 0.915 -> **0.220 mm**, largest 1.72 -> 0.54. So one Go is far from the end
   (an exact fit exists: 0); it stays 1.6 mm off along the sheet. The deviation fields stayed 0 with the map off. More Go's not recorded.
- POSITIONING, the rule (found offline from the matrix): one Go was ONE step of the plain closest point method: every vertex paired with the closest place of the sheet, the best rigid move of all
  pairs (no pairs left out). All 1271 vertices within 0.0113 mm of Alias' (the rest perhaps from its sampling). Two steps are 0.095 mm off, a step onto the tangent planes 2.4 mm. It stopped there, it
  seems, because the average deviation was below the Acceptable Distance (1.0): read from one recording, the second Go and other distances were not recorded.
  Surfcore: Fit > Closest points (default) does this, Tangent planes is its own way (0.015 mm rms left on this scan in two steps, Alias' Go 0.22).
- PATCH: nothing to compare (Alias built nothing). Surfcore fills whole holes; the two defaults (10 and 0.5 mm) are the window's values.

## Mesh Subset's rule, Mesh Positioning (third recording, 2026-12-17)
(Alias 2027.1, 2026-12-17 07:15) Data: mesh_subset2_2027.json (triangles as indices into the sheet, see there).
1. MESH SUBSET, Normal Angle: **rule found, exact for all three recordings.** Place hit: x 34.14, y 20.94 mm (47 px per mm, checked against drawn vertices within 0.06 mm), the middle of triangle 506 (cell 13, 8, lower half). Not (34.2, 21.6):
   that lies on the cell's diagonal.
   - start: the clicked triangle; reference: its own **face normal** (no vertex normals anywhere);
   - grow over shared **vertices** (not only edges) to every triangle whose face normal is within Max angle of the reference;
   - then **add every triangle whose three corners all belong to triangles taken** (once, whatever its normal; up to 12.6 degrees at Max angle 10).
   10 degrees: 213 + 13 = 226 of 226. 5 degrees: 38 + 5 = 43, computed BEFORE the click, the same 43 triangles. mesh_10's click at (20, 10) lay on a corner of four cells: with triangle 316 (cell 8, 5, lower half) as start 141 of 141
   (257 and 313 give the same set).
   **Grow Once**: all triangles touching a vertex of the selection: 43 -> 99, exact.
2. Box, 4 x 4 cells per side, Max angle 3, click in a cell at the edge: the whole side (32 triangles), nothing round the edge. The default of Max angle is 3.
3. MESH POSITIONING (same JSON, "positioning"): the first Go repeats mesh_10's matrix in every digit. Every further Go moves on from there. Distance scan to sheet, mm (all 1271 vertices):
   | | mean | rms | largest |
   |---|---|---|---|
   | start | 0.813 | 0.917 | 1.72 |
   | Go 1 (1.0) | 0.174 | 0.215 | 0.53 |
   | Go 2 | 0.165 | 0.213 | 0.61 |
   | Go 3 | 0.162 | 0.220 | 0.68 |
   | one Go with Acceptable Distance 0.1 | 0.160 | 0.227 | 0.72 |
   So Acceptable Distance tells one Go when it may stop: with 0.1 one Go goes further than three with 1.0.
   Go 1 is one closest-point step with equal weights (within 0.011 mm). **The later steps are not**: the mean falls while rms and largest rise, so far points count less. Nearest of what I tried (one step from Alias' own last position; the steps
   themselves move 0.11 and 0.08 mm): weight 1 / (1 + (d / median)^2) 0.040 and 0.036 mm off, the nearest 70 % of the points 0.043 and 0.028, equal weights 0.129 and 0.209. Not solved; the options "Increase Overlap by Sliding" (Low) and
   "Consider Local Features" (Medium) may be in it, neither was varied. The deviation fields stayed 0 with Show Deviation Map on too (it adds "Calculate map over selected ..." and Ramp Distance 10).
   **Looked at offline (2026-12-17): the later steps leave out far pairs.** One closest-point step with equal weights, without the pairs farther apart than a limit, from Alias' own last position: the best limits are 0.417 to 0.438 mm for
   Go 2 (1190 to 1205 of 1271 pairs kept, 0.017 to 0.020 mm off) and 0.373 to 0.394 mm for Go 3 (1150 to 1165 kept, 0.016 to 0.020 off); equal weights alone are 0.130 and 0.210 off, Go 1 (nothing left out) 0.011.
   As a multiple of the median distance both limits are 2.9 to 3.0, of the mean 2.3 to 2.5; in Go 1 the largest distance is 2.07 x the median, so nothing was cut there. Not it: 2 x the mean (0.021, 0.053, 0.040), mean + 2 x the standard deviation,
   2 x the rms, the normals' angle (all below 7 degrees).
   With 3 x the median the three Go one after the other are 0.011, 0.022 and 0.038 mm off; five steps in one Go (Surfcore's Iterations 5) are 0.038 mm off the Go with 0.1 (four 0.055, six 0.044). One scan only, and the factor is fitted: whether
   Alias counts in medians, means or otherwise is **open**. The 0.011 of Go 1 is also not explained (its sampling?). Surfcore does 3 x the median.
   Correction to mesh_10: the second step starts in **Feature Points**, not in Match Region.
4. MESH PATCH: fourth try, the four profile points on border vertices ((30, 20) (30, 32.5) and (45, 20) (45, 32.5)): the rail appears, Build is active, nothing is built, no message. Left out.

## Mesh Positioning, a scan with 24 % outliers (2026-12-17, 07:40)
(Alias 2027.1) Data: mesh_positioning_2027.json (scan and the three matrices). Match Region, all defaults, three Go's. 275 of the 1125 points lifted 3 to 8 mm, the others exactly on the destination once positioned. All rules were computed before
the scan was made: 3 x median and 2.4 x mean are 1.84 mm apart after the first Go.

| rule for the pairs that count, equal weights | Go 1 off (mm) | Go 2, one step from Alias' own position | Go 3, the same | three steps of its own, off at Go 3 |
|---|---|---|---|---|
| 3 x the median | **0.146** | 0.079 | 0.077 | 0.112 |
| 2.5 x the median | 0.146 | 0.079 | 0.077 | 0.180 |
| 2 x the median | 0.217 | 0.025 | 0.025 | - |
| 2 x the mean | 0.804 | 0.079 | 0.077 | 0.095 |
| **2.4 x the mean** | **1.950** | 0.232 | 0.230 | 2.008 |
| the nearest 70 % | 0.312 | 0.040 | 0.045 | 0.272 |
| all | 4.571 | 4.565 | 4.565 | 4.936 |

- **2.4 x the mean is out, the median's rule holds**: Alias drops the lifted quarter already at the first Go (which the first scan could not show: there no pair was beyond the limit).
- It is **not exact**: 0.146 mm at the first Go (the step itself is 1.80 mm long; on the first scan 0.011 mm). Alias' second and third Go move 0.026 and 0.023 mm only, a step of equal weights from the same place about 0.08: Alias is slower.
- Distance of the 850 untouched points after Go 1, 2, 3: mean 0.148, 0.145, 0.142, largest 0.41 mm: three Go's do not bring it home.
- Tried on both scans (six steps), none exact: limits from 0.3 to 4 times median, mean, rms, fixed 0.05 to 2 mm, nearest 30 to 90 %, Cauchy, Tukey and Gauss weights. 3 x the median is the best over all six (0.146 0.079 0.077 | 0.011 0.018 0.019).

## Mesh Subset: Brush, Lasso, Grow All, Invert (2026-12-17, 07:55)
(Alias 2027.1) Data: mesh_subset_brush_2027.json (a wavy sheet with a flat one 10 mm below it in one mesh). All five selections come out of the rules below exactly, none missing, none too many (3, 8, 27 and 59 triangles, and 1).
- **Brush** (Pick radius 25 by default, in **screen pixels**, range at least to 80; a circle of that radius is drawn): a triangle is taken when **all three corners are inside the circle**. Not its middle, not one corner. The triangle
  under the cursor is always taken (radius 25 on triangles of 59 px: only that one).
- **A stroke is one dab at each mouse position**, nothing is filled in between: three positions 360 and 300 px apart gave three separate patches. Not looked at: several strokes one after the other.
- The brush takes **visible triangles only**: of the lower layer none, though four of its triangles had all corners in the circle. There is no switch for it.
- **Lasso**: not drawn freehand. Each click sets a corner (a drag sets one, where the button is released), a click on the first corner closes it, the corners can be dragged afterwards; then the button **Select**. Taken: **all three corners inside the polygon**.
  Option **Visible only**, on by default: off, the hidden ones are taken by the same rule (27 above + 32 below).
- **Grow All**: all triangles connected with the selection; the other layer, not connected, is not taken. **Invert**: all others of the whole mesh, hidden ones too, whatever the mode.
- Not looked at: how Alias tells hidden (by the triangle's middle, its corners or its direction), partly hidden triangles, shaded display.
- Surfcore takes these rules (check "Mesh Subset Brush Alias": the five selections, Invert, Grow All). Its own choice for hidden triangles, as Alias' is not recorded: covered when something of the same mesh lies before the triangle's middle.

## Mesh Edge Reconstruct: how far the surfaces reach, what was tried (2026-12-17, offline)
The width at the 33 (17) sections, taken apart: common part S = mean of outside and inside, A = half the difference (inside wider).
| guide | S at the ends | loss of S at 1/8, 1/4, 3/8, 1/2 of the guide | A at the same places |
|---|---|---|---|
| 60 degrees, 10 | 9.942 | 0.339, 1.064, 1.751, 2.054 | 0.125, 0.218, 0.196, 0.175 |
| 60 degrees, 8 | 7.947 | 0.273, 0.864, 1.448, 1.693 | 0.094, 0.151, 0.158, 0.139 |
| 30 degrees, 10 | 9.925 | 0.011, 0.021, 0.031, 0.034 | 0.096, 0.147, 0.176, 0.181 |
- The sections stand square to the guide: the border and the guide lie at the same angle within 0.001 degrees from the third section on (only the end ones are turned by 0.07 to 0.09 degrees). Near the ends of the 60 degree guide S falls
  with the square of the distance from the end; the course is close to a smoothstep. It is a share of the distance (0.207 at 10, 0.213 at 8).
- **S grows 40 to 60 times from 30 to 60 degrees** (the power 5.4 to 5.9 of the angle), or it sets in somewhere between. A does not grow at all. So all of these are out (mm, outside / inside in the middle):
| rule | 60 degrees, 10 | 30 degrees, 10 |
|---|---|---|
| **Alias** | -2.22 / -1.89 | -0.22 / +0.15 |
| distance from the guide's chord | none / +7.0 | -3.09 / +2.61 |
| distance from a parabola with the guide's ends and tangents | +0.85 / -0.89 | +0.05 / -0.05 |
| ruled surface between the end sections | -8.4 / +16 | -4.8 / +4.1 |
| offset direction interpolated between the ends; borders as cubics with the guide's tangent lengths | -1.44 / -1.44 | -0.37 / -0.37 |
| borders as parabolas with their true end tangents | +1.46 / -1.23 | +0.08 / -0.07 |
| borders as least-squares parabolas / quartics | -0.04 / +0.03, 0 / 0 | 0 / 0 |
| section planes parallel to the end ones / turned half as far | -1.34 / -1.56, -0.34 / -0.40 | -0.34 / -0.40, -0.09 / -0.10 |
| borders smoothed over +-15 degrees | -1.60 / +1.35 | -1.60 / +1.35 |
- Also out: the distance from any other fixed point of the section's plane (between distance 8 and 10 the border moves by 0.81 of what it moves at the ends; from any fixed point it would be 1 or more).
- Two angles cannot tell a steep power from a limit: request mesh_12 asks for 45 and 75 degrees, the 60 degree arc in two spans, and a click at the guide's start.

**Four more guides (2026-12-17, edge_reconstruct3_2027.json), distance 10:**
| guide | sections | width in the middle, outside / inside |
|---|---|---|
| 45 degrees, one span | 16 | 9.57 / 10.16 |
| 60 degrees in two spans | 32 | 10.27 / 10.09 |
| 75 degrees, one span | 34 | 9.75 / 9.84 |
| 60 degrees, one span, clicked near its start | 32 | 7.72 / 8.06, as clicked in the middle |
- **So the narrower middle belongs to the 60 degree guide of one span only**, not to the angle: 45, 75 and the same arc in two spans keep the distance. Surfcore keeps it always. Why Alias' 60 degree case differs stays open.
- **Sections: the chord's tolerance lies between 0.0301 mm (45 degrees pass with 16) and 0.0535 mm**; Surfcore takes 0.04 (before 0.025: 32 at 45 degrees).
- **A guide that ends less than the distance before the mesh's border runs on straight to it** (75 degrees: from 5 degrees, 8.7 mm before the border, along its tangent; at the other end 17.4 mm stay). The step stays as long as it was
  (4.09 mm: 139.6 mm give 34), the last section lies along the border. A guide ending exactly the distance before it (the straight one, 10 of 10) is not run on. Surfcore does both since v0.435.0.
- Off Alias' CVs now: 45 degrees 0.50, 60 in two spans 0.29, 75 degrees 0.55 mm (Alias' own surfaces waver by up to 0.4 mm along the guide), 30 degrees 0.30, straight 0.06, 60 in one span 1.9 in the middle.

## Mesh Positioning: what was tried on all six steps (2026-12-17, offline)
Each step computed from Alias' own last position; numbers are the farthest vertex from Alias' in mm, scan 1 Go 1 2 3 | scan 2 Go 1 2 3. Equal weights, pairs up to 3 medians: 0.011 0.018 0.019 | 0.146 0.079 0.077.
- **One Go is one step also on scan 2**, though the mean of all pairs stays at 1.47, above the Acceptable Distance of 1: Go 2 and 3 move sideways by (-0.010, 0.020) mm, one step gives (-0.007, 0.019), five would give about five
  times that. So the far pairs do not count in the mean that ends a Go. Surfcore does this now: its own three Go's are 0.146 0.114 0.112 off on scan 2 (before, with up to five steps per Go, 0.105 0.19 0.27), scan 1 as before.
- **No weight that depends on the distance alone** explains the steps, whatever its shape: free weights at 8 and 14 supporting points over distance / median, / mean, plain or by rank leave 0.095 to 0.6 at the worst step, and jump up and down.
  Without scan 2's Go 1 (if that were several steps) 12 free points still leave 0.02 to 0.08. The same for the normals' angle with and without the cut, the distance from the tangent plane and the rest after the step.
- Limits: the best ones per step are 0.417 to 0.438 mm (scan 1 Go 2), 0.373 to 0.394 (Go 3), 0.346 to 0.364 (scan 2 Go 2), 0.345 to 0.360 (Go 3); as multiples of the median 2.9 and 2.1, of the mean 2.4 and 0.24. c x the mean or mean + c x the
  deviation of the pairs kept, in 1 to 4 passes or until it stays, quantiles and deviations from the median: none below 0.146, and without Go 1 of scan 2 none below 0.039.
- Normals' angle (30 degrees, on by default): with the 3 medians 0.011 0.018 0.019 | 0.134 0.057 0.056. A little better on scan 2 (there it drops pairs at the rim of the lifted part), not the rule. Angle alone: 0.011 0.130 0.210 | 4.55 4.52 4.52.
- Only a sample of the vertices: about 290 000 tries (every n-th, m evenly spread, each with 17 limits): the best are 0.0087 over scan 1's and 0.0063 over scan 2's Go 2 and 3, what chance gives with so many; none exact, none good on both. Every 9th vertex
  with Go 1 of scan 2 as two steps comes to 0.013 0.018 0.037 | 0.026 0.011 0.011: worth a look if Percentage of Vertices is recorded at 100. A random sample cannot be excluded.
- Tangent planes: 2.4 2.4 2.4 | 1.5 1.5 1.5; mixed with the closest points 1 : 3: 0.029 0.022 0.021 | 0.125 0.079 0.078, with more of them worse on scan 1.
- Turning first, then shifting (round the middle): 0.40 0.066 0.033 | 1.13 0.085 0.082. Shift alone: 1.02 0.109 0.074 | 1.33 **0.014 0.006**: Go 2 and 3 on scan 2 hardly turn. Only a part of the step: the best parts are 1, 1.05, 1.1 | 1.1, 0, 0.1,
  no common one.
- Pairs from the sheet's vertices to the scan: 0.107 0.024 0.030 | 0.317 0.052 0.051 (3 medians); both ways 0.024 0.019 0.021 | 0.173 0.074 0.072. The sheet's vertices or triangle middles as places: 0.12 0.15 0.16 | 1.22 0.51 0.57. Along the
  scan's normal: 0.034 0.018 0.019 | 0.157 0.067 0.063.
- Weights by area 0.026 0.015 0.014 | 0.170 0.100 0.098; by the normals' agreement, 1 - d / largest: no better. Without the border's vertices: 0.038 0.023 0.016 | 0.169 0.088 0.086.
- To go on, recordings must separate the parts: one Go with Percentage of Vertices 100, and one with Sliding and Local Features at their lowest, both on scan 2.

## Mesh Positioning: the options (2026-12-17, second round; mesh_positioning_2027.json, "options")
Scan 2 (275 of 1125 points lifted), Match Region, one Go from the start. Lists: Sample Density By percentage / Automatic; Increase Overlap by Sliding High / Medium / Low / Do not change; Consider Local Features High / Medium / Low.
- **Percentage of Vertices counts only with Sample Density "By percentage".** With Automatic (the default) 100 gives the matrix of 1 digit for digit. So the sample of every earlier recording was Alias' own.
- **By percentage, 100, Do not change: five closest-point steps, each with the nearest 84 % of the pairs** (946 to 948 of 1125, equal weights): 0.040 mm off a move of 2.4 mm; four or six steps are 0.23 off, another share 0.1 and more.
- **The same with Low: five steps more, with a larger share**: from the matrix above on, five steps with the nearest 87.6 % are 0.087 mm off.
- Alias' results there are worse than the default's: the lifted points pull the scan along (untouched points 0.62 and 0.74 mm from the sheet in the mean, with Automatic 0.15).
- Not known: how the share is chosen (one scan; trimmed ICP's error / share ^ lambda does not give it, nor a fixed multiple of the mean, rms or median in every step), what Automatic samples, Local Features Low and High (the list did not take the click).
  Surfcore keeps 3 x the median for the default and does not offer these three options.
## Mesh Patch, solved (2026-12-17, second round)
Build works. **The patch lives only while the tool is open: leaving the tool without Stitch removes it** (seen twice). Most probably that is why the earlier tries "made nothing": the scene was read after the tool had been ended.
It worked at the first try on a mesh from NURBS to Mesh and also on meshes made over the API with and without normals.

Steps (top view): click the mesh; first profile's two end points, second profile's two (in the mesh, outside the hole, longer than it; both drawn the same way); prompt "Move points or press Build"; Build -> a mesh `patch#2` beside the mesh; Stitch becomes active.
The window has only Max edge length (10) and Stitch tolerance (0.5): **there is no Align Patch or Align Tolerance in 2027.1** in this tool's window.

**Build**
- The two sides are the mesh's own sections under the profiles, cut in the view's direction: a point where the section crosses a mesh edge, the profile's ends too.
- Both sections get the same number of points, matched one to one, and each pair is joined by a row with equal parameter steps. Number of steps: 8 for 30.65 mm. The flat case (81 vertices, 128 triangles, cells 3.83 x 4.09, 8 x 8) fits "halve all cells until the longest edge, the
  DIAGONAL included, is at most Max edge length": at 4 x 4 the cell is 7.66 x 8.18, diagonal 11.2 > 10. One case only. In the curved cases some rows have single extra points between the steps (291 and 281 vertices).
- Mesh straight along the flow (A): the rows are straight lines between the matched points.
- Mesh curved along the flow (C): every row is a cubic (8 rows looked at, 9 to 11 points each, all within 0.0006 mm), not a straight line and not the mesh's own slope at that point: **all rows start with nearly the slope at the profile's ENDS** (-0.364 to -0.402; mesh -0.25 in the middle, -0.39 at the ends).
  So a section is carried along one flowline. End rows: start tangent length 31.40, end 31.43, chord 30.66, arc length 31.33. The exact rule of the inner rows' tangents is open (they are longer the higher the point lies: 33.3 at 12 mm).
- Hence a ridge running through the hole is kept, as the help says.

**Stitch**: the mesh is cut along the patch's border, everything inside goes away, also good triangles between the hole and the profiles, and the patch goes in. The patch's border vertices and the points where the border crosses the old edges are all used on both sides;
one mesh without open seam remains (flat 564 -> 576 vertices, 1004 -> 1054 triangles; C 804 vertices, 1510 triangles; 96 border edges each = the plate's outline, no edge with three triangles). The name stays, `patch#2` is gone, the prompt returns to "Select a mesh.".

Not looked at: dragging the flowline's points, another view direction than the top, other values of the two options, open gaps (the help asks for a closed hole). Numbers: mesh_patch_2027.json.

## Cloud to Mesh, second round (2026-12-17): still no cloud, but the file format is named
- The option box of File > Import > Cloud has one value, "Sample every nth pt" 1. The file dialog has no type filter (all files), so it names no format. The API has no cloud class or function.
- Help (Import Cloud, 2024): "Alias can import Cyberware point cloud files"; no other format is named, no ASCII layout given. So plain x y z lists are not what it reads.
- `.asc` and `.xyz` (196 points, x y z per line): accepted without a message, nothing in the scene. `.ply`, `.pts`, `.csv` not tried.
- A file in the Cyberware Echo layout, written from memory (text header "Cyberware Digitizer Data", NAME, SPACE=CARTESIAN, NLG 14, NLT 14, LGINCR / LTINCR 5000, RSHIFT 2 ... DATA=, then 196 big-endian 16-bit radii; 653 bytes): **Alias did not refuse it but went on computing at full load and
  did not answer any more** (from 10:48 on, still so at 10:54). **Never import such a self-written file again.** So the header is recognised or the file is taken as something huge; my layout is wrong somewhere.
Closed until somebody has a real Cyberware scan: results with the defaults and another Grouping Tolerance could not be recorded.

## Mesh Patch: the rows' rule, read offline from the eight rows of case C (2026-12-17)
- Every row is a cubic; its end tangents are **linear in the heights of its two end points** (least squares over the eight rows: 0.006 left, the tangents being about 31 mm long). Per mm of height at the first / second profile:
  start tangent x -0.749 / +0.674, z -1.025 / +0.759; end tangent x +0.660 / -0.764, z -0.735 / +1.000.
- Those are the factors of one motion: **the sections carried along a flowline, turned with it, and blended evenly into one another**: row(u) = F(u) + (1 - u) R(u)(a - F0) + u R(u)(b - F1), as the cubic with that motion's end points and end
  tangents: start = F0' + w0 x a - a + R(end to start) b, end = F1' + w1 x b + b - R(start to end) a (a, b seen from the flowline's ends; w = how fast it turns there; R = the turn between its end tangents, 42 degrees here).
- The flowline F: between the middles of the profiles' END points (not the mesh under the middle of the profile), cubic, end tangents as long as the curve itself. With its two slopes and speeds fitted (four numbers) all 32 tangent
  components are within 0.07 of Alias' (about 0.01 mm on the rows). Fitted slopes -0.403 and 0.361; the mesh's at the profiles' ends are -0.389 and 0.346 (3 to 4 % less): **where Alias takes its slope from is open** (not the triangle's own
  slope, -0.367 and 0.353; not the vertices' normals).
- Alias' sides are not the mesh's section exactly: up to 0.14 mm off it at the first and 0.31 mm at the second profile of case A (a fitted curve that swings about the corners).

Surfcore (meshpatch.py): this motion, with the mesh's slope at the profiles' ends; rows at every bend of either section (matched by their share of the length), the rest halved; columns halved until no diagonal is over Max edge length.
Against the recording: flat 81 vertices, 128 triangles, the same; A within 0.31 mm (mean 0.05), C within 0.24 at the profiles and 0.16 between them (mean 0.09). Number of rows not matched: A has 99 vertices (Alias 291), C 171 (281), because Alias adds
rows round the bends of its fitted curve. Stitch: one part, 96 border sides, no overlap, as Alias; its vertex and triangle counts were not compared (another plate mesh).

## Searched again without a rule (2026-12-24, from the recordings above, no new ones)

**Mesh Patch.** Alias' profile is not the mesh's section but one cubic B-spline (C2) fitted to it with its ends held: 26 rows of case A's second profile lie on one within
0.0008 mm; its knots are halvings (14, 15, 16, 17, 18, 20, 24, 28, 30 of 32), and it misses the section's own points by up to 0.017 mm. The rows are halvings of its
parameter, crowded at bends, some over a part of the columns only. How Alias chooses the knots: not found (about 1400 settings of tolerance, corrections and splitting;
the best is better on one profile and worse on the other than the section Surfcore uses). The slope at a profile in case C is matched within 0.03 mm by the mesh's
height difference over +-0.6 mm, a number without a known origin, so not built. What would tell: case C with another cell size and with Max edge length 5.

**Mesh Positioning.** No outlier rule matches both scans: limits from mean, rms, median, deviation; weights; trimmed and fractional ICP; samples (every n-th, voxels,
random with 318 seeds); point to plane shares. "Do not change" at 100 %: five steps with the pairs within mean + 2 x deviation, computed twice, 0.029 mm, but the same rule is
0.7 to 2.3 mm off elsewhere. On scan 2 Alias seems to leave out the rim next to the lifted part; pairs whose normals differ by more than 30 degrees left out: 0.134,
0.057, 0.056 mm (now 0.146, 0.079, 0.077), not built (a box's edges have such normals). What would tell: By percentage 100, "Do not change", one Go on the clean scan.

## Mesh Positioning, solved (2026-12-25; `mesh_positioning_plate_2027.json`, smoke checks "Mesh Positioning plate" and "Mesh Positioning Alias")

20 scans recorded in Alias 2027.1: small level triangles, each at its own height, over a flat plate; Match Region, Translate Only along Z, defaults, one Go. The shift is the mean height of the points that count, so it tells
which ones do: always exactly the k lowest of 200.

- **Sample Density Automatic takes 200 vertices**, numbers ceil(i N / 200), i = 0 .. 199 (scans of 600 to 3000 vertices).
- **One Go is up to 5 steps** (Iterations). Each step: pair every sample with the closest place from where the scan is now; leave out pairs whose normals differ too much; of the rest keep those with a **distance up to 2.5 x the
  mean distance** (of all of the rest, also those left out one step before); make the best rigid move of the kept pairs, all counting alike; stop when no kept pair is farther apart than Acceptable Distance (1 mm).
- All 20 plate scans within 0.0002 mm in Surfcore (the rule alone: 4e-15). Only 2.500 to 2.501 gives all 20; 4 steps give 14, 6 steps 14. Doubled heights give the doubled shift, the order of the points does not matter.
- **The real scan with 24 % lifted points: all three Go's exact** (every vertex within 0.001 mm; before 0.15, 0.08, 0.08 mm). There the normals matter: the lifted part's steep rim is left out first, which lowers the mean.
  The normals are the vertices' own, the triangles weighing by their area. Any limit from 40.5 to 49.5 degrees gives Alias' result; 45 is taken.
- By percentage 100 with "Do not change": exact with any limit from 24 to 38.5 degrees instead (one limit for both was not found).

Open: the first scan (1271 vertices) is 0.012, 0.029, 0.038 mm off, 0.09 with Acceptable Distance 0.1, although all of its pairs count at the first Go: probably another sample there. Increase Overlap by Sliding "Low" by percentage (0.03 mm).
How it stops is inferred: "when the kept pairs no longer change" fits all recordings too. Scans that lie on the destination in more than half of their points but for a slide: Surfcore's own exception (all pairs count).
How it was recorded: `alias_api.execute("MeshAlignment")`, the scan and the plate picked by boxes in the view (picks over the API are ignored while it waits), Go, Match Region, Translate only, Go; `alias_api.execute("Object")` ends the tool.

## Mesh Patch: the rows' slope, solved (2026-12-25, `mesh_patch_sides_2027.json`)

Two more patches recorded (parts of 250 mm, Max edge length 80). On a plate bent in the flow's direction only, every row of the patch has the same height profile, and that is **the mesh's own section between the
profiles' end points, beside the hole**, its facets included (cells 40 mm, facets up to 0.6 mm off the smooth shape; Alias' curve swings about them).
- So there is no flowline through the middle with a slope taken from somewhere: **the patch has two sides, smooth curves along the mesh from one profile's end to the other's**; the sections are carried along them, turned with
  them and blended evenly. That also gives the 3 to 4 % steeper slope noted above, and the "height difference over +-0.6 mm".
- Check on the eight rows of case C, from their recorded end points and with nothing fitted: all within 0.040 to 0.064 mm.
- Built (`_rails`, `_carried` in meshpatch.py): cubic splines, spans halved until within 0.3 % of the side's length. Against Alias' vertices, old rule / new: plate bent one way rms 0.64 / 0.29 mm, largest 1.39 / 0.73; an S along the flow with a ridge
  0.53 / 0.52, 1.40 / 1.33 (what is left there is mostly Alias' smoothing of the profiles, up to 1 mm off its own mesh); case A as before.
- Where the mesh has a gap along a side, Surfcore's older flowline is used. What Alias does there was not looked at.
- Open: Alias' knots for profiles and sides (its sides also wander up to 2 mm within the sheet), the number of rows, dragging the points, other view directions.

## Holes that touch at one vertex: Mesh Boundaries and Mesh Hole Fill (Alias 2027.1, 2026-12-27)

Flat grid of 6 x 6 squares of 10 mm, two triangles each, 49 vertices, 68 triangles, made with `AlMesh.create` on the default layer. Mesh A: the squares at (20, 20) and (30, 30) left out (they share the
vertex (30, 30)). Mesh B: the squares at (0, 0) and (10, 10) left out: the first is a notch in the outer border, the second a hole that touches it at (10, 10).

Both tools first **repair** the picked mesh: a box "0 triangles removed. Number of boundaries - 2 (A) / 1 (B). Number of components - 1. Mesh topology repairs have been completed. Accept to proceed.
Cancel to return mesh to previous condition." The shared vertex is doubled (A: 50 vertices), so the two parts of the border there become one. Accept was pressed.

- **Mesh Boundaries, Extract All.** A: 2 curves, the outer border (25 CVs) and **one closed curve for both holes that passes the shared vertex twice** (9 CVs): (20, 20) (20, 30) **(30, 30)** (30, 40)
  (40, 40) (40, 30) **(30, 30)** (30, 20) (20, 20). B: **one curve** for the outer border and the hole together (29 CVs), through (10, 10) twice: (0, 10) **(10, 10)** (10, 20) (20, 20) (20, 10)
  **(10, 10)** (10, 0) (20, 0) ... (0, 20) (0, 10). It turns from one hole into the other at the vertex; degree 1, closed (form 2), as other boundaries.
- **Mesh Hole Fill** (Faired, 150). A: one click on the edge of one hole closes **both**: 70 triangles, 48 vertices, area 3600 mm2, no inner border. The shared vertex is gone: neither copy of (30, 30) is in
  the mesh any more, six triangles cover the two squares between their other six corners. B: the only border left is the outer one; a click on the hole's edge, then Fill All, filled that whole border: 126
  triangles, 66 vertices, signed area 0, a second sheet back to back with the first. Which of the two did it was not looked at.

Surfcore was not changed for this.

Compared afterwards (2026-12-27, the same two meshes): Surfcore's Mesh Boundaries gives the same curves, 25 and 9 CVs for A and 29 for B.

**User decision 2026-12-27 (from v0.485.0, a departure from Alias on purpose):** Mesh Boundaries makes one closed curve for each hole there (A: 25, 5 and 5 CVs; B: 25 and 5).

## Mesh Patch: Max edge length and 27 more patches (2026-12-28, `mesh_patch_cases_2027.json`)

**Max edge length is a limit for the EDGES, not for the diagonal, and the value shown when the tool starts is not used.** Flat plate, cells 5 mm, patch 31.8 x 33.7 mm:

| Max edge length | Vertices | Steps along x, y | Cell |
|---|---|---|---|
| 40 typed | 4 | 1, 1 | 31.8 x 33.7 |
| 10 typed | 25 | 4, 4 | 7.9 x 8.4 |
| 8.2 typed | 45 | 4, 8 | 7.9 x 4.2 |
| 5 typed | 81 | 8, 8 | 4.0 x 4.2 |
| 4.1 typed | 153 | 8, 16 | 4.0 x 2.1 |
| 10 or 40 shown, nothing typed | 81 | 8, 8 | 4.0 x 4.2 |

- So each direction is halved by itself until its cells are at most Max edge length long.
- Until a value is typed in after the mesh was clicked, Alias takes a limit of its own that goes with the mesh. Cells 5 x 5 mm: patches of 39.5 x 40.8 get 8 x 8 steps, 45.3 x 44.2, 47 x 47 and 60 x 54 get 16 x 16, so the limit
  lies between 5.10 and 5.52 mm (if it is one for both directions; not the mean of all edges, 5.66). Cells 2.5 mm: 16 x 16 for 31.8 x 33.7. Cells 10 x 5 mm: 4 x 4, so at least 8.4. The rule is not found.
- The "8 x 8 with 10" of 2026-12-17, read there as "the diagonal included", was such a start value. The patch A and C recordings of that day have it too.
- A value typed in before the mesh is clicked has no effect. The value typed in is shown at the next start, but not used there either.
- Added vertices: with 40 typed, what is left over 1 x 1 comes from the shape alone: S along the flow 14 vertices, bow across 61, ridge 153, kink of 6 mm 202.

Cases: a single raised row of vertices of 3, 6 and 12 mm across the profile (what the curve through the section makes of a kink, and whether its tolerance is absolute), the same shape on half the cells, a step, a ridge, a bow, the same along
the flow (the sides' curves), both together, a twisted plate, a ridge that grows, profiles of unequal length. They are recorded only; their rule was not looked for here.


### Read from the 27 patches and built (2026-12-28, offline, branch fit12)

The premise of the notes of 2026-12-17 and 2026-12-25 ("with Max edge length 10", "the diagonal included") is wrong, as said above: those patches were made with Alias' own limit.

- **Alias' own limit: between 5.47 and 5.525 mm on cells of 5 mm** (flat_uneven keeps an edge of 43.77 / 8 = 5.47 whole; 44.2 / 8 is halved), so 1.10 x the cells' side. That also agrees with the cells of 2.5 mm
  (between 2.15 and 3.97) and of 10 x 5 mm (at least 8.41). Which length of the mesh it is taken from is not known. Built (`own_limit`): 1.1 x the median side of the triangles under the profiles.
- **The vertices lie on whole sixteenths of the section's length** (its own facets measured) wherever the shape is one smooth arc, but not always at halvings: 0 3 5 8 11 13 16 on the S along the flow, 9 13 15 11 .. on the bow. A cell
  is cut at one of its samples, by the look of it the one farthest from the chord, and in the middle when it is flat but too long. Vertices come in the order middle, sides' middles, corners, then cell by cell. With 40 typed in, stretches with up to
  about 0.1 mm of sag stay whole. Near kinks the samples crowd and no longer lie on sixteenths; that part is open.
- **Every row is a straight blend:** what a profile's curve lies off the smooth shape goes over evenly into what the other one does (bow, side_bow: within 0.002 mm).
- **The profile's curve: not found.** It follows the section's points and swings between them (bow: up to 0.06 mm where the facets are 0.0625 mm deep). Tried: cubic least squares with 1 to 16 even spans on six choices of data points (at best
  0.05 mm largest on bow, 0.16 on kink3); interpolation of the section's points, C2 and with local tangents (four kinds), parameters by the distances to the power -1 to 3. The best on one patch is not the best on the next (kink3: power 0.5 or
  local tangents, 0.006 to 0.016 mm in the mean; bow: none under 0.012), and on the two coarse meshes of 2026-12-25 none is clearly nearer than the bare section (0.12 mm). So Surfcore keeps the section itself.

Built: Max edge length counts for the edges, each direction by itself; until a value is set the mesh's own limit counts; columns also where the sides bend (before, only even steps: with 40 typed in an S along the flow was lost).
Distance of Alias' vertices from Surfcore's patch, 26 of the patches (twist_uneven was not measured before), old / new: mean 0.094 / 0.031 mm, largest 2.54 / 0.32 mm. No constant was fitted to these: 1.1 comes from the flat plates, the
0.3 % for a bend was there already for the sides. The other way round (Surfcore's vertices from Alias' patch) 0.021 / 0.022 mm.
Steps of the flat patch: all six rows of the table above as Alias.

What a user still sees different: other triangles where the mesh bends (Alias refines cell by cell, Surfcore whole rows and columns): bow 126 vertices, Alias 120; ridge 144 / 265; kink of 12 mm 180 / 502; with 40 typed in 18 / 61 on the bow. And Alias
forgets a typed value at the next start; Surfcore keeps it.
