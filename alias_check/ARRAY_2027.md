# Array, Path Array, Surface Array: option boxes in Alias 2027.1 (2026-12-07, read on screen)

Lengths in tool_option_defaults.json are in cm: mo_arraytool_spacingx 10.0 shows as Spacing 100.0000 (mm).

## Array (Array Control; prompt "Modify options or select/deselect objects.")
- Plane: XY (default) / XZ / YZ (radio, in this order). Mode: Linear (default) / Radial.
- Linear: sections "Axis 1" and "Axis 2", each Number 5, Spacing 100.0000, Offset 0.0000, Scale 1.0000, Stagger (off),
  Mirror (off).
- Radial: section "Radial": Number 5, Spacing 100.0000, Offset 0.0000, Scale 1.0000, Stagger; section "Angular":
  Number 5, Angle 72.0000, Offset 0.0000, Scale 1.0000, Stagger, Fit to Circle.
- Control Options: Auto Update (on), Scale Position (off), Create History (on), Create Metadata (on); in Radial mode
  also Rotate Duplicates (off), Grow Radially (off), Center Original (on).
- Buttons: Update, Undo All, Next.

## Path Array (prompt "Select object(s) to duplicate and click Build.")
- Specify: Spacing (default) / Number; Spacing 100.0000; Start 0.0000; End 1.0000; Scale 1.0000.
- Position X Y Z 0; Rotation X Y Z 0; Incremental Rotation X Y Z 0.
- Control Options: Orientation None / Tangent / Normal (default Normal); Auto Update (on), Chain Select (off),
  Create History (on), Range Fit (off), Create Metadata (on).

## Surface Array (prompt "Select object(s) to duplicate and click Build.")
- Position N U V 0; Rotation X Y Z 0.
- Primary: Specify Number (default) / (Spacing); Number 3; Start 0.0000; End 1.0000; Scale 1.0000; Offset 0.0000;
  Stagger (off); Rotation (off).
- Secondary: Direction U (default) / V / Perpendicular; Side Positive / Negative / Both (default Both; greyed in the
  default state); Specify Number; Number Per Side 3; Positive End 1.0000; Negative End 1.0000 (mo_surfacearr_rngstart_2
  = 1.0); Scale 1.0000; Offset 0.0000; Stagger (off); Rotation (off).
- Control Options: Orientation Normal; Auto Update (on), Chain Select (off), Create History (on), Create Metadata (on),
  Ignore Internal Trim (off).

No arrays were built (the results are not compared yet). All options were left at their defaults (a slider touched
by mistake, Path Array Position Y, was set back to 0).

## Array, Linear: results (Alias 2027.1, 2026-12-09, read over the API)

Test curve `arr_c` (CVs (10,20,0) (20,30,5) (35,25,5) (40,40,0), pivot at the origin), picked, Array, Build.
- Defaults: a group `array#2` holding 24 copies `arr_c#3` ... (Axis 1 inner, Axis 2 outer), each with the
  original's CVs and a transform translation (100 i, 100 j, 0); the original stays outside the group, untouched.
- Axis 1 Number 3, Scale 1.5: copy scales 1, 1.25, 1.5 along Axis 1 (linear from 1 to Scale over the Number, uniform
  about the pivot), positions unchanged; Axis 2 Number 3, Scale 2 too: the factors multiply (1.25 x 1.5 = 1.875).
- Axis 1 Offset 30 with Stagger: the odd rows of Axis 2 move 30 along Axis 1 (x 30, 130, 230 at y 100, 300); Stagger
  off: a shear, row j moves 30 j (x 60, 160, 260 at y 200). Offset adds no gap after the original's column.
- Axis 1 Mirror: the copies also on the negative side, sheared the same way (x 30 - 100 = -70 at y 100), scale
  positive (not reflected); 14 + 10 copies.
- Axis 2 Offset 20 (no stagger): column i moves 20 |i| along Axis 2, on the mirrored side too (y 20 at x -112.5).
- Scale Position: each gap is Spacing x the mean of the scales beside it: x 112.5 (100 x (1 + 1.25) / 2), 250
  (+ 137.5); y 125, 300 with Axis 2 Scale 2.
Last state (Axis 1 Number 3, Offset 30, Scale 1.5, Mirror; Axis 2 Number 3, Offset 20, Scale 2; Scale Position), as
(x, y, scale): (+-112.5, 20, 1.25) (+-250, 40, 1.5) (30, 125, 1.5) (142.5 / -82.5, 145, 1.875) (280 / -220, 165,
2.25) (60, 300, 2) (172.5 / -52.5, 320, 2.5) (310 / -190, 340, 3).

