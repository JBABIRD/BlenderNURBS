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

Not recorded: Stretch Floating and the tangent manipulator; Transform Curve Rotate onto a rail in
Alias (Surfcore computes the circle / rail intersection exactly); rational and periodic curves.
