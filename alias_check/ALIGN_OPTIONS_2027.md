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
- A point of the slave's edge goes to the same fraction of arc length on the master's edge: Position Influence 0. Influence 1:
  the same fraction of the master's parameter; between, linear.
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
| default, influence, partial, lock, blending, vector | 0.01 - 0.025 |
| Tangent Balance | 0.046 |
| Skew, the slave's ends / inner CVs of row 2 ("wild") | < 0.001 / 0.96 (along the surface) |
| G3, inner CVs of the third row ("wild") | 1.6 (the continuity itself is exact) |
| trimmed edge | 0.12 along the edge, gap to the master 0.0016 |
| degree 2, two spans: edge row / row 1 / row 2 | 0.16 / 0.25 / 0.40 |

A slave with very uneven CVs cannot follow the master's edge with one span: 0.13 mm and 3.9 degrees on "uneven", in Alias too.

## Not built or not compared

U / V Degree and Spans of Explicit Control, Shrink to Fit, Proxy Display, Diagnostic; Align to a curve on surface with the
options (uses the same rule, not compared).
