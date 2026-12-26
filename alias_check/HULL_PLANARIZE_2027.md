<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Surface Edit > Planarize Hull ("Hull Planarize"), Alias 2027.1 (2026-12-08)

Option window "Hull Planarize": Type Single (default) / U And V / All U / All V; Plane View based (default) / Best fit
/ User Defined; Project Vector Adaptive (default) / Closest point / Closest boundary; Check Deviation, Proxy Display
(off); with All U / All V also Include Edges (off). Prompts: Single "Select a hull to planarize.", All U "Select a
surface to planarize." (a click on the surface applies it at once).

Test surface (built over the API, mm): degree 3 x 3, 5 x 4 CVs, u knots 0 0 0 0 1 2 2 2 2, v one span, CV (i, j) =
(30 i + DX, 30 j + DY, Z) with Z = [[0,3,5,2],[4,9,12,6],[2,10,14,7],[5,8,9,3],[1,2,4,0]], DX =
[[0,2,-1,3],[1,-2,2,0],[-2,1,3,-1],[2,0,-3,1],[0,1,-1,2]], DY = [[0,-1,2,0],[2,1,-2,3],[-1,3,0,-2],[1,-2,1,2],
[0,2,-1,1]] (a first try without DX / DY changed nothing: its rows were already planar).

All U, Plane Best fit, Include Edges off: the CV rows at a fixed u (i = 1, 2, 3; each running along v) become planar
(to 1e-6); the boundary rows i = 0, 4 and every row's end CVs (j = 0, 3) stay.
- Project Vector Closest point: (1,1) (30.62028, 31.028, 9.03618) (1,2) (30.29166, 57.98175, 11.97641)
  (2,1) (61.24385, 33.00382, 9.88316) (2,2) (62.8317, 59.99736, 14.08064) (3,1) (89.41645, 27.98434, 7.57931)
  (3,2) (87.33302, 61.00894, 9.24008).
- Include Edges on (Closest point): the same, and the boundary rows too: (0,1) (0.2006, 29.08531, 1.86004)
  (0,2) (-0.45006, 61.97393, 5.3484) (4,1) (120.19802, 32.01269, 1.5508) (4,2) (119.19271, 58.99695, 4.10794).
- Project Vector Adaptive: the same planes, other points: (1,1) (30.61829, 31.15868, 9.07934) (1,2) (30.29384,
  57.88993, 11.88993) (2,1) (61.29106, 32.94982, 9.97993) (2,2) (62.81191, 59.99216, 14.03918) (3,1) (89.06176,
  28.16177, 8.06471) (3,2) (87.57169, 60.96427, 8.91067).

