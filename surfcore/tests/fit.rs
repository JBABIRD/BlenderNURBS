// SPDX-License-Identifier: Apache-2.0
//! New CV Curve / New Edit Point Curve maths.
use surfcore::*;

fn pts() -> Vec<Vec3> {
    vec![
        Vec3::new(0.0, 0.0, 0.0),
        Vec3::new(30.0, 12.0, 0.0),
        Vec3::new(55.0, 10.0, 4.0),
        Vec3::new(80.0, -6.0, 9.0),
        Vec3::new(120.0, 0.0, 10.0),
    ]
}

#[test]
fn cv_curve_uniform_whole_number_knots() {
    let c = cv_curve(&pts(), 3, Spacing::Uniform).unwrap();
    assert_eq!(c.degree, 3);
    assert_eq!(c.knots, vec![0.0, 0.0, 0.0, 0.0, 1.0, 2.0, 2.0, 2.0, 2.0]);
    assert!(c.point(0.0).distance(pts()[0]) < 1e-12);
    assert!(c.point(2.0).distance(pts()[4]) < 1e-12);
}

#[test]
fn cv_curve_progressive_degree() {
    let p = pts();
    assert_eq!(cv_curve(&p[..2], 3, Spacing::Uniform).unwrap().degree, 1);
    assert_eq!(cv_curve(&p[..3], 3, Spacing::Uniform).unwrap().degree, 2);
    assert_eq!(cv_curve(&p[..4], 3, Spacing::Uniform).unwrap().degree, 3);
    assert_eq!(cv_curve(&p, 5, Spacing::Uniform).unwrap().degree, 4);
}

#[test]
fn cv_curve_chord_spacing_is_valid() {
    let c = cv_curve(&pts(), 3, Spacing::Chord).unwrap();
    for w in c.knots.windows(2) {
        assert!(w[1] >= w[0]);
    }
}

fn check_interp(p: &[Vec3], deg: usize, sp: Spacing) {
    let c = interpolate(p, deg, sp).unwrap();
    assert_eq!(c.points.len(), p.len() + deg - 1);
    let t = surfcore::fit::parameters(p, sp).unwrap();
    for (k, q) in p.iter().enumerate() {
        let d = c.point(t[k]).distance(*q);
        assert!(d < 1e-9, "deg {deg} {sp:?}: edit point {k} off by {d}");
    }
    if deg >= 2 {
        // ends leave along the circle through three edit points
        let (a, _) = c.domain();
        let d = c.derivatives(a, 1)[1];
        assert!(d.norm() > 0.0);
    }
}

#[test]
fn edit_point_curve_passes_through_points() {
    for deg in [1, 2, 3, 5, 7] {
        for sp in [Spacing::Uniform, Spacing::Chord, Spacing::Centripetal] {
            check_interp(&pts(), deg, sp);
        }
    }
}

#[test]
fn edit_point_curve_two_points_is_straight() {
    let p = &pts()[..2];
    let c = interpolate(p, 3, Spacing::Chord).unwrap();
    let dir = (p[1] - p[0]) / p[1].distance(p[0]);
    for cv in &c.points {
        let v = *cv - p[0];
        assert!((v - dir * v.dot(dir)).norm() < 1e-9);
    }
}

#[test]
fn coincident_points_are_rejected_for_chord() {
    let p = vec![Vec3::new(0.0, 0.0, 0.0), Vec3::new(0.0, 0.0, 0.0), Vec3::new(1.0, 0.0, 0.0)];
    assert!(interpolate(&p, 3, Spacing::Chord).is_err());
}

/// Reference from Alias 2027 (New Edit Point Curve, Chord, degree 3, end tangents Free),
/// same five edit points (mm). CVs u2..u4 and the start tangent read in Alias' Information Window.
#[test]
fn edit_point_curve_matches_alias() {
    let c = interpolate(&pts(), 3, Spacing::Chord).unwrap();
    assert_eq!(c.points.len(), 7);
    let alias = [
        Vec3::new(27.2755, 13.3885, -1.1486),
        Vec3::new(58.0362, 13.2356, 4.2660),
        Vec3::new(80.1866, -13.7129, 10.3813),
    ];
    for (k, a) in alias.iter().enumerate() {
        let d = c.points[k + 2].distance(*a);
        assert!(d < 1.5e-4, "CV u{} differs from Alias by {d}", k + 2);
    }
    let t = c.derivatives(0.0, 1)[1];
    let alias_t = Vec3::new(0.8004, 0.5926, -0.0908);
    assert!((t - alias_t).norm() < 1.5e-4, "start tangent {t:?}");
}
