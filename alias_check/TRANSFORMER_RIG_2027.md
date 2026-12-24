# Transformer Rig in Alias 2027.1 (2026-12-22 its windows, 2026-12-24 its results)

## Window "Transformer Rig Options" (new rig)

| option | value |
| --- | --- |
| Show Original Geometry, Show All Geometry | off |
| Fitting Objective | Hull Shape(Explicit); the other one is Accurate(Adaptive) |
| Boundary (Hull Shape only) | on |
| Minimum Degree (u,v) | 3; with Accurate 5 |
| Minimum Spans (u,v) (Hull Shape only) | 1 |
| Fitting Effort (Accurate only) | list, was empty when read |
| Scale Tangent | 0 |
| Default Constraint Type | Positional |
| Draw Modifier Sampling | off |
| Draw Clamp Visuals | on |
| Sampling Density | 0.5 |
| Maximum Samples | 1000 |
| Auto Update, Mesh Output, Trim-Shrink Output | off |

The very first time the window opened (rig just made) it showed Tangential and 100 samples, afterwards always Positional and
1000, also with a current rig. The window's reset was not used. A new constraint got the label Pos. The stored
NurbsWarpMethod 1 of DefaultPrefs.json therefore most likely means Hull Shape.

## Behaviour

- Toolbox: only Transformer Rig works without a rig. With targets everything but Clampers works; Clampers needs a modifier too
  (targets and two constraints were not enough).
- A rig with targets only is dropped when another tool starts.
- Constraints are red with a label in the middle, Pos or Tan. Right-click on one: Remove, Tangential, Positional.
- Free modifiers are drawn dotted in cyan. The sampling dots are black.
- A right-click on a flexible target (two tries) or on a free modifier (one try) opened no menu.

## Number of Samples

One square plane as constraint, samples per direction:

| density | 0.1 | 0.15 | 0.25 | 0.3 | 0.4 | 0.5 | 0.6 | 1 | 2 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| samples | 3 | 3 | 5 | 7 | 9 | 11 | 14 | 23 | 47 |

All nine fit ceil(24 x density) - 1 with at least 3, and also floor(k x density) with k between 23.5 and 24.

With a strip of the same length and 0.5 width added farther out, the total was 88 at density 0.5, which is 8 x 8 + 3 x 8. With a
third plane as free modifier it was 152 = 88 + 8 x 8. So the spacing follows the size of the whole rig; the exact measure is open.
The samples are spread evenly and lie on the borders too. Above the maximum the window says "exceeds maximum allowed".

## The deformation (2026-12-24, over Alias' script interface; Hull Shape, Boundary on, density 0.5)

Recorded: `transformer_rig1` ... `transformer_rig6_2027.json` (cm, target name -> CVs), `transformer_rig3_tangential_2027.json`.
Built into new rigs of Surfcore (`"rule": "ALIAS2027"`); rigs made before keep Surfcore's own warp. Check "Transformer rig as Alias".

**Warp** (at least one Positional constraint): move(x) = sum of a_i |x - c_i|^3 over all samples c_i, no constant or linear part, no
box corners; the a_i from: constraint samples 0, modifier samples their move. Ends of curves and corners of surfaces agree
within 0.000005 mm on five rigs. A modifier's samples sit where it was when it was added.

**Samples**, evenly in the parameter, ends included; L the length, D the diagonal of the box around the whole rig: a curve
floor(120.4 density L / D) + 1, a surface floor(60.2 density L / D) each way, at least 3. (The rigs leave 60.14 to 60.29 for the 60.2.
Only density 0.5 was recorded with the lengths known; other densities are taken in proportion.) Samples that coincide count once.

| rig | samples | |
| --- | --- | --- |
| 3 | 63 | strips 3 x 11 and 3 x 3, modifier 3 x 7 |
| 4 | 46 | curves of 100 mm 29, 60 mm 17 |
| 5 | 40 | curves of 400 mm 34, 60 mm 6 |
| 6 | 12 | one modifier of 40 mm, no constraint |

**Curves**: raised to degree 3; end CVs as the warp takes them; the second CVs along J^-T t (t the old end leg, J the derivative of
the whole map); their distances and the CVs between by least squares through 5 spans + 1 evenly spaced points. Within 0.0013 mm on
all recorded curves (degrees 1, 2, 3, 5; 1 to 40 spans).

**Surfaces**: corners as the warp takes them, each edge by least squares with its ends held through 4 spans + 1 points, at least 7
(exact); the CVs inside: rule not found, least squares with the edges held is within 0.02 mm on a 3 mm move.

**Region of Interest**: the points of a curve beyond a constraint are held (move 0) before the fit. Alias also cuts curves that only
pass the constraint at a distance (14 mm in rig 4, not at 17 mm); Surfcore cuts only what touches it (its own rule).

Not solved:

- Tangential constraints: rig 3 with strip CA Tangential. Tried on the r^3 warp: slope conditions at all or some of its samples, in all
  directions or some, other kernels, polynomials, corners. Surfcore uses zero slope at all of its samples: up to 3.7 mm
  off on a 3 mm move far from the constraint, close to it within 0.05 mm.
- No constraint at all (rig 6): something holds the outside back. Surfcore puts eight still corners on a cube of 1.332 times the
  rig's longest side: within 0.62 mm on a 10 mm move.

  Where Alias' points are is known (dots of Draw Modifier Sampling, rig 7 before its constraint): the corners of a box about
  the middle of the rig's box, twice its size, eight more in Number of Samples. What they do is not: values 0, slopes 0, both, points beside them,
  kernels r, r^2 log r, r^3, r^5 with and without a polynomial are all more than 5 % of the move off with the corners there.
- A rigid target in the rig (rig 7: `transformer_rig7_2027.json`; T0 (10,30,0)-(150,30,0) mm with 8 spans, C (0,0..100,0), modifier
  (80,20..80,10) moved by 5/-4/12 mm, rigid curve R (40,60,0) (50,75,5) (70,70,0) (90,55,10) (100,70,20), 2 spans; the modifier added
  before the constraint). R keeps its shape and turns by 2.4952 degrees. Surfcore's best rigid motion of its CVs is 0.33 mm off, and the
  flexible curve beside it does not follow the warp of modifier and constraint any more (its right end lies 180 mm away from it).

Not compared: Accurate, Boundary off, Scale Tangent, rigid targets, predefined modifiers, clampers, meshes.
