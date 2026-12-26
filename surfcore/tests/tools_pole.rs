// SPDX-License-Identifier: Apache-2.0
//! Extend, join, projection and Align with Alias' rule on a dome (one side closed to a point): at the point the derivative along the closed side is
//! only rounding, and whatever divides by it ran away (2026-12-26: new CVs up to 1e38 mm off, the first 7 mm of a projected line missing).
use surfcore::align_alias::{align_surface_alias, AliasAlign};
use surfcore::continuity::Level;
use surfcore::ops::{project_curve_pieces, surface_closest, surface_extend, surface_join, surface_split};
use surfcore::surface::Edge;
use surfcore::{NurbsCurve, NurbsSurface, Vec3};

const FAR: Vec3 = Vec3 { x: 20.0, y: -15.0, z: 3.0 };

/// A quarter dome, 100 mm (metres): rows from the tip (0, 0, 0.06) down; `side` 0..3: the closed side at u0, u1, v0, v1;
/// `noise`: the closed row a little apart, as knot insertion leaves it.
fn dome(at: Vec3, deg: usize, weights: bool, noise: bool, side: usize) -> NurbsSurface {
    let n = deg + 1;
    let h = std::f64::consts::FRAC_PI_2;
    let (mut p, mut w) = (vec![Vec3::ZERO; n * n], vec![1.0; n * n]);
    for i in 0..n {
        for j in 0..n {
            let (t, f) = (h * i as f64 / deg as f64, h * j as f64 / deg as f64);
            let mut q = at + Vec3::new(0.1 * t.sin() * f.cos(), 0.1 * t.sin() * f.sin(), if i < 2 { 0.06 } else { 0.06 * t.cos() });
            if i == 0 {
                q = at + Vec3::new(0.0, 0.0, 0.06);
                if noise {
                    let e = 1e-14 * (0.1 + at.norm());
                    q = q + Vec3::new(e * (j as f64 * 2.1).sin(), e * (j as f64 * 1.3 + 1.0).cos(), e * (j as f64 * 3.7).sin());
                }
            }
            let a = if side % 2 == 0 { i } else { n - 1 - i };
            let k = if side < 2 { a * n + j } else { j * n + a };
            p[k] = q;
            w[k] = if !weights { 1.0 } else if (i + 2 * j) % 3 == 0 { 1.4 } else { 0.8 };
        }
    }
    let k: Vec<f64> = (0..2 * n).map(|i| if i < n { 0.0 } else { 1.0 }).collect();
    NurbsSurface::new(deg, deg, k.clone(), k, n, n, p, if weights { Some(w) } else { None }).unwrap()
}

/// All of them, with a name.
fn domes(degs: &[usize]) -> Vec<(String, usize, Vec3, NurbsSurface)> {
    let mut r = Vec::new();
    for at in [Vec3::ZERO, FAR] {
        for &deg in degs {
            for (weights, noise) in [(false, false), (true, false), (false, true), (true, true)] {
                for side in 0..4 {
                    let name = format!("degree {deg}, weights {weights}, noise {noise}, side {side}, at {}", at.x);
                    r.push((name, side, at, dome(at, deg, weights, noise, side)));
                }
            }
        }
    }
    r
}

/// (a from the tip, b round) as (u, v).
fn uv(side: usize, a: f64, b: f64) -> (f64, f64) {
    let a = if side % 2 == 0 { a } else { 1.0 - a };
    if side < 2 { (a, b) } else { (b, a) }
}

#[test]
fn extend_beside_the_tip() {
    for (name, side, _, s) in domes(&[2, 3, 5]) {
        for edge in if side < 2 { ["V0", "V1"] } else { ["U0", "U1"] } {
            let e = surface_extend(&s, edge, 0.01).unwrap_or_else(|x| panic!("{name} {edge}: {x}"));
            let far = e.points.iter().map(|p| p.distance(s.points[0])).fold(0.0, f64::max);
            assert!(far < 0.3, "{name} {edge}: a CV {far} m away");
            for i in 0..=6 {
                for j in 0..=6 {
                    let (u, v) = uv(side, 0.05 + 0.95 * i as f64 / 6.0, j as f64 / 6.0);
                    let d = surface_closest(&e, s.point(u, v)).2;
                    assert!(d < 1e-9, "{name} {edge}: the surface itself moved by {d} m");
                }
            }
        }
    }
}

