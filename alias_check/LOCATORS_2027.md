# Locators and deviation: compared with Alias 2027.1 (over the MCP, 2026-12-11)

Geometry (mm; Alias API in cm):
- A: cubic, CVs (9000,0,0) (9080,50,0) (9160,-30,20) (9240,40,10) (9300,0,0), knots 0 1 2 (2 spans, parameter 0..2).
- B: cubic Bezier, CVs (9000,20,10) (9120,80,5) (9220,10,30) (9300,30,-10), parameter 0..1.
- S1: degree 2 x 1, rows x 9000 / 9150 / 9300 at z -40 / 20 / -40, y -50 .. 350.
- S2: bilinear, corners (9000,-50,60) (9000,350,80) (9300,-50,100) (9300,350,90).

Alias (AlRadialLocator, AlMinmaxLocator, AlDeviationLocator, AlDistanceLocator / AlAngleLocator on AlCurvePoints,
AlCurve.length(world, 1e-5)):

measure | Alias | Surfcore v0.283 | v0.284
--- | --- | --- | ---
Radius A at 0.4 | 112.022632, centre (9074.72125, -86.03964, 18.05473) | same | same
Radius A at 1.3 | 404.394296, centre (9150.41418, 139.056, -368.4549) | same | same
Radius B at 0.55 | 581.186099, centre (9130.11104, -235.80575, -497.25944) | same | same
Min/Max A, B (Curve to Curve) | min 8.145823, max 33.123511 | 8.14823 / 33.1196 | 8.145823 / 33.123511
Min/Max B, A | 8.145823 / 33.123511 | 8.14862 / 33.12345 | same as Alias
Min/Max A, S1 (Curve to Surface) | 19.043565 / 37.359604 | 19.04441 / 37.3596 | 19.043565 / 37.359604
Min/Max S1, S2 (Surface to Surface) | 85.906418 / 138.743464 | 86.03859 / 138.74346 | 85.90643 / 138.743464
Min/Max S2, S1 | 85.906418 / 132.300015 | 85.9084 / 132.30002 | 85.906418 / 132.300015
Deviation A at 0.7 to B | 28.179299 (B at 0.367997) | same | same
Length A / B | 313.765702 / 308.832391 | 313.683 / 308.738 (polyline) | 313.7658 / 308.8323
Distance A(0.25) - B(0.8) | 196.597812 | same | same
Angle A(0.25) - B(0.8) - A(1.6) (at the middle point) | 31.058315 degrees | same | same

Findings: Alias' Min/Max locator gives the exact one-sided minimum and maximum (from the first object to the second; the
minimum is the same both ways, the maximum is not: S1 -> S2 138.74, S2 -> S1 132.30). A and B happen to have the same
maximum both ways (a double normal: exact one-sided maxima 33.12351 at A 0.954 and B 0.480). Surfcore's deviation tools
took the min / max of their samples (50 per curve span, a 10-per-span grid on surfaces: up to 0.13 mm off); since
v0.284.0 they refine both by a local search (golden section along a curve, a pattern search in (u, v), the trim
respected). Mass Properties' length was a sampled polyline (0.08 mm short); now Gauss-Legendre per span.

Not compared: Closest Point (no API locator), Move Locator, Annotate (UI), surface area / volume / centroid of Mass
Properties, Min/Max Curvature (no API), Surface / Curve Continuity.

## Min/Max locators against a trimmed or smaller surface (2026-12-13, Alias 2027.1, over the MCP)

Reference R: plate x 10..90, y -410..-300, z 0 (degree 1), trimmed in Trim Surface (3D Trimming, projected line
x = 50) to x 50..90. AlMinmaxLocator (values in cm):
- untrimmed R, plate M (x 10..90, z 5): min 0.5, max 0.5.
- trimmed R, M (x 10..90, z 5), either order: min 0.5, max 0.5 (the closest-point distance from M's points over the
  trimmed-away part would reach 4.031).
