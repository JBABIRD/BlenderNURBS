// SPDX-License-Identifier: Apache-2.0
//! Align tests. Every result is judged twice: by the crate's continuity
//! checker and by an independent finite-difference measurement that only
//! uses point evaluation (circle through three nearby points).

use surfcore::*;

fn tight() -> Tolerances {
    Tolerances { position: 1e-9, tangent_deg: 1e-6, curvature_rel: 1e-6, curvature_floor: 1e-9, g3_rel: 1e-5 }
}

fn master_curve() -> NurbsCurve {
    // rational quadratic arc followed by nothing: a quarter circle of radius 40, lifted in z
    let s = std::f64::consts::FRAC_1_SQRT_2;
    NurbsCurve::new(
        2,
        vec![0.0, 0.0, 0.0, 1.0, 1.0, 1.0],
        vec![Vec3::new(40.0, 0.0, 0.0), Vec3::new(40.0, 40.0, 5.0), Vec3::new(0.0, 40.0, 0.0)],
        Some(vec![1.0, s, 1.0]),
    )
    .unwrap()
}

fn slave_curve() -> NurbsCurve {
    // degree-5 Bezier starting near the master's end, wandering off
    NurbsCurve::bezier(vec![
        Vec3::new(-1.0, 41.0, 0.5),
        Vec3::new(-8.0, 42.0, 1.0),
        Vec3::new(-15.0, 39.0, 0.0),
        Vec3::new(-22.0, 35.0, -2.0),
        Vec3::new(-30.0, 33.0, -1.0),
        Vec3::new(-38.0, 34.0, 0.0),
    ])
    .unwrap()
}

/// Curvature from the circle through three points (independent of analytic derivatives).
fn circle_curvature(a: Vec3, b: Vec3, c: Vec3) -> f64 {
    let (ab, bc, ca) = (a.distance(b), b.distance(c), c.distance(a));
    let area2 = (b - a).cross(c - a).norm();
    2.0 * area2 / (ab * bc * ca)
}

#[test]
fn curve_align_reaches_each_level() {
    let m = master_curve();
    let s = slave_curve();
    for (level, expect) in [(Level::G0, Level::G0), (Level::G1, Level::G1), (Level::G2, Level::G2), (Level::G3, Level::G3)] {
        let opts = AlignOptions { continuity: level, ..Default::default() };
        let r = align_curve(&m, End::End, &s, End::Start, &opts).unwrap();
        let rep = curve_joint(&m, End::End, &r.result, End::Start, &tight());
        assert!(rep.level >= expect, "{level:?}: got {:?} ({rep:?})", rep.level);
        // far end untouched: points beyond the first k+1 keep their positions
        let k = level.order().unwrap();
        for i in (k + 1)..s.points.len() {
            assert_eq!(r.result.points[i], s.points[i], "{level:?} moved point {i}");
        }
        // the far end's own continuity depends on its last k+1 rows; they overlap when points < 2(k+1)
        assert_eq!(r.far_end_affected, s.points.len() < 2 * (k + 1));
    }
}

#[test]
fn curve_g2_confirmed_by_three_point_circles() {
    let m = master_curve();
    let s = slave_curve();
    let r = align_curve(&m, End::End, &s, End::Start, &AlignOptions::default()).unwrap().result;
    let h = 1e-4;
    let km = circle_curvature(m.point(1.0 - 2.0 * h), m.point(1.0 - h), m.point(1.0));
    let ks = circle_curvature(r.point(0.0), r.point(h), r.point(2.0 * h));
    assert!((km - 1.0 / 40.0).abs() / (1.0 / 40.0) < 0.05, "master arc curvature {km}");
    assert!((km - ks).abs() / km < 2e-3, "master {km} vs slave {ks}");
    // and before Align the curvatures clearly differ
    let ks0 = circle_curvature(s.point(0.0), s.point(h), s.point(2.0 * h));
    assert!((km - ks0).abs() / km > 0.1);
}

#[test]
fn curve_align_works_for_every_end_combination() {
    let m = master_curve();
    let s = slave_curve();
    for (me, se) in [(End::End, End::Start), (End::Start, End::Start), (End::End, End::End), (End::Start, End::End)] {
        let mm = if me == End::End { m.clone() } else { m.reversed() };
        let ss = if se == End::Start { s.clone() } else { s.reversed() };
        let r = align_curve(&mm, me, &ss, se, &AlignOptions { continuity: Level::G3, ..Default::default() }).unwrap();
        let rep = curve_joint(&mm, me, &r.result, se, &tight());
        assert_eq!(rep.level, Level::G3, "{me:?}/{se:?}: {rep:?}");
    }
}

#[test]
fn tangent_scale_and_explicit_betas_are_respected() {
    let m = master_curve();
    let s = slave_curve();
    let base = align_curve(&m, End::End, &s, End::Start, &AlignOptions::default()).unwrap();
    let opts = AlignOptions { tangent_scale: 2.0, beta2: Some(0.0), ..Default::default() };
    let r = align_curve(&m, End::End, &s, End::Start, &opts).unwrap();
    assert!((r.betas[0] - 2.0 * base.betas[0]).abs() < 1e-12);
    assert_eq!(r.betas[1], 0.0);
    let rep = curve_joint(&m, End::End, &r.result, End::Start, &tight());
    assert!(rep.level >= Level::G2);
}

#[test]
fn short_slave_reports_far_end_and_low_degree_is_rejected() {
    let m = master_curve();
    let cubic = NurbsCurve::bezier(vec![
        Vec3::new(0.0, 41.0, 0.0),
        Vec3::new(-10.0, 41.0, 0.0),
        Vec3::new(-20.0, 38.0, 0.0),
        Vec3::new(-30.0, 30.0, 0.0),
    ])
    .unwrap();
    let r = align_curve(&m, End::End, &cubic, End::Start, &AlignOptions { continuity: Level::G3, ..Default::default() }).unwrap();
    assert!(r.far_end_affected);
    assert_eq!(curve_joint(&m, End::End, &r.result, End::Start, &tight()).level, Level::G3);

    let quad = NurbsCurve::bezier(vec![Vec3::new(0.0, 41.0, 0.0), Vec3::new(-10.0, 41.0, 0.0), Vec3::new(-20.0, 38.0, 0.0)]).unwrap();
    assert!(align_curve(&m, End::End, &quad, End::Start, &AlignOptions { continuity: Level::G3, ..Default::default() }).is_err());
}

#[test]
fn curve_align_matches_alias_2027() {
    // alias_check/ALIGN_CURVE_2027.md: master 1 span, slave 3 spans, both degree 3
    let m = NurbsCurve::bezier(vec![Vec3::new(0.0, 0.0, 0.0), Vec3::new(30.0, 0.0, 0.0), Vec3::new(60.0, 10.0, 0.0), Vec3::new(90.0, 30.0, 0.0)]).unwrap();
    let knots = vec![0.0, 0.0, 0.0, 0.0, 1.0 / 3.0, 2.0 / 3.0, 1.0, 1.0, 1.0, 1.0];
    let pts = [(95.0, 40.0), (105.0, 55.0), (120.0, 65.0), (135.0, 70.0), (150.0, 72.0), (165.0, 72.0)];
    let s = NurbsCurve::new(3, knots, pts.iter().map(|&(x, y)| Vec3::new(x, y, 0.0)).collect(), None).unwrap();
    let alias = [(90.0, 30.0), (105.0, 40.0), (116.5385, 52.6923), (142.1006, 36.8491)];
    for (level, k) in [(Level::G1, 1), (Level::G2, 2), (Level::G3, 3)] {
        let r = align_curve(&m, End::End, &s, End::Start, &AlignOptions { continuity: level, ..Default::default() }).unwrap().result;
        for (i, &(x, y)) in alias.iter().enumerate().take(k + 1) {
            assert!(r.points[i].distance(Vec3::new(x, y, 0.0)) < 1e-4, "{level:?} u{i}: {:?}", r.points[i]);
        }
        for i in (k + 1)..6 {
            assert_eq!(r.points[i], s.points[i]);
        }
    }
}

fn bicubic_master() -> NurbsSurface {
    // 4x4 Bezier patch, x along u, y along v, crowned in z
    let mut pts = vec![];
    for i in 0..4 {
        for j in 0..4 {
            let (x, y) = (i as f64 * 20.0, j as f64 * 15.0);
            let z = 8.0 * (1.0 - ((x - 30.0) / 40.0).powi(2)) + 0.004 * y * y + 0.5 * (i as f64 - 1.5) * (j as f64) * 0.3;
            pts.push(Vec3::new(x, y, z));
        }
    }
    NurbsSurface::bezier(4, 4, pts).unwrap()
}

fn quintic_slave() -> NurbsSurface {
    // degree 3 along the shared edge (u), degree 5 across (v); starts near y = 45
    let mut pts = vec![];
    for i in 0..4 {
        for j in 0..6 {
            let (x, y) = (i as f64 * 20.0, 46.0 + j as f64 * 9.0);
            let z = 6.0 * (1.0 - ((x - 30.0) / 40.0).powi(2)) - 0.01 * (y - 46.0).powi(2) + 1.0;
            pts.push(Vec3::new(x, y, z));
        }
    }
    NurbsSurface::bezier(4, 6, pts).unwrap()
}

#[test]
fn surface_align_g2_and_g3_rows() {
    let m = bicubic_master();
    let s = quintic_slave();
    let before = surface_edge(&m, Edge::V1, &s, Edge::V0, 25, &tight());
    assert_eq!(before.level, Level::None);
    for level in [Level::G0, Level::G1, Level::G2] {
        let r = align_surface(&m, Edge::V1, &s, Edge::V0, &AlignOptions { continuity: level, ..Default::default() }).unwrap();
        let rep = surface_edge(&m, Edge::V1, &r.result, Edge::V0, 25, &tight());
        assert!(rep.level >= level, "{level:?}: {:?} gap {} angle {} crel {}", rep.level, rep.max_position_gap, rep.max_normal_angle_deg, rep.max_curvature_rel_diff);
        // rows beyond k stay where they were
        let k = level.order().unwrap();
        for i in 0..s.count_u {
            for j in (k + 1)..s.count_v {
                assert_eq!(r.result.cp(i, j), s.cp(i, j));
            }
        }
    }
    // G1 alone does not give G2 here (the slave's curvature differs)
    let g1 = align_surface(&m, Edge::V1, &s, Edge::V0, &AlignOptions { continuity: Level::G1, ..Default::default() }).unwrap();
    assert_eq!(surface_edge(&m, Edge::V1, &g1.result, Edge::V0, 25, &tight()).level, Level::G1);
    // G3 rows also keep G2 along the edge
    let g3 = align_surface(&m, Edge::V1, &s, Edge::V0, &AlignOptions { continuity: Level::G3, ..Default::default() }).unwrap();
    assert_eq!(surface_edge(&m, Edge::V1, &g3.result, Edge::V0, 25, &tight()).level, Level::G2);
}

