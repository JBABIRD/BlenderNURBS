# Diagnostic Shade > Curvature Evaluation: recorded in Alias 2027.0.1 (2026-11-25)

Test parts (Surfcore's IGES writer): `curvature/cylinders.igs`, `cylinders2.igs`, `cylinders3.igs` (quarter
cylinders, rational quadratic x linear, radii 5 .. 10000 mm, some with u and v swapped so the normal
points the other way) and `curvature/sphere_saddle.igs` (a sphere octant R 100, rational 2 x 2; a saddle
z = (x^2 - y^2) / 200, |k| = 1/100 at its centre).

## Window (Control Panel > Diagnostic Shade > Shader Settings)

L (layer) None; Curvature Evaluation, T (type): Crv V, Crv U, Crv Z, Crv Y, Crv X, Mean, Gaussian,
Princ. Min, **Princ. Max (default)**; **Curvature Color Scale 1.000**; Min. Radius Limit off (Princ. Max;
Max. Radius Limit for Princ. Min); **Radius Ramp on** (the ramp is drawn at the left of the view);
Use Bands off; Transparency 0.000; Reset Ramp. Picking a type shows a "Visual State ... Background Source"
confirmation (OK). The shading is unlit: each surface shows its colour flat.

## The ramp

Header "Max. Curvature" / "Mean Curvature" / "Gaussian Curvature", "Radius values [mm]". 11 colours from top
to bottom (sRGB), labels with Color Scale 1:

position | colour | label (mm)
--- | --- | ---
0.0 | (255, 0, 127) | 0.000
0.1 | (193, 0, 255) | 44.629
0.2 | (58, 0, 255) | 102.165
0.3 | (0, 140, 255) | 183.258
0.4 | (0, 255, 200) | 321.888
0.5 | (0, 255, 100) | flat (black line)
0.6 | (0, 255, 0) | -321.888
0.7 | (150, 255, 0) | -183.258
0.8 | (255, 200, 0) | -102.165
0.9 | (255, 100, 0) | -44.629
1.0 | (255, 0, 0) | -0.000

The labels are exactly R = 200 ln(0.5 / s) mm, s = 0.5 - position (the distance from "flat"); Color Scale 2
gives 400 ln(0.5 / s) (89.257, 204.330, 366.516, 643.775): R0 = 200 mm x Color Scale. With Gaussian the labels
are 40000 ln(0.5 / s) (8925.744 ...): the value is 1/|K| in mm^2 with R0^2. Colours between the handles are
blended in sRGB.

## Measured (colour of the surface, its position on the ramp)

surface | type | colour | position | 0.5 - sign 0.5 exp(-R/200)
--- | --- | --- | --- | ---
cylinder R 5 | Princ. Max | (247, 0, 142) | 0.0120 | 0.0123
R 20 | | (225, 0, 187) | 0.0472 | 0.0476
R 70 | | (129, 0, 255) | 0.1474 | 0.1477
R 140 | | (28, 71, 255) | 0.2509 | 0.2517
R 250 | | (0, 205, 223) | 0.3569 | 0.3567
R 500 | | (0, 255, 141) | 0.4590 | 0.4590
R 700 / 1000 / 1500 | | (0, 255, 115) / (0, 255, 103) / (0, 255, 100) | 0.485 / 0.497 / 0.500 | 0.4849 / 0.4966 / 0.4997
R 70 / 250, normal flipped | | (255, 147, 0) / (64, 255, 0) | 0.8530 / 0.6427 | 0.8523 / 0.6433
cylinder R 70 | Gaussian | (0, 255, 100) flat (K = 0) | 0.5 | 0.5
sphere R 100 | Gaussian | (178, 0, 255) | 0.1111 | value 1/K = 10000: 0.1106
saddle | Gaussian | (255, 112..130, 0) | negative side, 10000 .. 12000 mm^2 | K < 0
cylinder R 70 | Mean | (28, 71, 255) | radius 139.3 | 1/H = 140
sphere R 100 | Mean | (62, 0, 255) | radius 100.2 | 100
saddle | Mean | (0, 255, 100) flat | | H = 0 at the centre

Sign: a cylinder whose normal (du x dv) points to its axis is on the positive side; with u and v swapped
(normal outward) on the negative side. Princ. Max is the principal curvature of the larger magnitude with
its sign (the flipped cylinder's -1/70 is shown, not max(-1/70, 0) = 0).

Surfcore 0.119.0 gives these 13 colours within 1.4 / 255 and the same labels (smoke test).

Not compared: Princ. Min, Crv U / V / X / Y / Z (Surfcore: normal curvature along the parameter direction /
the axis projected onto the tangent plane), Use Bands, Min. / Max. Radius Limit, Transparency, editing the
ramp.
