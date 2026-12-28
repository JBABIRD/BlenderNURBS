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

## Alias 2027.1: Explicit Control, Flip Angle, 2D Rotation, Single Surface, Crown, To Surface (UI + API, 2026-12-13)

The same curve `dr_crv` (planar cubic, one span, CVs (180,-60,0) (210,-20,0) (250,-70,0) (290,-30,0)), pull Z. The
Explicit Control Options: U Degree 5, V Degree 1, Uniform Spans Explicit (default) / Maximum / Maximum Spans/Deg,
Spans 1, Segmentation option NURBS, Fitting method Surface UV (greyed). Length Mode stayed greyed (Default) with
3D and 2D Rotation.

| setting | result |
|---|---|
| -10 deg (Flip Angle from 10), length 10 | 3 x 1, 4 spans: the far row equals the 10-deg Double Sided "down" row with z +9.84808 |
| Angle Calculation 2D Rotation, 10 deg | the same CVs as 3D Rotation (the curve lies in the plane normal to the pull) |
| Explicit, -10 deg, Spans 1 | 5 x 1, 1 span; far row (181.389185,-61.041889) (198.907038,-38.029762) (217.786858,-40.736443) (241.395589,-52.595704) (266.623452,-56.011626) (291.227878,-31.227878), z 9.848078 |
| Explicit, -10 deg, Spans 3 | 5 x 1, knots 0 1/3 2/3 1; near row (180,-60) (186,-52) (198.666664,-42.000128) (219.444469,-40.999834) (242.222198,-49.000166) (266.000016,-47.999872) (282,-38) (290,-30); far row (181.389185,-61.041889) (187.269874,-53.248163) (199.160349,-43.927414) (218.848693,-42.61683) (241.819621,-50.707456) (266.405195,-49.846694) (283.080968,-39.400966) (291.227878,-31.227878) |
| Maximum, Spans 1 | 1 span (as Explicit 1) |
| Maximum, Spans 4, -10 deg | 5 x 1, 2 spans (knot 0.5) |
| Maximum Spans/Deg, Spans 4 | the same 2 spans (no difference found) |
| Maximum, Spans 100, 40 deg, length 50 | 5 x 1, 4 spans (0.25 0.5 0.75); far row (154.288496,-40.716372) (161.109029,-31.859228) (177.350766,-14.581879) (212.753434,-6.434359) (237.96237,-16.097243) (256.483918,-14.786083) (258.200363,-13.807636) (263.885764,-10.790395) (267.274026,-7.274026), z 38.302222 |
| Double Sided + Single Surface, 10 deg | one surface 3 x 1, 4 spans, v knots -1 1: row 0 the "down" far edge (z -9.84808), row 1 the "up" one |
| Crown Proportional 0.2, 10 deg | 3 x 2, 4 spans; middle row (182.45679,-61.84259,5.61863) (189.33931,-52.40526,5.62274) (204.38937,-44.20477,5.61879) (230.62692,-48.07996,5.6155) (260.50287,-51.73451,5.62084) (281.60013,-42.59286,5.62) (292.17152,-32.17152,5.61863); Crown Type shows Central (so mo_draft_crown_type 1 = Central); Double Sided greyed while a crown is on |
| To Surface, 10 deg, plane z = 6 + 0.04 (x - 180) + 0.02 (y + 40) | 3 x 1, 4 spans; far row on the plane: (179.212831,-59.409623,5.580321) (186.728462,-49.173255,6.085672) (203.61233,-39.933283,6.945822) (231.281672,-43.666331,7.977941) (259.901448,-47.063708,9.054792) (278.991617,-38.480234,9.990063) (288.681658,-28.681658,10.573633) |

Rules found:
- Explicit Control fits the exact draft edges (the near one is the curve) with U Degree and uniform spans in the
  curve's parameter, the least-squares fit with the ends fixed as in the default draft: Spans 1 and 3 within 3e-5 mm.
- Maximum: start with 1 span and halve every span while a span's rulings are more than 0.1 deg off (1 span 0.237 deg,
  2 spans 0.081 at -10 deg: 2 spans; at 40 deg 1 -> 2 -> 4, 4 spans 0.091 deg). Spans is the cap. The 40-deg far row
  is 0.075 mm (alternating) from the plain fit; no sampling or two-stage refit explained it (a degree-3 draft
  refitted: 0.23 mm). It is within Alias' own 0.1 deg (0.086 deg over the 50 mm ruling).
- Single Surface: the two drafts as one surface, parameter across -1 .. 1 (the curve at 0).
- Crown (degree 2): each middle CV is the middle of its CV ruling plus 2 x height (height = 0.2 x that ruling's
  length) along the ruled surface's normal Su x Sv at the closest point of the near CV on the near edge curve (within
  4e-4 mm; Surfcore's CV-polygon normal was 0.25 mm off; the exact draft's normal at the Greville parameters 0.07).
- To Surface: the spans of the draft, the far row the fit of the rulings cut by the surface: the exact rulings, ends
  fixed: 0.005 mm; Surfcore's build (the fitted long draft's rulings, ends free) about 0.006 mm.