#[test]
fn surface_align_handles_other_edges_and_reversed_boundaries() {
    let m = bicubic_master();
    let s = quintic_slave();
    // Present the same slave with its joint on U1, boundary running backwards.
    let s_rot = s.transposed().reversed_u().reversed_v();
    // after transpose: joint (orig V0) is U0; reversed_u moves it to U1; reversed_v flips the boundary direction
    let r = align_surface(&m, Edge::V1, &s_rot, Edge::U1, &AlignOptions::default()).unwrap();
    let rep = surface_edge(&m, Edge::V1, &r.result, Edge::U1, 25, &tight());
    assert_eq!(rep.level, Level::G2, "gap {} angle {} crel {}", rep.max_position_gap, rep.max_normal_angle_deg, rep.max_curvature_rel_diff);
    // same geometry as aligning the unrotated slave
    let direct = align_surface(&m, Edge::V1, &s, Edge::V0, &AlignOptions::default()).unwrap();
    for (u, v) in [(0.0, 0.0), (0.5, 0.2), (1.0, 0.7)] {
        let p = direct.result.point(u, v);
        // s_rot(a, b) = s(1 - b... ) mapping: transposed swaps, reversed flips
        let q = r.result.point(1.0 - v, 1.0 - u);
        assert!(p.distance(q) < 1e-9, "({u},{v}): {p:?} vs {q:?}");
    }
}

#[test]
fn higher_degree_slave_is_aligned_without_change_of_degree() {
    let m = bicubic_master();
    let mut pts = vec![];
    for i in 0..5 {
        for j in 0..6 {
            pts.push(Vec3::new(i as f64 * 15.0, 46.0 + j as f64 * 9.0, 0.0));
        }
    }
    let s = NurbsSurface::bezier(5, 6, pts).unwrap(); // degree 4 along the edge, the master has 3
    // the master copy is raised to 4 (exact), so the slave keeps its degree and meets the master exactly
    let r = align_surface(&m, Edge::V1, &s, Edge::V0, &AlignOptions::default()).unwrap();
    assert_eq!((r.result.degree_u, r.result.count_u), (4, 5));
    assert!(surface_edge(&m, Edge::V1, &r.result, Edge::V0, 25, &tight()).level >= Level::G2);
}

#[test]
fn blend_curve_meets_both_curves() {
    let a = NurbsCurve::bezier(vec![Vec3::new(0.0, 0.0, 0.0), Vec3::new(10.0, 5.0, 0.0), Vec3::new(20.0, 6.0, 1.0), Vec3::new(30.0, 2.0, 0.0)]).unwrap();
    let b = NurbsCurve::bezier(vec![Vec3::new(60.0, 10.0, 0.0), Vec3::new(55.0, 20.0, 2.0), Vec3::new(50.0, 30.0, 0.0), Vec3::new(52.0, 40.0, 0.0)]).unwrap();
    for (la, lb) in [(Level::G0, Level::G0), (Level::G1, Level::G2), (Level::G2, Level::G2), (Level::G3, Level::G2)] {
        let c = blend_curve(&a, End::End, &b, End::Start, la, lb, 1.0, 1.0).unwrap();
        assert_eq!(c.degree, (la.order().unwrap() + lb.order().unwrap() + 1).max(3));
        let ja = curve_joint(&a, End::End, &c, End::Start, &tight());
        let jb = curve_joint(&c, End::End, &b, End::Start, &tight());
        assert!(ja.level >= la, "{la:?}/{lb:?} start: {ja:?}");
        assert!(jb.level >= lb, "{la:?}/{lb:?} end: {jb:?}");
    }
    assert!(blend_curve(&a, End::End, &a, End::End, Level::G1, Level::G1, 1.0, 1.0).is_err());
}

/// Three crowned faces of a box corner (top, +x side, +y side), each a bicubic
/// Bezier stopping `r` short of the box edges, as used for the ball-corner case.
pub fn corner_faces(r: f64, crown: f64) -> (NurbsSurface, NurbsSurface, NurbsSurface) {
    let e = 1.0 - r;
    let face = |f: &dyn Fn(f64, f64) -> Vec3| {
        let mut pts = vec![];
        for i in 0..4 {
            for j in 0..4 {
                pts.push(f(i as f64 / 3.0, j as f64 / 3.0));
            }
        }
        NurbsSurface::bezier(4, 4, pts).unwrap()
    };
    let bump = |s: f64, t: f64| crown * 16.0 * s * (1.0 - s) * t * (1.0 - t);
    let lerp = |s: f64| -1.0 + (e + 1.0) * s;
    // top z = 1: u along x, v along y
    let top = face(&|s, t| Vec3::new(lerp(s), lerp(t), 1.0 + bump(s, t)));
    // side x = 1: u along z, v along y
    let sx = face(&|s, t| Vec3::new(1.0 + bump(s, t), lerp(t), lerp(s)));
    // side y = 1: u along x, v along z
    let sy = face(&|s, t| Vec3::new(lerp(s), 1.0 + bump(s, t), lerp(t)));
    (top, sx, sy)
}

#[test]
fn blend_surface_box_edges_are_g2() {
    let (top, sx, sy) = corner_faces(0.25, 0.08);
    // top x-max edge (U1) to side-x z-max edge (U1)
    for (a, ea, b, eb) in [(&top, Edge::U1, &sx, Edge::U1), (&top, Edge::V1, &sy, Edge::V1), (&sx, Edge::V1, &sy, Edge::U1)] {
        let bl = blend_surface(a, ea, b, eb, Level::G2, Level::G2, 1.0, 1.0).unwrap();
        assert_eq!(bl.degree_v, 5);
        let ra = surface_edge(a, ea, &bl, Edge::V0, 25, &tight());
        let rb = surface_edge(b, eb, &bl, Edge::V1, 25, &tight());
        assert_eq!(ra.level, Level::G2, "side a: gap {} angle {} crel {}", ra.max_position_gap, ra.max_normal_angle_deg, ra.max_curvature_rel_diff);
        assert_eq!(rb.level, Level::G2, "side b: gap {} angle {} crel {}", rb.max_position_gap, rb.max_normal_angle_deg, rb.max_curvature_rel_diff);
    }
}

/// Freeform Blend recorded in Alias 2027.1 (alias_check/FREEFORM_BLEND_2027.md), G1 / G1 defaults: a floor
/// (edge x = 100, straight or bulging 15 mm, degree 3) and a step at z 40 with a slanted edge. Alias' CVs
/// were read exactly over its API.
#[test]
fn freeform_blend_like_alias() {
    let p = |x: f64, y: f64, z: f64| Vec3::new(x, y, z);
    let step = |y0: f64| {
        NurbsSurface::new(1, 1, vec![0., 0., 1., 1.], vec![0., 0., 1., 1.], 2, 2,
                          vec![p(160., y0, 40.), p(180., y0 + 200., 40.), p(260., y0, 40.), p(280., y0 + 200., 40.)], None).unwrap()
    };
    let check = |bl: &NurbsSurface, want: &[[f64; 3]], nu: usize| {
        assert_eq!((bl.degree_v, bl.count_u, bl.count_v), (3, nu, 4));
        for i in 0..nu {
            for j in 0..4 {
                let (g, w) = (bl.cp(i, j), want[i * 4 + j]);
                assert!(g.distance(p(w[0], w[1], w[2])) < 1e-6, "CV {i},{j}: {g:?} vs {w:?}");
            }
        }
    };
    // straight edges: degree 2 along, the tangent length a third of the chord at each end, linear between
    let floor = NurbsSurface::new(1, 1, vec![0., 0., 1., 1.], vec![0., 0., 1., 1.], 2, 2,
                                  vec![p(0., 0., 0.), p(0., 200., 0.), p(100., 0., 0.), p(100., 200., 0.)], None).unwrap();
    let bl = blend_surface(&floor, Edge::U1, &step(0.), Edge::U0, Level::G1, Level::G1, 1.0, 1.0).unwrap();
    assert_eq!(bl.degree_u, 2);
    check(&bl, &[[100., 0., 0.], [124.0370085, 0., 0.], [135.9629915, 0., 40.], [160., 0., 40.],
                 [100., 100., 0.], [126.9256241, 100., 0.], [143.0743759, 100., 40.], [170., 100., 40.],
                 [100., 200., 0.], [129.8142397, 200., 0.], [150.1857603, 200., 40.], [180., 200., 40.]], 3);
    // bulging floor edge (degree 3): b1 runs with the chord length along the edge's control polygon
    let b = [0., 15., 15., 0.];
    let mut pts = vec![];
    for x in [0., 100.] {
        for (j, bj) in b.iter().enumerate() {
            pts.push(p(if x > 0. { x + bj } else { 0. }, 400. + 200. * j as f64 / 3., 0.));
        }
    }
    let floor = NurbsSurface::new(1, 3, vec![0., 0., 1., 1.], vec![0., 0., 0., 0., 1., 1., 1., 1.], 2, 4, pts, None).unwrap();
    let bl = blend_surface(&floor, Edge::U1, &step(400.), Edge::U0, Level::G1, Level::G1, 1.0, 1.0).unwrap();
    assert_eq!(bl.degree_u, 3);
    let y = |j: f64| 400. + 200. * j / 3.;
    check(&bl, &[[100., y(0.), 0.], [124.0370085, y(0.), 0.], [135.9629915, y(0.), 40.], [160., y(0.), 40.],
                 [115., y(1.), 0.], [144.8753176, y(1.), 0.], [140.7039144, y(1.), 40.], [166.6666667, y(1.), 40.],
                 [115., y(2.), 0.], [147.0536179, y(2.), 0.], [145.4448374, y(2.), 40.], [173.3333333, y(2.), 40.],
                 [100., y(3.), 0.], [129.8142397, y(3.), 0.], [150.1857603, y(3.), 40.], [180., y(3.), 40.]], 4);
}

