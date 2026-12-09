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
