file | expected Alias verdict at the shared edge | surfcore verdict
--- | --- | ---
01_surface_G0.igs | P only (position), not T | G0
02_surface_G1.igs | T (tangent), NOT C: negative control for curvature | G1
03_surface_G2.igs | C (curvature) along the whole edge | G2
00_surface_unaligned.igs | gap of about 8.9 mm, no continuity | None
10_curve_G2.igs | Curve Continuity: curvature continuous | G2
11_curve_G3.igs | curvature continuous; comb has no kink in its slope | G3
