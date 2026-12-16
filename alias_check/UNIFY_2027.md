# Unify Surface Orientation (Alias 2027.1, over the API, 2026-12-08)

Measured with `AlToolUnifyNormals` (the API's tool; `AlUnifyNormalsParams` defaults: method Geometric, op Swap UV,
preserve_vn_dir False). The UI tool from the palette was not driven; its option defaults in
tool_option_defaults.json are `mo_unify_normals_type` 0 and `mo_unify_normals_operation` 131 (meaning not known).

Inputs: bilinear patches (1 x 1 span, degree 1), 100 x 100 mm, normals read from the CV grid
((P10 - P00) x (P01 - P00)).

## Sets and the reference surface

- The tool splits the input into G0-connected sets (`num_sets()`); `set(i).normal()` is the normal at the
  midpoint of the set's reference surface = the set's **first surface in the input order** (checked by giving the
  same surfaces in reverse order: the reference changed with it).
- Every other surface of the set is turned to agree with the reference across the shared edges. The direction is
  NOT forced outward: a closed box of 6 faces whose reference face pointed inward ended with all 6 inward; with
  the bottom face first (pointing up = inward) also all inward.
- Flat strip of 3 coplanar patches (+z, -z, +z): all +z (reference +z).
- Open U channel (floor and two walls): all agree with the reference wall.

## What connects

- Two patches side by side with a gap along the edge: 0.001, 0.005, 0.01, 0.02, 0.05, 0.1, 0.11, 0.15, 0.19 mm
  connect (one set); 0.2, 0.21, 0.25, 0.3, 0.4, 0.49, 0.5, 1 mm do not. The limit is 0.2 mm = Alias' Stitch
  tolerance default (mo_stitch_tolerance 0.02 cm).
- A step across the edge (the second patch raised 0.005 - 0.05 mm) connects.
- Half an edge shared (T arrangement) connects; touching only at a corner does not.

## Turning a surface (op)

Swap UV (default): u and v are exchanged; CV (0, 0) stays where it was. The other choices are Reverse U and
Reverse V.

## Surfcore (v0.179.0)

`surfcore.unify_normals` does the same: shared edges from the shell topology (breptopo.build) with a 0.2 mm
gap, sets by shared edges, the first picked surface of each set as reference, the others turned with Swap UV
(option Operation: Swap UV / Reverse U / Reverse V; trim loops follow). Smoke test "Unify Alias": the box, the
strip, the 0.19 / 0.21 mm gaps and the corner contact as above. Before, Surfcore pointed every normal away from
the middle of the picked surfaces (outward), which gave a different result from Alias for the box with an inward
reference and left flat sets mixed.

## The tool in the palette (Unify Normals Control, mouse, 2026-12-16)

Unify Type **Visual** (default) / Visual And Geometric; the second shows the operation **Reverse U** (default) / Reverse V /
Swap UV. Pick surfaces, Classify ("N continuous set(s) found. Align master normals as desired and click 'Unify'"): one arrow
per set, a click on it turns it round; Unify ("Normals unified across N set(s)").

- The arrow is the **geometric** normal of the set's reference surface, in both types.
- Visual: only the visual flags change (ORIENTATION_2027.md), so that every visual normal agrees with the arrow. Four plates
  in a row with normals + - + - and flags 0 0 1 1 end with flags 0 1 0 1; with the arrow turned round 1 0 1 0.
- Visual And Geometric: the geometry is turned where it is against the arrow, all flags become 0.
- Which surface is the reference varied (first, third and middle one of three strips picked over the API); Surfcore takes the
  first picked one, as over the API.

Surfcore v0.424.0: Unify Type, Operation (default now Reverse U, as the tool; the API's default is Swap UV) and Flip Master
Normals (all sets at once, for the click on the arrow). Smoke tests "Visual orientation" and "Unify Alias".
