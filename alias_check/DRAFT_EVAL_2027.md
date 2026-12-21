# Diagnostic Shade > Surface Evaluation > Draft Angle: recorded in Alias 2027.0.1 (2026-11-25)

Test part `draft/draft_walls.igs` (Surfcore's IGES writer, imported at x 90000): ten plane walls 50 x 50 mm,
degree 3 x 1, normal (du x dv) = (cos a, 0, sin a), so the draft angle against the pull direction +Z is
a = -10, -2, -1, -0.5, 0, 0.5, 1, 2, 10 and 90 degrees (the last one horizontal, facing up).

## Window (Control Panel > Diagnostic Shade, SurEvl, Shader Settings)

L None; Surface Evaluation, T **Draft Angle**; **Positive Draft on, Pos Draft Angle 1.000, Pos Tolerance
0.000; Negative Draft on, Neg Draft Angle -1.000, Neg Tolerance 0.000**; Transparency 0.000; Vector Control:
Show Pull Direction As **Vector** (0, 0, 1), buttons X / Y / Z, Update From Selection, Show Manip; Curve
Control: Create Curves, Delete Curves, CoS, **Zero Degree on**, Show Curves Only off, Subdivision 6. (Prefs:
`mo_diagnosticshade_draft_*`.) The shading is flat.

## Colours (sRGB) and rule, a = asin(n . d) in degrees

setting | -10 | -2 | -1 | -0.5 | 0 | 0.5 | 1 | 2 | 10 | 90
--- | --- | --- | --- | --- | --- | --- | --- | --- | --- | ---
defaults | G | G | R | R | R | R | R | B | B | B
Pos Tol 1, Neg Tol 1 | G | G | Y | Y | R | C | C | B | B | B
the same, Positive Draft off | G | G | Y | Y | R | R | R | R | R | R

B blue (0, 0, 250): a > Pos Draft Angle. C cyan (32, 230, 230): Pos - Pos Tol < a <= Pos. G green
(0, 250, 0): a < Neg Draft Angle. Y yellow (230, 230, 32): Neg <= a < Neg + Neg Tol. R red (250, 0, 0):
otherwise (out of draft); a side switched off is red. Exactly +-1 degree is red with tolerance 0.

Surfcore 0.120.0 gives the same 30 colours (smoke test).

Not compared / not built: the boundaries between colours (Surfcore colours the display vertices, so a
boundary is blended across one display triangle; Alias draws it sharp), Create Curves / Zero Degree (the
curves on surface at the draft limits), Show Manip, Show Pull Direction As Rotation, Update From Selection
(Surfcore: X / Y / Z / View buttons and the typed vector), Transparency, the other Surface Evaluation types
(Deviation Map, Contact Analysis).

2026-12-18: the borders between the colours are sharp in Surfcore too: the display's points keep their exact angle, a material compares it with the limits at
every pixel (Material Preview while the shade is on, as Isophotes and Iso Angle; before, the Solid view's vertex colours). On a half cylinder the colours change
at the right place within one pixel (`python dev/run_checks.py --events dev/events_draft_angle.py`). Another limit changes only the material.
