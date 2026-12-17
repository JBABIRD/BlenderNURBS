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
