# Displacement Map to Mesh (Alias 2027.1, 2026-12-17)

Set up over the API: a Blinn shader, `add_texture("displacement", "Ramp")` (value = height: 0 at v = 0, 1 at v = 0.5, 0 at v = 1), assigned to surfaces; the tool run from its option box with Go, the meshes ("fromDispMap")
read over the API. Options: **Mesh Tolerance (cm) 0.05 = 0.5 mm**, Displacement Detail 40. The catalogue's "Tolerance 0.05 mm" is wrong by the unit. All lengths below in mm.

## What Displacement Detail means

**A cell is halved while one of its sides is longer than L / Detail, L = the longest side of the box around the surface's CVs.** Not quads per direction, not per span. The start is one cell per span, so along one span there are 1, 2, 4, 8 ... cells.

| surface (flat, Detail 40) | spans | L / 40 | cells in Alias | cell |
|---|---|---|---|---|
| 120 x 60 | 4 x 1 | 3 | 64 x 32 | 1.875 x 1.875 |
| 120 x 60 | 1 x 1 | 3 | 64 x 32 | 1.875 x 1.875 |
| 120 x 60 | 3 x 1 | 3 | 48 x 32 | 2.5 x 1.875 |
| 240 x 120 | 1 x 1 | 6 | 64 x 32 | 3.75 x 3.75 |
| 100 x 100 | 1 x 1 | 2.5 | 64 x 64 | 1.5625 |
| 100 x 10 | 1 x 1 | 2.5 | 64 x 4 | 1.5625 x 2.5 |
| 100 x 60, spans 30 + 70 | 2 x 1 | 2.5 | 16 + 32 by 32 | 1.875, 2.1875 x 1.875 |
| 70 x 30 | 1 x 1 | 1.75 | 64 x 32 | 1.094 x 0.9375 |
| 170 x 50 | 1 x 1 | 4.25 | 64 x 16 | 2.656 x 3.125 |

Detail 10: 120 x 60 gives 16 x 8, 100 x 100 gives 16 x 16, 30 + 70 gives 4 + 8 by 8. Each picked surface has its own L.
L is the CV box's and not the surface's: a bulge of height 112.5 with CVs up to 150 keeps cells with 3.57 long sides and halves those with 3.77 (150 / 40 = 3.75; 112.5 / 40 = 2.81).
Cells are halved one by one: a trapezoid (100 at the bottom, 40 at the top, 60 high) has 64 cells across up to y = 20.6 (by the vertex count; the joining triangles reach 22.5) and 32 above; cells of different size are joined by triangles without gaps (1473 vertices, 2784 triangles).
Not known: whether a cell longer both ways is halved in u first or both ways at once.

## The grid before that (Mesh Tolerance)

Seen with Detail 1. A cell is also halved while
- the surface is farther from the side's chord than Mesh Tolerance, measured **square to the chord** (0.05: 0.0489 stays, 0.0512 is halved; the distance middle to middle that NURBS to Mesh uses would be 0.11 for both), or
- its side turns by more than about 30 degrees: single arcs at Mesh Tolerance 10 mm: 58 and 59 degrees give 2 cells, 59.7, 60.3, 61, 62 .. 70 give 4, so the limit for a cell lies between 29.5 and 29.85 (acos 0.87 = 29.54?); or
- it is the whole surface and turns by more than 11.2 .. 11.7 degrees (3 .. 11.2 degrees: 1 cell; 11.7 .. 59: 2) (acos 0.98 = 11.48?).

`displacement_rule.py` has these rules for one curved direction; cells along u, all ten right:

| Tolerance, Detail | quarter circle R 50 | bulge (0,0) (0,150) (60,150) (60,0) | flat, uneven CVs 0 10 40 100 |
|---|---|---|---|
| 0.5, 40 | 78 | 90 | 58 |
| 0.5, 10 | 20 | 26 | 15 |
| 0.5, 1 | 8 | 18 | - |
| 0.05, 1 | 32 | 50 | - |

The displacement plays no part: a chequer texture gives the same cells as the ramp (2145 vertices / 4096 triangles, 1473 / 2784). Alias' help says so too.

## The height

**point = S(u, v) + 0.1 x value x sqrt(|S_u| |S_v|) x N**, with u and v running 0 .. 1 over the whole surface, S_u and S_v the derivatives at that very point, N = S_u x S_v normalised. So the same texture is higher on a larger surface and
higher where the parameter runs faster.
- Every vertex of two meshes within 1e-6 mm: the trapezoid (1473) and the uneven one (1003). On the two-span surface the column on the knot takes the derivative of the span BEFORE it (3.165 mm otherwise); the rest agrees within 1e-6.
- Peaks: 120 x 60 8.485, 240 x 120 16.971, 100 x 100 10, 100 x 10 3.162, 70 x 30 4.583; quarter circle 5.756 and bulge 6.0, along the normal.
- Chequer (4 x 4 repeats, white / black): 1 and 0, on the borders between fields the mean.
- Where the 0.1 comes from (a constant or a setting) is not known; the textures had their defaults (RGB Mult 1, Offset 0).

Not looked at: trimmed surfaces, file textures, surfaces curved both ways, a twisted one, the triangles' diagonals.
