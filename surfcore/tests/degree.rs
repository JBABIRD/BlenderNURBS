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

fn bumpy_cubic(knots: Vec<f64>) -> NurbsSurface {
    let n = knots.len() - 4;
    let mut pts = Vec::new();
    for i in 0..n {
        for j in 0..n {
            let (x, y) = (-100.0 + 200.0 * i as f64 / (n - 1) as f64, -100.0 + 200.0 * j as f64 / (n - 1) as f64);
            pts.push(Vec3::new(x, y, 30.0 - 0.003 * (x * x + y * y) + 8.0 * ((i + 2 * j) as f64).sin()));
        }
    }
    NurbsSurface::new(3, 3, knots.clone(), knots, n, n, pts, None).unwrap()
}

fn surface_gap(a: &NurbsSurface, b: &NurbsSurface) -> f64 {
    let ((u0, u1), (v0, v1)) = (a.domain_u(), a.domain_v());
    let mut d: f64 = 0.0;
    for i in 0..=40 {
        for j in 0..=40 {
            let (u, v) = (u0 + (u1 - u0) * i as f64 / 40.0, v0 + (v1 - v0) * j as f64 / 40.0);
            d = d.max(a.point(u, v).distance(b.point(u, v)));
        }
    }
    d
}

/// The multiplicity of each distinct interior knot, and the end clamps.
fn interior(knots: &[f64], p: usize) -> (Vec<(f64, usize)>, bool) {
    let mut out: Vec<(f64, usize)> = Vec::new();
    let (a, b) = (knots[0], knots[knots.len() - 1]);
    let clamped = knots[..=p].iter().all(|&k| k == a) && knots[knots.len() - p - 1..].iter().all(|&k| k == b);
    for &k in &knots[p + 1..knots.len() - p - 1] {
        match out.last_mut() {
            Some((v, m)) if *v == k => *m += 1,
            _ => out.push((k, 1)),
        }
    }
    (out, clamped)
}

#[test]
fn raising_split_pieces_with_rounded_knots_is_exact() {
    // Split pieces of multi-span cubics (Multi Blend stress test, 2026-12-21): the split leaves 0.4999999999999999 beside
    // the end knot 0.5, which made "degree change: singular system" when raised to 7.
    for knots in [
        vec![0.0, 0.0, 0.0, 0.0, 1.0 / 3.0, 2.0 / 3.0, 1.0, 1.0, 1.0, 1.0],
        vec![0.0, 0.0, 0.0, 0.0, 1.0 / 6.0, 2.0 / 6.0, 3.0 / 6.0, 4.0 / 6.0, 5.0 / 6.0, 1.0, 1.0, 1.0, 1.0],
    ] {
        let b = bumpy_cubic(knots);
        let (_a, rest) = surfcore::ops::surface_split(&b, true, 1.0 / 3.0).unwrap();
        let (_m, c) = surfcore::ops::surface_split(&rest, true, 0.5).unwrap();
        let (_lo, r) = surfcore::ops::surface_split(&c, false, 1.0 / 3.0).unwrap();
        let (piece, _hi) = surfcore::ops::surface_split(&r, false, 0.5).unwrap();
        assert!(piece.knots_v.windows(2).any(|w| w[0] != w[1] && w[1] - w[0] < 1e-12), "the case still has a rounded knot");
        let mut e = piece.clone();
        for along_u in [true, false] {
            let (s, dev) = surface_with_degree(&e, along_u, 7).unwrap();
            assert!(dev < 1e-9 * 200.0, "deviation {dev}");
            e = s;
        }
        assert_eq!((e.degree_u, e.degree_v), (7, 7));
        assert!(surface_gap(&piece, &e) < 1e-9 * 200.0);
        // the knots: clamped ends, every interior knot of the piece with its multiplicity + 4, nothing from the rounding
        for (k_old, k_new) in [(&piece.knots_u, &e.knots_u), (&piece.knots_v, &e.knots_v)] {
            let (old, _) = interior(k_old, 3);
            let (new, clamped) = interior(k_new, 7);
            assert!(clamped);
            let want: Vec<(f64, usize)> = old.into_iter().filter(|&(v, _)| v - k_new[0] > 1e-9 && k_new[k_new.len() - 1] - v > 1e-9)
                .map(|(v, m)| (v, m + 4)).collect();
            assert_eq!(new, want);
        }
    }
}

#[test]
fn raising_a_two_by_two_span_surface_to_seven() {
    // 5 x 5 CVs, two spans each way: interior knot 0.5 of multiplicity 1 + 4 = 5, 13 x 13 CVs, shape within 1e-9 relative
    let s = bumpy_cubic(vec![0.0, 0.0, 0.0, 0.0, 0.5, 1.0, 1.0, 1.0, 1.0]);
    let (a, _) = surface_with_degree(&s, true, 7).unwrap();
    let (b, dev) = surface_with_degree(&a, false, 7).unwrap();
    assert_eq!((b.count_u, b.count_v), (13, 13));
    assert_eq!(b.knots_u, [vec![0.0; 8], vec![0.5; 5], vec![1.0; 8]].concat());
    assert!(dev < 1e-9 * 200.0 && surface_gap(&s, &b) < 1e-9 * 200.0, "{dev}");
}

#[test]
fn raising_an_unclamped_curve_keeps_its_domain_exactly() {
    // uniform (unclamped) knots: the new curve is clamped on the old domain [2, 4] and the same point set there
    let c = NurbsCurve::new(
        2,
        vec![0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
        vec![Vec3::new(0.0, 0.0, 0.0), Vec3::new(10.0, 20.0, 0.0), Vec3::new(30.0, 5.0, 2.0), Vec3::new(45.0, 12.0, 0.0)],
        None,
    )
    .unwrap();
    for p in [3, 5, 7] {
        let (e, dev) = curve_with_degree(&c, p).unwrap();
        assert_eq!(e.domain(), (2.0, 4.0));
        let (inner, clamped) = interior(&e.knots, p);
        assert!(clamped && inner == vec![(3.0, 1 + p - 2)], "{:?}", e.knots);
        assert!(dev < 1e-10, "degree {p}: {dev}");
    }
}