Surfcore v0.304.0 builds Explicit Control (Explicit / Maximum, Maximum Spans/Deg as Maximum), the Single Surface
parameter and the crown's normal this way. Smoke test "Draft Explicit Alias". Not compared then: Radial, Intersect
Flanges, Flip Surface, Type Normal, Crown Absolute / Shape / Position / End, 2D Rotation (all but the first two: below).

## To Surface on curved targets, Retain Vector (Alias 2027.1, 2026-12-27)

`draft_to_surface_2027.json`: three cubic curves (two flat, one in space; 10, 30, 10 degrees) and bicubic targets. Alias: 3 x 1 with the spans of the draft without To Surface (4, 7, 4, knots
halved as there); the far edge lies on the target to 0.007, 0.002 and 0.010 mm. Surfcore: the same degree and knots, far CVs within 0.010, 0.014 and 0.016 mm of Alias' (0.008, 0.002, 0.011 mm
off the target). A fit of the exact rulings with the ends fixed is no closer (0.011, 0.015 mm); left as it is.

Retain Vector: pressed with Z it leaves a construction vector ("Vector"); after pressing it with Manip on, a second one ("Vector#2") and Draft Vector Options stood on Picked: the new vector is
then the tool's. Surfcore does the same since 2026-12-28 (history keys `picked_vector`, `pull_way`: the draft follows the vector; drafts without them keep their pull). Where the vector stands cannot be read through the API. (No unpicked state recorded: the buttons lie below the visible part
of the control window and take no click until it is scrolled.)

## From surface edges, both types (2026-12-26, draft_edge_2027.json: 22 cases, length 10, a bicubic patch)

- Type Normal: the ruling n cos a + (n x tangent) sin a, the far row fitted like Type Draft's (1 span at 0 degrees, 2 at 20); Surfcore used the
  flange's fit (4 spans, 0.004 mm off). Crown works in Type Normal too (0.01 mm).
