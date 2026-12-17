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
