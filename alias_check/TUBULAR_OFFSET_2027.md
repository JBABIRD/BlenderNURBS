# Tubular Offset: observed in Alias 2027.0.1 (2026-11-12)

Palette: Surfaces > Rolled Edge > Tubular Offset. Tool clip: "Creates a tube surface along a surface
curve(s) to create offset curves-on-surface for trimming a gap. This is typically used for quickly
illustrating component split-lines. The tube surface can be a full circular tube, a half-tube creating a
groove, or not built at all."

Control window (defaults from tool_option_defaults.json): Surface None / Groove / Tube (default Tube),
Radius 10, Tangent Offset 0, Normal Offset 0; Surface Structure: Surface Type Multiple surfaces, Bezier
Surfaces off, Periodic off; Control Options: Trim Type Off / Curves On Surface / Automatic (default Curves
On Surface), Auto Update off, Chain Select off, Create History on. The viewport shows a clickable label
"Surface [Tube]" that cycles the Surface option. Prompt: "Select a curve or an intersecting surface", then
Build.

Test: `roundtrip/pgpanel.igs` (flat 200 x 200 mm bicubic plate, x 1500..1700, y -1500..-1300, z 0); a
line (1600,-1520,5)-(1600,-1280,5) projected along Z onto it: curve on surface x = 1600, running +y.

1. Defaults (Tube, radius 10, Curves On Surface), Build:
   - one surface "Tube_srf": U (along) OPEN, degree 5, 1 span, parameter -0.1 .. 20.1; V (around)
     CLOSED, degree 7, 1 span, 0 .. 1. Non-rational (CV weights 1.0).
   - Along: the tube runs 1 mm past both ends of the curve on surface (CVs y -1501 .. -1299,
     uniform, 40.4 apart).
   - Around (CVs relative to the curve point, x = side n x t = -x here, z = normal):
     v1 (-14.1041, -0.0380), v2 (-12.1475, 14.3325), v3 (6.0276, 21.7532), and by the symmetry of the
     CV box presumably v4 (21.7532, 6.0276), v5 (14.3325, -12.1475), v6 (-0.0380, -14.1041); the seam
     v0 = v7 lies on the diagonal between -x and -z, i.e. direction (n x t - n) / sqrt 2 (not read;
     hidden behind a window). CV box x 1585.8959 .. 1621.7532, z -14.1041 .. 21.7532.
     Its radius error: +0.0003 / -0.0002 mm; curvature radius at the seam 9.997.
   - Two curves on surface on the plate at x = 1590 and 1610 (where the tube meets it), degree 1,
     1 span, edge to edge. The plate is not trimmed.
2. Surface Groove (radius 10): one surface, degree 5 (along) x 5 (around), 1 x 1 spans, V OPEN
   (parameter 0.0423 .. 0.9577); box x 1589.8892 .. 1610.1108, y -1501 .. -1299, z -12.7250 .. 0.1670:
   the half circle below the plate (against its normal) from one offset line to the other.
3. Groove, radius 20, Trim Type Automatic (Update): box x 1579.78 .. 1620.2216, y -1501 .. -1299,
   z -25.45 .. 0.3340 (twice the radius-10 shape; the end extension stays 1 mm). The plate is trimmed:
   the strip x 1580 .. 1620 is cut out; the plate stays ONE surface with two trimmed regions (picking one
   side highlights both).

Not checked: Tangent / Normal Offset, Bezier, Surface Type single, curved or chained curves,
the tube's normal direction, the exact seam CV.

## Surfcore (v0.87.0)
tuboffset.py builds the tube from Alias' section CVs above (scaled by the radius, in the curve's side /
normal frame), so on test 1 the CV box is identical to 4 decimals; the two curves on surface are degree 1
at x 90 / 110 (plate at the origin). Groove (test 3): degree 5 x 5, 1 x 1, box x 79.7774 .. 120.2226,
z -25.4389 .. 0.3333 (Alias 79.7785 .. 120.2216, -25.4501 .. 0.3340). Automatic: one surface, two regions,
area 32000 mm^2 (smoke tests "Tubular Offset as Alias", "... groove + Automatic"). Exported to IGES as
two trimmed surfaces (roundtrip/tubgap.igs); Alias reads them back as the two pieces with the gap.

## Periodic (Alias 2027.1 over the MCP, 2026-12-11)

AlToolTubularOffset, Tube, radius 10, Trim Off, history off; rail: the U = 0.5 isoparam of a flat plate (x 11000 ..
11200, y 0 .. 200, z 0, normal +z), i.e. x = 11100 running +y; side = n x t = -x, normal = +z.
- Periodic off: degree 5 x 7, 3 x 1 spans (!), U open, V closed, 8 x 8 CVs; ring at the first station (y -1, the
  1 mm extension): (11092.9289, -7.0711) (11085.8959, -0.038) (11087.8525, 14.3325) (11106.0275, 21.7532)
  (11121.7532, 6.0275) (11114.3325, -12.1475) (11099.962, -14.1041) (11092.9289, -7.0711) (x, z).
- Periodic on (V Degree 5, V Spans 8, Seam Angle 0): degree 5 x 5, 1 x 8 spans, V form PERIODIC, 6 x 8 CVs, knots
  -0.5 .. 1.5 step 0.125 (Alias' 17); U: 1 span, knots 0 .. 20 (cm), the rail's length: no 1 mm extension; ring (x, z):
  (11111.6766, 0) (11108.2566, -8.2566) (11100, -11.6766) (11091.7434, -8.2566) (11088.3234, 0) (11091.7434, 8.2566)
  (11100, 11.6766) (11108.2566, 8.2566): a regular octagon of radius 11.6766 = 10 / 0.85642 (the quintic's knot
  points, weights 1 26 66 26 1 / 120, lie on the circle at the CV angles). V = 0 is the knot point of CV2: minus the
  normal; V grows toward +side (CV3).
- Seam Angle 30: the octagon turned by 30 degrees (side toward normal): ring (11110.1122, -5.8383) (11103.0221,
  -11.2787) (11094.1617, -10.1122) (11088.7213, -3.0221) (11089.8878, 5.8383) (11096.9779, 11.2787)
  (11105.8383, 10.1122) (11111.2787, 3.0221): V = 0 at -60 degrees.

The single-span (non-periodic) tube on this isoparam has 3 spans along: the 1 mm extensions are spans of their own
(knots -0.1, 0, 20, 20.1); on the curve on surface of the first test it was 1 span over -0.1 .. 20.1. Not
reproduced in Surfcore (it fits the extended rail with the fewest spans).

Surfcore v0.280.0: the periodic tube starts on minus the normal turned by the Seam Angle (it started at -45 degrees,
where the single-span tube's seam is), runs the curve's length, degree 5 x 8 spans around, on the radius at the
knots (stored clamped, not periodic). Smoke test "Tube periodic Alias".
