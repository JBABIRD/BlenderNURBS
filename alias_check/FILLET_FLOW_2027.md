# Surface Fillet: Flow Control and Modify Range (Alias 2027.1 over the API, 2026-12-18)

`AlToolSurfaceFillet`, G1 Circular, radius 10 mm, history and trim off, Multiple surfaces. Floor z = 0 (x 0..100), wall x = 60 (z -20..60), so the
contacts lie at x 50, z 0 and at x 60, z 10. The fillet runs along y; every section has the same 6 CVs in (x, z); given below: their y, from the
wall's contact to the floor's. "Slope" = how much an end edge of a surface runs on in y per mm towards the corner, in the surface, at the contact
(floor: dy/dx; wall: dy/dz; 0 = square to the fillet). All numbers are exact to 0.001 mm.

Fillet CVs in (distance from the corner) / 10: 1, 0.6776, then (0.1299, 0.3685), (0.3685, 0.1299), 0.6776, 1 (the quintic circle).

## Start / End
Where a surface ends at its contact line: y_w (wall), y_f (floor).
- **Default**: a square section at the last station where BOTH surfaces are there (wall 10..90, floor 0..100: 10 and 90).
- **Extend**: a square section at the last station where ONE of them is there (0 and 100). So the other values (Free, Ignore, User Defined) too.
- **Connect Ends**: from y_w to y_f, linear in the CVs' position along the chord between the contacts (fractions 0, 0.1612, 0.3807, 0.6193, 0.8388, 1):
  a plane section through both ends, square to the corner's plane. wall 90, floor 100: 90, 91.612, 93.81, 96.19, 98.388, 100.
- **Edge Align**: from y_w to y_f, leaving each surface along its own end edge: the second CV lies on the edge's tangent (y_w - slope_w * 3.224,
  y_f + slope_f * 3.224 here, sign by the side), the middle CVs from the cubic Hermite blend with these end tangents (degree raised to 5:
  for equal slopes 0 the fractions 0, 0, 0.3, 0.7, 1, 1; Alias has 0.3004, 0.6996).
  wall 90, floor 100, slopes 0: 90, 90, 93.004, 96.996, 100, 100. Wall at -10 slope 0, floor at 15 slope 0.3: -10, -10, -2.007, 8.458, 15.967, 15.
  Wall at 21.25 slope 0.375, floor at -10 slope 0: 21.25, 20.041, 10.654, -1.217, -10, -10. Slopes 0.5 (wall) and 0.3 (floor), both at 15: 15, 13.388, 13.872, 15.161, 15.967, 15.
- **Auto** (the default): Edge Align, or Extend where that would be too oblique. Extend when
  - the slope of one of the two edges is above 0.7 (35 degrees; measured 0.6998 .. 0.7004 for floor and wall, corner angles 90 and 120), or
  - the gap g = y_w - y_f is larger than the chord c between the contacts AND the gap g' left where both edges run on straight to the corner is larger than 1.2 c.
  Thresholds measured (c = 14.142; d = 10 from contact to corner; g' = g - d (slope_f + slope_w)): slopes 0: 16.970 (radius 20: 33.94; corner 60 degrees:
  20.76, c 17.32; 120 degrees: 11.99, c 10); floor slope -0.6 / -0.45 / -0.3: 14.145, -0.15: 15.473, 0.15: 18.473, 0.45: 21.473, 0.6: 22.973; both 0.3: 22.971;
  0.3 and -0.3: 16.969.

### Very oblique ends (2026-12-27; `fillet_oblique_2027.json`, 60 readings; built, history key `steep`)
- **Edge Align and Connect Ends chosen by hand have no limit**: gaps up to 200 mm (14 chords) and slopes up to 5.6 follow the rules above to 0.0001 mm. Surfcore's `held` leaves all of these lines alone.
- **An edge nearly along the fillet** (more than 80 degrees off square: slope 5.6 still counts, 5.8 not; corners of 60, 90 and 120 degrees, both signs) gives no direction. Edge Align then leaves that surface
  toward the end on the other one: along the line between both ends, laid into the surface (floor, slope 8, gap 40: 140, 127.104, 115.088, 105.567, 100, 100). Found on corners of 60 and 120 degrees, right on nine others.
  Surfcore took such an edge as it is up to a slope of 10 (38.7 mm off there) and ended square beyond.
- **The middle CVs** lie 0.000386 of the gap y_w - y_f off the cubic raised to degree 5, whatever the slopes (11 readings of 20 .. 200 mm; the 0.3004 above). Surfcore now within 0.001 mm (before up to 0.015).
- **Joints**: an edge over 80 degrees gives a square section. Up to a slope of 2 the rule below holds to 0.0006 mm; steeper ones meet the wall nearer than the edge run on straight (radius 10: slope 2.5 at 18.38
  and not 25, 3 at 20.42, 4 at 17.92, 5 at 18.46, 5.5 at 18.68; the same in proportion with radius 5). That rule was not found; Surfcore goes on straight.
- **Beside a side closed to a point**: Default and Auto are as in Surfcore. Edge Align and Connect Ends on the **dome** make Alias run one line from the dome's edge to the far end of the wall: 105 x 6 CVs, folded over
  by 180 degrees, no message (three walls). Surfcore keeps laying such ends square with a message (`held`). On a **flat fan** Alias carries the fillet on past the tip to the end of the wall (x -60), flat and without a
  fold; Surfcore stops within 1 mm of the tip (x 9.7), because it carries on the surfaces and there is nothing to carry on beyond a point. Not built.

