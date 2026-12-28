<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Surface Edit > Intersect, Alias 2027.1 (2026-12-16)

The tool: "Select surface(s) to intersect, then press Go.", Go, "Select intersecting surface or construction plane."; each
surface clicked then is intersected at once. The stored options were used as found (On Both Surfaces: every run gave one curve
on each surface). Five pairs, read over the API; raw data in intersect_2027.json (surfaces, degrees, knots, uv CVs).

| pair | surfaces | degree | spans (CVs) on a / b |
|---|---|---|---|
| i0 | two planes | 1 | 2 (3) / 2 (3) |
| i1 | plane, cubic 1 x 1 span | 3 | 7 pieces (22) / the same curve data |
| i2 | plane, cubic 2 x 2 spans | 3 | 11 pieces (34) / 11, the same joints, other knots |
| i3 | cubic 1 x 1, cubic 2 x 2 | 3 | 9 pieces (28) / 9, the same joints, other knots |
| i4 | plane, degree 5, 1 x 1 | 3 | 10 pieces (31) / the same curve data |

Structure (the curve lives in (u, v) only; no curve in space):
- Cubic pieces, all inner knots triple. The joints lie on both surfaces within 2e-6 mm and the first and last one exactly on the
  surface edge; between the joints the curve is up to 0.0044 mm off the other surface.
- Joints: where the curve crosses a knot line of either surface (i2, i3), in i0 and i1 also at v = 0.501 (a start line of the
  search, it seems; not in i4), and between those the stretch is halved again and again so that both halves have equal chords
  (within 1e-4 mm in the pairs where the order of the halving is visible).
- The tangents are continuous; within a stretch also the first derivative (the knot spacing is chosen for it), at a stretch's
  ends not. The whole knot range is about the length in cm.
