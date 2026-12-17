# NURBS to Mesh (Alias 2027.1, over the API, 2026-12-08)

UI option defaults (tool_option_defaults.json, Alias lengths in cm): Tolerance `mo_nurbsToMesh_tolerance` 0.1 cm =
**1 mm** (the chordal tessellation tolerance, not a weld distance), Limit Edge Length on with Max Edge Length
5.0 cm = **50 mm**, Merge Vertices on, Tessellate Shells on, Use Existing off, tess type 12 (not decoded).
`AlTessParams()` defaults: tolerance 0.01 cm, max edge length 0 (off), type 3, shells off; types Accurate / Fast.

Input `tm_cyl`: a quarter cylinder, radius 50 mm (rational quadratic in u, 3 CVs, middle weight sqrt(0.5)),
straight 100 mm in v (degree 1). `AlToolMeshFromNurbs(params, keep_existing False, shells True, merge vertices True,
keep originals True)`:

| tolerance | max edge | type | vertices | triangles | arc vertices (degrees) | v stations (mm) |
|---|---|---|---|---|---|---|
| 1 mm | 50 mm | Accurate | 35 | 48 | 0 21.6 33.18 45 56.82 68.4 90 | 0 25 50 75 100 |
| 1 mm | 50 mm | Fast | 21 | 24 | same 7 | 0 50 100 |
| 1 mm | off | Accurate | 14 | 12 | same 7 | 0 100 |
| 0.1 mm | off | Accurate | 34 | 32 | 17: 0 5.16 10.48 15.97 21.6 ... 90 | 0 100 |
| 1 mm | 20 mm | Accurate | 63 | 96 | same 7 | 0 12.5 25 ... 100 (8 steps) |

Observations:
- The arc is split at equal parameter steps (6 steps for 1 mm, 16 for 0.1 mm), not at equal angles. The largest
  chord's sagitta is 0.89 mm (1 mm tolerance) and 0.06 mm (0.1 mm): Alias splits more than the tolerance needs
  (4 equal steps would give 1.33 mm, 5 steps about 1.07 mm, so 6 is the first count within 1 mm; for 0.1 mm,
  12 steps give about 0.11 mm and 14 about 0.08 mm, yet Alias uses 16).
- The straight direction is split only for the edge length: 50 mm gave 25 mm steps with Accurate and 50 mm steps
  with Fast; 20 mm gave 12.5 mm steps. Not explained yet (halving to a power of two below the limit fits 20 mm but
  not 50 mm with Accurate).

## The halving rule (2026-12-17)
13 one-span surfaces meshed by Alias over the API (vertices: `nurbs_to_mesh_cells_2027.json`; smoke test "NURBS to Mesh
cells Alias"). The cells of the parameter rectangle are halved by this rule, which gives exactly Alias' vertices on 12 of the 13
(the cubic one: 51 of Alias' 58, two cells not explained):
1. A cell is halved in u (v) when the middle of one of its sides along u (v) is farther than the Tolerance from the middle
   of that side's chord, or when a side is as long as the Max edge length or longer (so 100 mm becomes 25 mm steps at 50).
2. A cell halved equally often both ways is also tested at its centre: the distance to the planes of the two triangles on
   either diagonal, the nearer plane for each diagonal, the larger of the two values. A cell halved more often one way is
   not tested at the centre.
3. A cell that fails the centre test is halved in the direction with the larger sag if that is enough, else (or when both
   sags are equal) both ways.

Tried and dropped: the centre's distance from the chords of the diagonals (fits two surfaces, not the others), always both
ways, the direction by side length, the sag at quarter points.
Fast: the window offers no edge length with it (help page), so Surfcore's Fast has no limit. The API's Fast with a limit of 50 mm
made steps of exactly 50 mm (table above), where Accurate halves once more; what the window's Fast does is not recorded.
Not compared: surfaces with several spans, trimmed surfaces, stitched shells, Merge Type Visualize.
