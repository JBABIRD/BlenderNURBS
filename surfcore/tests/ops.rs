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

#[test]
fn curve_fillet_matches_alias_2027_1() {
    // Alias 2027.1 Curve Fillet with its defaults (Center Radius 5 mm, degree 5, 1 span) between the
    // lines (100,0)-(0,0) and (0,0)-(100 cos phi, 100 sin phi), turned through history and read over
    // the Alias API (alias_check/FILLET_ARC_2027.md): the fillet's six CVs (x, y) for each phi.
    let alias: [(f64, [(f64, f64); 6]); 6] = [
        (30.0, [(18.7172246, 0.0), (15.8918098, 0.0), (13.4394448, 1.9896678), (12.6337345, 4.9966196), (13.762711, 7.9459049), (16.209592, 9.3586123)]),
        (60.0, [(8.6666581, 0.0), (6.4711893, 0.0), (4.4469699, 1.2041305), (3.2662925, 3.2491236), (3.2355946, 5.6042143), (4.3333291, 7.5055461)]),
        (90.0, [(5.0006226, 0.0), (3.3883889, 0.0), (1.8428749, 0.6497435), (0.6497435, 1.8428749), (0.0, 3.3883889), (0.0, 5.0006226)]),
        (120.0, [(2.8867818, 0.0), (1.8274995, 0.0), (0.7869375, 0.2805168), (-0.1505341, 0.8217662), (-0.9137497, 1.582661), (-1.4433909, 2.5000263)]),
        (150.0, [(1.3397462, 0.0), (0.8146486, 0.0), (0.2918176, 0.0689319), (-0.2182556, 0.2056056), (-0.7055064, 0.4073243), (-1.1602542, 0.6698731)]),
        (170.0, [(0.4374433, 0.0), (0.262855, 0.0), (0.0883498, 0.0076203), (-0.0856844, 0.0228463), (-0.2588616, 0.0456443), (-0.4307976, 0.0759612)]),
    ];
    for (phi, cvs) in alias {
        let (c, s) = (phi.to_radians().cos(), phi.to_radians().sin());
        let a = NurbsCurve::bezier(vec![v(100.0, 0.0, 0.0), v(0.0, 0.0, 0.0)]).unwrap();
        let b = NurbsCurve::bezier(vec![v(0.0, 0.0, 0.0), v(100.0 * c, 100.0 * s, 0.0)]).unwrap();
        let (arc, _, _) = curve_fillet(&a, &b, 5.0, v(0.0, 0.0, 1.0)).unwrap();
        assert_eq!((arc.degree, arc.points.len()), (5, 6));
        for (k, q) in cvs.iter().enumerate() {
            let d = arc.points[k].distance(v(q.0, q.1, 0.0));
            assert!(d < 1e-4, "phi {phi}, CV {k}: {d} mm from Alias");
        }
    }
}

#[test]
fn curve_fillet_circular_on_the_circle() {
    // Section Type G1 Circular: the contacts where the circle of the radius touches the lines, the middle on it
    let a = NurbsCurve::bezier(vec![v(100.0, 0.0, 0.0), v(0.0, 0.0, 0.0)]).unwrap();
    let b = NurbsCurve::bezier(vec![v(0.0, 0.0, 0.0), v(0.0, 100.0, 0.0)]).unwrap();
    let (arc, _, _) = surfcore::ops::curve_fillet_circular(&a, &b, 5.0, v(0.0, 0.0, 1.0)).unwrap();
    assert!(arc.points[0].distance(v(5.0, 0.0, 0.0)) < 1e-6, "{:?}", arc.points[0]);
    assert!(arc.points[5].distance(v(0.0, 5.0, 0.0)) < 1e-6);
    let (u0, u1) = arc.domain();
    let m = arc.point(0.5 * (u0 + u1));
    assert!((m.distance(v(5.0, 5.0, 0.0)) - 5.0).abs() < 1e-9, "{m:?}");
}

