// SPDX-License-Identifier: Apache-2.0
//! Keypoint arcs. Reference from Alias 2027 (Arc 3 Point, defaults degree 6, 1 span):
//! points (0,0,0), (60,40,0), (120,0,0) mm. Alias' CVs u1..u3 read in the Information Window:
//! (10.2914, 24.6994), (32.1302, 42.7467), (60, 49.0602); its largest radial error is about 7e-5 mm.
use surfcore::*;

fn radial_error(c: &NurbsCurve, center: Vec3, r: f64) -> f64 {
    let (a, b) = c.domain();
    (0..=2000).map(|k| ((c.point(a + (b - a) * k as f64 / 2000.0) - center).norm() - r).abs()).fold(0.0, f64::max)
}

#[test]
fn alias_reference_arc_is_matched_or_beaten() {
    let (a, b, cc) = (Vec3::new(0.0, 0.0, 0.0), Vec3::new(60.0, 40.0, 0.0), Vec3::new(120.0, 0.0, 0.0));
    let arc = arc_three_points(a, b, cc, 6, 1).unwrap();
    assert_eq!(arc.degree, 6);
    assert_eq!(arc.points.len(), 7);
    let center = Vec3::new(60.0, -25.0, 0.0);
    let err = radial_error(&arc, center, 65.0);
    assert!(err < 7e-5, "radial error {err} should not be worse than Alias' 7e-5 mm");
    assert!(arc.points[0].distance(a) < 1e-12 && arc.points[6].distance(cc) < 1e-12);
    // end tangents exact: P1 lies on the tangent at the start
    let t = (arc.points[1] - a) / (arc.points[1] - a).norm();
    let alias_dir = Vec3::new(25.0, 60.0, 0.0) / 65.0;
    assert!((t - alias_dir).norm() < 1e-9);
    // the arc runs through the middle point
    let (_, u) = (0, arc.closest_param(b));
    assert!(arc.point(u).distance(b) < 1e-6);
    // symmetric control points for a symmetric input
    assert!((arc.points[3].x - 60.0).abs() < 1e-6);
}

#[test]
fn arcs_in_space_and_more_spans() {
    let a = Vec3::new(10.0, 0.0, 5.0);
    let b = Vec3::new(0.0, 10.0, 5.0);
    let c = Vec3::new(-10.0, 0.0, 5.0);
    for (deg, spans, tol) in [(3, 2, 3e-3), (5, 1, 1e-3), (6, 1, 1e-4), (7, 1, 1e-6), (6, 2, 1e-7)] {
        let arc = arc_three_points(a, b, c, deg, spans).unwrap();
        let err = radial_error(&arc, Vec3::new(0.0, 0.0, 5.0), 10.0);
        assert!(err < tol, "degree {deg}, {spans} spans: radial error {err}");
        assert!(arc.points.iter().all(|p| (p.z - 5.0).abs() < 1e-12), "planar");
    }
    assert!(arc_three_points(a, Vec3::new(0.0, 0.0, 5.0), c, 6, 1).is_err());
}

/// Alias keypoint circle (defaults: degree 6, 1 span, open): centre (200,0,0), point (250,0,0) mm.
/// Alias: first/last CV (250,0,0), start tangent (0,1,0), arc length 314.1374 (true circle 314.1593).
#[test]
fn keypoint_circle_one_span() {
    let c = circle_open(Vec3::new(200.0, 0.0, 0.0), Vec3::new(250.0, 0.0, 0.0), Vec3::new(0.0, 0.0, 1.0), 6, 1).unwrap();
    assert_eq!((c.degree, c.points.len()), (6, 7));
    assert!(c.points[0].distance(Vec3::new(250.0, 0.0, 0.0)) < 1e-12);
    assert!(c.points[6].distance(Vec3::new(250.0, 0.0, 0.0)) < 1e-12);
    let d = c.derivatives(0.0, 1)[1];
    assert!((d / d.norm() - Vec3::new(0.0, 1.0, 0.0)).norm() < 1e-9);
    let err = radial_error(&c, Vec3::new(200.0, 0.0, 0.0), 50.0);
    println!("one-span degree-6 full circle: radial error {err}");
    assert!(err < 1.0, "radial error {err}");
}

/// Alias Curves > Circle (defaults: periodic, degree 5, 12 spans), placed at (400,0,0):
/// first stored CV (426.7778, 46.3804, 0), last (426.7778, -46.3804, 0), start tangent (0,-1,0).
#[test]
fn periodic_circle_matches_alias() {
    let c = circle_periodic(Vec3::new(400.0, 0.0, 0.0), Vec3::new(450.0, 0.0, 0.0), Vec3::new(0.0, 0.0, 1.0), 5, 12).unwrap();
    assert_eq!(c.points.len(), 17);
    assert!(c.points[0].distance(Vec3::new(426.7778, 46.3804, 0.0)) < 2e-4, "{:?}", c.points[0]);
    assert!(c.points[16].distance(Vec3::new(426.7778, -46.3804, 0.0)) < 2e-4, "{:?}", c.points[16]);
    let (a, _) = c.domain();
    assert!(c.point(a).distance(Vec3::new(450.0, 0.0, 0.0)) < 1e-9);
    let d = c.derivatives(a, 1)[1];
    assert!((d / d.norm() - Vec3::new(0.0, -1.0, 0.0)).norm() < 1e-9);
    // closed and smooth: start and end agree in position and first derivatives
    let (u0, u1) = c.domain();
    let (s, e) = (c.derivatives(u0, 2), c.derivatives(u1, 2));
    for k in 0..3 {
        assert!((s[k] - e[k]).norm() < 1e-9 * (1.0 + s[k].norm()));
    }
    let err = radial_error(&c, Vec3::new(400.0, 0.0, 0.0), 50.0);
    assert!(err < 1e-3, "radial error {err}");
}

#[test]
fn ellipse_passes_through_the_ellipse_at_the_knots() {
    let c = ellipse_periodic(Vec3::new(0.0, -200.0, 0.0), Vec3::new(60.0, -200.0, 0.0), Vec3::new(0.0, 0.0, 1.0), 0.5, 3, 36).unwrap();
    assert_eq!(c.points.len(), 39);
    let (u0, u1) = c.domain();
    assert!(c.point(u0).distance(Vec3::new(60.0, -200.0, 0.0)) < 1e-9, "{:?}", c.point(u0));
    let d = c.derivatives(u0, 1)[1];
    assert!((d / d.norm() - Vec3::new(0.0, -1.0, 0.0)).norm() < 1e-9, "clockwise like Alias");
    for k in 0..36 {
        let q = c.point(u0 + k as f64) - Vec3::new(0.0, -200.0, 0.0);
        let f = (q.x / 60.0).powi(2) + (q.y / 30.0).powi(2);
        assert!((f - 1.0).abs() < 1e-9, "knot {k}: {f}");
    }
    let (s, e) = (c.derivatives(u0, 2), c.derivatives(u1, 2));
    for k in 0..3 {
        assert!((s[k] - e[k]).norm() < 1e-9 * (1.0 + s[k].norm()));
    }
    // and a circle (ratio 1) gives Alias' periodic circle
    let circ = ellipse_periodic(Vec3::new(400.0, 0.0, 0.0), Vec3::new(450.0, 0.0, 0.0), Vec3::new(0.0, 0.0, 1.0), 1.0, 5, 12).unwrap();
    assert!(circ.points[0].distance(Vec3::new(426.7778, 46.3804, 0.0)) < 2e-4, "{:?}", circ.points[0]);
}
