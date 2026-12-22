# Surface Fillet: Arc (Chord) over several surfaces, and a ridge inside one floor (Alias 2027.1, 2026-12-22)

Recordings: `fillet_sets_ridge_2027.json` (mm), made with `AlToolSurfaceFillet`. Its own defaults differ from the window's:
Form Factor 1.0, Simple flow, Surface Type Single.

## Arc (Chord), 2 floors + 2 walls

- Single: one surface with 3 spans, a knot at each joint of the inputs. Multiple: three surfaces that end at the joints.
- Surfcore with Form Factor 1.0, first comparison: G1 Tangent, G2 Curvature, G2 Curvature/Arc within 0.00015 mm, G1 Circular
  0.0013 mm, same spans.
- Alias' ends are sheared by up to 0.25 mm (Simple flow).
- Not examined: Lead (1.2 mm apart) and Radius sets (0.4 to 2 mm apart); other script defaults are the likely reason.

## A sharp ridge inside one floor (degree 1, bent at x 100; radius construction, tangent offset 8)

| angle | Alias | how far Alias' contact lines are off the inputs |
| --- | --- | --- |
| 0.2 | one surface | 0.013 mm |
| 1 | one surface | 0.011 mm |
| 2 | one surface | 0.023 mm |
| 5 | one surface | 0.080 mm |
| up to 7.0 | one surface over the ridge, degree 5, 12 to 33 spans | |
| from 7.2 | nothing (fits a limit of 0.125 rad = 7.16 degrees) | |
| 60, 110 | only part of the floor | |

Surfcore builds two surfaces that meet at the ridge from 1 degree on, with contact lines on the inputs. That is an extension
beyond Alias, kept because it is more exact.
