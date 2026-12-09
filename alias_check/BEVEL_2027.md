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
(see E), several outer curves.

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

## E: a closed cubic (2026-12-08)

c1 of CLOSE_2027.md flat (z = 0), periodic (7 CVs, knots 0 .. 7, counter-clockwise), Bevel with the defaults:
FrontBevel, Extrusion, BackBevel periodic in u (form 2), 10 CVs, degree 3 x 3; real u knots -1.166667 -1 0 1 2
2.333333 3 4 5 5.138889 5.833333 6 7 8 9: the curve with three knots inserted (2 + 1/3, 5 + 5/36, 5 + 5/6; the shape
the same), the offset edge on the same knots. FrontBevel row 0 (the curve,
z 0): (11.11111, -5.55556) (40, -20) (90, 0) (97.77778, 38.88889) (77.77778, 63.33333) (44.44444, 77.77778) (0, 60)
(-7.12963, 31.48148) (-6.28086, 13.99691) (-2.84722, 6.85185); row 3 (the offset, z 1): (10.5456, -6.39083)
(39.95444, -21.09526) (90.87434, -0.7273) (98.85106, 39.15628) (78.39806, 64.1544) (44.45983, 78.86096)
(-0.84613, 60.73858) (-8.13562, 31.58063) (-7.26987, 13.74623) (-3.66161, 6.23779); rows 1, 2 at thirds.
Extrusion: the offset row from z 1 to 11; caps degree 1 planes, trimmed.

Rule (found offline, exact): the offset row is the refined curve's control polygon moved out by the width: every
hull edge along its right-hand normal, each CV at the miter point of its two edges (all ten CVs to 8e-6 mm, the
rounding of the values above). The refinement: the offset's error is measured against the exact offset C(u) + w n(u)
at the same parameter, at each span's interior sixths (k = 1 .. 5); every span above 0.1 mm gets a knot at its worst
sixth, then again: round 1 splits 2..3 at 2 + 2/6 (0.1096 mm) and 5..6 at 5 + 5/6 (0.1044; the largest other is
0.0996, span ends not counted), round 2 splits 5..5.8333 at its first sixth, 5.138889 (0.1153), then every span is
within 0.1 mm. Surfcore v0.206.0: surfedit.bevel_offset_hull (non-rational curves of degree > 1), the pieces ruled
cubic across as for degree 1 (before: Surfcore's exact offset, skinned). Smoke test: knots and both rows as Alias.
Not compared: open or rational curves of degree > 1.

E at Bevel Width 5 (option box; Depth 1, Extrusion 10): FrontBevel 26 CVs, real u knots -1 -0.666667 0 0.578704
0.694444 0.833333 1 1.333333 1.5 1.541667 1.75 2 2.277778 2.333333 2.555556 3 3.578704 3.694444 3.833333 4 4.694444
4.833333 5 5.138889 5.833333 5.972222 6 6.333333 7 7.578704 7.694444; row 0 starts (17.77778, -8.88889)
(39.70422, -15.90535), ends (3.40278, 1.2963) (7.5, -2.03704); row 3 starts (15.58694, -13.43758) (39.51579,
-21.09482), CV 13 (70.7511, 71.87945), ends (0.14335, -2.49766) (4.52884, -6.06552). The rule above with the same
0.1 mm tolerance gives all 26 knots only when ONE span is split at a time (the one with the largest error over the
whole curve, then everything is measured again); splitting every failing span per round gives 33. With 0.5 mm
(10 % of the width): 10 knots. So the tolerance is a fixed 0.1 mm.
Surfcore v0.207.0 splits one span at a time (v0.206.0 split every failing span per round, right at width 1 only):
the 26 knots and the offset CVs at width 5 as Alias to 5e-6 mm (smoke test).

## F: an open curve (2026-12-08; built in v0.242.0)

One cubic Bezier span (0,0) (30,-15) (60,10) (90,0), open, Bevel with the defaults: Alias closes it with the straight
chord from the end back to the start and bevels that closed outline: FrontBevel 22 x 4 CVs, open in u, knots with
triple knots at 1.47228, 2, 2.061323, 2.586607, 4.061323, 4.090834 (range 0 .. 4.120345); row 0 runs along the curve
(refined at 1.47228: (0,0) (22.08421,-11.0421) (44.16841,-0.40811) (66.25262,1.98327) ...) to (90,0), the corner
there (repeated point), back along the chord y = 0 to (0,0) and the corner at (0,0); the offset row (z 1) follows
the offset outline with a mitred / arc corner at each end of the chord ((66.36222, 1) for the chord's offset end,
an arc around (0,0) from (0,1) to (-0.44721,-0.89443)).

Analysis (2026-12-09): the pieces are the curve cut at the foot (de Casteljau at t = 0.73614: (22.08421, -11.0421)
= 0.73614 x (30, -15)), the fan at (90, 0) (curve tail, the corner itself, the line to the chord's foot
(66.36222, 0)), the chord, two arcs of 76.7 degrees at (0, 0). The curve's exact offset crosses the chord's offset
line y = 1 twice, at x 66.4617 (t 0.73728) and 81.1323 (t 0.90291); Alias takes the first (the offset outline then
does not cross itself). Alias' miter point is 0.98936 mm from the curve along the foot's normal, i.e. 0.011 mm off
the exact offset, which runs at 6 degrees to the line there, so the crossing moves 0.1 mm along x: Alias intersects
an approximate offset (not its moved control polygon: that crosses at 66.937). The whole curve's moved control
polygon misses the exact offset by 0.206 mm, yet the piece up to the foot is not refined: the refinement runs on
the cut piece. Surfcore v0.242.0 (surfedit.bevel_open): this rule, the exact crossing; smoke test (foot and miter
point within 0.12 mm, the rest to 2e-4 mm).
