<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Object Edit > Attach > Detach for curves, Alias 2027.1 (2026-12-08)

Option box: Keep Originals (off). Prompt after picking the curve: "Move selected locator. Use shift key to add a new
locator. Right click to remove locator. Click GO to detach."

Test: the curve of INSERT_2027.md after its insert (knots 0 0 0 0.5 1 2 2 2, 3 spans, range 0..2), clicked near
u = 1.5, Go. Result (split at u = 1.512926):
- `ins_crv#2` (the start piece): knots 0 0 0 0.75 1.5 2.269389 2.269389 2.269389, CVs (0,0,0) (15,12.5,2.5)
  (40,15,3.75) (70.258516, 0.816321, -0.032315) (90.517032, 13.123038, -2.564629) (102.12502, 14.993292, -2.83484);
- `ins_crv` (the original name, the end piece): knots 0 0 0 0.730611 0.730611 0.730611, CVs (102.12502, 14.993292,
  -2.83484) (113.147961, 16.769285, -3.091432) (125.387774, 14.612226, -2.435371) (140,0,0).

Both pieces are the curve exactly (7.7e-7 mm). Their knots are the original's scaled from the range 2 to 3 (the
span count) and each piece starts at 0 (confirmed by a second case below).

Surfcore v0.190.0: Break / Detach gives these knots (before: each piece kept its part of 0..1). The names differ:
Surfcore keeps the original name on the start piece and names the end piece "... part"; Alias keeps it on the end
piece and calls the start piece "#2".

## Second case (2026-12-08): range 7, 2 spans

Cubic (0,0,0) (30,25,5) (70,-15,0) (110,30,-5) (140,0,0), knots 0 0 0 3 7 7 7, clicked near u = 5, Go:
`det_crv#2` knots 0 0 0 0.857143 1.440155 (x3), `det_crv` (end piece, original name) knots 0 0 0 0.559845 (x3);
total 2.0 = the span count, the inner knot 3 -> 0.857143 = 3 x 2 / 7. The rule holds.

## Surfaces (2026-12-08): no scaling

The surface of INSERT_2027.md (u knots 0 1 3), Detach: "Select detach location", a click on the u = 0 edge, then a
click on the v = 0 edge moves the locator (an isoparm, no typed parameter), Go. Split at u = 1.369567:
- `det_srf` (the start piece keeps the name): u knots 0 0 0 1 1.369567 (x3), v = 0 row (0,0,0) (30,0,4)
  (43.69567,0,3.08696) (57.39134,0,2.17391) (61.1501,0,1.94225);
- `det_srf#2`: u knots 0 0 0 1.630433 (x3), row (61.1501,0,1.94225) (77.73279,0,0.92025) (95.5435,0,0.18478) (120,0,1).
Unlike curves, the pieces keep the original's knot spacing (1.369567 + 1.630433 = 3, the original range, not the
span count), the second shifted to 0; and here the start piece keeps the name. Surfcore v0.192.0 does the same.

## Closed (periodic) curve (2026-12-08)

c1 of CLOSE_2027.md built periodic over the API (7 CVs, 7 spans, knots 0..7; real knot vector -2 .. 9), Detach, a
click on the curve, Go: no second piece; the curve (name kept) becomes an open (form 0) cubic of 8 spans that starts
and ends at the click point, u = 1.48994: real knots 1.48994 (x3) 2 3 4 5 6 7 8 8.48994 (x3) (the original's values,
not shifted to 0 or scaled), CVs (92.83869, 24.76847, 2.329137) (94.199188, 32.197862, 1.7002) (91.834333, 54.8994,
-0.816567) (50,80,-5) (0,60,0) (-10,20,0) (0,0,0) (40,-20,0) (81.499, -3.4004, 4.1499) (91.531859, 17.632139,
2.933265) (92.83869, 24.76847, 2.329137): the periodic curve unchanged, cut open there.

Surfcore v0.198.0: Break / Detach on a periodic curve does this (curveedit.detach_periodic; Alias' CVs and knots to
1e-5 mm, smoke test).

## Closed (periodic) surface (2026-12-08)

