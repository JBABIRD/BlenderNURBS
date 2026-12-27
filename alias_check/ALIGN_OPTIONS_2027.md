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
- Open: both edges curved in the same plane (the last two rows). Alias' points lie there 0.2 to 1.0 mm further along the edge than the plane says, nearly the same amount at all points
  of one edge; turning the slave about the chord does not explain it. Two more pairs were prepared for it (no result: Alias had stopped with a software error).
  In all three recordings one of the two edges also ends in a side closed to a point, and no pair without one and with both edges curved in the same plane was recorded: which of the two causes it is
  not known. The number of the slave's CVs matters too (4 and 6 CVs on the same two edges: 0.24 and 0.25 mm against 0.40, 0.29, 0.22, 0.27 mm). Further tried without success: the plane moved, turned
  or scaled, closest points, few Newton steps, least squares at many places, the master's direction across, a mean of the two edges' tangents, arc length in part.
  Recordings that would decide it: `notes/fin11_alias_wanted.md`.
- Observation, not built (at most 0.015 mm): with 4 CVs along and a curved master the aligned edge lies on the master's edge at the parameters 0.33 and 0.67, not at 1/3 and 2/3 (0.33003 / 0.66998,
  0.33001 / 0.66999, 0.3301 / 0.6699 on three pairs; "uneven", not used for it: 0.00003 mm off the master at 0.33, 0.0028 mm at 1/3). The plane across the slave still belongs to 1/3 and 2/3.
- **Several spans** (2026-12-27, calculated outside Surfcore, not built): the degree 2 slave with the knot 0.4, Explicit Control off, comes back with degree 3 and the knots 0.2, 0.4, 0.7. Its slave is
  refitted first: a cubic with the one simple knot 0.4 (its edge CVs at y 5, 15.3489, 39.50708, 71.46988, 95). From that curve the plane rule, the kept end tangents and least squares between give Alias'
  edge row within 0.0013 mm; the plane rule was not made from this recording. Not found: how Alias refits the slave (interpolation at the Greville parameters, uniform least squares and a few more are
  0.01 to 0.3 mm off), and the fit that keeps degree 2 with two spans (best try 0.025 and 0.14 mm on its two free CVs, against 0.20 now; two numbers are too few to choose a rule by).
- A slave's edge that bulges far (height 80 mm on 90 mm): the planes' cuts change their order and Alias folds the surface (edge CVs at x 0, 243, -153, 90). Surfcore takes the arc
  length there on purpose.
- **A side closed to a point as the end of the aligned edge**: Alias refuses G1 and G2 ("Align failed with error 2 (Math failure)") when the master's or the slave's edge ends in the
  point, G0 works. Surfcore builds G1 and G2 there. With the point at the far end G1 and G2 work in Alias too; the rows across agree with Surfcore's.

## Not built or not compared

U / V Degree and Spans of Explicit Control, Shrink to Fit, Proxy Display, Diagnostic; Align to a curve on surface with the
options (uses the same rule, not compared).
