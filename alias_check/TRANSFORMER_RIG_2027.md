# Transformer Rig in Alias 2027.1 (2026-12-22, read from its windows; no CVs compared yet)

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

Open: the deformation itself (needs CVs over the script interface).
