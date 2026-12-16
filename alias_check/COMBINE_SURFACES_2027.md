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

(The rule was not found then; see "The fit, measured again" below.)

## Manipulators (v0.420.0, Extend as parts v0.421.0, meshman.py; not compared with Alias)
Alias has extend and degree manipulators and a normal arrow that flips by a click (help, v0.386.0 note); their looks and mouse rules
were not recorded. Surfcore: an arrow at the middle of each edge along the surface (the edge follows the mouse
along the surface's middle line carried on; inwards cuts back), U / V degree labels on the surface (sideways drag, 25 pixels per degree), the
blue normal arrow (click). Extend and degree also typed (Extend as Alias' value, a part of the parameter range,
-0.25 .. 3; degree 2 .. 9); the arrow's drag gives the value whose edge lies under the mouse. Every change rebuilds at
once, also with Auto Update off. Results from before v0.421.0 keep their fit and Extend lengths and show no extend
arrows.

# The fit, measured again (Alias 2027.1, 2026-12-16; window + results over the API)

Data: combine_2027.json (a pair of bicubic patches with a kink between them, 12 option sets; 2 x 2 patches, 4 sets).
Surfcore: combinefit.py. With Create History on, moving an input CV over the API rebuilds the result, so most of the
rules come from small changes to flat plates.

**CV layout.** The CVs start at fixed parameters L, not at Greville points. Spacing from each end inward in span
lengths (the rest 1), e.g. degree 3: 1 span .33 .34; 2 spans .46 .54; 3 spans .46 .65 .78; more .46 .65 .89. The table
for degrees 2 to 9 is `LAYOUT` in combinefit.py. Degree 3 with 3 spans: 0 .15333 .37 .63 .84667 1. The window refuses
degree 1.

**Parameters.** Each patch keeps its own parameter inside its cell. A cell is as wide as the patch's CV rows are long
on average (mean over the rows; patches in one column or row are added). Knots uniform 0 .. 1, corners exact.

**Steps.** The CVs start on the originals at (L_i, L_j). A is the basis at L, C_ij the result's point at (L_i, L_j).
1. 10 steps, border CVs only: c += 0.05 / A_ii (closest point of the border curve to C - C).
2. The inner CVs become the Coons patch of the border CVs, with the Greville abscissae as weights.
3. 20 steps, all CVs at once: inner c += 0.05 / (A_ii A_jj) (closest point - C); borders only the part of that
   difference along the surface normal.

**U / V Smooth s.** After step 3: 20 steps that draw each CV's height over the originals (along the normal at its
closest point) towards its neighbours' by 0.75 s, weighted by the distances of the closest points; U first, then V.

**Auto Smooth.** Max Smoothing Deviation is 1 mm by default. U alone: Alias 0.0755, Surfcore 0.0742. Both on: V
takes the whole allowance and U stays 0 (limit 1: V 0.5455, Surfcore 0.5459; limit 0.5: V 0.0870, Surfcore 0.0884).
What U does when V reaches 1 was not seen; Surfcore then smooths U too.

**Extend.** The values are parts of the parameter range, not lengths, held to -0.25 .. 3. "Extend U" Edge 1 / 3 move
the v ends and "Extend V" Edge 2 / 4 the u ends; the inner knots stay and the end pieces are carried on. Edge 1 0.1,
Edge 3 -0.1, Edge 2 0.2, Edge 4 -0.25 gives u knots .25 .. 1.2 and v knots -.1 .. .9.

**CV Guide Edge.** The guide and the two side edges stay as without a guide; the opposite edge and the inner CVs
change. After step 1 each opposite CV is put at its old distance from the guide's CV, along the line across (mixed
by L from the lines between the corners). 20 steps then move it along that line back to the opposite edge's own
curve. After that steps 2 and 3, with other Coons weights (L along the guide, the side edges' chord fractions
across). This part is inferred from the data and not exact on strongly curved edges.

**Show Deviation.** Close to the largest distance at 6 points per span of the result: shown .992 / .996 / 1.711 /
1.855 / .990 / .418, Surfcore .992 / .996 / 1.706 / 1.876 / 1.008 / .407.

Largest difference of any CV, Surfcore against Alias (mm):

| pair (3 x 3 spans) | | 2 x 2 patches | |
|---|---|---|---|
| defaults | 0.0035 | 3 x 3 spans | 0.0002 |
| U Smooth .5 / 1, V Smooth 1, U .3 + V .6 | 0.0035 | degree 5 x 4, 2 x 5 spans | 0.0004 |
| Auto Smooth U / U + V | 0.0067 / 0.0035 | the same, U Smooth .4, V Smooth .7 | 0.0021 |
| Extend (four edges) | 0.0023 | the same, CV Guide Edge 3 | 0.0020 |
| CV Guide Edge 1 / 2 / 3 / 4 | 0.057 / 0.0035 / 0.16 / 0.020 | | |

The 0.0035 sits at one border CV next to the kink; all other CVs of the default case agree to about 1e-5.

Surfcore's two earlier tests that contradicted this were changed: Extend as a length (10 mm) and "the guide edge's
parameter follows its arc length". The U Smooth test's wavy input was made longer (on the short waves Alias' rule
does not deviate more with smoothing).

Not compared: outlines that are not a grid (Surfcore keeps its own least-squares fit there), rational originals,
Maximum Gap G0, and how the result's u / v directions are chosen (2 x 2 patches picked in another order gave the same
directions).
