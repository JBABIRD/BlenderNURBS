# Mesh Merge / Mesh Weld Vertices in Alias 2027.1 (2026-12-12)

Run through Alias' UI (palette Mesh > Mesh Partitioning > Mesh Merge, Mesh Cleanup > Mesh Weld Vertices);
meshes made with NURBS to Mesh from planar 10 x 10 mm bilinear plates (2 triangles, 4 vertices each),
read back over the Alias Python API.

## Mesh Merge
- Prompt: "Select meshes to be merged." (with meshes already picked when the tool starts: "Select meshes or
  press Merge."). A Merge button at the bottom right of the view; it is enabled once meshes are picked.
- Two meshes side by side (x 0..10 and 10..20 mm, the second moved 5 mm up in z by its transform):
  one mesh of 8 vertices and 4 triangles remains: no vertex is welded, the shared border stays doubled.
  The survivor keeps its own transform (z 5 mm), the other mesh's vertices are written in its space
  (local z -5 and 0). The other mesh is deleted.
- Which mesh survives: both runs kept the second mesh (mB, nB: the one created later, listed first in the
  Object Lister; also the moved one), with either pick order. Not separated further.
- Afterwards nothing is picked; the tool stays active.

## Mesh Weld Vertices
- Prompt: "Select meshes for which to weld vertices."; button "Weld Vertices"; no options in the defaults.
- One mesh of the two plates (8 vertices, the shared border doubled): 6 vertices, 4 triangles afterwards.
- Afterwards the mesh is no longer picked; the tool stays active.

## Surfcore
- Mesh Merge joins without welding (8 vertices), Mesh Weld Vertices merges the coincident ones (6): as Alias.
- Since v0.297.0 both leave nothing picked, as Alias (smoke test "Mesh Merge / Weld Vertices as Alias").
- Not compared: which mesh survives the merge beyond the two runs above; meshes with normals/colours.