/// Freeform Blend between edges whose tangents are not parallel (Alias 2027.1, alias_check/FREEFORM_BLEND_2027.md): the handles of
/// an arc at the ends when both tangents point towards the other edge, a third of the chord when one points away.
#[test]
fn freeform_blend_arc_like_alias() {
    let k = vec![0., 0., 0., 0., 1., 1., 1., 1.];
    let plate = |x0: f64, f: &dyn Fn(f64, f64) -> f64| {
        let mut pts = vec![];
        for i in 0..4 {
            for j in 0..4 {
                let (u, v) = (i as f64 / 3., j as f64 / 3.);
                pts.push(Vec3::new(x0 + 100. * u, 150. + 100. * v, f(u, v)));
            }
        }
        NurbsSurface::new(3, 3, k.clone(), k.clone(), 4, 4, pts, None).unwrap()
    };
    let a = plate(60., &|u, v| 60. * u * (1. - u) + 20. * v * v - 12. * u * v);
    let b = plate(200., &|u, v| 12. + 34. * u - 10. * u * u + 36. * v * (1. - v));
    let check = |ea: Edge, tol: f64, want: [[f64; 3]; 8]| {
        let bl = blend_surface_arc(&a, ea, &b, Edge::U0, Level::G1, Level::G1, 1.0, 1.0, TangentLaw::Alias).unwrap();
        assert_eq!((bl.degree_u, bl.degree_v, bl.count_u, bl.count_v), (3, 3, 4, 4));
        for i in 0..4 {
            for j in 0..2 {
                let (g, w) = (bl.cp(i, j + 1), want[i * 2 + j]);
                assert!(g.distance(Vec3::new(w[0], w[1], w[2])) < if i % 3 == 0 { 2e-5 } else { tol }, "CV {i},{j}: {g:?} vs {w:?}");
            }
        }
    };
    check(Edge::U1, 0.015, [[173.30341, 150., -5.32137], [186.30145, 150., 7.79911], [172.98287, 183.33371, -7.50309], [186.43321, 183.33333, 15.83952],
                     [172.66638, 216.66793, -5.20341], [186.56134, 216.66667, 15.87881], [172.34878, 250., 1.57864], [186.6931, 250., 7.91922]]);
    check(Edge::U0, 0.06, [[16.51221, 150., -17.39512], [155.22054, 150., -1.73237], [15.64477, 183.3336, -13.76453], [154.9502, 183.3336, 6.18468],
                     [15.68797, 216.6664, -5.30637], [155.54553, 216.6664, 6.36725], [14.98837, 250., 7.39674], [155.31135, 250., -1.70452]]);
    // edges that share a corner: no chord there, the other end as long as an arc's handles
    let flat = |x0: f64, open: f64, h: f64| {
        let q = |x: f64, y: f64, z: f64| Vec3::new(x, y, z);
        NurbsSurface::new(1, 1, vec![0., 0., 1., 1.], vec![0., 0., 1., 1.], 2, 2,
                          vec![q(x0, 0., 0.), q(x0 + open, 100., 0.), q(x0 + 50. * open.signum(), 0., h), q(x0 + open + 50. * open.signum(), 100., h)], None).unwrap()
    };
    for law in [TangentLaw::Alias, TangentLaw::AliasAlong] {
        let bl = blend_surface_arc(&flat(0., -20., -20.), Edge::U0, &flat(0., 20., -20.), Edge::U0, Level::G1, Level::G1, 1., 1., law).unwrap();
        let far = (0..bl.count_u).map(|i| (bl.cp(i, 0).distance(bl.cp(i, 3)), bl.cp(i, 0).distance(bl.cp(i, 1)))).collect::<Vec<_>>();
        let (near, wide) = (far.iter().map(|x| x.1).fold(1e9, f64::min), far.iter().cloned().fold((0., 0.), |a, b| if b.0 > a.0 { b } else { a }));
        let turn = 2. * (20f64 / 50.).atan();
        assert!(near < 1e-9 && (wide.1 - 40. / 3. / (turn / 4.).cos().powi(2)).abs() < 1e-6, "{law:?}: {far:?}");
    }
}

/// Blends between lines recorded in Alias 2027 (alias_check/BLEND_CURVE_2027.md): G2/G2, degree 5.
/// Alias' CVs were read off the screen (about +-0.5 mm); the Relaxed G2 energy gets all within 0.7 mm.
#[test]
fn blend_curve_relaxed_like_alias() {
    let line = |a: [f64; 2], b: [f64; 2]| NurbsCurve::bezier(vec![Vec3::new(a[0], a[1], 0.0), Vec3::new(b[0], b[1], 0.0)]).unwrap();
    let s = 0.5f64.sqrt();
    let cases: Vec<(NurbsCurve, NurbsCurve, Vec<[f64; 2]>)> = vec![
        (line([150., -150.], [250., -150.]), line([350., -50.], [450., -50.]),
         vec![[250., -150.], [270., -150.], [290., -150.], [310., -50.], [330., -50.], [350., -50.]]),
        (line([500., -150.], [600., -150.]), line([750., -50.], [750., 50.]),
         vec![[600., -150.], [659.9, -150.], [707.3, -150.], [750., -122.4], [750., -89.6], [750., -50.]]),
        (line([500., 150.], [600., 150.]), line([650., 250.], [650., 350.]),
         vec![[600., 150.], [620.3, 150.], [636.5, 150.], [650., 178.1], [650., 209.9], [650., 250.]]),
        (line([850., -500.], [950., -500.]), line([1050., -400.], [1050. + 100. * s, -400. + 100. * s]),
         vec![[950., -500.], [950., -500.], [959.6, -500.], [978.7, -471.1], [1009.9, -440.], [1050., -400.]]),
        (line([850., -650.], [950., -650.]), line([1010., -530.], [1110., -530.]),
         vec![[950., -650.], [961.7, -650.], [973.7, -650.], [986., -530.], [998., -530.], [1010., -530.]]),
        (NurbsCurve::bezier(vec![Vec3::new(800., -480., 0.), Vec3::new(850., -480., 0.), Vec3::new(900., -460., 0.), Vec3::new(930., -430., 0.)]).unwrap(),
         line([990., -340.], [990., -310.]),
         vec![[930., -430.], [953.7, -406.0], [966.0, -377.7], [990., -365.7], [990., -351.7], [990., -340.]]),
    ];
    for (k, (a, b, alias)) in cases.iter().enumerate() {
        let c = blend_curve(a, End::End, b, End::Start, Level::G2, Level::G2, 1.0, 1.0).unwrap();
        assert_eq!(c.degree, 5);
        for (i, (p, q)) in c.points.iter().zip(alias).enumerate() {
            let d = ((p.x - q[0]).powi(2) + (p.y - q[1]).powi(2)).sqrt();
            let lim = 0.7; // read off the screen to about +-0.5 mm
            assert!(d <= lim, "case {}: CV {i} {:?} vs Alias {:?} ({d:.2} mm)", k + 1, p, q);
        }
    }
}

/// Blends read exactly over Alias 2027.1's Python API (alias_check/BLEND_CURVE_2027.md), G2 / G2, degree 5:
/// between lines at corners, parallel and near-parallel, in space, and from curved ends. Within 1e-3 mm.
#[test]
fn blend_curve_relaxed_exact_alias() {
    let v = |x: f64, y: f64| Vec3::new(x, y, 0.0);
    let p2 = |q: &[[f64; 2]]| q.iter().map(|p| v(p[0], p[1])).collect::<Vec<_>>();
    let mut cases: Vec<(Vec<Vec3>, Vec<Vec3>, Vec<Vec3>)> = vec![
        (p2(&[[500., -150.], [600., -150.]]), p2(&[[750., -50.], [750., 50.]]),
         p2(&[[600., -150.], [659.981609, -150.], [707.911256, -150.], [750., -121.940837], [750., -89.98774], [750., -50.]])),
        (p2(&[[0., 0.], [100., 0.]]), p2(&[[200., 100.], [300., 100.]]),
         p2(&[[100., 0.], [120.000164, 0.], [140.000129, 0.], [159.999871, 100.], [179.999836, 100.], [200., 100.]])),
        (p2(&[[330., 0.], [380., 0.]]), p2(&[[405., 50.], [405., 100.]]),
         p2(&[[380., 0.], [389.996935, 0.], [397.985209, 0.], [405., 14.029581], [405., 30.00613], [405., 50.]])),
        (p2(&[[430., 0.], [480., 0.], [530., 20.], [560., 50.]]), p2(&[[620., 140.], [620., 170.]]),
         p2(&[[560., 50.], [583.985112, 73.985112], [596.21402, 102.194175], [620., 114.383579], [620., 127.981049], [620., 140.]])),
        (p2(&[[0., 0.], [100., 0.]]), p2(&[[240., 69.282032], [265., 112.583302]]),
         p2(&[[100., 0.], [139.992777, 0.], [175.356084, 0.], [208.979619, 15.553156], [223.99987, 41.568995], [240., 69.282032]])),
        (p2(&[[330., 0.], [400., 0.]]), p2(&[[470., 51.961524], [445., 95.262794]]),
         p2(&[[400., 0.], [439.969295, 0.], [468.527604, 0.], [488.997486, 19.056914], [481.985421, 31.202166], [470., 51.961524]])),
        (p2(&[[430., 0.], [480., 0.], [530., 10.], [560., 10.]]), p2(&[[620., 60.], [620., 100.]]),
         p2(&[[560., 10.], [583.992644, 10.], [603.164502, 4.669936], [620., 22.987876], [620., 40.00613], [620., 60.]])),
    ];
    cases.extend(vec![
        (vec![Vec3::new(60.0, 100.0, 0.0), Vec3::new(120.0, 100.0, 0.0)], vec![Vec3::new(225.51540484651923, 150.48143233172596, 20.995276048779488), Vec3::new(178.78861606239317, 188.0992394265077, 19.767351253257004)], vec![Vec3::new(120.0, 100.0, 0.0), Vec3::new(186.796736, 100.0, -0.0), Vec3::new(232.17201, 100.0, -0.0), Vec3::new(259.128099, 123.421241, 21.878578), Vec3::new(250.134411, 130.661688, 21.642234), Vec3::new(225.515405, 150.481432, 20.995276)]),
        (vec![Vec3::new(60.0, 100.0, 0.0), Vec3::new(120.0, 100.0, 0.0)], vec![Vec3::new(213.89986466616392, 182.54929774440825, -30.000969506800175), Vec3::new(230.57729780768773, 224.7797529227408, 9.22213438925639)], vec![Vec3::new(120.0, 100.0, 0.0), Vec3::new(152.913615, 100.0, 0.0), Vec3::new(180.211465, 100.0, 0.0), Vec3::new(204.960532, 159.913196, -51.02509), Vec3::new(209.262127, 170.805659, -40.90831), Vec3::new(213.899865, 182.549298, -30.00097)]),
        (vec![Vec3::new(60.0, 100.0, 0.0), Vec3::new(120.0, 100.0, 0.0)], vec![Vec3::new(197.4982912093401, 130.95685665495694, 7.230311371386051), Vec3::new(174.1825844784932, 121.95320383708219, 61.77673247833235)], vec![Vec3::new(120.0, 100.0, 0.0), Vec3::new(151.338875, 100.0, -0.0), Vec3::new(176.073091, 100.0, -0.0), Vec3::new(196.980944, 130.757077, 8.44063), Vec3::new(197.847571, 131.091735, 6.413182), Vec3::new(197.498291, 130.956857, 7.230311)]),
        (vec![Vec3::new(60.0, 100.0, 0.0), Vec3::new(120.0, 100.0, 0.0)], vec![Vec3::new(223.05036284029484, 217.04742883332074, -53.25291361659765), Vec3::new(166.26585990808795, 231.1657578437937, -39.97914200886595)], vec![Vec3::new(120.0, 100.0, 0.0), Vec3::new(217.521505, 100.0, 0.0), Vec3::new(277.188959, 100.0, 0.0), Vec3::new(300.250885, 197.853066, -71.299071), Vec3::new(279.399825, 203.037264, -66.424991), Vec3::new(223.050363, 217.047429, -53.252914)]),
        (vec![Vec3::new(60.0, 100.0, 0.0), Vec3::new(120.0, 100.0, 0.0)], vec![Vec3::new(220.0, 160.0, 0.0), Vec3::new(279.99086170938347, 161.04714438623702, 0.0)], vec![Vec3::new(120.0, 100.0, 0.0), Vec3::new(-123.8529, 100.0, 0.0), Vec3::new(-235.8859, 100.0, 0.0), Vec3::new(-216.2375, 152.3854, 0.0), Vec3::new(-64.0194, 155.0424, 0.0), Vec3::new(220.0, 160.0, 0.0)]),
        (vec![Vec3::new(60.0, 100.0, 0.0), Vec3::new(120.0, 100.0, 0.0)], vec![Vec3::new(220.0, 160.0, 0.0), Vec3::new(271.9615242270663, 130.0, 0.0)], vec![Vec3::new(120.0, 100.0, 0.0), Vec3::new(201.2867, 100.0, 0.0), Vec3::new(253.0761, 100.0, 0.0), Vec3::new(277.774, 126.6441, 0.0), Vec3::new(261.325, 136.141, 0.0), Vec3::new(220.0, 160.0, 0.0)]),
    ]);
    for (k, (a, b, alias)) in cases.iter().enumerate() {
        let a = NurbsCurve::bezier(a.clone()).unwrap();
        let b = NurbsCurve::bezier(b.clone()).unwrap();
        let c = blend_curve(&a, End::End, &b, End::Start, Level::G2, Level::G2, 1.0, 1.0).unwrap();
        assert_eq!(c.degree, 5);
        // near-parallel blends run far out (CVs up to 470 mm away, read to 1e-4 mm, ill-conditioned)
        let lim = 1e-3_f64.max(1e-5 * alias.iter().map(|q| q.distance(alias[0])).fold(0.0, f64::max));
        for (i, (p, q)) in c.points.iter().zip(alias).enumerate() {
            assert!(p.distance(*q) <= lim, "case {}: CV {i} {:?} vs Alias {:?} ({:.5} mm)", k + 1, p, q, p.distance(*q));
        }
    }
}

