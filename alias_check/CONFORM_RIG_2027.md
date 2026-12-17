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

## Test 2: a dome (doubly curved)
`conf_dome`: as test 1 plus 0 / 12 / 12 / 0 along v (z = 72 u (1 - u) + 36 v (1 - v), top z 27). Alias:

    row 0: (-15.44014, -10.30146, 25.21108) (-15.52264, -3.47407, 25.99447) (-15.5152, 3.4973, 25.99416) (-15.42267, 10.31784, 25.21188)
    row 1: (-5.25274, -10.35989, 26.79124) (-5.28179, -3.50228, 27.60094) (-5.28019, 3.50657, 27.59895) (-5.24529, 10.36038, 26.79047)
    rows 2, 3: the same mirrored in x (to 1e-4 .. 1e-2: Alias' result is not exactly symmetric)

Alias' plate is about 3 % larger than the plate with lengths kept (its corner at x -15.44, y -10.30, on the dome;
Surfcore before v0.422.0 -14.92, -9.94: geodesic distance 18.03 from the contact). Explained below; it is not geodesic polar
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

## The rule (2026-12-16, built in v0.422.0)
Measured: ten destinations, each with 50 straight 4 mm cubics along X and Y on a grid x -50 .. 50, y -30 .. 30 (their
ends are exact samples of the map) and, on e1 .. e6, two plates and three long lines. Data: conform_rig_2027.json. d1 dome
120 x 80 (z 24 / 12), d2 the same twice as large, d4 saddle (24 / -12), d5 dome 120 x 120 (24 / 24), e1 a lopsided
free-form patch, e2 the same with U reversed, e3 with U and V swapped, e4 6 x 5 CVs with uneven knots (U 0 1 1.5 4,
V 0 1 3), z 61 mm high, e5 dome 80 x 120 (12 / 24), e6 dome 80 x 50 (16 / 8; the targets run past its edges).
- The destination is flattened as a whole by a least-squares conformal map (LSCM, free boundary) and scaled to the area of
  the surface (the scale against the targets is 0.9999 .. 1.0000). Every target point lies exactly on the surface at its
  place in the flat. Doubling the size changes nothing (d2).
- The grid: even cells in the parameters, as many along U as along V (48 and 100 give the same), cut along (i, j) -
  (i + 1, j + 1), pinned at the corners (u0, v1) and (u1, v0): on d1, d2, d4, d5 100 points each within 0.006 mm (rms
  0.002). The other diagonal or other pins are 0.03 .. 0.1 mm off, which shows how much the pins matter.
- The contact point is the surface's parameter middle (all ten), not the middle of the flat. With curve targets the
  contact lies (-0.038, -0.039) mm beside the middle of their box; with plates alone at 0.
- The targets' X goes along the flat's long direction: the principal axis of its boundary points with every knot span
  divided alike (within 0.15 deg; e4 0.6 deg), whatever U and V are (e3, e5), towards world +X; where it runs across X
  (e5) the targets' Y goes towards +X. On the square dome d5 it is the diagonal.
- Past the edges the targets go on in the tangent plane at the nearest place of the edge (e6 within 0.02, e4 within 0.08 mm of
  that plane).
- Heights: Parallel Normals' default keeps the contact point's normal (plate p5, 5 mm high).
Surfcore v0.422.0 against Alias (100 points; in brackets the geodesic rule of v0.391 .. v0.421, turned the best way):
d1 max 0.014 mm (1.22), d2 0.016 (1.93), d4 0.007 (1.15), d5 0.014 (1.79), e5 0.19 (1.22), e1 0.31 (3.95), e2 0.33
(4.02), e3 0.31 (7.33), e6 0.33 (1.86), e4 4.3 (17.5); plates on d1 0.003, e5 0.014, e6 0.06, e1 .. e3 0.07 (p0) mm.
Plates are refitted as the other rigs' targets since 2026-12-17 (TWIST_RIG_2027.md, "The refit"; on the hump 0.0006 mm, before 0.0009).
Open: which vertices Alias pins and how it divides lopsided destinations. On e1 .. e4 its map is conformal too
(Surfcore's flat followed by a polynomial of degree 4 fits it within 0.004 mm; e4 0.016), but no pair of boundary pins,
diagonal, cell ratio, arc-length or curvature division, triangle weighting, spectral or angle-based flattening tried
gives better than 0.02 .. 0.1 mm. e4 is worst because of its turn (0.6 deg) and its steep sides.

### Curve targets (first measurements; the rule is at the end)
Alias gives a conformed one-span cubic back as the cubic with the exact ends and, as end tangents, the map's tangents
pressed onto the plane across the contact point's normal (no height): CVs within 0.07 .. 0.15 mm on e1, e2, e5 (30 mm
line), so a 30 mm line leaves the surface by 0.7 .. 1.8 mm in its middle and a 60 mm line by 3 .. 6.6 mm. Surfcore
does the same since 2026-12-17 (option Curves On Surface: it stays on the surface).

