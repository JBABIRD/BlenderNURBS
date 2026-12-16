<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Object Edit > Insert for curves, Alias 2027.1 (2026-12-08)

Option box: Type Span (default) / Curve On Surface. Prompt "Select a curve or a surface isoparm", then "Use mouse
or enter curve parameter (REL / ABS)" with a Parameter field and a Go button; a click puts the locator there, typed
values add to it in REL and set it in ABS.

Test: cubic (0,0,0) (30,25,5) (70,-15,0) (110,30,-5) (140,0,0), knots 0 0 0 1 2 2 2 (mm, built over the API). ABS 0.5,
Go -> knots 0 0 0 0.5 1 2 2 2, CVs (0,0,0) (15,12.5,2.5) (40,15,3.75) (80,-3.75,-1.25) (110,30,-5) (140,0,0): plain
knot insertion (Boehm) at the curve's own parameter; the other knots and the parameter range stay.

Surfcore v0.190.0: Insert keeps the knots and range (before: the curve was renormalised to 0..1, same CVs). The
"At" option is still a fraction of the range (Alias: the curve parameter). Smoke test "Curve close Alias".

## Surfaces (2026-12-08)

Bicubic surface, u knots 0 0 0 1 3 3 3 (2 spans), v 0 0 0 1 1 1, CVs (30 i, 30 j, z[i][j]) with z = [0 5 8 3]
[4 12 10 6] [2 9 14 8] [0 6 10 5] [1 4 7 2] (mm). Insert, a click on the u = 0 edge picks the U direction ("Use mouse
or enter surface parameter (U)"; a click on the v = 0 edge gave V), typed 2 (ABS), Go -> u knots 0 0 0 1 2 3 3 3,
CV columns at x = 0, 30, 50, 80, 105, 120 (z on the v = 0 row 0, 4, 2.66667, 0.66667, 0.5, 1): plain knot insertion at
the surface's own parameter, knots kept, as for curves. Surfcore v0.192.0 does the same (before: renormalised to 0..1).

## Closed (periodic) curve (2026-12-08)

c1 of CLOSE_2027.md built periodic over the API (7 CVs, knots 0..7, real -2 .. 9). Insert, a click on the curve:
"Curve is closed. Parameter: 1.49"; typed 2.5 (ABS), Go: still periodic (form 2), 8 spans and 8 CVs, real knots
-2 -1 0 1 2 2.5 3 4 5 6 7 8 9, CVs (0,0,0) (40,-20,0) (90,0,5) (98.333333, 41.666667, 0.833333) (75, 65, -2.5)
(41.666667, 76.666667, -4.166667) (0,60,0) (-10,20,0): plain knot insertion, the curve stays closed.

Surfcore before v0.201.0 inserted into its unrolled periodic form without touching the wrapped CVs: right away from
the seam (2.5 gives Alias' CVs), but near the seam (u = 0.3) the wrapped CVs no longer matched the first ones (the
curve was no longer closed there). v0.201.0: curveedit.insert_knot_periodic (the curve unrolled over three periods,
the knot in each, one period taken) for curves and for surfaces closed in that direction; smoke tests (Alias' CVs at
2.5; at 0.3 the shape kept and the wrap CVs equal).


## Type Curve On Surface (2026-12-13)

The surface above (moved to x 10 .. 130, y -410 .. -320), Insert option Type Curve On Surface, a click on the
u = 0 edge, U 2 typed (ABS), Go: "Insertion complete"; the surface unchanged (u knots 0 0 0 1 3 3 3, 5 x 4 CVs), one
curve on surface: degree 1, 1 span, knots 0 1, control points (u 2, v 0) (u 2, v 1), not in a trim. The option was
set back to Span and the surface deleted.

## Trimmed surface with a curve on surface (Alias 2027.1, 2026-12-16)

The plate of object_edit_2027.json with a trimmed hole, a free curve on surface and construction history; Insert at
v 0.0137222: no question, plain knot insertion (5 x 5 CVs, v knots 0 0.0137222 2), the surface stays trimmed, both curves
on surface keep their (u, v) CVs, the history stays. Surfcore does the same (smoke test in "Detach curves on surface").
