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
