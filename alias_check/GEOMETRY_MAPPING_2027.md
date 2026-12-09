# Geometry Mapping (Alias 2027.1, 2026-12-09)

Palette Surface Edit > Create CurvesOnSurface > Geometry Mapping (Alias id GeometryMapping; no option keys in
tool_option_defaults.json).

## Option box "Geometry Mapping Options"
Surface U: X (default) / Y / Z; Surface V: X / Y (default) / Z; Mapping Type: Parameter Base (default) / Arc Length
Base; Map Min Axis U 0, V 0; Map Max Axis U 10, V 10 (mm); Create History (on). Buttons Reset, Cancel, Go.

## Use
The surface must be picked before the tool starts (with nothing picked, or with only the API's pick, the prompt says
"No surface(s) selected for geometric mapping."; picks made with Pick > Object work). Then "Select mapping curves.":
each curve clicked is mapped at once, as a curve on surface on the picked surface; with history it follows the curve.
A curve outside the map range (CVs at x 15 .. 19 mm) gave nothing.

## Results (read over the API)
Surface `gm_srf`: bicubic, 1 x 1 span, CV x 0 / 1 / 4 / 10, y 0 / 2 / 4 / 6 mm, z 1 mm at the four inner CVs.
Curve `gm_crv`: degree 3, 3 spans, CVs (2,1) (4,1) (6,2) (6,4) (4,5) (2,5) mm.
- Parameter Base: a curve on surface of the curve's degree and knots (0 1 2 3), CVs (u, v) = (x / 10, y / 10):
  (0.2, 0.1) (0.4, 0.1) (0.6, 0.2) (0.6, 0.4) (0.4, 0.5) (0.2, 0.5).
- On a 2-span surface (U knots 0 1 2, CV x 0 / 1 / 4 / 7 / 10): (0.4, 0.1) (0.8, 0.1) (1.2, 0.2) ...: the map range
  goes onto the whole parameter range.
- Arc Length Base: (0.370493, 0.097279) (0.583037, 0.097062) (0.745336, 0.197513) (0.744394, 0.4)
  (0.579476, 0.5) (0.362962, 0.5). Each CV sits at about x / 10 of the U isoparm's arc length (at its v) and y / 10
  of the V isoparm's (at its u); solved exactly that gives u about 0.0006 larger and one v 0.0013 smaller than
  Alias (not explained by a coarse arc-length table, by lengths in XY, or by other isoparms).

The options were set back (Parameter Base), the test objects deleted. The palette flyout's default was set back to
Project. Project's option window had been left at Create Curves / Vector Z by the 2026-12-08 session; set back to
Curves On Surfaces / View.

Surfcore v0.227.0 maps so (smoke tests with these results). Not built: Create History (Surfcore's mapped curves do
not follow the input curve).
