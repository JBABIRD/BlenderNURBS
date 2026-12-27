# Align (surfaces), options: Alias 2027.1, recorded 2026-12-18

Built over the API, the tool itself driven in Alias (Align, its option box, the edges clicked), the CVs read back with
`get_cv_pos` while the tool was still open. Lengths in mm.

Test part: master bicubic, one span: x 100i/3, y 100j/3, z [5, -5/3, -5/3, 5][i] + [0, 2, 1, 4][j] i/3, aligned at x 100.
Slaves, degree 5 x 3, 6 x 4 CVs: "even" (108 + 20i, 5 + 30j, 12 + 3i + j), "uneven" (ys 5, 15, 55, 95, legs 14, 20, 24, 30),
"wild"; degree 5 x 2 with 2 spans (knot 0.4, ys 5, 20, 60, 95). All CVs of Alias are in `surfcore/tests/align_alias.rs`.

## Option box

Continuity G0 - G3 | Lock Position Row | Alignment Type Edge / Project | Vector, Tangent Balance | Blending, Partial |
Explicit Control, Position Influence (with a value, default 0) | Blending Options: Extra CV Rows, Blend factor | Explicit
Control Settings: U / V Degree, U / V Spans | Control Options: Auto Update, Create History, Continuity Check, Proxy Display,
Diagnostic. In the view: Start and End with their state, [Edge] on natural edges, [Skew] on trimmed ones.

## Rules found

- The slave keeps its degree and spans (Explicit Control on, the default). A slave of lower degree is not raised.
- Explicit Control off: the slave gets the master's degree along the edge if its own is lower, and every span is halved until
  it fits (degree 2, knot 0.4 -> degree 3, knots 0.2, 0.4, 0.7). Alias also rebuilds the rows that are not aligned then (up to
  0.12 mm along the edge); Surfcore keeps them exact, with a double knot where the degree 2 slave had a single one.
- Where a point of the slave's edge goes on the master's edge, Position Influence 0 (found 2026-12-27, see "Curved edges"): by a
  plane across the slave's edge. Influence 1: the same fraction of the master's parameter; between, linear. (Until then Surfcore took
  the same fraction of arc length; links without "planes" in their options still do.)
- One span along: the aligned rows pass through the wanted rows at the Greville parameters. Several spans: the rows keep their
  end tangents, least squares between.
- The tangent length across the edge is kept place by place; second and third derivative keep their component along the slave's
  own tangent.
- [Skew]: the slave's own direction projected into the master's tangent plane; the difference runs linearly along the edge.
- Tangent Balance: Start's factors on the master's derivatives along the whole edge (also second order).
- Partial: the master's edge is cut by the planes through the slave's corners that hold its side tangent and normal (not the
  closest points).
- Lock Position Row: the edge row stays, the other aligned rows are shifted with it (Partial greyed out).
- Blending: extra row i of n moves by (1 - i / (n + 1)) ^ factor of the last aligned row's shift.
- Vector: the aligned rows move along it only (Tangent Balance greyed out).

## Surfcore against Alias (largest CV distance, mm)

| Case | Off |
|---|---|
| default, partial, lock, blending, vector on "even" | 0.0001 - 0.0006 (by arc length 0.005 - 0.010) |
| default and influence 0.5 on "uneven", edge row / row 1 / row 2 | 0.005 / 0.007 / 0.028 |
| Tangent Balance, "even" / "uneven" | 0.0004 / 0.046 |
| Skew, the slave's ends / inner CVs of row 2 ("wild") | < 0.001 / 0.96 (along the surface) |
| G3, inner CVs of the third row ("wild") | 1.6 (the continuity itself is exact) |
| trimmed edge | 0.002 along the edge (by arc length 0.11), gap to the master 0.0001 |
| degree 2, two spans: edge row / row 1 / row 2 | 0.20 / 0.29 / 0.43 (by arc length 0.16 / 0.25 / 0.40): how several spans are fitted is still open |

A slave with very uneven CVs cannot follow the master's edge with one span: 0.13 mm and 3.9 degrees on "uneven", in Alias too.

## Curved edges (2026-12-27; align_pole_2027.json)

Domes (a side closed to a point), bent plates and straight plates against each other, one span, 4 x 4 or 6 x 6 CVs, gaps of 10 mm.

**Rule.** The slave is moved, turned (the shortest way from chord to chord) and scaled evenly so that the ends of its edge lie on the ends of the master's
edge. At the Greville parameters the plane that holds the slave's direction across the edge and its normal there is laid through the moved point;
where it cuts the master's edge, the aligned edge passes. Then the rows across as before.