#[test]
fn rational_surfaces_extend_exactly() {
    // a quarter cylinder (rational, radius 30 about y): both across and along the curvature it stays on the cylinder
    let w = std::f64::consts::FRAC_1_SQRT_2;
    let row = [(30.0, 0.0, 1.0), (30.0, 30.0, w), (0.0, 30.0, 1.0)];
    let pts = row.iter().flat_map(|&(x, z, _)| [v(x, 0.0, z), v(x, 50.0, z)]).collect();
    let ws = row.iter().flat_map(|&(_, _, w)| [w, w]).collect();
    let s = NurbsSurface::new(2, 1, vec![0.0, 0.0, 0.0, 1.0, 1.0, 1.0], vec![0.0, 0.0, 1.0, 1.0], 3, 2, pts, Some(ws)).unwrap();
    for edge in ["U0", "U1", "V0", "V1"] {
        let e = surface_extend(&s, edge, 10.0).unwrap();
        let ((a, b), (c, d)) = (e.domain_u(), e.domain_v());
        let mut off = 0.0f64;
        for i in 0..=20 {
            for j in 0..=4 {
                let p = e.point(a + (b - a) * i as f64 / 20.0, c + (d - c) * j as f64 / 4.0);
                off = off.max(((p.x * p.x + p.z * p.z).sqrt() - 30.0).abs());
            }
        }
        assert!(off < 1e-9, "{edge}: {off} off the cylinder");
        let ys: Vec<f64> = (0..=8).map(|j| e.point(a, c + (d - c) * j as f64 / 8.0).y).collect();
        let len = ys.iter().fold(f64::MIN, |m, &y| m.max(y)) - ys.iter().fold(f64::MAX, |m, &y| m.min(y));
        assert!((len - if edge.starts_with('V') { 60.0 } else { 50.0 }).abs() < 1e-9, "{edge}: length {len}");
    }
}

#[test]
fn closest_point_never_moves_away_from_its_start() {
    // Newton could jump out of the valley it started in and end much farther away (a point on the curve came back
    // 18 mm off): from any start the result is at least as close as the start
    let mut seed = 7u64;
    let mut rnd = move || {
        seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
        (seed >> 33) as f64 / (1u64 << 31) as f64
    };
    for _ in 0..40 {
        let (p, m) = (3usize, 8usize);
        let mut inner: Vec<f64> = (0..m - p - 1).map(|_| rnd()).collect();
        inner.sort_by(|a, b| a.partial_cmp(b).unwrap());
        let k: Vec<f64> = [vec![0.0; p + 1], inner, vec![1.0; p + 1]].concat();
        let c = NurbsCurve::new(p, k.clone(), (0..m).map(|i| v(3.0 * i as f64, 8.0 * rnd(), 8.0 * rnd())).collect(), None).unwrap();
        let pts = (0..m * m).map(|i| v(10.0 * (i / m) as f64 + 6.0 * rnd(), 10.0 * (i % m) as f64 + 6.0 * rnd(), 30.0 * rnd())).collect();
        let s = NurbsSurface::new(p, p, k.clone(), k, m, m, pts, None).unwrap();
        for _ in 0..40 {
            let (a, b, t, g) = (rnd(), rnd(), rnd(), rnd());
            let q = c.point(a);
            let r = c.point(c.closest_param_near(q, b)).distance(q);
            assert!(r <= c.point(b).distance(q) * (1.0 + 1e-9), "curve: {r} from the point, start {}", c.point(b).distance(q));
            let q = s.point(a, b);
            let w = surfcore::iges_read::project_uv(&s, q, Some((t, g)));
            let (r, r0) = (s.point(w.0, w.1).distance(q), s.point(t, g).distance(q));
            assert!(r <= r0 * (1.0 + 1e-9), "surface: {r} from the point, start {r0}");
        }
    }
}

#[test]
fn normal_at_a_pole_is_the_limit() {
    // a quarter circle turned about z: the row of CVs at the pole is one point
    let w = std::f64::consts::FRAC_1_SQRT_2;
    let k = vec![0.0, 0.0, 0.0, 1.0, 1.0, 1.0];
    let (mut pts, mut ws) = (Vec::new(), Vec::new());
    for &(r, z, a) in &[(0.0, 50.0, 1.0), (50.0, 50.0, w), (50.0, 0.0, 1.0)] {
        for &(x, y, b) in &[(1.0, 0.0, 1.0), (1.0, 1.0, w), (0.0, 1.0, 1.0)] {
            pts.push(v(r * x, r * y, z));
            ws.push(a * b);
        }
    }
    let s = NurbsSurface::new(2, 2, k.clone(), k, 3, 3, pts, Some(ws)).unwrap();
    for i in 0..=8 {
        let (p, n) = s.point_normal(0.0, i as f64 / 8.0);
        assert!(p.distance(v(0.0, 0.0, 50.0)) < 1e-12 && (n.z.abs() - 1.0).abs() < 1e-9, "{n:?}");
    }
}

