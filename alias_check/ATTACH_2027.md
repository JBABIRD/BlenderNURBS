<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Object Edit > Attach for curves, Alias 2027.1 (2026-12-08)

Option box: Type Blend (default) / Connect, Position 0.1, Blend Bias 0.5 (greyed for Connect), Insert Spans (off),
Keep Originals (off), Chain Select (off). Prefs `mo_attach_mod_type`, `mo_attach_insert_pos`, `mo_attach_insert_knots`,
`mo_attach_keep_orig`, `mo_attach_chain_select`. Prompts: "Select first object to attach near attach location", then
"Select second object ...". The result keeps the first curve's name; the originals are removed.

Curves (cubic, mm, built over the API):
- a: (0,0,0) (20,20,5) (50,-10,0) (70,10,0) (90,0,0), knots 0 0 0 1 2 2 2 (2 spans);
- b: (110,5,0) (130,-10,0) (150,20,-5) (170,0,0), knots 0 0 0 1 1 1 (1 span), 20.6 mm from a's end.
Picked near a's end, then near b's start.

| run | knots | CVs |
|---|---|---|
| Blend (defaults) | 0 0 0 1 2 3 3 3 | (0,0,0) (20,20,5) (50,-10,0) (100,2.5,0) (150,20,-5) (170,0,0) |
| Blend, Bias 1 | 0 0 0 1 2 3 3 3 | (0,0,0) (20,20,5) (50,-10,0) (90,0,0) (150,20,-5) (170,0,0) |
| Blend, Insert Spans (Position 0.1) | 0 0 0 1 1.9 2 2.1 3 3 3 | (0,0,0) (20,20,5) (48.5,-8.5,0.25) (69,9,0) (100,2.5,0) (132,-7,-0.5) (152,18,-4.5) (170,0,0) |
| Blend, b moved to touch a ((90,0,0) first) | 0 0 0 1 2 3 3 3 | (0,0,0) (20,20,5) (50,-10,0) (90,0,0) (150,20,-5) (170,0,0) |
| Connect | 0 0 0 1 2 2 2 3 3 3 4 4 4 | a's 5 CVs, (96.666667,1.666667,0) (103.333333,3.333333,0), b's 4 CVs |

Rule (all runs exact):
- Blend: the last two CVs of the first curve and the first two of the second are replaced by one CV, Bias x (first
  curve's end) + (1 - Bias) x (second curve's start); one simple knot at the joint (C2), the second curve's knots
  shifted to start at the first's end. The shape changes near the joint, also when the curves touch.
- Insert Spans: first a knot into each end span at Position (a fraction of the span: 1.9 and 0.1), then Blend, so
  less of the curves changes.
- Connect: a straight span (CVs at thirds) between the ends, parameter length 1, full knots at both joints: the
  curves are kept exactly.