### One surface runs on far beyond the end of the other (2026-12-27; fillet_pole_2027.json)
With Auto the fillet does not follow the longer surface however far: where it runs on by **more than three chords** of the section it ends as with Default,
square at the last station where BOTH surfaces are there. Up to three chords: Edge Align or Extend by the limits above.
- Measured on flat plates by halving, radius 3, 6 and 12 mm, corners of 60, 90 and 120 degrees, floor edges square and with slopes of +-0.5, 0.3 on both: Alias changes
  between 2.994 and 3.003 chords. It is the plain gap between the ends at the contacts that counts, not the one at the corner. The same with the floor longer than the wall
  (2.95: runs on, 3.05: ends).
- Curved inputs (a quarter dome, bent and twisted plates against a flat wall): the wall's length at which Alias changes agrees with "three chords along the longer of the
  two contact lines, chord taken where the first surface ends". Not used to find the limit: bent plate 24.67 .. 24.77 mm in Alias, 24.69 .. 24.84 in Surfcore; z = 0.3 (x - 30) - 0.002 y^2:
  28.77 .. 28.87 and 28.75 .. 28.91; z = 0.3 y: 26.04 .. 26.13 and 26.09 .. 26.25; dome, radius 6: 22.03 .. 22.13 and 22.34 .. 22.50 (1.5 % off: Surfcore carries the dome on differently, see below).
- Trimmed inputs the same (radius 10, three chords 42.4 mm): floor trimmed at y 230, wall to 270: runs on to 270; to 275 and 300: ends at 230 (Extend: 275, 300). Floor trimmed
  at 150, wall to 100: ends at 100 up to radius 11.7 (gap 3.02 chords), runs to 150 from 11.9 (2.97). (Read again on 2026-12-27 after a restart of
  Alias, on new inputs trimmed by a fillet against a cross wall: the same six numbers, and 11.8 (2.996 chords) runs on. The first six had been read after a "software error".)
- Surfcore ran on to the end of the longer surface until 2026-12-27 (150 mm past the edge of the dome). Histories with "rule": "ALIAS2027" follow Alias; older ones keep their shape.

### How Extend goes on past a surface's end (not built)
Alias does not carry the input surfaces on. It carries on the fillet itself, from the last station where both surfaces are there: with t the length along the line of ball centres, each CV
of the section moves as P(t) = P0 + P1 t + P2 t^2 / 2, where P1 is the CV's own derivative at that station and P2 is the same for the whole section (in the wall's plane; across it it falls to 0 at the wall's contact).
Seven lengths (4 .. 150 mm) beyond the dome fit this within 0.000004 mm, ten bent and twisted plates within 0.000004 mm.
- Plates bent only along the fillet (radius of bend R, ball radius r): P2 is the mean of the second derivatives of the two contact lines. Exact on all of them (to 0.00004e-3 per mm).
- Twisted plates and the dome: near that mean, not equal to it. Dome: P2 = (0, -0.000356, -0.006370) per mm; mean of the contacts, taken square to the line of centres: (0, -0.000324, -0.006252).
  What Alias takes there was not found, so nothing was changed. Third derivatives of the inputs play no part.
- Surfcore carries the input surfaces on by their own polynomials. Differences with Extend: flat plates and plates straight along the fillet 0.000 mm; dome, wall 4 / 8 / 12 / 20 mm longer (Auto still extends there): largest
  0.03 / 0.10 / 0.13 / 0.43 mm; bent and twisted plates 20 mm longer: 0.10 and 0.59 mm. With Extend chosen by hand far past the end it grows: 15 mm at the dome's lower edge (wall 60 mm longer), 7 mm on a bent and 52 mm on a
  twisted plate (up to 400 mm longer; Alias itself stopped early on the twisted one).
- Not measured: a curved surface as the longer one.

## Interior (several surfaces in a set; one fillet surface per stretch between joints)
Joints where a surface ends inside the run; on the other side either nothing happens there, or a joint of its own.
- **Default, Extend, Free**: at every joint a square section at the joint's contact. (Joints of both sides 6 mm apart: two sections, three surfaces.)
- **Ignore Junctions** gave the same sections here.
- **Edge Align**: at every joint a section that leaves that surface along its joint edge and meets the other surface squarely where the edge, run on straight to the
  corner, comes out: slope 0.3 at y 50 on the floor, wall whole: 53, 53, 52.582, 51.868, 50.967, 50 (wall ... floor). With a joint on each side each gets
  its own section (joint on the wall at 50, slope 0.3 on both: 49.999, 49.999, 49.607, 48.935, 48.088, 47.178 as the second).
- **Connect Ends**: the same end points, the CVs linear along the chord: 53, 52.516, 51.856, 51.142, 50.483, 50.
- **Auto**: a joint on one side only: as Edge Align. Joints on both sides close to each other (6 mm) become one section from joint to joint by Edge Align's rule:
  56, 56, 54.198, 51.803, 50, 50; 25 mm apart (wider than the limits above): two square sections. Both at 50 with slope 0.3: 50, 50, 50.483, 50.967, 50.967, 50.

## Modify Range
Range start / end 0..1 act only where that end's flow is Default (the API's text says so; Auto: no change). They are fractions of the Default run, counted from
the fillet's own start: 10..90, start 0.2: from 74 (the start lay at y 90 here), end 0.7: to 34.
Which end is the start: the one at y max in all these parts (wall picked first); the general rule was not looked at.
