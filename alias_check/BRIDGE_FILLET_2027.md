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

## The section rule (Alias 2027.1, 2026-12-09)

Rib built over the Alias MCP (walls x = 0 and x = 10, y 0..100, z 0..60; top z = 50, x -10..25), Bridge
Fillet through the UI with the defaults (primary = wall x = 0, secondary = wall x = 10, bridge = top;
Alias set Fillet Flip itself), then both walls tilted through history (x = k_a (z - 45) and
x = 10 + k_b (z - 45)) and the section at y = 100 read over the API (`fillet_arc_2027.json`):

- parallel walls: degree 5 x 5, 1 x 1 span, the semicircle of radius 5 with CVs (0, 45), (0, 48.1416),
  (15 - 4 pi, 51.4292), (4 pi - 5, 51.4292), (10, 48.1416), (10, 45): the legs are exactly
  r theta / 5 = pi, P2.x = 15 - 4 pi;
- the rule: the quintic Hermite interpolant of the circle parametrized by arc length, position and first
  derivative at t = 0, at t = t_b (the arc fraction of the contact with the bridge surface) and at t = 1.
  It matches all 7 sections (sweeps 146.6 .. 241.9 degrees, t_b 0.403 .. 0.551) within 8e-8 mm. Unlike
  the Surface Fillet's section, the ends are not G2 to the circle (curvature 0.986 / r on the
  semicircle).

Surfcore v0.217.0 (`bridge_arc` in surfcore/src/arc.rs; Rust test `bridge_arc_matches_alias_2027_1`): on
the tapered rib above the highest CV is now 52.0031 (Alias 52.0004; before 51.86). Still different:
Alias' CVs along the rib reach y = 100.1118 (Surfcore 100.0).

## Modify range and Explicit Control (Alias 2027.1, 2026-12-14)

Rib along z (so that all three surfaces are edge-on and pickable in the top view): walls x = 20 and x = 30
(y -390 .. -330), top y = -340 (x 10 .. 45), z -10 .. 70; primary = wall x = 20, secondary = wall x = 30, bridge =
top, defaults. Window: Fillet Flip, Explicit Control, Flow Control (Start / End Default, Modify range), Surface
Structure (Multiple surfaces, Bezier Surfaces, Short Edge Tolerance 0.01), Control Options (Trim Type Off, Bridge
Treatment None, Bridge Curve, Auto Update, Continuity Check). Result: degree 5 x 5, 1 x 1, the section (20, -345)
(20, -341.858407) (22.433629, -338.570796) (27.566371, -338.570796) (30, -341.858407) (30, -345) (the semicircle
rule above).

- Modify range 0.2 .. 0.7: CV rows z 6 .. 46 (of -10 .. 70): fractions of the fillet's length; section unchanged.
- Explicit Control ((Length) U Degree 5, (Section) V Degree 5, Uniform Spans Off, Maximum Spans 100):
  - V Degree 7: (20, -345) (20, -342.756005) (21.175379, -340.514412) (23.522751, -338.997295) (26.477249,
    -338.997295) (28.824621, -340.514412) (30, -342.756005) (30, -345): end arm r theta / 7; the circle by arc length
    interpolated with position + tangent at t = 0, 0.5 (the bridge contact), 1 and position at t = 0.25, 0.75
    (within 4e-7 mm; Hermite at 0, 1/3, 2/3, 1 is 1.3e-4 off, G2 ends 2.4e-3 off).
  - V Degree 6: (20, -345) (20, -342.382006) (21.628197, -339.767374) (25, -338.419735) (28.371803, -339.767374)
    (30, -342.382006) (30, -345): position + tangent at the ends, position at 0.25, 0.5, 0.75 (within 4e-7 mm; with
    the tangent at 0.5 as well, least squares, 6e-3 off).
Options restored (degree 5, Explicit Control off, range off 0 .. 1); the test objects deleted, the Multi-Surface
Fillet group shows Surface Fillet again.

Surfcore v0.336.0: arc::bridge_arc_degree, build::fillet_bridge_explicit, surftools.clip_along_u; Rust test
bridge_arc_degree_matches_alias_2027_1, smoke test "Bridge fillet range Alias".


## Start and End (Alias 2027.1, 2026-12-27, `bridge_fillet_ends_2027.json`)

31 fillets on ribs along z (flat surfaces of degree 1 x 1, made over the MCP server, tool run with its defaults): the walls and the
bridge surface of different lengths, tilted walls, bridge surfaces with a slanted end, primary and secondary swapped, Start / End
Default and Extend. All results: degree 5 x 5, 1 x 1 span.

- **Default**: the fillet ends where the first of the three surfaces ends. It does not run on past the bridge surface.
- **Extend**: it ends where the last of the two walls ends (the other surfaces are carried on). The length of the bridge surface plays
  no part.
- Every end is square to the fillet: one place along it for the whole section, not the plane of the walls' edges. The tapered rib of
  2026-11-11 has its CV box from that (y to 100.1118; an end in the plane y = 100 gives 100.0).
- Slanted end of the bridge surface: the smaller of two places counts, where the ball's centre and where the contact on the
  *primary* wall pass over its border. The contact on the secondary wall is not looked at (cells 18 to 32).
- Direction: from start to end along (normal of the bridge surface) x (normal of the primary wall), both toward the ball.
- The bridge surface has to reach past both walls: x 20 .. 30, 22 .. 29 and 23 .. 60 between walls at 20 and 30 give "Could not
  build the guide rail."

Surfcore from 2026-12-27 (`build::fillet_bridge_ends`, history key `ends` = [Extend at start, Extend at end]): all 31 recordings
within 0.021 mm, 17 of them within 0.0001 mm (the others: tilted walls and Extend, the fit along the fillet, tolerance 0.01 mm); the
tapered rib within 0.0002 mm. Where the bridge surface does not reach the walls Surfcore still builds the fillet, over the part where
the ball's centre is above it. Older histories (no `ends`) run from wall end to wall end as before, with their message.
Not compared: curved bridge surfaces with a slanted end, trimmed inputs, several surfaces on a side, Bridge Treatment.
