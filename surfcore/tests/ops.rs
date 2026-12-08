// SPDX-License-Identifier: Apache-2.0
use surfcore::arc::circle_open;
use surfcore::curve::NurbsCurve;
use surfcore::ops::*;
use surfcore::surface::NurbsSurface;
use surfcore::vec3::Vec3;

fn v(x: f64, y: f64, z: f64) -> Vec3 { Vec3::new(x, y, z) }

fn wave() -> NurbsCurve {
    let pts: Vec<Vec3> = (0..7).map(|i| v(i as f64, (i as f64 * 0.9).sin(), 0.1 * i as f64)).collect();
    let k = surfcore::basis::clamped_uniform_knots(3, 7);
    NurbsCurve::new(3, k, pts, None).unwrap()
}

fn dev(a: &NurbsCurve, b: &NurbsCurve) -> f64 {
    (0..=200).map(|k| { let p = a.point(a.domain().0 + (a.domain().1 - a.domain().0) * k as f64 / 200.0); b.point(b.closest_param(p)).distance(p) }).fold(0.0, f64::max)
}

fn patch() -> NurbsSurface {
    let mut pts = Vec::new();
    for i in 0..5 { for j in 0..4 { pts.push(v(i as f64, j as f64, ((i * j) as f64 * 0.3).sin())); } }
    NurbsSurface::new(3, 3, surfcore::basis::clamped_uniform_knots(3, 5), surfcore::basis::clamped_uniform_knots(3, 4), 5, 4, pts, None).unwrap()
}

#[test]
fn split_and_join_keep_shape() {
    let c = wave();
    let (a, b) = curve_split(&c, 0.37).unwrap();
    assert!(dev(&a, &c) < 1e-10 && dev(&b, &c) < 1e-10);
    assert!(a.point(1.0 * a.domain().1).distance(c.point(0.37 * c.domain().1)) < 1e-10);
    let (j, gap) = curve_join(&a, &b.reversed()).unwrap();
    assert!(gap < 1e-10);
    assert!(dev(&j, &c) < 1e-9 && dev(&c, &j) < 1e-9);
}

#[test]
fn rebuild_and_fit() {
    let c = wave();
    let r = curve_rebuild(&c, 5, 4).unwrap();
    assert!(dev(&c, &r) < 5e-3, "{}", dev(&c, &r));
    assert_eq!(r.points.len(), 9);
}

#[test]
fn extend_continues_the_curve() {
    let c = wave();
    let e = curve_extend(&c, true, 1.0).unwrap();
    assert!(dev(&c, &e) < 1e-9);
    let gain = e.point(e.domain().1).distance(c.point(c.domain().1));
    assert!(gain > 0.8 && gain < 1.2, "{gain}");
    let s = curve_extend(&c, false, 0.5).unwrap();
    assert!(dev(&c, &s) < 1e-9);
}

#[test]
fn offset_of_circle_is_circle() {
    let c = circle_open(v(0.0, 0.0, 0.0), v(2.0, 0.0, 0.0), v(0.0, 0.0, 1.0), 6, 1).unwrap();
    let o = curve_offset(&c, 0.5, v(0.0, 0.0, 1.0)).unwrap();
    let r: Vec<f64> = (0..=50).map(|k| o.point(o.domain().0 + (o.domain().1 - o.domain().0) * k as f64 / 50.0).norm()).collect();
    let (lo, hi) = r.iter().fold((9.0f64, 0.0f64), |(a, b), &x| (a.min(x), b.max(x)));
    assert!((lo - 1.5).abs() < 1e-3 || (lo - 2.5).abs() < 1e-3, "{lo} {hi}");
    assert!(hi - lo < 2e-3, "{lo} {hi}");
}

#[test]
fn planarize_flattens() {
    let pts = vec![v(0.0, 0.0, 0.01), v(1.0, 0.0, -0.01), v(1.0, 1.0, 0.01), v(0.0, 1.0, -0.01)];
    let q = planarize(&pts);
    let (_, n) = best_plane(&q);
    assert!(n.z.abs() > 0.999);
    for p in q { assert!(p.z.abs() < 1e-9); }
}

#[test]
fn fillet_between_lines() {
    let a = NurbsCurve::bezier(vec![v(-5.0, 0.0, 0.0), v(5.0, 0.0, 0.0)]).unwrap();
    let b = NurbsCurve::bezier(vec![v(0.0, -5.0, 0.0), v(0.0, 5.0, 0.0)]).unwrap();
    let (arc, _, _) = curve_fillet(&a, &b, 1.0, v(0.0, 0.0, 1.0)).unwrap();
    let p0 = arc.point(arc.domain().0);
    let p1 = arc.point(arc.domain().1);
    // contact points lie on the lines, 1 from the corner
    assert!((p0.norm() - 1.0).abs() < 2e-2 && (p1.norm() - 1.0).abs() < 2e-2, "{p0:?} {p1:?}");
}

