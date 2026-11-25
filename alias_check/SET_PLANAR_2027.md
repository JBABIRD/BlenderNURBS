# Set Planar: recorded in Alias 2027.0.1 (2026-11-11)

Top view. Keypoint circle, centre (1180,-380,0), radius 50 (degree 6, 1 span). Surfaces > Set Planar, pick the
circle ("Select/Drag-select additional curves. If done, press GO button."), Go: "Created trimmed surface."
Result "trim_surface": degree 1 x 1, 1 x 1 spans (4 CVs), trimmed by the circle. Its corners on screen lie on the
circle's bounding square (x 1651..2004, y 294..647 px for the circle's 1651..2004 / 294..647): no margin.

Surfcore v0.30.1: Set Planar builds the same degree 1 x 1 plane on the curves' bounding rectangle in the best-fit
plane (axes: the plane's projection of X, or Y for planes facing X) and trims it with the curves. Not compared: the
plane's axes for curves not in a principal plane, several curves (holes), history.