c1's 7 CVs along U, periodic (created over the API with the full knot vector -3 .. 10 and the wrapped CVs; Alias
reports real knots -2 .. 9), 4 rows along V (z + 0, 8, 22, 30, one cubic span). Detach, a click on the seam isoparm
put the locator there, Go: one surface (name kept), open in U (form 0), 11 x 4 CVs, real u knots 0 0 0 0.002137
1.002137 .. 6.002137 7 7 7: opened at the locator (u = 6.997863), the shape unchanged, the knots shifted to start at 0
(as the surface pieces of an open Detach; closed curves keep their values instead). First row (4.946649, 0.042735, 0)
(4.96441, 0.02849, 0) (13.304843, -6.652422, 0) P1 .. P6 (-9.992877, 20.02849, 0) (-3.347563, 6.695172, 0)
(4.946649, 0.042735, 0); the top row the same + 30 in z.

Surfcore v0.202.0: Detach on a surface closed in that direction opens it (surfedit.surface_detach_periodic: Detach
for closed curves on every CV row, knots from 0); before, it split the unrolled form into two pieces. Alias' CVs
(smoke test; Surfcore's periodic parameter is one unit behind this API-built surface's, so the test uses 5.997863).

## Trimmed surfaces and curves on surface (Alias 2027.1, 2026-12-16; mouse, results over the API)

Plate: bicubic, 5 x 4 CVs 15 and 20 mm apart, u knots 0 1 3, v 0 2, heights 0 to 5 mm (object_edit_2027.json). Curves on surface projected onto it: a closed square (trimmed out as a hole), a curve f1 along u, a short
curve f2, a slanted cut (the right part trimmed away).

- A surface with construction history: Alias asks "An active item has construction history. If you continue, history will
  be removed. Do you wish to continue?". After Yes both pieces are without history.
- Every curve on surface, free or a trim edge, that crosses the isoparm is cut there. Each piece keeps its part exactly;
  on the second piece u is shifted by the detach parameter, the curve's knots keep their values. A curve on one side goes
  with that piece. Split at u 1.310234: f1 ends / starts at (1.310234, 1.748948), f2 goes to `#2`.
- Through the trimmed hole (u 1.629229): both pieces are trimmed. The hole's closed curve gives one open trim curve on the
  first piece (v 1.386473 to 0.613527) and two on the second (the hole's curve starts there; the parts are not joined).
- Where the isoparm crosses a slanted trim (u 0.811510): both pieces are trimmed, the cut at v 1.183958.
- Right of the hole (u 2.712670): the first piece keeps the whole hole.
- The locator can only be put where the edge is drawn, not on a trimmed-away part of it.

Surfcore v0.423.0: the curves on surface are cut and go with the pieces (before: they stayed with the first one), the
surface's construction history ends with a message instead of Alias' question. The trim parts were right since v0.399.0.
Smoke test "Detach curves on surface" (cut points within 2e-5 in u, v). Detach along v and Keep Originals: next section.

## Keep Originals, Detach along v, parameter ranges (Alias 2027.1, 2026-12-26; detach_keep_2027.json)

- Option box: only Keep Originals (off). On: the original stays as it is and both pieces are new surfaces (`x#2` the first, `x#3` the second), also for
  a trimmed one. The original keeps its curves on surface; each piece gets its own parts of them (a closed trim edge cut twice: two parts on the piece with
  its start, one on the other, as with the option off). On a curve: the original stays (as `x#2`; its name goes to the end piece) with two new pieces.
- Along v as along u: knots, CVs and trims follow the same rules (7 patches, degree 3, one to three spans, ranges 1 to 6).
- Parameter ranges of a surface's pieces: both start at 0 and keep the original's spacing, but a surface with ONE span of range 1 in the cut direction
  (whatever its degree 1 to 3 and where it starts) gives two pieces of range 1. One span of range 0.5, 1.0001, 2 or 3, and range 1 with two spans keep the
  spacing. The curves on surface are scaled along.
- Curves: the range is scaled to the span count first, so every one-span curve (range 1 or 2) gives two pieces of range 1.
- Not measured: Keep Originals with several locators and with construction history; how close to 1 the range must be (limit in Surfcore: 1e-9, put between
  1 and 1.0001).

Surfcore: this, for all new detaches (before: one-span pieces kept the spacing, the first piece its start; with Keep Originals the pieces had no curves on
surface; curves had no Keep Originals). Smoke test "Detach, Keep Originals, Alias 2027.1": 14 pieces within 0.001 mm and 1e-5 in the knots, 16 range cases.
The pieces' names differ from Alias'.
