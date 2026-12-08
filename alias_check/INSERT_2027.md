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
