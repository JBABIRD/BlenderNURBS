// SPDX-License-Identifier: Apache-2.0
//! Extrude, Revolve, Skin, Square.
use surfcore::surfaces::*;
use surfcore::*;

fn arc_curve() -> NurbsCurve {
    arc_three_points(Vec3::new(10.0, 0.0, 0.0), Vec3::new(20.0, 0.0, 8.0), Vec3::new(30.0, 0.0, 0.0), 6, 1).unwrap()
}

#[test]
fn extrude_moves_the_profile() {
    let c = arc_curve();
    let s = extrude(&c, Vec3::new(0.0, 50.0, 0.0)).unwrap();
    for k in 0..=10 {
        let u = k as f64 / 10.0;
        let (a, b) = c.domain();
        let p = c.point(a + (b - a) * u);
        assert!(s.point(u, 0.0).distance(p) < 1e-12);
        assert!(s.point(u, 1.0).distance(p + Vec3::new(0.0, 50.0, 0.0)) < 1e-12);
    }
}

#[test]
fn revolve_alias_defaults_is_a_body_of_revolution() {
    // profile in the XZ plane, revolved 360 degrees about Z (Alias: degree 5, 1 span)
    let prof = NurbsCurve::new(3, vec![0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0],
        vec![Vec3::new(20.0, 0.0, 0.0), Vec3::new(30.0, 0.0, 10.0), Vec3::new(15.0, 0.0, 20.0), Vec3::new(10.0, 0.0, 30.0)], None).unwrap();
    let s = revolve(&prof, Vec3::ZERO, Vec3::new(0.0, 0.0, 1.0), 360.0, 5, 1).unwrap();
    assert_eq!((s.degree_v, s.count_v), (5, 6));
    let mut worst: f64 = 0.0;
    for i in 0..=20 {
        let u = i as f64 / 20.0;
        let p = prof.point(u);
        let r0 = (p.x * p.x + p.y * p.y).sqrt();
        for j in 0..=40 {
            let q = s.point(u, j as f64 / 40.0);
            worst = worst.max((((q.x * q.x + q.y * q.y).sqrt()) - r0).abs() / r0.max(1e-9));
            assert!((q.z - p.z).abs() < 1e-9, "height kept");
        }
    }
    println!("revolve 360, one degree-5 span: largest relative radius error {worst:e}");
    assert!(worst < 0.01);
    // 4 spans of degree 5 are far closer to round
    let s4 = revolve(&prof, Vec3::ZERO, Vec3::new(0.0, 0.0, 1.0), 360.0, 5, 4).unwrap();
    let q = s4.point(0.37, 0.123);
    let p = prof.point(0.37);
    let r0 = (p.x * p.x + p.y * p.y).sqrt();
    assert!(((q.x * q.x + q.y * q.y).sqrt() - r0).abs() / r0 < 1e-5);
}

#[test]
fn skin_two_and_three_curves() {
    let a = cv_curve(&[Vec3::new(0.0, 0.0, 0.0), Vec3::new(10.0, 0.0, 5.0), Vec3::new(20.0, 0.0, 0.0)], 2, Spacing::Uniform).unwrap();
    let b = cv_curve(&[Vec3::new(0.0, 20.0, 0.0), Vec3::new(7.0, 20.0, 3.0), Vec3::new(14.0, 20.0, 6.0), Vec3::new(20.0, 20.0, 0.0)], 3, Spacing::Uniform).unwrap();
    let c = cv_curve(&[Vec3::new(0.0, 40.0, 2.0), Vec3::new(20.0, 40.0, 2.0)], 1, Spacing::Uniform).unwrap();
    let s2 = skin(&[a.clone(), b.clone()]).unwrap();
    for k in 0..=10 {
        let u = k as f64 / 10.0;
        assert!(s2.point(u, 0.0).distance(a.point(u * 2.0 / 2.0 * a.domain().1)) < 1e-9);
        assert!(s2.point(u, 1.0).distance(b.point(u * b.domain().1)) < 1e-9);
    }
    let s3 = skin(&[a.clone(), b.clone(), c.clone()]).unwrap();
    assert_eq!(s3.degree_v, 2);
    for k in 0..=10 {
        let u = k as f64 / 10.0;
        assert!(s3.point(u, 0.0).distance(a.point(u * a.domain().1)) < 1e-9);
        assert!(s3.point(u, 1.0).distance(c.point(u * c.domain().1)) < 1e-9);
    }
    // the middle curve is interpolated somewhere in v: closest distance tiny along an iso
    let target = b.point(0.5 * b.domain().1);
    let best = (0..=2000).map(|j| s3.point(0.5, j as f64 / 2000.0).distance(target)).fold(f64::MAX, f64::min);
    assert!(best < 1e-2, "{best}");
}

