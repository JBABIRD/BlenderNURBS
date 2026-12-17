# Scale: how far a mouse drag scales (Alias 2027.1, 2026-12-17)

(Alias 2027.1, 2026-12-17 03:06) Scale tool, object picked, 20 mouse steps per drag, undo in between; orthographic Top, 9.4755 px per mm, pivot (0,0,0). px = release - press.
| case | object | button, press from the pivot | drag px | factors x, y, z |
|---|---|---|---|---|
| 1 | line (0,0)-(20,0) | left, 100 right | 50 right | 1.4112730, all three |
| 2 | same | left, 400 right | 50 right | 1.4112730 |
| 3 | same | left, 100 right 100 up | 50 right | 1.4112730 |
| 4 | same | left, 100 LEFT | 50 right | 1.4112730 |
| 5 | same | right, 100 up | 50 up | 1, **1.4112730**, 1 |
| 5b | same | middle, 100 right | 50 right | **1.4112730**, 1, 1 |
| 7 | same | left | 100 right | 1.8225460 |
| 8 | same | left | 50 left | 0.5887270 |
| 9 | same | left | 30 right, 40 up | 1.3290184 (= 40 px: the LARGER of the two) |
| 6 | same, already at 1.4112730, zoomed in by 2 (18.951 px per mm) | left | 50 right | 1.6169095 = 1.4112730 + 0.2056365 |
| 10 | line (0,0)-(40,30) | left | 50 right | 1.1645092; the same drag again without undo 1.3290184 |
| 11 | line (30,0)-(50,0), pivot still at (0,0,0) | left | 50 right | 1.4112730 |
| 12 | as 10 in perspective (eye 300 mm above; 9.4755 px per mm at z 0) | left | 50 right | 1.2035873 |
**The rule: new scale = old scale + K x d / L**, d = the drag in WORLD length (mm at the pivot: pixels / zoom), L = the diagonal of the object's box as it was before any scaling, K = **1.5588** (from 1 and 10: 1.5587999 both).
- The guess (distance from the pivot after / before) is wrong: where the press is plays no part. The factor is ADDED to the present scale, not multiplied (6 and 10). It is linear.
- Left: the larger of |dx|, |dy| with its sign (right / up = larger; only one diagonal drag measured, with both positive). Middle: x only. Right: y only.
- Perspective: the same with K = 1.9291 (only one measurement, seen from straight above).
- K could depend on the window's size in pixels (this window reaches down to y 1558, and 1.5588 x 1000 = 1558.8 is suspiciously near); I did not resize Alias' window, so take K as measured for this window.
- This explains why the earlier numbers per 100 px differed (other sizes, other zooms). For picked CVs L was not measured.

**Picked CVs (03:36), and the rule in its general form.** Curve of degree 3, CVs (0,0) (10,15) (30,15) (40,0), the two middle CVs picked, Scale, same view, pivot (0,0,0). Factors read from the CVs:
50 px right 1.208335 (the same with the press at 400 px), 100 px right 1.446560, then 50 px more without undo 1.691796. Not linear, because:
**every mouse step multiplies the scale by 1 + K x step / L, L = the diagonal of the box of ALL CVs of the object as it is at that moment** (unpicked ones too; world mm, K = 1.5588). Run step by step with whole pixels (20 steps per drag)
this gives 1.208335, 1.446561, 1.691797: equal to the sixth digit. Not the curve's own box (1.4700 for 100 px), not the picked CVs' box (1.4905).
For a whole object L grows with the scale, so the same rule gives the straight line "scale + K x d / L at the start" of the table above.
Open: what K comes from (1.9291 in perspective, one measurement), whether it changes with the window's size; several objects picked at once.
