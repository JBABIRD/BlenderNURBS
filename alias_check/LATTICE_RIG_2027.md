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
