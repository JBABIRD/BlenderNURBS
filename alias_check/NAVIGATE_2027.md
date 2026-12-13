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
