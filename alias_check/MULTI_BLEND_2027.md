# Multi Blend: observed in Alias 2027.0.1 (2026-11-11)

Palette: Surfaces > Boundary Surfaces > Multi Blend (flyout of Square). Tool clip: "Creates a surface
from two or more input edges that define a closed region."

MultiBlend Control window (defaults): Edge Split Type Parameter, Edge Continuity G1 Tangent, Seam
Continuity G1 Tangent, Shape Factor 1.0, Cross Variation off, Inner Curvature off, Star Point
Modification Automatic, U Degree 3, V Degree 3, Single surface off; Control options: Auto Update off,
Continuity Check off, Create History on, Chain Select on. Buttons: reset, Update, Undo All, Next.
Option defaults file: mo_multiblend_tolG0 0.01 (cm = 0.1 mm), mo_multiblend_tolG1 0.1 degree.

Prompt: "Pick curve for current edge. Click Accept for next edge or Done when finished." Each picked
edge gets a "Continuity [G1]" label; after three edges the Accept button becomes Build.

Test: `50_multiblend_hole.igs` (four degree 3 surfaces, 2 x 2 spans each, cut from one 6 x 6-span
bicubic surface around a 50 x 50 mm hole at the origin; imported "Translation of mbhole.igs
succeeded"). With Chain Select on, a hole edge is picked together with the tangent-continuous edges of
the neighbours (whole straight lines across the "+"); Build then made nothing visible. With Chain
Select off, the four hole edges were picked (three accepted, the fourth current), Build was pressed
and greyed out, a star-point marker appeared in the middle of the hole, but no surface could be seen
in the top view (wireframe; Multi-colour shading did not change the view). Not finished: the result
(if any) was not inspected, so there is no Alias reference geometry yet.

Surfcore v0.60.0 on the same four surfaces: one surface, degree 3 x 3, 2 x 2 spans (5 x 5 CVs),
CV box (-25, -25, 23.5868) .. (25, 25, 31.1734), G1 within 0.004 degree on all four sides; the exact
piece of the original surface has the same boundary and CV box z 23.5868 .. 32.2439; Surfcore's fill is
tangent but its inside lies up to 0.39 mm from that piece (the inside shape is not prescribed by the
edges; Surfcore keeps it near the Square surface).

Second attempt (2026-11-11 04:33, Chain Select off, the four hole edges picked, Build): the Control
Panel showed (an input surface, see the third attempt): **degree 3 x 3, spans 2 x 2** (the same structure as Surfcore's fill of this
hole: degree 3 x 3, 2 x 2 spans). After Next the surface could not be picked again in the wireframe top
view (no Information Window entry), so its CV box was not read.

Third attempt (2026-11-26, a fresh stage, Chain Select off, the four hole edges picked with Accept between them,
Build; once more with Single surface on): Build greys out and the star-point marker appears in the middle, but
**no surface is made**: the Object Lister lists only the four inputs (mb_south / north / west / east), a box pick
inside the hole picks nothing, and Multi Color shading shows the hole empty. The "degree 3 x 3, spans 2 x 2" in the
Control Panel is there before Build too: it is the picked edges' surface (the inputs are degree 3, 2 x 2 spans),
not a result. So the 2026-11-11 reading above was an input, and Alias has no four-sided reference on this part;
why Alias refuses it (four separate surfaces whose corners only touch) is not known.

## Three-sided hole (2026-11-11 05:12)

Test `51_multiblend_3sided.igs`: three degree 3 surfaces (3 x 3 spans) fitted to z = 300 - 0.0004 (x^2 + y^2)
+ 0.0001 x y around a triangular hole with corners (0, 300), (-260, -150), (260, -150) (in the file moved
by (-1500, 1500)). Alias Multi Blend (defaults; the three hole edges chained by one pick, Done, Build):
"3 picked surfaces", **degree 4 x 4, spans 1 x 1**, three patches around a star point, the seams from the
side midpoints to the star (wireframe); CV box of all three (relative) (-260, -150, 260.06) .. (260, 300,
300.6836).

Surfcore v0.83.0 on the same input: the same layout (three patches, seams from the side midpoints to a
star point), but degree 7 x 7; CV box (-260, -150, 260.06) .. (260, 300, 298.88) (star point 298.88; the
true surface is 300 there). Border G1 0.000 degree, seams within 0.015 degree. Not matched: Alias' degree
4 and its star point height.

Surfcore v0.84.0: degree 4 x 4 as Alias; CV box (-260, -150, 260.06) .. (260, 300, 298.27), seams within 0.03 degree.

## 2026-12-16: three and five sides measured (Alias 2027.1)
Three parts: three sides with flat surroundings, three sides and five sides with curved ones (z = 300 - 0.0004 (x^2 + y^2) +
0.0001 xy + 4e-7 (x^3 - 2 x y^2), one bicubic patch per side). Exact to about 0.0001 mm unless stated:
- Where the seams start: Edge Split Type Parameter the middle of the side's parameter range, Arc Length half its length,
  Flexure half of the integral of sqrt(curvature) over its length (four of the five sides; on the fifth Alias stayed at
  the middle for both types, not explained).
- The seams' direction there: the neighbouring sides' tangents at the side's two corners, divided by 2 x the split share
  and 2 x (1 - share), written in the surrounding surface's derivatives along and across, averaged; the part across
  divided by 2 sin^2(180 / n), the one along corrected by (2 x share - 1) (b - a).
- The star point: mean of the starts + Shape Factor / 2 x mean of those directions. The seams' tangents at the star are
  the first harmonic of (2 M + s d) / (2 - s) over the sides.
- Degree of the patches: G1 seams 4; G2 seams 7 (three sides) or 6 (five); Inner Curvature with G1 seams 5; Edge
  Continuity G2 keeps the degree. The seams themselves are degree 5. Not found: the seams' second derivative at the sides.
- Cross Variation lifts the star from 299.70 to 303.80, a bulge of 4 mm in the fill (its rule: last section).
- Alias' own accuracy: seams 0.047 degree, borders 0.008 (clean part), 0.94 degree where the surroundings disagree at the
  corners (up to 0.6 degree in the five-sided part).
Surfcore v0.419.0: the star point exact; the rest of each patch comes from its own solver (tangent and curvature
conditions, then fairness): within 0.07 mm of Alias on the clean three-sided part, 0.7 to 0.9 mm on the 500 mm five-sided
one with the disagreeing corners; seams within 0.006 degree.

## Cross Variation and the seams with G2 (2026-12-16, later session)

Nets in multi_blend_cross_2027.json (three sides as above; five sides with the corners at radii 300, 260, 320, 280, 250 mm, every 72
degrees from 17, the same curved surroundings). Seam Continuity G2:

- Cross Variation swaps a factor: without it the seams' directions at the sides have their part ACROSS the side divided by
  2 sin^2(180 / n), with it their part ALONG the side instead. Star point and all seam tangents follow from the known
  formulas: star (-20, -13.33333, 303.79585) for three sides, (-7.57983, 4.79942, 293.47948) for five, both exact to
  0.00001 mm. Higher on three sides, no change on four (the factor is 1), lower on five.
- With G1 seams it hardly does anything (star 299.6892 -> 299.7037, CVs up to about 0.5 mm); with Inner Curvature not measured.
- The seams are degree 5 curves. Second derivative at the side: that of the surrounding surface in the seam's
  direction (exact on one side of each part, up to 5 mm off on the others, 0.2 mm in a CV; those deviations are not explained).
  At the star point: from the second derivatives of the cubics with the same ends the parts that turn 0 and 2 times once
  around it (exact for three and five sides); the part that turns once is -0.17082 x that of the tangents for five sides,
  which is -c (1 - 2 c) / (1 - c) with c = cos 72 degrees. For six and more sides this formula is a guess.
- Not found: the cross derivatives along the sides and seams. In the surrounding surface's directions they are polynomials:
  without Cross Variation the part across the side is linear, with it a quartic.

Surfcore: star point exact, the seams within 0.06 mm, the patches' insides its own solution: largest / mean distance to
Alias' patches without Cross Variation 0.11 / 0.017 mm (three sides) and 0.14 / 0.022 (five; 0.31 / 0.062 before the seam rule), with
it 1.74 / 0.32 and 0.84 / 0.11 mm on parts about 500 mm wide. Leaving the option out would be 4.1 and 6.4 mm off at the star point.

## Surfcore's own rules where Alias is not measured (2026-12-16, night)
- Chain Select (Alias' pref mo_multiblend_chain_select 1): edges that meet within 1 degree are one side, joined into one curve (each piece over its length); not when fewer than
  three corners would be left. The side's frame is taken from the nearest of its surfaces.
- A curve on surface as a side: tangent to that surface; a free curve: only met, the star point's height taken from the curves.
- A side one Bezier of Alias' degree cannot follow within 0.1 mm (mo_multiblend_tolG0): the degree goes up, at most to 9; the gap left is reported.

## Four sides, two sides, Single surface (Alias 2027.1, 2026-12-17)
All CVs in multi_blend_four_2027.json (every patch one span). Four bicubic Bezier patches round a hole with the corners at radii 300, 260, 320, 280 mm
(90 degree steps from 17), the curved surroundings of the parts above. Chain Select off, one edge per side with Accept, Done, Build.
- **Defaults: four patches, degree 5 x 5** (three and five sides: 4), seams from the side middles to a star at (-3.32823, -6.02071, 299.99048).
- Seam Continuity G2: four, degree 6 x 6, star (-3.31967, -6.24338, 299.98216). Edge Continuity G2 (seams G1): four, 5 x 5, star
  (-3.29588, -6.25400, 299.98300). The Edge Continuity box changes all edges that are picked (labels [G2]).
- **Single surface** on: one surface, degree 5 x 5, also with U / V Degree 3 (the degrees are least values: U Degree 5 gives the identical
  surface, 7 gives 7 x 5; after Done the window has U Degree only). Edge Continuity G2: one, 5 x 5, the border rows as with G1 and only the 16 inner CVs
  differ (up to about 3.3 mm).
- One side of two surfaces (side 0 split at v 0.4; click both edges, then Accept): four patches identical to the unsplit case (0.0 mm): Alias
  puts the two edges together again.
- **Two sides** (a lens between side 0 and a patch bulged 60 mm): allowed; four patches, degree 3 x 3. Both edges are cut at 1/3 and 2/3; two star points
  (122.526, 129.542, 288.014) and (58.010, 158.150, 288.529); one patch in each corner, two in the middle between the stars. Border only roughly
  tangent: up to 0.48 and 0.60 degree. No Single surface box after Done.
- **A free curve as a side** is taken (no Continuity label there): four patches 5 x 5, that side G0 (2.3 degrees off the surface that had
  been there), the others tangent; star (-3.31461, -6.01669, 298.92974).
- Single surface with three sides: the box is gone once three edges are there and three patches come, but when it was on before, the result is another one:
  degree 7 x 7 and the star at (-19.83702, -13.28249, 299.78567) instead of 4 x 4 and (-20.04445, -13.26318, 299.68916). Looks like a
  leftover of Alias' window, not like an intended case.
- Alias' borders (largest angle, 9 points per patch edge): defaults 0.012 degree, Single surface 0.05, with Edge G2 0.005.
- The old part (50_multiblend_hole.igs) that built nothing: four separate surfaces whose corners only touch; here the corners touch in the same way and it builds,
  so the corners are not the reason. Still unexplained.

## Two sides, three unsymmetric lenses (2026-12-17)

multi_blend_lens_2027.json; surfaces as in request surfaces_6: first edge the line (0, 0) (360, 0), second y = -240 t (1 - t) (1 + 0.8 t).

| case | patches | star point 1 | star point 2 |
|---|---|---|---|
| case1 flat | 4, degree 3 x 3 | 151.8123457, -38.6966255, 0 | 215.1012346, -42.0493827, 0 |
| case2 curved | 4, 3 x 3 | 151.8348549, -38.6630093, 291.1471432 | 215.1020945, -42.0003963, 284.1875327 |
| case3 flat, cross direction changes | 4, 3 x 3 | 148.5580247, -41.1058436, 0 | 211.9358025, -43.2839506, 0 |
| case1, Edge Continuity G2 | 4, **4 x 4** | 147.5972565, -38.4503948, 0 | 196.9368084, -43.2719362, 0 |
| case1, Seam Continuity G2 | 4, 3 x 3 | all CVs exactly as case1 | |

Edges are cut at 1/3 and 2/3 again. Seam Continuity G2 changes nothing with two sides, flat (case1) or curved (case2). case2 with Edge G2: 4 x 4, star points
147.2504012, -38.3925271, 291.6910836 and 196.0679627, -43.2577728, 286.4977553.

### Two sides: the rule (from the CVs of the four lenses, 2026-12-17)
Both sides run from corner P to corner Q, t = 0 .. 1; cuts at 1/3 and 2/3; star point S1 belongs to the cuts at 1/3, S2 to those at 2/3. "Exact": to 1e-6 mm.
T = the other side's tangent at a corner (over a third of it), written in the surroundings' own directions: across (p at P, q at Q) and along (a, b).
- All five seams are quadratics raised to degree 3 (exact). At a star point the three seams' tangents add up to 0 (exact): the one toward a cut M is 2 (M - S) + into.
- into, the tangent with which a seam leaves its side: across the side 1/2 of (3 p + q) / 4 at the cut 1/3, of (p + 3 q) / 4 at 2/3 (exact, also curved);
  along it 3/5 of (1 - t)^2 a (3 + q / p) / 4 + t^2 b (3 + p / q) / 4, the brackets with q / p being the mean over both sides (exact flat; on the curved
  lens, where the two surfaces are not quite tangent to each other at Q, 0.0005 of the side's length off). Between the cuts even (exact).
- S2 - S1 = (2 (M2 - M1) + into2 - into1) / 6, summed over both sides (exact). The middle seam's bend c = S2 - S1 - (its tangent at S1) = sum M'' / 24 +
  sum into'' / 36 - sum into / 18, over the four cuts, derivatives over a third of the side (exact flat); S1 + S2 = sum (2 M + into) / 4 - c / 2.
- Across every seam the derivative on one side is the one on the other plus b x the seam's own tangent, b even along it: 0 at a side, 1 at a star point;
  between the star points -1 .. 1. This gives the twists there: the middle patches exact on the flat lenses.
- The corner patches' twist at P: the mean, over both sides, of how the surroundings carry T along this side, minus T (5 - q / p) / 4: exact along x in the
  three cases, up to 0.6 of 150 off across it (0.14 mm in the one CV inside, not seen in the surface of a flat part).
- Edge Continuity G2 (case1 and case2; not built): the middle seam is still a quadratic, the tangents at a star point still add up to 0. into has the same
  share across the side as with G1 (exact), along it 0.0891 / -0.1664 instead of 0.0869 / -0.0523 (case1), even between the cuts. The other seams are quartics whose
  third derivatives at the two ends are opposite; at the side their second derivative is the surroundings' in the direction of into, plus 0.0604 / 0.1884 of it across and
  0.0010 / -0.0320 along. Both lenses have the same end tangents, so what these numbers hang on cannot be separated; it takes lenses with other angles at P and Q.

### Surfcore on these parts (compared CV by CV or by distance, 2026-12-17)
- Two sides (multiblend_two.py): the rule above. Symmetric lens: CVs within 0.01 mm, surface 0.002; case1 0.14 (one CV, else 0.07) / 0.0; case2 0.21 / 0.016; case3 0.09 / 0.0.
- Single Surface (multiblend.one_span): one span, degree 5 x 5 (7 x 5 with U Degree 7). Alias leaves each side along the mean tangent of its neighbours
  (the star rule's own directions, without its factor for the number of sides), within 0.4 % of it; the inside: none of the usual energies is least on Alias' surface.
  Surfcore: that tangent exactly and the inside as even as possible: largest / mean distance 0.052 / 0.011 mm, with Edge Continuity G2 0.009 / 0.002, U Degree 7 0.056 / 0.013
  (part 600 mm wide). Points with the same parameters lie up to 0.45 mm apart along the surface.
- Four patches: star point and seam tangents are the known rule's with Seam Continuity G2 (exact). With G1 seams Alias turns opposite seams a little toward each other
  (star 0.22 mm off the rule, along the surface): not explained. Distance to Alias: defaults 0.14 / 0.032 mm, Seam G2 0.13 / 0.023, Edge G2 0.08 / 0.015.

## Two sides with Edge Continuity G2: twelve more flat lenses (2026-12-27, multi_blend_lens_g2_2027.json)

Side 1 the line (0, 0) (360, 0); side 2 with other angles at P and Q, other second derivatives there and other points; two with ruled surfaces that
lean along the side. Every result: four patches, degree 4 x 4, the middle seam a quadratic, the tangents at a star point add up to 0.

- Across a side the seam leaves with 1/2 of (3 p + q) / 4 at 1/3 and of (p + 3 q) / 4 at 2/3, as with G1; the second derivatives of the other side do
  not change that (exact in the lenses with the square surroundings).
- Along the side it now depends on the other side's second derivative at the corners (with G1 it does not), and not linearly: with
  U = y'' / y' of the other side at P in units of a third of the side, the share at 1/3 goes with 5/24 U^2, the one at 2/3 with -1/24 U^2
  (three lenses that differ in nothing else; to 1e-6). For the lenses with the points at even steps and the angles' ratio r = q / p it is
  (311 - 126 r + 25 r^2 - (311 - 126 / r + 25 / r^2) / 5) / 432 of a third of the side at 1/3 (r = 1/3, 5/9, 1, 9/5, 3; five values for five numbers, so
  not proved).
- Surroundings that lean along the side do not change the seams' directions when p = q (three lenses with the same star points to 1e-5 mm); when p and q
  differ they do (star points 5 and 14 mm apart).
- Not found: one rule for all twelve. Two tries: shares of the tangents alone, and quadratic in U with the angles' ratio mixed in; the second
  misses the lens with the steeper start. The CVs of the corner patches were not tried.
- How good Alias' own patches are (case2, curved): curvature exact along the middle thirds of both sides; in the corner patches up to
  4e-4 / mm off, and up to 0.35 degree (P) and 5.6 degrees (Q) off the surroundings' tangent plane.

Surfcore (multiblend_two.curved, own way): the G1 patches raised to degree 4 with the inner CVs solved for tangent plane and curvature along the sides.
Before, the option did nothing with two sides. On case2: curvature along the middle thirds within 0.07e-4 / mm (before 7.7e-4 and 10e-4), corner patches
0.43 and 4.9 degrees (4.9 with G1 too), seams 0.036 degree; largest / mean distance to Alias' surface 0.17 / 0.03 mm (before 0.29 / 0.06). The star
points stay those of G1, so on a flat lens the patches meet up to 18 mm from where Alias' do, in the same surface.
250 random curved lenses: none refused, none folds, curvature along the middle thirds 0.6 % of what it was off (median), seams at most 0.17 degree.
Older objects hold `edge_g2` without effect and keep their shape; new ones hold `two_g2`.