/// Alias 2027.1's Shape Type Tight, read over its Python API (alias_check/BLEND_CURVE_2027.md): a 90 degree
/// corner, a curved end, lines 1 degree off parallel and a spatial blend. Within 1e-3 mm.
#[test]
fn blend_curve_tight_exact_alias() {
    let v = |x: f64, y: f64| Vec3::new(x, y, 0.0);
    let (s1, c1) = (1f64.to_radians().sin(), 1f64.to_radians().cos());
    let d = Vec3::new(0.231740468799, 0.93077126091, 0.282774141294);
    let sp = Vec3::new(187.258980926, 135.145101352, -25.642415509);
    let cases: Vec<(Vec<Vec3>, Vec<Vec3>, Vec<Vec3>)> = vec![
        (vec![v(60., 100.), v(120., 100.)], vec![v(200., 160.), v(200., 220.)],
         vec![v(120., 100.), v(147.381916, 100.), v(172.00428, 100.), v(200., 120.99679), v(200., 139.463563), v(200., 160.)]),
        (vec![v(430., 0.), v(480., 0.), v(530., 10.), v(560., 10.)], vec![v(620., 60.), v(620., 120.)],
         vec![v(560., 10.), v(580.536437, 10.), v(599.00321, 6.094951), v(620., 26.926237), v(620., 42.886302), v(620., 60.)]),
        (vec![v(60., 100.), v(120., 100.)], vec![v(220., 160.), v(220. + 60. * c1, 160. + 60. * s1)],
         vec![v(120., 100.), v(139.5039, 100.), v(159.13943, 100.), v(178.71413, 159.27935), v(199.27939, 159.63832), v(220., 160.)]),
        (vec![v(60., 100.), v(120., 100.)], vec![sp, sp + d * 60.0],
         vec![v(120., 100.), v(141.284628, 100.), v(160.685957, 100.), Vec3::new(182.488776, 115.985868, -31.463111),
              Vec3::new(184.815361, 125.330453, -28.624167), sp]),
    ];
    for (k, (a, b, alias)) in cases.iter().enumerate() {
        let a = NurbsCurve::bezier(a.clone()).unwrap();
        let b = NurbsCurve::bezier(b.clone()).unwrap();
        let c = surfcore::blend_curve_shaped(&a, End::End, &b, End::Start, Level::G2, Level::G2, 1.0, 1.0, true).unwrap();
        assert_eq!(c.degree, 5);
        for (i, (p, q)) in c.points.iter().zip(alias).enumerate() {
            assert!(p.distance(*q) <= 1e-3, "case {}: CV {i} {:?} vs Alias {:?} ({:.5} mm)", k + 1, p, q, p.distance(*q));
        }
    }
}

#[test]
fn surface_align_makes_boundaries_compatible() {
    // slave: degree 2 with 2 spans along the edge on u in [0, 5] (the master: degree 3, 1 span, [0, 1]);
    // Alias raises the degree and merges the knots itself instead of refusing
    let m = bicubic_master();
    let mut pts = vec![];
    for i in 0..4 {
        for j in 0..6 {
            let (x, y) = (i as f64 * 20.0, 46.0 + j as f64 * 9.0);
            pts.push(Vec3::new(x, y, 3.0 - 0.01 * (y - 46.0).powi(2) + 0.2 * i as f64));
        }
    }
    let kv = vec![0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0];
    let s = NurbsSurface::new(2, 5, vec![0.0, 0.0, 0.0, 2.5, 5.0, 5.0, 5.0], kv, 4, 6, pts, None).unwrap();
    for level in [Level::G0, Level::G1, Level::G2] {
        let r = align_surface(&m, Edge::V1, &s, Edge::V0, &AlignOptions { continuity: level, ..Default::default() }).unwrap();
        let rep = surface_edge(&m, Edge::V1, &r.result, Edge::V0, 25, &tight());
        assert!(rep.level >= level, "{level:?}: {:?} gap {} angle {}", rep.level, rep.max_position_gap, rep.max_normal_angle_deg);
        assert_eq!(r.result.degree_u, 3, "degree raised along the edge");
        assert_eq!(r.result.domain_u(), (0.0, 5.0), "the slave keeps its u range");
        // the far rows did not move: the slave's shape there is the old one (compare points, not CVs)
        let k = level.order().unwrap();
        let v = 1.0;
        for t in [0.0, 1.3, 2.5, 4.1, 5.0] {
            let d = r.result.point(t, v).distance(s.point(t, v));
            assert!(d < 1e-9 || k >= 5, "{level:?}: far edge moved {d} at u {t}");
        }
    }
}

#[test]
fn blend_curve_degree7_exact_alias() {
    // Alias 2027.1 Blend Curve, Relaxed, Curve Degree 7, G2 / G2, between the end of a cubic a and the start of a
    // cubic b, the inputs moved through history and the blend's 8 CVs read over the Alias API
    // (alias_check/BLEND_CURVE_2027.md, blend_curve_relaxed_2027.json "degree7_curved").
    type P = (f64, f64, f64);
    let cases: [([P; 4], [P; 4], [P; 8]); 9] = [
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 100.0, 0.0), (120.0, 100.0, 0.0)], [(200.0, 160.0, 0.0), (200.0, 180.0, 0.0), (200.0, 200.0, 0.0), (200.0, 220.0, 0.0)], [(120.0, 100.0, 0.0), (142.8500993, 100.0, 0.0), (162.2980952, 100.0, 0.0), (178.6771916, 109.0228644, 0.0), (187.9695141, 115.9921063, 0.0), (200.0, 128.2764286, 0.0), (200.0, 142.8624256, 0.0), (200.0, 160.0, 0.0)]),
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 85.0, 0.0), (120.0, 100.0, 0.0)], [(200.0, 160.0, 0.0), (200.0, 180.0, 0.0), (200.0, 200.0, 0.0), (200.0, 220.0, 0.0)], [(120.0, 100.0, 0.0), (142.841977, 117.1314828, 0.0), (147.6365827, 151.1631988, 0.0), (181.618571, 139.7431703, 0.0), (181.7174393, 159.3985972, 0.0), (200.0, 159.2086556, 0.0), (200.0, 159.983068, 0.0), (200.0, 160.0, 0.0)]),
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 112.0, 0.0), (120.0, 100.0, 0.0)], [(200.0, 160.0, 0.0), (200.0, 180.0, 0.0), (200.0, 200.0, 0.0), (200.0, 220.0, 0.0)], [(120.0, 100.0, 0.0), (142.8331933, 86.300084, 0.0), (149.2699913, 58.1081184, 0.0), (181.2774761, 84.6087074, 0.0), (182.411627, 80.8845985, 0.0), (200.0, 103.436645, 0.0), (200.0, 129.1711785, 0.0), (200.0, 160.0, 0.0)]),
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 100.0, 0.0), (120.0, 100.0, 0.0)], [(200.0, 160.0, 0.0), (214.0, 180.0, 0.0), (200.0, 200.0, 0.0), (200.0, 220.0, 0.0)], [(120.0, 100.0, 0.0), (130.8617395, 100.0, 0.0), (140.885125, 100.0, 0.0), (149.2254985, 111.883926, 0.0), (166.094594, 114.6412647, 0.0), (166.5021332, 134.9876231, 0.0), (188.0040496, 142.8629279, 0.0), (200.0, 160.0, 0.0)]),
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 100.0, 0.0), (120.0, 100.0, 0.0)], [(200.0, 160.0, 0.0), (190.0, 180.0, 0.0), (200.0, 200.0, 0.0), (200.0, 220.0, 0.0)], [(120.0, 100.0, 0.0), (151.4071455, 100.0, 0.0), (177.5841134, 100.0, 0.0), (199.7063852, 111.872413, 0.0), (203.5806164, 114.6648884, 0.0), (223.9278155, 134.9537274, 0.0), (208.5624643, 142.8750714, 0.0), (200.0, 160.0, 0.0)]),
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 88.0, 0.0), (120.0, 100.0, 0.0)], [(200.0, 160.0, 0.0), (210.0, 180.0, 0.0), (200.0, 200.0, 0.0), (200.0, 220.0, 0.0)], [(120.0, 100.0, 0.0), (140.3787818, 112.2272691, 0.0), (149.6112478, 137.1471703, 0.0), (174.5107789, 130.322906, 0.0), (179.8339241, 147.4620618, 0.0), (193.6499284, 149.1887955, 0.0), (197.5359405, 155.071881, 0.0), (200.0, 160.0, 0.0)]),
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 108.0, 6.0), (120.0, 100.0, 0.0)], [(200.0, 160.0, 0.0), (200.0, 180.0, 0.0), (200.0, 200.0, 0.0), (200.0, 220.0, 0.0)], [(120.0, 100.0, 0.0), (140.9555227, 91.6177909, -6.2866568), (150.6062219, 74.0955667, -19.4283249), (178.4110606, 94.1278838, -4.7835383), (182.5271844, 94.4011826, -9.8024488), (200.0, 113.0494212, -0.0), (200.0, 134.4855205, -0.0), (200.0, 160.0, 0.0)]),
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 100.0, 0.0), (120.0, 100.0, 0.0)], [(200.0, 160.0, 0.0), (192.0, 180.0, 9.0), (200.0, 200.0, 0.0), (200.0, 220.0, 0.0)], [(120.0, 100.0, 0.0), (148.5442594, 100.0, -0.0), (172.3321789, 100.0, -0.0), (192.144164, 114.3903511, -8.5625456), (198.5608359, 117.7889807, -5.5539676), (214.6220426, 139.2262631, -16.4497979), (205.6977655, 145.7555863, -6.4099862), (200.0, 160.0, 0.0)]),
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 110.0, -7.0), (120.0, 100.0, 0.0)], [(200.0, 160.0, 0.0), (206.0, 180.0, 5.0), (200.0, 200.0, 0.0), (200.0, 220.0, 0.0)], [(120.0, 100.0, 0.0), (132.208187, 93.8959065, 4.2728655), (137.9870565, 85.2104784, 10.3526651), (157.8399149, 100.5774273, -5.3515059), (170.3473234, 102.3244832, 1.54235), (177.9122276, 124.0487003, -18.406477), (193.3973563, 137.9911877, -5.5022031), (200.0, 160.0, 0.0)]),
    ];
    let cubic = |q: &[P; 4]| NurbsCurve::bezier(q.iter().map(|p| Vec3::new(p.0, p.1, p.2)).collect()).unwrap();
    for (n, (a, b, want)) in cases.iter().enumerate() {
        let c = blend_curve_degree(&cubic(a), End::End, &cubic(b), End::Start, Level::G2, Level::G2, 1.0, 1.0, false, 7).unwrap();
        assert_eq!((c.degree, c.points.len()), (7, 8));
        for (k, q) in want.iter().enumerate() {
            let d = c.points[k].distance(Vec3::new(q.0, q.1, q.2));
            assert!(d < 1e-4, "case {n}, CV {k}: {d} mm from Alias");
        }
    }
}

