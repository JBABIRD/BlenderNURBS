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
corners. The area is the whole mesh, the faces selected in Edit Mode, or (Area: Pick in the view, 2026-12-17) triangles picked by Normal
Angle, Curvature, Brush or Lasso, then Build; with Auto Update the click builds at once, as measured below. The Curvature mode
(green where the mesh bends with at least the Minimum Radius Limit, 5 mm) follows the help page; how Alias measures the radius
is not known, Surfcore takes the curvature tensor of each triangle's vertex normals (radius 50 sphere: within 1 mm). Not compared: other degrees, areas with holes, Deviation Check.

## Handles, corners, degrees measured in Alias (2026-12-16, evening; numbers in surface_from_mesh_2027.json)
Mesh: the 120 x 80 rectangle of 2 mm cells. Max angle to normal 90 and one click selects the whole mesh; with Auto Update on that click builds at
once. CVs read over the API.

### Corner handles (Simple surface and Match mesh boundaries alike)
- A cross at each corner; the dragged / last one is yellow, the others green. Dragged with the left button; the distance between the cursor and
  the corner at the grab is kept.
- **Anywhere on the mesh**, also away from the border, in both modes. **No snapping** to vertices: dragged to 85.39, 40.57, 10.078 (on a facet).
- With the cursor beside the mesh the corner goes to the border point nearest the view ray (= nearest on the screen; the two cannot be told apart
  here, 0.1 mm).
