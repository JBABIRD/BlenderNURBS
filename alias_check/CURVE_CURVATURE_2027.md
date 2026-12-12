# Curve Curvature (Locators) in Alias 2027.1

Recorded 2026-12-13. Test curves were made over the Alias MCP (exact rational arcs, cubic Beziers). The tool
was run from the palette (Locators > Curve Curvature) and the combs were measured in full-resolution screenshots
of the Top view: the white curve or known CVs gave the view scale, and the magenta outline gave the tooth length.

## Option window (defaults)
Plot Value: Curvature (also Radius, Unit Normal); Surface Relative off; Auto Scale on; Invert Comb (button);
Samples 20; Display: Comb+Outline (also Outline, Comb); Torsion off; Inflection Points off; Show Radius Limit off
(then Min. Radius Limit 0.3, Max. Radius Limit 10000 mm); Radius Min off, Max off; Enable Comb Cutoff off;
Modify Range on (Start 0, End 1), Auto Range off.

With curves picked, the tool makes one locator per curve at once. Then it prompts "Select curves for new locators
OR an existing curve curvature locator OR a sample point". The comb is fixed in model space and does not change
with zoom. It shows green teeth, a magenta outline (red when the locator is not active) and Start / End labels
with blue arrows.

## Samples
Samples = intervals over the whole curve, evenly spaced in the parameter (not per span, not by length).
- R 50 quarter arc: 21 teeth, 4.2 deg apart at the ends and 4.8 deg in the middle (a rational arc).
- 2-span cubic, Samples 3: teeth at t = 1/3 and 2/3.

## Auto Scale
Curvature tooth = curvature * S, on the convex side (away from the centre of curvature).
For a curve picked alone, S = 0.25 * D / kmax:
- D = the largest extent of the curve's CV bounding box;
- kmax = the curve's largest curvature (the true maximum, not the largest sample).

So the longest tooth is a quarter of D.

| curve (alone) | D mm | kmax 1/mm | predicted max tooth | measured |
|---|---|---|---|---|
| R 50 arc | 50 | 0.02 | 12.5 | 12.49 |
| R 25 arc | 25 | 0.04 | 6.25 | 6.27 |
| wave (80,0)(110,40)(150,-20)(180,20) | 100 | 0.0353 | 24.84 at t 0.15 | 24.81 |
| 2-span (0,-40)(30,-10)(60,-70)(90,-20)(120,-45) | 120 | 0.07818 | 30.0 at t 0.5 | 30.00 |
| CVs (60,300)(0,340)(220,340)(160,300) | 220 (curve box 121) | 0.15813 | S 347.8 | S 347.3-352.9 |

Curves picked together share one S: the smallest of their single-curve values.
A straight curve counts as S = 100 mm^2 (1 cm^2 in Alias' internal units), whatever its length.

| picked together | S predicted | measured |
|---|---|---|
| R 30 + R 15 arcs | min(225, 56.25) = 56.25 | R30 tooth 1.90 (57), R15 3.79 |
| R 20 arc + small wave (lone 113) | 100 | R20 tooth 4.99 |
| R 20 arc + 1 mm line | min(100, 100) | 4.99 |
| R 50 arc + wave + two 1 mm lines | 100 | arc 2.0, wave 3.45 |
| R 50 arc + 10 mm line | 100 | arc 2.00 |

## Radius and Unit Normal
- Radius: tooth = 100 mm^2 * radius / S, on the convex side.
  - Wave switched to Radius after it was made: 0.1405 * R, and 100/708 = 0.1412.
  - Lone R 25 arc: 16.00 mm, and 100 * 25 / 156.25 = 16.0.
  - At an inflection (infinite radius) the teeth run off the screen.
- Unit Normal: every tooth is S / 10 mm long (S in cm): 15.62 mm on the lone R 25 arc (156.25 / 10 = 15.625).

## Labels and marks
- Radius Min: a leader label "min R = 8.499" at the curve's smallest radius (the true one, not a sample).
- Max: "max R = 25.0" on an arc, or "max R = infinite" on a curve with an inflection, pointing at the inflection.
- Number format: 3 decimals with trailing zeros dropped, keeping one (25.0, 8.499).
- Inflection Points: a red arrow at the inflection.
- Show Radius Limit: teeth whose radius lies outside the limits are drawn magenta instead of green (R 25 arc with
  Min. Radius Limit 30).

Not examined: Surface Relative, Torsion, Enable Comb Cutoff, Auto Range, picking a sample point,
and Auto Scale off (the Control Panel's Comb Scale 1.0).
