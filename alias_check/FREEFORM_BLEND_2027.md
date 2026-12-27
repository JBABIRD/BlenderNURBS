# Freeform Blend in Alias 2027.1 (recorded 2026-12-06 over the Alias MCP)

Inputs (mm), built over the API like `t_profile_blend` in `dev/smoke_test.py`:
- `pb_floor`: bilinear, (0,0,0) (0,200,0) (100,0,0) (100,200,0).
- `pb_step`: bilinear, (160,0,40) (180,200,40) (260,0,40) (280,200,40) (edge x 160..180 slanted).
- `pb_prof`: cubic Bezier (100,100,0) (125,100,5) (135,100,35) (170,100,40).

Run by the user in the UI: **Freeform Blend** (Surfaces > Multi-Surface Blend flyout; prompt `ffblnd`;
meant as Profile Blend, the entry below it, so the profile curve was not asked for and not used), default
options as its control window shows them: Side 1 / 2 Continuity G1 Tangent, Blend Control Shape, Lock Shape
Controls on, Side 1 / 2 Shape 1.0, Modify Parameter on (Side 1 Parameter 1.0, Side 2 Parameter 0.0), Crown
Off, Explicit Control off, Flow Start / End Edge Align, Interior Free, Surface Type Multiple surfaces, Short
Edge Tolerance 0.01, Bezier off, Trim Type Automatic, Create History on. Picks: the floor edge x = 100, then
the step edge.

Result `Blend_srf` (history on): degree 2 along the edges (3 CVs) x 3 across (4 CVs), 1 span each way,
non-rational. CVs (x, y, z):

| along | floor edge | 2nd | 3rd | step edge |
|---|---|---|---|---|
| u0 | (100, 0, 0) | (124.037, 0, 0) | (135.963, 0, 40) | (160, 0, 40) |
| u1 | (100, 100, 0) | (126.9256, 100, 0) | (143.0744, 100, 40) | (170, 100, 40) |
| u2 | (100, 200, 0) | (129.8142, 200, 0) | (150.1858, 200, 40) | (180, 200, 40) |

Reading:
- Across: a cubic (Bezier) section. The tangent CVs lie in the surface's tangent plane, in the direction of
  the chord (other edge's point minus this edge's point) projected into that plane (the step's CVs move in
  pure -x although its edge is slanted, i.e. NOT perpendicular to the edge), at 1/3 of the full chord length:
  y = 0: chord 72.111, /3 = 24.037; y = 200: chord 89.443, /3 = 29.814.
- Along: the middle row is the average of the end rows (126.9256; the exact chord/3 at y = 100 would be
  126.874): the rows vary linearly; degree 2 presumably = edge degree 1 + 1 (linear length x linear edge).
- Moving an input's CV over the API (`set_cv_pos` + geometry-modified message + do_updates) did NOT rebuild
  the blend's history; each new case needs a run in the UI.

Surfcore v0.149.0 (`surfcore.blend_surface` = Rust `align::blend_surface`) on the same inputs:
- G1: degree 1 along x 3 across; same tangent directions, but ONE tangent length per side (Align's
  default beta, the mean): 26.9256 at both ends (Alias 24.037 / 29.814), i.e. up to 2.89 mm off at the
  ends, equal in the middle.
- Default continuity G2 (degree 5 across); Alias' default is G1 Tangent.

## Second case: a curved edge (same defaults)

Inputs: `ff_floor` degree 1 across (x) x 3 along (y), 1 span: v0 x = 0, edge CVs x = 100, 115, 115, 100 at
y = 400, 466.67, 533.33, 600 (z 0); `ff_step` = pb_step moved to y 400..600. Picks: the bulging floor edge,
then the step edge. Result `Blend_srf#2`: degree 3 along (4 CVs, 1 span) x 3 across:

| along | floor edge | 2nd | 3rd | step edge |
|---|---|---|---|---|
| u0 | (100, 400, 0) | (124.0370085, 400, 0) | (135.9629915, 400, 40) | (160, 400, 40) |
| u1 | (115, 466.667, 0) | (144.8753176, 466.667, 0) | (140.7039144, 466.667, 40) | (166.6666667, 466.667, 40) |
| u2 | (115, 533.333, 0) | (147.0536179, 533.333, 0) | (145.4448374, 533.333, 40) | (173.3333333, 533.333, 40) |
| u3 | (100, 600, 0) | (129.8142397, 600, 0) | (150.1857603, 600, 40) | (180, 600, 40) |

## The rule (both cases exact to 1e-6 mm)

- The edges are made compatible (the lower degree raised, knots merged); at least degree 2 along.
- Across: cubic for G1 / G1. Per CV column i: P1_i = P0_i + b_i D_i / 3, D_i the surface's cross-boundary
  derivative at the edge's CV i (so the tangent CVs follow each surface's own across direction, not the
  chord and not the edge normal).
- b at the edge's two ends: the chord (distance between the two edges' corresponding end points) / |D| there,
  so the tangent CV lies a third of the chord from the edge.