- **Nothing is refused**: a corner dragged inside the triangle of the other three (19.7, 20.2) built a folded surface.
- Auto Update off: only the cross moves, the surface follows on Update.
- Match mesh boundaries with a corner inside: the two edges at it bulge towards the border and end in the corner (CVs in the json, "match_3x3_corner3_
  dragged_inside"); dragged along the border to (74.12, 80) the edge from (118, 0) does not run round the mesh's corner (120, 80) but cuts it
  ("..._on_border"). How these edges are weighted was not worked out.
- An L-shaped mesh: the corners are (2,0) (118,0) (118,40) (0,80); Simple ignores the missing part. A hole: the border corners as without it, the
  fit changes a lot (inner CVs about 10 mm away in x: Simple fits only where there is mesh); Match hardly changes.

### Plane handle (Theoretical surface)
- Drawn on the area's middle: a square frame with two arrows (U, V) and an arc between them, a small square in the middle.
- **Every part of it except the small square turns the plane about its normal**, with the left, middle or right button: the plane follows the
  direction from the middle to the cursor (arrow 60 px up at 91 px: 37.2 degrees in the plane, 33.4 on the screen). **Nothing tilts the plane**:
  there are no tilt handles (so Surfcore's Tilt U / Tilt V are its own).
- The rectangle is the area's extent in the turned axes, 5 % larger on every side. Turned, Alias' CVs are no longer evenly spaced in the plane (up to
  some mm off); in the unturned plane they are.
- A click on the small square: back to the untilted, unturned plane. A click on the mesh outside the handle selects the area again and rebuilds: back
  to the defaults as well. The two give heights that differ by up to 0.15 mm outside the mesh (another sampling).
- The corners matter here too: with corner 3 at (74, 80) before the change to Theoretical the far heights were up to 2.5 mm different.

### Corner rule (19 border shapes, corners_simple in the json)
The corners depend on the heights, not on the cells: 1 / 2 / 4 mm cells give 3 / 2 / 4 mm, the other diagonal, the cells' order and the position change
nothing; a flat mesh and one bulging down have exact corners; a tilted plane z = 0.2x + 0.1y has one corner 6 mm off.
**What fits**: the border vertex nearest (in space) to the corner of the border's bounding box along the world axes, taken at the box's GREATEST height.
That gives Alias' vertex for the corners (xmin,ymin), (xmax,ymin), (xmax,ymax) of 15 of the 19 shapes (the L misses it by 0.1 mm of
height; (xmax,ymin) of z = 0.002xy wants the lowest height; turned by 30 and 45 degrees: below) and for all four corners of the rectangles turned by 10 and 90 degrees and of the one bulging down.
**What does not fit**: the corner (xmin,ymax) wants the LOWEST height on most unturned shapes (exact corner there, where the greatest height would shift
it by 2 .. 8 mm), but the greatest on the ones turned by 10 and 90 degrees and bulging down. The rectangle turned by 30 degrees ((0,0) (120,0)
(120,80) (30,80) in its own axes; only the last is the nearest to its box corner) and by 45 degrees ((0,80) (10,0) (120,0) (110,80)) follow neither.
Not solved. Rectangle by rectangle the surface's u runs from (xmin,ymin) to (xmax,ymin).

### Degrees, Deviation Check
- 2 x 2 and 5 x 5 Simple, 5 x 5 Theoretical (knots five times -0.05 and 1.05 in Alias' form; CVs evenly spaced): CVs in the json. The surface corners
  do not change with the degree.
- Deviation Check (off): cyan combs on the mesh along U, labels `max=0.086` and `min=0.031` (mm, 3 decimals, black double arrow at the place; the
  min label was drawn in only one of the three displays looked at, the reason is not known). Extra options while on: Deviation scale 1, Deviation samples 25, Invert U/V off (combs along
  V). Samples count along the longer side, the other side gets them in proportion (25 -> 15 lines shown on 80 of 120 mm, 6 -> 2 lines of 4
  points): the samples on the surface's own edges, outside the mesh, are left out.

## Surfcore after these measurements (2026-12-16, night)
- **Edges of a Simple surface** (solved): the straight line between two corners, evenly divided, laid onto the mesh along the mean of the mesh
  normals at its two ends (not straight down, as Surfcore did): Alias' edge CVs within 0.1 mm (dragged corner 0.18) on the rectangle (degrees 3, 5), the quad, the hole, the
  dragged and the folded one; the mean of the normals along the whole edge fits as well (0.11 / 0.18), straight down misses by 0.7 mm.
  Where there is no mesh nothing is fitted (edges and inside).
- With Alias' corners, largest distance on the mesh / largest CV difference (mm); before in brackets: 2 x 2 0.08 / 0.27 (0.57 / 1.09), 3 x 3 0.09 / 0.19
  (0.57 / 1.11), 5 x 5 0.09 / 0.13 (0.57 / 0.65), quad 0.08 / 0.30 (0.48 / 1.09), dragged inside 0.08 / 0.30 (0.56 / 1.11), L 0.33 / 4.5 (0.72 / 1.3), hole
  0.10 / 10.7 (0.57 / 11.5; Alias' inner CVs slide along the surface there), folded 0.8 / 0.39 (before: refused). What is left is mostly
  that Alias' surfaces lie 0.05 .. 0.09 mm under the mesh at every degree; why is not known. With Surfcore's own (exact) corners 0.04 - 0.10 mm on the mesh.
- **Match mesh boundaries**: unchanged: 0.90 / 0.48 (largest / mean) on the rectangle, L 1.2, corner dragged along the border 1.0, inside 1.6 mm on the mesh. A division along the
  chord instead of the arc fits the sides beside shifted corners better (CVs 0.2 for 4.8 mm) and the dragged ones worse: not built.
- **Corners**: still the sharpest ones; of more than four like ones those nearest to the corners of the border's box (Alias' on the L). The shift by 0 .. 4 vertices is not
  built: no rule fits all 19 shapes.
- **Handles** as measured: corners anywhere on the mesh in both modes, the grab's offset kept, the last one yellow, folding allowed (only in Match the
  corners must keep their order along the border); every part of the plane's handle turns it, the small square sets it back. Tilt U / Tilt V stay as
  Surfcore's own options in the options window.
- **Theoretical**: heights within 0.24 mm of Alias over the 5 % margin (3 x 3 and 5 x 5), 0.09 mm on the mesh. Turned by 37 / 56 degrees 0.11 / 1.1 mm on the mesh: Alias'
  CVs are not evenly spaced then; not followed up.
- **Deviation Check**: combs along U (Invert U/V: along V), Deviation Samples 25 on the longer side, Deviation Scale, max and min; the combs' length on the screen and
  colours are not matched.
