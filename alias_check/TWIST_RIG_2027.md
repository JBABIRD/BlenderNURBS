<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Twist Rig in Alias 2027.1 (2026-12-15)

Palette Object Edit > Dynamic Shape Modeling > Transformer Rig flyout > Twist Rig, default options.
Prompts: "Select geometry. [Accept Targets]" (the result is a duplicate `df_<name>` with history; the
original is hidden), "Select one curve only. [Accept Axis Curve]" (an axis curve is required), then
"Select one or more twist handles."; commit / revert in the Twist Rig Toolbox. Read over Alias' Python API
(cm, converted to mm below).

## Test 1: 2-span strip
`twist_strip`: degree 3 x 1, u knots 0 0 0 0 1 2 2 2 2, v 0 0 1 1, CVs x 0 / 25 / 50 / 75 / 100 mm,
y -10 / 10, z 0. Axis `twist_axis`: a straight degree-3 curve along X from 0 to 100 mm (y = z = 0).

Result `df_twist_strip`: degree 3 x 3, spans 4 x 3, 7 x 6 CVs; u knots (full) 0 0 0 0 0.5 1 1.5 2 2 2 2
(the domain kept, every span halved), v 0 0 0 0 1/3 2/3 1 1 1 1. Default twist 0 -> 90 deg.
CVs (first three columns; the others mirror them), rows x 0, 12.5, 31.25, 50, 68.75, 87.5, 100:

    row 0  (0, -10, 0)            (0, -7.7778, 0)          (0, -3.3333, 0)
    row 1  (12.5, -9.9017, 0.3398) (12.5, -7.6713, 0.3454)  (12.5, -3.2877, 0.148)
    row 2  (31.25, -10.422, -0.5612) (31.25, -8.1446, -0.5047) (31.25, -3.4906, -0.2163)
    row 3  (50, -7.9278, -7.9278)  (50, -6.1231, -6.1231)   (50, -2.6242, -2.6242)
    row 4  (68.75, -0.5612, -10.422) ...
    row 5  (87.5, 0.3398, -9.9017) ...
    row 6  (100, 0, -10)          (100, 0, -7.7778)        (100, 0, -3.3333)

## Test 2: 10-span strip (to read the angle law)
`twist_fine`: degree 3 x 1, u knots 0 0 0 0 1 .. 9 10 10 10 10, its 13 CVs at the Greville points
(x 0, 3.333, 10, 20, .. 90, 96.667, 100 mm: x linear in u), y -10 / 10.

Result `df_twist_fine`: degree 3 x 3, spans 10 x 3, 13 x 6 CVs; u knots kept, v 0 0 0 1/3 2/3 1 1 1.
CVs, first three columns, rows 0 .. 6 (rows 7 .. 12 are the same turned on by the symmetry):

    (0, -10, 0)                    (0, -7.77778, 0)              (0, -3.33333, 0)
    (3.33333, -9.99961, -0.00614)  (3.33333, -7.77746, -0.00541) (3.33333, -3.3332, -0.00232)
    (10, -10.00045, 0.01529)       (10, -7.77809, 0.01227)       (10, -3.33347, 0.00526)
    (20, -10.00072, -0.03249)      (20, -7.7784, -0.02557)       (20, -3.3336, -0.01096)
    (30, -9.97104, -1.38725)       (30, -7.75529, -1.07891)      (30, -3.32369, -0.46239)
    (40, -9.31834, -4.12312)       (40, -7.24751, -3.20702)      (40, -3.10608, -1.37444)
    (50, -7.24962, -7.24962)       (50, -5.63844, -5.63844)      (50, -2.41648, -2.41648)
    last row: (100, 0, -10) (100, 0, -7.77778) (100, 0, -3.33333)

## The rules that fit
- Angle along the axis: Start's angle up to 10 % of the axis, End's from 90 %, between them smootherstep
  (6f^5 - 15f^4 + 10f^3 of f = (t - 0.1) / 0.8). On test 2's surface edge the angle follows this within
  0.015 deg (smoothstep: 0.72 deg off at best; a cosine ease 0.49 deg; linear much worse).
- Refit: the refined surface's points at the Greville parameters, twisted, interpolated. Test 2: Surfcore's
  CVs within 0.005 mm of Alias'. Test 2's strip is coarser: 0.19 mm (Alias' own fit there is not known; a
  least-squares fit on a uniform grid comes no closer than 0.06 mm).
- NURBS Control: degree raised to 3; every span divided into the same number of equal parts, the fewest
  giving at least 3 spans (u 2 -> 4, v 1 -> 3; 10 spans kept).
