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

## End extension, direction, curved rails (Alias 2027.1 over the MCP, 2026-12-11)

AlToolTubularOffset, radius 10, Trim Off, history off, rails = isoparams (AlContact.create_isoparam_u/v; a real curve on
surface could not be made over the API: AlToolProject and the project recipe returned no curve on surface).
- End extension = 0.5 % of the rail's arc length: flat plates 100 / 200 / 400 mm long: U knots -0.05 / 0 .. 10 / 10.05,
  -0.1 .. 20.1, -0.2 .. 40.2 (cm), CVs y -0.5 .. 100.5, -1 .. 201, -2 .. 402. (The 1 mm of the 2027.0.1 test was 0.5 % of
  its 200 mm curve.) Curved floor below (307.8 mm): the end rings' centres about 1.54 mm before the start; bump floor
  (z = 600 t (1 - t), x 7000 .. 7300, 443.7 mm): 2.18 (tube) / 2.23 mm (groove) (0.5 %: 2.22). The extension spans'
  knot intervals are not the length (0.1504 / 0.151 / 0.1499 on the floor, 0.163 / 0.220 on the bump).
- On an isoparam rail the extensions are separate spans (3 spans on a straight rail, 8 / 10 on the bump).
- Curved floor: degree 2 in x (CVs (5500, 0), (5650, 60), (5800, 0) in (x, z), y 0 .. 300), rail the V = 0.5 isoparam
  (y 150, running +x; side n x t = +y). Tube: degree 5 x 7, 3 x 1 spans; first section CVs (5501.1842, 157.0685, -7.0598)
  (5498.5499, 164.1041, -0.5405) (5493.1658, 162.1475, 12.7852): V runs from the seam up the side (as the 2027.0.1
  section). du x dv at CV (3, 4) (5683.351, 128.247, 42.823): (-1.1949, 44.7791, -10.6547), toward the axis; the
  surface's orientation flag is not flipped (get_surface_orientation (0, 0)): Alias' tube normals point inward.
  Groove: degree 5 x 5, 3 x 1; first CVs (5498.4721, 140.0008, -0.3455) (5501.0024, 139.8875, -6.6081)
  (5503.3037, 145.4912, -12.3035); du x dv (1.9895, -7.6958, 17.7942) at (5681.419, 154.509, 23.723): up, out of the
  groove (as Surfcore's).
- Bezier Surfaces on: the same tube (one span along anyway).
- AlTubularOffsetParams.flip (pref mo_tubular_offset_flip, not in the 2027.0.1 control window) on a groove: the groove
  turned 180 degrees about the rail (above the surface): first CVs (5498.6264, 159.9964, -0.7251) (5496.0838, 160.1594,
  5.568) (5493.759, 154.5419, 11.3218). Built in Surfcore later; with offsets and on a tube: next section.

Surfcore v0.283.0: the tube and the groove run 0.5 % of the curve's length past its ends; the tube's V runs up the side
first as Alias' (normals toward the axis; Surfcore had reversed it for outward normals; Stitch And Seam's tubes keep
outward normals, not compared). On the curved floor (a curve on surface along the same isoparam) the first section CVs
are within 0.071 (tube) / 0.081 mm (groove) of Alias', both off along the surface normal (Alias' separate extension
spans, presumably); the tube's du x dv at the middle CV equals Alias' direction (smoke test "Tube curved Alias").


## Variable radius (Alias 2027.1 over the API, 2026-12-18)

