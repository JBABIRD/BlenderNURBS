<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Object Edit > Smooth, Alias 2027.1: rule found (2026-12-16)

29 runs (one press at factor 0.2 unless stated; raw inputs, options and Alias' CVs in smooth_2027.json; mm). The rule below
gives every CV within 5e-7 mm (Alias' numbers were read with 6 decimals). Surfcore: `hullsmooth.py`, used by Smooth Curve
and Smooth Hull; smoke test "Smooth alias".

## Curves
CVs P, degree d, knots, Greville abscissae g. One press gives X from (B'WB + (4 f)^2 D'D) X = B'WB P, f = Smoothing factor;
then the two end CVs are put back.
- B: the basis at g; with one span only: at d + 3 even places from start to end.
- W: 1 for every sample, 100 for the first and the last one.
- D: for every inner CV i the row (a, -1, 1 - a) on CVs i-1, i, i+1, a = (g[i+1] - g[i]) / (g[i+1] - g[i-1]).
- Rational curve: the same with its rational basis; the weights stay.
- More presses: each one on the last result. Undo u: P + u (X - P).
- A closed (periodic) curve stays as it is (one run).
Measured: degrees 2 to 7, 1 to 5 spans, uneven knots, factors 0.1 / 0.2 / 0.5 / 1, two presses, Undo 0.5.

## Surfaces
- Fixed edges off: the curve rule on every CV row along U (Smooth U), then on every row along V (Smooth V). The corners stay.
- Fixed edges on, U and V on: one system for the whole net: B = Bu x Bv, the samples on the border weigh 100, the others 1,
  roughness (4 f)^2 (Du'Du x 1 + 1 x Dv'Dv); then the border CVs are put back.
- Fixed edges on, one direction: the curve rule on the rows, then the border CVs are put back.
- Edge influence t (with Fixed edges): (1 - t) result + t (Coons patch of the four edge rows at the Greville abscissae).
- A surface closed in U (one run): nothing along U, the rule along V.

Not measured: rational surfaces, trimmed surfaces, a picked CV row, Edge influence with several presses (Surfcore blends after
every press), Fixed edges on a closed surface. A rational curve: Surfcore's curve objects hold no weights (they are stored as
non-rational curves), so the rational case is only in the function.

Before: Surfcore moved each CV toward its neighbours' mean; on these runs up to several mm off. The old smoke test
"Smooth detach options" expected that mean at factor 1 (0 and 10 mm); by Alias' rule it is 1.7796 and 1.1444 mm (test changed).

## Earlier notes (2026-12-08 to 2026-12-14, before the rule was found)
Smooth Control window (pick a curve, surface or CV row, then press Smooth; Next ends): Smoothing factor 0.2,
Undo 1.0 (a slider, greyed until a smooth), Surface Options Smooth U / V (on), Fixed edges (off), Edge influence 0,
Control Options Check deviation (on), Proxy display (on), Keep originals (off). Prefs `mo_vsrsmooth_*`.

One press of Smooth (factor 0.2) on two cubic curves with knots 0 0 0 1 2 3 4 5 5 5 (8 CVs, mm, read over the API):

Curve 1: (0,0,0) (20,15,3) (40,-10,0) (60,25,-4) (80,-5,6) (100,20,0) (120,0,2) (140,10,0) ->
(0,0,0) (17.296836, 4.102332, 0.769624) (38.45162, 6.554501, -0.136199) (60.385914, 9.967663, -0.246516)
(79.614086, 8.015962, 1.926042) (101.54838, 7.935673, 2.215805) (122.703164, 7.866214, 1.187079) (140,10,0).

Curve 2 (impulse): (20 i, 0, 0), CV 3 at z = 10 ->
x as curve 1 (17.296836, 38.45162, 60.385914, 79.614086, 101.54838, 122.703164), y 0,
z 0, 0.411639, 2.847037, 5.067497, 2.812627, 0.166175, -0.396835, 0.

Curve 3: (20 i, 0, 0) with CV 1 at z = 10 and CV 2 at y = 10 -> CV 1..6 y 2.753521, 4.561063, 2.409468, 0.237827,
-0.331816, -0.137508 and z 3.908842, 3.121254, 0.515062, -0.30806, -0.167328, -0.001357.

The three runs give the operator (rows: new CV 0..7, columns: old CV 0..7; columns 4..6 by symmetry, the end
columns from rows summing to 1 and the x rows); it predicts curve 1 within 1.4e-6 mm:

    1         0         0         0         0         0         0         0
    0.342161  0.390884  0.275352  0.041164 -0.039683 -0.013751 -0.000136  0.004009
   -0.025919  0.312125  0.456106  0.284704  0.016618 -0.033182 -0.016733  0.006281
   -0.060088  0.051506  0.240947  0.50675   0.281263  0.023783 -0.030806 -0.013355
   (rows 4..6 mirrored)

Interior eigenvalues 0.042, 0.074, 0.219, 0.546, 0.845, 0.981 (real, in (0, 1)).

Findings: the end CVs stay; the operator is linear (the x row, linear in the CV index, moves the same in both
curves, so it is not index-uniform: it depends on the knots); one press moves a lot (curve 1's y range 25 -> 6).
Not matching (best max error in mm): least squares closeness + lambda * integral |C^(k)|^2 with fixed ends (k = 1, 2,
3: 3.6 / 2.8 / 1.8), the same with CV closeness (2.3), (I + a L)^N with uniform or Greville-weighted CV Laplacians
(1.7); against the whole matrix the best of these is 0.13 off per entry, and (W + lambda K)^-1 W with W = I
or the L2 Gram matrix gives an asymmetric K, so it is none of them.

2026-12-14: also not matching: sample the curve (8 .. 128 uniform parameters), smooth the points with an umbrella
Laplacian (factor 0.2 .. 1, 1 .. 120 times), refit on the same knots with the ends kept (best 0.155 per entry).

2026-12-14 (later): also not matching: (1) a symmetric energy with diagonal weights, (W + lambda K)^-1 W with W
diagonal: the interior block's inverse can not be made symmetric by any diagonal W (residual 0.125 against entries
of about 10); (2) the six edit points (u = 0 .. 5) smoothed with an umbrella Laplacian (factor 0.05 .. 1, 1 .. 5
times), the cubic re-interpolated on the same knots with the end derivatives kept (best 0.61 per entry: Alias moves
CV 1 strongly toward CV 0, row 1 = 0.342 CV0 + 0.391 CV1 + ..., so the end tangent is not kept).

## A picked CV row (2026-12-26, smooth_rows_2027.json)

A hull picked on a rational bicubic surface (6 x 6 CVs, uneven knots), one press at 0.2: only that row moves, by the curve rule on the
rational basis (9e-7 mm), its two end CVs and all other rows stay; Fixed edges changes nothing for an inner row. Surfcore: the same tool in Edit Mode.
Whole surfaces picked at an edge did not change in three tries (the pick, probably); rational whole surfaces stay unrecorded.
