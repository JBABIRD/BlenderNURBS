# Extend (Object Edit): recorded in Alias 2027.0.1 (2026-11-11)

Extend Object Options: Extend Type Linear / Extrapolate (default) / Along Edge; Merge on; Chain Select off;
Inter Continuity Check (greyed); Measurement Distance (default) / Percentage; Distance 0.000 (0 = drag
interactively); Percentage. Prompt "Select a CURVE, SURFACE or CURVE on SURFACE to extend."; the end nearer the
pick is extended ("Extend length: 20.000000 mm" on the prompt line).

Test (Top view, 3.5 px/mm): CV curve (1240,-520) (1260,-520) (1280,-510) (1300,-490), degree 3, 1 span, Extrapolate,
Merge, Distance 20, picked near its end. Result: still 4 CVs (degree 3, 1 span); read off the screen: CV1 (1264.6,
-520), CV2 (1288.9, -505.1), the end moved out along the curve.

Surfcore (core curve_extend, already used before): the end span's polynomial carried on by 20 mm of arc (s = 1.2229):
CV1 (1264.457,-520), CV2 (1288.914,-505.046), CV3 (1313.372,-475.138), 1 span: identical within the reading.
v0.31.0 adds Alias' options (Extend Type Linear, Merge off = separate curve, Measurement Percentage) and extends
the end nearer to the pick by default.

Not recorded: multi-span curves, Linear, Merge off, Along Edge, surfaces.

## Surfaces, Alias 2027.1 (2026-12-08)

Extend with the defaults (Extrapolate, Merge, Distance 0), a click on the surface's u = 1 edge, then 20 typed on the
prompt line ("Extend length"). Bicubic one-span patches, CVs (30 i, 30 j, z[i][j]) mm:
- A: z = [0 5 8 3] [4 12 10 6] [2 9 14 8] [0 6 10 5]: still 1 span (knots 0 0 0 1 1 1), every row carried on as the same
  cubic to u = s = 1.221425 and reparameterised to 0..1: the CV columns at x = 0, 36.64274, 73.28548, 109.92822 (end
  row z -1.26341, 4.11574, 6.05765, 2.22832). The same when the edge is picked at v = 0.2 or 0.4.
- B: z = 0 except the last row [0 10 20 30] (the end slope 0 at v = 0, 45 degrees at v = 1): x end 107.07107, end row
  z 0, 16.83794, 33.67587, 50.51381 (s = 1.189679).

Rule (both exact): s - 1 = the mean over the edge's two corners of length / |dS/du| there (A: 20 / 90.1998 and
20 / 90.4489; B: 20 / 90 and 20 / 127.279, i.e. 17.071 mm = 20 (1 + cos 45) / 2 in x). No row's arc length is 20 mm
(A: 19.97 .. 20.18). For curves the 20 mm are arc length (see above), so the two differ.

Surfcore v0.193.0: the core's surface_extend uses this step (before: length / the mean speed of all CV lines); Rust test
surface_extend_as_alias. Not compared: Linear, Along Edge, Merge off, Percentage, multi-span surfaces, rational
surfaces; Surfcore's surface Extend operator still has only Edge and Length.

Linear (surface A, 20 mm, edge picked at v = 0.2): a new straight span, u knots 0 0 0 1 1 1 1.22173 (x3) (a triple knot
at the old end, 1.22173 - 1 = 20 / |dS/du| at the v = 0 corner), each row continued along its end tangent with CVs at
thirds; the rows end at x = 109.89533 (19.895 mm in x for every row, end row z -1.32636 at v = 0 and 3.01047 at v = 1).
Why 19.895 mm (not 20 along the tangent: 19.94 / 19.97 mm on the two corner rows): see the rule below.

