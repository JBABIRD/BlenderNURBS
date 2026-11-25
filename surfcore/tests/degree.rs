// SPDX-License-Identifier: Apache-2.0
//! Degree change: raising keeps the geometry exactly, lowering reports its deviation.
use surfcore::*;

fn ep_curve() -> NurbsCurve {
    let p = vec![
        Vec3::new(0.0, 0.0, 0.0),
        Vec3::new(30.0, 12.0, 0.0),
        Vec3::new(55.0, 10.0, 4.0),
        Vec3::new(80.0, -6.0, 9.0),
        Vec3::new(120.0, 0.0, 10.0),
    ];
    interpolate(&p, 3, Spacing::Chord).unwrap()
}

fn max_dev(a: &NurbsCurve, b: &NurbsCurve) -> f64 {
    surfcore::degree::curve_deviation(a, b)
}

#[test]
fn raising_a_bezier_keeps_one_span_and_the_shape() {
    let c = NurbsCurve::bezier(vec![
        Vec3::new(0.0, 0.0, 0.0),
        Vec3::new(10.0, 20.0, 0.0),
        Vec3::new(30.0, 25.0, 5.0),
        Vec3::new(50.0, 0.0, 0.0),
    ])
    .unwrap();
    for p in [4, 5, 7, 9] {
        let (e, dev) = curve_with_degree(&c, p).unwrap();
        assert_eq!(e.degree, p);
        assert_eq!(e.points.len(), p + 1, "still one span");
        assert!(dev < 1e-10, "degree {p}: deviation {dev}");
        assert!(max_dev(&c, &e) < 1e-10);
        assert!(e.points[0].distance(c.points[0]) < 1e-12 && e.points[p].distance(c.points[3]) < 1e-12);
    }
}

#[test]
fn raising_a_multi_span_curve_is_exact() {
    let c = ep_curve();
    for p in [4, 5, 7] {
        let (e, dev) = curve_with_degree(&c, p).unwrap();
        assert!(dev < 1e-9, "degree {p}: deviation {dev}");
        // continuity kept: the derivatives up to 2 agree at an interior knot
        let u = c.knots[4];
        let (da, db) = (c.derivatives(u, 2), e.derivatives(u, 2));
        for k in 0..3 {
            assert!((da[k] - db[k]).norm() < 1e-7 * (1.0 + da[k].norm()));
        }
    }
}

#[test]
fn lowering_reports_the_deviation_and_keeps_ends() {
    let c = ep_curve();
    let (e7, _) = curve_with_degree(&c, 7).unwrap();
    // back down to 3 on the same spans: the original is in that space, so it comes back
    let (e3, dev) = curve_with_degree(&e7, 3).unwrap();
    assert_eq!(e3.degree, 3);
    assert!(dev < 1e-6, "deviation {dev}");
    // a real reduction: cubic to quadratic is not exact
    let (q, dev2) = curve_with_degree(&c, 2).unwrap();
    assert!(dev2 > 1e-6);
    assert!(q.points[0].distance(c.points[0]) < 1e-12);
    assert!(q.points.last().unwrap().distance(*c.points.last().unwrap()) < 1e-12);
}

#[test]
fn surface_degree_change_per_direction() {
    let mut pts = Vec::new();
    for i in 0..4 {
        for j in 0..4 {
            let (x, y) = (i as f64 * 10.0, j as f64 * 10.0);
            pts.push(Vec3::new(x, y, 0.02 * (x - 15.0) * (y - 15.0) + 0.001 * x * x * y / 10.0));
        }
    }
    let s = NurbsSurface::bezier(4, 4, pts).unwrap();
    let (su, dev) = surface_with_degree(&s, true, 5).unwrap();
    assert_eq!((su.degree_u, su.degree_v, su.count_u, su.count_v), (5, 3, 6, 4));
    assert!(dev < 1e-10, "{dev}");
    let (sv, dev) = surface_with_degree(&su, false, 7).unwrap();
    assert_eq!((sv.degree_u, sv.degree_v, sv.count_u, sv.count_v), (5, 7, 6, 8));
    assert!(dev < 1e-10, "{dev}");
    let (back, dev) = surface_with_degree(&sv, false, 3).unwrap();
    assert_eq!(back.degree_v, 3);
    assert!(dev < 1e-8, "{dev}");
}

#[test]
fn rational_curve_raises_exactly() {
    let s = std::f64::consts::FRAC_1_SQRT_2;
    let arc = NurbsCurve::new(
        2,
        vec![0.0, 0.0, 0.0, 1.0, 1.0, 1.0],
        vec![Vec3::new(40.0, 0.0, 0.0), Vec3::new(40.0, 40.0, 0.0), Vec3::new(0.0, 40.0, 0.0)],
        Some(vec![1.0, s, 1.0]),
    )
    .unwrap();
    let (e, dev) = curve_with_degree(&arc, 3).unwrap();
    assert!(dev < 1e-10, "{dev}");
    for k in 0..=20 {
        let r = e.point(k as f64 / 20.0).norm();
        assert!((r - 40.0).abs() < 1e-9);
    }
}
