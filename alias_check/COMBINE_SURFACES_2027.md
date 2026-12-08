# Combine Surfaces (Alias 2027.1, UI + API, 2026-12-08)

Control window "Combine Surfaces Control" (palette Surfaces > Combine Surfaces, option box): Explicit Control
Options U Degree 3, V Degree 3, U Spans 3, V Spans 3; Fitting Method: CV Guide Edge None; Smoothing: U Smooth 0,
Auto Smooth U off, V Smooth 0, Auto Smooth V off, Max Smoothing Deviation 1 (grey); Extend: U / V edges 0 ...
Prompt "Pick/Unpick surfaces to combine, then hit Build", then "Change parameters and hit Update to recombine
surfaces". The result is `combination_surface`; the deviation is shown at the surface ("max=").

Test: two bicubic one-span patches side by side, built over the API, C1 across the shared edge (x 400 .. 500 and
500 .. 600, y 200 .. 300; CVs in the dev data). Results (knots uniform 0 .. 1):
- defaults: degree 3 x 3, 3 x 3 spans, max=0.302; corners exact; CVs e.g. on the straight edge x = 400 (y):
  200, 215.24332, 236.93939, 263.06061, 284.75668, 300.
- 1 x 1 spans: that edge 200, 232.92483, 267.07517, 300 (the input's CVs are 200, 233, 267, 300).
- 1 x 3 spans: the u = 0 and u = 1 columns equal those of 3 x 3, the v = 0 row equals that of 1 x 1: the boundary
  curves are fitted on their own, depending only on their own spans.

Rule of the CVs not found: the straight edge is not reproduced at the input's parameter (an exact cubic there, which
any pointwise least squares at affine parameters reproduces), so Alias assigns other parameters. Ruled out:
least squares on samples at the input's or chord-length parameters (8.75 mm off in CVs on 3 x 3), parameter
correction (0 to 30 steps), fits regularised by first / second / third derivative energy with 4 .. 40 samples.
Alias' surface lies 0.31 mm from the inputs; a plain least-squares fit 0.14 mm.

Surfcore v0.184.0: Explicit Control as Alias' defaults (U / V degree and spans 3, one fit with the outer corners
kept); the earlier fewest-spans fit stays as Spans: Within tolerance. CVs differ from Alias' (rule above unknown);
smoke test "Combine surfaces Alias" (structure, corners, within Alias' 0.302 mm).