Open: when a piece is halved (its best cubic's error does not decide it: 0.0056 mm was kept, less than 0.0001 mm was halved), and
the tangent lengths: 0.07 to 1.34 of the chord, without visible rule where the curve is almost straight. So Alias' CVs and knots
can't be reproduced; the start direction of the curve (no rule seen) neither.

Surfcore against these: distance of the uv line that trims follow to Alias' joints, mm, before -> now:
i1 0.0031 -> 0.0007, i2 0.0038 -> 0.0006, i3 0.0180 -> 0.0002, i4 0.0087 -> 0.0006. Ends: up to 0.018 mm short of the edge (i3) ->
on it (below 1e-5). Off the other surface between the points: up to 0.016 -> 0.0005 (Alias 0.0044). Two planes: a cubic with 6
spans (in the right place) -> a line of degree 1 with one span (Alias: 2 spans, the extra joint at v = 0.501).
Different on purpose: Surfcore's curve on surface also shows a curve in space, a cubic with the fewest even spans within the
position tolerance (i1 to i4: 7, 14, 12, 32 spans; within 0.009 mm of Alias' curve).
Several branches and Trim Surface's own Intersect: last section.

## Trimmed surfaces, closed intersections, construction plane (2026-12-16, object_edit_2027.json)

- Trimmed: curves only where both trimmed faces are, on both surfaces. A plane through a plate with a hole: two lines on
  each surface that end at the hole, (0.546154, 0.346154) and (0.453846, 0.653846) on the plate. A plate trimmed along a
  line: one line that ends there. The part of the curve keeps its knot values of the whole one.
- Closed: a cylinder (radius 15 and 12 mm) through a flat and a curved plate. On the plate one closed curve (form
  closed), on the cylinder one open curve from seam to seam, both starting at the seam. Cubic arcs as before; Alias' curves
  are up to 0.004 mm off the exact intersection.
- Construction plane as the second input: "Only creating curves on first surface!", two curves on the surface.

Surfcore v0.423.0: the curves are cut at the trim edges (before: they ran on over the hole) and at the seam of a closed
surface (before, the (u, v) line jumped across the whole cylinder there, so a trim along it was wrong); a picked
construction plane counts as an infinite plane. Against Alias, in (u, v): trimmed cases 1e-5, closed ones 0.0001 on the
plates (60 mm wide) and 0.0003 / 0.0009 round the cylinders (0.003 / 0.009 mm), the plane 0.00016
(that is how far Alias' own curve is off the exact one). Smoke test
"Intersect faces". Not measured: a closed curve cut by a trim edge (Surfcore joins the two parts at its start).

## Several branches and branches that cross (2026-12-16, intersect_branches_2027.json)

A 60 x 60 mm plane with a wave (5 open curves), a saddle z = 4 a b (two straight lines that cross in the middle) and waves that
cut it in three open curves and a closed one; two cylinders of radius 20 mm crossing at a right angle, one of 20 with one of 15.

- One curve per branch. Where branches cross, every curve ends at the crossing: the saddle gives four lines of degree 1 that meet
  in the middle. The equal cylinders are cut at their two crossings and at the seam of the cylinder the curve lies on (6 pieces),
  and at one more place without visible reason (7 in all).
- Surfcore before v0.428.0: right number of curves except at crossings (the tracer ran round the corner from one branch into the
  other: two bent curves for the saddle) and a fragment of 14 points beside one end on the third part.
- Surfcore v0.428.0: the crossing points are found (both surfaces' normals parallel, the surfaces passing through each other as a
  saddle) and every curve is cut there; curves that only repeat another one are dropped. Same number of curves as Alias on the three
  parts, through all of its joints within 0.0008 mm; 40 random saddles on a plane: four straight lines from the exact crossing each.
  The equal cylinders: 6 pieces. Smoke test "Intersect branches".
- Trim Surface (its own Intersect) and its history use the same refined curves now (before: the unrefined line, up to 0.018 mm
  beside the intersection).

## Curved plates with uneven spans, weights and trims (Alias 2027.1, 2026-12-27, intersect_curved_2027.json)

Six pairs: bicubic uneven with 5 x 2 uneven (four branches, one closed), two plates that nearly touch, a steep sheet, degree 2 x 3 with bumps
(one closed curve), a piece of a sphere with weights, degree 7 x 3 with 1 x 3. Three of them again with trimmed faces (a hole across the closed
curve, both faces trimmed, a corner reaching into a loop).

- The same number of curves in all six; Alias' joints within 0.0011 mm of Surfcore's lines, the ends within 0.000005 mm. Nothing changed.
- A closed curve starts at another place of the loop.
- Trimmed: a closed curve cut by a trim edge comes as one piece more in Alias, because it is also cut at the place where the closed curve started
  (2, 4 and 3 curves, Surfcore 1, 3 and 2 until v0.488.0; since the user's decision of 2026-12-28 as Alias, next section). The ends lie on the trim edges; the comparison there is only good to 0.5 mm, as Alias fits imported trim curves again.

## Where a closed curve starts, and which way the curves run (2026-12-28, read out of the recordings above)

- **Direction**: in 21 of the 22 recorded runs (42 of 46 curves, on one or both surfaces) the curves run along (normal of the second surface) x (normal of the first
  one), normal = Su x Sv. The run "both faces trimmed" (intersect_curved_2027.json) contradicts it: all four curves run the other way. It would fit if its surfaces
  had been picked in the other order; that order was not recorded. A hint only: its closed curve starts on a knot of surface A (v = 1.4), the untrimmed pair's on
  a knot of surface B (u = 1.2). On the two plates that nearly touch the surfaces cross at a sine of at most 0.012, so these two curves say little.
  Recording wanted: this pair with both faces trimmed, once with A and once with B picked first.
- **Start of a closed curve**: at the seam if one of the surfaces is closed there. Else, in the three runs whose curve crosses inner knots of the second
  surface (pair 0, its trimmed copy, pair 3), the curve ends where it leaves the last patch (highest in U and in V) of the second surface: (u, v) on it (1.2, 1.3959),
  (1.4321, 1.4), (3.41, 2.0). When the highest patch in U is not the highest in V, Surfcore takes U first (not recorded).
- No rule found: pair 5 (the second surface has degree 1 with one inner knot; start (2.1818, 0.2535), near the loop's largest u) and the waves' closed curve
  (no inner knot crossed; start near its largest v). Surfcore's own start is taken there.

Not built into new runs because of that one run: the direction (`surfedit.alias_way`, switch `surfedit.ALIAS_WAY`, history key `alias_dir`). Intersect keeps Surfcore's
direction, which is the opposite one on most of the recorded curves (on 67 of the 71 lines the rule fits in metres, on all 71 in millimetres; the construction plane's
two were not counted there).
Built: the start (history key `cut_start`, only in Intersect itself; Trim Surface and the shell tools take the curves in one piece as before): a closed curve that a trim
edge cuts is also cut at its start. On the three trimmed pairs 2, 4 and 3 curves as Alias, the starts of the first two within 0.001 mm of Alias'. A piece shorter than
ten times the position tolerance is not cut off. Runs without the key keep their pieces, also in Query Edit. A closed curve that no trim edge cuts stays one closed
curve (its start is the tracer's, not Alias'). The seventh piece of the two equal cylinders may be such a cut at the start as well (not looked into).
