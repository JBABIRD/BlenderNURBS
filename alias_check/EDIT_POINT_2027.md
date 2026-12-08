<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Edit point moves in Alias 2027.1 (2026-12-08)

Setup: a cubic curve with 3 spans, uniform knots [0 0 0 1 2 3 3 3], built over the API (`ep_crv`, CVs in mm, moved
by (261, -335, 0) mm to sit in the middle of the Persp view; the numbers below are moved back):
(0, 0, 0) (30, 20, 5) (60, -10, 0) (90, 30, -5) (120, 0, 0) (150, 20, 0).
Edit points: (0, 0, 0), (57.5, 4.166667, 0.416667), (92.5, 15.833333, -2.916667), (150, 20, 0).
Pick > Edit Point, a click on the edit point, Transform > Move, Rel, typed "dx dy dz" + Enter on the prompt line.
CVs read over the API after each move; degree, knots and CV count stay.

| move | CVs after (mm) |
|---|---|
| 1. edit point 2 by (0, 0, 10) | (0,0,0) (16.869738, -1.56844, 9.069803) (67.674666, 2.919251, 16.038935) (82.834063, 17.135279, -7.240978) (131.604077, 21.404848, -5.463675) (150,20,0) |
| 2. edit point 2 by (0, 0, -10) | (0,0,0) (19.423059, -1.548048, 1.301842) (66.40214, 2.927772, 1.379653) (83.457922, 17.07487, -4.281547) (130.996755, 21.540121, -2.596158) (150,20,0) |
| 3. edit point 1 (start) by (5, -5, 8) | (5,-5,8) (22.812119, -3.506008, 4.92616) (64.820578, 3.841487, -0.311696) (83.909797, 16.813809, -3.798305) (130.996755, 21.540121, -2.596158) (150,20,0) |
| 4. edit point 1 by (-5, 5, -8) | (0,0,0) (18.821359, -1.500091, 1.261513) (66.682933, 2.905392, 1.398473) (83.377696, 17.081265, -4.286925) (130.996755, 21.540121, -2.596158) (150,20,0) |

The edit points are where they should be (the moved one by exactly the typed vector, the others unchanged). The
CVs are not the least change: a z move changes x and y too, and moving back does not restore the curve.

## The rule (moves 1 and 2: within 1e-6 mm)

Alias interpolates the edit points again on the same knots (cubic: n edit points, n + 2 CVs), with end tangents
- along the circle through the first (last) three edit points, after the move;
- as long as the chord from the end edit point to its neighbour was **before** the move, divided by the knot step.

This is the end condition of New Edit Point Curve (surfcore/src/fit.rs), except that the length comes from the
chord before the move.

## Moving an end edit point (moves 3 and 4): open

The tangent at the moved end is along the circle (exact), the other end is unchanged (its length is still the
chord, 57.7245). The length at the moved end is 54.411 (move 3) and 56.769 (move 4); chords before / after:
57.652 / 53.831 and 53.831 / 57.652. Not found: the old or new chord, the circle arc, the old derivative projected,
least CV change for the two lengths, end curvature equal to the circle's, combinations of these.
Surfcore (v0.188.0) takes the new chord there: CVs within 0.19 / 0.29 mm of Alias.

Not measured: other degrees, multiple knots, curves with one or two spans, rational curves (Surfcore keeps the
least-change solution for those).
