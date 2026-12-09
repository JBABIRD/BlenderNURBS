# Fillet sections: recorded in Alias 2027.1 (2026-12-09)

Data: `fillet_arc_2027.json` (CVs read over the Alias MCP; the inputs changed through history).

## Surface Fillet, G1 Circular

Floor z = 0 and a planar plate through the origin at 180 - theta degrees (theta = 5 .. 175 in steps of 5),
radius 10, built with the MCP's surface_fillet recipe (section Circular, trim off), then the plate turned
through history. Every section is one degree-5 span (degree 5 x 5, 1 x 1 span) up to 175 degrees.

The rule (unit radius, start (1, 0), tangent (0, 1), symmetric about the bisector):
- curvature 1 / r at both ends: P2 lies 5/4 a^2 inside the tangent line (a = |P1 - P0|);
- the middle of the curve, C(1/2), lies on the circle (radial error 1e-9);
- the curve lies inside the circle everywhere (largest error at t = 1/4 and 3/4: 4e-5 r at 120 degrees,
  9.4e-4 r at 175 degrees);
- the leg a = theta / 5 (1 + theta^2/96 + theta^4/11520 + ...). No closed form found: not the error
  minimum (L2, Linf), not C(1/4) on the circle, not a speed or energy condition (int |C''|^2,
  int |C'''|^2, arc-length speed at the middle), not the Hermite form of the rational quadratic. Surfcore
  uses a series in theta^2 (5 terms) fitted to the 35 sections: all CVs within 1.1e-8 r of Alias'
  (`fillet_arc` in surfcore/src/arc.rs; Rust test `fillet_arc_matches_alias_2027_1`).

Before (v0.216.0) Surfcore fitted the arc by Gauss-Newton on the radial error: closer to the circle, but
the legs were 0.5 .. 4 % shorter than Alias' (CVs up to 0.08 mm apart at radius 10, 120 degrees).

## Curve Fillet

Two lines built over the Alias MCP, Curve Fillet through the UI with its defaults (option file:
mo_curve_fillet_center_radius 0.5 cm, degree 5, spans 1, history on), then the second line turned through
history (phi = 30 .. 170 degrees between the lines) and the fillet `fillet` read over the API.

The rule: the Surface Fillet's section (above) on a circle whose radius is scaled so that the curve's
radius of curvature at its middle is the Center Radius: at 90 degrees the contacts lie 5.0006226 mm from
the corner (the middle curvature of the section is 1.0001245 / r), at 30 degrees 5.0152652 mm / tan 15.
All six fillets within 6.4e-8 mm of this rule. Surfcore v0.218.0 builds it (`curve_fillet` in
surfcore/src/ops.rs, Rust test `curve_fillet_matches_alias_2027_1`; the operator's Radius default is now
Alias' 5 mm, before 50 mm).

## Bridge Fillet

See BRIDGE_FILLET_2027.md: a different rule (quintic Hermite interpolation, exact).
