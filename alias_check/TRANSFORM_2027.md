# Transform palette: recorded in Alias 2027.1 (2026-12-07)

Objects built over the API, the tools started from the palette, values typed on the prompt line (numbers in mm),
transforms and pivots read back over the API (cm, shown here in mm).

Test objects: `zt_crv`, a degree 3 curve with CVs (0,0,0) (30,0,0) (60,20,0) (90,0,10); translation (10,20,30),
rotation (0,0,45), scale 2, rotate and scale pivot (5,0,0). `cp_srf`, a bicubic 4 x 4 surface with CVs at
x 0 10 50 90, y 0 20 30 80, z (x*y mod 3) (cm values, read as given).

## Zero Transforms
Picked zt_crv, Zero Transforms: translation 0, rotation 0, scale 1; the CVs keep their world positions (the
transform is baked into them); both pivots stay where they were in world space (5,0,0), they do not go to the origin.

## Center Pivot (option defaults: method 1, rotate and scale pivot on)
Both pivots go to the plain average of the CVs (world): zt_crv (66.56854, 90.71068, 35) = the mean of its four CVs
(the CV bounding box centre would be (73.64, 83.64, 40)); cp_srf (37.5, 32.5, 3.75) = the mean of its 16 CVs
(bounding box centre (45, 40, 10)). The transform values do not change.

## Rotate (prompt "Enter ROTATION amounts (x, y, z) (ABS):")
Both objects picked, "0 0 90": each turns about its own rotate pivot (not a shared one); rotation becomes (0,0,90).
ABS sets the angles; REL (the Abs/Rel switch at the top) adds them ("0 0 10" gave 100). The order: "30 40 50" gave
the matrix Rz(50) Ry(40) Rx(30) (column vectors), Blender's XYZ Euler, to 1e-15.

## Move (prompt "Enter MOVE amounts (x, y, z) (ABS):")
ABS "1 2 0": each object's pivot goes to the world point (1, 2, 0) mm (both objects end with their pivots there).
REL "10 0 0": every pivot moves by (10, 0, 0) mm.

## Scale (prompt "Enter SCALE (ABS):") and Non-p Scale ("Enter SCALES (x, y, z) (ABS):")
Non-p ABS "2 1 1" on objects rotated 90 deg about Z: scale (2,1,1) in the object's own axes (world Y doubled
here), about the scale pivot. Scale ABS "3": scale (3,3,3) (also after the non-proportional one). REL "2": the scale
is multiplied (3 -> 6).

The Abs/Rel switch was set back to Abs afterwards.

## Option boxes (read on screen)
- Set Pivot Options: Rotation (on), Scaling (on), Move Selection Handle (on).
- Center Pivot Options: Rotation (on), Scaling (on), Method CV Centroid (default) / CV Bounding Box / Geometry
  Bounding Box.
- Set Local Axes Options: Method Interactive (default) / Object / Reset.
  Interactive prompt "Enter Local Axes ROTATION amount (x, y, z) (ABS):"; "0 0 30" on zt_crv (rotation 30 40 50):
  local_rotation_angles (0,0,30), the local X axis = cos30 * rotated X + sin30 * rotated Y (the angles are
  relative to the object's rotated axes); rotation, translation, scale and the CVs unchanged.
  Reset: the local axes become the world axes (angles 8.997, -47.803, -42.854 compensate the rotation); the
  geometry and the rotation are unchanged. (Option set back to Interactive.)
- Transform CV: Transform Move (default) / Rotate / Scale / Non P Scale / Pivot / Prop Mod; Mode XYZ (default) /
  NUV / Slide / Project / Parallel / View; Pick Type CV (default) / Edge / Edge Loop / Face; X Y Z switches;
  Mouse Sensitivity 1 (presets 1 5 10 50); Step Size (off); Pickbox Size 4; Proxy Display (off); Use Selection
  Sets (off).
- Soft Proportional Modification: Mode XYZ (default) / NUV / Slide / Parallel / View; Falloff Type Exponential
  (default) / SmoothStep, Exponent 1.0; Proportionality Method Distance (default) / Diffusion / Volume; Auto
  Minimum Weight; Selection: Pick Type CV / Edge / Edge Loop / Face / Face Loop, Pick Method Box Pick (default) /
  Lasso / Paint / Selection Set; Control Options: Create History (on), Show Color Ramp. Workflow: "Pick the active
  CVs (CVs you directly manipulate)", Accept Active CVs; "Pick the passive CVs (follows the active CVs based on
  falloff)", Clear / Grow / Accept Passive CVs; then "Use LMB (X), MMB (Y), RMB (Z) to move active CVs ... Shift
  drag or Ctrl drag for precise control", buttons Preview Original / Revise Passive Selections. The surface gets
  history. CVs picked over the API count as active CVs but not as passive ones (a drag moved only the active CV),
  so the falloff law was not measured.
- Move CV Normal Options: Mouse sensitivity 0.0250 (only option). Not run (no surface; the MCP was disconnected).
- Rotational Scale Options: Type of input Scale (default) / Number Of Divisions (mo_rot_scale_input 1 = Scale).
- Place Tool Control (prompt "Select a single object to place."): From Origin, From Vector, From Plane, To Origin,
  To Vector, To Plane (x y z each, mm, greyed until an object is picked; defaults 0 0 1 cm in the prefs);
  Delete points when finished (on), Set Local Axis of From Object (on; label cut off after "From"), Keep original
  (off). Not run.

## Mouse buttons of Move / Rotate / Scale / Non-p Scale (Alias 2027.1 UI, 2026-12-14)

A test curve (a line, `AlCurve.create_line`) picked in the Perspective window, which had an orthographic camera
looking down (the window's camera `AlOrthographicCamera`; Alias applies the orthographic rules there), then real
drags of 100 px (full screen pixels) with each button; the dag node's translation / rotation / scale read over the
API after each drag.

- Move: left, a diagonal drag (+100, -100 px): x and y both +7.628 mm (free in the view plane); middle: x only;
  right: y only. As Surfcore.
- Rotate: left / middle / right turned X / Y / Z, 10.0 degrees per 100 px (6.0 for 60 px): 0.1 degree per pixel.
- Scale: left, 100 px to the right: x, y and z 1 -> 2.1891 (uniform); middle, 100 px to the right: x only
  (2.1891 -> 3.3782 -> 4.5672 for two drags: +1.1891 each, added, not multiplied); right, 100 px up: y only
  (+0.914). So Scale's middle / right buttons scale one view direction, as Non-p Scale's.
- Non-p Scale: left, diagonal (+100, -100 px): x +1.189 and y +0.808 (both view directions).

Not compared: the vertical rate (0.914 and
0.808 per 100 px in two drags, against 1.189 horizontally).

Perspective (the same day): a second Perspective window made over the API (`AlWindow().create(AlViewType.Perspective)`,
camera `Camera#2`, an `AlPerspectiveCamera`; deleted afterwards with `delete_object()`), a line at the origin picked,
100 px drags:
- Move: left (diagonal) x +168.554 mm only; middle y only (-140.151); right z only (+139.589): X / Y / Z.
- Scale: middle and right, 100 px to the right: x, y and z all 1 -> 4.8458 -> 8.6916 (uniform with every button;
  the rate in this view +3.85 per 100 px).
- Non-p Scale: left x only, middle y only, right z only.
- Rotate: left, 100 px: X 10.0 degrees.

