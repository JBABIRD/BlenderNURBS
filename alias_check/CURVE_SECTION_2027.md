# Curve Section and Sort Sections: recorded in Alias 2027.0.1 (2026-11-11)

Units mm, Top view (orthographic).

## Curve Section options (the option window, not the raw prefs)

- Sectioning Mode: Trim (default) / Segment / Slice.
- Slice Creation Mode (only with Slice): Create Curve (default) / Insert Edit Points / Insert Points.
- Sectioning Criterion: Geometry (default) / Parameter / Distance.
(tool_option_defaults.json has mo_crvSection_mode 1, criterion 0, slice_type 0; the window shows Trim
selected, so the window is taken as the truth.)

## Slice > Create Curve

Section line: curve#4, degree 1, (150,-100,0)-(150,450,0). Curves to slice, picked in this order where
they cross the line: curve#5 (CVs (0,380) (200,420) (400,380) (500,400)), curve#3 and curve#2 (from
the Stretch test). Go, then the line. Result: "crvSection", degree 3, 2 spans (5 CVs) through the three
crossing points (all on the line). Positions along the line, read off the screen (pixels, top down):
crossings 401.2, 683.8, 1208.2; CVs 401.2, 478, 622.6, 1015.6, 1208.2.

Fits (same three points): uniform parameters with zero second derivative at both ends gives CVs
475.3, 623.3, 1013.3 (within the reading error, about 3 px); chord parameters give 495.4, 764.4,
1033.4; centripetal 488.2, 693.6, 1020.0. Surfcore uses the uniform, natural-end interpolation
(curveedit.natural_interp). Not recorded with points that are not on a line.

Trim, Segment, Insert Edit Points / Points, Parameter and Distance were not run in Alias; Surfcore
follows the help: Trim keeps the part where each curve was picked (Surfcore records the pick point;
without one it keeps the longest piece), Segment splits, orthographic views section where the curves
cross as seen in the view, perspective views need real 3D intersections.

## Sort Sections

Two ordinary curves picked (curve#5 in the XY plane, the line curve#4): the tool ran without a
message and no layers appeared. The help says it sorts section lines into X_sections, Y_sections,
Z_sections, Other_sections; it probably needs section data from Alias' section tools. Surfcore sorts
any picked curve by the coordinate that is constant over its CVs (Other when none or two are).
