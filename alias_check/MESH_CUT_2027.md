# Mesh Cut (and Mesh Project Curve) in Alias 2027.1 (2026-12-12)

Run through Alias' UI (palette Mesh > Mesh Curves > Mesh Project Curve, Mesh Partitioning > Mesh Cut, Top view);
inputs made over the API, results read back over the API (mm).

Inputs: `mc_mesh`, a 40 x 20 mm plate tessellated by NURBS to Mesh: 4 vertices (0,0) (40,0) (40,20) (0,20), two
triangles 0-1-2 and 2-3-0 (diagonal (0,0)-(40,20)). `mc_line`: a degree 1 line from (20,-5,10) to (20,25,10).

## Mesh Project Curve
- Prompts: "Select meshes to project onto." (Go), then "Select curves to project, or select projection vector or
  enter vector." (Go).
- Result: a group `meshProjGrp` (with history) holding `meshCrv`: degree 1, 3 CVs, 2 spans, (20,20,0) (20,10,0)
  (20,0,0): clipped to the mesh border, a vertex where it crosses the triangles' diagonal; it runs from y 20 to 0
  (the line ran from y -5 to 25).

## Mesh Cut
- Prompts: "Select a mesh to cut.", "Select a curve-on-mesh.", "Cut the mesh or select more curves." (Cut button).
- After Cut: `mc_mesh` has 10 vertices and 6 triangles; the vertices (20,0) (20,10) (20,20) are doubled (a seam):
  2 components in the one mesh. `meshCrv` and its group `meshProjGrp` are deleted.
- Then: "There are 2 components. Select components to subset the mesh." with Keep / Discard / Divide buttons
  (enabled once a component is clicked). The left component (x 0..20) clicked:
  - Divide: a new mesh `subset` with the picked component (5 vertices, 3 triangles, x 0..20); `mc_mesh` keeps the
    rest (5 / 3, x 20..40).
  - Keep: `mc_mesh` keeps only the picked component (5 / 3, x 0..20).
  - Discard: the picked component is deleted (`mc_mesh` 5 / 3, x 20..40).
  Afterwards nothing is picked and the tool starts again ("Select a mesh to cut.").
- Option (defaults): Intersect History on (mo_mesh_cut_intersect_history 1); not varied.

## Surfcore (v0.298.0)
- Mesh Cut deletes the curves it cut along and leaves nothing picked; run from the palette it continues with the
  components step (click components, Shift+click un-picks, Keep / Discard / Divide buttons at the bottom right,
  Enter: Keep, Esc: leave them); Divide makes a new mesh named `subset` (`subset#2` ...).
- Smoke test "Mesh Cut as Alias": the case above, numbers as Alias.
- Not compared: Intersect History; curved meshes; several meshes at once; Mesh Project Curve's output (Surfcore
  keeps its own curve on mesh, not checked against `meshCrv`).
