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
