<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Dynamic Measurement (Evaluate) in Alias 2027.1

Recorded 2026-12-13 in a Top view over a 200 x 400 mm plane at z 0 (view scale 1.4 px/mm in a half-size
screenshot, 2.8 px/mm on screen).

- No option window. Prompt after starting: "Click anywhere in a modeling window to create crosshair."
- The first click puts a crosshair at the point:
  - thin grey lines through it across the view, a small square and "0" at the point;
  - graduations every 100 mm, labelled to the right (100, 200, 300 ...).
  - With a press-drag, the crosshair went to the release point.
- Prompt: "Click again in the same modeling window to create ruler. LEFT: free, MIDDLE: horizontally
  constrained, RIGHT: vertically constrained."
- The second click makes a ruler from the crosshair point to the click:
  - a light bar with ticks (a labelled "100" and half steps);
  - the length at the far end, "142.84 mm" (expected 142.86: 200 half-px at 1.4/mm).
  - The crosshair goes away. The next click starts a new crosshair, and the old ruler stays.
- Zoomed out (1.52 px/mm on screen) the graduation was still 100 mm (labels 100 ... 800); a ruler read 292.04 mm.
- A Clear button (bottom right of the view) removes the rulers. When the tool ends (Pick Object), they go too.

## Perspective view, shaded bump (2026-12-15)

Persp camera eye (0, -90, 70) mm looking at the origin; the 60 x 40 x 6 mm cosine bump `rf_bump` shaded. Points read
back over the API: `AlWindow.map_to_world_space(x, y)` gives each pixel's ray (window x = screen x + 2, y counted up
from the view's bottom edge at screen y ~1556; checked on the bump's far and left edges within 3 px).

- The ruler: a white line between two dots, the step labelled (10, 20 ...), half-step ticks, a pink band beside it,
  the length in a pink box at the end.
- Labels: 29.485 mm, 42.506 mm, 12.805 mm here, 142.84 / 292.04 in the Top view, 147.11 below: five significant
  digits.
- The points do NOT lie on the surface: the first ruler's ends on the bump are 32.83 mm apart (Alias 29.485), on the
  ground plane 35.48, on the view plane through the first point 30.47.
- All three rulers (both ends on the bump; across the bump; both in empty background) match a view plane exactly
  100.0 mm from the eye (29.485 / 42.507 / 12.805 mm computed, D solved 100.000 / 99.999 / 99.998).
- The same clicks with the eye moved to (0, -180, 140) read 147.11 mm, labels shrinking toward the far end (depth
  ratio about 2.57 from the tick positions). A 100 mm view plane would read 29.485 again, so that rule does not
  hold there; ending and restarting the tool gave the same 147.11. Rule not found.

Until v0.431 Surfcore kept its points on the shaded geometry under the cursor (else the view plane): in perspective it
differed from Alias. Its label now uses five significant digits (v0.394.0).

The graduation at other zooms: see the last section.

Surfcore v0.303.0 to v0.431 (dynmeasure.py; now: the end of this file):
- The step is the smallest power of ten mm at least 50 px apart, which gives 100 mm at both zooms above.
- A point lies on the shaded geometry under the cursor; otherwise on the view plane through the crosshair (or the
  view centre).
- C clears the rulers; Esc / Enter ends the tool.

## Perspective rule and graduation (2026-12-17)

**Points in perspective: the view plane 100 mm in front of the eye, whatever lies under the cursor.** The same two pixels (500 right, 200 down) read 18.944 mm every time; computed for that plane: 18.944. Tried with
three cameras (eye (0, -90, 70), (0, -180, 140) and (200, -300, 600) mm), with nothing under the clicks, with a plane and a dome under them, with Hardware Shade off and on: 7 rulers, all the same. So in perspective the ruler measures
the picture, not the model: the length depends only on the pixels and the camera's angle of view (88 degrees: 500 pixels = 42.041 mm).
The crosshair is kept in pixels: with the camera moved between the two clicks the ruler still reads 18.944.
The "147.11 mm" of 2026-12-15 at eye (0, -180, 140) did not come again at that same camera; its cause is unknown and it should not be used.

**Labels** (dynamic_measurement_2027.json; px/mm = pixels per mm on that plane):
- ticks: the smallest power of ten (mm) that is at least about **29 pixels** (28.4 is too close, 29.5 is taken);
- labels on every tick if the ticks are at least about **130 pixels** apart (limit between 119 and 140), otherwise on **every second** tick: so steps of 1, 2, 10, 20, 100, 200 ..., never 5.
Fits 17 of 18 views from 1.5 to 150 px/mm (16 in perspective, 2 in the Top view). The one that does not: 1.4 px/mm at an angle of view of 166 degrees (label 500, rule 100). Whether the limits depend on the window's size or the screen's
scaling was not looked at. The limits were fitted to these views; no separate check.
Until v0.431 Surfcore had the smallest power of ten at least 50 px apart: the same at 1.5 to 2.8 px/mm, other steps in between (at 11.9 px/mm 10 instead of 20, at 40 px/mm 10 instead of 2).

### In Surfcore (2026-12-17, dynmeasure.py)
Built to these rules: perspective points on the plane 100 mm in front of the eye, crosshair kept at its pixel, ticks from 29 px, a label on every
tick from 130 px, else on every second. The smoke test reads 42.041 mm (500 px, 88 degrees) in a computed view of
2297 x 1409 px, the same 18.944 mm (500 / 200 px) with three cameras, and the labels of 17 of the 18 views. The angle of view of the 18.944 readings was
not written down: the test uses 44 degrees, solved from the reading (43.9995), so there only "the same with every camera" is checked, not the length itself. Concluded, not recorded: finished rulers keep their pixels too when a perspective view is turned; an
orthographic ruler has the length across the view whatever the depth of the geometry; the ruler's own labels follow the crosshair's rule.
On Geometry (Surfcore's own option, off by default; key G while the tool runs) measures between the points of the shaded geometry under the cursor instead.