## Change Contact Point, Revert, Commit, more curve targets (2026-12-17)
Conform Rig (plate 30 x 20, bicubic, z 40, on the dome of CONFORM_RIG_2027.md test 2):
7. CHANGE CONTACT POINT: prompt "Use the manipulator to translate the contact point or rotate the reference frame.  Click [Done] to finish, or [Reset] to use the default position and orientation."; buttons Reset / Done. Not a click: a manipulator
   (three arrows, three balls) stands on the ORIGINAL plate at its middle. **The target jumps**: the point of the destination stays where it is, the plate slides so that the new contact point lies there. X arrow dragged to the right
   by about 6 mm: the CVs' row y -10 went from x -15.4401 .. 15.4227 to x -21.2762 .. 9.5257 (z 24.1441, 26.2871, 26.9349, 25.9451), at once while dragging; Done changes nothing more and goes back to "Click-drag to slide target along surface.".
8. REVERT: Confirm "REVERT will remove all Conform Rig output geometry and delete the current Conform Rig history.  Do you want to continue?" (Yes / No, No default): `df_cpl` deleted, original and destination as before; the tool asks for new targets.
   COMMIT: Confirm "COMMIT will delete the current Conform Rig history.  Do you want to continue?": **the original STAYS** (other than Lattice Rig), the result is renamed to the original's name with a number (`cpl#2`), no history, not picked; the
   tool asks for new targets. (While the rig is alive the original is visible too, not hidden as with Lattice Rig.)
9. CURVE TARGETS (conform_rig_curves_2027.json: CVs and knots): all in ONE rig (so the contact point is the middle of their common box; a third line k1s1 at y -15 was added to centre the box on y 0), z 40, dome at the origin.
   - **Yes, the end tangents are pressed flat in all of them**: the second CV has exactly the height of the end CV. Ends on the dome within 0.001 mm.
   - Degree 1, one span comes back as **degree 3, one span** (so as the one-span cubic before); it leaves the dome by up to 4.66 mm in the middle.
   - Degree 5, one span stays degree 5, 6 CVs; off the dome by -0.98 .. +0.57 mm. Degree 3 with 4 spans keeps its knots, 7 CVs; off by -0.67 .. +0.31 mm. The CVs' number never grows.
   - Where the curves meet the dome besides the ends: degree 5 at t 0.3336 and 0.668 (two free CVs: near 1/3 and 2/3, not exactly), degree 3 with 4 spans at t 0.208, 0.402, 0.596, 0.791. No rule looked for.
   - CVs, mm: k5s1_0 (-29.97945,0.03093,22.50616) (-18.2085,0.021,22.50616) (-5.80297,-0.03331,30.60776) (6.99195,0.03531,30.78346) (19.37008,-0.02505,22.16839) (31.08571,-0.03336,22.16839)
     k3s4_0 (-29.97945,0.03093,22.50616) (-25.07475,0.02679,22.50616) (-14.99622,0.00557,27.58639) (0.59154,-0.00072,26.38022) (16.15788,-0.00534,27.42769) (26.20461,-0.0299,22.16839) (31.08571,-0.03336,22.16839)
     k1s1_0 (-29.97945,0.03093,22.50616) (-10.39428,0.0144,22.50616) (11.59258,-0.01953,22.16839) (31.08571,-0.03336,22.16839); the y 15 ones in the JSON.

### The rule for curves (found 2026-12-17 from conform_rig_curves_2027.json, built in conformrig.conform_curve)
- The ends are the map's points. The end tangents' DIRECTION: the mapped curve's tangent pushed along the surface's normal at that end into the plane of the contact point (within 0.2 degree; a plain
  projection is 3 degrees off at y 15). Their LENGTHS and the CVs between: least squares to the mapped curve at dense parameters (8 steps per span; 6 to 400 give nearly the same). Degree 1 becomes
  one cubic span.
- All seven lines (degree 1, 3 with 4 spans, 5; 60 mm on the dome) within 0.05 mm of Alias' CVs, most within 0.02.
- The contact point: Alias' box round curves misses the last 1.9 % of each (0.566 mm beside the middle for 60 mm, 0.294 / 0.196 for 30 x 20, 0.038 for 4 mm): the middle of the parameters 0 to 0.981.
  All these lines run towards + X and + Y; other directions were not recorded.
- Change Contact Point: with the drag's length taken from one number the other seven agree within 0.02 mm.
