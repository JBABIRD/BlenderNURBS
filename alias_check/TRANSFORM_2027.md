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
  Surfcore since 2026-12-17 (transformcv.py): a tool with these settings. Built from Alias' help, not measured: Slide = an
  arrow on every hull leg of the picked CVs, the dragged one moves each picked CV along its own leg by one common distance;
  Project = press on a hull line, vector or plane, each CV goes to its own nearest point and along it with the mouse;
  Parallel = the direction only; View = the orthographic button rule in every view; NUV = one common distance along each
  CV's own direction; Mouse Sensitivity n = 1 / n of the mouse's way; Step Size = a click beside the CVs or an arrow key.
  Rotation and scale about the object's pivot (measured, see below; Surfcore's Rotate and Scale tools too since 2026-12-17).
  Step's default value (10 mm in Surfcore) is not read in Alias. Not built: Use Selection Sets, the puck (space bar).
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


## Transform CV, Rotate and Scale on several picked CVs (Alias 2027.1, 2026-12-17)

Numbers in transform_cv_2027.json. Plate: 4 x 4 CVs, degree 3, x = 10 i + 3 (j - 1.5) for i 1, 2 (x = 10 i for i 0, 3), y = 10 j, z 0 (mm).

5. ROTATE (and Scale). Transform CV > Rotate and the normal Rotate tool do the same: picked CVs turn about the OBJECT'S ROTATE PIVOT, not about the CVs' middle.
   Right drag of 100 px to the right = +10 degrees about Z (0.1 per px). Pivot (0,0,0): (8.5,10) -> (6.63438,11.32409), (18.5,10) -> (16.48246,13.06057). Pivot moved to
   (5,2,0): (7.05764,10.48623), (16.90572,12.22271); both tools exactly the same numbers. Transform CV > Scale takes the object's SCALE pivot: pivot (5,2,0), left
   drag of 50 px = factor 1.0500: (8.67515,10.40034), (19.17557,10.40034).
1. SLIDE. Every picked CV shows four arrows (towards its neighbours). The drag counts along the arrow in mm: both CVs move the SAME LENGTH (4.000 for a 150 px
   drag, also with CV (1,2) moved so that the legs are 10.44 and 8.35), each along its own leg in the same hull direction. Past the next CV they go STRAIGHT ON (14.003 mm each with legs of
   10.44 and a bent hull behind). With 18 mm CV (1,1) went 17.98 straight on, but (1,0) jumped to 43.12 on its line: one result, not repeated, looks like a fault of
   Alias.
   Prompt "Drag an arrow / Enter displacement or percentage displacement". "50%" typed: both CVs 5.22015 = half the leg of 10.44 from where they stood before
   the last drag, along the active arrow (white). Here both legs had the same length, so "own leg or the active one's" is open.
2. PROJECT. Prompt "Select/deselect CVs, OR select a vector/plane/hull line to project to." Each CV goes to ITS OWN NEAREST POINT on the line (in 3D, the line taken as infinite), and the drag is added
   for all. Line y 32, z -5 along X, drag 40 px: (8.5,10,0) -> (9.56458,32,-5), (18.5,10,0) -> (19.56458,32,-5) (40 px = 1.0646). Hull line (21.5,20,0) (24.5,30,13), drag
   (12,-38) px: both 1.69360 past their nearest points: the length along the line that goes with the mouse's way on the screen (1.0606 in the plane x 16.673 / 10.440).
   The place of the press on the line does not matter.
3. PARALLEL. The same press and drag on the hull line: both CVs + (0.30473,1.01575,1.32048) = the same 1.6936 along the line, without going onto it.
4. NUV. "Left mouse button - move along normal; Middle - along U direction; Right - along V direction." Left, 50 px right, CV (1,1) at z 15: (1,1) moves (-0.02065,0.00264,1.33057), (2,2)
   (0.15343,0.10356,1.31779): each along the SURFACE'S NORMAL AT THE SURFACE POINT NEAREST TO THE CV (checked to 5 decimals; not at the Greville point, not the hull's), same
   length 1.3307 = 50 px x mm per px. Middle, 50 px right, directly after: (1,1) (0.94518,-0.08814,0.00698), (2,2) (0.55159,-0.0035,-0.07168): different lengths 0.9493 and 0.5562,
   roughly along Su at the nearest point; law not found.
6. STEP SIZE. Checked, it shows Lock Step Size (off) and Step Size 0.1000 (mm). Mode XYZ:
   - Top, left click: 0.1 mm TOWARDS THE CLICK: click 2.57, -5.56 away: (+0.04187,-0.09081). Middle click to the right: +0.1 in X.
   - Arrow keys, Top and Perspective: up = +0.1 Y, right = +0.1 X.
   - Perspective: left click = X, right click = Z, 0.1 mm, towards the side of the click as seen on the screen (click left of the CV: -X, right of it: +X, below it with the right button: -Z). One click almost straight
     below the CV gave +X.
   - A drag is not stepped while Lock Step Size is off (100, 30 px: +2.66146, -0.79845).
Options are back at their defaults.

Surfcore since 2026-12-17: all of this but the typed Slide lengths and NUV along U / V (dP lies near Su at the nearest point but not on it; not Su x dt, not a hull leg,
not the two legs' mean). Scale's rate per pixel is open: 1.0500 for 50 px here, +1.189 for 100 px on the line above, +3.85 in perspective, +0.914 and +0.808 up: perhaps the
mouse's distance from the pivot after / before the drag (then the press was about 1000 px away here, 84 px there). Answered by SCALE_RATE_2027.md (request curves_12): the drag's length over the
object's size. With that rule the 50 px here (0.026615 mm per pixel, plate 30 x 30 mm) give 1.0489 for Alias' 1.0500; not exact, for picked CVs the size was not measured.