Linear on surface B (20 mm, edge picked at v = 0.3): u knots 0 0 0 1 1 1 1.22222 (x3) (20 / 90, the v = 0 corner
again), rows end at x = 107.13005, end row z 0, 15.71002, 31.42003, 47.13005 (CVs at thirds along each row's tangent).

Rule (A and B exact): every CV row j goes on by h D_j (D_j = the row's end derivative, 3 (P3 - P2) here) with one
h = length / the mean of |D_j| over all CV rows (B: 20 / 105.0786 = 0.190334; A: 20 / 90.4736). The new span's
parameter length is length / |D_0| (the v = 0 corner, whichever point of the edge was picked). Surfcore v0.196.0 builds
Linear for surfaces this way (smoke test; Extend Type option of the surface Extend operator).

Extrapolate on a two-span surface (2026-12-08): bicubic, u knots 0 0 0 1 2 2 2 (Alias' real knot vector), CVs
(30 i, 30 j, z) with z rows [0 5 8 3] [4 12 10 6] [2 9 14 8] [0 6 10 5] [1 4 7 2], 20 mm on the u end: still 2 spans,
the first two CV rows unchanged, the last span carried on to 2 + 0.221608 (the corner rule: 20 / 90.05 and 20 / 90.449),
CV rows x 63.32414, 96.64827, 142.31805 (end row z 1.98126, 2.59124, 4.86907, -0.2182). Knots 0 0 0 0.5 1.110805 1.110805
1.110805: the old range scaled to 0..1, the extension appended. Surfcore's core gives the same CVs (1e-5 mm); its knots
are 0 0.450124 1 (the same ratio; the whole range normalised). Smoke test.

## Curves, Alias 2027.1 (2026-12-08): four spans, Linear

c1 of CLOSE_2027.md (cubic, 7 CVs, knots 0 1 2 3 4), picked near its end, 20 typed.
- Extrapolate: still 4 spans, real knots 0 0 0 0.25 0.5 0.75 1.036828 (x3) (the old range scaled to 0..1, the last
  span carried on to 4.147312 in the old parameter), CVs P0..P3 unchanged, then (47.544806, 81.473116, -5.245519)
  (-7.456002, 56.83676, 0.781768) (-13.381545, 0.305603, -0.177407). Surfcore's extend_curve: the same CVs to
  0.00018 mm (20 mm of arc), knots 0 0.24112 0.48224 0.72336 1 (the same ratios; the whole range normalised).
- Linear: the knots kept (0 1 2 3 4, not scaled), a full knot at 4 and one more cubic span to 6, CVs at thirds of 20 mm
  along the end tangent: (-11.616904, 13.532383, 0) (-13.233808, 7.064767, 0) (-14.850713, 0.59715, 0). With 30 mm
  the span runs to 7 and ends at (-17.276069, -9.104275, 0): the new span's parameter length is the length in
  centimetres (Alias' internal unit).

Surfcore v0.199.0: Linear with Merge builds that span (before: a separate line joined on); smoke tests for both.
- Merge off (Extrapolate, 20 mm): the curve unchanged; a new curve "curve#2", cubic, one span, knots 0 .. 1, CVs
  (-10, 20, 0) (-11.473116, 14.107534, 0) (-12.620722, 7.564047, -0.054252) (-13.381545, 0.305603, -0.177407) (the
  extrapolated piece). Surfcore v0.200.0: the same CVs (0.00018 mm), knots now 0 .. 1 (before: the piece's part of
  the extended range); Surfcore names it "<curve> extension".
- Measurement Percentage, 10 (Extrapolate): the prompt line shows "Extend percentage: 10.0000 (8.1671 mm)": the
  percentage of the end span's arc length (the last span is 81.6714 mm; the whole curve 267.32), the curve then 275.488
  mm long, last CVs (48.942309, 80.634614, -5.105769) (-3.189853, 58.690498, 0.325698) (-11.717714, 12.017054,
  -0.031377), knots 0 0.25 0.5 0.75 1.015865. Surfcore v0.200.0: Percentage of the end span (before: of the whole
  curve); Alias' CVs (smoke test).

Not measured: Linear at the curve's start (Surfcore puts the span before the first knot, knots kept), rational
curves, Along Edge, Linear with Merge off.

## Alias 2027.1, 2026-12-26: rational inputs, Merge off, Along Edge, Chain Select, percentages

Units mm, read over the API to 5e-6 mm. Built in `surfedit.py` / `curveedit.py`; check "Extend and Attach, Alias 2027.1" (`t_extend_attach_2027`).

- Rational, Extrapolate 20 mm: a quarter cylinder of r 50 gets the CVs (50, y, 0), (50, y, 72.65409, w .624264), (-17.86061, y, 46.70116,
  w 1.212548); an arc curve of r 50 (50, 75.42488, w .615445), (-19.47092, 46.05305, w 1.240695). Surfcore was equal already.
- Rational, Linear: the new CVs keep the end's weight (1.212548; the curve 1.240695), u knots 0 0 1 1 1.2828427 (second case 1.267344). Before:
  1.2, 1.137638 and weight 1.
- Linear at a curve's start (c4 of CLOSE_2027.md, 20 mm): knots 0 0 0 2 2 2 3 4 5 6 6 6 (before -2 .. 4, the same CVs). Linear at a surface's V
  start (surface A): v knots -0.2191986 (x3), 0 (x3), 1 (x3); end row y -19.53409, z -3.25568 / -1.20909 / -2.55795 / -3.90682.
- Merge off, Linear: a curve of degree 1, knots 0 2, (-10, 20, 0) to (-14.85071, .59715, 0); a surface of degree 1 across, 0 .. 0.22173 at the U
  end, -0.2191986 .. 0 at the V start (before: degree 3). Merge off, Extrapolate: U end 1 .. 1.2214247 (end row x 109.92822), V start
  -1.2185527 .. -1, a two-span U end 1 .. 1.1108046 (x 142.31805).
- Percentage on surfaces is of the whole length along the middle isoparm (A 90.2435, M 120.3844), before only of the end span.
- Along Edge, 20 mm: both side edges are extended by exactly 20 mm of arc; every CV row between moves with its two ends and keeps its CVs' offsets from
  the line between them; the knots stay; Merge is on and greyed. Exact for plates with straight rows. Alias also turns each inner row about its
  chord by up to 1.6 degrees (rule not found): 0.04 mm on two plates of 90 mm, 0.08 mm on a third; inner CVs of the two-span plate within 0.05 mm.
- Chain Select: tangent edges to both sides; a kinked neighbour is left. Extrapolate: the picked plate's parameter step for the whole chain
  (ends x 109.89835, 109.89835, 103.26557). Linear: every plate for itself (109.92533 / 109.88024 / 109.87972; joints open up to 0.005 mm).
  Along Edge: every side edge +20 mm.
- Trimmed surfaces are refused (possible after Untrim). Surfcore extends them and keeps the face; left as it is.

Closed surfaces were not measured: Linear with Merge off across the seam of a closed surface is refused in Surfcore, as before.

## Along Edge's rule and closed surfaces (Alias 2027.1, 2026-12-27, extend_attach_b_2027.json)

Units mm, 20 mm at one edge, defaults otherwise. Smoke test "Extend and Attach on edges and tubes, Alias 2027.1".

- Along Edge, the CV rows between the side edges: the two ends of a row are moved ONE AFTER THE OTHER. First its start's move, spread over the
  row so that it falls to nothing at its end, by the lengths along the row's CV polygon; then its end's move the same way, along the polygon as
  it is after the first step. Always the start (parameter 0) first, at any of the four edges, also with uneven spans across or along.
  13 open plates: within 0.00002 mm. Before (places by the mean knots, offsets from the chord kept): up to 0.08 mm on the plates of
  2026-12-26, the "turning about the chord by up to 1.6 degrees" seen there was this.
- A tube (periodic along the edge): the rows are opened at the seam, moved as above and closed again; the first CVs follow from the end of the
  opened row. Within 0.00001 mm. Before: refused. A tube with a seam (clamped knots, first row = last row): as an open surface.
- Linear on a periodic edge: one step for all rows, 20 divided by the mean speed of the CVs of the row OPENED at its seam, the knot span by the seam's
  own speed. Before: mean over the periodic CVs (0.017 mm off, knot 0.26606 for 0.26630).
- Linear with Merge off at the seam of a clamped tube: the strip of degree 1 as at an open edge. Before: refused. Across a truly periodic
  direction there is no edge to pick.
- Alias gives up ("Extend Failed.") on a plate with strong weights (0.7 to 1.4) with Along Edge 20 mm; Surfcore refuses the same plate.
  Along Edge with weights that work was not compared.