#[test]
fn blend_curve_degree3_exact_alias() {
    // Alias 2027.1 Blend Curve, Relaxed, Curve Degree 3, G2 / G2, between the end of a cubic a and the start of a
    // cubic b (12 with curved or straight ends moved through history, 6 between random straight lines, some
    // spatial); the blend's 6 CVs (3 uniform spans) read over the Alias API (alias_check/BLEND_CURVE_2027.md,
    // blend_curve_relaxed_2027.json "degree3").
    type P = (f64, f64, f64);
    let cases: [([P; 4], [P; 4], [P; 6]); 18] = [
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 100.0, 0.0), (120.0, 100.0, 0.0)], [(200.0, 160.0, 0.0), (200.0, 180.0, 0.0), (200.0, 200.0, 0.0), (200.0, 220.0, 0.0)], [(120.0, 100.0, 0.0), (137.697873, 100.0, 0.0), (170.5625945, 100.0, 0.0), (200.0, 122.2140825, 0.0), (200.0, 146.7271302, 0.0), (200.0, 160.0, 0.0)]),
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 85.0, 0.0), (120.0, 100.0, 0.0)], [(200.0, 160.0, 0.0), (200.0, 180.0, 0.0), (200.0, 200.0, 0.0), (200.0, 220.0, 0.0)], [(120.0, 100.0, 0.0), (137.6074158, 113.2055618, 0.0), (151.7148087, 170.2892699, 0.0), (200.0, 173.4586449, 0.0), (200.0, 159.8097926, 0.0), (200.0, 160.0, 0.0)]),
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 112.0, 0.0), (120.0, 100.0, 0.0)], [(200.0, 160.0, 0.0), (200.0, 180.0, 0.0), (200.0, 200.0, 0.0), (200.0, 220.0, 0.0)], [(120.0, 100.0, 0.0), (137.5078061, 89.4953163, 0.0), (154.3171491, 42.6269176, 0.0), (200.0, 80.6880182, 0.0), (200.0, 136.3202099, 0.0), (200.0, 160.0, 0.0)]),
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 100.0, 0.0), (120.0, 100.0, 0.0)], [(200.0, 160.0, 0.0), (214.0, 180.0, 0.0), (200.0, 200.0, 0.0), (200.0, 220.0, 0.0)], [(120.0, 100.0, 0.0), (128.4961466, 100.0, 0.0), (136.1251294, 100.0, 0.0), (154.9850922, 130.8995588, 0.0), (190.712584, 146.7322628, 0.0), (200.0, 160.0, 0.0)]),
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 100.0, 0.0), (120.0, 100.0, 0.0)], [(200.0, 160.0, 0.0), (190.0, 180.0, 0.0), (200.0, 200.0, 0.0), (200.0, 220.0, 0.0)], [(120.0, 100.0, 0.0), (144.2024591, 100.0, 0.0), (195.0011972, 100.0, 0.0), (231.992828, 130.4953947, 0.0), (206.565159, 146.8696819, 0.0), (200.0, 160.0, 0.0)]),
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 88.0, 0.0), (120.0, 100.0, 0.0)], [(200.0, 160.0, 0.0), (210.0, 180.0, 0.0), (200.0, 200.0, 0.0), (200.0, 220.0, 0.0)], [(120.0, 100.0, 0.0), (135.5533551, 109.3320131, 0.0), (153.8544783, 149.3415095, 0.0), (194.816531, 153.056987, 0.0), (197.9312066, 155.8624132, 0.0), (200.0, 160.0, 0.0)]),
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 108.0, 6.0), (120.0, 100.0, 0.0)], [(200.0, 160.0, 0.0), (200.0, 180.0, 0.0), (200.0, 200.0, 0.0), (200.0, 220.0, 0.0)], [(120.0, 100.0, 0.0), (136.147719, 93.5409124, -4.8443157), (155.5481309, 64.9208414, -26.309369), (200.0, 96.7841826, 0.0), (200.0, 140.3281551, 0.0), (200.0, 160.0, 0.0)]),
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 100.0, 0.0), (120.0, 100.0, 0.0)], [(200.0, 160.0, 0.0), (192.0, 180.0, 9.0), (200.0, 200.0, 0.0), (200.0, 220.0, 0.0)], [(120.0, 100.0, 0.0), (142.0399524, 100.0, 0.0), (185.6295868, 100.0, 0.0), (219.0990504, 136.2604144, -21.4864317), (204.3825144, 149.043714, -4.9303287), (200.0, 160.0, 0.0)]),
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 110.0, -7.0), (120.0, 100.0, 0.0)], [(200.0, 160.0, 0.0), (206.0, 180.0, 5.0), (200.0, 200.0, 0.0), (200.0, 220.0, 0.0)], [(120.0, 100.0, 0.0), (129.4426816, 95.2786592, 3.3049386), (132.5294582, 84.8188473, 10.6268069), (169.6238461, 116.7938316, -25.3134616), (194.8890847, 142.9636157, -4.2590961), (200.0, 160.0, 0.0)]),
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 100.0, 0.0), (120.0, 100.0, 0.0)], [(170.0, 130.0, 0.0), (170.0, 150.0, 0.0), (170.0, 170.0, 0.0), (170.0, 190.0, 0.0)], [(120.0, 100.0, 0.0), (131.0611706, 100.0, 0.0), (151.6016216, 100.0, 0.0), (170.0, 111.1070412, 0.0), (170.0, 123.3635651, 0.0), (170.0, 130.0, 0.0)]),
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 100.0, 0.0), (120.0, 100.0, 0.0)], [(260.0, 120.0, 0.0), (260.0, 140.0, 0.0), (260.0, 160.0, 0.0), (260.0, 180.0, 0.0)], [(120.0, 100.0, 0.0), (150.9712777, 100.0, 0.0), (208.4845404, 100.0, 0.0), (260.0, 107.4046942, 0.0), (260.0, 115.5757101, 0.0), (260.0, 120.0, 0.0)]),
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 100.0, 0.0), (120.0, 100.0, 0.0)], [(150.0, 200.0, 0.0), (150.0, 220.0, 0.0), (150.0, 240.0, 0.0), (150.0, 260.0, 0.0)], [(120.0, 100.0, 0.0), (126.6367024, 100.0, 0.0), (138.9609729, 100.0, 0.0), (150.0, 137.0234708, 0.0), (150.0, 177.8785504, 0.0), (150.0, 200.0, 0.0)]),
        ([(95.37183498644227, 154.71246190827983, 0.0), (103.58122332429484, 136.4749746055199, 0.0), (111.79061166214743, 118.23748730275994, 0.0), (120.0, 100.0, 0.0)], [(208.58410257358685, 50.141080133455986, 0.0), (213.74618139677588, 30.818737050300072, 0.0), (218.90826021996494, 11.496393967144158, 0.0), (224.07033904315398, -7.825949116011756, 0.0)], [(120.0, 100.0, 0.0), (145.5579768, 43.2219236, 0.0), (182.8870499, -39.7061177, 0.0), (234.8791703, -48.2848327, 0.0), (220.2414586, 6.5060563, 0.0), (208.5841026, 50.1410801, 0.0)]),
        ([(82.83809229375402, 52.89381552670122, 0.0), (95.22539486250268, 68.59587701780082, 0.0), (107.61269743125133, 84.2979385089004, 0.0), (120.0, 100.0, 0.0)], [(161.1421765034681, 71.25345504498203, 0.0), (166.6173857173377, 90.4894131460062, 0.0), (172.0925949312073, 109.72537124703038, 0.0), (177.5678041450769, 128.96132934805456, 0.0)], [(120.0, 100.0, 0.0), (135.2763894, 119.3642485, 0.0), (156.9370592, 146.821168, 0.0), (178.7241278, 133.0238214, 0.0), (168.319894, 96.4708061, 0.0), (161.1421765, 71.253455, 0.0)]),
        ([(67.12550128229519, 72.10831517841606, -5.132377924983494), (84.75033418819679, 81.40554345227737, -3.4215852833223295), (102.3751670940984, 90.70277172613868, -1.7107926416611647), (120.0, 100.0, 0.0)], [(228.79300306477995, 83.92465179873355, 11.717721976419554), (243.82336451827962, 96.64962120216612, 8.230117030492245), (258.8537259717793, 109.3745906055987, 4.742512084564935), (273.88408742527895, 122.09956000903126, 1.2549071386376252)], [(120.0, 100.0, 0.0), (157.5879837, 119.8279363, 3.6485592), (215.5190966, 150.3870221, 9.2717683), (269.3064376, 118.2240408, 2.3170928), (247.190938, 99.5006684, 7.4487143), (228.7930031, 83.9246518, 11.717722)]),
        ([(128.44214777267575, 157.08212742081125, 16.442653985855692), (125.62809851511717, 138.05475161387417, 10.961769323903795), (122.8140492575586, 119.02737580693709, 5.480884661951897), (120.0, 100.0, 0.0)], [(228.42797767136693, 51.281382168019405, -3.048755943040142), (230.79224946793187, 69.61522589483646, 4.5854036749282185), (233.1565212644968, 87.9490696216535, 12.219563292896579), (235.52079306106174, 106.28291334847054, 19.85372291086494)], [(120.0, 100.0, 0.0), (120.5481329, 103.7062363, 1.0675909), (120.9766579, 106.6037352, 1.902223), (231.8144453, 77.5418859, 7.886042), (229.7443078, 61.488919, 1.2016329), (228.4279777, 51.2813822, -3.0487559)]),
        ([(82.58432441130128, 116.74599141692546, 43.81368498204087), (95.05621627420085, 111.16399427795031, 29.20912332136058), (107.52810813710043, 105.58199713897515, 14.60456166068029), (120.0, 100.0, -7.105427357601002e-15)], [(207.08606091171382, 48.71469502661626, -25.959143049418508), (194.22932446488355, 33.806968060847275, -29.489582774272893), (181.37258801805325, 18.899241095078285, -33.02002249912728), (168.51585157122298, 3.9915141293092944, -36.55046222398167)], [(120.0, 100.0, 0.0), (132.0145667, 94.6226861, -14.0690348), (154.3346469, 84.6329729, -40.2058062), (203.8067553, 44.9122532, -26.8596352), (205.9973179, 47.4522686, -26.2581102), (207.0860609, 48.714695, -25.959143)]),
        ([(136.72349015537637, 140.81446629996356, 40.67559732409803), (131.14899343691758, 127.20964419997571, 27.117064882732016), (125.57449671845879, 113.60482209998786, 13.558532441366008), (120.0, 100.00000000000001, 0.0)], [(224.59698403094046, 62.60140547370041, -28.61425673728511), (243.18706141411272, 63.76620362263347, -35.897955533906895), (261.777138797285, 64.93100177156653, -43.18165433052868), (280.3672161804572, 66.09579992049959, -50.465353127150465)], [(120.0, 100.0, 0.0), (118.6956883, 96.8167657, -3.1724035), (116.3514362, 91.0955081, -8.8741949), (162.283163, 58.6970095, -4.1993447), (202.6878483, 61.2286451, -20.0301319), (224.596984, 62.6014055, -28.6142567)]),
    ];
    let cubic = |q: &[P; 4]| NurbsCurve::bezier(q.iter().map(|p| Vec3::new(p.0, p.1, p.2)).collect()).unwrap();
    for (n, (a, b, want)) in cases.iter().enumerate() {
        let c = blend_curve_degree(&cubic(a), End::End, &cubic(b), End::Start, Level::G2, Level::G2, 1.0, 1.0, false, 3).unwrap();
        assert_eq!((c.degree, c.points.len()), (3, 6));
        assert_eq!(c.knots, vec![0.0, 0.0, 0.0, 0.0, 1.0, 2.0, 3.0, 3.0, 3.0, 3.0]);
        for (k, q) in want.iter().enumerate() {
            let d = c.points[k].distance(Vec3::new(q.0, q.1, q.2));
            assert!(d < 1e-4, "case {n}, CV {k}: {d} mm from Alias");
        }
    }
}

