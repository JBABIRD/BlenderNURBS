# Edit > Duplicate > Mirror (Alias 2027.1, over the API, 2026-12-08)

`AlToolMirror` ("the model-tool interface for Edit > Duplicate > Mirror") with `AlMirrorOptions()` defaults: plane
XZ, reverse_normals None, merge_subdivs False, use_construction_plane False (world planes). The UI's defaults in
DefaultPrefs.json agree: `ao_mirror_reverse_normal` 0, `ao_mirror_merge_subdivs` 0 (`ao_mirror_plane` 1312,
`ao_mirror_type` 1300: codes, not decoded). Planes: YZ, XZ, XY; Reverse Normals: None, Reverse U, Reverse V, Swap UV.

Inputs (mm): `mi_srf`, degree 3 x 3, 4 x 5 CVs, knots u 0 0 0 0 1 1 1 1, v 0 0 0 0 1 2.5 2.5 2.5 2.5,
CV (i, j) = (10 + 30 i + 3 j, 20 + 25 j (+5 for i = 2), 4 i j mod 7); `mi_crv`, cubic, 1 span (knots 0 2),
CVs (10,20,0) (40,60,10) (80,50,5) (120,90,0).

Result: `mi_srf#2` and `mi_crv#2` (names: the original's with #2), identity transforms; every CV (x, y, z) became
(x, -y, z) at the same index; degrees and knot vectors unchanged. So the parametrisation is kept and nothing is
reversed: the mirror image's normals are the reflected normals turned round (a mirror changes handedness).

## Surfcore (v0.180.0)

New `surfcore.duplicate_mirror` (palette Object Edit, below the group box, "Duplicate > Mirror"): picked curves
and surfaces, Mirror Across YZ / XZ (default) / XY through the world origin, Reverse Normals None (default) /
Swap UV / Reverse U / Reverse V; copies named name#2, #3 ...; trims kept as they are (same parametrisation).
Smoke test "Duplicate Mirror Alias" against the CVs above.

Surfcore's Symmetric Modeling (`surfcore.mirror`, a different Alias tool) still reverses U; Alias' Symmetric
Modeling was not measured.

Not built: construction-plane mirroring, subdivision merge, mirroring of other object types (locators, meshes).