#[test]
fn surface_split_join_bezier() {
    let s = patch();
    let (a, b) = surface_split(&s, true, 0.4).unwrap();
    assert!(a.point(0.2, 0.5).distance(s.point(0.2, 0.5)) < 1e-10);
    let (j, gap) = surface_join(&a, &b).unwrap();
    assert!(gap < 1e-9);
    for &(u, w) in &[(0.1, 0.2), (0.5, 0.5), (0.9, 0.7)] {
        let p = j.point(u, w);
        let (_, _, d) = surface_closest(&s, p);
        assert!(d < 1e-6, "{d}");
    }
    let parts = surface_to_bezier(&s).unwrap();
    assert_eq!(parts.len(), 2 * 1);
}

#[test]
fn surface_offset_extend_rebuild() {
    let s = patch();
    let o = surface_offset(&s, 0.2).unwrap();
    let p = o.point(0.5, 0.5);
    let (_, _, d) = surface_closest(&s, p);
    assert!((d - 0.2).abs() < 2e-3, "{d}");
    let e = surface_extend(&s, "U1", 1.0).unwrap();
    let (_, _, d) = surface_closest(&e, s.point(0.7, 0.3));
    assert!(d < 1e-6, "{d}");
    let r = surface_rebuild(&s, 3, 3, 4, 4).unwrap();
    assert!(r.point(0.3, 0.6).distance(s.point(0.3, 0.6)) < 5e-3);
}

#[test]
fn surface_extend_as_alias() {
    // Alias 2027.1, Extend (Extrapolate) 20 mm on the U end: the rows reach x = 107.07107 (alias_check/EXTEND_2027.md)
    let z = [[0.0, 0.0, 0.0, 0.0], [0.0, 0.0, 0.0, 0.0], [0.0, 0.0, 0.0, 0.0], [0.0, 10.0, 20.0, 30.0]];
    let mut pts = Vec::new();
    for i in 0..4 {
        for j in 0..4 {
            pts.push(v(30.0 * i as f64, 30.0 * j as f64, z[i][j]));
        }
    }
    let s = NurbsSurface::bezier(4, 4, pts).unwrap();
    let e = surface_extend(&s, "U1", 20.0).unwrap();
    let last = e.points[(e.count_u - 1) * e.count_v + 3];
    assert!((last.x - 107.07107).abs() < 1e-4 && (last.z - 50.51381).abs() < 1e-4, "{last:?}");
}

#[test]
fn project_and_intersect() {
    let s = patch();
    let line = NurbsCurve::bezier(vec![v(0.2, 1.5, 5.0), v(3.8, 1.5, 5.0)]).unwrap();
    let (uv, pts) = project_curve(&line, &s, Some(v(0.0, 0.0, -1.0)), 30);
    assert_eq!(uv.len(), 30);
    for p in &pts { assert!((p.y - 1.5).abs() < 1e-6); }
    // plane z = 0.3 cuts the patch
    let plane = NurbsSurface::bezier(2, 2, vec![v(-1.0, -1.0, 0.3), v(-1.0, 4.0, 0.3), v(5.0, -1.0, 0.3), v(5.0, 4.0, 0.3)]).unwrap();
    let cuts = intersect_surfaces(&s, &plane, 24);
    assert!(!cuts.is_empty());
    for c in &cuts { for (p, _, _) in c { assert!((p.z - 0.3).abs() < 1e-6, "{}", p.z); } }
}

#[test]
fn step_reader_prototype() {
    let m = surfcore::step_read::read_step(include_str!("data_plate.stp")).unwrap();
    assert_eq!(m.faces.len(), 3, "{:?}", m.warnings);
    assert_eq!(m.unit_mm, 1.0);
    let plate = &m.faces[0];
    assert_eq!(plate.loops.len(), 2);
    // hole points sit at radius 2 around (5,5)
    for &(u, w) in &plate.loops[1] {
        let p = plate.surface.point(u, w);
        assert!(((p - v(5.0, 5.0, 0.0)).norm() - 2.0).abs() < 1e-6);
    }
    let wall = &m.faces[1];
    for &(u, w) in &wall.loops[0] {
        let p = wall.surface.point(u, w);
        assert!(((p.x * p.x + p.y * p.y).sqrt() - 3.0).abs() < 1e-6, "{p:?}");
    }
    let q = wall.surface.point(0.5, 0.5);
    assert!(((q.x * q.x + q.y * q.y).sqrt() - 3.0).abs() < 1e-9);
    assert!(m.faces[2].natural);
}

#[test]
fn insert_knot_keeps_surface() {
    let s = patch();
    let k = surface_insert_knot(&s, false, 0.3).unwrap();
    assert_eq!(k.count_v, s.count_v + 1);
    assert!(k.point(0.4, 0.6).distance(s.point(0.4, 0.6)) < 1e-12);
}
