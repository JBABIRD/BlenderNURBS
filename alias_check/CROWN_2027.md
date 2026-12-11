# Crown Options: recorded in Alias 2027.1 over the MCP (2026-12-11)

Surface Fillet (AlToolSurfaceFillet), Section Type G0 Chamfer, Tangent Offset 10 mm (API radius 1.0 cm), Trim Off,
history off, flow Auto / Auto / Auto. Corner C of `fillet/chamfer_test.igs` built directly: floor bilinear
(3500..3800, 0..300, z 0), wall bilinear (x 3700, y 0..300, z -50..100). The chamfer runs from the floor contact
A = (3690, y, 0) to the wall contact B = (3700, y, 10): chord length L = 14.1421.

One section across (v), in the chord frame: along = fraction of L from A, across = distance from the chord toward
the corner (3700, y, 0) (Crown Flip: away from it). Every row along U has the same section (degree 5 x d, 1 span).

case | degree across | section CVs (along, across)
--- | --- | ---
Crown Off | 1 | (0, 0) (1, 0)
Proportional 0.1 | 2 | (0, 0) (0.5, 2.8284) (1, 0)
Absolute 3 | 2 | (0, 0) (0.5, 6) (1, 0)
Absolute 3, Flip | 2 | (0, 0) (0.5, -6) (1, 0)
Absolute 3, Shape 0.1 | 3 | (0, 0) (0.03333, 4) (0.96667, 4) (1, 0)
Absolute 3, Shape 0.25 | 3 | (0, 0) (0.08333, 4) (0.91667, 4) (1, 0)
Absolute 3, Shape 0.5 | 3 | (0, 0) (0.16667, 4) (0.83333, 4) (1, 0)
Absolute 3, Shape 0.75 | 3 | (0, 0) (0.25, 4) (0.75, 4) (1, 0)
Absolute 3, Shape 1.2 | 3 | (0, 0) (0.4, 4) (0.6, 4) (1, 0)
Absolute 3, Shape 1.5 / 2 / 3 / 6 | 3 | (0, 0) (0.5, 4) (0.5, 4) (1, 0)
Absolute 3, Position 0.5 | 2 | (0, 0) (0.75, 6) (1, 0)
Absolute 3, Position -0.5 | 2 | (0, 0) (0.25, 6) (1, 0)
Absolute 3, Position 0.9 | 2 | (0, 0) (0.95, 6) (1, 0)
Absolute 3, Position 1.0 | 2 | (0, 0) (1, 6) (1, 0)
Absolute 3, Shape 0.5, Position 0.5 | 3 | (0, 0) (0.25, 4) (0.91667, 4) (1, 0)
Absolute 3, Shape 0.5, Position -0.5 | 3 | (0, 0) (0.08333, 4) (0.75, 4) (1, 0)
Absolute 3, Shape 0.5, Position 1.0 | 3 | (0, 0) (0.33333, 4) (1, 4) (1, 0)
Absolute 3, Shape 2, Position 0.5 | 3 | (0, 0) (0.75, 4) (0.75, 4) (1, 0)

The rule (exact on every case above, to the 4-5 decimals printed):
- Height h: Absolute: the value; Proportional: value x L (0.1 x 14.1421 = 1.4142, middle CV 2h = 2.8284 off).
- Shape 1: degree 2, the middle CV at c = (1 + Position) / 2 of the chord, lifted 2h (the section's middle h off).
- Shape s != 1: degree 3, f = min(s / 3, 1/2); the CVs at 2 f c and c + (1 - 2 f)(1 - c), both lifted 4h/3.
- The lift is toward the corner (the side of the tangent lines' intersection); Flip: the other side.
- Position runs -1 .. 1 (the API's range; 1 puts the middle CV over the wall contact).

Surfcore before v0.278.0 used f = s / (2 s + 1) and made Shape 1 with a Position degree 3 (the same surface as
Alias' degree 2); since v0.278.0 it uses this rule.
