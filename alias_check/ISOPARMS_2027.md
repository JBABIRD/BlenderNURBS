<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Isoparm display and Patch Precision, Alias 2027.1 (2026-12-15)

Test surface built over the API: bicubic, 3 x 2 spans (u knots 0 0 0 0 1 2 3 3 3 3, v knots 0 0 0 0 1 2 2 2 2),
60 x 40 mm with a 15 mm bump, seen from an oblique Persp camera. `AlSurfaceNode.patch_precision()` of a new surface: 2.

## Patch Precision ("Enter number of curves per patch (ABS):")
Object Edit > Patch Precision (`alias_api.execute("PatchPrecision")` with the surface picked), values typed on the
prompt line, wireframe:

| precision | lines drawn |
|---|---|
| 1 | the span boundaries only (u = 1, 2 and v = 1) and the edges |
| 2 (new surface) | the same as 1 |
| 3 | one more line in the middle of each span (u: 5 inner lines, v: 3) |
| 4 | two more lines in each span |

So the number counts both span boundaries: a span is cut into precision - 1 parts (at least one). The earlier note
(2026-12-13: "precision 2 shows a mid-span line") was wrong; "4 gave 4 lines per span" fits this rule when both
boundary lines are counted.

## Shaded surfaces (Diagnostic Shade > Multi Color)
Shaded surfaces show their isoparms too, as in the wireframe:
- span boundaries: solid thin lines, (84, 84, 117) on the unpicked surface;
- lines between them (precision 3 and up): dotted, the same colour;
- edges: dark blue (0, 4, 96);
- picked: everything white (the mid-span lines dotted white).

## Control Panel > Parameterization > Isoparm Display U / V
Two buttons, both on. With U off the isoparms of constant u disappear (the two u = 1, 2 lines on the test surface);
the v = 1 line and the edges stay. `AlDagNode.is_display_mode_set(GeomIsoparmU / V)` read 0 before and after (the
API flag does not follow the button).

## Surfcore (v0.408.0)
isoparms.py: precision n draws n - 1 parts per span (1 and 2: span lines only; default 2); span lines in
(84, 84, 117), mid-span lines dashed (24 dash pairs per span, in the surface's parameter), edges (0, 4, 96), picked
surfaces white; Isoparm Display U / V per surface (`sc_isoparm_u` / `sc_isoparm_v`, palette Settings under Show
Isoparms). Show Isoparms stays a scene switch, off by default (Alias always draws them).
