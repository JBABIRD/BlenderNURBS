<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Trim edges as inputs of the surface tools, Alias 2027.1 (2026-12-26)

Two bicubic plates 100 x 100 mm, 1 span, CVs on an even grid, read from an IGES file with exact cubic trim curves in uv:
- A: x 300..400, y 150..250, z of CV (u, v) = 60 u (1 - u) + 20 v^2 - 12 u v; trim curve (.828,0) (.90,.33) (.80,.66) (.741,1), kept towards u = 0.
- B: x 430..530, z = 12 + 14 u - 10 u^2 + 36 v (1 - v); trim curve (.257,1) (.32,.66) (.31,.33) (.25,0), kept towards u = 1.
Edge lengths 102.604 and 101.614 mm. Freeform Blend on the same part: FREEFORM_BLEND_2027.md.

## Skin
Degree 3 x 1, knots 0 .339556 1 along. CVs (A, B): (382.8,150,5.69664) (455,150,14.25) / (385.2448,161.20534,4.67102)
(457.03734,161.20534,17.08963) / (386.60444,194.20534,4.42544) (461.33956,194.20534,22.63367) / (377.99662,227.5449,12.08865)
(459.8608,227.5449,19.97561) / (374.1,250,18.78476) (455.7,250,14.30101).
- Rule: each edge in its **trim curve's own parameter**, the true edge interpolated at the Greville points (Alias' CVs met within 8e-6 mm). While an
  edge is more than Curve Fit Distance (Construction Options, 0.01 mm) off, a knot goes to the Greville point on the peak of the distance (3 t = .3395558
  here, one span 0.0423 mm off, two spans 0.0047 mm). Both edges get the same knots.
- Tolerance bracketed with the heights scaled: 0.0089 mm off: 1 span; 0.011 mm: 2 spans.
- Surfcore: the edge by its length, even spans (4): Alias' surface 0.045 mm away. The trims are kept as points in uv without the trim curve's
  parameter, so Alias' knots cannot be reproduced. Left as it is.

## Rail (n1 from A to B at y = 150, the two trim edges as rails) and Square (n1, B, n2, A)
n1 (382.8,150,5.69664) (400,150,25) (435,150,30) (455,150,14.25); n2 (374.1,250,18.78476) (400,250,35) (435,250,30) (455.7,250,14.30101).
- Both 3 x 3 with the same 13 rows: here the edges go in by **length**, each with knots of its own: A .112737 .247728 .410207 .585743 .776733, B .22705
  .394131 .578681 .775794, merged. Each edge curve is within 0.0004 mm of the true edge (0.0026 mm against the evaluated length).
- The rule for the knots was not found (tried: curvature, turning, sagitta, fourth derivative per span).
- Surfcore: the edges by length with 4 even spans: Alias' surfaces 0.0064 mm (Rail) and 0.0062 mm (Square) away. Unchanged.

## Tube Flange and Fillet Flange on edge A (defaults)
- tube_srf 5 x 5, flange_srf 5 x 1, knots along 0 5.130207 10.260415 (the edge's length in cm, 2 even spans); Fillet_srf / Flange_srf the same
  with 0 4.964749 9.929497.
- Surfcore: the same degrees, 1 span; Alias' surfaces 0.0141 / 0.0146 mm (tube / flange) and 0.0185 / 0.0187 mm (fillet / flange) away. Unchanged.

Not compared: closed trim edges, Skin with crown on trim edges, G1 / G2 continuity of Rail and Square to a trimmed surface. Surface Fillet takes
surfaces, not edges, in Surfcore; a trim edge as its input was not tried in Alias.

## Closed trim edges in Skin and Rail (Alias 2027.1, 2026-12-27, closed_trim_edges_2027.json)

Two flat plates, one sloping 0.2, each with a round hole cut by a fillet to a cylinder: the edges a circle and an ellipse, both starting at the cylinder's seam.
- Alias takes the closed edge as one pick ("trimEdge") and builds one closed surface, starting at the edges' own start, not twisted. Skin 3 x 1 with 32 spans whose joints are double knots: the trim curves'
  own. Rail (one generation curve, two rails, defaults) 3 x 3 with 47 spans, the knots of both edges united; every surface begins and ends on the generation curve.
- Surfcore: Skin 3 x 1, 10 even spans, 0.012 mm away, rulings at the same places (0.12 mm along the edge). **Rail ran the second rail the other way round: 26.8 mm off, crossed.** At the seam a closed rail's
  parameter is 0 as well as 1, and the way was read from that. Now read from the shape (`orient_rails`): 3 x 3, 10 spans, 0.019 mm away. Older links that were crossed are put right when they are built again.
- Not compared: one closed rail alone, holes whose edges start at different places, a closed edge beside an open one.
