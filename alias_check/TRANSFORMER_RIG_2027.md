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

**Samples**, evenly by arc length, ends included; L the length, E the longest side of the box around the whole rig, d the density:
a curve floor((100.1 d + 0.351) L / E) + 1, a surface floor half of that each way (by its longer border), at least 3. The two constants are fitted
to rigs 3, 4, 5, 7, 8, 9, 10 and densities 0.3 to 1.9; one count is off by one (rig 10 at 0.5: Alias 45, here 46; the same L / E as in rig 4, which
Alias counts the other way). Samples that coincide count once. On a surface: first along its longest border (of all four), then from
each of these points along the isoparametric curve across (rig 9, 10: 0.0005 mm). A modifier with a new shape, or the second shape of a predefined pair, is
sampled the same way with the same count; point i goes to point i. Without a constraint (rig 6, one recording): 120.4 d L / diagonal.

| rig | samples | |
| --- | --- | --- |
| 3 | 63 | strips 3 x 11 and 3 x 3, modifier 3 x 7 |
| 4 | 46 | curves of 100 mm 29, 60 mm 17 |
| 5 | 40 | curves of 400 mm 34, 60 mm 6 |
| 6 | 12 | one modifier of 40 mm, no constraint |

**Curves**: raised to degree 3; end CVs as the warp takes them; the second CVs along J^-T t (t the old end leg, J the derivative of
the whole map); their distances and the CVs between by least squares through (degree + 2) x (CVs - degree) + 1 points, evenly over the parameter
range (degree and CVs after the raise). Within 0.0013 mm on all recorded curves (degrees 1, 2, 3, 5; 1 to 40 spans), one of degree 5 across the edge of the region 0.006 mm.

**Surfaces**: corners as the warp takes them, each edge by least squares with its ends held through 4 spans + 1 points, at least 7
(exact); the CVs inside: rule not found, least squares with the edges held is within 0.02 mm on a 3 mm move.

**Region of Interest**: a field over space, f(x) = sum of b_i |x - c_i| (no constant part), 1 at the modifiers' samples (where they were), 0 at
the constraints', -1 at the clamp points. Where f is negative a point does not move: samples of curves and surfaces before the fit, samples of
rigid targets. So a constraint also cuts curves that pass it at a distance. Right at all 24 curve ends of rigs 3, 4, 5, all corners of
rig 10's surface, and with the fit every CV of these curves.

**Rigid targets** (rigs 7 to 10: within 0.0005 mm): the targets of one Add Rigid Targets are one body, labelled Rigid(n), n the lowest free number; each
further run makes its own. Its motion is the best fitting rigid motion (least squares) from its samples to where the warp of modifiers and
constraints takes them. Samples: floor(d L / 10 mm) + 1 along a curve, floor(d L / 20 mm) each way on a surface, at least 3: an absolute
spacing, not by the rig's size; spread as above. The flexible targets follow a second warp: through the modifiers', the constraints' and all rigid
targets' samples with their moves. Number of Samples leaves the rigid ones out.

**Clampers** (rig 9): "Click on any geometry to place a new clamp point. Click [Done] = when done."; a pink cross with the label Clamp at the clicked
point of the changed geometry. It is no sample of the warp, only the -1 in the region's field.

**Add, Remove, Revert, Commit**: Remove From Rig gives a target its original shape back, the rig is evaluated at once. Revert asks "REVERT will remove
all Transformer Rig output geometry and delete the current Transformer Rig history. Do you want to continue?", the originals are back, a moved modifier
stays moved. Commit asks "COMMIT will remove all Transformer Rig input Target geometry and delete the current Transformer Rig history. ...", the changed
geometry stays under the originals' names, modifiers and constraints stay as plain curves. Surfcore: the same results without the questions (one undo step). The first
Go shows a box "Transformer Rig History has been created ..."; Surfcore has none.

Not solved:

- Tangential constraints: rig 3 with strip CA Tangential. Tried on the r^3 warp: slope conditions at all or some of its samples, in all
  directions or some, other kernels, polynomials, corners. Surfcore uses zero slope at all of its samples: up to 3.7 mm
  off on a 3 mm move far from the constraint, close to it within 0.05 mm.
- No constraint at all (rig 6): something holds the outside back. Surfcore puts eight still corners on a cube of 1.332 times the
  rig's longest side: within 0.62 mm on a 10 mm move.

  Where Alias' points are is known (dots of Draw Modifier Sampling, rig 7 before its constraint): the corners of a box about
  the middle of the rig's box, twice its size, eight more in Number of Samples. What they do is not: values 0, slopes 0, both, points beside them,
  kernels r, r^2 log r, r^3, r^5 with and without a polynomial are all more than 5 % of the move off with the corners there.
- The inner CVs of a surface that is folded or cut by the region (rig 10, F: 48 mm off on a 240 mm move; corners and borders within 0.001). Tried and
  not it: least squares over 4 x 4 to 13 x 13 points with the borders held, all CVs free, row curves first, with and without the region, Coons.

Not compared: Accurate, Boundary off, Scale Tangent, Rigid Translate / X / Y / Z (no right-click menu opened on a rigid target, three tries), rigid
meshes, surfaces as predefined pairs or with a new shape, meshes.