Rule (exact, 4e-6 mm on all ten CVs): the plane holds the row's two end CVs and is turned about their line to the
least-squares fit of the inner CVs (the smallest sum of squared distances); Closest point puts each CV straight onto
it. Adaptive moves the CVs onto the same plane along vectors not found (neither the plane normal nor one direction;
in one case the move's y and z are equal, in another y = 2 z).

Surfcore before v0.208.0 put all CVs of the surface onto one best-fit plane. v0.208.0: Type All U / All V / U And V,
Plane Best fit / View based (the plane through the end CVs along the view, not compared), Include Edges, Project
Vector Closest point (smoke test: the CVs above). Not built: Single (one picked hull), Adaptive, Closest boundary,
User Defined, Check Deviation. Not compared: U And V, All V (by symmetry the same rule), View based. The Alias options
were set back to Single, View based, Include Edges off, Adaptive.

Adaptive, tried offline (scratchpad): not the projection along the plane normal, the x axis (0.16 mm off), the line
through the neighbouring rows' CVs (0.23), the row's old best-fit normal (0.50) or the hull's local normal; its moves
have the closest-point move along the normal plus an in-plane part with no simple ratio. (Solved 2026-12-09, below.)

## Project Vector Adaptive: the rule (found 2026-12-09 from the data above)

Each CV moves onto the row's plane along one of its two hull legs across the rows, i.e. the line from the CV to its
neighbour in the previous or the next row (same j), of the hull before the tool: the leg nearest the plane's normal
(largest |cos| between leg and normal). All six inner CVs within 1e-5 mm (the precision of the recorded values):
(1,1), (1,2) along the leg to row 2 (cos 0.9986 / 0.9973 against 0.9754 / 0.9729 to row 0), (2,1), (2,2) to row 3,
(3,1) to row 2 (0.7540 against 0.6824), (3,2) to row 4 (0.7083 against 0.6750); e.g. (1,1) moves (2.618, 0.159,
0.079) = 2.618 / 33 x (33, 2, 1), the leg to (2,1). Legs of the moved rows would be about 1e-3 mm off, so Alias takes
the original hull. Surfcore v0.223.0: Project Vector Adaptive (now the default, as Alias) / Closest point; a boundary
row (Include Edges) has one leg only (not compared), a leg parallel to the plane falls back to the closest point.

## Closest boundary, and Include Edges with Adaptive (Alias 2027.1 UI, 2026-12-09)

Same test surface, All U, Best fit. (Clicks on the surface's top edge picked it without applying; the bottom edge
near the origin applied at once. After resetting the CVs over the API, call update_draw_info, or the tool works on
the old hull.)
- Closest boundary, Include Edges off: (1,1) (30.610612, 31.200816, 9.602449) (1,2) (30.293929, 58.206796,
  11.638106) (2,1) (61.291059, 32.949817, 9.979927) (2,2) (62.811915, 59.992163, 14.039184) (3,1) (88.973008,
  27.867485, 8.198773) (3,2) (87.57169, 60.964269, 8.910674).
- Closest boundary, Include Edges on: the same inner CVs, and (0,1) (-0.210525, 28.82996, 2.489879) (0,2)
  (-0.322976, 61.917936, 5.143611) (4,1) (119.815378, 31.847146, 2.229282) (4,2) (119.277198, 58.982675, 3.956688).
- Adaptive, Include Edges on: the inner CVs as Adaptive with edges off, the boundary rows as above.

Rule (all within 5e-6 mm): Closest boundary moves each CV along its hull leg toward the nearer boundary row: row 1
toward row 0, rows 2 (the middle of five) and 3 toward row 4. A boundary row (Include Edges) moves along its only,
inward leg, with Adaptive and with Closest boundary. Surfcore v0.224.0: Project Vector Closest boundary; smoke test
for both. The options were set back to Single, View based, Include Edges off, Adaptive.

Surfcore v0.243.0: Type Single on the hull picked in Edit Mode (Pick > Hull), the row's rule as All U / All V (surfedit.planarize_one). Not compared with Alias' Single (Alias was not available; its prompt "Select a hull to planarize.").

Alias help (2012 "Enhancements to Planarize Hull", 2024 palette reference): with Type Single, Shift picks hull lines on several surfaces and all go onto the same plane; Iterations (only for U and V, default 1 = mo_hull_planarize_iterations) repeats U and V; Check Deviation shows the maximum deviation with the proxy; Proxy Display draws the original hull in green; User Defined is not described. Surfcore v0.244.0 builds the common plane through the first line's first and the last line's last CV (not compared) and Iterations.

## Type Single, Plane View based, Project Vector Adaptive: Alias' defaults (Alias 2027.1 UI, 2026-12-15)

The test surface built again (`hp_srf`, CVs and hulls shown), perspective camera eye (60, -140, 160), view point
(60, 45, 8), up along z (mm). The option window (HullPlanarizeControlBox) showed Single / View based / Adaptive, Check
Deviation and Proxy Display off. A click on the hull segment between the CVs (1, 2) and (2, 2) picked the row at v
index 2 (Information Window: CVs hp_srf.u1v2 ... u3v2, "5 picked cvs") and planarized it at once; on screen the row
then lies on one straight line. Result (the other CVs and the row's end CVs unchanged):
(1, 2) (31.262216, 53.019957, 11.446662), (2, 2) (62.298464, 50.529269, 12.596929), (3, 2) (87.612192, 54.265888,
8.795936).

Rule (exact, 0 within the 1e-6 mm printed): the plane holds the row's two end CVs and the camera's view direction
(eye to view point; not the line to the eye: through the eye it misses by 0.3 mm), and Adaptive moves each CV along
its hull leg to the neighbouring row nearest the plane's normal (here the leg to v index 1 for all three: |cos| 0.71
/ 0.74 / 0.65 against 0.49 / 0.42 / 0.48). Surfcore's planarize_row did so already; v0.397.0 makes View based the
Plane default (it was Best fit) and adds a smoke check. Surfcore's view direction is the 3D view's axis (Blender's
perspective views look along it as Alias' camera does).

## Plane User Defined (Alias 2027.1 UI, 2026-12-15)

A construction plane made over the API from three space points (0, 0, 10), (100, 0, 20), (0, 100, 40) mm
(AlConstructionPlane.create: the first two give its x axis, z = x cross (third - first)), set with Set Construction
Plane (`SetConstPlane`: the plane picked first, then the command; a click on the plane's square in the view, the
Object Lister does not take it; the lower left then reads "Construction Plane: InfinitePlane"). While it is set, the
API's world positions read in the construction plane's frame (the CVs were set in world coordinates and converted
back). Hull Planarize, Type Single, Plane User Defined, Adaptive (prompt "Select a hull to planarize or a
construction plane."): a click on the hull at v index 2 picked it, a click on the plane's square applied it. Result
in world coordinates (end CVs kept, the other rows unchanged): (1, 2) (31.00759, 75.367175, 9.02277), (2, 2)
(60.505426, 77.462017, 9.634496), (3, 2) (88.136327, 69.806533, 7.295509).

Rule (exact: the five CVs coplanar within 5e-7 mm): the plane holds the row's end CVs and its normal is the
construction plane's normal made perpendicular to the end CVs' line (the plane through them nearest to parallel to
the construction plane); Adaptive as before (here each CV along its leg to v index 3: e.g. (1, 2) moved 0.496 of
(-2, 35, -6)). Surfcore before v0.397.0 put Single's hull onto the construction plane itself and All U / V rows onto
parallel planes through the middle of their end CVs (both moved the end CVs); v0.397.0 uses Alias' rule for both
(smoke checks). All U with User Defined did not apply in this session (the surface and the plane were picked, in
both orders, and the CVs stayed), so All U / V are not compared; they use the same per-row rule.

## Several hulls, U And V, Single with Best fit (Alias 2027.1, 2026-12-26, hull_planarize_2027.json)

Bicubic plates of one span, clicks by posted messages. Within 1e-6 mm of Surfcore: Single, Best fit, Adaptive on two rows of one surface; U And V (U
first, 1 iteration), All V (Best fit, Adaptive); Single along U with Closest boundary.
- A second hull added with the middle button (Alias' add) is planarized on a plane of its own, from the hull as the first one left it; no common plane.
- Not measured: Shift + click, which the help describes as "all onto the same plane" (a posted click carries no Shift).