Surfcore v0.224.0 places linear arrays so (smoke test with these 14 copies and with Stagger). Before, Offset was a gap
after the original's row / column, Stagger half a spacing, Mirror the array towards the negative axis and Scale a
power per step. Not measured: Radial mode, Stagger on Axis 2, Mirror on Axis 2, other planes; Surfcore does not put
the copies into an `array` group. The option window's reset button did not reset the options; they were set back
by hand to the defaults.

## Array, Radial, and Stagger (Alias 2027.1, 2026-12-09, read over the API)

Test curve `arr_r` as `arr_c` above, pivot at the origin; Plane XY; m = ring (1 ..), k = copy around (0 ..).
- Defaults (Center Original): 20 copies, ring m at 100 m, angles 72 k, no rotation, scale 1 (`arr_r#3` ... with k
  outer, m inner), in a group `array#2`.
- Radial Spacing 80, Offset 30, Scale 2; Angular Offset 10, Scale 3: radius 80 m + 30 k, angle 72 k + 10 m, scale
  (1 + m / 4)(1 + 2 k / 4): (80, 10, 1.25) (110, 82, 1.875) (440, 328, 6) ... Both Offsets shear (the radial one with
  the copy around, the angular one with the ring), the Scales run linearly over the Numbers and multiply.
- Stagger: Alias keeps a separate offset for it: switching Stagger on sets the Offset field to half the Spacing
  (Radial 50 of 100, Angular 36 of 72, Linear 50 of 100) and switching it off brings the plain Offset back. With
  Radial Stagger the radial offset applies to the odd copies around only (radius 80 m + 30 (k odd)), with Angular
  Stagger the angular offset to the odd rings only (72 k + 36 (m odd)). A Stagger also makes the OTHER direction's
  scale alternate between 1 and Scale: Radial Stagger alone: ring scale linear (1.25 ... 2), angular scale 3 on odd
  k, 1 on even (3.75 = 1.25 x 3 at k = 1); Linear Axis 1 Stagger with Axis 2 Scale 2: rows j odd scale 2, even 1.
  Both staggers (Radial Spacing 80, offsets 30 / 36, Scales 2 / 3): (80, 36, 2) (160, 0, 1) (110, 108, 6) (190, 72, 3).
- Center Original off: the centre is Radial Spacing along +X from the original (100, 0); the original is copy 0 of
  ring 1 (at 180 deg); rings 1 .. 5 at 100 m, angles 180 + 72 k: 24 copies ((-100, 0) ... (-400, 0), (69.098,
  -95.106), (504.508, 293.893)).
- Rotate Duplicates: each copy turned about its pivot by its angle (Rz 72 k), positions unchanged.
- Grow Radially: ring m has 5 m copies, 72 / m deg apart (5, 10, 15, 20: 50 copies).
- Fit to Circle: Angle becomes 360 / Number (greyed; 72 for 5 even with Angle 50 typed).
- Scale Position with Radial Scale 2: rings at 112.5, 250, 412.5, 600 (gaps x mean scale, as Linear).
The options were set back to the defaults (Linear, every number and switch as in the option box list above).

