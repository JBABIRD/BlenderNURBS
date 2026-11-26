# IGES B-rep shells from Surfcore, read in Alias 2027.0.1 (2026-11-26)

Surfcore 0.135.0 writes a shell (Shell Stitch) as an IGES B-rep when the export option **Shells as B-rep**
is on: vertex list 502, edge list 504 (model curves 126), per face a surface 128, loops 508 (edge uses with
(u, v) curves 126 that run along the edge's model curve) and a face 510, the shell 514 (form 1 closed, form 2
open), and around a closed shell a manifold solid 186. Turned faces (surface normal inwards) are written with
the surface reversed in u, so every face sits in its shell with orientation flag 1.

Test files (written by `dev/make_brep_testfile.py` and Surfcore's writer):
- `92_brep_shells.igs`: a 10 mm cube (six planes, two with their normals inside) and a can (a rational
  cylinder, one surface with its seam, and two square caps trimmed round, the bottom one facing inwards).
- `93_brep_open_box.igs`: the cube without its top.

Opened in Alias with Stage Editor > Open Stage ("Translation of ... succeeded"); Object Lister and
Information Window > Shell Geometry Info:

| Object | Alias type | Form | Faces | Open Edges | Num Boundaries |
|---|---|---|---|---|---|
| cube | shell | CLOSED | 6 | 0 | 0 |
| can | shell | CLOSED | 3 | 0 | 0 |
| openbox | shell | OPEN | 5 | 4 | 1 |

The objects carry the shells' names (406 form 15 on the 186 / 514); the cube's box is 0 .. 10 mm, the can's
20 .. 40 x -10 .. 10 x 0 .. 20 mm.

On the way: a first file had the can's two vertices 0.017 mm off the caps (the cut at the seam corner was
refined along the seam, then averaged with the cap's exact point); Alias then read the can with 2 faces (the
bottom cap dropped) while still calling it closed. Cuts at corners of a loop and cuts along a face's own
seam are no longer refined; the vertices are exact and Alias reads all three faces. Writing the
parameter-space curves in loop direction instead of edge direction did not change Alias' result (both are
accepted); Surfcore keeps OpenCASCADE's reading (along the edge's model curve, reversed with the use).

Not checked: Alias' own IGES export of shells (the Learning Edition exports only .wire; its preference
`mo_iges_atf_store_shell_type` = 1 is not documented), surfaces' orientation as shaded in Alias, and other CAD
readers.
