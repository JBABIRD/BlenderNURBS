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
