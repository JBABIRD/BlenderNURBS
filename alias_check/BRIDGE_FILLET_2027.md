# Bridge Fillet: recorded in Alias 2027.0.1 (2026-11-11)

Palette: Surfaces > Multi-Surface Fillet > Bridge Fillet. Tool clip: "Builds a circular fillet between
three surfaces or sets of surfaces with tangent continuity to all three. The size of the fillet is
determined by the geometric relationship of the surfaces and is not user-definable."

Prompts: "Select Primary Surfaces, then click Accept" -> "Select Secondary Surface, then click Accept"
-> "Select Bridge Surface, then click Accept" -> "Modify parameters, then click Build." The primary and
secondary surfaces are the two sides (walls), the bridge surface the one in the middle (top). After
Build the fillet shows Start / End [Default] manipulators and the button becomes Update.

Test: `60_bridge_fillet_rib.igs` (here moved by (-1500, -1500, 0) as `roundtrip/ribfar.igs`): wall
x = 0 (y 0..100, z 0..60), tapered wall from x = 10 (y = 0) to x = 14 (y = 100), top z = 50
(x -10..25). Primary = wall x = 0, secondary = tapered wall, bridge = top, defaults.

Result `fillet#2`: degree 5 x 5, spans 1 x 1; CV bounding box (relative to the rib)
min (0, 0, 43.0028), max (13.9923, 100.1118, 52.0004), size 13.9923 x 100.1118 x 8.9976.

Surfcore v0.64.0 on the same input: degree 5 x 5, spans 1 x 3 (tolerance 0.005 mm), CV box
(-0.0004, 0, 42.9972) .. (14.0015, 100.21, 51.8627); radius 5.005 .. 6.989.
Surfcore v0.65.0 (tolerance 0.01 mm, Alias' construction tolerance): spans 1 x 1, x 0 .. 13.99,
z min 43.00 (Rust test bridge_fillet_structure_matches_alias_2027). Still different: the highest CV
(Alias 52.0004, Surfcore 51.86): the degree-5 approximation of the circular section differs (Alias'
rule unknown); the contacts and the extent agree.
