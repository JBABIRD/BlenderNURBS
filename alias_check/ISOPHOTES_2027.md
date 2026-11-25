# Diagnostic Shade > Isophotes: recorded in Alias 2027.0.1 (2026-11-25)

Test part `isophotes/isophotes.igs` (Surfcore's IGES writer, imported at x 120000): quarter cylinders R 100 mm
(rational quadratic x linear, axis along y) making two half cylinders, normals outward (`cyl_out_*`) and inward
(`cyl_in_*`), and a sphere octant R 100 (`sph_oct`). Seen in the orthographic Top view at 3.676 px/mm (screen
pixels), so a pixel column x gives the normal n = (sin t, 0, cos t) with sin t = (x - 597) / 367.6.

## Window (Control Panel > Diagnostic Shade, shelf button "Isopho"; menu name Isophotes = SaddleHightlight)

L None; **Base Color white, Stripe Color black, Transparency 0.000, Count 8, Thickness 0.0100, Sharpness 0.500**,
Use Camera View Vector off, vector **(0, 0, 1)** with buttons X / Y / Z (prefs `mo_diagnosticshade_saddle_*`).
Every change asks "Visual State is applied to the Environment ... Edits will not be visible" (OK; they are
visible). The help page: "thin, sharp lines to indicate spots of the same brightness"; X / Y / Z "sets the
position of the light" (it acts as a direction: (0, 0, 1000000) looks the same as (0, 0, 1)).

## Measured

Vector X, Thickness 0.01: 1-pixel lines at columns 275, 367, 459, 551, 643 = n . X -0.876, -0.626, -0.376,
-0.125, +0.125 (the rest lie in the black part of the base shading). Vector Z: lines at n . Z = 0.125, 0.36,
0.62, 0.875 on both halves; outward and inward normals give the same picture (the line set is symmetric).
So the lines are where **n . v = -1 + (2k + 1) / Count**, k = 0 .. Count-1 (equal steps of n . v, not of the
angle).

Thickness 0.1, Sharpness 0, vector Z: hard black lines 17 px wide at n . Z = 0.875 and 7 px at 0.625: both
0.025 in n . v = **Thickness x the line spacing (2 / Count)**. Sharpness 0.5: a black core of half the width
and soft edges; Sharpness 1: darkest at the centre, fading over the whole width. With s = Count (n . v + 1) / 2,
d = |frac(s) - 0.5|, h = Thickness / 2, core = h (1 - Sharpness): stripe weight 1 for d <= core, else
(1 - (d - core) / (h - core))^2, 0 beyond h. The three measured pixel profiles agree within 0.09 (smoke test).

Between the lines the Base Color is lit by Alias' diagnostic light (here bright where the normal faces -x,
dark from n . x > 0.35, the same for every vector): the lines do not depend on it.

Surfcore 0.123.0: the same lines (material per pixel for width and softness, plus the line centres traced on
the displayed triangles and drawn 1 pixel wide in the stripe colour, as Alias draws even sub-pixel lines one
pixel wide).

Not compared: Use Camera View Vector (Surfcore: the view direction; in perspective the material uses the
direction to each point, the traced lines the view axis), Transparency, the Layer (L) option, the base
lighting (Surfcore: Blender's Material Preview lighting).
