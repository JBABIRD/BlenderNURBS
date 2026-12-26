# Refit Surfaces in Alias 2027.1 (compared 2026-12-15)

Tool: Surface Edit > Refit Surfaces (command `RefitSurfaces`, option box `RefitSurfacesControlBox`), default
options (prefs `mo_refitsrfs_*`: direction 1, mindegree 1, smoothfactor 0.2, keep_originals 0, history 1,
autoupdate 0). Prompts: "Select surfaces to refit." (Accept), "Select target mesh.", "Select Build to refit
surfaces.", then "Change option and select Update or select Next".

## Set-up (mm)

- Plate `rf_plate`: bicubic, 1 x 1 span, CVs on the grid x = -30, -10, 10, 30 and y = -20, -20/3, 20/3, 20, z = 0.
- Mesh `rf_scan`: Alias' own mesh (AlToolMeshFromNurbs, tolerance 0.02 mm, max edge 1.5 mm) of a 12 x 8-span bicubic
  bump whose CVs sit at the Greville points on z = 6 cos(pi x / 60) cos(pi y / 40). The mesh is exactly a uniform
  grid of surface points, 4 x 4 per span (49 x 33 vertices, 3072 triangles; every vertex within 3e-7 mm of the grid
  point). A scripted AlMesh (AlMesh.create + AlMeshNode) was not drawn and could not be picked; the tessellated one
  is not drawn either but picks with a click where it is.

## Alias' result (in place, Keep Originals off)

```
row 0: (-30,-20,0) (-30,-6.66667,0) (-30,6.66667,0) (-30,20,0)
row 1: (-10,-20,0) (-13.04429,-11.25244,9.05121) (-12.99833,11.18957,9.10451) (-10,20,0)
row 2: (10,-20,0) (12.97453,-11.16600,9.10988) (13.05196,11.24485,9.05121) (10,20,0)
row 3: (30,-20,0) (30,-6.66667,0) (30,6.66667,0) (30,20,0)
```

Degrees and spans kept (3, 3, 1 x 1). Largest mesh-to-surface distance 0.674 mm.

## Rule found

- All boundary CVs keep their place. A fit with the boundary free (same pairing) moves them by about 1 mm.
- The inner CVs come from one least-squares pass. The surface is sampled on a parameter grid, and each sample is
  paired with its closest point on the mesh triangles. Pairing the samples this way pulls the inner CVs outward
  (x, y about 13 / 11.3 instead of 10 / 6.67), because under a slope the closest mesh point lies downhill.
- The usual fit does the opposite (mesh points onto the surface, iterated), which fits better: 0.195 mm max with
  the boundary fixed, CVs about 7 mm from Alias'.
- More passes drift away from Alias' CVs, so Alias does a single pass.
- Its slight asymmetry ((1,1) z 9.051 vs (1,2) z 9.105) comes from the triangles: quads split along the b-d
  diagonal (vertex (i, j), (i+1, j+1)) reproduce it. The a-c diagonal gives the mirrored pattern.
- The default direction (pref 1) is Surface Normal (closest points). Along Z the inner CVs would keep their x, y,
  and Alias moved them.
- Sample count: not found exactly. 7 ... 64 samples per side give 0.09 ... 0.24 mm CV differences, with no clear
  optimum. Surfcore uses 16 per span: 0.112 mm.

## Refit Direction Z Axis

The option window shows Refit Direction Surface Normal / X Axis / Y Axis / Z Axis, default Surface Normal. Opened
by its command (`RefitSurfacesControlBox`) it draws blank until the mouse moves over it. A fresh flat plate
`rz_plate` refit along Z Axis:

```
inner CVs (x, y unchanged): (1,1) 9.65972  (1,2) 9.57509  (2,1) 9.57509  (2,2) 9.65972
boundary CVs unchanged
```

The rule is the same as for Surface Normal, with each sample paired with the mesh point straight above it.
- 16 samples per span (Surfcore): all four inner CVs 9.6236, within 0.049 mm. 48 samples: 9.6166, which is
  Alias' mean.
- Alias' 0.085 mm spread between the diagonals comes from samples inside the triangles (b-d diagonals). Counts
  that put every sample on a mesh vertex give equal CVs.

## Smooth (Z Axis, fresh flat plates)

Smooth on, Smooth Factor f; inner CVs (x, y unchanged, boundary kept), mean of the four:

```
f    0 (off)  0.1      0.2      0.5      1.0
z    9.617    8.6702   6.5252   1.7823   0.26224
```

- The diagonal spread (0.085 mm without Smooth) shrinks to 0.005 mm at 0.1 and 4e-4 at 0.2.
- Changing the factor while the result is shown re-runs the refit from the original (same CVs as a fresh run).
- With four free CVs that move together, every fairness form acts on the same single mode, so the form of Alias'
  term is not found. The implied weight is not a power law, not an exponential and not f / (1 - f).
- Surfcore interpolates its second-difference weight in log-log through these points (0.433, 1.871, 17.33, 140.7
  on its scale, 16 samples per span): Alias' values at 0.2 and 0.5 come back.
- Not checked: Smooth on other shapes, with more CVs free.

## Minimum Degree (Z Axis, 2026-12-15)

A bilinear plate `rd_plate` (1 x 1 span, corners x -30 / 30, y -20 / 20, z 0) refit along Z Axis with Minimum Degree 3:
bicubic 4 x 4, knots [0,0,0,1,1,1]; boundary CVs at the raised plate's places (x -30 / -10 / 10 / 30, y -20 / -6.66667
/ 6.66667 / 20); inner CVs 9.65972 / 9.57509 / 9.57509 / 9.65972, the bicubic plate's Z Axis result to the digit: the
surface is raised exactly to the minimum degree, then refit. Surfcore does the same (smoke test).

## Refit Direction X / Y Axis (2026-12-26, refit_xy_2027.json)

The same plate and bump, tilted by 45 degrees about the Y axis (for X Axis) and about the X axis (for Y Axis), so that lines along the axis meet the mesh.

- Alias moves the CVs only along the chosen axis (the other two coordinates stay to 1e-4 mm), degrees and spans kept, in place. The inner CVs move by 7.0 to 19.8 mm.
- The rule is the one of Z Axis: each sample is paired with the mesh point on the line along the axis, either way, one least-squares pass.
- Surfcore (unchanged, 16 samples per span): X Axis within 0.108 mm of Alias' inner CVs, Y Axis within 0.158 mm. Other sample counts (8 to 64) give 0.06 to 0.18 mm, none is
  clearly right: the open point of the sample count, as above. The mesh was built again from the surface, its triangles were not read out of Alias.
- The inner boundary CVs, which Surfcore keeps exactly, move by up to 0.0013 mm in Alias. Reason not looked for.

## Not compared

Smooth on other shapes, several surfaces at once, trimmed surfaces. The option box opened by its command (`RefitSurfacesControlBox`) drew blank.