Surfcore v0.225.0 builds radial arrays and the Stagger alternation so (smoke tests with these results); Stagger in
the options window switches Offset to half the Spacing / Angle and back, as Alias. Not measured: Center Original off
with Offsets / Scales / Grow Radially (Surfcore counts its steps from the original's ring), Grow Radially with
Scales, Mirror and Stagger together, planes XZ / YZ.

## Path Array (Alias 2027.1, 2026-12-09, read over the API)

Object `pa_obj` (a small curve, pivot at the origin) picked, Path Array, Build, then the path `pa_path` (cubic, CVs
(0,0,0) (100,100,0) (250,-50,0) (400,50,0), 418.467 mm long) picked ("Select target curves."). The copies go into a
group `path_array`; the original stays.
- Defaults (Spacing 100, Start 0, End 1, Orientation Normal): 5 copies at arc length 0, 100, 200, 300, 400 from the
  path's start (the pivot on the curve): (0, 0) (90.3379, 36.1583) (189.3747, 23.5318) (288.7121, 14.0812)
  (384.2368, 40.3888); rotation Rx -90, Rz = the tangent's angle (45, 0.852, -10.158, 2.532, 28.995): X along the
  tangent, Y = -Z (against the plane normal), Z the in-plane normal to the left; copy 0 turned too.
- Scale 2: copy scales 1, 1.25, 1.5, 1.75, 2 (linear), positions unchanged.
- Start 0.25, End 0.75: copies at curve PARAMETER 0.25 (t exactly 0.25, arc length 93.252) and then every 100 mm
  while before parameter 0.75: (83.5937, 35.9375) (182.7339, 24.7304) (281.9675, 13.8692).
- Specify Number (Number 5): from end to end at equal arc lengths (0, 1/4 ... 1): (0, 0) (94.9545, 36.1739)
  (198.4678, 21.9278) (302.5249, 15.0736) (399.9997, 49.9998), Rz 45, -0.449, -9.819, 5.736, 33.69.
- Orientation Tangent: no Rx; Rz = the tangent's change since the start (0, -45.449, -54.819, -39.264, -11.31).
  None: no rotation.
- Normal with Position (10, 20, 5), Rotation Z 30, Incremental Rotation X 15 (Number 5): copy 0 at (3.5355, 10.6066,
  -20) = path point + 10 X + 20 Y + 5 Z of the Normal frame; rotations (Alias Rx, Ry, Rz) (-90 + 15 k, 30, tangent
  angle): the copy turned in its own axes by Euler(Rotation + k Incremental), then the frame. Positions (104.9934,
  41.0954, -20) (209.174, 25.1492, -20) (311.9751, 21.0481, -20) (405.5467, 59.707, -20).
The options were set back to the defaults.

Surfcore v0.225.0 places path arrays so (smoke tests with these results). Before: Start / End were fractions of the
length, Number put the copies in the middle of equal cells (ends only with Range Fit), Normal had Z on the plane
normal, Tangent turned world X onto the tangent, Scale was a power per copy. Not measured: non-planar paths, curves on
surface, Chain Select, Range Fit, Tangent / None with Position.

## Surface Array (Alias 2027.1, 2026-12-09, read over the API)

Object `sa_obj` (a small curve, pivot at the origin), target `sa_tgt`: a bicubic plate 10 x 6 mm, z = x / 2 (U along
X, V along Y). Surface Array, the object picked, Accept, then the prompt "Select target surface curves.": a click
inside the surface picks nothing; a click on its edge y = 6 picks that edge. The copies go into a group
`surface_array` (the next one `surface_array#2`).
- On the pick Direction switches from U to V (across the edge) and Side shows Negative, greyed (into the surface).
- Defaults (Primary Number 3, Number Per Side 3): 9 copies, x 0 / 5 / 10 along the edge, rows y 6 / 3 / 0; rotation
  Ry -26.565 (X along U, Z on the normal). Number Per Side counts the primary row (2: y 6 / 0).
- Primary Number 4: x 0, 3.333, 6.667, 10 (from end to end). Scale 2: 1, 1.333, 1.667, 2 along the edge, the rows
  of a copy the same.
- Primary Offset 1: the secondary copies of copy i come i mm back toward the edge (k = 1: y 3 + i, k = 2: y 0 + i;
  i = 3, k = 1 lands on the edge); the primary row stays.
- Secondary Offset 1: row k moves k mm on along the edge (x + 0.8944 k), held at x = 10.
- Secondary Stagger: Offset becomes 1.8634 (half the primary gap, 3.7268 mm along the sloped edge); rows y 6 and 0
  (k = 0 and 2) move it on along the edge (x + 1.6667, held at 10), row y 3 stays. Off: Offset 0 again.
- Primary Stagger: Offset becomes 50 (half the secondary Spacing 100, though the rows are 3 apart); the rows of
  copies 1 and 3 are pulled back to the edge (all at y 6). Off: Offset 0 again.
- Negative End 0.5: rows y 6 / 4.5 / 3.
- Secondary Specify Spacing (Spacing 100 by default: no rows fit): Spacing 2.5: y 6 / 3.5 / 1; with Range Fit: 6 / 3 /
  0. Number+Spacing: Number Per Side 1: 6 / 3.5; 2: 6 / 3.5 / 1; 3 and 5: 6 / 3.5 / 1 (not past the edge).
- Secondary Scale 2: rows y 6 / 3 / 0 scaled 1 / 1.5 / 2.
- Position N 1, U 1, V 1, Rotation Z 30: each copy at the point + N normal + U tangent + V tangent ((0, 0, 0) ->
  (0.4472, 1, 1.3416)), turned Ry(-26.565) then its own Rz(30) (Alias Euler (-14.036, -22.786, 32.842)).
- Primary Rotation on shows Incremental Rotation X / Y / Z; Z 10: copy i and its rows turned 10 i about their Z.
- Direction Perpendicular (shows Perpendicular UV Space (default) / 3D Space): the same rows as V on this plate.
- Direction U (along the edge; Side enabled, still Negative): from each primary copy along the edge to its end:
  from x 0: 5, 10; from 3.333: 6.667, 10; from 6.667: 8.333, 10; from 10 none (10 copies).
The options were set back to the defaults (Side Both, Direction U), the test objects deleted.

Surfcore v0.226.0 places surface arrays so (smoke tests with these results): a picked surface's edge nearest the pick
point stands for Alias' picked surface curve (option Edge to choose another). Not measured: curves on surface and
isoparms as the primary curve, Side with Direction along the edge (Surfcore: Positive = +parameter), the secondary
Rotation, Chain Select, Ignore Internal Trim.


## Path Array on a non-planar path, Range Fit (Alias 2027.1, 2026-12-13, read over the API)

Object `pa_obj` (a small curve, pivot at the origin), path `pa_path4`: cubic, CVs (0, -395, 0) (25, -370, 12.5)
(62.5, -407.5, -7.5) (100, -382.5, 20), 108.198 mm long (picked in the view; a lister click or a typed name is
not taken at "Select target curves.").
- Spacing 10, Orientation Normal: 11 copies at arc length 0, 10 ... 100 (within 2e-5 mm). Each copy's axes (rows
  of its global matrix): X the unit tangent, Y the Frenet binormal T x N signed so that Y.z < 0, Z = X x Y;
  all 11 within 1e-6. Copy 0: X (2, 2, 1) / 3, Y (-0.0148, 0.459, -0.8883), Z (-0.7452, 0.5873, 0.3159) (= -N);
  copy 10: Z = +N. Between copies 4 and 5 (curvature 0.005 / mm) the frame turns by about 80 degrees.
