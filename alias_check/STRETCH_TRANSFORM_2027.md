# Stretch and Transform Curve: recorded in Alias 2027.0.1 (2026-11-11)

Units mm, Top view, curves drawn with New CV Curve (typed CVs). Handle positions were typed on
the prompt line after clicking a handle ("x y z", absolute); CVs read in the Information Window.

## Stretch (Curve Edit > Modify > Stretch), option Parameter = Locked (default; other: Floating)

Picking a curve puts two handles at its ends (purple triangles under them). Buttons at the bottom
right: - Handles, + Handles, Tangent On. The prompt: "Select/move a handle, or select another curve
to stretch."

1. curve#2, degree 3, 1 span, CVs (0,0) (100,0) (200,100) (300,100). End handle -> (300,50,0):
   u1 = (100, -16.6667), u2 = (200, 66.6667 on screen), u3 = (300, 50). u0 unchanged.
2. curve#3, degree 3, 3 spans (uniform), CVs (0,200) (100,200) (200,300) (300,300) (400,200)
   (500,200). End handle -> (500,150,0): u3 = (300, 266.6667), u4 = (400, 155.5556), u5 = (500,150).
   Displacements -50 x (0, 1/9, 1/3, 2/3, 8/9, 1): the Greville abscissae / span count, not the CV
   index (that would give 0.6 / 0.8).
3. + Handles: a third handle at the parameter middle (x = 250 on screen). Middle handle ->
   (250,300,0): u3 = (300, 299.0741), u4 = (400, 169.4444), u5 unchanged. With the handle at
   y = 268.75 before the move (d = 31.25): u3 moved 28/27 d, u4 4/9 d = the blossom of the quadratic
   D(t) = 4 d t (1 - t) (t normalized). + Handles again: four handles at 1/3 and 2/3 of the parameter
   (x = 192 and 309.6 on screen; the curve gives 191.67 and 308.33). Maximum: degree + 1.

Rule (parameter Locked): new curve = old curve + D(t), D the polynomial through the handle
displacements at the handle parameters (degree = handles - 1 <= curve degree), exactly
representable, so each CV moves by the blossom of D at its knots. Surfcore: handles.stretch;
the three cases above reproduce Alias' CVs to 4 decimals.

## Transform Curve (Curve Edit > Modify > Transform Curve)

Options: Transform type Translate (default) / Rotate / Rotate_Scale; buttons at the bottom right
switch them. Picking a curve puts handles at its ends.

1. Rotate_Scale on curve#2 after the stretch (u0 (0,0), u1 (100,-16.6667), u2 (200,66.6667),
   u3 (300,50)). Start handle -> (0,-50,0): u0 = (0,-50), u1 = (105.4054, -50.9009), u3 = (300,50).
   = the similarity (rotation + uniform scale) about the other handle that takes the start to the
   typed point. Surfcore: identical to 4 decimals.
2. Rotate: a rotation circle (blue, dashed) about the other handle through the active one; the
   manipulator sits at the pivot. A typed "300 0 0" did not rotate it (the typed text is not a
   target point in this mode); not recorded further. Alias' help: Ctrl+Alt on a rail turns the
   curve about the first handle until the second handle meets the rail.

Not recorded: the tangent manipulator; Transform Curve Rotate onto a rail in
Alias (Surfcore computes the circle / rail intersection exactly); rational and periodic curves.

## Stretch, Parameter Floating (Alias 2027.1, 2026-12-09; rule not found)

Curve str_a, degree 3, 3 spans, knots 0 1 2 3, CVs (0,0) (10,0) (20,10) (150,40) (300,20) (310,0), Perspective
window, option Floating (restored to Locked afterwards).
1. End handle typed to (310,-30,0): CVs moved -30 x (0, 1/9, 1/3, 2/3, 8/9, 1) in y: the same as Locked.
2. Fresh curve, + Handles: the third handle is drawn at the parameter middle (t = 1.5, (89.375, 24.0625); the click
   on it maps to t = 1.4998 over AlWindow.map_to_world_space). Typed (100,40,0): CVs (0,0) (40.1559,13.65836)
   (90.36378,41.8695) (220.36378,71.8695) (330.1559,33.65836) (310,0).
3. Fresh curve, + Handles, typed (89.375,44.0625,0) (20 mm straight above the handle): CVs (0,0)
   (39.03864,17.38993) (87.75683,50.57651) (217.75683,80.57651) (329.03864,37.38993) (310,0).
In both the change is exactly c s (1 - s) (s = t / 3; the CV moves are its blossom, ratio 3/7 as with Locked), and
the new curve passes through the typed point, but at s = 0.335024 (test 2) and 0.306955 (test 3), not at the
handle's s = 0.5; c = (T - C(s)) / (s (1 - s)). So with Floating the parameter at which the curve meets the target
moves. Ruled out for that parameter: the handle's own, the point of the original nearest T (0.531), the least |c|
(0.531), the same arc-length fraction on the new curve (0.29 against 0.303 / 0.275), tangent conditions at s.
Surfcore builds Locked only.
