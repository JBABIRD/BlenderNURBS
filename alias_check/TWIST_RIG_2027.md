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
- Refit (superseded, see "The refit"): the refined surface's points at the Greville parameters, twisted, interpolated. Test 2: Surfcore's
  CVs within 0.005 mm of Alias'. Test 2's strip is coarser: 0.19 mm (Alias' own fit there is not known; a
  least-squares fit on a uniform grid comes no closer than 0.06 mm).
- NURBS Control: degree raised to 3; every span divided into the same number of equal parts, the fewest
  giving at least 3 spans (u 2 -> 4, v 1 -> 3; 10 spans kept).

## Handles and the law between them (2026-12-17; numbers in twist_rig_2027.json)
- The rig has four handles, at 0, 0.1, 0.9 and 1.0 of the axis (arc length), angles 0, 0, 90, 90: that is the "10 % / 90 %"
  of the tests above. Each has a knob ("To rotate selected twist handles, drag left button or enter rotation angle (deg).")
  and, when picked, a box with its position ("To move selected twist handle, drag middle button or enter position
  [0.0, 1.0]."). Clicking a second handle adds it to the picked ones. "add" puts a handle at 0.5 with the angle the twist has
  there; "remove" deletes the picked one. Typed positions past a neighbour are taken.
- The axis: one curve only (the prompt "Select one curve only"; the button accepts one).
- **Curved axis** (F about B, 50 points compared): each point turns about the tangent of the axis at the axis' point closest
  to it, by the angle at that point's arc-length fraction. Largest difference 0.0023 mm, mean 0.0011 (with the curve parameter
  instead of arc length: 1.6 mm). Distance to the axis and position along it stay.
- Beside the axis (G, y 0 .. 20 about A): the same angle for every distance.
- Refit: F about A with 45 degrees: 2 spans across (v knots 0, 0.5, 1), with 90 degrees 3 spans, 120 degrees 4; along the
  target the 10 (or 50) spans stay.

Measured on a strip with 50 spans (angles good to about 0.0002 degrees); between two handles the angle is a quintic in
s = 0 .. 1. d = secant (degrees per unit of axis), m = slope, k = second derivative at a handle.
- Only two handles: straight line.
- A handle beside an equal one, or an extremum: slope 0. Both ends flat: 10 s^3 - 15 s^4 + 6 s^5 (the known smoother step).
- Flat on one side (slope and k 0), an extremum with mirrored neighbours on the other: 20/3 s^3 - 25/3 s^4 + 8/3 s^5 (k -20/3
  of the rise); the same with a higher neighbour segment that is short (.9 between .1 and 1).
- Free end handle (0 or 1.0) to a flat one: 1.6379 s - 0.6703 s^2 + 2.1835 s^3 - 3.9077 s^4 + 1.7566 s^5, the same for lengths
  0.5 and 0.9.
- Handles 0 / 0.5 / 1, angles 0 / 30 / 90: slopes 46.39, 90, 133.61; k -55.4, 251.4, -55.4.
- 0 / 0.5 / 1, 0 / 120 / 90: slopes 381.4, 0, -86.55; k -355.3, -533.3, 127.3.
- 0 / 0.3 / 0.9 / 1, 0 / 20 / 90 / 90: slopes 53.30, 100.96, 0, 0; k -236.7, 593.7, 0, 0.
- 0 / 0.1 / 0.9 / 1, 0 / 20 / 90 / 90: slopes 199.9, 197.1, 0, 0; k (225), -394.3, 0, 0.
- With equal spacing the free end follows from the inner handle's (normalised) slope a1 and k b1 (both divided by the rise):
  a0 = 1.6379 + 0.04396 b1 - 0.6379 a1, b0 = -1.3407 - 0.5404 b1 + 1.3407 a1 (fitted to two cases, checked on two more to
  0.0003); at spacing 0.3 / 0.6 it misses (a0 0.789 against 0.7995), so it is not the whole rule.

### The rule (found 2026-12-17 from the numbers above, built in rigs.twist_law)
Between the handles the angle is a quintic per segment with the same slope and second derivative on both sides of a handle. They are those with the
least **sum of f''^2 at the middles of N equal parts of every segment** (f'' per unit of the axis; the segments are not weighted by their
lengths), N = 5 with two segments, 4 with three, four and five. Fixed beforehand:
- a handle beside one with the same angle: slope and second derivative 0;
- an extremum: slope 0, and the second derivative is the smaller one of what its two segments ask for, in rises / h^2: 20/3 towards a flat handle or
  another extremum, 40/9 towards a free end, 20/3 - 8/3 d' / (d + d') towards an ordinary handle (d the secant from the extremum to it, d' the one beyond
  it, as sizes; six recordings with d' / d from 0.43 to 8 agree within 0.0003; the lengths do not matter).
The formula for a0, b0 above follows from it (N = 5). Recorded: 21 sets of two to six handles on the 50-span strip, 5 on the 10-span one.

### The refit (found 2026-12-17, built in conformrig.mapped_surface)
- An **edge** of the result (strip rows y -10 above) is the least-squares cubic through the points at **4 equal steps of every span**, its ends kept. With this and the law above all
  26 recorded rows agree within 0.00005 mm, the last digit recorded (with the points at the Greville parameters interpolated: up to 0.042 mm on the 50-span strip, 0.66 on the
  10-span one, 0.14 on test 1's 4 spans).
- The CVs **inside** come from a grid of **2 steps per span** in the same way, not touched by the edges: test 2 (10 spans) within 0.00002 mm, test 1 (4 spans) within 0.0002 mm.
- With one or two spans they come from **3 steps per span**: the Conform Rig's 1-span plate on the hump (edge z 18.37073, inside 18.37097; computed 18.37077 and 18.37101: the same
  difference), the Bend Rig's 2-span strip within 0.007 mm (4 steps in all: 0.39, 8: 0.07). Three spans were not recorded (Surfcore: 2 steps).
- The Bend Rig's 10-span strips follow the same refit: 0.0001 to 0.0016 mm, also past the axis' start and stretched (with Greville points 0.013 to 0.115).
- Curves as targets are not refitted this way (CONFORM_RIG_2027.md, Curve targets); Surfcore interpolates them at their Greville points. Other degrees: Surfcore takes
  degree + 1 steps along an edge, not recorded.
Spans: one per 30 degrees of twist across and along (45: 2, 90: 3, 120: 4), every span of the target divided evenly to reach it; 150 degrees (5) not measured.
