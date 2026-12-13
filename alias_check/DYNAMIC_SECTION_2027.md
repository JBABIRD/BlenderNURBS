# Dynamic Section: compared in Alias 2027.1 (2026-12-13, UI + MCP)

Test surface `dsTest` (built over the MCP, mm): bicubic Bezier, CVs x = 0 / 100 / 200 / 300, y = 0 / 66.67 / 133.33 / 200,
z rows (x fixed) [0 10 10 0] [20 60 50 15] [15 55 70 20] [0 10 20 5]; x and y are linear in u, v, so the exact section
height is known; the surface rises to 38.905 mm.

## Control window (Evaluate > Dynamic Section; it opens with the tool, the picked surfaces are taken)
Prompt: "Use manipulator to define sections or use mouse to select/unselect surfaces/meshes to examine."
- Sections: Number of Planes 1, Step Size 10.0000 (mm), Curvature Scale 1.0000, Curvature Samples 50, Persistent Sections
  off, Picked Plane None (greyed without construction planes).
- Visual Clip: Visual Clip off, Flip off (greyed), Clip Offset off / 100.0000 (greyed), Persistent Visual Clip off (greyed).
- Section Origin: Translate X / Y / Z (mm), Rotate X / Y / Z (deg); a reset button at the bottom.
- Buttons under the view: Curvature On (then labelled Curvature Off), Geom, Create Planes, Rotation Reset.
- Manipulator at the origin: red arrow (x), green arrow (y), blue square, rotation arc, yellow square at the centre.

## Results
- First start: Translate = the centre of the picked surface's CV bounding box (150, 100, 35); Rotate (0, 0, 0).
  On a later start Translate kept the last typed value (150, 100, 10) and Rotate was back to (0, 0, 0);
  Number of Planes kept its value (3).
- Rotate (0, 0, 0): the plane is horizontal (normal +Z) through Translate.
- Number of Planes n: planes at Translate + k * Step * normal, k = 0 .. n-1 (one side only): with Z 35 and n 3 only z = 35
  cut the surface; with Z 10: z = 10, 20, 30.
- Rotation: Rotate X 90 -> normal -Y (planes y = 100, 90, 80); X 90 + Z 90 -> +X (x = 150, 160, 170); Y 90 + Z 90 -> +Y
  (y = 100, 110, 120): R = Rz Ry Rx (X first; Blender Euler 'XYZ'), normal = R (0, 0, 1).
- Geom: a group `xsec_group` (then `xsec_group#2` ...) at the top of the stage with one curve per section piece, `xsec`,
  `xsec#2` ... (numbered across groups). Curves: degree 3, rational (weights 0.99..1), interior knots of multiplicity 3
  (separate cubic pieces, G1), parameter about the arc length in cm. Span counts: z = 35 loop 217 (292.5 mm long),
  z = 20 loop 622, z = 30 loop 316, z = 10 three open pieces 310 / 76 / 154; vertical planes (y = 80 .. 120, x = 150 .. 170)
  46 - 94.
- Accuracy (3000 samples per curve against the exact surface): horizontal sections |dz| <= 1.0e-5 mm; vertical sections 0
  (the section of this polynomial surface is a cubic, met exactly).
- z = 10 piece ends (on the surface edges): (83.67, 200, 10), (300, 171.196, 10), (215.006, 0, 10). z = 35 loop through
  (214.45971, 103.71444, 35). y = 100 section from (0, 100, 7.5) to (300, 100, 11.875).
- Curvature On: the live section turns magenta (combs not readable at Curvature Scale 1 in this view).
- Leaving the tool (Pick > Object) removes the live sections (Persistent Sections off).

Not compared: the manipulator drags, Create Planes, Persistent Sections, Visual Clip inside this tool, the comb length.
Alias' values restored afterwards (Number of Planes 1, Curvature Off); test objects deleted (stage back to 73 nodes).
