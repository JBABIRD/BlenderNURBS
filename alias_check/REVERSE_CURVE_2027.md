# Reverse Curve: recorded in Alias 2027.1 (2026-12-07; UI run, results read over the Alias MCP)

Curve Edit > Reverse Curve (no option box). Prompt: "LEFT: examine tangents. MIDDLE/REVERSE ACTIVE: reverse
active. RIGHT/REVERSE ALL: reverse all selected." Two buttons appear at the bottom right of the window: Reverse
Active, Reverse All. A right click in empty space of the Persp window did nothing; the Reverse All button reversed
the picked curve.

Test: `rev_a`, degree 3, real knots [0 0 0 1 2.5 4 4 4] (uneven), CVs (0,0) (20,10) (40,-5) (70,20) (90,0)
(110,15) mm. After Reverse All: the same object (name kept, no copy), degree 3, knots [0 0 0 1.5 3 4 4 4]
(t -> 4 - t, the domain kept), CVs in reverse order (110,15) ... (0,0).

Surfcore (curveedit.SURFCORE_OT_curve_reverse): the same result (CVs reversed, knots mirrored about the domain,
in place). It reverses the picked curves at once (no examine / Reverse Active step).

Test object deleted, Pick > Object active.
