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

Surfcore keeps its points on the shaded geometry under the cursor (else the view plane): in perspective it differs
from Alias. Its label now uses five significant digits (v0.394.0).

Not examined: how the graduation changes at much closer or farther zooms.

Surfcore (v0.303.0, dynmeasure.py) rebuilds this behaviour:
- The step is the smallest power of ten mm at least 50 px apart, which gives 100 mm at both zooms above.
- A point lies on the shaded geometry under the cursor; otherwise on the view plane through the crosshair (or the
  view centre).
- C clears the rulers; Esc / Enter ends the tool.
