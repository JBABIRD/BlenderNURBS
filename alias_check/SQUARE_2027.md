# Square in Alias 2027.1

Recorded on 2026-12-26 in Alias Learning Edition 2027.1 (Surfaces > Swept Surfaces > Square), through its API and messages posted to its windows. Inputs, options, knots
and CVs: `square_2027.json` (58 surfaces). Three holes between four surfaces, about 40 mm wide (sets in the json; T and V were added on 2026-12-27, see rule 9): A one-span cubic edges, corners with
compatible tangents; B the same kind from one-span surfaces, very little to correct; C edges with inner knots at 0.4, at 0.55, at 0.4 and 0.7, and none. The rules were
found on A and B and scored on C and on other options.

The defaults of the window: all boundaries Free Boundary, Blend Type Linear, 1-3 and 2-4 Boundary Blend 0.5, Influence 1.0 (shown with Cubic only), Max. New Spans 10,
Insert at Midpoint on, **Colinear off on every boundary**, Rebuild off, Explicit Control off (degree 3, 1 span). Surfcore's defaults are the same since v0.481.0 (Cubic and Colinear on
before; with G2, Surfcore's own construction, the isoparms are lined up first and left free only where that does not reach the curvature).

## Rules (built, history key `"rule": "ALIAS2027"`, module `squarerule.py`)