#[test]
fn halves_of_a_dome_are_joined_along_the_cut() {
    for (name, side, _, s) in domes(&[2, 3]) {
        let (a, b) = surface_split(&s, side >= 2, 0.4).unwrap();
        let (j, _) = surface_join(&a, &b).unwrap_or_else(|x| panic!("{name}: {x}"));
        for i in 0..=6 {
            for k in 0..=6 {
                let (u, v) = uv(side, i as f64 / 6.0, k as f64 / 6.0);
                let d = surface_closest(&j, s.point(u, v)).2;
                assert!(d < 1e-6, "{name}: off by {d} m");
            }
        }
    }
}

#[test]
fn a_line_from_the_tip_is_projected_whole() {
    for (name, _, at, s) in domes(&[2, 3, 5]) {
        let line = NurbsCurve::new(1, vec![0.0, 0.0, 1.0, 1.0], vec![at + Vec3::new(0.0, 0.0, 0.09), at + Vec3::new(0.05, 0.025, 0.09)], None).unwrap();
        let r = project_curve_pieces(&line, &s, Some(Vec3::new(0.0, 0.0, -1.0)), 200);
        assert_eq!(r.len(), 1, "{name}: {} pieces", r.len());
        let p = &r[0].1;
        let flat = |q: Vec3| Vec3::new(q.x, q.y, 0.0);
        let len = flat(p[0]).distance(flat(p[p.len() - 1]));
        assert!((len - 0.05f64.hypot(0.025)).abs() < 1e-8, "{name}: {len} m long");
        let step = p.windows(2).map(|w| w[0].distance(w[1])).fold(0.0, f64::max);
        assert!(step < 0.002, "{name}: a gap of {step} m");
    }
}

#[test]
fn align_beside_the_tip() {
    for (name, side, at, m) in domes(&[2, 3]) {
        // a sheet from the dome's edge beside the tip outwards, and another dome there whose tip is the same point
        let edge = if side < 2 { Edge::V1 } else { Edge::U1 };
        let mut p = Vec::new();
        for i in 0..4 {
            let (u, v) = uv(side, i as f64 / 3.0, 1.0);
            for j in 0..4 {
                let x = j as f64;
                p.push(m.point(u, v) + Vec3::new(-0.02 * x, 0.004 * x, 0.002 * x + 0.003 * x * x));
            }
        }
        let k = vec![0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0];
        let sheet = NurbsSurface::new(3, 3, k.clone(), k, 4, 4, p, None).unwrap();
        let mut next = dome(at, 3, false, false, 0);
        for q in next.points.iter_mut() {
            let r = *q - at;
            *q = at + Vec3::new(-r.y, r.x, r.z);
        }
        for (what, s) in [("sheet", &sheet), ("dome", &next)] {
            for (level, skew) in [(Level::G1, false), (Level::G1, true), (Level::G2, false), (Level::G2, true)] {
                let o = AliasAlign { continuity: level, skew: (skew, skew), refine_tol: Some(1e-5), ..Default::default() };
                let r = align_surface_alias(&m, edge, s, Edge::V0, &o).unwrap_or_else(|x| panic!("{name} {what} {level:?}: {x}")).result;
                let far = r.points.iter().map(|q| q.distance(at)).fold(0.0, f64::max);
                assert!(far < 0.3, "{name} {what} {level:?} skew {skew}: a CV {far} m away");
                for i in 1..40 {
                    let (q, n) = r.point_normal(i as f64 / 40.0, 0.0);
                    let (u, v, d) = surface_closest(&m, q);
                    let turn = n.cross(m.point_normal(u, v).1).norm().asin().to_degrees();
                    assert!(d < 2e-5 && turn < 0.2, "{name} {what} {level:?} skew {skew}: gap {d} m, {turn} degrees at {i}");
                }
            }
        }
        // a dome's side onto the sheet: its tip stays a tip
        if m.weights.is_none() {
            let r = align_surface_alias(&sheet, Edge::V0, &m, edge, &AliasAlign { continuity: Level::G2, ..Default::default() }).unwrap().result;
            let tip = |b: f64| { let (u, v) = uv(side, 0.0, b); r.point(u, v) };
            let far = r.points.iter().map(|q| q.distance(at)).fold(0.0, f64::max);
            assert!(tip(0.0).distance(tip(1.0)) < 1e-11 && tip(0.0).distance(tip(0.5)) < 1e-11 && far < 0.3, "{name}: the tip opened, or a CV {far} m away");
        }
    }
}
