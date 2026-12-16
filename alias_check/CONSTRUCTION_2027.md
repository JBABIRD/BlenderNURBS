<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Construction > Plane, World mode: Alias 2027.1 (2026-12-15)

The Plane tool (CreatePlane) has the mode buttons View (default), Slice, 3 Pt, Geom and World at the bottom right of
the window; the prompt is "Enter center position or geometry point (X Y Z) (ABS):". Each start of the tool shows View
again (the mode chosen before is not kept). After the centre: "Modify plane or move point (X Y Z) (ABS):" with the
buttons Next Plane and Set Construction Plane. Next Plane ends this plane (InfinitePlane, InfinitePlane#2, ...) and
waits for the next centre.

World, a centre typed each time:

| window | view | plane made |
|---|---|---|
| Persp | 38 degrees above the horizon, looking along +Y (earlier test) | XY (normal Z) |
| Persp | level, looking along +Y (eye (300, -400, 0) mm) | XY: the manipulator's red axis along X, blue up (Z) |
| Front (orthographic; Alias' Front looks along +X, eye at x = -50 m) | along +X | XY: green to +Y, blue up (Z); seen from the Top view it is a square, face on |

So World is the world XY plane (local axes the world axes) whatever the view; it is not the world plane facing the
view. Surfcore v0.411.0: World gives the XY plane in every view (was: the one facing the view most).

Surfcore v0.412.0: starting the Plane tool sets the mode back to View, as Alias shows View at each start (smoke test).

## Slice and Geom (2026-12-16, Alias 2027.1, orthographic Top view)

Read from the manipulator and the plane's outline (its orientation is not in the API). The mode chosen stays after
Next Plane, until the tool is started again.

- Slice: prompt "Enter 2nd point in plane (X Y Z) (ABS):" after the first point. (-300, -200, 0) and (-200, -100, 0)
  typed: InfinitePlane#3 is edge-on along the line through both points, its centre at the first: the plane through
  the two points and the view direction. Surfcore's Slice is the same.
- Geom on the flat surface gch_plane (x 0..100, y 0..100): its tangent plane, face on, red (X) along +x (the
  surface's U), green (Y) along +y.
- Geom on curves (red = X, green = Y, blue = the normal):
  - g4_e, CVs (0,1000) (40,1010) (70,1030) (100,1060), at its middle (turning left): edge-on along the tangent, X the
    tangent, the normal to the right of it, i.e. away from the centre of curvature (minus the principal normal).
  - g4_f, CVs (200,1100) (205,1140) (220,1170) (240,1200), middle (turning right): X the tangent, the normal to the
    left: again away from the centre of curvature. So Geom on a curve is the plane through the tangent and the
    binormal (Y = binormal), not the curve's normal plane.
  - straight line bap_a along +x: X along the line, the outline 0.71 as tall as wide: the plane turned 45 degrees
    about the line, normal (0, -1, 1) / sqrt(2), Y (0, 1, 1) / sqrt(2).
  - straight line bap_b along +y: X along it, normal (-1, 0, 1) / sqrt(2), Y (-1, 0, -1) / sqrt(2).
    Both normals are the part of (-1, -1, 1) across the line (other line directions not tried).
Surfcore v0.413.0 does the same (smoke test); before, Geom on a curve made the curve's normal plane.

## The plane's manipulator (2026-12-16, Alias 2027.1, orthographic Top view)

After the plane is made: prompt "Modify plane or move point (X Y Z) (ABS):", buttons Next Plane / Set Construction
Plane. Axes X red, Y green, normal blue, at a fixed size on screen (pixels from the centre at 2560 x 1600): icon 38,
circle 84, square 112 (X and Y only), arrow 134 .. 158; dashed quarter circles between the circles, "Center" beside
the centre. Handles of an axis seen end-on are not shown. Read from the pictures, pixels to about 1.

| handle | drag | result |
|---|---|---|
| circle X | 60 px up, then 100 px up, then 60 px right | normal tilted towards -Y by 15, 40, 55 degrees: 0.25 degree per pixel, right and up positive about the axis |
| circle X | 60 right + 60 up | 15 degrees: the larger of the two counts, not their sum |
| circle X | 50 px left | -12.5 degrees |
| circle Y | 120 px right; 100 px down | +30; -25 degrees |
| square X | 60 px out | the plane 150 px wide becomes about 270: both sides go out by the drag |
| square X | 100 px in | about 50 px wide: the half width is abs(75 - 100) |
| arrow X | 100 px | moves 100 px along X |
| centre | (60, -40) px | moves freely with the mouse |
| edge | (60, 40) px | the same |
| centre, Persp view | (-100, 150 down) px, left; the same, middle; (-100, 100 down) right | moves along world X; Y; Z only (Move's rule for the buttons; in Persp the distance is the drag's part along the axis on screen) |
| icon on X | click | the normal goes to the old X, X to the old Y, Y to the old Z |
| icon on Y | click | the normal goes to the old Y, X to the old Z, Y to the old X |
| typed 50 -350 0 | | the centre goes there |
| click elsewhere | | nothing |

Surfcore v0.413.0 (planeman.py) does the same (smoke test). Not compared: the middle and right button on the centre in
orthographic views (Surfcore: Move's rule, horizontal / vertical), snaps while dragging, the Set Construction Plane
button.

## Grid Preset (2026-12-16, Alias 2027.1)

Option box "Preset Grid Options": Windows All (default) / Current, Grid Spacing 100 mm, Subdivisions 1 (field and
slider), Perspective Grid Extent 3200 mm, Corner Perspective Gnomon (on), Labels (off).
With Subdivisions 4 (dotted lines between the main ones) grid snapping (Alt) uses the subdivisions: New CV Curve, Top
view, CVs at (-475, 300), (-475, 275), (-425, 250) mm. Set back to 1 afterwards.
Surfcore v0.413.0: the same options except the gnomon and the labels; snapping the same (smoke test).

## Vector after its origin, points on a surface (Alias 2027.1, 2026-12-16)

- The origin clicked: Vector#n appears at once, 8 mm long along X, with two points (the origin's and the end's) in Construction
  Entities, a turn manipulator at the origin and the buttons XYZ / Next Vector. Prompt "Adjust manipulator or select/enter end vector
  position (X Y Z) (ABS):".
- A click for the end moves the end point there; a move manipulator stays on it ("Enter new position (x, y, z)") until Next Vector.
- A click on a surface (origin or end) makes a SrfPoint bound to the surface: prompt "Enter new UV parameters (u=0.5824, v=0.2773)",
  manipulator du / dv / N. Surfcore's points are plain positions.
- Typed positions gave the origin as typed; the end typed afterwards moved the manipulator, but the arrow stayed along X (one try, not
  clean).

Surfcore v0.429.0 (vecman.py): the same two stages, 8 mm along X, Next Vector; points on a surface bound at u, v with du / dv and typed
u v. Surfcore's own: the sizes of the handles (the plane manipulator's), circles about the world axes, the end's arrows
along the world axes. Not built: XYZ, the arrow N.
