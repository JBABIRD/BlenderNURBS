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
a curve floor(100 d L / E) + 1, a surface floor(50 d L / E) each way (by its longer border), at least 3 (all rigs, with or without a constraint).
**The box** (rigs 6, 11, 12, 13; that is where E comes from): the targets and constraints where they were when added, the modifiers where they are now. A curve
counts by its points at 0, 1/53 ... 52/53 of its parameters, so without its end (lines of 200, 100, 80 mm with 8, 1, 4 spans all end 1/53 short);
a surface counts whole. Samples that coincide count once. On a surface: first along its longest border (of all four), then from
each of these points along the isoparametric curve across (rig 9, 10: 0.0005 mm). A modifier with a new shape, or the second shape of a predefined pair, is
sampled the same way with the same count; point i goes to point i.

| rig | samples | |
| --- | --- | --- |
| 3 | 63 | strips 3 x 11 and 3 x 3, modifier 3 x 7 |
| 4 | 46 | curves of 100 mm 29, 60 mm 17 |
| 5 | 40 | curves of 400 mm 34, 60 mm 6 |
| 6 | 11 | one modifier of 40 mm, no constraint (11 fits 60 times better than 10 or 12) |

**Tangential constraints, and no constraint at all** (rig 3 tangential: 10 of 10 points; rigs 6, 11, 12, 13: 374 points within 0.000005 mm): the warp above times a factor,
f(x) = sum of c_i |x - p_i| (no constant part), 0 at the samples of Tangential constraints, 1 at all other samples (modifiers and Positional constraints).
Warp and factor are both 0 there, so their product has no slope. Without a constraint the eight corners of the box twice the rig's box about its middle take that place: 0 in
the warp, 0 in the factor. Not known: whether the samples of rigid targets are 1 in the factor (Surfcore: yes); Scale Tangent (Surfcore: factor f + s (1 - f)).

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

- The inner CVs of a surface that is folded or cut by the region (rig 10, F: 48 mm off on a 240 mm move; corners and borders within 0.001). Tried and
  not it: least squares over 4 x 4 to 13 x 13 points with the borders held, all CVs free, row curves first, with and without the region, Coons.

Not compared: Accurate, Boundary off, Scale Tangent, Rigid Translate / X / Y / Z (no right-click menu opened on a rigid target, three tries), rigid
meshes, surfaces as predefined pairs or with a new shape, meshes.

## Stress (2026-12-25, by its window; `transformer_rig_stress_2027.json`)

A straight constraint of 140 mm, a straight modifier across it or parallel to it at 5, 10, 20, 40 mm, moved with Move and typed places.

- Too much stress: the prompt line and Status say **"Failed. Stress exceeds threshold."**; the targets keep their last good shape, drawn dashed. With the
  rig open one red arrow with the label **"Max stress"** stands at one sample. Moved back, the targets follow again.
- Two lines that cross are no stress by themselves: 10 mm up at the crossing works (density 0.5).
- **The rule** (twelve limits, 2.00 within 0.7 %; found by trying some 500 measures, the next best is off by 41 %): at each sample i
  S_i = sum_j (|v_i - v_j| / r_ij) (1 / r_ij) / sum_j (1 / r_ij), over all other samples j (constraints: v = 0), r the distance before the move; **the rig fails where the largest S_i is
  over 2.** The direction of the move does not count (15.0 to 15.6 mm along x, y and z).
- With parallel lines the limit is in proportion to their distance (44.2 mm at 5 mm, 88.3 at 10, 173 at 20) and falls with fewer samples (17.4 mm with 6 a line).
- Draw Modifier Sampling: black dots at the samples, yellow lines from the modifiers' samples to where they are now.
- Not known: whether rigid targets' samples and, without a constraint, the box's corners count (Surfcore: no).
- Number of Samples for these lines (drawn with New Edit Point Curve): 72, 143, 100, 20 ..., one a line less than floor(100 d L / E) + 1 with E from 52/53 of the
  curve; it fits E a hair over 140, the whole length (density 0.05: 6 a line, not 5). So the 1/53 holds for the curves of the script interface (parameters 0 to 1); not solved.

## Show Pick Mask (2026-12-25)

Window "Transformer Rig Pick Mask", the only entry of the toolbox that works without a rig. Header "Select Target Geometry By" (Transformer Rig, Add Flexible / Rigid
Targets), "Select Modifier Geometry By" (Free, Predefined), "Select Constraint Geometry By", "Select Geometry To Remove By"; Component (on) or Selection Sets;
Chain Select (off); Reset, Clear All. **One mask for all tools**: Curve switched off for constraints is off for modifiers and targets too. What a tool does not take is greyed:

| type | on at first | targets | modifiers | constraints | remove |
| --- | --- | --- | --- | --- | --- |
| Surface, Curve | yes | x | x | x | x |
| Mesh, Subdivision Body, Subdivision Vertex | yes | x | | | x |
| Group / Instance | no | x | x | x | x |
| Point | no | | x | x | x |
| Surface Isoparam, Surface Trim Edge, Curve-on-surface | no | | | x | x |

The open window does not follow a change of the tool (header and greying stay until it is opened again). A target with construction history: "An active item has
construction history. If you continue, history will be removed. Do you wish to continue?"