#[test]
fn closest_point_crosses_the_seam_of_a_closed_shape() {
    // a periodic ring (uniform knots, the first CVs again at the end), uneven so that the nearest sample of a point just
    // before the seam is the domain's other end: the search stopped there, millimetres off
    let ring: Vec<Vec3> = (0..9)
        .map(|i| {
            let a = [0.0, 0.5, 1.2, 2.0, 2.9, 3.7, 4.4, 5.1, 5.6][i % 9];
            v(50.0 * f64::cos(a), 50.0 * f64::sin(a), 0.0)
        })
        .collect();
    let p = 3usize;
    let row: Vec<Vec3> = ring.iter().chain(&ring[..p]).copied().collect();
    let k: Vec<f64> = (0..row.len() + p + 1).map(|i| i as f64 - p as f64).collect();
    let c = NurbsCurve::new(p, k.clone(), row.clone(), None).unwrap();
    let pts: Vec<Vec3> = row.iter().flat_map(|q| [*q, v(1.2 * q.x, 1.2 * q.y, 80.0)]).collect();
    let s = NurbsSurface::new(p, 1, k, vec![0.0, 0.0, 1.0, 1.0], row.len(), 2, pts, None).unwrap();
    let (lo, hi) = c.domain();
    for i in 0..=2000 {
        let u = lo + (hi - lo) * i as f64 / 2000.0;
        let q = c.point(u);
        let r = c.point(c.closest_param(q)).distance(q);
        assert!(r < 1e-6, "curve at {u}: {r} off");
        let q = s.point(u, (i % 11) as f64 / 10.0);
        let r = surface_closest(&s, q).2;
        assert!(r < 1e-6, "surface at {u}: {r} off");
    }
}

#[test]
fn closest_point_on_shapes_with_corners() {
    // a zigzag line and its extrusion: the nearest sample can lie on the neighbouring leg, and the search stopped at the
    // corner between them (millimetres off a point that lies on the shape)
    let row = [v(0.0, 0.0, 0.0), v(40.0, 30.0, 0.0), v(42.0, 0.0, 0.0), v(60.0, 50.0, 0.0), v(80.0, 0.0, 0.0), v(81.0, 60.0, 0.0)];
    let k = vec![0.0, 0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 5.0];
    let c = NurbsCurve::new(1, k.clone(), row.to_vec(), None).unwrap();
    let pts: Vec<Vec3> = row.iter().flat_map(|q| [*q, v(q.x, q.y, 50.0)]).collect();
    let s = NurbsSurface::new(1, 1, k, vec![0.0, 0.0, 1.0, 1.0], 6, 2, pts, None).unwrap();
    for i in 0..=2000 {
        let u = 5.0 * i as f64 / 2000.0;
        let q = c.point(u);
        let r = c.point(c.closest_param(q)).distance(q);
        assert!(r < 1e-9, "curve at {u}: {r} off");
        let q = s.point(u, (i % 11) as f64 / 10.0);
        let r = surface_closest(&s, q).2;
        assert!(r < 1e-9, "surface at {u}: {r} off");
    }
}

// ---------------------------------------------------------------- robustness sweep, curve tools

/// A pipe round the z axis (r 30, z 0..80) as Revolve makes it, its seam at `a0` degrees.
fn sweep_pipe(a0: f64) -> NurbsSurface {
    let (c, s) = (a0.to_radians().cos(), a0.to_radians().sin());
    let l = NurbsCurve::new(1, vec![0.0, 0.0, 1.0, 1.0], vec![Vec3::new(30.0 * c, 30.0 * s, 0.0), Vec3::new(30.0 * c, 30.0 * s, 80.0)], None).unwrap();
    surfcore::surfaces::revolve(&l, Vec3::new(0.0, 0.0, 0.0), Vec3::new(0.0, 0.0, 1.0), 360.0, 5, 4).unwrap()
}