- Double Sided and Flip Surface: every ruling reversed, one straight line through the edge, in both types. Surfcore's second Type Normal draft
  was tilted to the same side (6.4 mm off), and its "Flip side" only mirrored the tilt (that is Alias' Flip Angle).
- Crown Absolute with Shape 1.5 (Alias takes 2 as 1.5), Position 0.4 / -0.3, Crown Flip: exact with the existing rule (0.001 mm).
- Crown Type End: the crowned section of the same chord length, turned about the edge until it leaves along the draft: turn = atan(4 h / L)
  (h 2, L 10: 38.66 degrees). Surfcore moved only the far CV (7.2 mm off). Recorded with shape 1, position 0 only; others by the same turn.
- 2D Rotation on a rising edge: exact.
- Length Mode Projected from an edge: the ruling is so long that its end is Length away from the surface the edge belongs to (closest point, the
  surface carried on past its edges in its own shape when the draft tilts away from it): 10.0000 at the ends in seven surfaces, both types,
  angles 0 / 10 / 20 / 30. The second side of Double Sided is as long as the first. Surfcore divided by the cosine (0.83 mm off at a slope of 0.31);
  free curves keep that (as recorded above), and so do curves on a surface in Type Draft (not recorded).

Not found:
- The side a positive angle tilts to from an edge: on patches along the axes always toward -X / -Y, whichever end of u or v the edge is and whichever way
  u and v run; on patches turned by 30, 60, 100, 135, 240, 300 degrees toward the patch, by 150 and 200 away from it. Not the pick's place either.
  Surfcore keeps tilting away from the patch; Flip Angle gives the other side.
Still not compared: the manipulators.

## Radial (Alias 2027.1, 2026-12-27, draft_radial_2027.json: 8 surfaces from curves in space)

Radial keeps the tangent planes of 3D Rotation (the surface's normal at the angle to the plane normal to the pull, everywhere) and lays the rulings in them square to the curve. With the
curve rising at s against that plane, the ruling leans sideways by asin(sin(angle) / cos(s)). A curve in a plane normal to the pull: no difference. Length as it is, along the ruling.
- **Refit off**: degree 3 x 1, the spans halved as without Radial. Surfcore's option Radial: 0.0015 mm (two curves), 0.027 (a strongly bent one, Alias has one span less).
- **Refit on** (Alias' default as soon as Radial is on; `draft_radial_refit_2027.json` has five more curves at 20 and 0 degrees): degree 3 x 2. Read from the 15 recordings:
  - The surface is the same one (its slope against the pull is the angle everywhere), but the lines across are its **geodesics**: they leave the curve square to it and run straight on in the
    rolled-out surface for Length; past the curve's ends the surface goes on in its tangent plane there. (Straight rulings are up to 0.33 mm beside them.)
  - First row: the curve with the new knots. Last row: the least-squares fit of the lines' ends, evenly in the parameter, **ends and end directions held, their lengths free** (decided by the
    curves with one or two spans: 0.0001, 0.011 and 0.023 mm; with the ends alone held 0.93, 0.16 and 0.37). Middle row: the fit of 2 x middle - 1/2 (start + end), only the ends held.
  - **What makes Alias halve a span was not found.** No single measure (twelve tried: distance, distance square to the surface, slope, direction and length of the lines, at the curve, the middle and
    the far edge) tells the 98 halved spans from the 202 kept ones; the best one misses 35. Alias keeps one span 0.12 mm off the exact surface (curve 2 at 0 degrees) and halves
    others that are 0.001 mm off, beside the place where the lines run off the curve's end.
    Other lengths (`draft_radial_refit_lengths_2027.json`, 2 to 40 mm) show that the halving closes in on that place, where the last row has a kink. It is no rule yet: curve 2 at 20 degrees
    (10 mm) keeps the span 0 to 1/2 with the kink inside and 0.068 mm off; at 0 degrees with 20 mm it halves 1/2 to 1, without a kink and 0.050 mm off. About 2000 more measures (each of the old
    ones at points or over parts of a span, scaled by its width) were chosen on the 300 spans of before and tried on the 80 new ones: the best misses 28 and 7 (the angle between the
    surfaces along the middle). The best of so many still misses one in eleven, so it was not built. Surfcore's 0.01 mm misses 46 and 10.
  Surfcore (option Refit, history key `refit`; older drafts have none): this geometry, a span more than 0.01 mm off the exact surface halved. With one span only the middle row's end directions
  are those of the rulings square to the curve. Largest distance at the same parameters in mm, spans here / in Alias:

  x5 | x3 | x2 | a1 | b1 | 0: 20, 0 | 1: 20 | 1: 0 | 2: 20 | 2: 0 | 3: 20 | 3: 0 | 4: 20 | 4: 0
  --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | ---
  0.029 | 0.017 | 0.005 | 0.017 | 0.004 | 0 | 0.012 | 0.0001 | 0.078 | 0.132 | 0.043 | 0.056 | 0.015 | 0.016
  11 / 15 | 8 / 10 | 4 / 4 | 13 / 19 | 6 / 6 | 1 / 1 | 10 / 12 | 1 / 1 | 6 / 2 | 7 / 1 | 15 / 10 | 15 / 9 | 9 / 12 | 9 / 12

  (Curves 2 and 3: Alias' own distance from the exact surface.) Other lengths: curve 2 at 0 degrees with 5 mm 0.069 (5 / 1), 20 mm 0.005 (6 / 6), 40 mm 0.016 (6 / 5); curve 4 at 20 degrees with
  2 mm 0.008 (7 / 13). Not recorded, so built without Refit: Explicit Control, a crown, To Surface, Single Surface, a variable angle or length, Length
  Mode Projected on an edge. Recordings wanted: curve 4 with Refit and
  Crown Absolute 1; with Double Sided + Single Surface; with Explicit Control, degree 3, 4 spans.
Without Radial Surfcore was 2 to 5.7 mm from these.

## The side of free curves (Alias 2027.1, 2026-12-27, draft_sides_2027.json: 44 single curves, 8 chains; +20 degrees, pull Z)

Surfcore tilted every curve to the left of its direction. Alias:
- a straight curve: the left (8 of 8, both directions of four lines);
- else the turn from the first to the last tangent about the normal of the best plane through the curve (normal on the pull's side): a turn to the left tilts to the right
  and the other way round, i.e. to the outside of the bend. Reversing the curve changes nothing. Not the enclosed area (wrong for 3 of 11 flat S-shaped curves). Under 1 degree: the left;
- curves that meet end to end in one run: the whole chain counts as one curve and tilts to one side (8 of 8 chains).
Eight curves in space were recorded after the rule was fixed: 7 right. Of all: 49 of 52; wrong: two curves in space ("h0", "w0") and an arc in a plane along the pull
(there is no left or right turn; four recorded, no order seen). Closed curves were not recorded: the left as before.
New drafts have `side_rule` in their options (Query Edit); older ones keep their side.

## Intersect Flanges (Alias 2027.1, 2026-12-27, draft_flanges_2027.json: 8 cases, lines and curves in space, leaning apart and into each other)

- **Trim Convert** (default): the far edge of one flange, carried on, meets the other flange's surface at the height v (0 at the curve, 1 at its far edge). The flange for which v <= 1
  ends there; the corner line is the straight line from the corner to this point, and the other flange's far end is this line carried on by 1 / v (it is then up to 0.02 mm off
  that flange's own far edge). So both end edges lie on one line. Exact to 0.000001 mm at three corners, two of them not used to find it. Surfcore ended each flange where its
  own edge meets the other (0.1 mm off). Degree and knots stay; the far row is fitted (0.004 to 0.025 mm from Surfcore's).
- **Trim**: flanges that lean into each other are the plain drafts, trimmed. Those that lean apart are carried on by half of their length (parameter range), first at the
  start, then at the end by half of the longer one (knots -0.5 .. 1.75), then trimmed. Surfcore carried them on only as far as needed.
History key `"miter_rule": "ALIAS2027"`; without it as before. With a crown and as a Single Surface not recorded (Surfcore's own way, as before).
