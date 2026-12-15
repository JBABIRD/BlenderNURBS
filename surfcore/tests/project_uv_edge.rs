// SPDX-License-Identifier: Apache-2.0
//! Closest point on a surface when it lies on an edge: the clamped Newton slides along the edge
//! (Gap Check, Alias 2027.1 case 4: the guide point (150.25, 700, 0) beside a tilted plate).
use surfcore::iges_read::project_uv;
use surfcore::surface::NurbsSurface;
use surfcore::vec3::Vec3;

#[test]
fn closest_point_on_an_edge() {
    // bilinear parallelogram: u = 0 edge (100.5, 500, 0) - (200.5, 700, 0), rising 9.95 over u
    let pts = vec![
        Vec3::new(100.5, 500.0, 0.0),
        Vec3::new(200.5, 700.0, 0.0),
        Vec3::new(200.0, 500.0, 9.95),
        Vec3::new(300.0, 700.0, 9.95),
    ];
    let s = NurbsSurface::bezier(2, 2, pts).unwrap();
    let q = Vec3::new(150.25, 700.0, 0.0);
    // exact: the foot on the u = 0 edge's line, t = (49.75 * 100 + 200 * 200) / 50000
    let t = (49.75 * 100.0 + 200.0 * 200.0) / 50000.0;
    let want = Vec3::new(100.5 + 100.0 * t, 500.0 + 200.0 * t, 0.0);
    for guess in [None, Some((0.9, 0.99)), Some((0.0, 1.0))] {
        let (u, v) = project_uv(&s, q, guess);
        let p = s.point(u, v);
        assert!(p.distance(want) < 1e-6, "guess {guess:?}: ({u}, {v}) -> {p:?}, want {want:?}");
    }
    // an interior foot is unchanged: a point above the plate's middle
    let mid = s.point(0.5, 0.5);
    let (du, dv) = {
        let d = s.derivs2(0.5, 0.5, 1);
        (d[1][0], d[0][1])
    };
    let n = du.cross(dv).normalized(1e-300).unwrap();
    let (u, v) = project_uv(&s, mid + n * 3.0, None);
    assert!((u - 0.5).abs() < 1e-9 && (v - 0.5).abs() < 1e-9, "interior: ({u}, {v})");
}