| Slave's edge to master's edge | edge row off, mm | by arc length |
|---|---|---|
| dome's rim to a straight edge | 0.0001 | 6.67 |
| dome's side to a straight edge | 0.0001 | 7.21 |
| straight edge to a bent one | 0.004 | 2.10 |
| straight edge to a dome's side | 0.036 | 4.52 |
| dome's rim to a bent edge (planes of the two curves square to each other) | 0.016 | 8.53 |
| bent plate to a dome's side (two cases, 3 and 5 as degree) | 0.42, 0.93 | 0.59, 1.44 |
| dome's side to a bent edge | 1.6 | 4.21 |

- The rule was worked out on these eight pairs and four flat ones; the recordings of 2026-12-18 ("even", "uneven", the trimmed edge) were not used for it and score it (table above).
- Both edges curved in the same plane (the last two rows): solved later the same day, see "Two curved edges".
- **Several spans** (2026-12-27, calculated outside Surfcore, not built): the degree 2 slave with the knot 0.4, Explicit Control off, comes back with degree 3 and the knots 0.2, 0.4, 0.7. Its slave is
  refitted first: a cubic with the one simple knot 0.4 (its edge CVs at y 5, 15.3489, 39.50708, 71.46988, 95). From that curve the plane rule, the kept end tangents and least squares between give Alias'
  edge row within 0.0013 mm; the plane rule was not made from this recording. Not found: how Alias refits the slave (interpolation at the Greville parameters, uniform least squares and a few more are
  0.01 to 0.3 mm off), and the fit that keeps degree 2 with two spans (best try 0.025 and 0.14 mm on its two free CVs, against 0.20 now; two numbers are too few to choose a rule by).
- Same day, further recordings (D1 to D5, F1 to F5 in align_curved_2027.json), not built. Straight edges, spans kept: every CV stays (0.001 mm), Surfcore too. Explicit Control off, degree 2 with knot 0.4,
  CVs at 0, 15, 60, 90: a cubic with the knot 0.4 and the CVs 0, 9.8533, 38.0632, 70.0869, 90 (0.056 mm off the slave's own edge; it meets it at 0.1995, 0.4485, 0.748); least squares at 6 places comes
  within 0.018 mm, at any other number 0.02 to 0.03, at the Greville parameters 0.057. With knot 0.5, where the cubic could be exact, Alias is still 0.004 mm off. Degree 2 kept on a bent master (F5):
  Surfcore 0.53 mm off on the free CVs, plain least squares 0.48 to 0.68; Alias moves the CVs along the edge too (14.897 and 60.406 instead of 15 and 60).
- A slave's edge that bulges far (height 80 mm on 90 mm): the planes' cuts change their order and Alias folds the surface (edge CVs at x 0, 243, -153, 90). Surfcore takes the arc
  length there on purpose.
- **A side closed to a point as the end of the aligned edge**: Alias refuses G1 and G2 ("Align failed with error 2 (Math failure)") when the master's or the slave's edge ends in the
  point, G0 works. Surfcore builds G1 and G2 there. With the point at the far end G1 and G2 work in Alias too; the rows across agree with Surfcore's.

## Two curved edges (2026-12-27; align_curved_2027.json, history key "cubic")

43 pairs of edges in one plane (straight, bows of 5 to 40 mm, S-shaped, uneven, tilted by 2 to 14 degrees), one span, 3 to 8 CVs along, G0, Explicit Control on. New against the plane rule above:

1. **Ends that hardly differ are not turned.** a = the slave's edge from end to end, b = the master's. Over about 8 degrees between them (turned at 8.15, not at 8.05: the cosine 0.99 lies between) the slave is
   turned as above. Below: k = b.b / (a.b), r = b - k a; the edge point S(t) goes to m0 + k (S(t) - S(0)) + t r, its tangent becomes k S' + r, the direction across stays as it is.
   (Not from |b| / |a| nor from a.b / a.a: 0.4 to 2.5 mm off.)
2. **A cubic law.** The plane is laid at t = 1/3 and 2/3 only, whatever the number of CVs; the master's parameter u(t) is the cubic with those two values and the ends. So a slave raised to degree 4, 5 or 7
   gives the same edge as with degree 3.
3. With 4 CVs the edge meets the master at t = 0.33 and 0.67, at u(0.33) and u(0.67).

A side closed to a point has no part in it (Ppm, Pps as P within 0.02 mm).

| Edge row off, mm | links without the key | now |
|---|---|---|
| straight master, 3 to 8 CVs, tilted, uneven (30 pairs) | up to 10.2 | 0.0005 |
| both curved, 4 CVs (P, Pps, Pback, B1 to B4, Tb6, Tb7) | 0.0001 to 5.2 | 0.0001 to 0.011 |
| Ppm (master closed at one end) | 5.2 | 0.029 |
| Q (S-shaped master, nearly a fold) | 0.28 | 0.32 |
| held back: bent plate to a dome's side, dome's side to a bent edge, 4 CVs (sA, sC) | 0.42, 1.6 | under 0.05 |
| held back: "uneven" of 2026-12-18 | 0.0047 | 0.0005 |
| 6 CVs on a curved master (P5, Eb5) | 12.4, 11.4 | 0.97, 2.4 |
| 6 CVs on a curved master (sB) | 0.6 | 2.0 |

Used to find it: Ta and Tb for the first point, Ea, Eu and Tc3 for the second. P, Pback, sA, sC, B1 to B4 (the turn and the law), Tc0 to Tc2 and the recordings of 2026-12-18 only score it.

(The last two rows: solved in the next section.)

## More than four CVs, several spans (2026-12-27, later; history key "steps")

Pairs G1 to GA, H1 to Hg, K1 to K6 of align_curved_2027.json (in one plane, G0) and I1 to I8 (curved in space, G0 to G2). Explicit Control on. Alias does not solve for the edge, it steps towards it:

1. Start: the slave's own edge plus a cubic in the parameter t that brings it onto the master's edge at t = 0, 1/3, 2/3 and 1, at the master's parameters of the law above (exact in the slave's degree and
   spans).
