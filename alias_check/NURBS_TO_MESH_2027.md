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

Surfcore (unchanged): NURBS to Mesh copies the surfaces' display tessellation and welds within 0.1 mm; its
Tolerance option is the weld distance, not Alias' chordal tolerance. To match Alias it would need its own
tessellation with the 1 mm / 50 mm defaults (open; mesh tools have the lowest priority).
