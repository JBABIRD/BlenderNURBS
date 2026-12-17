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
A cell that is too long both ways is halved both ways at once (second part).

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

Trims, image files and surfaces curved both ways: next part. Not looked at: the triangles' diagonals.

# Second part: curved both ways, trims, image files (2026-12-17)

The tool also runs without its window: surfaces picked, `alias_api.execute("DispMapToMesh")`, stored options (Detail 40, 0.05 cm). Points without displacement: a chequer with both colours black.

## Curved both ways
Each cell has its two u sides and its two v sides tested (length, distance from the chord, turn); u is halved when one of the u sides fails, v when one of the v sides fails, both at once when both fail. No test of the cell's middle was needed.
Bicubic patches 150 x 90, CVs at x 0 50 100 150, y 0 30 60 90, z in rows along u; vertices predicted = Alias' vertices, none missing, none too many:

| z of the CVs | vertices | triangles | rule: both / u first / v first |
|---|---|---|---|
| 0 12 12 0, 6 30 24 4, -4 10 16 8, 0 2 0 6 | 2145 | 4096 | 0 / 0 / 0 wrong |
| 60 at the four inner CVs | 2583 | 4972 | **0** / 12 / 472 wrong |
| 60 at one corner | 2260 | 4315 | **0** / 7 / 600 wrong |

## Trimmed surfaces (flat 120 x 60, trims read from IGES, entity 144)

| trim | grid | vertices | triangles |
|---|---|---|---|
| round hole R 15 at (40, 30) | the whole surface, 64 x 32 | 2022 | 3777 |
| rectangular hole 50..70 x 20..40 | the whole surface, 64 x 32 | 2076 | 3908 |
| corner cut, u 0 .. 0.83 | 64 x 32 over u 0 .. 0.83 | 1525 | 2868 |
| rectangle 20..50 x 15..45 | 16 x 16 over it, cells 1.88 | 289 | 512 |
| triangle (12, 6) (108, 30) (12, 54) | 64 x 32 over its box, cells 1.5 | 1153 | 2144 |

- **The first cell is the uv box of the outer trim loop** (0.01 to 0.07 mm larger than the box), not the surface's domain.
- L in L / Detail stays the box of ALL CVs of the surface (30 x 30 rectangle: cells 1.88, limit 3; with its own size the limit would be 0.75).
- Along a slanted trim the border has a vertex where each grid line crosses the trim. Along a trim parallel to the grid the border has its own equal steps (1.875).
- Not known: how sqrt(|S_u| |S_v|) is scaled on a trimmed surface (whole domain or the box): only height 0 was used.

## Image files (`add_texture("displacement", "file")`, lower case; `set_filename`)
One repeat over the surface, values from 0 to 1.
- **Pixel column i lies at u = i / width, row r (from the top) at v = 1 - r / height, bilinear in between, wrapped round** (at u = 1 column 0 again, at v = 0 row 0). So no half pixel, and the picture's up is +v. 4 x 4 image: the 65 + 33 + 33 values
  looked at fit (e.g. 0.8113 at u 0, v 15/32; 0.8775 at u 1/16, v 1/4).
- Value = the 8-bit value / 255 as it is (60 gives 0.2353; not linearised).
- RGB: height = 0.30 R + 0.59 G + 0.11 B (read from a red / green / blue / white image: 0.3, 0.59, 0.11, 1).
- Square images (32, 64, 100, 128, 256, 512) and 64 x 48 are taken at the point, with no smoothing: a single white column gives 1 on itself and 0 beside it; at 512 px columns between the mesh's points are simply missed.
- **Images twice as long one way are blurred** (256 x 128, 64 x 32, 256 x 64 and upright): along the long side 0.7273 x the pixel just before the place + 0.0909 x each of one before it and two after it (the picture lies about 0.82 pixel off);
  across the short side 0.5 + 0.5 of two neighbours. Where between 4:3 and 2:1 that begins is not known. I would not copy it.

# Surfcore against this (2026-12-17)
- Curved both ways: the three patches' vertices (2145, 2583, 2260) and triangles are Alias', place by place; nothing had to be changed. Surfcore's extra tests of the cell's middle add no cell there (at Detail 1 to 10 not recorded).
- Trims: cells over the box round the trim loops, a side exactly as long as the limit is halved (Alias' box is a hair larger than the trim), the loop's own sides cut into 2, 4, 8 .. parts, a point at every cell side it crosses.
  Rectangle and triangle: the same vertices and triangles. Rectangular hole 2088 vertices (Alias 2076), round hole 2055 (2022), corner cut off 1553 (1525): **Alias leaves out some of the crossings with lines of constant u** that lie close to
  another point of the border; all crossings with lines of constant v are there. Seen: left out at 0.625 and up to 0.70 mm, kept from 0.716 mm on a side along u; on the slanted side kept at 0.47 and 1.01 mm after a point, left out at 0.55 mm before
  one. No rule found, so Surfcore keeps them all.
- Heights and images: Height > As Alias. The blur of 2 : 1 images is not copied.
