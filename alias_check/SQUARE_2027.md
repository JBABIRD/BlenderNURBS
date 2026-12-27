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

10. **G2 Curvature, Blend Type Linear** (2026-12-27, history key `"rule_g2": "ALIAS2027"`): the net has degree 5 both ways, the inner knots of cubic edges three times. The second CV row is as in 3.
   The third row is moved along the neighbour's normal until the second derivative across has the neighbour's curvature in that direction. Sites: the breaks, 1/5, 2/5 and 4/5 .. of the first
   and last span, 1/5 beside a triple knot on both sides.
   - **Beside a Free Boundary** its second and its third CV go, before anything else, where the G2 boundary needs them, and the Coons patch is built between the boundaries as they are then (as in 9.).
   - **A CV that two boundaries set** is the mean of both (G1 and G2 mixed as well).
   - **Inside**: as in 5., from the third row: times (1 - i / min(n - 5, 11))^3, i rows further in than the third. Beside a Free Boundary two CV rows stay as in the Coons patch.
   - **New spans**: while the angle is over 0.1 degrees, the span with the largest angle is halved, then the one with the largest relative curvature difference, over 10 %. At how many places Alias
     looks at the curvature is not known. Surfcore takes 20 a span: this number was chosen so that 7 of the 8 recordings without Explicit Control get Alias' knots, six of which need no new
     span at all; it is a stand-in, not a rule. SQ6 19 gets five spans more than in Alias; with Alias' knots put in, its CVs are Alias' (0.00001).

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

| SQ6 13, 15, SQ7 0, SQ4 28, SQ6 20, SQ4 29 | G2: B 1; A 1; C 1; B 1 and 3; B 1 and 2, blends 0.3 / 0.6; B all | 6 x 6, 11 x 6, 12 x 9, 6 x 6 .. | SQ6 15: 4 x 4 of degree 3; the others not measured | 0.00001 |
| SQ6 30 | B, 1 and 3 G1, 2 and 4 G2 | 6 x 6 | not measured | 0.00001 |
| SQ7 13, 18, 14, 15 | A, Explicit degree 5: G2 on 1; 1 (2 x 1 spans); 1 and 2; all | 6 x 6, 7 x 6 | not measured | 0.0001, 0.00002, 0.0001, 0.0001 |
| SQ6 19 | C, 1 and 3 G2, blends 0.3 / 0.6 | 13 x 9 | not measured | 18 x 9 CVs |

"Before" is Surfcore's construction without the key, with Colinear as in the recording. In SQ7 9 and 10 the second CV row of the Free Boundary opposite an edge with Influence 2 is what differs. With
Alias' knots put in, SQ6 2, 8, 10, 12 are within 0.007 mm and SQ6 7 within 0.03 mm (trial program, not the add-on).

Alias sometimes puts one more span right at a corner (0.002 to 0.004 of the edge), in one of two equal runs; such cases are left out of the check.

## Not solved, or not built

- **G2 Curvature**: when Alias adds a span for the curvature (10. above). The relative difference has no limit where the curvature across the boundary changes its sign, and there Alias added spans on set A
  (0.125 and 0.1875 for a sign change at 0.134) and none on set C (at 0.126), nor on B. Tried without success: 2 to 32 places a span, limits of 5, 10 and 20 %, an absolute limit, a floor under the
  curvature, mean, Gaussian and principal curvatures. The rule for the CVs was found on SQ6 13, SQ7 0, SQ4 29, SQ7 14 and the ends of SQ6 19; SQ6 20, SQ7 15, SQ6 30 and the inside of SQ6 19 (Alias' knots put in) score it.
  Searched again on 2026-12-27, not found. 232 ways to place the samples (even with and without the ends, Gauss, Chebyshev, 3 to 32 a span; 15 to 65 over the whole edge), three measures (second
  derivative across as in 10., normal curvature square to the edge, mean curvature) and limits of 5, 10 and 20 %, chosen on SQ6 15 alone, the other seven recordings held back. Normal curvature square to
  the edge, 10 %: 46 of 232 fit SQ6 15, 37 the other seven, 2 all eight (by chance 7 would). 20 %: 11, 110 and 8 (by chance 5). The other measures: none fits all eight. So those that fit all eight
  (9 Gauss points a span at 10 %; 0/11 to 11/11 of a span at 15 to 30 %; others) are what so many tries give by chance, not a rule; only two of the eight recordings have a span that was added for
  the curvature. The code keeps its 20 places a span. Fifteen to twenty small recordings would decide it: `notes/fin11_alias_wanted.md`.
  Not recorded, so Surfcore keeps its own construction: G2 with Blend Type Cubic, with Colinear, beside a boundary at G0 Position, Explicit Control below degree 5. Mixed G1 and G2 was only recorded without inner CVs.
- **Implied Tangent / Curvature**: recorded on set C (SQ7 3, 4, 5), whose edges are not planar; not evaluated. Surfcore needs a planar edge there.
- **Explicit Control on edges that do not fit the given knots** (SQ7 20): Alias' refitted edges are up to 2.0 mm from the ones by interpolation at the sites; Surfcore's own refit stays.
- Tangent Angle, Rebuild, Insert at Midpoint off, rational edges, edges of degree over 3, trimmed edges: not compared.
