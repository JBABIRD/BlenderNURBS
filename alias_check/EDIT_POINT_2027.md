<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Edit point moves in Alias 2027.1 (2026-12-08)

## The complete rule (2026-12-16; supersedes the open points further down)

385 results (76 cubics in 3 moves, 42 to 43 curves of degree 2, 3, 4, 5, 7 in 4 moves; knots one apart and not; sizes 0.2 to 5; recorded
by box picks and typed moves) all come out within 6e-8 mm. Alias takes the edit points after the move (even a move by 0 does this) and
interpolates them again:
1. **Knots.** When the old knots are exactly one apart they stay; otherwise (also 0, 2, 4, 6 or 0, 0.5, 1) the curve gets new knots at the
   chord lengths between the edit points.
2. **End tangents** along the circle through the first (last) three edit points, as long as the end chord (divided by the knot step).
   Degree 2 takes the start's only.
3. **Degree 3**: this end chord is not measured to the neighbouring edit point itself but to the place where the old CVs, on the knots of
   step 1, put it. An end that moves first takes two CVs along: the end CV, and the next one by a third of the chord (measured
   the same way) down its tangent; with both ends moved the last goes first. With two spans the start's final second CV counts for the
   end. (On unit knots and an end that does not move this is just the old chord.)
4. **Degree 4 and up**: second derivatives at the ends (degree 4: the start's only), taken from the cubic through the same edit points
   on chord-length knots in cm with unit end tangents; on unit knots times the end chord in cm. That mixes up a length: the same
   curve in another size gives another shape, as in Alias. Degree 7: third derivatives zero at both ends.
5. A curve with one span has only its ends: it becomes the straight line between them with evenly spaced CVs.

Not measured: degree 6 and above 7, multiple knots, rational and closed curves (Surfcore keeps the least change of the CVs for multiple
knots and closed curves), the values Alias stores for the new knots (Surfcore: the chords
in cm). Surfcore: `editpoints.move_edit_points`; smoke test "Edit point". The recorded CVs: edit_point_2027.json.

**New Edit Point Curve follows the same rule** (2026-12-17, `ep_curve_degree_2027.json`: 8 curves of degree 2, 3, 5 and 7, Chord and Uniform, through 3 or 4
points): without step 3, the knots at the chord lengths in cm or 0, 1, 2 .. Surfcore's `editpoints.edit_point_curve` gives Alias' CVs within 5e-9 mm
(before: second derivatives zero at the ends at degree 5 and 7).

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

## Quintic curve (Alias 2027.1, 2026-12-15)
A degree 5 curve with 2 spans, knots [0 x6, 1, 2 x6], CVs (0,0,0) (25,20,5) (50,-10,0) (75,30,-5) (100,0,0)
(125,20,0) (150,0,0) (edit points (0,0,0), (75, 11.25, -1.5625), (150,0,0)), built over the API, viewed from
above (Persp camera set over the API), Pick > Edit Point on the middle edit point, Move Rel typed:
| move | CVs after (mm) |
|---|---|
| 1. by (0, 0, 10) | (0,0,0) (14.224771, 4.422925, 3.317194) (42.826704, 12.994114, 9.745586) (75, 11.200206, 8.400155) (107.173296, 12.994114, 9.745586) (135.775229, 4.422925, 3.317194) (150,0,0) |
| 2. then by (20, 0, -10) | (0,0,0) (18.147966, 6.00956, -0.834661) (54.603176, 17.644428, -2.450615) (112.03889, 9.739705, -1.352737) (117.964635, 10.361746, -1.439131) (139.347451, 3.52751, -0.489932) (150,0,0) |
Knots stay. After move 1 the curve is planar and symmetric: it depends only on the three edit points (the
original CVs were not symmetric), so Alias interpolates the edit points again for degree 5 too. End tangents:
along the circle through the three edit points (2e-8), length the chord after the move (76.30697 = |D1|; move 2:
95.67656 and 56.16052, exact) - the cubic rule used the chord before the move.
The remaining two conditions are not found: the second derivative at the ends is small but not zero
((1.52, -2.75, -2.06) on move 1); not the third or fourth derivative zero, not the circle's curvature, not a least
∫|Dk|² (k = 1..5) or mixes, not a fit to the cubic edit point curve, not mixed end conditions (best 0.23 mm).
Surfcore v0.378.0: second derivative zero at the ends (the rule of New Edit Point Curve degree 5): CVs within
0.37 / 0.40 mm (least CV change before: 23 / 9.6 mm).

## The end edit point from the original curve (Alias 2027.1, 2026-12-15)
The same curve built again over the API (`ep_a`, moved by (0, 3150, 0) mm), Pick > Edit Point started with
`alias_api.execute("EditPoint")`, the start edit point clicked, `execute("Move")`, Rel, "5 -5 8" typed (move 3's vector,
but from the original curve instead of from move 2's):
(5,-5,8) (21.802457,-3.590693,5.100397) (65.291754,3.881006,-0.393006) (83.775175,16.802518,-3.775073)
(130.996755,21.540121,-2.596158) (150,20,0).
The edit points before and after are the same as move 3's (move 2 had restored them), the far end is the same (chord rule),
the start tangent along the circle (exact), but its length is 51.3269 where move 3 gave 54.4111: the moved end's length
depends on the curve before the move, not only on its edit points (the original's start derivative is (90, 60, 15),
move 2's (58.27, -4.64, 3.91)). Not matching any of the three results: the old derivative's length or its component along the
new tangent, scaled by the chord ratio; the length keeping the old end curvature, |C'| or |C''| at u = 0.5 .. 2, the first
span's arc length or the whole length; least change of the CVs, the curve, its first or second derivative; the distance
from the moved end to a fixed parameter of the old curve. Still open.

## The moved end's tangent length (Alias 2027.1, 2026-12-16)

Straight curves along X (CVs at 0, 10, 60, 70, 140, 150 mm and variants with one CV changed, 3 or 4 spans), the start edit point
moved by "0 0 0", then "8 0 0" (Rel): one number per result, linear in the CVs. On unit knots L = c + (c - D) / 12 exactly (1e-7
mm): c the chord from the moved end to the next edit point, D three times the step from the moved end to the old second CV;
no other CV matters. Even a zero move changes the length (50.7639 for a chord of 49.1667).
Off the line (moves by (0, 12, 5) and the results above): |13 c - D| / 12 as vectors gives the second CV within 0.03 mm (10
moves); a small part depends on the tangent's direction (not found).
Several edit points picked together, moved by (4, -6, 10): c uses the neighbour's place before the move, also when it moves
too; an end that does not move keeps its old chord; inner points alone are exact.
Unequal knots: not the same rule, and not even independent of the knots' scale ([0, 2, 4, 6] gives another curve than [0, 1, 2,
3]); every CV enters. Second CV off with the rule above: 0.4 mm ([0, 2, 3, 5]), 1.4 ([0, 1, 3, 4]), 2.3 ([0, 1, 2, 4]),
1.1 ([0, 2, 4, 6]); with the chord 1.2, 1.7, 2.8, 1.7. Open.

The picks: Pick > Edit Point toggles with the left button, adds with the middle, unpicks with the right one; Move takes all
picked ones, Top: left free, middle horizontal, right vertical; perspective: left X, middle Y, right Z.
Surfcore v0.414.0: the same in the Edit Point tool (click picks, drag moves).

## Found a second time, and 28 more moves (2026-12-17)
The rule at the top was derived again from the recorded CVs without knowledge of it, with the same outcome (reference code in plain numpy with its own check: `edit_point_rule.py`, all 385 moves within
6e-8 mm). It then had to predict new moves, measured afterwards (`edit_point_more_2027.json`, all by (5, -5, 8)): first inner point, last end, and both ends together; cubics on 0 1 2 3, 0 2 4 6, 0 1 2 4, 0 2 3 5, 0 1 3
and 0 1 2, degree 2 on 0 2 3 5, degree 4 on 0 1 3: all 28 within 7e-9 mm. So several moved points on uneven knots follow the rule too (both ends; an end with its inner neighbour on 0 1 2 4, 0 2 3 5 and 0 1 2 3, moved by (-5, 8, 0): 5e-9 mm, see the next section).

## Multiple knots and rational curves: Alias breaks them (2026-12-17)
`edit_point_multiple_knots_2027.json` (CVs x y z w after a move of the start (mkS..) or the first inner point (mkI..) by (-5, 8, 0); null = NaN or beyond 1e6 mm; mkB = start and inner point together).
- Cubic with a double inner knot (0 1 1 2 3; 0 1 1 2 2 3; 0 1 1 3): Alias' result is unusable: NaN or values like 1e17 mm in two CVs, weights of 1.6 to 1.9 in curves that were not rational. The knots are replaced by chord
  lengths as usual, the double one stays double. Nothing to copy; Surfcore's least CV change is the better answer.
- Triple inner knot (0 1 1 1 2; a corner): start point moved: only the first span changes (interpolated by itself, knots chord length), the rest keeps its CVs; corner moved: both sides follow.
  The rule: a span beside the moved point keeps the directions of its end tangents from the old CVs, each inner CV a third of the new chord from its end; its knot step is the chord in cm, the other spans keep theirs.
  Both curves within 1e-6 mm (built: `editpoints._corners`; only single spans between corners were recorded).
- Degree 5 with a double inner knot: the CVs do not change at all, only the knots (the edit points do not move).
- Rational curves: see the next section.

## Rational curves: the rule (2026-12-17)
`edit_point_rational_2027.json`, 7 curves (weights 0.5 to 2; knots 0 1 2 3, 0 1 2 4, 0 1 2), `move_rational` in edit_point_rule.py: all CVs within 2e-8 mm, weights within 1e-12 (run the file). Fitted on mkSrx, mkIrx, rE3 and rE4;
rE1, rE2 and rE5 were computed by the rule as it stood and fitted at once (only the end CVs' weights had to be added).
- **Cubic**: the ordinary rule (tangents along the circle, chords to the neighbour as the old curve gives it, here the rational curve), then the interpolation in homogeneous coordinates: every edit point with **weight 1**, the second and the last but
  one CV keep their weights. The weights of the CVs between follow from that (they change). The end CVs keep their own weights although the interpolation took them as 1.
- **Degree 5, both end weights 1**: all weights stay; first and second derivatives at the ends of the ordinary edit point curve through the moved points, as true derivatives of the rational curve.
- **Degree 5, end weights 2 and 0.7** (one curve): Alias drops all weights (all 1) and treats the CVs as a plain curve, so the curve changes everywhere. What decides (either end, both) was not looked at.
Not recorded: other degrees, closed rational curves.

Surfcore (editpoints.py, `move_edit_points`): this rule, the seven curves within 1e-8 mm. Degrees 2, 4, 6 and 7 go the way of degree 5 with the weights kept, circles and closed curves change least
(both not recorded). It does not reach the tool yet: Surfcore's curve objects are never rational (a rational curve is stored as a plain one with more spans, within 1e-6 of its size), so an imported
rational curve has other edit points than in Alias.
