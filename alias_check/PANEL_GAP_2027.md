# Panel Gap: observed in Alias 2027.0.1 (2026-11-11)

Palette: Surfaces > Rolled Edge > Panel Gap. Tool clip: "Panel Gap uses the same techniques as the
Fillet-Flange tool to create surfaces either side of a specified gap. Input surfaces and surface curves
must be tangent continuous. A gap can be created to split one set of surfaces, or to create a gap
between two separate sets of surfaces."

Prompts: "Select primary surface curves, then click \"Accept\"" -> "Modify parameters, or select adjacent
surfaces, then click Build." Clicking a plain surface (to get an isoparm) picks nothing: the tool needs
curves on surface. Made here with Line (typed points (1600,-1520,5) and (1600,-1280,5)) and Project
(Surface Edit > Project: pick the plate, Go, pick the line, Go; default vector (0,0,-1)): "Curve on
Surface". A blue arrow at the curve points to -x (n x t for the plate's normal +z and the curve's
direction +y).

Test: `70_panel_gap_plate.igs` (flat 200 x 200 mm bicubic plate, here at x 1500..1700, y -1500..-1300),
curve on surface along x = 1600, Panel Gap with the defaults, Build: `panelgap`, 4 surfaces, degree 5,
spans 1 x 1; bounding box of all four (relative to the plate) (87.5641, 0, 0) .. (107.4359, 200, 17.4359).
So: Center Gap off puts one wall ON the curve (x = 100; its fillet contact at 100 + 7.4359) and the
other wall 5 mm to the arrow's side (x = 95; contact at 95 - 7.4359 = 87.5641); the flanges go along
the surface normal (+z) to 7.4359 + 10 = 17.4359.

Surfcore before v0.70.0: centred gap (walls at 97.5 / 102.5), flanges against the normal (z down to
-17.4359). v0.70.0 follows Alias: Center Gap (off), Gap Flip, flanges along the normal; the box is
identical to Alias' (smoke test "Panel Gap on a flat plate as Alias").