#[test]
fn square_takes_curves_in_any_order_and_direction() {
    let b = cv_curve(&[Vec3::new(0.0, 0.0, 0.0), Vec3::new(10.0, 0.0, 3.0), Vec3::new(20.0, 0.0, 0.0)], 2, Spacing::Uniform).unwrap();
    let t = cv_curve(&[Vec3::new(20.0, 30.0, 1.0), Vec3::new(10.0, 30.0, 4.0), Vec3::new(0.0, 30.0, 1.0)], 2, Spacing::Uniform).unwrap(); // reversed
    let l = cv_curve(&[Vec3::new(0.0, 30.0, 1.0), Vec3::new(-2.0, 15.0, 0.0), Vec3::new(0.0, 0.0, 0.0)], 2, Spacing::Uniform).unwrap(); // reversed
    let r = cv_curve(&[Vec3::new(20.0, 0.0, 0.0), Vec3::new(23.0, 10.0, 0.0), Vec3::new(22.0, 20.0, 0.0), Vec3::new(20.0, 30.0, 1.0)], 3, Spacing::Uniform).unwrap();
    let (s, gap) = square(&[b.clone(), t.clone(), r.clone(), l.clone()], 3).unwrap();
    assert!(gap < 1e-12);
    assert_eq!((s.degree_u, s.degree_v), (3, 3));
    // every boundary is reproduced exactly
    for k in 0..=20 {
        let x = k as f64 / 20.0;
        assert!(s.point(x, 0.0).distance(b.point(x * b.domain().1)) < 1e-9, "bottom");
        assert!(s.point(x, 1.0).distance(t.point((1.0 - x) * t.domain().1)) < 1e-9, "top");
        assert!(s.point(0.0, x).distance(l.point((1.0 - x) * l.domain().1)) < 1e-9, "left");
        assert!(s.point(1.0, x).distance(r.point(x * r.domain().1)) < 1e-9, "right");
    }
}

#[test]
fn extrude_a_periodic_circle() {
    let c = circle_periodic(Vec3::ZERO, Vec3::new(10.0, 0.0, 0.0), Vec3::new(0.0, 0.0, 1.0), 5, 12).unwrap();
    let s = extrude(&c, Vec3::new(0.0, 0.0, 20.0)).unwrap();
    let (a, b) = c.domain();
    for k in 0..=30 {
        let u = k as f64 / 30.0;
        assert!(s.point(u, 0.5).distance(c.point(a + (b - a) * u) + Vec3::new(0.0, 0.0, 10.0)) < 1e-9);
    }
}

#[test]
fn curvature_kinds_on_a_cylinder_and_a_saddle() {
    use surfcore::surface::CurvatureKind as K;
    // z = (x^2 - y^2) / 200 over x, y -50..50 (exact quadratic Bezier): at the centre k = +-1/100
    let x = [2500.0, -2500.0, 2500.0];
    let pts: Vec<Vec3> = (0..3).flat_map(|i| (0..3).map(move |j| Vec3::new(-50.0 + 50.0 * i as f64, -50.0 + 50.0 * j as f64, (x[i] - x[j]) / 200.0))).collect();
    let s = surfcore::NurbsSurface::bezier(3, 3, pts).unwrap();
    let f = s.frame(0.5, 0.5);
    assert!((f.curvature(K::Gaussian) + 1e-4).abs() < 1e-12);
    assert!(f.curvature(K::Mean).abs() < 1e-12);
    assert!((f.curvature(K::PrincipalMax).abs() - 0.01).abs() < 1e-12);
    assert!((f.curvature(K::PrincipalMin).abs() - 0.01).abs() < 1e-12);
    // along u (x): bends up (+z); the normal du x dv = x x y = +z: positive
    assert!((f.curvature(K::U) - 0.01).abs() < 1e-12 && (f.curvature(K::V) + 0.01).abs() < 1e-12);
    assert!((f.curvature(K::Axis(0)) - 0.01).abs() < 1e-12 && (f.curvature(K::Axis(1)) + 0.01).abs() < 1e-12);
}
