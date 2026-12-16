# Surface From Mesh (Alias Learning Edition 2027.1, measured 2026-12-16)

Alias' option window: Creation mode Simple surface (default) / Match mesh boundaries / Theoretical surface; U / V
Degree 3 / 3; Smooth off, Smooth factor 0.2; Selection mode Normal Angle (3 degrees) / Curvature / Brush / Lasso;
Auto Update off; Deviation Check off; Create History and Create Metadata on.

Test meshes (z = 0.3x(1 - x/120) + 0.1y(1 - y/80) + c xy, mm): a 120 x 80 rectangle of 2 mm cells (c = 0.0002), a
skewed four-sided area of 50 x 36 cells with corners (0,0) (110,-10) (90,75) (15,60) and a disc of radius 40 (20 rings
x 48), both c = 0.002. Each area was selected whole. The CVs are in `dev/smoke_test.py` (SRF_FROM_MESH_ALIAS).

## What Alias builds
- Every mode: one untrimmed surface `srf_from_mesh`, 3 x 3, one span.
- **Simple surface**: four corners on the border, joined by edges that are straight seen from above and lie on the
  mesh. On the disc: the inscribed square (corners on the diagonals).
- **Match mesh boundaries**: the same corners, the edges fitted to the border between them.
- **Theoretical surface**: the area's bounding rectangle along the world axes, 5 % larger on every side; knots -0.05 and
  1.05; the CVs evenly spaced in the plane, the heights fitted to the mesh. Arrows and an arc turn the plane.
- **Corners**: near the sharpest corners, not always on them: the rectangle's lower corners were one vertex beside
  ((2,0) and (118,0)), the skewed area's (6.6,-0.6) and (91.1,70.3) up to three vertices. The rule is not known.
- **Smooth**: every row and every column of CVs is smoothed by itself, its ends kept: the distance moved is traded
  against the second differences with the weight 5.36 x factor^2, and both moves are added. Within 0.0002 / 0.003 /
  0.03 mm of Alias at factors 0.1 / 0.2 / 0.5 (where CVs move by up to 8 mm).

## Surfcore (v0.417.0, quicksrf.py) against Alias, with Alias' corners
| area, mode | surface distance max / mean (mm) | from the mesh: Surfcore / Alias |
|---|---|---|
| rectangle, Simple | 0.57 / 0.10 | 0.05 / 0.09 |
| rectangle, Match | 0.90 / 0.47 | 0.11 / 0.97 |
| skewed, Simple | 0.35 / 0.07 | 0.08 / 0.09 |
| disc, Simple | 0.14 / 0.05 | 0.01 / 0.07 |
| rectangle, Theoretical | 0.09 / 0.04 | 0.002 / 0.09 |
| skewed, Theoretical | 0.36 / 0.04 | 0.002 / 0.09 |

Surfcore lies closer to the mesh; Alias' fit seems to smooth a little. Surfcore puts the corners on the sharpest
corners. The area is the faces selected in Edit Mode (Alias' selection modes are not built). Not compared: other degrees, areas with holes, Deviation Check.

## Manipulators (v0.421.0, meshman.py; not compared with Alias)
Recorded of Alias: the corners can be dragged on the mesh; arrows and an arc turn the Theoretical plane. Not recorded,
so Surfcore's own choice:
- **Corners**: Simple surface: anywhere on the mesh (beside it: the border point nearest on the screen), the four stay a
  convex figure seen along the normal. Match mesh boundaries: on the border, the order kept. An undragged corner stays
  exactly where the tool put it. Kept in the mesh's own coordinates: they follow a moved mesh; on a changed mesh they
  go to its nearest point.
- **Plane**: the arc turns the plane about its normal (Turn), the red arrow lifts its U side (Tilt U), the green one its
  V side (Tilt V), applied in this order to the world plane nearest to the area; the rectangle is the area's own one in
  the turned plane, 5 % larger. A plane on which the area would stand on edge (over 80 degrees) is refused.
To compare in Alias: what each arrow turns, whether the corners snap to vertices, whether a Simple corner can leave the
border.