Not measured: other degrees (Surfcore drops (p + 1) / 2 CVs from the first curve and the rest from the second),
end spans of different lengths (Connect's span length 1 and the shift may depend on them), rational curves,
which ends are joined when picked elsewhere (Alias uses the pick location; Surfcore joins the closest ends),
Chain Select, Attach for surfaces.

The catalogue's earlier note (2026-11-11: touching 1-span curves gave 7 CVs with the joint knot kept) does not hold
for Blend in 2027.1 (that run was probably a plain C0 join, as Surfcore's Join Curves; not repeated).
Surfcore v0.191.0: `surfcore.curve_attach` (the palette's Attach for curves) with these options; Join Curves (C0,
the joint halfway) stays.

## Surfaces (2026-12-08): the curve rule on every CV row

Two bicubic one-span patches, CVs (30 i, 30 j, z) with z1 = [0 5 8 3] [4 12 10 6] [2 9 14 8] [0 6 10 5] (x 0..90)
and z2 = [1 4 9 4] [-3 4 9 4] [1 7 12 6] [0 3 6 2] (x 110..200), 20 mm apart; defaults (Blend); picked on the
facing edges (a pick must hit a drawn edge in wireframe). Result `at1_srf` (the first surface's name): u knots
0 0 0 1 2 2 2, 5 x 4 CVs: the first patch's rows x = 0, 30; a row at x = 100 with z 0.5 5 9.5 4.5 (the midpoints of
the two edge rows); the second patch's rows x = 170, 200. So Blend for surfaces is Blend for curves on every CV row
across the joint. Not measured for surfaces: Bias, Insert Spans, Connect, different knots along the edge.
Surfcore v0.192.0: `surfcore.surface_attach` with the same options (the closest edges are joined).

## Surfaces, Type Connect (2026-12-08)

The same two bicubic patches as the Blend test (A: x 0..90, B: x 110..200), Type Connect, A picked near its u = 1
edge, B near its u = 0 edge, both at v = 0.2: one surface "att_a", 10 x 4 CVs, u knots 0 1 1 1 2 2 2 3 (real knot
vector 0 0 0 1 1 1 2 2 2 3 3 3: each piece one unit), the connecting span straight with CVs at thirds between the
edge rows (row 4: (96.6667, y, z3 + (zB0 - z3) / 3)), A and B unchanged. Surfcore's attach_surfaces(..., "CONNECT")
gives the same CVs and knots (smoke test).

Picked at v = 0.5 on both edges (the middle) Alias reversed B in v and the connecting span twisted (rows 4 / 5 from
A's (90, 0) to B's (110, 90)): the pick points decide the orientation and the middle is ambiguous. Surfcore oriented by
the edges' corners (the untwisted result) until v0.488.0; since 2026-12-28 by the clicks, see "The clicks decide" below.

## Alias 2027.1, 2026-12-26: other degrees, weights, picks, surfaces

Units mm. Built in `curveedit.py` (`attach_curves`) and `surfedit.py` (`attach_surfaces`); check "Extend and Attach, Alias 2027.1".

- Curves of degree 1, 3, 4, 5, 6: as built before. Degree 2: the last two CVs of a and the first two of b become the midpoints (a[-2], E) and (E, b[1]).
- Rational: the rule works on homogeneous CVs (test: E = (596.66667, 368.33333), w 1.5). Alias multiplies E by its weight twice at degree 2 with end
  weights other than 1; that quirk is not copied.
- Different degrees: the lower one is raised as Bezier pieces (full inner knots). The ends nearer to the two picks are joined. Uneven spans are not scaled.
- Surfaces: Bias .3 (the row at 633 = .3 x 570 + .7 x 660); Insert Spans with Position .2 (knots 0 0 0 1.6 2 2.4 4 4 4, 7 rows); across the joint each surface's
  knots run over as many units as it has spans; along the edge the knots are normalised to 0 .. 1 and united, degrees raised (3 x 3 with 5 x 2 gives
  5 x 3). Exact in Surfcore now (before: other degrees or CV counts were refused, parameters not scaled).
- Not measured: Chain Select, Connect for uneven surfaces, picked edges for surfaces (Surfcore joins the closest edges).

## Picked edges, uneven knots, degrees along the edge, Chain Select (Alias 2027.1, 2026-12-27, extend_attach_b_2027.json)

- Surfaces: the edges that were PICKED are joined, wherever they lie (a V end with the far U end, a U start with the far U end: the
  surfaces are turned as needed). The result keeps U and V of the first surface; its picked edge decides whether the first one's
  parameters run on or are turned. Surfcore now joins the edge a click lay on (within 3 % of the way across); a click further inside
  keeps the closest edges, as before. Picking isoparms inside: Alias takes the nearer end.
- Along the edge the knots run over 0 .. the number of spans the FIRST surface has there (2 spans and 3 spans: 0 1.0811 1.3333 1.6216 2),
  not 0 .. 1. The lower degree is raised with as few knots as possible (a simple knot raised by one becomes a double one); before, Surfcore made
  every inner knot full (the same shape, more CVs). Across the joint the same, and an inner knot counts once per copy for the length of the
  parameter range.
- Type Connect with uneven knots on both sides: the shape of both surfaces kept, the span between as long in the parameter as the mean of
  the two end spans: Surfcore was equal already.
- Six results within 0.000001 mm. A seventh (picks at 0.4 along both edges, which run at a right angle to each other): Alias turns the second surface so
  that the ends nearer to the picks meet; Surfcore turned it so that the closer corners meet until v0.488.0 (now as Alias: seven of seven).
- Curves, Chain Select: no second pick is asked for when the chain has two or more curves; the run goes the way the picked curve runs, its curves are attached
  one after the other from its start (so a curve of higher degree later in the run raises what is there), and the result has the name
  of the run's FIRST curve (before: of the picked one). A curve without a chain waits for a second pick as usual. With surfaces Chain
  Select changes nothing. 1500 random pairs: nothing refused that was attached before, Connect keeps both shapes within 1e-12 mm.

## The clicks decide (built 2026-12-28, user decision)

Attach of two surfaces with a click on each: the ends of the two edges nearer to the clicks are joined, also when that twists the surface. A click in the middle
counts to the start of the first edge and to the end of the second one, so two clicks in the middle (0.5 / 0.5) turn the second surface round, as in the recording
above. Without clicks (scripts, a box) and on closed or point edges the closer corners meet, as before. Attach has no history: older results are not touched.
Not recorded, Surfcore's reading: a click further inside a surface (it keeps the closest edges) decides the orientation by its place along that edge, too.
