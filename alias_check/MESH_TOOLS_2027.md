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
Surfcore's results are within 0.0001 mm of Alias' in every case. Not built: Restrict, the deviation map, regions.

## Mesh Boundaries
Pick a mesh, then a boundary and Extract, or Extract All: curves `boundary`, degree 1 through the border's vertices in the
triangles' direction, closed by the first vertex again, knots 0, 1, 2 ... Surfcore extracts all.

## Mesh Hole Fill
Alias fills the hole clicked; Fill All was not tried. Taut: 6 triangles between the border's vertices, the same six in
Surfcore. Faired: 4 new vertices, 14 triangles. Surfcore also makes 4 and 14 (vertices 1 / sqrt 2 of the mean border edge
apart on a patch following the mesh round the hole); Alias' four lie within 0.08 mm of it.

## Mesh Intersect
"Select meshes or surfaces to intersect.", Go after each of the two sets. Two meshes: the same curve twice, `meshCrv`, once
per mesh, each in a group `isect`: degree 1, knots 0, 1, 2 ..., a CV at every triangle edge of either mesh it crosses; a closed
loop repeats its first CV. An open one had its last point twice (not copied). All 17 points of an open and 22 of a
closed crossing agree with Surfcore's within 0.005 mm. A mesh and a surface: a polyline on the mesh and a degree 3
curve on surface; the ends agree within 0.05 mm, the polyline's points follow each program's own tessellation. A mesh and
a surface together in one set: only the mesh was intersected. Not built: history.

Not compared: results of Reduce, Stitch, Repair, NURBS to Mesh, Subset, Reverse Mesh Orientation.
