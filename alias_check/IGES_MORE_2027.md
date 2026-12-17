# How Alias 2027.1 reads rarer IGES entities (2026-12-17)

File `files_more.igs` (dev/make_iges_more.py: every entity and where it lies), `alias_api.retrieve`: returns 0, prompt line "Translation of
files_more.igs succeeded."; neither it nor Alias' error log names the entities left out. Everything lies in one group `files_more`, names as in the file;
no subgroups. Read over the API, mm.

| name | entity | in Alias |
|---|---|---|
| SPL114 | 114 | surface 3 x 3, 7 x 4 CVs, u knots 0 2 2 2 5, v 0 4 (patches kept, inner knot triple), last CV (50, 40, 3.25) as computed |
| TRM114 | 144 on 114 | the same, trimmed |
| OFFCYL | 140, +5, normal outwards | surface 3 x 3, 4 x 10 CVs, not rational; v knots -0.7854 .. 0.7854 in 7 equal spans; radius 25 |
| OFFIN | 140, +5, normal inwards | 3 x 3, 4 x 8 CVs, 5 spans (the 7 with two left out), radius 15 |
| OFFNEG | 140, -5 | as OFFIN, radius 15 |
| OFCLIN | 130, +3 | degree 1 line at **y 197** (V x T is +y, so Alias goes to the other side) |
| OFCTAP | 130, tapered 0 .. 10 | degree 1 line at **y 200**: the taper is ignored, only the first distance (0) is used |
| OFCARC | 130 of an arc | **not there** |
| POLY12, PLAN11 | 106 form 12, 11 | degree 1 curves, 3 CVs, knots by length in cm (0, 1.118, 2.118) |
| AREA63 | 106 form 63 | degree 1 closed curve, 4 CVs |
| PNTS1 | 106 form 1 (points) | a degree 1 **curve** through the points, 3 CVs |
| COMP | 102 | **one curve**, degree 2, 7 CVs, knots 0 1 1 2.5708 2.5708 3.5708; its matrix' shift of 2 mm arrives as **20 mm** (z 20) |
| PNT | 116 | a construction point "PNT" (group Construction Entities) at (77, 88, 99) |
| REVCOMP | 144 on 120 of a 102 | 3 x 2, 13 x 3 CVs, trimmed; generatrix made cubic: the line one span, the quarter arc three (inner knots triple), turn rational degree 2 |
| PART128 | 128 with a used range | the whole plane (x 600 .. 700, y 0 .. 100) **trimmed** to the range |
| PART126 | 126 with a used range | the curve cut: x 20 .. 70, knots 0 .. 0.5 |
| CYL192 | 144 on 192 | **not there** |
| BREP120 | 510 on 120 | **not there** (a 510 on its own, without shell and solid) |