1. **Free Boundary and G0 Position**: a Coons patch on the joined knots of opposite edges; its blending function is a cubic. Blend Type and Influence change nothing.
2. **Boundary Blend** b: the blending function is a cubic from 0 to 1 with the slopes m and 1/m at its ends and 1/2 at b (the rule of Rail's Gen. Blend); b
   counts from boundary 1 (or 2) and is held within 0.17 .. 0.83.
3. **G1 Tangent**: the derivative across the boundary is taken at the sites (the breaks, 1/3 of the first span, 1/3 before the end of the last span; for a degree p: p - 1
   further sites), its part along the neighbour's normal is taken out, and the second CV row is interpolated through that. All boundaries from the same state; the CV that two
   rows share is the mean of both.
4. **New spans**: where the angle along a boundary is over 0.1 degrees, the span with the largest angle is halved (one knot per boundary and pass, at most Max. New Spans),
   and 3. is done again on the refined net.
5. **Inside, Linear**: the CVs from the third row on are the Coons patch plus what the second rows were moved by, times (1 - i / min(n - 3, 11))^3, i rows further in,
   n the number of CVs that way. The four contributions are added.
6. **Inside, Cubic**: the sum of the cubic Hermite lofts between 1 and 3 and between 2 and 4 (positions and derivatives across from the net's border), less the
   bicubic patch they share: W + i13 (V - W) + i24 (U - W), i13 and i24 the Influence values. A boundary without a continuity counts with 1.
7. **Colinear** (one boundary): in 3. the derivative is laid onto the neighbour's own direction across the edge, not only into its tangent plane; the CV shared with a boundary that is not
   colinear comes from the colinear one. Ticking Colinear on a second boundary made Alias start the tool again, without a surface: not measured. Surfcore takes the mean there.
8. **Explicit Control**: 3. and 5. once on the given knots, no spans added.
9. **Neighbours that leave the tangent plane** (sets T and V: 2 to 78 degrees off it): before anything else, the second CV of a boundary at Free Boundary beside a G1
   boundary is put into the tangent plane as in 3. (Colinear: 7.), and the Coons patch is built between the boundaries as they are then. A boundary at G0 Position keeps
   its CVs: the corner stays out of tangent and takes the new spans, up to Max. New Spans. Numbers: `BOUNDARY_FREE_2027.md`.

## Distance to Alias' CVs (mm)

| case (json) | set, continuity, options | Alias' CVs | Surfcore before | now |
|---|---|---|---|---|
| SQ3 18 | A, 1 G1, Linear | 6 x 4 | 8 x 4 CVs | 0.00001 |
| SQ3 19 | A, 1 and 2 G1 | 14 x 14 | 10 x 4 CVs | 0.00001 |
| SQ3 23 | B, all G1 | 4 x 4 | 0.088 | 0.00001 |
| SQ4 33 | C, 1 and 3 G1 | 10 x 5 | 3.06 | 0.00001 |
| SQ4 34, SQ6 0 | C, 1 and 2 G1; all G1 | 15 x 15, 19 x 20 | 12 x 10, 20 x 13 CVs | 0.00001 |
| SQ6 4, SQ6 5 | A all G1, C 1 and 2 G1, Cubic | 20 x 19, 15 x 15 | 18 x 18, 12 x 11 CVs | 0.00001 |
| SQ7 11 | A, all G1, Cubic, Influence 2 / 2 | 20 x 19 | error | 0.00001 |
| SQ7 9, SQ7 10 | A, 1 and 2 G1, Cubic, Influence 2 / 1, 1 / 2 | 14 x 14 | 11 x 10, 21 x 5 CVs | 0.23, 0.30 |
| SQ7 12, 19, 21, 16 | B, A, A, A, G1, Explicit 1 x 1, 3 x 2, 3 x 2 (degree 3), 1 x 1 (degree 5) | as set | 0.14, 2.03, 2.03, 7.1 | 0.00002, 0.00001, 0.00001, 0.0001 |
| SQ8 22, SQ8 27 | A, 1 (and 3) G1, 1 Colinear | 6 x 4, 8 x 4 | 4 x 4, 9 x 4 CVs | 0.00001 |
| T6, T7 | T, 1 G1, others Free / at G0 Position | 4 x 4, 14 x 4 | not measured | 0.00001 |
| V0 to V7 | V, G1 on 1; 1, 3; 2; 1, 2; 1; 1; 2, 4; 1, 3, 4, others Free or (V4, V5, V7) at G0 Position | 7 x 5 to 23 x 15 | not measured | 0.00001 |
| V8 to V10 | V, Cubic, G1 on 1; 1, 2; 2, 4 | 7 x 5, 14 x 15, 4 x 8 | not measured | 0.00001 |
| V11, V13, V14 | V, 1 G1 and Colinear: Free, G0 Position, Cubic | 7 x 5, 14 x 5, 7 x 5 | not measured | 0.00001 |
| SQ8 26, SQ8 25 | A, 1 and 2, all G1, 1 Colinear | 8 x 14, 16 x 21 | other CVs | 2 x 0 and 2 x 1 spans fewer than Alias |
| SQ6 10, 12, 2, 7, 8 | C, all G1, blends 0.3 / 0.6, Cubic, Influence 0.5 / 1.5 | 21 x 21, 22 x 20, 20 x 21, 20 x 22, 20 x 20 | other CVs | one to three spans fewer (below) |

"Before" is Surfcore's construction without the key, with Colinear as in the recording. In SQ7 9 and 10 the second CV row of the Free Boundary opposite an edge with Influence 2 is what differs. With
Alias' knots put in, SQ6 2, 8, 10, 12 are within 0.007 mm and SQ6 7 within 0.03 mm (trial program, not the add-on).

Alias sometimes puts one more span right at a corner (0.002 to 0.004 of the edge), in one of two equal runs; such cases are left out of the check.

## Not solved, or not built

- **G2 Curvature**: degree 5 x 5 (inner breaks three times). Recorded: 14 cases in the json. Found for one boundary without new spans (exact on SQ6 13, SQ7 13 and SQ7 18): sites are the breaks and 1/5, 2/5
  .. of the first and last span (1/5 and 4/5 of a span between triple knots); the second row as in 3.; the third row is moved along the neighbour's normal until the second derivative across
  has the neighbour's curvature, after the movements the two end CVs need for that were blended linearly along the edge and laid into the tangent plane. Open: when a span is
  added (the angle alone does not explain it, a relative curvature limit of 10 % fits SQ6 15 and not SQ6 19 and 20), the corners between two G2 boundaries, and the inside. Surfcore keeps its own construction
  (Align's core) for a Square with a G2 boundary.
- **Implied Tangent / Curvature**: recorded on set C (SQ7 3, 4, 5), whose edges are not planar; not evaluated. Surfcore needs a planar edge there.
- **Explicit Control on edges that do not fit the given knots** (SQ7 20): Alias' refitted edges are up to 2.0 mm from the ones by interpolation at the sites; Surfcore's own refit stays.
- Tangent Angle, Rebuild, Insert at Midpoint off, rational edges, edges of degree over 3, trimmed edges: not compared.