`AlTubularOffsetParams.variable_radii` = [(position 0..1 along the rail, radius in cm)]; flat plate 200 x 200, rail = the U 0.5 isoparam (200 mm), Trim Off, history
off. One point: constant radius. Works for Tube and Groove; the sections are the constant-radius ones scaled. The radius at the stations 0, 0.05 .. 1 (read from
the surface, noise up to 0.0004, 0.0009 at the joints of the third row):
- [(0, 1), (0.5, 3), (1, 1)]: 1.0000 1.2947 1.5875 1.8641 2.1175 2.3450 2.5462 2.7197 2.8613 2.9610 2.9998 2.9610 2.8613 2.7197 2.5462 2.3450 2.1175 1.8641 1.5875 1.2947 1.0000
- [(0, 1), (0.25, 2), (1, 1)]: 0.9999 1.3104 1.6005 1.8352 1.9695 2.0003 1.9908 1.9668 1.9306 1.8855 1.8325 1.7731 1.7075 1.6360 1.5588 1.4757 1.3871 1.2937 1.1967 1.0978 1.0000
- [(0.3, 1), (0.7, 2)]: 1.0001 0.9999 1.0001 0.9999 0.9999 1.0004 0.9992 1.0168 1.1029 1.2757 1.4999 1.7244 1.8972 1.9831 2.0009 1.9996 2.0001 2.0001 1.9999 2.0001 1.9999
- [(0, 1), (0.5, 1), (1, 2)]: 1.0000 1.0000 1.0000 1.0000 1.0000 1.0000 1.0000 1.0000 1.0000 1.0001 0.9999 1.0037 1.0257 1.0760 1.1568 1.2650 1.3944 1.5374 1.6874 1.8411 2.0000
- [(0, 1), (0.3, 2), (0.6, 1.5), (1, 2.5)]: 1.0000 1.2513 1.4887 1.6921 1.8516 1.9592 1.9996 1.9598 1.8605 1.7371 1.6187 1.5322 1.5004 1.5290 1.6012 1.7000 1.8222 1.9661 2.1319 2.3147 2.5001
- [(0, 1), (0.3, 1.5), (0.6, 2), (1, 2.2)]: 1.0000 1.0814 1.1634 1.2468 1.3309 1.4143 1.5002 1.5909 1.6812 1.7669 1.8495 1.9294 1.9996 2.0528 2.0918 2.1241 2.1505 2.1705 2.1842 2.1923 2.2000
- [(0.2, 1), (1, 2)]: 1.0000 1.0000 1.0000 1.0000 1.0000 1.0009 1.0069 1.0215 1.0470 1.0844 1.1338 1.1944 1.2650 1.3439 1.4292 1.5190 1.6118 1.7065 1.8024 1.8998 2.0000
- [(0.2, 1), (0.5, 1.5), (0.8, 2.5)]: 0.9999 1.0001 0.9999 1.0001 0.9999 1.0048 1.0327 1.0941 1.1920 1.3256 1.5001 1.7226 1.9757 2.2153 2.3937 2.4835 2.5005 2.4997 2.5003 2.4998 2.5002
- [(0, 1), (0.2, 2), (1, 2.1)] (2026-12-22, the B-spline evaluated in Alias' Python, mean radius of 24 points per section; the degree 7 section is round within 0.006):
  1.0009 1.2578 1.5099 1.7583 1.9999 2.2104 2.3831 2.5203 2.6241 2.6966 2.7399 2.7561 2.7476 2.7167 2.6657 2.5974 2.5145 2.4199 2.3170 2.2093 2.1002;
  it overshoots the end radius: highest 2.7564 at 0.5575. Surfcore's law since o3 (filletradius._law_coefficients, two_linear False): 2.7564 at 0.557, all stations
  within 0.0002 (0.0009 at the ends, the section's roundness), so the law has no clamp.

Found:
- Two points at the ends (0 and 1): linear.
- Outside the outer points the radius is constant, and the law leaves them with slope and curvature 0. Two inner points: exactly the quintic step 10 t^3 - 15 t^4 + 6 t^5.
- Between points: one polynomial of degree 5 per stretch, slope and curvature continuous at the points. The slope is 0 at a point that is the highest or lowest of its
  neighbours (or level with one). A stretch from a level point to the open end (rows 4 and 7): end slope 1.638 x the mean slope.
Not found: the slopes and curvatures at the other points. Tried without success: least integral of the square of the 1st / 2nd / 3rd derivative and mixtures, with and
without the zero slopes (2nd derivative, zero slopes: 0.003 .. 0.09 off). Surfcore's fillet law (`radius_law` in build.rs: cubic with Catmull-Rom slopes) is a different one; whether
Alias' Variable Fillets use this law is unknown (the API can switch them on but takes no radii).

## Flip with offsets and on a tube (Alias 2027.1 over the API, 2026-12-27, `tubular_flip_2027.json`)

Flat plate 100 x 100, rail x 50, radius 10, Tangent / Normal Offset 0 / 0, 3 / 0, 0 / 4, 3 / -4 mm, Tube and Groove, Flip off and on (16 results):
- Groove: turned 180 degrees about the axis line, which stays where the offsets put it (Tangent Offset 3: x 47 with and without Flip; Normal Offset 4: axis at z 4 in both,
  so the flipped groove is the higher part of that circle).
- Tube: Flip does nothing at all, the CVs are the same.
- Surfcore's grooves: all 8 sections within 0.0163 mm (0.0066 to 0.0163, the same with and without Flip: the few hundredths by which Alias carries the arc past the surface).
  Its flipped tube had the seam on the other side: since 2026-12-27 Flip is given for a groove only; older histories keep their tube.

## Curved plates with trims (Alias 2027.1 over the API, 2026-12-27, `tubular_trim_2027.json`)

Two curved plates (cubic with 3 x 2 uneven spans, degree 5 x 2), rails projected onto them (a curve on surface can be made over the API: AlContact.create_free_curve
counts curves from 1, and AlProjectParams.project_normal is on by default), radius 8 and 12, Tube and Groove, all Trim Types. 17 results, 8 of them kept in the file.

- **Tangent Offset and Normal Offset are factors of the radius**, not lengths: 0.3 and 0.2 at radius 8 move the axis by 2.4 and 1.6 mm (9 places along the rail within
  0.0006); the sliders of the control window run from -1 to 1. (The runs above had a radius of 1 cm, where both are the same.) Surfcore's were lengths until v0.488.0; factors since (last section).
- **How far the surface runs past the rail's ends** (the same with every Trim Type): nothing at an end inside the surface, nothing for a free curve or a closed one. At an
  edge of the surface, or an edge of its trim, as far as both contact lines need to leave the surface there, plus 0.5 % of the length (rail and those stretches):
  4.21 / 2.05 mm, 7.74 / 7.77 mm where 0.5 % is 1.02 and 1.04.
- Past the end the axis is the straight tangent, while its direction and the normal go on turning evenly (within 0.02 degrees); the joints are knots of the surface.
- Contact lines: where the circle meets the surface, within 0.0025 mm (0.005 on the second plate). They end at the surface's edge, at its trim edge, or at the section of the rail's end.
- Automatic with a rail that ends inside: the plate is not cut, the two lines are only drawn. (Surfcore draws nothing then and says so.)

Surfcore, largest distance before / now in mm: surface 3.37 / 0.016, 3.37 / 0.108, 4.31 / 0.127, 0.73 / 0.007, 0.73 / 0.009, 7.30 / 0.149, 7.31 / 0.031, trim edge 0.042 now;
contact lines (as polylines, which trims follow) 0.036 / 0.015, 0.038 / 0.016, 0.058 / 0.012, 0.012 (2 mm too long) / 0.009, 0.142 / 0.015, 0.150 / 0.024, trim edge 0.003 now.
What is left on grooves (0.1 mm) lies at their long edges, past the surface: Alias' V range is not symmetric on a curved plate (0.04158 .. 0.95752, with offsets
0.05215 .. 0.95427). Tried without success: the parameters where the arc meets the plate (lowest, highest, mean, first, middle, last section), on 4 grooves. Alias takes 14 to 26 spans along, unevenly halved, Surfcore 9 to 34 even ones.
History key "ends": "ALIAS2027" ("face": the outline of a trimmed surface's part); without it the old ends. Not changed: Chain Select (ends as before), not recorded.

## Surfcore: the offsets as factors (2026-12-28, user decision)

Tangent Offset and Normal Offset are factors of the radius, -1 to 1, default 0 (options `tangent_factor`, `normal_factor`; history keys `tfac`, `nfac`). A larger
radius moves the axis further out with it. Tubes made by v0.488.0 and older keep their lengths (`toff`, `noff`), they are not converted: a length can be more than the
radius, and a converted tube would move when its radius is changed. Query Edit shows them with their two lengths (hidden switch `old_offsets`), also when only the
history is there; metadata of an older version with an offset starts the tool with lengths, too. A new tube always starts with factors.

With a variable radius the factors take the radius at each place, as Alias (tubular_variable_offset_2027.json, 2026-12-28: Tube and Groove, 10 to 20 mm, 0.3 / 0.2: the axis
3 / 2, 4.5 / 3, 6 / 4 mm beside the rail at the start, the middle and the end; the constant Radius option does not count). Surfcore's axis and radius within 0.002 mm at five
places, the contact lines through Alias' joints within 0.0015 mm.
