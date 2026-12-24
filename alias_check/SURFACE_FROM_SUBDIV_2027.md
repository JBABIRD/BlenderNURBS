# Surface From Subdiv in Alias 2027.1 (2026-12-24, over its script interface)

Five cages (cm; `alias_cages` in `dev/test_subdnurbs.py`), points on Alias' surfaces in `surface_from_subdiv_2027.json` (cage -> faces -> points).

- One surface per face of the cage, grouped as "<cage>#2"; the cage stays (Keep Original is the only option). No history: a moved cage
  vertex changes nothing. A triangle gives three surfaces.
- Away from star points: bicubic, one span. At star points: degree 7 x 7 with 13 x 13 spans, knots 0, 1/4 (7 times), 1/2 (5 times), 1. A
  half crease: degree 5 x 3 with 7 x 4 spans. Alias' own seams there: gap 0, angle 0.

Surfcore (One Surface per Face, the default of new runs) against the points: `python dev/test_subdnurbs.py`

| cage | faces = surfaces | largest distance (mm) |
| --- | --- | --- |
| sheet 4 x 4 | 16 | 0.00005 |
| box 3 x 3 x 3 (points with 3 edges) | 54 | 0.0049 |
| point with 5 edges | 45 | 0.0041 |
| point with 6 edges | 54 | 0.0019 |
| box with a full crease round its top | 54 | 0.00003 |

Differences: Surfcore's surfaces at star points are degree 7 x 7 with one span each (Alias 13 x 13), fitted within Tolerance and Tangent Angle;
Surfcore has history. One Surface per Face off (runs made before 2026-12-24, Settle Area): the largest rectangles of faces as one surface.
Not compared: the shape at half creases, single picked faces.