#[test]
fn project_pieces_stop_at_the_seam() {
    // a line beside the pipe, projected along x onto its near wall: the same length in all with the seam in the wall or not
    let c = NurbsCurve::new(1, vec![0.0, 0.0, 1.0, 1.0], vec![Vec3::new(60.0, -12.0, 30.0), Vec3::new(60.0, 12.0, 45.0)], None).unwrap();
    let mut lens = vec![];
    for a0 in [0.0, 90.0, 200.0] {
        let s = sweep_pipe(a0);
        let pieces = project_curve_pieces(&c, &s, Some(Vec3::new(1.0, 0.0, 0.0)), 200);
        let mut len = 0.0;
        for (uv, p) in &pieces {
            for (q, x) in uv.iter().zip(p) {
                assert!(s.point(q.0, q.1).distance(*x) < 1e-6);
                assert!(x.x > 25.0, "on the far wall: {x:?}");
            }
            len += p.windows(2).map(|w| w[0].distance(w[1])).sum::<f64>();
        }
        lens.push(len);
    }
    assert!(lens.iter().all(|l| (l - lens[1]).abs() < 1e-2), "{lens:?}");
}

#[test]
fn project_pieces_end_on_the_edge() {
    // a curve that leaves the plate and comes back
    let s = NurbsSurface::new(1, 1, vec![0.0, 0.0, 1.0, 1.0], vec![0.0, 0.0, 1.0, 1.0], 2, 2,
        vec![Vec3::new(0.0, 0.0, 0.0), Vec3::new(0.0, 80.0, 0.0), Vec3::new(100.0, 0.0, 0.0), Vec3::new(100.0, 80.0, 0.0)], None).unwrap();
    let c = NurbsCurve::new(2, vec![0.0, 0.0, 0.0, 1.0, 1.0, 1.0], vec![Vec3::new(10.0, 60.0, 30.0), Vec3::new(50.0, 140.0, 30.0), Vec3::new(90.0, 60.0, 30.0)], None).unwrap();
    let pieces = project_curve_pieces(&c, &s, Some(Vec3::new(0.0, 0.0, 1.0)), 100);
    assert_eq!(pieces.len(), 2);
    assert!((pieces[0].1.last().unwrap().y - 80.0).abs() < 1e-6 && (pieces[1].1[0].y - 80.0).abs() < 1e-6);
}

#[test]
fn extend_by_many_times_the_length() {
    let c = NurbsCurve::new(3, vec![0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0],
        vec![Vec3::new(0.0, 0.0, 0.0), Vec3::new(0.4, 0.2, 0.0), Vec3::new(0.8, 0.25, 0.0), Vec3::new(1.2, 0.1, 0.0)], None).unwrap();
    let len = |c: &NurbsCurve| {
        let (a, b) = c.domain();
        let p: Vec<Vec3> = (0..=20000).map(|i| c.point(a + (b - a) * i as f64 / 20000.0)).collect();
        p.windows(2).map(|w| w[0].distance(w[1])).sum::<f64>()
    };
    for l in [0.5, 5.0, 20.0] {
        let got = len(&curve_extend(&c, true, l).unwrap()) - len(&c);
        assert!((got - l).abs() < 1e-3 * l, "{got} for {l}");
    }
}

#[test]
fn fillet_in_the_picked_corner() {
    // crossing lines: the corner of the two picked points, whatever the lines' directions
    let line = |a: Vec3, b: Vec3| NurbsCurve::new(1, vec![0.0, 0.0, 1.0, 1.0], vec![a, b], None).unwrap();
    let z = Vec3::new(0.0, 0.0, 1.0);
    for (sx, sy) in [(1.0, 1.0), (1.0, -1.0), (-1.0, 1.0), (-1.0, -1.0)] {
        for turn in 0..4 {
            let mut a = line(Vec3::new(-40.0, 0.0, 0.0), Vec3::new(40.0, 0.0, 0.0));
            let mut b = line(Vec3::new(0.0, -40.0, 0.0), Vec3::new(0.0, 40.0, 0.0));
            if turn & 1 == 1 { a = a.reversed(); }
            if turn & 2 == 2 { b = b.reversed(); }
            let near = Some((Vec3::new(30.0 * sx, 0.0, 0.0), Vec3::new(0.0, 30.0 * sy, 0.0)));
            let (f, ua, ub) = curve_fillet_circular_near(&a, &b, 5.0, z, near).unwrap();
            let (t0, t1) = f.domain();
            let m = f.point(0.5 * (t0 + t1));
            assert!(m.x * sx > 0.0 && m.y * sy > 0.0, "{m:?}");
            assert!((a.point(ua).x - 5.0 * sx).abs() < 1e-6 && (b.point(ub).y - 5.0 * sy).abs() < 1e-6);
        }
    }
}

