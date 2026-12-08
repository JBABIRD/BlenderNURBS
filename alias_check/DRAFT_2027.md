# Multi-Surface Draft: recorded in Alias 2027.0.1 (2026-11-09)

Units mm. Input: free curve c2 (300,0,0) (300,100,30) (300,200,30) (300,300,0), degree 3, 1 span.

Alias defaults (dialog): Type Draft, Draft Angle 0, Length 10, Angle Calculation 3D Rotation,
Length Mode Default, Crown Mode Off, To Surface / Radial / Double Sided / Intersect Flanges off.
Pull direction +Z (manipulator). The draft tilts toward -x for a positive angle.

draft angle | Alias degree / spans | Alias CV box | Surfcore 0.18.4
--- | --- | --- | ---
0 | 3 x 1 / 1 x 1 | (300,0,0) .. (300,300,40) | identical
10 | 3 x 1 / 1 x 1 | (298.2627,0,0) .. (300,300,39.8481) | same structure; x min 298.2635

So Alias keeps the curve's degree and spans along the draft (U) and is linear across (V). The
direction is pull * cos(angle) + (pull x tangent) * sin(angle); Surfcore interpolates the far
edge at the curve's Greville parameters. The remaining 0.0008 in x min is unexplained
(Alias' "3D Rotation" may differ slightly from this direction away from the middle of the curve).
Before 0.18.4 Surfcore fitted 4 spans of degree 3 and its default length was 0.1 instead of 0.01.

## Alias 2027.1: the fit along a varying draft direction (UI + API, 2026-12-08)

Curve `dr_crv`: planar cubic, one span, CVs (180,-60,0) (210,-20,0) (250,-70,0) (290,-30,0), knots 0 1; pull Z,
length 10. The control window: Type Draft, Draft Angle, Flip Angle, Length, Angle Calculation 3D Rotation, Length
Mode, Crown Mode Off, To Surface, Radial, Double Sided (with Single Surface), Intersect Flanges, Flip Surface,
Explicit Control, Draft Vector Options X / Y / Z; Update, Undo All, Next. The surface is made with Update.

| setting | result |
|---|---|
| angle 0 | 3 x 1, 1 span: the curve and the curve + 10 z (as Surfcore) |
| angle 0, Explicit Control | 5 x 1, 1 span: the exact degree raise (as Surfcore) |
| angle 10, Double Sided | two surfaces, each 3 x 1, 4 spans (u knots 0 .25 .5 .75 1) |
| angle 31 | 3 x 1, 7 spans: u knots 0 .125 .25 .375 .5 .625 .75 1 |
| angle 31, length 11 / 13 / 14 / 15 | 7 spans, the same knots |

Far-edge CVs (mm), 10 deg up: (178.61081,-58.95811,9.84808) (186.28255,-48.62085) (203.62283,-39.38834)
(231.35749,-43.35487) (259.84944,-46.91064) (278.98375,-38.52133) (288.77212,-28.77212); down: (181.38919,-61.04189,
-9.84808) (188.71745,-51.37915) (203.87717,-43.11166) (230.51751,-46.64513) (260.15056,-50.58936) (281.01625,-41.47867)
(291.22788,-31.22788). The near rows are the curve refined at the new knots. 31 deg (z 8.57167): (175.8797,-56.90977)
(179.93778,-51.49819) (188.72484,-43.31375) (203.31535,-38.1639) (217.81047,-37.9911) (231.96705,-39.90548)
(245.8927,-41.74093) (263.88896,-41.34936) (276.99798,-35.62574) (286.35813,-26.35813).

Rule (all within 9e-5 mm):
- The exact draft direction at t is pull cos(a) + (pull x tangent) sin(a), the far edge C(t) + length * direction.
- The far row is the least-squares fit of that edge, ends fixed, samples evenly in the curve's parameter (the
  continuous L2 fit; the Greville interpolation Surfcore used before is 0.19 mm off on 4 spans).
- Spans: start with the curve's knots; every span whose fitted rulings leave the exact direction by more than
  **0.1 deg** (Alias' tangent tolerance) is bisected in the curve's parameter; repeat. At 10 deg the 4-span errors
  are 0.092 / 0.063 / 0.051 / 0.034 deg (kept), the 2-span ones 0.35 / 0.20 (split); at 31 deg 4 spans give 0.24 /
  0.17 / 0.14 (split) / 0.088 (kept). A position tolerance is not used: the length does not change the spans (the
  10-deg 4-span result is 0.016 mm off in position, more than 0.01).
- Double Sided: the second surface runs along -pull with every ruling the first one's reversed (one straight
  surface through the curve), not mirrored.

Surfcore v0.183.0 builds drafts this way (`surftools.draft_alias`; drafts made before keep the old build in
history); Double Sided reverses the rulings (before, both tilted to the same side). Smoke test "Draft Alias fit".
Not measured: rational curves (Surfcore keeps the old build for them), curves with several spans, edge drafts.

### A curve of three spans (2026-12-08)

`dr3_crv`: cubic, real knots 0 1 2 3, CVs (180,-160) (200,-120) (240,-170) (270,-110) (300,-150) (330,-120), z 0;
angle 20, length 10: 27 spans, knots 0 .125 .25 .375 .5 .625 .75 .875 .9375 1 1.0625 1.125 1.25 ... 1.875 1.9375 2
2.0625 2.125 2.25 2.375 2.5 2.625 2.75 3 (bisection from the curve's own knots, sixteenths beside the knots).
Surfcore v0.183.0's rule gives 28 spans (it also splits [2.75, 3]: 0.126 deg on the 12-span pass); on Alias' knots
its far edge is within 0.0023 mm of Alias' (largest near the ends). Checking the angle only at 1/3 and 2/3 of each
span gives Alias' 27 here but 6 instead of 7 spans on the one-span curve at 31 deg; the surface-normal angle gives
21. Open. 2026-12-08: the fit on Alias' knots is 0.0018 mm off whatever the samples (per span 2..60, global
100..8000) or end conditions (exact end derivatives 0.011, tangent directions 0.0017); splitting only the worst span
per round, or the spans within 0.1 % of the worst, gives 27 here but 6 instead of 7 at 31 deg; all at once stays the
rule that fits the one-span results.
