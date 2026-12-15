<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Conform Rig in Alias 2027.1 (2026-12-15)

Palette Object Edit > Dynamic Shape Modeling > Transformer Rig flyout > Conform Rig, default options. Toolbox:
Conform, contact, revert, commit, pick mask. Prompts: "Select geometry. [Accept Targets]" (a duplicate
`df_<name>` with history), "Select meshes, surfaces or surface curves. [Accept Conform Destination]", then
"Click-drag to slide target along surface." with Translate / Rotate / Scale / Elevate / Flip buttons.
Read over Alias' Python API (cm, converted to mm).

Target `conf_plate`: a flat bicubic Bezier plate, CVs x -15 / -5 / 5 / 15, y -10 / -10/3 / 10/3 / 10, z 0.
Alias keeps it 3 x 3 degrees, 1 x 1 span, 4 x 4 CVs in both tests (Minimum Spans: 1).

## Test 1: a hump along X (developable)
`conf_dest`: bicubic Bezier, CVs x -60 / -20 / 20 / 60 (u), y -40 / -40/3 / 40/3 / 40 (v), z 0 / 24 / 24 / 0
along u (z = 72 u (1 - u), top z 18). Result (rows u, first column v = 0):

    (-14.94543, -10.00001, 16.88317) (-5.05542, -10, 18.37073) (5.05543, -10, 18.37073) (14.94543, -10, 16.88317)
    inner column: (-5.05544, -3.33334, 18.37097) ...; all rows symmetric in y.

Surfcore's Conform Rig (geodesic polar coordinates from the destination's middle, refit at the Greville
points) gives the same CVs within 0.00087 mm.

## Test 2: a dome (doubly curved): not matched
`conf_dome`: as test 1 plus 0 / 12 / 12 / 0 along v (z = 72 u (1 - u) + 36 v (1 - v), top z 27). Alias:

    row 0: (-15.44014, -10.30146, 25.21108) (-15.52264, -3.47407, 25.99447) (-15.5152, 3.4973, 25.99416) (-15.42267, 10.31784, 25.21188)
    row 1: (-5.25274, -10.35989, 26.79124) (-5.28179, -3.50228, 27.60094) (-5.28019, 3.50657, 27.59895) (-5.24529, 10.36038, 26.79047)
    rows 2, 3: the same mirrored in x (to 1e-4 .. 1e-2: Alias' result is not exactly symmetric)

Alias' plate is about 3 % larger than the plate with lengths kept (its corner at x -15.44, y -10.30, on the dome;
Surfcore -14.92, -9.94: geodesic distance 18.03 from the contact). Not explained: not geodesic polar
coordinates, not a walk along the isoparms, not a linear map of the parameters at the contact point.

## Two curve targets on the dome (finding the rule)
`conf_lineX` (a straight cubic x -15 .. 15, y 0) and `conf_lineD` (x -15 .. 15, y -10 .. 10), conformed together
onto `conf_dome`: lengths 30 -> 31.1894 and 36.0555 -> 37.4826, both x 1.0396, in every direction (on the hump of
test 1: x 1.0). Their middle lands at (0.294, 0.196), not on the top (the plate's corners were point-symmetric
about the top: the offset shows only with the curves).

A model that explains the stretch: the destination is flattened conformally as a whole (least-squares conformal
map, free boundary) and scaled to keep its total area; the targets are placed in the flat map and mapped back.
On the dome this stretches lengths at the top by 1.0384 (tessellation 65 x 65; Alias 1.0396), on the developable
hump by 1.0 exactly. Normalising by the boundary length instead gives 1.071. Not built: the match is close but not
exact, and other conformal flattenings give other scales at the middle.
