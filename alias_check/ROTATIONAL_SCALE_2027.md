# Rotational Scale: recorded in Alias 2027.1 (2026-12-13)

Units mm. Transform palette > Rotational Scale (pref mo_rot_scale_input 1). Prompts: "Position the initial pivot
location for rotational scale.", "Position the second point to determine base axis for rotational scale.", then
"Current scale: 1.0000  Adjust scale factor OR move a pivot point (ABS): [left - rotate] [shift - select
geometry]" (a typed number sets the scale). In a perspective window Alias refuses: "Rotational scale must be
performed in an orthographic window." Run in a Top window, points typed in the prompt line: pivot (1600, -420, 0),
second point (1600, -390, 0), scale 2.

Curve rs_c: cubic, knots 0 1 2 3, CVs (1600 + 30 cos a, -420 + 30 sin a, 0.2 k), a = 60 + 12 k degrees ->
(1625.98076, -405, 0) (1618.54085, -394.79871, 0.2) (1606.04005, -389.95097, 0.4) (1593.95995, -389.95097, 0.6)
(1581.45915, -394.79871, 0.8) (1574.01924, -405, 1). Ends exactly at 30 / 150 degrees, radius 30; the inner CVs at
radius 31.287 / 30.650 (not 30): Alias does not move the CVs one by one (that is 1.3 mm off). A least-squares fit of
the curve's moved points on its own knots, ends kept, gives Alias' CVs within 0.012 mm (dense samples; tangent-
constrained or parameter-corrected fits 0.5-0.7 mm, Greville interpolation 0.086).

Surface rs_s: bicubic, CVs (1600 + r cos a, -420 + r sin a, j), a = 60 + 20 i, r = 40 + 10 j ->
    (1634.64102, -400, 0) (1643.29559, -395.1037, 1) (1651.94773, -390.25069, 2) (1660.62178, -385, 3)
    (1619.11259, -375.99471, 0) (1623.88464, -364.93336, 1) (1628.65037, -353.8497, 2) (1633.44885, -342.98943, 3)
    (1580.88741, -375.99471, 0) (1576.11536, -364.93336, 1) (1571.34963, -353.8497, 2) (1566.55115, -342.98943, 3)
    (1565.35898, -400, 0) (1556.70441, -395.1037, 1) (1548.05227, -390.25069, 2) (1539.37822, -385, 3)
The corners exact; CVs one by one are 14.7 mm off; the moved sample grid fitted along U then V with the edges'
ends kept (or V then U, or edges first) 0.25 mm. Alias' radial edges (straight, exactly representable) have their
inner CVs 0.10 / 0.25 mm off the ray, so Alias' fit is not exact there; rule not found.

Surfcore v0.307.0 (surfedit.refit_curve_transformed / refit_surface_transformed, 20 samples per span): curve within
0.012 mm, surface within 0.25 mm of Alias' (smoke test). Rational curves and surfaces still move their CVs one by
one (not compared). Not built: the pivot and second point picked in the view, the scale dragged with the mouse.

## The curve rule found (2026-12-15)
Fitted against the recorded result: 4 points per span at the middles of its quarters (t = span start + (j + 1/2)
/ 4 of the span, j = 0..3), transformed, least squares on the curve's own knots with the end CVs on the transformed
ends: Alias' CVs within 6e-6 mm (the 5 decimals recorded). Other counts / spacings: 5 mid 0.0078, 6 mid 0.0108,
20 per span with the span ends (Surfcore v0.307) 0.012, Gauss points or ends included worse.
The surface: not found. Tensor least squares over a grid (2..12 points each way, middles / ends included / Gauss,
corners fixed or not, edges fitted first with the curve rule), and fits along U then V (or V then U): best 0.058
mm. Alias' radial edges (straight after the transform) have their inner CVs off the ray only in world y (-0.1037 /
-0.2507 mm at radius 50 / 60, mirrored on the other edge), so its surface fit couples the edges with the inside.

## The interactive start (Surfcore v0.410.0, 2026-12-15)
Built after the prompts above: pivot, second point (click with snapping or type x y z), then the scale dragged
(200 px per 1.0; since v0.413.0 Alias' rate, below) or typed, live; Enter ends, Esc restores; refused in perspective with
Alias' message. Not built: moving a pivot point during the scale step ("move a pivot point (ABS)").

## The drag rate (2026-12-16, Alias 2027.1, Top view, 2560 px wide screen)
Left-button drags in the scale step, read from the prompt ("Current scale: ..."), one after another:
100 px right 1.0391, 100 px up 1.0781, 100 px down 1.0391, 100 px left 1.0000, 200 px right 1.0781, 60 right + 40 up
1.1172; after zooming in 100 px right 1.1562, 60 right + 100 up 1.2188. So the scale changes by (right + up) / 2560
whatever the zoom, each drag going on from the value before (2560 may be the screen width; only one screen tried).
Typing 1 sets it back to 1.0000. Surfcore v0.413.0 uses the same rate (smoke test).

## The surface rule found (2026-12-16, built in v0.422.0)
Measured in addition (data: rotational_scale_2027.json, CVs relative to the pivot; pivot (3000, 42000, 0), second point
30 mm along Y, scale 2): sector plates with the CVs (r cos a, r sin a, j), one row of radii at a time, u / v swapped,
2 x 1 and 2 x 2 spans, degree 5 x 3 and 3 x 1, and curves of degree 2, 3 and 5 at r 50.
- Curve: degree + 1 points per span at the middles of equal parts (4 for a cubic as found before; 3 for degree 2, 6
  for degree 5), least squares with the end CVs on the transformed ends.
- Surface: one least-squares fit of all CVs together, only the four corners held: (degree U + 1) x (degree V + 1)
  points per span at the middles of equal parts, plus on each of the four edges 2 x degree points per span at the
  middles of equal parts, all with weight 1. This is why the straight radial edges came out bent: edges and inside are
  one fit.
Surfcore gives Alias' CVs within 6e-8 mm on all of them (before: up to 0.25 mm), and the first recorded plate within the
5 decimals recorded (smoke tests "Rotational scale Alias", "Rotational scale fit").
Still moving their CVs one by one: rational curves and surfaces (not compared).
