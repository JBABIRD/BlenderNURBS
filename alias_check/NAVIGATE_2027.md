# Camera navigation, Mouse Button Mapping (Alias 2027.1, 2026-12-13)

Preferences > General Preferences > Navigation > Mouse Button Mapping > Navigate: Azimuth/Twist (the setting found) or
Tumble/Zoom. Other settings at the time: Point of Interest Persistent, Allow Axis Constrained Tumble on (sensitivity 3),
Dolly to Point on, Dolly to Mouse off.

Measured in the Persp window (about 2300 x 1400 px), Shift+Alt held, drags of 200 px, from one camera
(cm): eye (102.08091, 171.08443, 383.06009), view (74.03107, 37.46396, 45.37207), up point (102.05922, 172.01378, 381.91986),
angle of view 44. The camera was read with AlWindow.camera world_eye / world_view / world_up after each drag and set back.
Axes are in the starting camera frame (right, up, forward) and in world coordinates.

| Drag | Azimuth/Twist | Tumble/Zoom |
|---|---|---|
| Left, right 200 px | 15.67 deg about camera (0, -1, 0) = world (-0.026, -0.929, 0.37) | 15.67 deg about world (0, 0, -1) |
| Left, down 200 px | 25.77 deg about camera (-1, 0, 0) = world (-0.997, 0.053, 0.062) | the same |
| Middle, right 200 px | track: eye and view 15.81 cm to the left | (not repeated) |
| Right, right 200 px | twist: 28.21 deg about camera (-0.141, -0.044, 0.989), eye fixed | dolly: eye and view 415 cm forward |
| Right, down 200 px | dolly: eye and view 5861 cm back | dolly: 8049 cm back |

