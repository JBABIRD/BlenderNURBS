<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Bend Rig in Alias 2027.1 (2026-12-15)

Palette Object Edit > Dynamic Shape Modeling > Transformer Rig flyout > Bend Rig, default options. Toolbox:
Bend, axis line, revert, commit, pick mask. Prompts: "Select geometry. [Accept Targets]" (a duplicate
`df_<name>` with history), "Select one or more curves. [Accept Axis Curve] to use selected curve (or chain of
curves) as bend axis.", then "Click-drag to slide target along curve, or type in translation. (0.0000 mm)"
with Translate / Rotate / Scale buttons. Read over Alias' Python API (cm, converted to mm below).

Target in all tests: `twist_strip`, degree 3 x 1, u knots 0 0 0 0 1 2 2 2 2, v 0 0 1 1, CVs x 0 / 25 / 50 /
75 / 100 mm, y -10 / 10, z 0.

## Placement
- A straight axis along X (0 .. 100 mm), translation 0: the strip lies at x -50 .. 50, standing up (y -10 ->
  z +10, y 10 -> z -10). Translation 50: x 0 .. 100. So the translation is the arc length from the curve's start
  to the targets' middle; lengths are kept (no fitting to the curve's length); before the start the targets go
  straight on along the start tangent.
- The result keeps 2 x 1 spans (v raised to degree 3: 5 x 4 CVs): the Bend Rig splits no spans here (the Twist
  Rig made 4 x 3 of the same strip).

## Frame (three axis curves, translation = half the curve's length)
1. `bend_axis`, planar in X-Y: Bezier (0,0,0) (40,0,0) (80,20,0) (100,60,0), length 122.90238, translation
   61.45119. Result: the strip's width along +Z (y -10 -> z -10).
2. `bend_xz`, the same in X-Z: (0,0,0) (40,0,0) (80,0,20) (100,0,60). Result: width along -Y (y -10 -> y +10).
3. `bend_3d`, non-planar, 2 uniform spans: (0,0,0) (40,0,0) (70,20,10) (80,50,40) (60,80,70), length 157.59827,
   translation 78.79914. The width direction of Alias' result is the binormal of the rotation-minimising frame
   started from the curve's Frenet frame at its start (dot product 1.00000 at u 0.1 .. 1.9; with the Frenet
   binormal itself only 0.91 .. 0.99).

Rule: the target's X along the curve, its Y along the binormal B = T x N, its Z along -N, with (N, B) the curve's
rotation-minimising frame starting as its Frenet frame; a straight start (the straight axis): N = T x Z.

## CVs
Test 1 (mm, rows u 0 .. 4, columns v 0 .. 3):

    [11.43374, 0.54637, -10] [11.43374, 0.54637, -3.33333] [11.43374, 0.54637, 3.33333] [11.43374, 0.54637, 10]
    [36.46043, 3.7575, -10]  [36.44525, 3.80836, -3.33333] [36.44525, 3.80836, 3.33333] [36.46043, 3.7575, 10]
    [59.01148, 15.00533, -10] [59.05755, 14.93618, -3.33333] ...
    [79.99709, 29.28994, -10] [79.95322, 29.32731, -3.33333] ...
    [94.35524, 50.03953, -10] [94.35524, 50.03953, -3.33333] ...

Test 3:

    [28.73396, 6.7593, -7.71261] [28.66909, 3.76999, -1.75406] [28.60421, 0.78069, 4.20449] [28.53933, -2.20861, 10.16304]
    [53.92548, 12.34376, -4.68992] [53.66054, 9.39939, 1.29493] [53.38094, 6.40993, 7.25993] [53.09881, 3.37278, 13.20297]
    [71.56971, 31.56615, 8.13046] [70.22946, 27.79631, 13.61764] [68.89031, 24.05825, 19.11467] [67.53619, 20.35516, 24.62411]
    [78.87142, 50.16385, 26.66218] [77.464, 45.52709, 31.25284] [76.06314, 40.90037, 35.8555] [74.6764, 36.28033, 40.4677]
    [72.23543, 68.26632, 44.44554] [70.94137, 63.40762, 48.8231] [69.64732, 58.54893, 53.20065] [68.35326, 53.69024, 57.5782]

## Ten spans, Rotate, Scale (2026-12-17; CVs in bend_rig_2027.json)
Target degree 3 x 1 with 10 spans (x 0 .. 100, y -10 / 10) on the planar axis (0,0,0) (40,0,0) (80,20,0) (100,60,0).
- The result is degree 3 x 3 with the same 10 x 1 spans (same u knots) in every case; no spans added.
- Rotate (prompt "Click-drag to rotate target, or type in rotation angle."): turns the target about the axis: its width direction becomes
  cos(a) B - sin(a) N (B binormal, N = B x T), everywhere the same angle.
- Scale (prompt "Click-drag to scale: Left = proportional scale, Middle = scale target along curve, Right = scale width of target.
  (L=2.0000 W=1.0000)"): a typed 2 sets L only: lengths along the curve from the target's middle are doubled, the width stays. Past
  either end the target goes straight on along the end tangent.
- The rule (arc length translation + L (x - middle), frame as above) against Alias' surfaces, 164 points each, largest / mean distance:
  translation 61.45 0.0013 / 0.0003 mm, the same with Rotate 30 0.0013 / 0.0003, translation 0 0.015 / 0.004, translation 0 with Rotate
  61.45 0.054 / 0.006, translation 61.45 with L 2 0.066 / 0.022: Alias' own fit, larger where the target runs past the curve's start (the
  curvature jumps there) or is stretched.
- Built in Surfcore 2026-12-17: Rotate (it already turned that way), Scale Length (Alias' typed Scale, L) and Scale Width (W, not compared). The five
  recorded surfaces: smoke check "Bend Rig rotate scale".
- 2026-12-17, later: "Alias' own fit" is explained: least squares through 4 equal steps per span on the edges and 2 (few spans: 3) inside (TWIST_RIG_2027.md, "The refit"). With it all
  five recorded surfaces agree CV by CV: 0.0001, 0.0002 (translation 0), 0.0011 (61.45), 0.0016 mm (L 2); the 2-span strips of the first tests 0.007 (planar) and 0.021 mm (in space;
  the edges there 0.011: Alias' curve length differs from the exact one by 0.0003 to 0.0015 mm).

## Handles in the view (Surfcore 2026-12-18, bendman.py)
Translate / Rotate / Scale as buttons beside the targets' middle, dragged with Alias' mouse buttons or typed. Checked with simulated input in a Blender window
(`python dev/run_checks.py --events dev/events_bend_rig.py`). Not compared with Alias: how far a drag moves (0.5 degree per pixel, a factor 2 per 200 pixels; sliding
follows the mouse along the curve) and where the buttons stand (Alias has them in the prompt line).