- Spacing 30: copies at 0, 30, 60, 90. Range Fit on: 4 copies at 0, 1/3, 2/3, 1 of the length; Spacing 40 with
  Range Fit: 3 copies (0, 1/2, 1): floor(length / Spacing) gaps, not rounded.
- Chain Select on, Spacing 30, only `pa_ca` picked ((0, -395, 0) (15, -380, 0) (35, -410, 0) (50, -395, 0); `pa_cb`
  (50, -395, 0) (65, -380, 0) (85, -410, 0) (100, -395, 0) joins it with the same tangent): "2 curves involved",
  4 copies at chain arc length 0, 30, 60, 90 (the joint at 53.848): (0, -395) (27.8322, -396.2003) (55.0642,
  -391.5847) (83.6097, -398.3059), X on the tangent. With a second curve leaving the joint at another tangent
  ((50, -395, 0) (60, -410, 0) (85, -380, 0) (100, -395, 0)) only the picked curve is used.
The options were set back to the defaults (Spacing 100, Range Fit and Chain Select off) and the objects deleted.

## Surface Array and Path Array on curves on surface, isoparms; Side and the secondary Rotation (Alias 2027.1, 2026-12-16)

Plate 100 x 60 mm, z = x / 2 (U along X), one span; on it the projected cubic (0, 20) (30, 50) (70, 15) (100, 40) as a curve on
surface (119.9 mm long). A second plate of the same shape with two spans each way: its middle isoparm and its edge y = 60.

- Curve on surface picked: Direction stays U, Side Both: 11 copies (3 + 5 + 3; a copy at the plate's edge has no rows beyond it),
  the primary copies at equal arc lengths (second one at (49.507, 31.921)). Every row copy keeps its primary copy's axes (X on
  the curve's tangent there, Z on the normal).
- Isoparm picked: Direction goes to the other parameter, Side Both (15 copies). Edge picked: Side goes to the inward side (greyed
  across the edge) and stays there when Direction is set along the edge: at y = 60 Negative, rows toward -U only, 7 copies.
- Side: for U and V, Positive is the way the parameter grows. For Perpendicular (UV and 3D Space) it is the right side of the curve
  (tangent x normal): on the curve (0, 20) -> (27.778, 10) (55.556, 0) in UV, (8, 10) (16, 0) in 3D Space. On an edge across, the
  End of the inward side counts.
- Incremental Rotation (secondary): row k turns by + k x angle on the positive and - k x angle on the negative side, about the copy's
  own axes (X 10, Z 20 read for all 11 copies). At the edge y = 60: - for V, + for Perpendicular (its right side).
- Negative End 0.5 with Perpendicular on the isoparm: the rows on its left side (y 37.5, 45).
- Path Array on the curve on surface (Spacing 100): 2 copies, at 0 and (86.362, 32.527); Normal: X on the tangent, Z on the surface
  normal (a free curve: Y against the plane normal).

Surfcore v0.428.0 does all of this (before: Perpendicular as the default on a curve, its Positive on the left, + k x angle on both
sides, Side Both on edges, Path Array's copies turned by 90 degrees about the tangent). Smoke test "Surface array curve Alias",
positions within 0.02 mm, axes within 0.001. Not measured: Surface Array's Chain Select, Offset / Stagger on curves on surface.