- Between: b runs linearly with the chord length along the edge's control polygon (floor: inner CVs at
  0.336067 of the polygon; Alias' b puts them at 0.336067; the straight step: 1/3, 2/3).

Surfcore v0.150.0 (Rust `align::blend_surface`, per-column b1 in `align_surface_inner`): both cases identical
to 1e-6 mm (Rust test `freeform_blend_like_alias`); default continuity G1 / G1 as Alias; smoke test
"Freeform Blend as Alias" through the operator.

Not compared: G2 / G3 sides (Surfcore keeps its Align rows there), Blend Control Shape values other than 1,
Modify Parameter, Flow options, Crown, trimmed or chained edges.

## The tangents' lengths and directions (Alias 2027.1, 2026-12-26)

The rule above (a third of the chord) came from parts whose tangents are parallel. Five more blends G1 / G1 with the defaults, on bicubic
plates 100 x 100 mm (CVs on an even grid, z of CV (u, v) = fa = 60 u (1 - u) + 20 v^2 - 12 u v, or fb = 12 + 14 u - 10 u^2 + 36 v (1 - v),
f2 = fb + 20 u). Picks: click both edges, then Build in the view.

| case | side A | side B |
|---|---|---|
| facing | x 60..160, y 150..250, fa, edge u1 | x 200..300, f2, edge u0 |
| away | the same plate, edge u0 (x 60) | the same edge |
| outer | x 300..400, fa, edge u0 | x 430..530, fb, edge u1 |
| trim | x 300..400, fa, trimmed at uv (.828,0) (.90,.33) (.80,.66) (.741,1) | x 430..530, fb, trimmed at (.257,1) (.32,.66) (.31,.33) (.25,0) |
| slanted | x 60..160, y 300..400, fa, trimmed at the line (.95,0) - (.5,1) | x 200..300, y 300..400, f2, edge u0 |

Lengths of the tangents (first CV to second), as a multiple of a third of the chord there; turn = the angle between the two tangents:
- facing: at the ends 1.029296 and 1.038711 on both sides = **1 / cos^2(turn / 4)**, the handles of a circular arc (parallel tangents: 1,
  the older cases). Between the ends b runs linearly as before (inner CVs within 0.012 mm of that).
- away, outer (a tangent points away from the other edge): 1.000000 at the ends, and all along the edge a third of the chord **there**
  (within 0.04 %, Alias' own fit), not linear.
- trim, slanted (a trim edge on a side): 1 / cos^2(turn / 4) at **every** point of the edge (within 5e-5).

Directions along a trim edge: at the two ends exactly along the trimmed surface's neighbouring edges (Flow Control's default Edge Align),
inside within 0.6 deg (trim) and 0.8 deg (slanted, the edge 24 deg from square) of the direction turned evenly between them. Surfcore went
square to the edge (12 deg off at the ends). The small rest inside was not solved (tried: the surface's own lines, parallel transport). A sixth case (trim edge a quarter arc from the edge
v0 to the edge u0) turns Alias' tangents over near the end (the last 2nd CV (60, 191.8) from (60, 245)) and folds the surface: 33 CVs along,
not a result to copy; Surfcore keeps an end square to the edge when the neighbouring edge hardly crosses it.

Structure: trim: degree 3 along, 4 even spans over the edge's length (edge 0.0079 mm and 0.034 deg off on A, 0.0009 mm and 0.008 deg on B);
slanted: 1 span. Surfcore: degree 5, fewest spans within the scene's tolerances (0.0011 mm, 0.024 deg on A).

Largest distance of Alias' surface from Surfcore's, before / after (mm): facing 0.153 / 0.003, away 0.041 / 0.005, trim 1.494 / 0.017,
slanted 2.877 / 0.043. In the core: `TangentLaw` in align.rs; new histories hold `"rule": "ALIAS2027"`, older ones keep the chord's third and
the rows square to a trim edge. That was for G1 on both sides only (G2 / G3: below). Flow, Modify Range, Form Factor
and Explicit Control (freeform.py) take the arc's length at the two ends too (facing with Explicit Control on: 0.0005 mm from Alias).

## G2 / G3, Shape, Form Factor, trim edges (2026-12-26, freeform_blend_2027.json: 39 cases)

Degree across max(3, gA + gB + 1) (G0 / G0: 1). Rule of the free rows (blendrule.py, rule key "ALIAS2027B"):
- Tangents that meet in a common corner, the shorter arm at least 0.9 of the arc's: conic handles k = 2 w / (2 w + 1), w = chord / (a + b).
  Both tangents toward the other side: chord / 3 / cos^2(turn / 4). Else chord / 3. One side G0: chord / 3 projected onto the tangent. Times Shape.
- Form Factor F: k = (gA + gB + 1) / 3 x 2 w / (F + 2 gA w), w = cos(half the turn); refused on S-shaped parts, as in Alias.
- Between the ends the handle's length runs linearly along the hull; along a trim edge every station has its own; a trim edge is degree 3 along.

