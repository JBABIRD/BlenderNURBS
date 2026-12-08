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