#[test]
fn blend_curve_degree2_and_1_exact_alias() {
    // Alias 2027.1 Blend Curve, Relaxed, Curve Degree 2, G2 / G2 (a G1 blend), between the end of a cubic a and the
    // start of a cubic b moved through history; the blend's 5 CVs (3 uniform spans) read over the Alias API
    // (alias_check/BLEND_CURVE_2027.md, blend_curve_relaxed_2027.json "degree2").
    type P = (f64, f64, f64);
    let cases: [([P; 4], [P; 4], [P; 5]); 20] = [
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 100.0, 0.0), (120.0, 100.0, 0.0)], [(200.0, 160.0, 0.0), (200.0, 180.0, 0.0), (200.0, 200.0, 0.0), (200.0, 220.0, 0.0)], [(120.0, 100.0, 0.0), (139.3373689, 100.0, 0.0), (174.3449933, 120.0745138, 0.0), (200.0, 146.0102354, 0.0), (200.0, 160.0, 0.0)]),
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 85.0, 0.0), (120.0, 100.0, 0.0)], [(200.0, 160.0, 0.0), (200.0, 180.0, 0.0), (200.0, 200.0, 0.0), (200.0, 220.0, 0.0)], [(120.0, 100.0, 0.0), (137.4962851, 113.1222138, 0.0), (173.0807824, 132.8518162, 0.0), (200.0, 150.9233427, 0.0), (200.0, 160.0, 0.0)]),
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 112.0, 0.0), (120.0, 100.0, 0.0)], [(200.0, 160.0, 0.0), (200.0, 180.0, 0.0), (200.0, 200.0, 0.0), (200.0, 220.0, 0.0)], [(120.0, 100.0, 0.0), (130.8842336, 93.4694598, 0.0), (168.5405071, 113.7156259, 0.0), (200.0, 143.5651263, 0.0), (200.0, 160.0, 0.0)]),
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 100.0, 0.0), (120.0, 100.0, 0.0)], [(200.0, 160.0, 0.0), (214.0, 180.0, 0.0), (200.0, 200.0, 0.0), (200.0, 220.0, 0.0)], [(120.0, 100.0, 0.0), (134.7345076, 100.0, 0.0), (162.833562, 118.8702858, 0.0), (189.1076523, 144.4395032, 0.0), (200.0, 160.0, 0.0)]),
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 108.0, 6.0), (120.0, 100.0, 0.0)], [(200.0, 160.0, 0.0), (200.0, 180.0, 0.0), (200.0, 200.0, 0.0), (200.0, 220.0, 0.0)], [(120.0, 100.0, 0.0), (132.9836328, 94.8065469, -3.8950898), (169.9820945, 115.0175682, -2.6746284), (200.0, 144.065747, 0.0), (200.0, 160.0, 0.0)]),
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 110.0, -7.0), (120.0, 100.0, 0.0)], [(200.0, 160.0, 0.0), (206.0, 180.0, 5.0), (200.0, 200.0, 0.0), (200.0, 220.0, 0.0)], [(120.0, 100.0, 0.0), (129.4062634, 95.2968683, 3.2921922), (163.5379283, 114.2781631, -1.0624497), (194.7986444, 142.6621481, -4.334463), (200.0, 160.0, 0.0)]),
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 100.0, 0.0), (120.0, 100.0, 0.0)], [(170.0, 130.0, 0.0), (170.0, 150.0, 0.0), (170.0, 170.0, 0.0), (170.0, 190.0, 0.0)], [(120.0, 100.0, 0.0), (132.0858556, 100.0, 0.0), (153.9656208, 110.0372569, 0.0), (170.0, 123.0051177, 0.0), (170.0, 130.0, 0.0)]),
        ([(60.0, 100.0, 0.0), (80.0, 100.0, 0.0), (100.0, 100.0, 0.0), (120.0, 100.0, 0.0)], [(150.0, 200.0, 0.0), (150.0, 220.0, 0.0), (150.0, 240.0, 0.0), (150.0, 260.0, 0.0)], [(120.0, 100.0, 0.0), (127.2515133, 100.0, 0.0), (140.3793725, 133.457523, 0.0), (150.0, 176.6837257, 0.0), (150.0, 200.0, 0.0)]),
        ([(95.37183498644227, 154.71246190827983, 0.0), (103.58122332429484, 136.4749746055199, 0.0), (111.79061166214743, 118.23748730275994, 0.0), (120.0, 100.0, 0.0)], [(208.58410257358685, 50.141080133455986, 0.0), (213.74618139677588, 30.818737050300072, 0.0), (218.90826021996494, 11.496393967144158, 0.0), (224.07033904315398, -7.825949116011756, 0.0)], [(120.0, 100.0, 0.0), (126.2458561, 86.1245788, 0.0), (167.5972524, 72.9808783, 0.0), (205.7605269, 60.7100971, 0.0), (208.5841026, 50.1410801, 0.0)]),
        ([(179.8600265228776, 95.90399894038222, 0.0), (159.90668434858506, 97.26933262692148, 0.0), (139.95334217429252, 98.63466631346074, 0.0), (120.0, 100.0, 0.0)], [(153.37460925977865, 100.71039571273403, 0.0), (138.8855520440663, 86.92390881433191, 0.0), (124.39649482835391, 73.13742191592979, 0.0), (109.90743761264153, 59.350935017527675, 0.0)], [(120.0, 100.0, 0.0), (126.8761622, 99.5294896, 0.0), (139.6278406, 97.9234382, 0.0), (150.4710133, 97.9475943, 0.0), (153.3746093, 100.7103957, 0.0)]),
        ([(82.83809229375402, 52.89381552670122, 0.0), (95.22539486250268, 68.59587701780082, 0.0), (107.61269743125133, 84.2979385089004, 0.0), (120.0, 100.0, 0.0)], [(161.1421765034681, 71.25345504498203, 0.0), (166.6173857173377, 90.4894131460062, 0.0), (172.0925949312073, 109.72537124703038, 0.0), (177.5678041450769, 128.96132934805456, 0.0)], [(120.0, 100.0, 0.0), (121.5735789, 101.994658, 0.0), (143.1866284, 90.078796, 0.0), (162.4288552, 75.773921, 0.0), (161.1421765, 71.253455, 0.0)]),
        ([(61.81522514657201, 114.64691009243565, 0.0), (81.21015009771467, 109.76460672829043, 0.0), (100.60507504885734, 104.88230336414522, 0.0), (120.0, 100.0, 0.0)], [(237.8629595033628, 46.52157528648588, 0.0), (255.11158366987897, 36.398089505280154, 0.0), (272.36020783639515, 26.274603724074435, 0.0), (289.6088320029113, 16.151117942868712, 0.0)], [(120.0, 100.0, 0.0), (141.1260277, 94.6819245, 0.0), (180.3423745, 77.5043755, 0.0), (218.7318937, 57.7498953, 0.0), (237.8629595, 46.5215753, 0.0)]),
        ([(123.51219763690382, 159.89711568814752, 0.0), (122.34146509126921, 139.93141045876501, 0.0), (121.1707325456346, 119.96570522938251, 0.0), (120.0, 100.0, 0.0)], [(177.7633641691741, 154.2576902768044, 0.0), (158.38622516709412, 159.21011232001422, 0.0), (139.0090861650141, 164.162534363224, 0.0), (119.63194716293413, 169.11495640643383, 0.0)], [(120.0, 100.0, 0.0), (120.8659294, 114.7675834, 0.0), (142.0971514, 140.0754953, 0.0), (167.1338246, 156.9743951, 0.0), (177.7633642, 154.2576903, 0.0)]),
        ([(62.07721371410867, 115.65090504983529, 0.0), (81.38480914273912, 110.4339366998902, 0.0), (100.69240457136956, 105.21696834994509, 0.0), (120.0, 100.0, 0.0)], [(199.29700191386019, 48.790456496265236, 0.0), (182.66370602919542, 37.684896266668765, 0.0), (166.0304101445307, 26.5793360370723, 0.0), (149.39711425986593, 15.473775807475832, 0.0)], [(120.0, 100.0, 0.0), (140.0027102, 94.5952096, 0.0), (172.1189669, 68.4507996, 0.0), (196.2682779, 46.7682669, 0.0), (199.2970019, 48.7904565, 0.0)]),
        ([(62.212318078507444, 108.14483459721346, 13.937197979667094), (81.47487871900496, 105.42988973147564, 9.291465319778062), (100.73743935950247, 102.71494486573782, 4.645732659889031), (120.0, 100.0, -1.7763568394002505e-15)], [(202.7005677156875, 103.44581269190854, -12.013980188179058), (218.29007997773792, 113.98400016565037, -18.789945964336056), (233.8795922397883, 124.52218763939219, -25.565911740493053), (249.46910450183873, 135.060375113134, -32.34187751665005)], [(120.0, 100.0, 0.0), (135.4262724, 97.8257575, -3.720499), (165.9595348, 95.4857932, -5.6419397), (193.457789, 97.1978857, -7.9966157), (202.7005677, 103.4458127, -12.0139802)]),
        ([(68.9245744921622, 96.84389963655069, -31.326345776185665), (85.94971632810812, 97.8959330910338, -20.884230517457112), (102.97485816405407, 98.94796654551689, -10.442115258728556), (120.0, 100.0, 0.0)], [(215.6500760495296, 80.31128708462612, 28.810490849554924), (197.07474725366046, 76.32919954277537, 35.06350123931059), (178.49941845779134, 72.34711200092461, 41.316511629066255), (159.9240896619222, 68.36502445907387, 47.569522018821914)], [(120.0, 100.0, 0.0), (136.6463419, 101.0286263, 10.209784), (171.2535191, 88.61062, 24.9231338), (203.549196, 77.71716, 32.8840084), (215.650076, 80.3112871, 28.8104908)]),
        ([(122.86253670702477, 102.15183530610481, 59.89303372193077), (121.90835780468318, 101.43455687073654, 39.92868914795385), (120.9541789023416, 100.71727843536827, 19.964344573976923), (120.0, 100.0, 0.0)], [(210.13942708809557, 147.03992126979384, 4.381556416643036), (227.58895353391677, 138.38423617269177, 8.919523176811282), (245.03847997973799, 129.72855107558973, 13.457489936979528), (262.4880064255592, 121.07286597848767, 17.995456697147773)], [(120.0, 100.0, 0.0), (120.0495979, 100.0372839, 1.0377407), (157.1258708, 128.7263005, 0.5744702), (198.1658283, 152.9793203, 1.2676729), (210.1394271, 147.0399213, 4.3815564)]),
        ([(61.1525493617802, 89.00726257016925, 4.017122998002778), (80.7683662411868, 92.67150838011283, 2.6780819986685183), (100.3841831205934, 96.33575419005642, 1.3390409993342591), (120.0, 100.0, 0.0)], [(225.59710024612872, 172.25535331511125, -1.5540997548213333), (232.4411277901232, 153.93826442953193, 2.6463218591159716), (239.2851553341177, 135.62117554395263, 6.846743473053277), (246.12918287811218, 117.30408665837331, 11.047165086990583)], [(120.0, 100.0, 0.0), (148.2735153, 105.2815088, -1.9300443), (195.913964, 134.5808963, -0.7157903), (228.5879334, 164.250804, 0.2814802), (225.5971002, 172.2553533, -1.5540998)]),
        ([(80.02496571404899, 58.97382232263309, -17.85635402376875), (93.34997714269932, 72.6492148817554, -11.904236015845832), (106.67498857134966, 86.3246074408777, -5.952118007922916), (120.0, 100.0, 0.0)], [(175.61359788847344, 94.01080194253952, 10.119162953051287), (156.77657753685855, 92.49951026886298, 3.5706774983890908), (137.93955718524364, 90.98821859518645, -2.9778079562731055), (119.10253683362876, 89.47692692150991, -9.526293410935303)], [(120.0, 100.0, 0.0), (123.29033, 103.3768492, 1.4697498), (142.544133, 98.581332, 3.3310018), (164.8350668, 93.1460418, 6.3721237), (175.6135979, 94.0108019, 10.119163)]),
        ([(126.2158711633079, 155.3043024208895, -22.42313714492137), (124.14391410887193, 136.86953494725967, -14.948758096614245), (122.07195705443597, 118.43476747362985, -7.474379048307123), (120.0, 100.0, 0.0)], [(161.6406199816816, 74.66607671756799, -6.543017812006376), (174.8864480065156, 59.70856654932606, -7.449069412888689), (188.1322760313496, 44.751056381084126, -8.355121013771003), (201.3781040561836, 29.793546212842195, -9.261172614653317)], [(120.0, 100.0, 0.0), (119.8653138, 98.8016603, 0.485867), (135.8891024, 92.2633508, -2.6561605), (154.6050574, 82.6108046, -6.0617657), (161.64062, 74.6660767, -6.5430178)]),
    ];
    let cubic = |q: &[P; 4]| NurbsCurve::bezier(q.iter().map(|p| Vec3::new(p.0, p.1, p.2)).collect()).unwrap();
    for (n, (a, b, want)) in cases.iter().enumerate() {
        let c = blend_curve_degree(&cubic(a), End::End, &cubic(b), End::Start, Level::G2, Level::G2, 1.0, 1.0, false, 2).unwrap();
        assert_eq!((c.degree, c.points.len()), (2, 5));
        assert_eq!(c.knots, vec![0.0, 0.0, 0.0, 1.0, 2.0, 3.0, 3.0, 3.0]);
        for (k, q) in want.iter().enumerate() {
            let d = c.points[k].distance(Vec3::new(q.0, q.1, q.2));
            assert!(d < 1e-4, "case {n}, CV {k}: {d} mm from Alias");
        }
    }
    // Curve Degree 1 (Alias: blend#3, degree 1, 1 span): the line between the blend points
    let (a, b, _) = &cases[0];
    let c = blend_curve_degree(&cubic(a), End::End, &cubic(b), End::Start, Level::G2, Level::G2, 1.0, 1.0, false, 1).unwrap();
    assert_eq!((c.degree, c.points.len()), (1, 2));
    assert!(c.points[0].distance(Vec3::new(120.0, 100.0, 0.0)) < 1e-12 && c.points[1].distance(Vec3::new(200.0, 160.0, 0.0)) < 1e-12);
}

