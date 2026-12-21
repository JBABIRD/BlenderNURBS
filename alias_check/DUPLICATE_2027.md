# Edit > Duplicate > Object (Alias 2027.1 over the API, 2026-12-21)

`AlDagNode.copy_object(AlCopyOptions)`: set_num_copies, set_translation (Vec3, cm), set_rotation / set_scale (Point3, degrees /
factors). A degree 3 curve, one span, CVs (10, 0, 0) (20, 10, 0) (30, -5, 5) (40, 0, 10) mm. Options: 3 copies (2 for D / E),
Translation (10, 0, 5) mm, Rotation (30, 0, 45) deg, Scaling (2, 1, 0.5).

- The copies are named name#2, name#3, name#4 (copy_object returns the last one).
- Their nodes hold the transformation: copy i of an untransformed curve has rotation (30 i, 0, 45 i), scale (2^i, 1, 0.5^i).
- Rotate / scale pivot at the first CV (A), at the origin (B), at (25, 3, -4) (C): every copy's CVs =
  c + R(i x rotation) S^i (P - c) + i x translation, R Euler XYZ (X first), c the pivot. Equal to Surfcore's rule to 1e-6 mm.
- The original turned 10 / 20 / 0 deg and scaled 1 / 1.5 / 1 about the pivot (10, 0, 0) (E): copy i =
  c + R(i x rotation) Rn S^i Rn^T (P - c) + i x translation (Rn the original's rotation): **turned about the world axes, scaled in
  the object's own axes**, within 2e-6 mm. Copy nodes: rotation (41.567, 17.229, 55.314) = R(30, 0, 45) Rn, scale (2, 1.5, 0.5).
  Surfcore turned in the object's axes until 2026-12-21 (9.7 / 42.9 mm off for copies 1 / 2); fixed, smoke test
  "Duplicate Object as Alias".

Copies (mm), E: #2 (20, 0, 5) (23.320086, 24.518313, 8.581813) (47.19622, 26.521737, -9.814288) (55.970899, 46.14637, -9.198837);
#3 (30, 0, 10) (12.885734, 38.478572, 17.176444) (10.047643, 75.151006, -10.298824) (-3.32313, 113.605175, -9.740397).
The original's CVs in the world: (10, 0, 0) (20.287794, 14.772116, -0.972563) (30.032539, -8.254299, -3.437139) (41.55902, -1.736482, -1.006439).

Not recorded (the API's copy has no pick and no option window): what is picked afterwards, Group off, Geometry Type Instance.
