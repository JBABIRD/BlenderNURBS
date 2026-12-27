# Curve Planarize: recorded in Alias 2027.0.1 (2026-11-11)

Option window: Default Projection Plane Best (default) / Axis / User Defined Plane / View; Lock Ends on;
Principal Plane XY / YZ / XZ (for Axis); Keep Originals on. Pick the curves, Go.
Read back in Windows > Information Window > Curve Geometry Info (first/last CV, start tangent, arc length).

Test 1, Top view, Keep Originals off, Best, Lock Ends: CV curve (520,250,0) (620,250,30) (720,350,-20)
(800,350,10), degree 3, 1 span. Result: first CV (520,250,0), last CV (800,350,10) (ends kept), start
tangent (0.9996, 0.0297, 0.0030), arc length 299.9086 (before: 302.66).

Test 2, same settings: (850,0,0) (880,100,30) (960,200,-20) (950,300,10). Result: first (850,0,0),
last (950,300,10), tangent (0.2849, 0.9580, 0.0319), arc length 319.6436.

Both are an orthogonal projection onto the plane through the two end CVs that contains the X axis
(normal X x (last - first)): test 1 normal (0, -0.0995, 0.995), test 2 (0, -0.0333, 0.9994). The
least-squares plane of the CVs (with or without the ends kept) is far off (tangent z 0.30), and so is
the plane through the ends closest to XY. Surfcore's rule: Best takes the principal plane the CVs spread
least across (XY here) and, with Lock Ends, turns it about its first axis (X for XY and XZ, Y for YZ)
until it holds both ends. Surfcore reproduces both tests to 4 decimals (tangent, ends, arc length
299.9087 / 319.6436).

Not recorded then: curves closest to YZ or XZ, Lock Ends off, Axis, View (all below), User Defined Plane.

## 2026-12-26: seven cases (planarize_2027.json), the rule replaced

- Best without Lock Ends: the least-squares plane of the CVs.
- Best with Lock Ends: the plane through both end CVs and the centroid of the CVs.
- Axis: the principal plane (XY / YZ / XZ) through the centroid. View: the plane through both ends that is seen edge on. Lock Ends is greyed in both.

Every CV within 2e-5 mm; the principal-plane rule above was up to 15 mm off. The two tests above follow the new rule as well.

## User Defined Plane (Alias 2027.1, 2026-12-27, planarize_plane_2027.json)

Lock Ends is greyed with it. Pick the curves, Go, then "Pick a construction plane to project onto". Every picked curve is projected square onto that
plane, its ends too (three curves, within 1e-6 mm). Surfcore before: a plane parallel to it through the CVs' middle, or (with Lock Ends) turned
until it held both ends (up to 80 mm off here, where the curves lay that far from the plane). Surfcore takes a construction plane picked with the
curves, else the one that is set.