/// An eighth of a sphere offset by 5: its radius everywhere, also at the pole, where u's derivative is nothing
/// (the normal there was rounding noise: the offset had a dent of 5 and 67 x 67 CVs).
#[test]
fn surface_offset_at_a_pole() {
    let s = std::f64::consts::FRAC_1_SQRT_2;
    let (arc, w) = ([(1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], [1.0, s, 1.0]);
    let (mut pts, mut ws) = (vec![], vec![]);
    for (c, a) in arc.iter().zip(w) {
        for (p, b) in arc.iter().zip(w) {
            pts.push(surfcore::Vec3::new(c.0 * p.0, c.1 * p.0, p.1) * 50.0);
            ws.push(a * b);
        }
    }
    let k = vec![0.0, 0.0, 0.0, 1.0, 1.0, 1.0];
    let o = surfcore::NurbsSurface::new(2, 2, k.clone(), k, 3, 3, pts, Some(ws)).unwrap();
    for d in [5.0, -5.0] {
        let (q, _) = surfcore::ops::surface_offset_tol(&o, d, 0.1).unwrap();
        assert!(q.count_u * q.count_v < 200, "{} x {}", q.count_u, q.count_v);
        for i in 0..441 {
            let r = q.point((i % 21) as f64 / 20.0, (i / 21) as f64 / 20.0).norm();
            assert!((r - 50.0 - d).abs() < 0.1, "{d}: {r}");
        }
    }
}

/// Two flat faces crossing exactly along a line of the search grid (three quarters up the second one), turned by a matrix
/// in single precision as Blender's: one curve from edge to edge (before 2026-12-27 now and then two or three pieces that overlapped by 0.002 mm).
#[test]
fn intersection_along_a_grid_line_is_one_curve() {
    let k = vec![0.0, 0.0, 1.0, 1.0];
    let (mut x, mut broken) = (7u64, 0);
    let mut next = || {
        x = x.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
        (x >> 33) as f64 / (1u64 << 31) as f64
    };
    for _ in 0..400 {
        let (p, q, r) = (6.3 * next(), 6.3 * next(), 6.3 * next());
        let turned = |v: [f64; 3]| {
            let (a, b) = (v[0] * p.cos() - v[1] * p.sin(), v[0] * p.sin() + v[1] * p.cos());
            let (a, c) = (a * q.cos() - v[2] * q.sin(), a * q.sin() + v[2] * q.cos());
            let (b, c) = (b * r.cos() - c * r.sin(), b * r.sin() + c * r.cos());
            [(1.6 * a) as f32 as f64, (1.6 * b) as f32 as f64, (1.6 * c) as f32 as f64]
        };
        let m = [turned([1.0, 0.0, 0.0]), turned([0.0, 1.0, 0.0]), turned([0.0, 0.0, 1.0])];         // the object's matrix, by columns
        let turn = |v: [f64; 3]| {
            let c = |i: usize, o: f64| m[0][i] * v[0] + m[1][i] * v[1] + m[2][i] * v[2] + o;
            Vec3::new(c(0, 40.3), c(1, 25.7), c(2, -60.1))
        };
        let flat = |c: [[f64; 3]; 4]| NurbsSurface::new(1, 1, k.clone(), k.clone(), 2, 2, c.iter().map(|&v| turn(v)).collect(), None).unwrap();
        let top = flat([[-50.0, -40.0, 10.0], [-50.0, 40.0, 10.0], [50.0, -40.0, 10.0], [50.0, 40.0, 10.0]]);
        let wall = flat([[10.0, -60.0, -20.0], [10.0, 60.0, -20.0], [10.0, -60.0, 20.0], [10.0, 60.0, 20.0]]);
        let got = intersect_surfaces(&top, &wall, 40);
        let len = |c: &Vec<(Vec3, (f64, f64), (f64, f64))>| c[0].0.distance(c[c.len() - 1].0);
        if got.len() != 1 || (len(&got[0]) - 128.0).abs() > 0.8 {        // (a quarter of a cell: the callers carry ends on to the edge)
            broken += 1;
        }
    }
    assert_eq!(broken, 0, "of 400");
}
