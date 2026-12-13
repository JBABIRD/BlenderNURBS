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

Not examined: rulers in a perspective view or on curved shaded surfaces (whether the points lie on the geometry
or on a view plane), and how the graduation changes at much closer or farther zooms.

Surfcore (v0.303.0, dynmeasure.py) rebuilds this behaviour:
- The step is the smallest power of ten mm at least 50 px apart, which gives 100 mm at both zooms above.
- A point lies on the shaded geometry under the cursor; otherwise on the view plane through the crosshair (or the
  view centre).
- C clears the rulers; Esc / Enter ends the tool.