- trimmed R, M only over x 10..40 (z 5): min 1e7, max -1e7 (no result).
- trimmed R, a line x 10..90 at y -350, z 5: 0.5 / 0.5.
- untrimmed plate x 50..90, M (x 10..90, z 5): 0.5 / 0.5; the line: 0.5 / 0.5.
So only points with a perpendicular foot on the face (inside its trim and natural edges) are measured: the
maximum one-sided (first to second), the minimum over both directions (it is the same both ways, S1 / S2 above:
85.906418, found from S2's points; the one-sided feet minimum from S1 is 85.939). Surfcore v0.321.0 does this. Alias'
Surface to Surface tool (MinMaxDevSrfSrf) prompts "Select a surface to measure from OR an existing MinMax measure."
then "Select a surface to measure to."; M (made over the API after the trim) did not take a click there, so the UI
run was not finished.

## Labels, Diameter, Arc Length (Alias 2027.1 UI, 2026-12-14)

Cubic `lc_crv` (0, -400, 0) (30, -300, 0) (70, -400, 0) (100, -320, 0) mm, Top view, points typed on the prompt line.
- Distance (LocatorDist; prompts "Select the object / position to measure from or enter (x,y,z) (ABS):", then "... to
  end measure ..."): (0, -400, 0) to (100, -320, 0) "128.0625"; (5, -395, 0) to (85, -335, 0) "100.0". The length
  only, in the middle of the line, no unit, no dx / dy / dz.
- Angle (LocatorAngle; "Select the first object / position to start angle measure or enter (x,y,z) (ABS):"):
  (0, -400, 0), (30, -300, 0), (70, -400, 0): "38.5007" at the corner (exact 38.500654 deg).
- Radius (LocatorRadius; "Select curve to get radius of curvature OR existing radius(Shift + middle btn toggles
  display)"): a click on the cubic: "r269.1512" at the centre end of the leader. AlRadialLocator.radius at u 0.25 /
  0.5 / 0.8: 2.878614 / 18.940360 / 2.774670 cm (the exact radii 28.786139 / 189.403602 / 27.746700 mm).
- Diameter (LocatorDiameter; "Select circle to get diameter OR an existing diameter ..."): circles of radius 10 and
  6.1234 mm (AlCurve.create_arc, degree 2): "D20.0", "D12.2468", a dimension across the circle with arrows.
  AlRadialLocator.diameter_create on an arc: radius() 3.0 cm (the radius, not the diameter).
- Number format: 4 decimals, trailing zeros dropped, one decimal kept ("100.0", "D20.0").
- Arc Length (ArcLength; "Select a curve or a surface isoparm.", then "Use mouse or enter curve parameter (ABS):"):
  a click on the cubic makes a curve point (CurvePoint#3) and opens a window "Arc Length" with Parameter 0.5075 and
  Arc Length 78.2607 (the length from the curve's start: 78.2619 at exactly 0.5075, 78.2607 at 0.50749; the shown
  parameter is rounded). The typed parameter did not take (the prompt kept 0.51).
- Not looked at: Arc Length on a surface isoparm; the Shift + middle button display toggle; what Radius shows on a line.

- Annotate (LocatorAnnotate): "Select the object / position to start leader from or enter (x,y,z) (ABS):" (typed
  (40, -350, 0) made a construction point), "Select the position to place the leader or enter (x,y,z) (ABS):"
  ((70, -320, 0)), "Enter text string for leader:" ("Note A"): a leader from the point to the second position, the
  text at its end; then the tool starts again.
- Move Locator (LocatorMove): "Select and / or move locator(s).", then "Use mouse or enter the leader position (x,y,z)
  (ABS):": it moves the picked annotation's leader end (the text); the point stays. A typed position acted as an
  offset from the leader's start (typed (20, -300, 0) put the text 300 mm below the point), despite "(ABS)".

- Move Locator on a distance locator ((0, -380, 0) to (60, -380, 0), "60.0"): "Use mouse or enter the offset factor
  (ABS):"; 20 moved the dimension line (and its label) further from the measured points; the points (construction
  points) stay. Alias' Move Locator only places a locator's label / dimension line; the measured points move with
  their objects (Transform). Surfcore's Move Locator drags the measured points: different, not changed yet.

Surfcore v0.326.0 labels its locators this way and adds Diameter and Arc Length (smoke test "Locator labels Alias").

## Distance locator offset (Alias 2027.1 API + Top view, 2026-12-14)

`AlDistanceLocator.create(a, b, 1)` between two space points has `offset()` 30 (the default); `set_offset(f)` moves
the dimension line. Points 60 mm apart along x in the Top view (11.53 px per mm in the screenshot): factor 5 / 30 /
60 drew the line 7 / 41 / 81 px = 0.61 / 3.56 / 7.03 mm below the points; a 30 mm locator with factor 30: 46 px =
3.99 mm. Zooming out kept the distance in model space (roughly: 24 -> 21 and 47 -> 40 half-scale px for a 0.895
zoom). So about 0.1176 mm per unit of the factor, slightly more on the shorter locator (rule not found). The line is
below a left-to-right locator (to the right of the direction from the first point to the second).


## Min/Max locators with a curved, trimmed face (2026-12-15, Alias 2027.1, over the MCP)

Geometry (mm), written by Surfcore's IGES export and read with `alias_api.retrieve`:
- R: degree 2 x 2 bump, CVs x 1000 / 1050 / 1100, y 0 / 50 / 100, z 0 20 0 / 20 40 20 / 0 20 0 (rows along y),
  trimmed in uv to the quadrilateral (0.1, 0.1) (0.9, 0.25) (0.7, 0.85) (0.2, 0.7). Rfull: the same, untrimmed.
- M: bilinear plate (990, -10, 50) (990, 110, 52) (1110, -10, 55) (1110, 110, 60) (u along x).
- C: cubic Bezier (1000, 10, 45) (1030, 60, 70) (1070, 30, 60) (1100, 90, 50).

Exact values (scipy, independent of Surfcore): M -> R max 47.795669 (the foot at the trim vertex (0.9, 0.25)),
R -> M max 44.295755 (R's point at that vertex), C -> R min 37.757037 (R's point on the trim edge, its foot on C).

measure | Alias, 1st export | Alias, trim edges subdivided | exact | Surfcore v0.376 | v0.377
--- | --- | --- | --- | --- | ---
M -> Rfull | 33.957245 / 59.800240 | same | | same | same
C -> Rfull | 37.707759 / 42.358580 | same | | same | same
Rfull -> M | 33.957245 / 58.770936 | same | | same | same
M -> R | 33.957245 / 47.809756 | 33.957245 / 45.844488 | max 47.795669 | 47.383782 | 47.795898
R -> M | 33.957245 / 42.778106 | 33.957245 / 42.778106 | max 44.295755 | 42.896058 | 44.295755
C -> R | 37.718284 / 40.945117 | 37.792521 / 40.945117 | min 37.757037 | 37.757891 | 37.757891

Findings:
- Untrimmed: Alias and Surfcore agree to 1e-6 mm (as before).
- The first export wrote each trim loop's 3D curve through the uv loop's points only, so a straight uv edge became
  a 3D chord; Alias built its trim from it and the edges bulged in uv (`AlSurface.is_point_active` along the
  edges: 0.0166 out at the middle of the long edge, 0 at the vertices). Since v0.377.0 the export subdivides the
  uv edges until the 3D polyline is within 0.001 mm of the surface; Alias' trim edges are then straight in uv
  (0 at 0.1 / 0.5 / 0.9 of every edge) and its corners sharp.
- With the trim as in Surfcore, Alias' trimmed extremes are not the exact ones: they stop short of the trim edges
  (M -> R 45.84 where the exact is 47.80; R -> M 42.78 where the exact is 44.30 at a trim vertex; C -> R 37.793
  where 37.757 lies on a trim edge). No uv sampling grid (4..128 per side, with or without half offsets)
  reproduces 42.778106; Alias probably measures on its tessellation of the trimmed face. Surfcore keeps the exact
  values.
- Surfcore v0.376 refined only the best sample by an axis pattern search: on the trimmed face the best sample lay
  near another trim corner (R -> M stayed at the local maximum 42.896 at the vertex (0.7, 0.85)) and the search
  stalled on a slanted edge (M -> R 47.384). v0.377.0 refines up to three samples at least a search box apart
  and, when the search meets the edge of the trim or of the perpendicular feet, slides along it in 16 directions.
