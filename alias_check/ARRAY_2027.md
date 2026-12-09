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
