<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Object Edit > Close for curves, Alias 2027.1 (2026-12-08)

Option box: one option, Preserve Shape (off; pref `mo_close_save_shape` 0). The tool waits for picks: "Select
(open) object to close, or closed object to open"; each click closes an open curve or opens a closed one. Curves
built over the API (cubic, CVs in mm, moved into the Persp view; the numbers below are moved back), read over the
API after each click.

Test curve c1: CVs (0,0,0) (40,-20,0) (90,0,5) (100,50,0) (50,80,-5) (0,60,0) (-10,20,0), knots 0 0 0 1 2 3 4 4 4
(4 spans).

## Preserve Shape off (default)

The same 7 CVs, unchanged, become a periodic curve (form Periodic) on uniform knots: real knot vector -2 .. 9 in
steps of 1, 7 spans. The shape changes (the ends no longer reach the end CVs). Clicking the closed curve again opens
it: the same 7 CVs on clamped uniform knots 0 0 0 1 2 3 4 4 4, i.e. the original.

## Preserve Shape on

Periodic, 7 CVs, the original's knots plus three closing spans of length h:

| curve | knot step | gap (end to start) | h | CVs after |
|---|---|---|---|---|
| c1 | 1 | 22.36 | 0.05 | (-6.075, 3.15, 0.0125) (38.75, -20.5, -0.125) P2 P3 P4 (-1.25, 59.5, 0.125) (-11.425, 13.85, -0.0125) |
| c3: c1 with the last CV (-30, 40, 0), knots 0 2 4 6 8 | 2 | 50 | 0.25 | (-15.46875, 8.4375, 0.078125) (36.875, -21.25, -0.3125) P2 P3 P4 (-3.125, 58.75, 0.3125) (-41.40625, 32.1875, -0.078125) |
| c4: c1 with the last CV (-33.81, 45.08, 0) | 1 | 56.35 | 0.15625 | (-19.482422, 10.839844, 0.12207) (36.09375, -21.5625, -0.390625) P2 P3 P4 (-3.90625, 58.4375, 0.390625) (-50.088613, 37.846016, -0.12207) |

Rule (exact for a given h, 1e-12 mm): periodic knots = the original's breakpoints, then T + h, T + 2h (period
T + 3h); every CV is the blossom of the original's end piece (first or last span) at its knot triple, so the curve
on the old range is the original exactly (1e-13) and the closing piece is the C2 continuation.

h: not found. The values are binary fractions of the span (5/32, 1/8) or 0.05 (the floor? pref `mo_close_fudge`
50), which suggests a bisection. gap / (3 x start speed) = 0.0556 / 0.2485 / 0.140 lies inside each bracket;
Surfcore v0.189.0 uses it (at least 5 % of a mean span): closing CVs 0.70 / 0.10 / 2.09 mm off Alias. Also tried:
end speed, mean speed, the closing piece's arc length, peak curvature (Alias' h is a little below the h with the
lowest peak curvature), speed matching.

Not measured: degrees other than 3 (Surfcore adds `degree` closing spans), rational curves, Close on surfaces.

## Surfaces (2026-12-08): the curve rule on every CV row

Surface: c1's CVs along u, each moved up by z = 0, 8, 22, 30 along v (7 x 4 CVs, u knots 0 0 0 1 2 3 4 4 4, v one
span). A click on a drawn edge closes the direction across that edge (a click on the v = 0 edge closed V, on the
u = 0 edge U).
- Preserve Shape off (default): U periodic, the same CVs, uniform knots -2 .. 9 (7 spans): Close for curves on every row.
- Preserve Shape on (it had been left on from the curve test): U periodic with c1's closing CVs on every row (h = 0.05,
  first CV (-6.075, 3.15, 0.0125) + z), i.e. the curve rule with one h for all rows; V (a straight one-span direction,
  z 0 10 20 30 on that run) became periodic on knots -2 .. 6 with z -30 0 30 60: the same blossom rule with h = 1.
Surfcore v0.192.0: `surfcore.surface_close` (Direction U / V, Preserve Shape) does this on every row (the common h of
Preserve Shape: the mean of the rows' curve rule); a periodic surface is opened again. Not compared: h on surfaces
other than these, rational surfaces.

## Uneven knots, trimmed surfaces, curves on surface (Alias 2027.1, 2026-12-16; corrects "uniform knots" above)

Preserve Shape off does not make the knots uniform: it keeps them and adds `degree` closing spans. (c1 above had even
knots, so that could not be seen.) The CVs stay.

| degree | breaks before | spans added |
|---|---|---|
| 3 | 0 1 3 7 | 4 1 1 |
| 3 | 0 3 4 9 11 | 2 2 3 |
| 3 | 0 1 1.5 2 8 10 | 2 1 1 |
| 5 | 0 1 4 6 | 2 1 1 1 1 |
| 2 | 0 1 4 6 | 1 1 |
| 3 (surface, u) | 0 1 3 | 2 1 1 |

Rule: the first added span is as long as the last span, the last one as the first span, those between as the shorter of
the two. Degree 2, one case only: both the shorter. Degree 1 and 4 were not measured.

- A surface with curves on surface (not trimmed) and history: the question about the history, then "Invalid object. Select
  another object to close or open."; the surface stays open (its history is gone).
- A trimmed surface can't be picked: clicks on its edges do nothing.

Surfcore v0.423.0: these knots (smoke test "Close uneven knots", exact). Trimmed surfaces and surfaces with curves on
surface are refused as in Alias (v0.399.0 closed them and mapped the trim); the history ends when a surface is closed.
Opening a closed curve takes the closing spans off again; on uneven knots that was not compared.

## Preserve Shape: 30 more closing spans (2026-12-16 evening, close_preserve_2027.json; rule still not found)

One-span cubics, knots 0..1, closed by a click each. h as a part of the span; the size of the curve does not matter (the same
shapes 30 mm and 6 mm long gave the same h), a span of 2 gives twice the h.

| shape | h |
|---|---|
| U, leg 1, gap 0.01 .. 0.45 | 1/4 |
| U, gap 0.5 .. 2.5 | 3/16 |
| U, gap 3, 4 / 6 / 20 | 11/64 / 9/64 / 5/64 |
| gap 1, end leg 0.1 / 0.333 / 0.667 / 1 / 1.5 | 5/64 / 1/4 / 3/16 / 3/16 / 1/4 |
| gap 1, end leg turned by -90 / -60 / -30 / 60, 120, 180 degrees | 0.05 / 3/32 / 1/8 / 0.05 |
| straight lines (3, also uneven CVs) | 1 |

So: a halving search from one span (1/2, 1/4, 1/8, 3/16 ...) that stops early, never below 0.05 of the span. What it tests was
not found: lengths, speeds, curvatures, accelerations, bending and jerk energies, hull and edit-point distances of the closing
piece against those of the curve, as a limit or as a minimum, miss at least 24 of 119 tries (limit) or 13 of 91 (slope).
Surfcore v0.425.0 keeps gap / (degree x start speed) and takes over what holds in all results: a whole span for a straight
curve, else 0.05 to 0.25 of a span (before: up to 2.2 spans on a long U).
