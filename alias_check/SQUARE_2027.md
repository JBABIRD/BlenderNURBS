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
   - **New spans** (found 2026-12-27, history key `"rule_g2": "ALIAS2027B"`): in every span Alias looks at 12 places, 0/11, 1/11 .. 11/11, and nowhere else. First the angle: the span with the largest one over
     0.1 degrees is halved. Else the curvature square to the boundary, a of the surface and b of the neighbour: the span with the largest |a - b| / (|a| + |b|) over 0.1 is halved. (Of the larger one of both
     that is 18.2 %.) A change of sign between two places goes unseen. All 30 recordings without Explicit Control have Alias' knots, and every CV (0.00001).
     Histories with `"ALIAS2027"` (until v0.483.0) look at 20 places a span and take 10 % of the larger one.

   How it was found: `square_g2_spans_2027.json`. Six guesses that fitted all or nearly all of the eight older recordings had each its own pattern of knots written down beforehand (`notes/fin11_alias_wanted.md`); of set B (sign
   changes at twelve places) exactly 0.10, 0.45, 0.55 and 0.75 got a knot, the pattern of 0/11 to 11/11 and of no other. Set A put the limit between 14.8 and 19.0 % of the larger one; 10 % of the sum was
   the guess in between, and three more recordings (17.0, 17.8, 18.5 %) put it between 17.8 and 18.5 %. The eight older recordings, not used for it, all fit. The places change nothing on the G1 recordings.

   - **Blend Type Cubic and Influence** (recorded 2026-12-27, `square_g2_more_2027.json`, built under `"ALIAS2027B"`): change nothing beside a G2 boundary, also not with G1 on another one.
     **G0 Position** beside a G2 boundary keeps its CVs, as in 9. 14 of 14 such recordings with up to 10 new spans that Alias finishes (SQH 0, 2, 5 to 11, 14, 18 to 20, 24) are exact (0.00001);
     nothing was fitted for them.
   - **Where Alias gives up**: with two bent neighbours that do not agree in the corner (SQH 1, 3, 4: set A, 22FF, 2222, 12FF) Alias adds all its spans at the corners, says "maximum number of iterations" and
     leaves inner CVs up to 63 000 mm away. Surfcore adds as many spans, keeps the CVs in place (none beyond the inputs) and says that G2 is not reached.
   - **Open**: SQH 13 (A, G2 on 1, G0 Position on 2): the same number of spans, but Alias halves the last span each time and Surfcore first the one where both curvatures are near 0 (-0.0002 and 0.00002 per mm
     count as 100 % apart). Alias seems to leave very small curvatures out; one recording does not say below which size. 19 mm between the CVs, all from the other knots.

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
| SQ6 19 | C, 1 and 3 G2, blends 0.3 / 0.6 | 13 x 9 | not measured | 0.00001 (18 x 9 CVs until v0.483.0) |

"Before" is Surfcore's construction without the key, with Colinear as in the recording. In SQ7 9 and 10 the second CV row of the Free Boundary opposite an edge with Influence 2 is what differs. With
Alias' knots put in, SQ6 2, 8, 10, 12 are within 0.007 mm and SQ6 7 within 0.03 mm (trial program, not the add-on).

Alias sometimes puts one more span right at a corner (0.002 to 0.004 of the edge), in one of two equal runs; such cases are left out of the check.

## Not solved, or not built

- **G2 Curvature**: the rule for the CVs was found on SQ6 13, SQ7 0, SQ4 29, SQ7 14 and the ends of SQ6 19; SQ6 20, SQ7 15, SQ6 30 and the inside of SQ6 19 score it.
  Not recorded, so Surfcore keeps its own construction: G2 with Explicit Control below degree 5.
- **G2 with Colinear** (SQH 12, 15 to 17, 21 to 23, 25): recorded, the rule is not found, Surfcore keeps its own construction. What Alias' CVs say: the second row leaves exactly along the neighbour's own
  direction Y (S1 = b Y), and the second derivative has no part along the edge (S2 = b^2 YY + c Y), c such that the third CV keeps its place along Y. The size b is not the one of rule 7: it also gives way
  to the third row. A least squares guess with the weight 2/3 comes to 0.001 mm on SQH 23, but 0.03 to 0.05 mm on SQH 21, 22, 25 and 0.7 to 0.9 mm on set A, where it also adds other spans. Mixed G1 and G2 was only recorded without inner CVs.
- **Implied Tangent / Curvature**: recorded on set C (SQ7 3, 4, 5), whose edges are not planar; not evaluated. Surfcore needs a planar edge there.
- **Explicit Control on edges that do not fit the given knots** (SQ7 20): Alias' refitted edges are up to 2.0 mm from the ones by interpolation at the sites; Surfcore's own refit stays.
- Tangent Angle, Rebuild, Insert at Midpoint off, rational edges, edges of degree over 3, trimmed edges: not compared.
