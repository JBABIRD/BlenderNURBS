# Surface Fillet: spans and accuracy round a closed wall and on wavy surfaces (Alias 2027.1 over the API, 2026-12-22)

`AlToolSurfaceFillet`, nodes [floor, wall], Trim Off, history off, everything else default (Max Spans 100, Explicit Control off). Data (inputs, knots, some CVs, mm):
`fillet_closed_2027.json`, `fillet_wavy_2027.json`. Gap and tangent: 1200 to 1500 points on each long edge against the nearest point of the input (points beyond
an input's border left out).

## Closed elliptic wall (28 x 18 mm, degree 5) through a crowned plate, ball 3 mm, G2 Curvature
| Wall | Side of the wall | Alias: spans along | gap mm | tangent deg |
|---|---|---|---|---|
| 8 even spans | outside | 36 | not measured | not measured |
| 8 even spans | inside | 74 (above the plate), 73 (below) | 0.0002 | 0.053 |
| 10 uneven spans | outside | 54 | 0.0006 | 0.27 (near the seam) |
| 10 uneven spans | inside | 66 | not measured | not measured |

- There is no ceiling at 24 spans: the default Max Spans is 100.
- The knots are halved where it is needed: all lie on 1/8, 1/16 ... 1/512 of the length. The surface is closed, its u domain is the length in cm.
- Degree 5 x 5, one span across.
- Surfcore since v0.456.0: up to 96 even spans where 24 do not do (a similar ellipse inside: 60 spans, 0.0006 mm, 0.08 deg). Before: 24 spans, 0.026 mm, 1.55 deg.

## Wavy floor (degree 5 x 5) and wall (3 x 5), 300 mm long
| Radius, section | Alias spans | Alias gap mm (floor, wall) | Alias tangent deg |
|---|---|---|---|
| 10, G1 Tangent | 8 | 0.0005, 0.0032 | 0.010, 0.028 |
| 10, G2 Curvature | 8 | 0.0005, 0.0033 | 0.010, 0.029 |
| 50, G1 Tangent | 8 (other sides 9, 16, 15) | 0.0040, 0.0013 | 0.056, 0.031 |
| 50, G2 Curvature | 8 (other sides 9, 16, 15) | 0.0040, 0.0016 | 0.056, 0.036 |

- Alias' accuracy does not go with the radius: at 50 mm it stays below 0.01 mm / 0.1 deg. Which tolerance it aims at is not recorded.
- Surfcore v0.456.0 fits to 0.001 x radius: 0.0006 mm at R 10, but up to 0.017 mm at R 30 and 0.016 mm at R 50 (3 to 10 spans), over the 0.01 mm tolerance.