#[test]
fn blend_curve_degree_2_3_7_all_pairs_alias() {
    // Alias 2027.1 Blend Curve, Relaxed, Curve Degree 2 / 3 / 7, every constraint pair, from the end of a spatial
    // cubic a to the start of b (set 0: b a straight line, set 1: b a spatial cubic); the blend's CVs read over the
    // Alias API on 2026-12-14 (alias_check/BLEND_CURVE_2027.md, blend_deg_curved_ref.json). The degree caps the
    // continuities (2: G1, 3: G2). Degree-7 pairs solved in two steps by Alias (G2/G1, G3/G1, G3/G2) within 1e-4 mm.
    type P = (f64, f64, f64);
    let a = NurbsCurve::bezier([(10.0, -420.0, 10.0), (20.0, -380.0, 5.0), (30.0, -410.0, -5.0), (40.0, -390.0, 0.0)].iter().map(|p: &P| Vec3::new(p.0, p.1, p.2)).collect()).unwrap();
    let b_line = NurbsCurve::bezier(vec![Vec3::new(90.0, -350.0, 0.0), Vec3::new(90.0, -320.0, 0.0)]).unwrap();
    let b_cubic = NurbsCurve::bezier([(90.0, -350.0, 0.0), (90.0, -338.0, 4.0), (84.0, -326.0, 6.0), (76.0, -318.0, 10.0)].iter().map(|p: &P| Vec3::new(p.0, p.1, p.2)).collect()).unwrap();
    let lv = [Level::G0, Level::G1, Level::G2, Level::G3];
    let cases: &[(usize, usize, usize, usize, &[P])] = &[
        (1, 0, 2, 2, &[(40.0, -390.0, 0.0), (59.907407, -379.290524, -1.738817), (90.0, -359.08672, -3.028907), (90.0, -350.0, 0.0)]),
        (1, 0, 2, 3, &[(40.0, -390.0, 0.0), (60.09888, -382.043562, -3.868532), (86.999768, -367.699989, -6.900074), (90.0, -356.000232, -2.000077), (90.0, -350.0, 0.0)]),
        (1, 0, 2, 7, &[(40.0, -390.0, 0.0), (55.363979, -383.518463, -2.301613), (67.851428, -377.317438, -3.761801), (77.520476, -371.386474, -4.41194), (83.518638, -365.879779, -3.789301), (89.142843, -360.20005, -3.685736), (90.0, -355.142899, -1.7143), (90.0, -350.0, 0.0)]),
        (1, 0, 3, 2, &[(40.0, -390.0, 0.0), (59.907407, -379.290524, -1.738817), (90.0, -359.08672, -3.028907), (90.0, -350.0, 0.0)]),
        (1, 0, 3, 3, &[(40.0, -390.0, 0.0), (60.09888, -382.043562, -3.868532), (86.999768, -367.699989, -6.900074), (90.0, -356.000232, -2.000077), (90.0, -350.0, 0.0)]),
        (1, 0, 3, 7, &[(40.0, -390.0, 0.0), (57.142518, -383.172235, -3.340297), (70.640638, -376.774463, -5.390726), (80.5651, -370.793778, -6.190029), (87.36569, -365.130874, -6.036016), (89.142843, -360.20005, -3.685736), (90.0, -355.142899, -1.7143), (90.0, -350.0, 0.0)]),
        (1, 1, 1, 2, &[(40.0, -390.0, 0.0), (45.181225, -379.637549, 2.590613), (69.224441, -365.886243, 0.600512), (90.0, -354.611034, -1.537011), (90.0, -350.0, 0.0)]),
        (1, 1, 1, 3, &[(40.0, -390.0, 0.0), (73.677084, -322.645833, 16.838542), (90.0, -308.361626, 13.879458), (90.0, -350.0, 0.0)]),
        (1, 1, 1, 7, &[(40.0, -390.0, 0.0), (54.428816, -361.142368, 7.214408), (66.392966, -339.898886, 11.707325), (75.886086, -326.24837, 13.41828), (82.970514, -320.36802, 12.900157), (87.654376, -322.280873, 10.224865), (90.0, -332.164157, 5.945281), (90.0, -350.0, 0.0)]),
        (1, 1, 3, 2, &[(40.0, -390.0, 0.0), (45.181225, -379.637549, 2.590613), (69.224441, -365.886243, 0.600512), (90.0, -354.611034, -1.537011), (90.0, -350.0, 0.0)]),
        (1, 1, 3, 3, &[(40.0, -390.0, 0.0), (56.564575, -356.87085, 8.282288), (55.916771, -312.076727, 1.280015), (90.0, -329.776283, 6.741239), (90.0, -350.0, 0.0)]),
        (1, 1, 3, 7, &[(40.0, -390.0, 0.0), (54.428816, -361.142368, 7.214408), (64.669835, -339.635373, 10.916785), (69.642108, -325.289018, 10.540224), (77.626948, -319.654013, 10.758136), (79.690643, -320.954391, 6.245417), (90.0, -332.164157, 5.945281), (90.0, -350.0, 0.0)]),
        (1, 3, 1, 2, &[(40.0, -390.0, 0.0), (45.181225, -379.637549, 2.590613), (69.224441, -365.886243, 0.600512), (90.0, -354.611034, -1.537011), (90.0, -350.0, 0.0)]),
        (1, 3, 1, 3, &[(40.0, -390.0, 0.0), (56.564575, -356.87085, 8.282288), (-35.077751, -265.770357, 44.776668), (90.0, -329.776283, 6.741239), (90.0, -350.0, 0.0)]),
        (1, 3, 1, 7, &[(40.0, -390.0, 0.0), (54.428816, -361.142368, 7.214408), (32.072051, -324.892834, 20.324945), (225.320256, -388.713111, -35.591096), (135.097831, -341.843335, -5.453219), (103.250438, -328.716517, 4.775316), (90.0, -332.164157, 5.945281), (90.0, -350.0, 0.0)]),
        (1, 3, 2, 2, &[(40.0, -390.0, 0.0), (45.181225, -379.637549, 2.590613), (69.224441, -365.886243, 0.600512), (90.0, -354.611034, -1.537011), (90.0, -350.0, 0.0)]),
        (1, 3, 2, 3, &[(40.0, -390.0, 0.0), (50.574935, -368.850131, 5.287467), (23.133912, -311.902934, 25.115729), (77.050969, -308.034672, 9.672099), (90.0, -337.534513, 4.155162), (90.0, -350.0, 0.0)]),
        (1, 3, 2, 7, &[(40.0, -390.0, 0.0), (54.428816, -361.142368, 7.214408), (31.9986, -325.039735, 20.288219), (225.647134, -389.543086, -35.872777), (145.138386, -346.324378, -6.472973), (79.690643, -319.264784, 6.80862), (90.0, -332.164157, 5.945281), (90.0, -350.0, 0.0)]),
        (0, 2, 0, 2, &[(40.0, -390.0, 0.0), (46.270872, -377.458256, 3.135436), (74.183823, -358.890418, 1.567718), (90.0, -350.0, 0.0)]),
        (0, 2, 0, 3, &[(40.0, -390.0, 0.0), (44.127145, -381.745709, 2.063573), (45.40539, -362.15589, 7.812694), (70.377023, -352.121655, 4.397567), (90.0, -350.0, 0.0)]),
        (0, 2, 0, 7, &[(40.0, -390.0, 0.0), (43.537444, -382.925112, 1.768722), (45.081973, -374.969689, 4.000896), (52.825449, -369.55456, 3.996058), (57.567248, -362.837655, 4.787409), (66.214955, -357.703464, 4.097863), (76.98566, -353.407455, 2.515336), (90.0, -350.0, 0.0)]),
        (0, 2, 1, 2, &[(40.0, -390.0, 0.0), (45.098597, -379.802806, 2.549299), (69.167703, -366.687825, 1.750518), (90.0, -355.508563, 0.0), (90.0, -350.0, 0.0)]),
        (0, 2, 1, 3, &[(40.0, -390.0, 0.0), (53.132847, -363.734307, 6.566423), (-0.214507, -297.957353, 31.634245), (90.0, -337.125342, 0.0), (90.0, -350.0, 0.0)]),
        (0, 2, 1, 7, &[(40.0, -390.0, 0.0), (51.390503, -367.218994, 5.695251), (39.5013, -340.541573, 14.887398), (75.755967, -340.231564, 5.792923), (71.406428, -329.140684, 7.292363), (84.504172, -331.984372, 2.141667), (90.0, -338.658459, 0.0), (90.0, -350.0, 0.0)]),
        (0, 2, 2, 2, &[(40.0, -390.0, 0.0), (45.098597, -379.802806, 2.549299), (69.167703, -366.687825, 1.750518), (90.0, -355.508563, 0.0), (90.0, -350.0, 0.0)]),
        (0, 2, 2, 3, &[(40.0, -390.0, 0.0), (48.479574, -373.040852, 4.239787), (34.689478, -328.717867, 18.915692), (90.0, -324.517601, -0.0), (90.0, -342.047264, -0.0), (90.0, -350.0, 0.0)]),
        (0, 2, 2, 7, &[(40.0, -390.0, 0.0), (51.390503, -367.218994, 5.695251), (39.59137, -340.361434, 14.932433), (78.080665, -340.259706, 4.870874), (70.338045, -329.067736, 7.742861), (90.0, -331.965287, -0.0), (90.0, -338.658459, -0.0), (90.0, -350.0, 0.0)]),
        (0, 2, 3, 2, &[(40.0, -390.0, 0.0), (45.098597, -379.802806, 2.549299), (69.167703, -366.687825, 1.750518), (90.0, -355.508563, 0.0), (90.0, -350.0, 0.0)]),
        (0, 2, 3, 3, &[(40.0, -390.0, 0.0), (48.479574, -373.040852, 4.239787), (34.689478, -328.717867, 18.915692), (90.0, -324.517601, -0.0), (90.0, -342.047264, -0.0), (90.0, -350.0, 0.0)]),
        (0, 2, 3, 7, &[(40.0, -390.0, 0.0), (51.390503, -367.218994, 5.695251), (39.59137, -340.361434, 14.932433), (88.195553, -340.259706, 0.88764), (90.0, -329.067736, -0.0), (90.0, -331.965287, -0.0), (90.0, -338.658459, 0.0), (90.0, -350.0, 0.0)]),
        (0, 3, 0, 2, &[(40.0, -390.0, 0.0), (46.270872, -377.458256, 3.135436), (74.183823, -358.890418, 1.567718), (90.0, -350.0, 0.0)]),
        (0, 3, 0, 3, &[(40.0, -390.0, 0.0), (44.127145, -381.745709, 2.063573), (45.40539, -362.15589, 7.812694), (70.377023, -352.121655, 4.397567), (90.0, -350.0, 0.0)]),
        (0, 3, 0, 7, &[(40.0, -390.0, 0.0), (43.537444, -382.925112, 1.768722), (45.081973, -374.969689, 4.000896), (47.910393, -367.521852, 5.695335), (53.677387, -361.228934, 6.132247), (62.651416, -356.229699, 5.329882), (74.713369, -352.467709, 3.300933), (90.0, -350.0, 0.0)]),
        (0, 3, 1, 2, &[(40.0, -390.0, 0.0), (45.098597, -379.802806, 2.549299), (69.167703, -366.687825, 1.750518), (90.0, -355.508563, 0.0), (90.0, -350.0, 0.0)]),
        (0, 3, 1, 3, &[(40.0, -390.0, 0.0), (53.132847, -363.734307, 6.566423), (-0.214507, -297.957353, 31.634245), (90.0, -337.125342, 0.0), (90.0, -350.0, 0.0)]),
        (0, 3, 1, 7, &[(40.0, -390.0, 0.0), (51.390503, -367.218994, 5.695251), (39.5013, -340.541573, 14.887398), (130.819589, -363.859576, -9.822276), (96.641084, -339.968972, 0.136202), (91.854635, -335.138484, 0.057188), (90.0, -338.658459, 0.0), (90.0, -350.0, 0.0)]),
        (0, 3, 2, 2, &[(40.0, -390.0, 0.0), (45.098597, -379.802806, 2.549299), (69.167703, -366.687825, 1.750518), (90.0, -355.508563, 0.0), (90.0, -350.0, 0.0)]),
        (0, 3, 2, 3, &[(40.0, -390.0, 0.0), (48.479574, -373.040852, 4.239787), (34.689478, -328.717867, 18.915692), (90.0, -324.517601, -0.0), (90.0, -342.047264, -0.0), (90.0, -350.0, 0.0)]),
        (0, 3, 2, 7, &[(40.0, -390.0, 0.0), (51.390503, -367.218994, 5.695251), (39.59137, -340.361434, 14.932433), (130.575652, -362.911143, -9.513352), (97.343542, -340.720531, 0.343046), (90.0, -331.965287, -0.0), (90.0, -338.658459, 0.0), (90.0, -350.0, 0.0)]),
        (0, 3, 3, 2, &[(40.0, -390.0, 0.0), (45.098597, -379.802806, 2.549299), (69.167703, -366.687825, 1.750518), (90.0, -355.508563, 0.0), (90.0, -350.0, 0.0)]),
        (0, 3, 3, 3, &[(40.0, -390.0, 0.0), (48.479574, -373.040852, 4.239787), (34.689478, -328.717867, 18.915692), (90.0, -324.517601, -0.0), (90.0, -342.047264, -0.0), (90.0, -350.0, 0.0)]),
        (0, 3, 3, 7, &[(40.0, -390.0, 0.0), (51.390503, -367.218994, 5.695251), (39.59137, -340.361434, 14.932433), (129.653278, -364.755891, -9.974539), (90.0, -341.669543, -0.0), (90.0, -331.965287, -0.0), (90.0, -338.658459, -0.0), (90.0, -350.0, 0.0)]),
    ];
    for (set, ga, gb, deg, want) in cases {
        let b = if *set == 0 { &b_line } else { &b_cubic };
        let c = blend_curve_degree(&a, End::End, b, End::Start, lv[*ga], lv[*gb], 1.0, 1.0, false, *deg).unwrap();
        assert_eq!((c.degree, c.points.len()), (*deg, want.len()), "set {set} G{ga}/G{gb} degree {deg}");
        for (k, q) in want.iter().enumerate() {
            let d = c.points[k].distance(Vec3::new(q.0, q.1, q.2));
            assert!(d < 1e-4, "set {set} G{ga}/G{gb} degree {deg}, CV {k}: {d} mm from Alias");
        }
    }
}
