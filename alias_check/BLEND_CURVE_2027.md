# Blend Curve (Blend Curve Toolbox > new): recorded in Alias 2027.0.1 (2026-11-11)

Blend Curve Options (double-click "new"): Knot Spacing Uniform (Chord), Shape Type Relaxed (Tight),
Curve Degree 5 (1, 2, 3, 5, 7), Auto Align at Surface Curves on, Curve to Curve Continuity G2 (G0),
Pivot Position First Blend Point (Origin, Curve Center). Toolbox: new, pt add, edit, planar, detach,
mk mst, pt loc, pt ray, pt G0, geomtr, deg 1, chord, relax.
Workflow: "new", Ctrl+click near the end of the first curve, Ctrl+click near the end of the second.
Result blend#N, degree 5, 1 span (6 CVs).

CVs read off the screen (Top view, 1.92 px/mm, about +-0.5 mm):

1. Lines (150,-150)-(250,-150) and (350,-50)-(450,-50), blend from the first end to the second start:
   (250,-150) (270,-150) (290,-150) (310,-50) (330,-50) (350,-50). Tangent lengths 20, 20 / 20, 20.
2. Lines (500,-150)-(600,-150) and (750,-50)-(750,50):
   (600,-150) (659.9,-150) (707.3,-150) (750,-122.4) (750,-89.6) (750,-50).
   Lengths along the tangents: a = 59.9, b = 47.4 (start), c = 39.6, d = 32.8 (end).

3. Lines (500,150)-(600,150) and (650,250)-(650,350): (600,150) (620.3,150) (636.5,150) (650,178.1) (650,209.9)
   (650,250): a = 20.3, b = 16.2, c = 40.1, d = 31.8.

4. Lines (850,-500)-(950,-500) and (1050,-400)-(1120.71,-329.29) (45 degrees; the tangent lines meet at the first
   end), 3.5 px/mm: (950,-500) (P1 hidden under P0's marker) (959.6,-500) (978.7,-471.1) (1009.9,-440) (1050,-400).
5. Lines (850,-650)-(950,-650) and (1010,-530)-(1110,-530) (parallel, chord 60 x 120): (950,-650) (961.7,-650)
   (973.7,-650) (986,-530) (998,-530) (1010,-530): all four tangent lengths 12 = 0.2 x 60 (|chord| / 5 would be 26.8).

6. Curved end: CV curve (800,-480) (850,-480) (900,-460) (930,-430) (degree 3, 1 span) to the line (990,-340)-(990,-310):
   (930,-430) (953.7,-406.0) (966.0,-377.7) (990,-365.7) (990,-351.7) (990,-340). Surfcore v0.28.0: (954.0,-406.0)
   (965.5,-378.5) (990,-367.0) (990,-352.0): within 1.3 mm (G2 to the curved end included).

Adopted in v0.28.0 (core align::relaxed_start, test blend_curve_relaxed_like_alias): the blend starts from the
parabola P0, K, P5 when the end tangent lines meet ahead of both ends at K, otherwise from the cubic with tangent
lengths of a third of the chord's projection on each tangent; raised to degree 5, then aligned G2 as before (which
moves the second CVs onto the tangent lines). Result: tangent lengths within 0.3 mm of Alias, second CVs within
2.5 mm (cases 2 and 3 are about 2 mm short of Alias there), case 1 identical.

