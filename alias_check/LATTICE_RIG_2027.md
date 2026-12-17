<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Lattice Rig in Alias 2027.1 (2026-12-15)

Palette Object Edit > Dynamic Shape Modeling > Transformer Rig flyout > Lattice Rig. Toolbox: Lattice, engage,
split, delete, pivot, clear, revert, commit, pick mask. Prompt after Accept Targets: "Use manips to translate
selected vertices." with Translate / Scale buttons; typed values are not taken (Rel mode, "0 0 10" did nothing).

Target `twist_strip` (degree 3 x 1, 2 x 1 spans, 5 x 2 CVs, x 0 .. 100 mm, y -10 / 10, z 0):
- After Accept Targets: a lattice box of 2 x 2 x 2 points round it; `df_twist_strip` unchanged (3 x 1, 2 x 1).
- The four points at the x = 100 end box-picked in a perspective view and dragged up on their Z arrow while
  disengaged: the strip did not change.
- engage: the strip became degree 3 x 3 with 2 x 1 spans (5 x 4 CVs), its shape unchanged (the moved lattice
  is the rest state).
- Two lattice points dragged up again while engaged: the strip's CVs moved by -0.10 .. +0.39 mm in z,
  symmetric in y, largest at x = 25 and none at x = 100. Not interpreted: the lattice is not in Alias' DAG, so
  its points' positions could not be read.

## The deformation (2026-12-16, built in v0.422.0)
Targets: 120 short curves (2 mm, along X) filling a box 80 x 60 x 40 mm and a plate (4 x 4 CVs, x 20 .. 60, y 15 ..
45, z 20). Points dragged on their Z arrow, the targets' CVs read (data: lattice_rig_2027.json; l1, l2, l3 one after the
other; how far the points themselves moved cannot be read and is fitted: 8.81, 7.23 / 7.40 and 7.61 mm).
- l1, 2 x 2 x 2 points, the corner (x 0, y 60, z 40) up: the displacement falls off linearly along each direction
  (trilinear), not with a smooth step.
- l2, disengaged, a belt across X near the middle (3 x 2 x 2), engaged, that corner and the middle front top point up:
  along X quadratic: the middle point moves the targets by half of its own way at most (2 s (1 - s)), the corner by
  (1 - s)^2.
- l3, two more belts (5 x 2 x 2), the second of the five front top points up: the targets move only up to x 52 of 80:
  a clamped uniform quadratic B-spline (linear and cubic fit worse).
So the lattice points are the control points of a B-spline volume of degree min(2, points - 1) per direction; the targets'
parameters are found in the lattice as it is when engaged. The box is 0.41 mm larger all round (0.5 % of the longest side).
Against Alias: l1 rms 0.021, max 0.085 mm, l2 0.033 / 0.11, l3 0.076 / 0.26 (the rest grows with the drags, about 1 % ..
3 % of them, largest at z 13: not explained). Surfcore before v0.422.0 (trilinear rest lattice, Catmull-Rom weights through
the points, box 5 % of the diagonal), with the drags fitted for it: rms 0.56 / 0.77 / 0.81, max 2.2 / 3.5 / 2.7 mm.
Not measured: targets that cross the lattice (Scale Tangent, locked points: Surfcore keeps its old weights there),
belts across two directions at once, uneven belts' knots.

## A target that crosses the lattice's end (2026-12-17; CVs in lattice_rig_crossing_2027.json)
Target degree 3 x 1, 10 spans, x 0 .. 100, y -10 / 10, z 0. The lattice of a flat target is as high as it is wide (z about -10 .. 10). Disengaged, the four points at the far end
were box-picked and dragged on an X arrow to x 59 (read off the screen; the arrow moves all picked points).
- As soon as the face cuts the target its four points and edges turn red (blue otherwise). Once engaged the red points **cannot be picked**: the face is
  locked. The other points can.
- Engaging makes the target 3 x 3 (10 x 1 spans kept), the shape unchanged.
- The two upper points at x 0 dragged along +y: the strip moved in y by the same amount in every v, as a function of x only (mm):
  x 0: 8.09, 5: 7.07, 10: 6.07, 15: 5.05, 20: 4.00, 25: 2.98, 30: 2.02, 35: 1.19, 40: 0.55, 45: 0.16, 50: 0, beyond 0.00 (+-0.03, the refit's wiggle).
- So it is not the plain 2-point lattice (that would be linear down to 0 at x 59): straight with slope -0.2035 to about x 28, then a parabola down to 0 with
  slope 0 at about x 51, i.e. a quadratic spline with the locked face's value and slope 0 there. Extended, the straight part meets 0 at x 39.7, two thirds
  of the lattice's length. Fits: control points (degree 2) at about 0, 1/4, 2/3 and the end of the length with the last two at rest; knots at about 0.48 and 0.87.
  One measurement only; the knots are fitted to +-0.02.
- No Scale Tangent option in this version's window (the toolbox's gear has Show Labels and Preview Size only).
- Built in Surfcore 2026-12-17 (latticerig.end_ease): even up to 0.484 of the length, a parabola to rest at 0.871 (both fitted, to about 0.02), the
  drag fitted as 16.37 mm: Alias' 13 x 4 CVs within 0.1 mm (most of it the wiggle of Alias' refit). More than 2 points along the crossing
  direction: not measured; there only the last interval is eased to rest. Scale Tangent was taken out of Surfcore's options.
- 2026-12-17, later, with Alias' refit known (TWIST_RIG_2027.md): the inner CVs give the displacement at every 5 mm of x: 8.089 7.071 6.082 5.063 4.010 2.973 2.002 1.155 0.508 0.121
  -0.024 -0.026 0.003 0.006 0: straight, then rounded off, even a little past rest at x 50 to 55. The strip's edges (y -10, 10) moved up to 0.12 mm more than its inside (at x 50), so the
  lattice's displacement is not a function of x alone; not explained. Surfcore's rule stays within 0.1 mm of both.
