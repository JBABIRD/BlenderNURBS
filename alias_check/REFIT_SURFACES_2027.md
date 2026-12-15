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

## Not compared

Refit Direction X / Y / Z, Smooth, Minimum Degree above the surface's degree, several surfaces at once, trimmed
surfaces. The option box opened by its command (`RefitSurfacesControlBox`) drew blank.