Pattern in cases 2 and 3 (end tangents meet at a corner K): P1 = P0 + 0.4 (K - P0), P2 = P0 + 0.72 (K - P0), and the
same from the other end (0.4 = degree elevation of the quadratic P0, K, P5; P2 is then moved onto the tangent line
for G2, a little further than the elevated quadratic's 0.7). Case 1 (parallel tangents, no corner) instead gives
P1, P2 at 0.2 and 0.4 of the chord's projection: the elevated cubic Hermite with tangents of the chord length.
With a, c fixed, minimising |C'''|^2 gives b = 5/6 a, d = 5/6 c (Alias 0.8).

Surfcore's blend (core blend_curve, tangent length |chord| / 5 for all four): case 1 gives 28.28 (Alias 20),
case 2 36.06 for all four. Candidates for Alias' "Relaxed" shape (free tangent lengths, G2 to the lines):
- minimum of the integral of |C''|^2: case 1 exact (20 x 4), case 2 (48.5, 41.5, 32.3, 27.7): about 20 % short.
- |C'|^2: case 2 negative lengths; |C'''|^2: (75, 50, 50, 33.3); bending energy and curvature variation: far.
- |C''|^2 + 0.063 |C'''|^2: (59.5, 49.0, 39.7, 32.7), within 1.6 mm, but the weight was fitted to these numbers.
These energy ideas were not adopted (see the rule above). Not recorded: G0/G1/G3, Tight, blends in 3D.

## Exact CVs read over the Alias MCP (Alias 2027.1, 2026-12-07; defaults: Relaxed, degree 5, G2)

Workflow: Blend Curve Toolbox > "new" before EACH blend (without it the next Ctrl+clicks extend the same blend
into more spans), Ctrl+click near the end of the first curve, Ctrl+click near the start of the second.
All results degree 5, 1 span, non-rational. (mm, z = 0)

| inputs | CVs |
|---|---|
| lines (500,-150)-(600,-150), (750,-50)-(750,50) | (600,-150) (659.981609,-150) (707.911256,-150) (750,-121.940837) (750,-89.98774) (750,-50) |
| lines (0,0)-(100,0), (200,100)-(300,100) (parallel) | (100,0) (120.000164,0) (140.000129,0) (159.999871,100) (179.999836,100) (200,100) |
| lines (330,0)-(380,0), (405,50)-(405,100) | (380,0) (389.996935,0) (397.985209,0) (405,14.029581) (405,30.00613) (405,50) |
| cubic (430,0)(480,0)(530,20)(560,50), line (620,140)-(620,170) | (560,50) (583.985112,73.985112) (596.21402,102.194175) (620,114.383579) (620,127.981049) (620,140) |
| lines (0,0)-(100,0), (240,69.282032)-(265,112.583302) (60 deg corner) | (100,0) (139.992777,0) (175.356084,0) (208.979619,15.553156) (223.99987,41.568995) (240,69.282032) |
| lines (330,0)-(400,0), (470,51.961524)-(445,95.262794) (120 deg) | (400,0) (439.969295,0) (468.527604,0) (488.997486,19.056914) (481.985421,31.202166) (470,51.961524) |
| cubic (430,0)(480,0)(530,10)(560,10), line (620,60)-(620,100) | (560,10) (583.992644,10) (603.164502,4.669936) (620,22.987876) (620,40.00613) (620,60) |

Fractions of the distance from the blend end to the corner K of the tangent lines (first CV, second CV):
90 deg: 0.399877, 0.719408 at both ends whatever the side lengths (150 x 100 and 25 x 50 alike); 60 deg (sides
100 / 80): 0.399928, 0.753561 / 0.400003, 0.775504; 120 deg (100 / 60): 0.399693, 0.685276 / 0.399512,
0.633254; 90 deg next to a curved end: line side 0.399877, 0.740242. Parallel lines: 0.2 / 0.4 of the chord's
projection (exact to 2e-4 mm).

So close to the quadratic P0, K, P5 raised to degree 5 (0.4, 0.7) but not equal: the second CVs lie 1.3-1.9 % of
|K - P0| beyond the raised quadratic's third CV projected onto the tangent line, and the rule is neither affine
invariant (60 / 120 deg differ from 90 deg) nor a function of the angle alone (the two ends of one corner differ).
Tried and rejected (none fits the 90 deg ratios): least |C^(k)|^2 (k = 1..4) and pairs of them, least change of the
raised quadratic in |d^(k)|^2, control-polygon difference energies and pairs. Surfcore (raised quadratic, the
third CV projected) is 0.0002 mm off for parallel lines and 1-3 mm off for corners. Rule still open.

## Freeform Curve Blend (Curves palette)

Control window: Side 1 / Side 2 Continuity G1 Tangent, Alignment Curve Flow, Flip 1 / Flip 2, Planar off, Closest Point off,
Blend Control Shape, Lock Shape Controls on, Side 1 / Side 2 Shape 1.0, Rebuild off; Update, Undo All, Next; Build button.
Superseded: measured exactly in FREEFORM_CURVE_BLEND_2027.md (the blend joins the curves' middles, t = 0.5);
Surfcore v0.165.0 follows it.

### Decomposition (2026-12-08, from the exact CVs above)

Start from the quadratic P0, K, P5 raised to degree 5 and its 2nd / 4th CVs (P2, P3) projected onto the tangent
lines (fractions of the distance to K: P1 0.4, P2 0.7 + 0.1 (P5 - K).t0 / d0, the same from the other end). Alias'
CVs differ from that by small slides along the lines (fractions of the own side):

| corner | P1 | P2 | P3 | P4 |
|---|---|---|---|---|
| 90 deg (150 x 100 and 25 x 50 alike) | -0.000123 | +0.019408 | +0.019408 | -0.000123 |
| 120 deg (100 / 80) | -0.000072 | +0.013561 | +0.013010 | +0.000003 |
| 60 deg (100 / 60) | -0.000307 | +0.015276 | +0.016583 | -0.000486 |

For 90 deg every decoupled quadratic energy gives side-proportional results, as measured; with P1 fixed at 0.4 the
optimum P2 fraction is 0.6833 for |C''|^2 and 0.7333 for |C'''|^2 (Alias 0.7194). Smallest change of the curve
(integral |dC|^2 .. |dC'''|^2) to reach G2 from the raised quadratic: 1-23 mm off. The tiny P1 / P4 moves suggest
an iterative step; rule still open.

## The Relaxed G2 rule (solved 2026-12-09, Surfcore v0.215.0)

Alias' blend follows its input curves (history), so one blend#2 between two lines was re-read over the Alias MCP
after moving line b through 140 planar positions (turns of 5..175 degrees at side ratios 1/6 .. 6), 30 random
spatial ones and near-parallel ones (alias_check/blend_curve_relaxed_2027.json).

Result: the CVs minimise a fixed quadratic form E = sum G[i][j] P_i . P_j of the six control points over the free
positions (P1, P2 on the start's tangent line, P3, P4 on the end's). The optimality conditions are linear in G, so
G's rows follow from the measurements by a null-space fit (rows 1 and 2; rows 3 and 4 by symmetry; each row sums
to zero; the fit leaves a second null direction that changes no result):

    row 1:  4.224494469  -6.337905195  -1.500309501   0.293219887   8.143506833  -4.823006493
    row 2:  0.619778017  -1.500309501   1             -0.195439475   0.293219887  -0.217248928

Fitted on the planar cases and 20 spatial ones, it predicts the 10 other spatial ones within 0.00001 mm, the
near-parallel ones (where the tangents run backwards, e.g. P1 244 mm behind P0 at 1 degree) within 0.003 mm (read
to 1e-4 mm, ill-conditioned) and every older case of this file. It is not a combination of the usual integral
energies (|C^(k)|^2, k = 1..5) nor of control-polygon differences; its origin is unknown.

Curved ends: P2 (P3) lies off the tangent line by 5/4 k a^2 (k the input's curvature vector, a the tangent length,
which gives G2); Alias finds it by iteration with the offset held in the energy (both recorded curved cases exact
to 1e-6 mm; the true minimum with the offset depending on a is different).

So the start shape of v0.28.0 (the raised quadratic P0, K, P5) was close only for corners ahead of both ends; with
K behind an end Surfcore used another shape. Surfcore v0.215.0 builds the G2 / G2 blend (tangent scales 1) from
this rule directly (core align::relaxed_g2; tests blend_curve_relaxed_exact_alias, smoke test). Not measured: other
continuities and degrees, Tight, blends to surfaces.

## Shape Type Tight (2026-12-09, Surfcore v0.216.0)

Blend Curve Options: Knot Spacing Uniform / Chord, Shape Type Relaxed / Tight, Curve Degree 1 2 3 5 7, Auto Align at
Surface Curves, Curve to Curve Continuity G0 / G2, Pivot Position. A Tight blend (degree 5, G2) measured the same
way (34 planar, 12 spatial, 3 near-parallel positions, data under "tight" in blend_curve_relaxed_2027.json) follows
the same kind of rule with another form:

    row 1:  4.010128748  -5.194758801  -1.695689445  0.247982896  5.313906388  -2.681569785
    row 2:  0.765352613  -1.695689445  1.000000000  -0.146243547  0.247982896  -0.171402516

Held-out spatial cases within 0.000001 mm, near-parallel within 0.000005 mm; from the curved end (cubic (430,0)
(480,0) (530,10) (560,10) to the line (620,60)-(620,120)) exact with the same curvature iteration: (560,10)
(580.536437,10) (599.00321,6.094951) (620,26.926237) (620,42.886302) (620,60). At 90 degrees the tangent CVs sit at
0.34227 and 0.65005 of the way to the corner (Relaxed: 0.39988, 0.71941). Tight's near-parallel blends stay short
(no backward tangents). Surfcore v0.216.0: Blend Curve's Shape Type option.

## Curve Degree 7 and 3 (2026-12-09; degree 7 built in v0.219.0)

Relaxed, Curve Degree 7, G2: one span, 8 CVs (two on each tangent line, P3 and P4 free in space). 22 planar and 12
spatial positions (data under "degree7" in blend_curve_relaxed_2027.json; between (60,100)-(120,100) and (200,160)-(200,220):
(120,100) (142.850099,100) (162.298095,100) (178.677192,109.022864) (187.969514,115.992106) (200,128.276429)
(200,142.862426) (200,160)) fit a fixed quadratic form of the 8 CVs as well (fitted on 28, the other 6 spatial
ones within 0.000001 mm; the fit leaves several null directions, so cases far from these may need more data).
Curve Degree 3 with G2 gave 3 spans (6 CVs), but the second pick missed the line: not conclusive. Surfcore's blend
degree still follows the continuities (G2 / G2: 5); a Curve Degree option is not built (built in v0.219.0, see below).

### Degree 7 from curved ends (2026-12-09)

blend#2 (Relaxed, Curve Degree 7, G2) between two cubics, their CVs moved through history (curved, spatial ends;
9 positions, "degree7_curved" in blend_curve_relaxed_2027.json): the same quadratic form, with P2 (and P5) off the
tangent line by 7/6 kappa a^2 (curvature matched; degree 5: 5/4), all within 1.6e-6 mm. Surfcore v0.219.0: option
Curve Degree 5 / 7 (`blend_curve_degree`, Rust test `blend_curve_degree7_exact_alias`); degree 7 with other
settings (Tight, G0/G1, tangent scales) gives the lower-degree blend raised exactly (not compared with Alias);
Curve Degree 1, 2, 3 not built. Blender's NURBS splines stop at degree 5, so a degree-7 blend keeps its exact CVs
in the object (sc_cv, sc_blend_deg) and shows as a polyline; Surfcore's tools and the IGES export use the exact
curve.

### Degree 3 (2026-12-09, Surfcore v0.220.0)

blend#2 (Relaxed, Curve Degree 3, G2) between two cubics moved through history: 12 positions of curved, straight
and spatial ends and 20 between random lines (8 planar, 12 spatial; "degree3" in blend_curve_relaxed_2027.json).
Alias builds 3 uniform spans (knots 0 0 0 1 2 3 3 3, 6 CVs; Control Panel: Degree 3, Spans 3); P1, P2 on the start
tangent line, P3, P4 on the end tangent line; P2 (P3) off the tangent line by 3 kappa a^2, a = the leg P0P1
(curvature matched on this knot vector). The CVs are the minimum of a fixed quadratic form of the 6 CVs, like
degrees 5 and 7, but the form is not symmetric end for end (between perpendicular lines a1 / A = 0.22122,
a2 / A = 0.63203 at the start, 0.22121 / 0.62977 at the end, A = distance to the tangent lines' corner), so the result
depends on which end was picked first. Fitted on 16 blends between lines, it gives the other 8 within 1.2e-7 mm and
the 12 from curved ends within 6e-7 mm. Not the minimum of the integral of |C'|^2, |C''|^2 or |C'''|^2, nor a
least-squares fit of the degree-5 blend. Surfcore v0.220.0: Curve Degree 3 (`relaxed_g2_deg3`, Rust test
`blend_curve_degree3_exact_alias`, 18 cases within 1e-4 mm); with other settings (Tight, G0 / G1, tangent scales)
degree 3 gives the blend of the degree the continuities need (not compared with Alias).

### Degree 2 and 1 (2026-12-09, Surfcore v0.221.0)

Curve Degree 2 (Relaxed, G2 chosen): 3 uniform spans, 5 CVs (Control Panel: Degree 2, Spans 3); P1 on the start
tangent line, P3 on the end tangent line, P2 free: only tangent continuity (a quadratic span cannot also match
curvature; the input's curvature has no effect). The CVs are the minimum of a fixed quadratic form of the 5 CVs, again
not symmetric end for end; fitted on 10 of 20 blends ("degree2" in blend_curve_relaxed_2027.json: 8 from curved or
straight ends, 12 between random lines, 6 of them spatial), it gives the other 10 within 2.1e-6 mm (all 20 fitted:
3.2e-7 mm). Curve Degree 1: blend#3, 1 span, the straight line between the two blend points. Surfcore v0.221.0:
Curve Degree 1 / 2 / 3 / 5 / 7 (`relaxed_g1_deg2`, Rust test `blend_curve_degree2_and_1_exact_alias`); degree 2
with Tight or tangent scales other than 1 gives the blend of the degree the continuities need (not compared).

### Knot Spacing Chord and continuity G0 (2026-12-09, not built)

Same lines (end of a: (120,100), start of b: (200,160)), Alias 2027.1 read over the API:
- Chord, Relaxed, Curve Degree 3, G2: 3 equal spans as Uniform, but knots 0 1.054093 2.108185 3.162278 (range
  sqrt(10) = 3.16228, the square root of the 10 cm chord), CVs (120,100) (137.6852202,100) (170.5433874,100)
  (200,122.2288775) (200,146.7367381) (200,160); Uniform gives (137.697873,100) (170.5625945,100) (200,122.2140825)
  (200,146.7271302): the minimised form depends on the parameter range (a mix of terms of different derivative
  order), so Chord needs the form as a function of the range. Not built.
- Uniform, Relaxed, Curve Degree 5, Curve to Curve Continuity G0: degree 5, 1 span, the straight line from blend
  point to blend point with evenly spaced CVs (136.0001313,112.0000985) (152.0001032,124.0000774)
  (167.9998968,135.9999226) (183.9998687,147.9999015), within 1.3e-4 mm of exact fifths. Surfcore's G0 / G0 blend
  keeps its own degree (not changed, so that existing blends keep their shape).

## Every pair of blend constraints (2026-12-11, Surfcore v0.285.0)

Alias 2027.1 over the MCP, Relaxed, Curve Degree 5, Uniform. One blend made in the UI between two lines
(sc_bl_a, sc_bl_b); its blend points were then switched G0..G3 with Pick > Blend Point (click on the point)
and the palette's Blend Constraint buttons (`alias_api.execute("BlendCurveG0".."G3")` acts only on blend
points picked in the UI; on a picked blend curve it does nothing), and the input curves were moved through
`set_cvs_unaffected_position` + `do_updates(True)` (the blend follows by history). About 400 blends: lines in
30 planar and spatial positions for 10 pairs, and 8 curved (cubic) planar and spatial input pairs for 13 pairs
(the curved ones are in `blend_continuity_2027.json`, with the inputs cut at the blend points).

The blend is always degree 5 (the Curve Degree option), with uniform integer knots:

| start / end | CVs | spans |
|---|---|---|
| any pair of G0, G1, G2 | 6 | 1 |
| one side G3 | 7 | 2 |
| G3 / G3 | 8 | 3 |

(Before, Surfcore made degree G_a + G_b + 1: G0 / G2 came out degree 3, G3 / G3 degree 7.)

Rule, the same as the G2 / G2 one above: the CVs minimise a fixed quadratic form sum G[i][j] P_i . P_j of the
CVs, P1..P_ga on the start's tangent line, the last gb before the end on the end's, the rest free; P2 (G2) moved
off the line so that the blend's second derivative there has the input's curvature as normal part, P3 (G3) so
that its third derivative's normal part is 3 v v' k + v^3 dk/ds (v the speed, k the curvature vector, dk/ds its
derivative by arc length along the input); the offsets found by iteration with the energy minimised for them.
The forms (one per pair; the mirror pairs, e.g. G1 / G0, are the same reversed, checked on curved inputs) were
fitted by null space from the measured optimality conditions; they reproduce every measured blend within
1.2e-4 mm (G0-sided pairs) and 4e-5 mm (others), held-out cases alike. Constants in `surfcore/src/blend_forms.rs`.

Not measured: Tight and Chord with pairs other than G2 / G2; tangent scales other than 1. (Curve Degree 2 / 3 / 7:
see the next section.)

## Every constraint pair at Curve Degree 2, 3 and 7 (2026-12-14, Surfcore v0.343.0)

Alias 2027.1 over the MCP, Relaxed, Uniform; one blend from the end of curve a to the start of curve b, its
blend points switched with Pick > Blend Point + the Blend Constraint buttons, the degree with
`execute("BlendCurveDegree2/3/7")` on the picked blend, the inputs moved by `set_cvs_unaffected_position`.

- The degree caps the continuity: at degree 2 every level acts as G1 (G0 stays G0), at degree 3 G3 acts as G2;
  degree 7 builds up to G3 (G4: see "The rest"). G0 / G0 is the straight line with evenly spaced CVs (deg + 1 of them, one span).
- CVs and knots: degree 7 always one span (8 CVs). Degree 3: G0 / G1, G1 / G0, G1 / G1 one span (4 CVs); pairs
  with one G2 side 2 spans (5 CVs, knots 0000 1 2222); G2 / G2 3 spans (as before). Degree 2: G0 / G1 and
  G1 / G0 2 spans (4 CVs, knots 000 1 222), G1 / G1 3 spans (as before).
- Rule: as degree 5 (a fixed quadratic form per ordered pair, P1..P_ga on the start tangent line, the last gb
  on the end's, P2 / P3 off them by the input's curvature and its change). The forms are not mirror-symmetric:
  each ordered pair has its own (start = the first blend point).
- Fitting on straight-line inputs gave degenerate forms (G2 / G0 at degree 3 then came out 2.6 mm off on a curved
  input); the forms were refitted from blends between random curved cubics at both ends.
- Three degree-7 pairs are solved by Alias in two steps: G2 / G1 takes P1 and P6 from the G2 / G2 blend
  (`relaxed_g2_deg7`) and solves the rest with its own form; G3 / G1 takes P1, P2, P6 from that G2 / G1 blend;
  G3 / G2 takes P1, P2, P5, P6 from the G2 / G2 blend. A single form does not fit them (G3 / G1 blew up).
  The G3 / G2 cascade fits within 5.5e-6 mm on one random set and 7.8e-4 mm on another: some configurations
  still differ (not resolved).
- Accuracy on held-out blends (curved inputs at both ends): degree 2 and 3 within 1e-6 mm, degree 7 within
  2e-6 mm except the two-step pairs (G2 / G1 1.4e-5, G3 / G1 7.5e-5, G3 / G2 1.7e-5 mm).
- Forms: `blend_forms_deg.json` (deg, ga, gb, knots, fixed, base, rows 1..n-2 of the form), generated into
  `surfcore/src/blend_forms_deg.rs`; reference blends (both inputs curved, and b a line) in
  `blend_deg_curved_ref.json`. Rust test `blend_curve_degree_2_3_7_all_pairs_alias` (42 blends), smoke test.

Not measured: Tight and Chord at these degrees with pairs other than G2 / G2.

## Blend Curve Toolbox buttons and Chord (2026-12-11, Surfcore v0.286.0)

blend#2 at G2 / G2 (blend points (114.621151,100) and (200,164.247805), the input lines as above), picked with
`alias_api.pick_nodes([blend])`, then `alias_api.execute(...)` of the toolbox buttons, CVs read after each:
BlendCurveDegree7 / 3 / 2 / 1 / 5, BlendCurveShapeTypeTight / Relaxed, BlendCurveUniform give the same CVs as
Blend Curve Create with that option (Surfcore's within 8e-7 mm of each).

BlendCurveChord (degree 5): knots 0 .. 3.2688209 = sqrt(10.6852 cm), the chord between the blend points in cm;
48 Chord blends with the whole layout scaled by 0.25, 1, 4, 16 (3 start points x 4 directions): the range is
always sqrt(chord / cm) (scaling by 4 doubles it). The CVs differ from Uniform's: P1 (148.623735,100) instead of
(148.762223,100) at 1x, about 80 mm at 16x (1.7 m blend): the form depends on the range. Fits tried: the form as a
weighted sum of the derivative energies integral |C^(k)|^2 over the range (does not even give Uniform's form:
29 % residual), and as G0 + L^-2 G1 + L^-4 G2 (held-out within 1.8 mm only; more terms not determined by
these line cases).

**Chord's CVs as a measured form (2026-12-16, offline from these 48 blends; blend_chord_2027.json).** The blend comes in two
steps (exact zeros in the form, Uniform's too; L = the range, d0, d1 = end tangents on 0 .. 1, D = the chord):
1. The tangent lengths do not depend on P2 and P3: along each end's tangent d0 + b(L) d1 + g(L) D = 0, with d0 + d1 = 2 D for
   L -> 0. That is the least |C'''|^2 of the cubic with these end tangents; its L^2 term is the cubic's |C''|^2.
2. P2 (and P3): the end second derivatives less those of that cubic, u0 = t(L) u1 + s(L) 6 (d0 + d1 - 2 D) + q(L) (d1 - d0);
   t = 0.1955 for L -> 0 (s and q are badly separated there, as d0 + d1 - 2 D is then nearly zero).
Not explained: a part of b and g that grows with L^4 and would not leave an evenly spaced straight line as it is, and how t, s, q
depend on L (solved: see "The rule behind all forms"; no mix of the energies of derivatives 0 to 4 with weights in powers of L). So b, g, t, s, q are polynomials in L^2
(degrees 5 and 6) fitted to the 48 blends and to the Uniform form at L = 1: all CVs within 1e-5 mm; each quarter predicted from the
others within 1.1e-5 mm up to chords of 1 m and 2.4e-4 mm at 1.6 to 2.4 m. Built: `blendmanip.chord_rows` (Relaxed, degree 5,
G2 / G2; smoke test). Curved ends use the same rule as Uniform (the curvature offsets held) and were not compared; longer than 2.4 m
the form of 2.4 m is kept (not measured). (Replaced on 2026-12-17, next but one paragraph.)

### The rule behind all forms (2026-12-17 night)

Every recorded blend follows from one rule. It replaces all fitted forms, rows and tables in this file (they were true, but only
special cases of it). The CVs are the least of

    sum over samples i of W_i^2 x ( w3 |C3(u_i)|^2 + w2 |C2(u_i)|^2 + w1 |C1(u_i)|^2 )        C1 .. C3: the first to third derivative

- Samples: evenly spaced in every span, both ends included; degree + 2 of them, at most 7 (degree 2: 4, degree 3: 5, degree 5 and 7: 7).
  W = the closed Newton-Cotes numbers x the span's length (7 samples: 41 216 27 272 27 216 41 / 840; 5: 7 32 12 32 7 / 90; 4: 1 3 3 1 / 8).
  They are SQUARED: the sum is a least squares problem of the weighted samples, not an integral; that is why no integral ever fitted.
  (Found from the "even weight" of the Chord form: its moments up to v^12, from degree 7, give nodes at 0, 1/6 .. 1 with weights in the
  ratio 41^2 : 216^2 : 27^2 : 272^2.)
- A knot between two spans is one sample with both weights added (before squaring); at a blend point inside the curve (inner or appended
  points) each side has a sample of its own. Degree 3: at a knot the third derivative is the one after it (hence "not mirror-symmetric").
- w3, w2, w1 = 1, 0.01, 0.01 (Relaxed) and 1, 10, 1 (Tight), in the curve's own parameter: 1 for each span (Uniform), the square root of the
  chord in cm (Chord).
- Solved in steps: first every end of G1 or more gives its tangent direction, everything else is free; then these first derivatives are
  held and the ends of G2 or more give the curvature, the second derivative along the tangent free; then G3, G4. Each step is a linear
  system. Blend Curve Edit's magnitudes come between the steps: the first derivative x f after step 1, (c - 1) |C'| added to the second after
  step 2 (the third's part off the tangent still uses the one before), (t - 1) |C'| to the third after step 3.
- Continuity at most: degree 2 G1, degree 3 G2, degree 5 and 7 G4. Spans: one, more for an end above G2 at degree 5 (G3 one, G4 two), above G3 at degree 7, above
  G1 at degree 3, above G0 at degree 2. Chord: an end's one extra knot lies at 1/3 of the range from it, two at 1/5 and 2/5.
- Inner Interp Location points: one knot each. An end blend point with points appended after it (G2): its knot and one more on both sides.

Surfcore (`blendform.py`, plain Python + numpy; `blendg4.py`, `blendstage.py`, `blendchord.py` and the tables in `blendmanip.py` are gone) against everything recorded:
706 Chord / Uniform, Relaxed / Tight blends within 2e-6 mm, knots equal; 122 blends between curved ends at degree 2, 3, 5 and 7 (all pairs, the
G3 / G2 at degree 7 that no form fitted included) within 1e-5 mm; the 64 edited blends of "Blend Curve Edit" within 2e-3 mm; inner points 1, 4 and 6
within the recorded digits; one and two appended points within 5e-7 and 1.4e-4 mm (the latter's point is known to 3 decimals only).

### The rest (2026-12-17, Alias 2027.1, request curves_11; BLEND_REST_2027.md, blend_rest_2027.json, blend_inner_rest_2027.json)

226 more blends between lines (G4 with every other end, degree 2, 3 and 7, Tight, Chord and Uniform), 37 through one or two inner points
(Interp Location and Directed, degree 3, 5 and 7, ends G0 to G4), 11 on through an appended point (its former end G0 to G4) and 3 with a magnitude:
all from the same rule, CVs within 5e-7 mm, the recorded knots. Four things in it were concluded wrongly before:
- Degree 7 holds G4 (G3 / G4: 9 CVs, two spans, the extra knot as an end's at 1/3); it was built as G3.
- Degree 3 at an inner Interp Location point: both samples there take the third derivative after the knot (as at any other knot); with the one
  before in the first sample the CVs were 0.03 (one point) to 0.11 mm (two points) off. The same at appended points.
- Chord with a directed point: one knot at 1/3 of the way to each neighbour, counted like an end's extra knot (before: Uniform's shares; 0.8 mm off with
  two directed points next to each other at degree 5, up to 3.8 mm at degree 3).
- An end with points after it: one knot for each condition, on the point for G0, G2, G4, the others beside it (Chord: G1 and G2 at 1/3, G3 and G4 at 1/5 and 2/5 of
  the way to each neighbour). Before, G1 and G3 had one on the point too.
Concluded, not compared: Parallel with Chord or at other degrees than 5; a curved input at an end with points after it; Chord with G4 there; the third handle with
Chord.

### Inner points with a direction (2026-12-17, Alias 2027.1; request curves_14, the readings in BLEND_TOOLBOX_2027.md)

Five cases (Directed and Parallel, directions (1, 0.2) and (-1, 0.3), the point moved) follow from the same rule, CVs within 3e-7 mm:
- A point with a direction (Interp Direction) stands in the middle of a span of its own (one such point: knots 0 1 2 3, the point at 1.5).
- The two halves of that span have 7 samples each, the sample at the point belongs to both (as at every blend point).
- Directed: the first derivative at the point is the unit direction x 1 cm, fixed from the first step on; with any other length
  or with the samples of the undivided span the CVs are 0.02 to 1.6 mm off.
- Parallel: as a G1 end: the length (and sign) come out of the first step and are held in the second (left free again: 0.9 mm off).
- Alias' buttons Directed and Parallel change only points with a direction; Interp Direction gives a point the curve's present tangent
  as a Parallel direction, Interp Location takes the direction away. Surfcore the same since then (before: a knot on each side of
  the point, the derivative's length free for both types, the Parallel sign towards the neighbours).
Several such points, other degrees and Chord: see "The rest" above.

### Blend Constraint Dissociate (2026-12-11, Surfcore v0.286.0)

The start blend point of the G2 / G2 blend above picked (Pick > Blend Point, click), then
`execute("BlendCurvePtDissociate")`: the blend changes at once to (114.621151,100) (155.144911,112.849666)
(182.555926,125.699205) (200,138.5486) (200,151.398139) (200,164.247805), i.e. the G0 / G2 blend (Surfcore's
rule within 1.1e-5 mm): the point keeps its position only. Moving a afterwards: no change; moving b 15 mm in x:
the end follows ((215,164.247805), P1 (162.264431,112.849666), again the G0 / G2 blend within 1.1e-5 mm).

### Blend Curve Planarize (2026-12-11, not built as Alias)

blend#2 with its start dissociated (G0 at (114.621151,100,0)) and the end G2 on line b tilted out of the plane
(b's CVs (200, 160 + 20 i, 15 i)); blend picked (`pick_nodes`), `execute("BlendCurvePlanarize")` from the
Persp view: Alias shows a modal Confirm "The blend curve blend#2 cannot be planarized. Cannot satisfy
attachment of blend point blend#2.p2." and leaves the blend unchanged (the execute call only returned after
OK was clicked). A plane through both blend points containing b's tangent exists here, so Alias' plane is not
chosen to satisfy the attachments (it is the view-based one, see below). Surfcore's Planarize does not refuse.

## Blend Curve Add Points: two modes (2026-12-15/16, Alias 2027.1)

Two pairs of cubic lines (mm): bap_a (0, 300, 0)-(100, 300, 0) / bap_b (200, 400, 0)-(200, 500, 0), and the same
400 mm higher (bap_c / bap_d). Blend Curve (execute("BlendCurve")), Ctrl+click near the first line's end and the
second's start: degree 5, 1 span, G2 / G2, e.g. blend#3 (100,700) (139.98774,700) (171.940837,700) (200,728.059163)
(200,760.01226) (200,800). A camera looking straight down did not draw in Alias (blank view); a tilted Persp camera
did, the click positions found from `map_to_world_space` rays.

execute("BlendCurveAddPoints"):
- Blend not picked (Pick > Nothing first): prompt "Insert a constraint by clicking on a blend curve."; a click on the
  blend inserts a blend point there (blend#4, G4 / G4, 5 spans -> 6 spans, the new curve within 0.06 mm of the
  clicked point, at knot 3 of 0 .. 6). Surfcore's Add Points did this already (v0.356.0).
- Blend picked (as right after Blend Curve Create): prompt "Add a new constraint using the mouse OR entering an xyz
  location."; a click on the blend (exactly on it, or a drag from it) does nothing; a click on empty space appends a
  free blend point after the last one: the blend runs first line's end -> second line's start -> new point. Its x is
  where the click ray meets the z = 0 plane, its y the last blend point's: ray hit (150.579, 761.328) -> point
  (150.578757, 800, 0); first test hit about (172, 318) -> (171.976, 400, 0); z 0. Both fit "the construction-plane
  point moved onto the plane through the last blend point normal to the blend's end tangent" (+y in both; other
  directions not tried). Typed "150 350 0" appended exactly (150, 350, 0).
- The blend stays one curve, degree 5, simple inner knots: one appended point gives knots 0 x6, 1, 2, 3, 4 x6 (9 CVs),
  blend#3 (100,700) (121.354118,700) (160.508732,700) (215.289868,737.903438) (187.680642,816.519856)
  (209.348847,838.729125) (190.213836,830.667573) (165.890576,812.289198) (150.578757,800); two (first test):
  knots 0 x6, 1 .. 4, 5 x6 (10 CVs) (100,300) (122.037363,300) (161.852092,300) (214.702285,342.133039)
  (188.212161,420.168838) (214.038701,431.236955) (175.370574,411.814995) (159.456459,384.683252)
  (152.458274,362.339792) (150,350). At the former end blend point (t = 2) the curve passes (200, 400) with
  tangent (0, 5.13): it goes on into b's direction and loops back to the new points.
Not measured: the rule of these multi-point CVs (one form over the chain?).

Surfcore v0.412.0: Add Points with a blend picked appends as Alias (the click rule above; Ctrl / Alt snapping takes
the snapped point as it is), a click on the picked blend does nothing; the curve goes on from the end blend point
along its end tangent through the appended points (cubic Hermite pieces raised to degree 5, forward tangents a third
of the chord, the last a free natural end: not Alias' CVs). Blend Curve Edit drags and deletes appended points.

### Blend Constraint G4 (2026-12-16, a first look)

Curved inputs g4_e (0,1000) (40,1010) (70,1030) (100,1060) and g4_f (200,1100) (205,1140) (220,1170) (240,1200)
(cubic, 1 span); blend#4 between e's end and f's start (G2 / G2: (100,1060) (143.344506,1103.344506)
(164.745345,1142.141144) (209.064152,1137.548132) (203.413946,1127.31157) (200,1100)). Pick > Blend Point on the
start (two objects then picked: both blend points act), BlendCurveG3: 3 spans, 8 CVs (as G3 / G3 before);
BlendCurveG4: degree 5, 5 spans, knots 0 x6, 1 .. 4, 5 x6, 10 CVs (100,1060) (107.60009,1067.60009)
(121.528397,1082.598052) (139.58387,1103.941296) (161.742653,1131.467291) (205.223506,1128.395148)
(203.199274,1119.210845) (201.565309,1111.038027) (200.4974,1103.979203) (200,1100). Not built in Surfcore (a G4
form study like the pairs above would be needed; done, see "Blend Constraint G4: the forms").

## Blend Curve Planarize (2026-12-16, Alias 2027.1, Top view)

Without a picked plane the tool makes an InfinitePlane at the FIRST blend point, its X axis along the chord to the other
end blend point, facing the view (the normal is the view direction less its part along the chord), the outline twice as
long along the chord as across. Only free blend points go onto it: an inner point at z 25.85 moved to the plane (z 20); G2
ends whose curves leave the plane stay as they are, so the blend itself need not be planar. The tool again: "Unplanarized 1
blend curve(s)", the plane stays. Surfcore (until v0.414.0: every CV projected, the plane holding the view direction) does
the same since v0.415.0.

### Which plane, and what moves (2026-12-17, request curves_14, BLEND_TOOLBOX_2027.md)

Lines (60,100,0)-(120,100,0) and (200,160,0)-(230,211.961524,20), a perspective camera looking straight down from (210,130,605.85):
- Both ends on their curves: the plane holds both end points and the camera's EYE (edge-on, normal (-0.6, 0.8, 0.0495)); an inner point goes to the
  foot of its perpendicular; the ends stay. Later the same night (request curves_15) the orthographic Top window gave the same: edge-on, the
  inner point at (159.2,129.4,10.0); so did ends lifted to z 20 in perspective: (158.9218,129.77093,10.94549). One rule for all seven readings: the plane
  holds both ends and the view direction at them. The recording of 2026-12-16 (above, a level plane, noted as the Top window's) would fit it if a window
  that looks level was the active one; that could not be repeated, so it stays a guess. Built: the one rule.
- The start dissociated: the plane faces the view at the mean height of all blend points (0, 10, 0: z 3.3333); the free start and the inner point go
  onto it, and the attached end slides along its curve to where that meets the plane ((205,168.660254,3.3333)).
- A curve that does not meet the plane: Surfcore refuses, which explains Alias' Confirm of 2026-12-11 (not checked with numbers).
Surfcore's CVs of the two cases with an inner point: within 0.0001 mm of Alias'.

Blend Pt Make Master (`BlendCurveMakeMaster`) changed nothing in Alias over the API in four picks (two blends on one point, the second one attached to
the first one's blend point: their points picked singly or together, the first one's free end): its effect has not been seen.

## Inner blend points: the rule (2026-12-16, Alias 2027.1)

G2 / G2, degree 5, n inner points (Interp Location): one curve, n + 6 CVs, simple knots 0 x6, 1 .. n, n + 1 x6, passing the
inner points at the knots 1 .. n. CVs 1 and 2 (and the mirrored pair) lie on the tangent lines, CV 2 off it by 5/2 k L1^2
(the curvature k, L1 the first leg). The rest from two linear conditions per end: with x_j the distance of CV j from the
end along its tangent, x_1 + sum(r1_j x_j, j = 3 ..) = 0 and x_2 + sum(r2_j x_j) = 0. Found from the null space of 8 - 40
random blends per count (null to 1e-9), for n = 1 .. 6, Relaxed and Tight; the tables are in `blendmanip.INNER_ROWS` and
`INNER_TIGHT`. They settle quickly (n = 5 and 6 differ by 1e-5 near the end; the far end's part shrinks by 0.45 (Relaxed) /
0.32 (Tight) per point), so more points use the rows of 6. Surfcore's CVs equal Alias' within 5e-5 mm for 1, 4 and 6 points.
Other continuities, degrees, magnitudes or Directed / Parallel points: not measured, Surfcore's G1 pieces.

### Blend Constraint G4: the forms (2026-12-16, Alias 2027.1)

Degree 5, simple knots: G4 with G0 / G1 / G2 3 spans (8 CVs), G3 4 spans (9), G4 5 spans (10). Same structure: four
conditions on the tangent coordinates at the G4 end, as many as its continuity at the other end, and for each CV that
neither end holds (G4 / G0: 2, G4 / G1: 1) one that holds in all coordinates; the CVs leave the tangent line by the input's
derivatives up to the fourth (by arc length). From 14 (Relaxed) and 9 (Tight) random blends per pair; the ten forms
(`blendg4.FORMS`) give Alias' CVs within 5e-6 mm. Pick > Blend Point on an end, then the button: on a picked curve Alias' G0 ..
G4 buttons do nothing. Strongly curved, short inputs give wild G4 blends in Alias too (CVs metres away).

## Blend Curve Edit (2026-12-16, Alias 2027.1)

Curves > Blend Curve Toolbox > Blend Curve Edit (`BlendCurveEditTangent`; help: "edit the direction and continuity of a
blend point"), measured with the real mouse in the Top view on G2 / G2 blends (degree 5, Relaxed) and read over the API.
Prompts: "Select points to edit. Use shift key for selecting multiple points.", then "Move the active point or edit the
tangent of the selected point(s)."

The picked point's manipulator, fixed sizes on screen (px from the point): an arrow along the tangent (248 - 287), a square
(side 30, at 149) and a circle (radius 12, at 173; only with G2 or more) on it, dashed axis lines (U of the curve 25 -
124, the normal 17 - 92), a dotted quarter arc between them (93 along U, 65 along the normal). A handle is grabbed on its
outline and turns white; a drag that starts elsewhere goes on with it; a typed number sets its value.

| handle | rule |
|---|---|
| square | tangent magnitude f, default 1: f + (px right + px up) / 1280 |
| circle | curvature magnitude c, default 1: the same rate |
| arc | the tangent points at the mouse seen from the point (mouse at 49.82 degrees: tangent 49.8235); typed degrees, + counter-clockwise |
| axis line U | back to the curve's tangent |
| point | slides along its curve; f and c stay |

CVs Q0 .. Q5 with the start edited (P: the default blend, L = |P1 - P0|), exact to 1e-5 mm on 8 blends (90, 45, 135 degrees,
S, curved ends, both ends symmetric):
- Q1 = P0 + f (P1 - P0); Q4 stays.
- Q2 (on its tangent line plus the curvature offset 5/4 k (f L)^2) and Q3 minimise the Relaxed form again with Q1 and Q4
  held. Its row for Q2 is (0.33173810, -1.02034105, 1, -0.19543948, -0.18644644, 0.07048888): rows 1 and 2 of the form found
  earlier were only known up to a mix (both hold at the default), the 90-degree blend with f = 1.03 .. 1.11 fixed it.
  Shape Type Tight the same with (0.28770569, -0.96947991, 1, -0.14624348, -0.26804181, 0.09605951) (3 blends, 45 and 135
  degrees and S, f = 1.5; the same mix in all six equations, 4e-6).
- Then Q2 moves by (c - 1) f L / 4 along the tangent (the second derivative gets (c - 1) |C'|); Q3 does not change.
- A turned tangent: Q1 and Q4 from the default blend of the turned direction (times f), Q2 free in the same form (no
  curvature held, c without effect).

Alias' own oddities, not followed: a click on the normal axis turns the manipulator but not the curve, and dragging the arc
from the curve's tangent to the side of the blend first moved only the manipulator.
Both end points picked (the second with Shift+click; lines (-600,-120)-(-560,-120) and (-300,-260)-(-300,-320)): one
manipulator, on the first point. Square and circle act on both by the same ratio: 1 / 1 typed 1.5 gives 1.5 / 1.5; 1.5 / 1
dragged 128 px gives 1.6 / 1.0666667; then 1.2 typed gives 1.2 / 0.8. Shift+click on a picked point unpicks it and the
manipulator goes to the other; a plain click on a picked point keeps the picks and makes the point itself active: a typed
number is then its parameter on the curve (0.5 the middle, 1.2 clamped to the end). The arc with both picked: the
manipulator's own point never turned, the other one's directions (129.23, 45.76, 160.20, 173.54 degrees) fit no single rule;
Surfcore turns both by the same angle instead.
Surfcore v0.414.0: the same (blendmanip.py); the normal axis line puts the tangent at 90 degrees. Built since (2026-12-16, not
compared with Alias): Shift+click also picks end points of other visible blends; magnitudes change on all of them by the same ratio, the
angle by the same amount, the continuity keys act on each; typed places x y z and r dx dy dz for added points. The third handle and the
circle on every pair: below.

### Blend Curve Edit: third handle, circle on every pair, points of two blends (Alias 2027.1, 2026-12-16, evening)

Start point edited, values typed, CVs read over the API; all numbers in `blend_edit_handles_2027.json` (31 blends between two
lines at 90 degrees, 10 between two curved cubics). L1 = |P1 - P0| of the edited blend, T = its direction.

- Handles by the point's continuity: G0 and G1 the square only; G2 square and circle; G3 and G4 also a **third handle**: a smaller
  circle (radius about 9 px) on the arrow's line at about 268 px from the point in a view where the square is at 188 and the
  circle at 221 (the same proportion as 149 / 173 / about 212; the arrow begins behind it). G4 has no fourth handle. Grabbed on the outline, turns white; the
  prompt line stays "Move the active point or edit the tangent of the selected point(s)."
- Square f: P1 = P0 + f (default P1 - P0) on every pair, the rest solved again with the pair's own form, P1 held.
- Circle c: P2 moves by (c - 1) L1 m along T, then everything that is still free (P3 and on) is solved again with P0, P1, P2 and the far end's
  held CVs. m = 1/4 for one span (G2 with G0, G1, G2), 1/2 for two or more spans (any side G3 or
  G4). Exact to 1e-6 mm on G2 / G0, G1, G2, G3, G3 / G1, G3 / G3 (both pairs), G4 / G4. At G2 / G2 P3 does not move on these inputs
  because it lies on the end's tangent line at right angles; at G2 / G1 and G2 / G0 P3 (and P4) do move.
- Third handle t: P3 moves by (t - 1) L1 / 2 along T, after the square and the circle (L1 is the edited one); nothing else changes at
  G3 (P4 and on stay; also with f 1.5 or c 1.5, and on the curved pair). At G4 P4 is solved again (+0.17528 L1 at t = 1.5 here).
- The values belong to the point: they stay when the continuity of either end is changed afterwards (f 1.5 through G1, G2, G3, G4; c 1.5
  with the end switched G0 .. G3), and a level without the handle ignores them. A point whose tangent was edited (square not 1, or the
  arc used) keeps its tangent direction when it is set to G0: the blend is the G1 one.
- Start points of two blends picked (Shift+click): one manipulator, on the point picked first. Square and circle act on both by the same
  ratio, as with both ends of one blend (typed 1.5 -> 1 gives the other 1 -> 0.666667; 1 -> 2 gives 1.333333; a drag of 100 px right and
  80 px up from 1.5 gives 1.640625 and 1.09375 = the rate 1 / 1280 px). Arc: both tangents turned by the same angle in opposite senses (first
  point -30 and -90 degrees, second +30 and +90). Which typed number gives which angle was not clear: 60, 30, 20, -50 typed one after
  the other gave 0, 90, 30, 0 degrees, and after 60 and -50 the manipulator pointed backwards (180) with the curve unchanged.
- A turned tangent counts as G1 (G2 / G1 and G1 / G1 turned +30 degrees are the same curve, G3 / G3 turned has the 7 CVs of G1 / G3); changing the
  continuity afterwards drops the turn and keeps f, c, t. Typed angle with the prompt in Abs: degrees from the curve's tangent, counter-clockwise
  (30 gives +30; 45 and 60 typed next gave -135 and -120); the numbers of the two-point test above were typed in Rel.
- A fresh G0 point changes the blend when it is only selected in the tool: its tangent becomes explicit, the blend's own start direction
  mirrored at the curve's tangent, and the point acts as G1 with it (probably an Alias bug; at G0 / G0 at 90 degrees P1 falls on P0).

### Knot Spacing Chord with other settings (2026-12-17, raw data)
`blend_chord_pairs_2027.json`: 558 blends (9 settings x 62 positions; Tight G2 / G2; Relaxed degree 3, 5, 7; Relaxed degree 5 with G1 / G1, G3 / G3, G1 / G2,
G0 / G2, G3 / G2). The range is the square root of the chord in cm in every setting; G3 / G2 has its inner knot at 1/3 of the range (Uniform:
0 1 2), G3 / G3 and degree 3 have equal spans. They all follow the rule above.

### One row per CV: every pair's edited blend (2026-12-16 night, offline from `blend_edit_handles_2027.json` and the recorded forms)

The recorded default forms only fix the rows up to mixes. Together with the edited blends they give one row per CV for each number of CVs n
(6 to 10), the same for every pair of constraints and also with a G0 end (`blendstage.ROWS`); only a CV that lies between a G3 / G4 end and a
G1 or G0 end and is held by neither has a row of its own (`FREE`, from the default forms). Alias' order: CV 1 from its own row; f scales
it; CVs 2 .. solved with CV 1 of both ends held; circle; CVs 3 .. solved with 1 and 2 held; third handle; CV 4 (G4).
- Circle and third handle: the 2nd (3rd) derivative gains (value - 1) |C'| along the tangent, so CV 2 moves by a quarter (one span) or half
  (more) of the first leg, CV 3 by a third (two spans) or half (three or more).
- The offsets from the tangent line follow the input's derivatives (G1 .. G4 by arc length) after the square. Moving CV i (circle, third
  handle) leaves CV i + 1's offset as it was (curved G3 / G3 with c 1.5: 3.9 mm off when it follows, 3e-6 mm when it stays);
  CV 4 of a G4 end follows the fourth derivative again after the circle (curved G4 / G4: 37 mm off when it does not, 1e-4 mm when it does).
- All 64 recorded blends (45 edited) within 2e-4 mm, one within 0.03 mm (G3 / G3 turned by +30 degrees, a wild blend with CVs 900 mm away).
  The rows were found from the pair ab and the default forms, the last number (CV 3 with 9 CVs) from G4 / G3 with c 1.5; G3 / G4 gives
  the same number to 3e-8. The curved blends were not used for the rows: G4 / G4, G3 / G0, G2 / G3, G1 / G3, G3 / G2 with both
  ends edited (f 1.5 and 0.8) and the turned ones; the one thing taken from them are the offsets' rules above.
- A turned tangent counts as G1; a new continuity drops the turn (Surfcore too since this night). A fresh G0 end that is only touched gets a mirrored
  tangent in Alias; not followed: in Surfcore a G0 end with a magnitude is solved as G1 along its curve's tangent.
- Two blends picked, the arc: by the same angle towards each blend's own other end point. This fits the two recorded angles on one pair of
  blends (-30 / +30, -90 / +90), no more.
(All of this follows from "The rule behind all forms".) Surfcore: `blendform.py`, `blendmanip.py` (third handle, link key "ja" / "jb"). Tight with constraints other than G2 / G2: not
measured with edits.

`blend_chord_more_2027.json`: 148 more (Tight with G1 / G1, G1 / G2, G0 / G2, G3 / G3, also Uniform; Relaxed G4 / G2, G2 / G4, G2 / G3, G3 / G1, G3 / G0, G2 / G1, G2 / G0).
Inner knots as shares of the range: G3 at one end 1/3 from that end, G3 / G3 thirds, G4 at one end 1/5 and 2/5 from it; G2 and lower one span.
