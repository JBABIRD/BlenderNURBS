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
Maximum Permitted) and regions are built from the help page, not compared. Not built: the deviation map.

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
pixels; Lasso: points, then Select, with Select Visible Only. Not built: Hide / Unhide.

## Reverse Mesh Orientation
Reverse Component turns the clicked part only, Reverse Mesh all. The vertices stay.

## Mesh Reduce
75 x 50 mm bumpy height field, 651 vertices, 1200 triangles, Chordal deviation 0.05: 457 vertices, 812 triangles, deviation
0.049999, all kept vertices in place. Surfcore (since 2026-12-17 the vertices stay in place too; a vertex goes when no vertex
taken out ends up farther than Max Deviation from the new triangles): about half as many on a mesh of the same size (651 / 1200
-> 244 / 442, 0.0493 mm). How Alias measures the deviation is open; a test is asked for.

## From the help pages, not compared
- Mesh Collar: degree 5 x 3, one segment per border, Spans Per Segment, Width 25; Theoretical Intersection: degree 1 curves,
  Tangent line distance 20, Sampling factor 0.1; Edge Reconstruct: the rounding is taken out of the mesh, Surface edge distance
  10, Create Fillet with a Constant Radius or Chordal.
- Mesh Positioning: Transform Mode, Translate Direction, Rotational Axis, one pivot point or an axis of two (then Rotate Only),
  Feature Points (pairs in order; everything else ignored), several destinations, average / standard deviation / maximum.
- Cloud to Mesh: Vertex Tolerance 0 keeps every point; Grouping Tolerance is how far apart points of one cloud may be.
- Displacement Map to Mesh: Mesh Tolerance is the tessellation's distance from the surface before the displacement.
- Mesh Project Curve / Normal: degree 1 curves that follow their input; curves, isoparms and surface edges; along the view or
  a vector.
