# Set Planar: recorded in Alias 2027.0.1 (2026-11-11)

Top view. Keypoint circle, centre (1180,-380,0), radius 50 (degree 6, 1 span). Surfaces > Set Planar, pick the
circle ("Select/Drag-select additional curves. If done, press GO button."), Go: "Created trimmed surface."
Result "trim_surface": degree 1 x 1, 1 x 1 spans (4 CVs), trimmed by the circle. Its corners on screen lie on the
circle's bounding square (x 1651..2004, y 294..647 px for the circle's 1651..2004 / 294..647): no margin.

Surfcore v0.30.1: Set Planar builds the same degree 1 x 1 plane on the curves' bounding rectangle in the best-fit
plane (axes: the plane's projection of X, or Y for planes facing X) and trims it with the curves. Not compared: the
plane's axes for curves not in a principal plane, several curves (holes), history.

## Alias 2027.1 over the MCP (2026-12-08)

Curves built over the API (degree 1, mm), picked over the API, then Set Planar and Go ("2 picked objects").

1. Rectangle (0,0) (80,0) (80,50) (0,50) and a hole (20,10) .. (40,30), both counter-clockwise in their plane, the
   plane tilted 30 degrees about X (point (x, y) at (x, y cos 30, y sin 30)): one "trim_surface", degree 1 x 1, CVs
   (80.4, -0.2165, -0.125) (80.4, 43.5178, 25.125) (-0.4, -0.2165, -0.125) (-0.4, 43.5178, 25.125): the bounding
   rectangle in the plane grown by 0.5 % of its size on each side (0.4 = 0.5 % of 80, 0.25 of 50); u runs along -X,
   v along world Y projected into the plane. The hole is trimmed out (is_point_active inside it 0, between 1).
2. Square (0,0) .. (100,100) at z = 0, counter-clockwise from +Z: CVs (100.5,-0.5) (100.5,100.5) (-0.5,-0.5)
   (-0.5,100.5): u along -X, v along +Y, normal -Z. Bevel's caps (BEVEL_2027.md, a clockwise rectangle): u along +X,
   normal +Z, the same 0.5 %.

Rule: the normal is the one the outer curve runs clockwise about; v = world Y projected into the plane; u = v x normal.
The 1 mm-scale "no margin" of the first record was read off the screen and is superseded. Knots: 1 x 1 spans centred
on 0.5 (case 1: u 0.334898 .. 0.665102, v 0.396811 .. 0.603189, i.e. 244.697 mm per unit in both; case 2: 0.346970 ..
0.653030, 330 mm per unit): the scale rule is not found; Surfcore keeps 0 .. 1.

Surfcore v0.197.0: the margin and the orientation as above (smoke test: both cases' CVs within 2.4e-5 mm). Not
compared: planes facing Y (Surfcore then takes u from X), several outer curves.

## 2026-12-26: seven cases (set_planar_2027.json): axes, knots, several curves

- v runs along world Y for a plane facing mostly Z, along X for one facing Y, along Z for one facing X.
- Knots (open until now): centred on 0.5; one unit is 1.65 x (dx + dy + dz of the curves' bounding box) along both.
- Several outer curves give one plane with several regions; a curve inside a hole is an island.

CVs, knots and the area left by the trim as Alias (rule key "ALIAS2027"; older planes keep knots 0 .. 1 and their axes).

## 2026-12-26: boundaries that are not flat (set_planar_warped_2027.json: 26 closed curves of degree 1, 3 and 4)

Alias takes a curve up to **1 degree**, whatever its size, and says nothing; beyond, the click is refused: "Curve is not planar."
- The angle: the plane of the curve's first three CVs (not in line), and the line from the first CV to each other CV: the largest angle between them.
  A rectangle 60 x 40 mm with one corner lifted: 0.6 mm taken, 0.7 mm refused; 30 x 20: 0.31 / 0.36; 60 x 120: 2.0 / 2.2; 80 x 120: 1.6 taken.
- The plane: through the first CV; its normal is the sum of the triangles (first CV, CV i, CV i + 1), i.e. the area vector of the CV polygon. Above
  degree 1 the last CV before the closing one is left out (one CV lifted alone: exactly no effect on the plane for that one).
- Margin and axes as for flat curves. Knots: 0.5 is the middle of the box around the CVs (put onto the plane), not of the curve; one unit is 1.65 x that
  box's sides added up (the older wording, "the curves' bounding box", held for degree 1 only).

Several curves picked together ("several" in the same file, 21 cases; the prompt line says "Created trimmed surface.", "Created 2 trim surfaces." or
"Error creating trim surfaces."):
- Closed curves: **one surface for each plane**. A hole turned by 0.003 degrees or more (0.003 to 0.8 tried) is a plane of its own: two surfaces, no
  hole. A parallel one 0.3 mm above still belongs to it, 0.5 mm above not (nothing tried between). The one surface then lies on the plane of the
  curve picked **last** (both picking orders recorded).
- Open curves that meet: refused as soon as they leave their common plane (the least tried: 0.0009 mm off).

Surfcore: rule key "ALIAS2027B" (every CV within 5e-7 mm, knots within 2e-5; before: the best-fit plane, up to 1 mm beside Alias', knots of cubics
0.09 off, and nothing refused). A dense curve whose first CVs lean by more than 1 degree but which is within 0.01 mm of a plane is taken. Older planes keep theirs.
Several curves: planar_sets (surftools.py) parts them at 0.002 degrees or 0.4 mm, open ones are refused above 0.0005 mm: limits put between what was
recorded, or just under it. After the history a set stays one surface, on the last curve's plane, with a word how far the others are off.
Surface and trim edges: see the next section.

## 2026-12-26: surface edges, trim edges, lines, parallel loops (set_planar_edges_2027.json: 78 cases)

- **One closed edge** (tube, trim edge of a warped plate): exactly as a closed curve: up to 1 degree, else "Curve is not planar."; plane, margin and knots by the
  same rule (natural edge: every CV within 0.00001 mm).
- **Four or six straight edges or lines that meet**: taken although not flat, up to 0.9 mm on 60 x 40 mm. The plane goes exactly through **three neighbouring
  corners** (28 of 28 loops), the others are off it. **Which three is not known**: the same quad at another place gave other corners, picked again at the same place the
  same ones; picking order, direction of the edges and size do not explain it. An error ("Error creating trim surfaces." at Go) came for a corner 1.2 and 2.5 mm up, but also three times for
  loops of a kind taken elsewhere (0.35, 0.7, 0.9 mm). The first note above, that open curves are refused from 0.0009 mm, holds for curved ones only.
- **Curved edges that meet**: taken when flat, refused in all twelve cases that were not, the least 0.0005 mm at one CV.
- **Parallel loops**: not a distance decides but an angle: the line between the **first points** of the two loops leaves the plane by up to 1 degree: one surface, else one
  each (0.9993 one, 1.0128 two). Found on ten pairs, then four new ones were foretold: all right (0.25 mm apart: two; 1.1 mm: one).
- Which plane one shared surface takes: an edge's when edges and curves are mixed, whatever the order (4 of 4). Two curves: the last picked in 9 of 14, the first in 5; no rule found.
- Four edges with one corner 0.1 mm up and a round edge as hole: one surface with the hole, parallel to the hole's plane, through the lifted corner (one case).

Surfcore: rule key "ALIAS2027C" (new surfaces from edges and from curves; older ones keep theirs). Limits and choices that are Surfcore's own: straight loops take the plane through the three
corners that leaves the others off least, up to 1 degree seen from a corner's farther neighbour (put between 0.859 taken and 1.146 refused); curved ones are refused above
0.0005 mm, with a trim edge (a fitted curve in Surfcore) above 1.5 x the position tolerance, where Alias is probably stricter; two curves share the last one's plane; a loop of
several edges that is not flat may be turned by 1 degree against its hole (one case).
