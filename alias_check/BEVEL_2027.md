<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Surfaces > Planar Surfaces > Bevel, Alias 2027.1 (2026-12-08)

Option box: Sides Single / Double (default), Corner Type Arc (default) / Line, Front Cap and Back Cap (on), Bevel
Width 1 mm, Bevel Depth 1 mm, Bevel Extrusion Depth 10 mm, Keep Originals (on). Prompt "Select curves to bevel.
Press GO when ready.", then a preview "Use mouse or keyboard to adjust. Press GO when ready. (1 1 10)", Go again.
Result: a group "Bevel" with FrontBevel, Extrusion, BackBevel (degree 3 x 3, one Bezier piece per edge / corner
piece along the curve, one span across with CVs at thirds) and FrontCap, BackCap (degree 1 planes, trimmed).

## A: 60 x 40 mm rectangle, degree 1, counter-clockwise seen from +z

- FrontBevel: from the curve at z = 0 out to the curve offset by the width (outward) at z = 1; Extrusion: the
  offset outline from z = 1 to 11; BackBevel: from the offset at z = 11 back to the curve at z = 12. Total depth
  2 x depth + extrusion = 12 mm. The caps lie on the curve itself (planes 0.3 / 0.2 mm larger, trimmed) at 0 and 12.
- Corners: arcs of radius width around the corner (a rational cubic, inner weights (1 + 2 cos 45) / 3 = 0.804738:
  an exact circle); the curve's piece there is the corner point four times.
- First row: (0,0,0) (0,-1/3,1/3) (0,-2/3,2/3) (0,-1,1); corner (60,0): offset CVs (60,-1) (60.5858,-1) (61,-0.5858) (61,0).
- The same rectangle clockwise: everything along -z (Alias extrudes along the curve's right-hand normal), still outward.

## B: notched outline (0,0) (60,0) (60,40) (30,20) (0,40), counter-clockwise

43 x 4 CVs, 14 pieces. Corners of 123.7 degrees (at (60,40) and (0,40)) are two equal arcs of 61.85 degrees (inner
weights 0.905242). The concave corner (30,20): the offset edges meet at the miter point (30, 21.2019); the curve's
edges are cut at the feet of the perpendiculars from it ((30.5547, 20.3698) and (29.4453, 20.3698)) and three
pieces fan to the miter point: foot -> corner, the corner itself (degenerate), corner -> foot.

Knots: each edge 2.5 (A) or 2.6 (B) in the parameter whatever its length (split at the feet in proportion), the arcs
0.05 .. 0.1; not explained. Surfcore uses its own knot values (the CVs are Alias').

Surfcore v0.194.0 rebuilds Bevel to this (before: the outline set inward, the wall on the curve, 10 mm in all,
straight corners): CVs of A and B as Alias (smoke test). Not compared: Corner Type Line (Surfcore: one straight
piece across a convex corner), Sides Single, holes (see D), curves of degree > 1
(Surfcore: its curve offset, no corner arcs), several outer curves.

## C: B with Corner Type Line and Sides Single (2026-12-08)

FrontBevel 6 x 4 CVs, degree 1 x 3: the curve itself (degree 1, its knots 0..5) to the offset polyline with every
corner mitred ((-1,-1) (61,-1) (61,41.8685) (30,21.2019) (-1,41.8685)) at z = 1. Extrusion 6 x 2, degree 1 x 1, z 1 to
11. Single: no BackBevel; the BackCap at z = 11 on the offset outline (plane 61.31 x 42.08, trimmed). Surfcore
v0.195.0 builds this (smoke test).

## D: a curve inside another (2026-12-08)

The rectangle of A (counter-clockwise) and a square (20,10) (20,30) (40,30) (40,10) inside it (clockwise), both
degree 1, picked together, Bevel with the defaults: two groups "Bevel", each with its five surfaces. Alias knows no
holes here: the square is bevelled on its own like any curve, along its own right-hand normal (clockwise: along -z,
z 0 .. -12), its offset outward (x 19 .. 41, y 9 .. 31, so into the rectangle's material), its own caps (19.9 .. 40.1
x 9.9 .. 30.1 at z 0 and -12). The rectangle: as A.

Surfcore up to v0.204.0 made the square a hole (one direction for all, offset into the hole, the caps of the
rectangle trimmed by it). v0.205.0 bevels every curve on its own as Alias (smoke test: the two boxes).
