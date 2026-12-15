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