Largest CV distance before / after (mm): G2 / G1 0.80 / 0.0006 to 0.067, G2 / G2 0.475 / 0.0008, G3 / G1 2.3 / 0.04 to 0.185, Shape other than 1
2.8 / 0.002, Form Factor and corners up to 0.5 / 0.03 or less, G2 at a slanted trim edge 0.12.
Open: the 4th CVs of G3 / G3 (0.64 to 0.72), the inner row of G1 / G0 (0.5; solved below), G2 at a trim edge (0.12). The Form Factor's ratio of handles is
exact only for a corner with equal sides.

## The rows between the ends (2026-12-26, worked out from the same 39 cases; rule key "ALIAS2027C")

- G1 row beside a natural edge: CV by CV. The derivative across the edge has CVs T_i on the edge's own knots, raised to the blend's degree; V_i = b_i T_i, b_i linear
  in the hull length up to CV i. That product of CVs is not the product of the functions: the tangents turn a little along the edge (0.4 mm in 45 on a2,
  a third less at degree 5: the term goes with 1 / degree).
- Then the tangent plane: when the row leaves it by more than about 0.03 deg (0.0287 kept, 0.0351 not), every CV moves along the surface's normal at the CV's
  Greville point (least squares). Spans are added after that; with edges of degree 1 (raised to 2) the product is made on the new knots.
- beta2 of G2 / G3 is multiplied CV by CV too. The G2 condition holds with the turned tangent (its mixed derivatives count).
- The third CV of a G3 side lies as far along the tangent as in a cubic whose handles have the arm of **each** point, not the linear one.
- The inner CV beside a G0 edge = edge point + tangent handle with the arm of **each** point + a third of the chord. This solves the row that was 0.5 mm off.
- With Form Factor the arms are those of each point (as before).

Largest distance of the surfaces, v0.474.0 / now (mm): G1 / G0 0.5 / 0.0006, G0 / G1 0.15 / 0.002, G3 / G1 0.19 / 0.10 (a1: 0.04 / 0.002), G2 / G1 0.06 / 0.015,
all others on natural edges without Form Factor under 0.01 (a1 G1 / G1: every CV within 1e-5). CVs: a2 G1 / G1 0.27 / 0.04, a2 G2 / G1 0.64 / 0.18.
Open: G3 / G3 (0.6 to 0.7: beta2 is raised on both sides so that both third CVs move by the same length, 0.81, 0.44, 0.94 and 0 mm at the four ends; what sets
it is not found; it is not a least sum of squared differences of any order), G3 / G1 where the tangents turn along the edge (0.10), trim edges with G2 (0.12).

## Flow Control (Alias 2027.1, 2026-12-27, freeform_flow_2027.json: nine blends between two edges with slanted side lines)

- Start / End **Default**: the edge that runs further is shortened to the foot of the other one's end (square to the shortened edge; Alias stops up to 0.018 mm from the exact foot). The
  handles lie along the chord of the two ends laid into each surface's tangent plane: square to the edge on the shortened side only.
- **Connect Ends**: nothing shortened; both handles lie in the plane through the chord and the mean of the two unit normals (0.0000 deg on both ends).
- **Edge Align**: along the surface's own lines, as before.
- Between the ends: the angle between handle and own line (about the normal) runs evenly from end to end in the edge's parameter; with Default at both ends every section takes the chord of
  its own points. The handles are as long as an arc's at every section (not linear along the hull, as with Edge Align at both ends). One least-squares fit; spans halved as before.
- G2: the second derivative keeps its part along the handle from the raised cubic and the surface's part along the normal; sideways in the tangent plane it is 0.
- **Interior**: Connect and Edge Align gave the same surfaces as Free (one natural edge on each side).

largest distance, mm | before | now
--- | --- | ---
Default, G1 (surface) | 0.91 | 0.018
Connect Ends (surface) | 1.34 | 0.0000 (every CV 0.0002)
Connect Ends / Default | 1.34 | 0.018
Default, G2 / G1 (surface) | 1.27 | 0.018
Connect Ends, G2 / G2 (every CV) | not measured | 0.0002
Default / Edge Align, G2 / G2 (surface) | 0.98 | 0.30

Worked out on Default and Connect Ends with G1 and Default with G2 / G1. Kept aside: Connect Ends / Default and Connect Ends with G2 / G2 fit whole; Default / Edge Align with G2 / G2
fits in degree, spans, edges and handle rows (0.001), but **not in the third CVs** (up to 1.5 mm, mostly along the handle at the Edge Align end): open. Degrees and spans are now
Alias' (before: up to two degrees more). History key `flow_rule`. G0 and G3 sides, trim edges, runs with Chain Select and edges beside a surface's point keep the old rule (not recorded);
Modify Range and Form Factor with these flows follow from the rule and are not recorded either. Between the ends G2 is as exact as the few spans allow (exact at the ends).
