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

## Geometry Type Instance (2026-12-21, AlCopyOptions.set_instance_copy(True))

The same curve, Number 2, Translation (10, 0, 5) mm, Rotation (30, 0, 45) deg, Scaling (2, 1, 0.5); pivots at the origin (a),
at (25, 3, -4) (b) and at the first CV (c).
- Alias puts the original into a new group that takes the original's name (`dupi_a`); the curve node itself is renamed `node`
  (`node#2`, `node#3` for the next originals). Each instance is a group `dupi_a#2`, `dupi_a#3` whose only child is that same
  curve node (is_instanced 1). The copy's transformation is on the instance group: translation i x T, rotation i x R,
  scale S^i, pivots moved along by i x T.
- The instances are placed by the same rule as copies (b: copy 1's first CV (16.331021, -20.757428, 1.232051) mm =
  c + R(30, 0, 45) S (P - c) + T, worked by hand).
- (c), the instances' CVs: #2 (20, 0, 5) (28.018411, 20.26586, 10) (52.230017, 24.338526, 4.665064) (64.194174, 40.65864, 9.330127);
  #3 (30, 0, 10) (25, 40, 18.660254) (33.582532, 80, 6.294873) (32.165064, 120, 11.25).
- CV 2 of the shared curve moved to (20, 10, 7): both instances follow (#2's CV 2 (29.255848, 19.028423, 13.031089),
  #3's (26.515544, 40, 19.535254)); moving the original's group would not move them (separate groups), moving the shared
  curve node would move all.

Surfcore (smoke test "Duplicate Object Instance as Alias"): its instances draw the original's display taken by Alias' maps within
1e-4 mm (float32 options), before and after the CV move, in metres and millimetres. Difference kept on purpose: Surfcore does not wrap the
original in a group or rename it to `node` (histories refer to objects by name); the instance is an object of its own.

Not recorded (the API's copy has no pick and no option window): what is picked afterwards, Group off.
