# Combine Curves: recorded in Alias 2027.0.1 (2026-11-10)

Units mm. Plan curve (Top, XY): CV curve degree 3, 1 span, CVs (0,3000,0) (100,3060,0)
(200,2940,0) (300,3000,0). Elevation curve (XZ plane at y = 3300): CV curve degree 3, 1 span,
CVs (0,3300,0) (80,3300,90) (250,3300,40) (300,3300,0).

Alias: Curve Edit > Create > Combine Curves (options: Automatic Direction on, Create History on;
prompts "Select the first profile curve", "Select the second profile curve"), picked the plan
curve, then the elevation curve. Result `combine` (in `combine_group`): degree 3, 11 spans,
CV box (0, 2982.0444, 0) .. (300, 3018.5159, 51.0349).

Exact combined curve (x shared, y from the plan, z from the elevation): y 2982.6795 .. 3017.3205,
z max 50.4378. So Alias fits the exact curve within its construction tolerance (0.01 mm).

Surfcore 0.20.0 (exact points sampled along the first curve, least-squares degree 3 fits with
uniform knots and chord-length parameters, spans 1, 2, ... until within 0.01 mm): degree 3,
11 spans (deviation 0.0092 mm; 10 spans give 0.012), CV box (0, 2982.2076, 0) ..
(300, 3017.7598, 50.9201). Same degree and spans; the CVs differ by up to 0.76 mm (Alias'
own fitting rule is unknown; uniform knots on the first curve's parameter or on x give 0.53 mm).
Both curves lie within 0.01 mm of the exact curve.

Not recorded: Automatic Direction off, curves of different extent along the shared axis.