The distance eye-view stayed 364.25 cm in every case (Alias' dolly moves both, Dolly to Point). The turns' pivot is not
the view point (it moved 24 cm in the first tumble): the persistent point of interest. The turn rates agree with
180 deg per view width (horizontal) and per view height (vertical).

Nothing happened with Ctrl+Shift+Alt + left / middle, and with Shift+Alt + left and middle together.

## Dolly, pivot, orthographic window (2026-12-17)

Persp and Top window 2297 x 1409 px, Shift+Alt, drags in 20 mouse steps, camera read after each drag (mm here). The mapping found was **Tumble/Zoom** this time (right horizontal dollies, left horizontal turns about world Z); I did not
change it. Dolly to Point etc. were not looked up again.

**Turn pivot: the point looked at** (Look At: the centre of the picked object), not the view point. After Look At on a box with the centre (30, 20, -20) and a dolly that moved the view point to (30.0, -26.9, 11.3), 200 px to the right
turned 15.673 degrees about the vertical through (30.000, 20.000). The start pixel does not matter (centre and (700, 500): the same camera). With eye and view set over the API it turned about the new view point.

**Dolly in perspective: 0.004 x D per pixel, linear**, eye and view moved together along the view direction (down / left = back, up / right = forward). D = the distance eye to view point at the last Look At, **not** the present distance to anything:
| Case | D | 100 px | per pixel / D |
|---|---|---|---|
| after Look At, first 100 px down | 140.948 | 56.379 back | 0.00400 |
| second 100 px down | 140.948 | 56.379 back | 0.00400 |
| 100 px up | 140.948 | 56.379 forward | 0.00400 |
So it does not slow down near the model and goes through it; -100 and +100 px cancel exactly. With cameras set over the API at 180, 361 and 1082 mm the step was 120.825 mm for 100 px each time (D = 302.06 from before, not known from what);
no change with the start pixel, with a bigger model or with nothing visible. 200 px = twice 100 px.
The 2026-12-13 numbers (415 cm forward, 5861 and 8049 cm back for 200 px at 364 cm) do not fit this: forward and back differ there. Cause unknown (another model, perhaps a point taken under the cursor).

**Track**: 200 px right, 100 px down moved eye and view 39.456 mm left and 32.16 mm up in the view plane at 360.6 mm (angle of view 44).

**Top window**: Shift+Alt+left does nothing (it stays Top). Shift+Alt+right zooms about the **view's centre** (also from a corner): each mouse step multiplies the view's width by **1 + 0.005 x pixels** (down / left = wider, up / right = narrower):
100 px down in steps of 5: 1.63861 = 1.025^20; 200 px right in steps of 10: 0.35849 = 0.95^20; 100 px right in steps of 5: 0.60269 = 0.975^20. Front and Side not tried.

The two per-pixel rates of the track belong to one length of 453.1 mm for the whole view, across and up (39.456 / 200 x 2297 and 32.16 / 100 x 1409). That is 1.5 x the D = 302.06 of the dolly at cameras set over the API (453.09) and as well
0.4 x pi x 360.555; on 2026-12-13 it was 0.5 x the distance (15.81 cm for 200 px at 364.25 cm). No rule from this.

### In Surfcore (2026-12-17, navigate.py)
Built: turns about the point looked at; dolly 0.004 x D per pixel, linear, eye and view together, through the model; orthographic zoom 1 + 0.005 x px per mouse step. The smoke test has the recorded numbers.
D and the point come from where the view was put last by anything but these tools and a track (Look At, the numpad, the wheel), as Blender has those ways too. Concluded, not recorded: the same dolly rate with Azimuth/Twist.
Different: orthographic views can be turned (user request 2026-12-13; Alias' Top does nothing); (the track was Blender's until v0.433: what is at the pivot's depth stayed under the cursor; now: the end of this file).
The dolly lengths of 2026-12-13 fit neither this rule nor the earlier one (e for 150 px).

## Track (Shift+Alt + middle), the rule (Alias 2027.1, 2026-12-17)

View 2297 x 1409 px, drags in 20 mouse steps, the camera read before and after; D = the stored distance, as for the dolly (eye to view point at the last Look At).

**Perspective: eye and view point move 1.5 x D x dx / (view width in px) sideways and 1.5 x D x dy / (view height in px) up or down in the view plane**, against the drag (right drag: camera to the left; down: camera up). So one pixel up or down is
more than one pixel across in a wide window.

| case | D | drag | moved (mm) | x size / px / D |
|---|---|---|---|---|
| after Look At | 115.729 | 200 px right | 15.1148 | 1.5000 |
| | 115.729 | 200 px down | 24.6405 | 1.5000 |
| after a dolly of 46.3 mm back, no new Look At | 115.729 | 200 px right | 15.1148 | 1.5000 |
| camera set over the API 516 mm away, no new Look At | 115.729 stored | 200 px right | 15.1148 | 1.5000 |
| angle of view 20 degrees, new Look At | 249.232 | 200 px right | 32.551 | 1.5000 |

So it goes by the distance at the last Look At, not by the present one, and the angle of view does not matter. The first recording above (39.456 and 32.16 mm for 200 and 100 px) is the same rule with the stored D = 302.06 its dolly shows (39.45, 32.16).
The dolly with 20 degrees: again 0.00400 x D per pixel.

**Top window**: across, the picture follows the cursor exactly (200 px = 200 px x the view's scale, at two zooms). Up and down it moves **0.46875 x the view's WIDTH x dy / (view height in px)**, here 0.7642 of what the cursor does (85.167 mm instead of
111.450; zoomed out 139.556 instead of 182.623: the same factor). Whether 0.46875 (= 15 / 32) belongs to this window's shape is not known: one window size only. Not looked at: Front, Side, the size of the steps.


Surfcore (`surfcore.view_track`, navigate.py, 2026-12-17): this rule; the smoke test has the five perspective moves and the two zooms of the Top window. All orthographic views go by the Top window's rule (concluded). The point looked at and D
stay as they were (D recorded, the turning point after a track concluded from "also after a dolly"). The preference "Slower near the model" keeps the former track: what lies at the depth of the point looked at stays under the cursor.

## Point of Interest (Alias 2027.1, 2026-12-23)

Settings found (preference files): Point of Interest Persistent (`rp_qt_centreofinterest` 2), Dolly to Point on, Dolly to Mouse off, Allow Axis Constrained Tumble on; the same as in Alias' default preferences.
Mapping Tumble/Zoom. Persp and Top window about 2297 x 1397 px, angle of view 44 across the width, Shift+Alt held, drags in mouse steps; the camera read over the API (cm). Autodesk's help (Point of interest, 2025) names click-release on geometry, left or right button.

- **Click** (left, once or twice: the same; press and release without a drag) on a surface: the point is under the cursor, eye, view and up do not change. On empty space (also twice): the point stays where it was. Right button and curves: from the help, not tried.
- **Jack**: a small circle and arrows along the normal (blue line; circle and head light blue where the geometric normal looks at the viewer, else yellow), U (red), V (green); arrows about 76 px at a distance of 981 and of 518 cm.
  Drawn while Shift+Alt are held, also during a drag; hidden when they are let go; there again with the next Shift+Alt. The point set in Persp is there in the Top window too.
- **Tumble** goes about the point: the axes of a horizontal and a vertical drag meet in one point (residual 2e-4 cm), which the click's pixel shows too (within 1 px); the same after a track and a dolly. Rates and axes as before.
- **Dolly**: the eye moves on the line eye - point (off it by 1e-3 cm), so the point keeps its pixel; view point moved along with it. The distance to the point changes by a factor for every mouse step, the same out (1 + f) and in (1 - f), at any distance:
  | mouse step | f | f per px |
  |---|---|---|
  | 2 px (20 steps) | 0.0325138 | 0.016257 |
  | 5 px (20 steps, out and in) | 0.0806723 | 0.016134 |
  | 10 px (10 steps, out and in) | 0.1609289 | 0.016093 |

  f = 0.016052 x px + 0.0004 fits all three within 1.3e-5. One window size only. This is also the rule of the two dolly recordings of 2026-12-13 that fitted nothing (forward and back differ because it is a factor).
- **Top window**: the zoom goes about the point (its pixel stayed), rate as before (10 steps of 5 px: 1.025^10 = 1.280, measured 1.278 on the picture).
- **Track** with a point set: not the 1.5 x D of a Look At. Moved over the whole view width / distance to the point: 0.292 (981 cm), 0.325 (801), 0.343 (708), 0.388 (518), 0.425 (423). No rule found. A track before any point, after Look At: 147.30 cm = 1.5 x D x 200 / 2297 exactly.
- **Look At** takes the point away.
- **Click on an arrow's head**: the eye goes to that arrow's side of the point (normal and V tried), the view point becomes the point (middle of the view), the distance stays (514.5 cm), up = world Z.
- **Drag that starts on the circle**: the camera stays, the point moves along the surface.

### In Surfcore (2026-12-23, poi.py, navigate.py)
All of the above with either Mouse Button Mapping (the help says the point belongs to Tumble/Zoom; the 2026-12-13 dolly with Azimuth/Twist fits the same rule). The track uses 0.35 x the distance (up to 21 % off Alias' five values).
The recorded cameras come out within 0.001 cm (turns) and 3e-4 of the distance (dolly). Surfcore's own: the dolly stops at 1e-4 of the distance; steps over 10 px count as several; on a curve the jack has the tangent only, on a mesh the normal only.
Not built: the modes None and Dynamic, Show Jack off, Lock Point of Interest.