2. Each inner CV has its place: where its basis function is largest, on a grid of 1/100 (degree 5: 0.2, 0.4 ...; degree 3 with a knot at 0.4: 0.2, 0.45, 0.75). One step: every inner CV moves by
   (closest point on the master's edge - the edge's point) at its own place.
3. 28 steps. If a place is then still more than about 0.0065 mm off, 28 more.

The steps get rid of the wave between neighbouring CVs only slowly; what is left of it is Alias' result (its edge 0.01 to 0.15 mm off the master). Largest distance of a CV of the edge row, mm:

| | links without the key | now |
|---|---|---|
| degree 5, one round: G1, G2, G7, G8, Hb, Hg | 0.09 to 2.4 | 0.0004 to 0.010 |
| degree 5, two rounds: G3, G6, H2, H7, Ha, Hc, Hf | 0.2 to 3.1 | 0.0025 to 0.053 |
| Hd (exactly at the limit: Alias stops after one round, Surfcore goes on) | 2.3 | 0.083 |
| **held back: P5, Eb5** | 0.97, 2.4 | 0.0022, 0.016 |
| degree 4: G4, H1, H6 / GA (strong S) | 0.04 to 1.3 / 4.6 | 0.013 to 0.025 / 0.19 |
| degree 6 to 9: He, G5 / G9, H3, H4, H5, H8, H9 | 0.10 to 0.12 / 0.4 to 1.9 | 0.001 to 0.009 / 0.05 to 0.18 |
| degree 3 with 2 or 3 spans: K3, K2, K6 | 0.8 to 1.6 | 0.015, 0.065, 0.20 |
| **in space, not used for the rule: I7, I3, I4 (6 CVs), I5, I6 (3 spans)** | 0.35, 1.15 | 0.009, 0.013 |

Open:
- Degree 6 and up: Alias seems to do 4 to 6 rounds in some pairs (then 0.001 to 0.02 mm); when it stops is not found.
- Degree 2 with 2 spans (K1, K4, K5, F5; 0.4 to 7 mm): Alias keeps the CVs beside the ends on the master's end tangents. No rule; Surfcore's way is unchanged.
- The second and third rows at G1 and G2 on edges curved in space (I1 to I6): 0.12 to 0.28 mm off with more than four CVs (0.33 before, 1.3 with 3 spans), 0.22 and 0.44 with four (unchanged). Alias' second row
  is tangent within 0.02 degree and keeps the length across to 0.3 %; its rule is not found.
- Explicit Control off: Alias puts the knots of D1 to D5 elsewhere (0.02 to 0.06 mm); not worked on. Position Influence above 0 keeps the way from before.

## Not built or not compared

U / V Degree and Spans of Explicit Control, Shrink to Fit, Proxy Display, Diagnostic; Align to a curve on surface with the
options (uses the same rule, not compared).
