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
