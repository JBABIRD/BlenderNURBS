# Surface Fillet: Construction Type and G0 Chamfer, recorded in Alias 2027.0.1 (2026-11-25)

Test parts (written by Surfcore's IGES writer, imported with File > Import > File):
- `fillet/chord_test.igs`: corner A: floor A (x 500..800, y 0..300, z 0) and wall A (x = 700, z -50..100),
  90 degrees; corner B: floor B (x 1500..1800) and wall B leaning from vertical at y = 0 to 30 degrees at
  y = 300 (top x = 1700 + 100 tan(lean), bottom 1700 - 50 tan(lean); CVs at y 0 / 100 / 200 / 300), so the
  corner opens from 90 to 120 degrees. All degree 3 x 1, 1 x 1 span.
- `fillet/chamfer_test.igs`: corner C, as corner A at x + 3000.

Picking: floor (set 1, pink), then wall (set 2, yellow), Build. The fillet goes into the corner above the
floor on the side of the larger floor part (as Surfcore).

## Options window (Surface Fillet Control)

- Construction Type: **Radius** (default), **Arc (Chord)**, **Existing Theoretical**, **Build Theoretical**.
- Section Type: G0 Chamfer, G1 Circular, G1 Tangent (default), G2 Curvature, G3 Curvature,
  G2 Curvature/Arc, Bias, Lead. With Arc (Chord) the Section Type stays (G1 Tangent by default).
- Radius construction, G1 Tangent: Variable Fillets, Specify Center radius, Center Radius 5, Form Factor 0.5,
  Crown Mode (greyed), Explicit Control.
- Arc (Chord): Variable Fillets, **Specify: Tangent length / Chordal length (default)**, **Chordal Length 10**
  (or Tangent Length 10), Form Factor 0.5, **Use Minimum Radius** (off), Crown Mode (greyed), Explicit Control.
  (So the stored option `chordal_type = 1` is Chordal length, `chord_distance = 1.0` cm = 10 mm.)
- Radius construction, G0 Chamfer: Variable Fillets, **Tangent Offset 10**, **Crown Mode Off** (enabled),
  Explicit Control.

## Results (CV bounding boxes, Information Window)

case | Alias | Surfcore 0.116.0
--- | --- | ---
A, Arc (Chord), G1 Tangent, Chordal length 10 | 5 x 5, 1 x 1; (692.9290, 0, 0) .. (700, 300, 7.0711) | 5 x 5, 1 x 1; (692.9289, 0, 0) .. (700, 300, 7.0711)
B, Arc (Chord), G1 Tangent, Chordal length 10 | 5 x 5, 1 x 1; (1692.9291, 0, 0) .. (1702.8868, 300.0009, 7.0711) | 5 x 5, 1 x 1; (1692.9289, -0.028, 0) .. (1702.8868, 300.0, 7.0711)
B, Arc (Chord), G1 Tangent, Tangent length 10 | 5 x 5, 1 x 1; (1690.0023, 0, 0) .. (1705.0001, 300.0025, 10.0001) | 5 x 5, 1 x 1; (1690.0016, -0.056, 0) .. (1705.0001, 300.0, 10.0001)
C, Radius, G0 Chamfer, Tangent Offset 10 | 5 x 1 (degree across 1), 1 x 1; (3690, 0, 0) .. (3700, 300, 10) | contacts 10 mm from the corner, degree 1 across (smoke test)

Corner B shows the rule: the contacts keep the width while the corner opens, the radius follows. At y = 300
(120 degrees) the chord 10 gives contacts 5.774 from the corner (wall contact x = 1700 + 5.774 sin 30 =
1702.887), at y = 0 (90 degrees) 7.071. Tangent length 10: the contacts stay 10 from the corner of the tangent
lines (wall contact x = 1700 + 10 sin 30 = 1705). The y ends differ by up to 0.06 mm (where the slanted end
lines are cut).

Not compared: the inner CVs of the G1 Tangent section under Arc (Chord) (the same Form Factor table is used
between the fixed contacts), Use Minimum Radius, Existing / Build Theoretical, Crown, G2 Curvature/Arc, Bias,
Lead, Arc (Chord) with several surfaces per side.
