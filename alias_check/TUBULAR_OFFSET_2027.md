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

## Tangent / Normal Offset (Alias 2027.1 over the MCP, 2026-12-11)

Same plate and isoparam rail (x 11100, +y; side -x, normal +z), radius 10, Tangent Offset 5, Normal Offset 3,
Trim Off:
- Tube (API run periodic with the API's default V degree 3 / 3 spans, so only the centre counts): centre at
  x 11095, z 3, i.e. 5 along the side and 3 along the normal.
- Groove: degree 5 x 5, 3 x 1 spans, V open; section at y -1 (x, z): (11104.578, 0.1259) (11103.0468, -4.9758)
  (11098.2176, -8.7251) (11091.7824, -8.7251) (11086.9532, -4.9758) (11085.422, 0.1259). Centre (11095, 3): the ends
  at (+-9.578, -2.8741) from it, 0.755 degrees past where the offset circle meets the plate (17.458 degrees below the
  centre), against 0.955 degrees (ends at +r/60) without offset. P1 lies on the circle's tangent at P0, 5.3265 from it.

Surfcore v0.280.0: Tangent Offset as Alias (centre 5 toward the side). Groove with Normal Offset: Surfcore lifted its
fixed no-offset section (GROOVE_CVS) by the offset, so the ends stayed +r/60 above the centre (here 3.17 above the
plate) where Alias reshapes the arc to end at the plate.

Partial analysis (2026-12-11): the no-offset groove equals the least-squares degree-5 fit of the arc (ends and end
tangents fixed, symmetric) to 1e-4, and is also the part 0.0424 .. 0.9576 of such a fit over 200 degrees (10 past the
plate on each side), matching Alias' V range 0.0423 .. 0.9577. The offset groove (Normal Offset 3) is neither the
least-squares fit between its ends (0.016 mm off, Alias' radial error 0.00028 against 0.00007), nor the cut at
0.0423 of a 10-degrees-past parent (0.33 mm off; its ends lie at 0.054 there).

## The groove section (found 2026-12-11, Surfcore v0.281.0)

Groove, radius 10, Normal Offset n (Alias 2027.1, isoparam rail as above): V range [a, 1 - a] and the first three
section CVs relative to the offset centre (x = minus the side, z = the normal; the rest symmetric):

n | a | CVs
--- | --- | ---
-3 | 0.034255 | (9.47601, 3.19451) (12.11955, -4.64921) (6.22118, -13.99651)
0 | 0.042347 | (9.99855, 0.16698) (10.11079, -6.5853) (4.5076, -12.72505)
1 | 0.045608 | (9.96415, -0.84546) (9.43311, -7.09882) (4.04212, -12.36687)
3 | 0.053638 | (9.57804, -2.87405) (8.04683, -7.97581) (3.21765, -11.72513)
5 | 0.064975 | (8.71357, -4.90642) (6.57709, -8.70032) (2.47211, -11.15946)

(Without offset this differs from the 2027.0.1 section of the first test, on a curve on surface, by 0.009 mm.)

The rule (within 0.005 .. 0.010 mm of these): a degree-5 arc, symmetric, ends and end tangents on the circle 10
degrees past where the offset circle meets the surface on each side, its inner CVs fitted radially (least squares);
the groove is its part [a, 1 - a] with a = the parameter of the intersection - 0.0045 (Alias' a within 1e-4), and keeps
that range as its V range. Other parents tried: 9 or 11 degrees past (0.15 mm off), a minimax radial fit (the same),
a position fit at uniform angles (0.15 .. 1.8 mm), Alias' circular fillet section `fillet_arc` (0.09 .. 1.7 mm), a fit
with the end curvature 1/r. The 0.0045 is constant to +-0.0001 for n -3 .. 5 (not a constant angle or arc length).

Surfcore v0.281.0 (tuboffset.groove_section): this rule for any Normal Offset (the measured section without one);
smoke test "Tube groove offset Alias" (n -3, 3, 5 within 0.015 mm, V range within 2e-4).
