// SPDX-License-Identifier: Apache-2.0
//! Surface Checker: the change of curvature across an edge against finite differences, and made-up joints of known continuity.

use surfcore::surfcheck::{doubles, jump2, jump3, measure, section_change, shared_edges, single, Part};
use surfcore::{NurbsSurface, Vec3};

fn bez(nu: usize, nv: usize, f: impl Fn(f64, f64) -> Vec3) -> NurbsSurface {
    let mut p = Vec::new();
    for i in 0..nu {
        for j in 0..nv {
            p.push(f(i as f64 / (nu - 1) as f64, j as f64 / (nv - 1) as f64));
        }
    }
    NurbsSurface::bezier(nu, nv, p).unwrap()
}

/// The height field z = sum c[k] x^k (+ a term in y) over x0..x1, y 0..100, exactly, as a Bezier surface of degree 5 x 2.
fn field(c: [f64; 6], x0: f64, x1: f64) -> NurbsSurface {
    let bin = |n: usize, k: usize| (0..k).fold(1.0, |b, i| b * (n - i) as f64 / (i + 1) as f64);
    // the polynomial in t, x = x0 + (x1 - x0) t
    let mut q = [0.0; 6];
    for (k, ck) in c.iter().enumerate() {
        for (j, qj) in q.iter_mut().enumerate().take(k + 1) {
            *qj += ck * bin(k, j) * x0.powi((k - j) as i32) * (x1 - x0).powi(j as i32);
        }
    }
    let mut p = Vec::new();
    for i in 0..6 {
        let z: f64 = (0..=i).map(|j| bin(i, j) / bin(5, j) * q[j]).sum();
        for j in 0..3 {
            // y^2 / 2000 as a Bezier parabola over 0..100
            let zy = [0.0, 0.0, 5.0][j];
            p.push(Vec3::new(x0 + (x1 - x0) * i as f64 / 5.0, 50.0 * j as f64, z + zy));
        }
    }
    NurbsSurface::bezier(6, 3, p).unwrap()
}

/// The height of the surface over its tangent plane at `p`, at the way `x` along `c` in the plane square to `t`.
fn height(s: &NurbsSurface, uv: (f64, f64), p: Vec3, n: Vec3, c: Vec3, t: Vec3, x: f64) -> f64 {
    let (mut u, mut v) = uv;
    for _ in 0..30 {
        let d = s.derivatives(u, v, 1);
        let r = d[0][0] - p;
        let (e1, e2) = (x - r.dot(c), -r.dot(t));
        let (a, b, g, h) = (d[1][0].dot(c), d[0][1].dot(c), d[1][0].dot(t), d[0][1].dot(t));
        let det = a * h - b * g;
        u += (e1 * h - b * e2) / det;
        v += (a * e2 - e1 * g) / det;
    }
    (s.point(u, v) - p).dot(n)
}

#[test]
fn change_of_curvature_against_finite_differences() {
    let s = bez(5, 5, |a, b| Vec3::new(120.0 * a + 9.0 * b * b, 90.0 * b + 7.0 * a * b, 25.0 * (2.1 * a + 0.3).sin() + 14.0 * (1.7 * b - a).cos() + 12.0 * a * b));
    for (u, v, w) in [(0.3, 0.4, 0.2), (0.6, 0.7, 1.4), (0.45, 0.2, 2.5), (0.7, 0.5, -0.9)] {
        let d = s.derivatives(u, v, 3);
        let n = d[1][0].cross(d[0][1]).normalized(1e-300).unwrap();
        let e = d[1][0].normalized(1e-300).unwrap();
        let c: Vec3 = e * f64::cos(w) + n.cross(e) * f64::sin(w);
        let t = n.cross(c);
        let (k, dk) = section_change(&d, n, c);
        // where the cut is level (h' = 0): k = h'', k' = h'''
        let h = 0.5;
        let z = |x: f64| height(&s, (u, v), s.point(u, v), n, c, t, x);
        let two = (-z(2.0 * h) + 16.0 * z(h) - 30.0 * z(0.0) + 16.0 * z(-h) - z(-2.0 * h)) / (12.0 * h * h);
        let three = (-z(3.0 * h) + 8.0 * z(2.0 * h) - 13.0 * z(h) + 13.0 * z(-h) - 8.0 * z(-2.0 * h) + z(-3.0 * h)) / (8.0 * h * h * h);
        assert!((k - two).abs() < 1e-6 * k.abs().max(1e-3), "k {k} {two}");
        assert!((dk - three).abs() < 1e-4 * dk.abs().max(1e-5), "k' {dk} {three}");
    }
}

#[test]
fn no_change_of_curvature_on_a_sphere_and_none_by_the_parameters() {
    // the same polynomial surface with other parameters (degree raised by a square in u): the same numbers
    let c = [3.0, 0.1, 2e-3, -1.5e-5, 4e-8, 0.0];
    let s = field(c, 0.0, 100.0);
    let d = s.derivatives(0.4, 0.3, 3);
    let n = d[1][0].cross(d[0][1]).normalized(1e-300).unwrap();
    let dir = d[1][0].normalized(1e-300).unwrap();
    let a = section_change(&d, n, dir);
    // by hand from the chain rule of u = r + 0.7 r^2 at u = 0.4
    let r = (-1.0 + f64::sqrt(1.0 + 4.0 * 0.7 * 0.4)) / 1.4;
    let (u1, u2) = (1.0 + 1.4 * r, 1.4);
    let mut e = d.clone();
    e[1][0] = d[1][0] * u1;
    e[2][0] = d[2][0] * (u1 * u1) + d[1][0] * u2;
    e[3][0] = d[3][0] * (u1 * u1 * u1) + d[2][0] * (3.0 * u1 * u2);
    e[1][1] = d[1][1] * u1;
    e[1][2] = d[1][2] * u1;
    e[2][1] = d[2][1] * (u1 * u1) + d[1][1] * u2;
    let b = section_change(&e, n, dir);
    assert!((a.0 - b.0).abs() < 1e-14 && (a.1 - b.1).abs() < 1e-15, "{a:?} {b:?}");
}

fn joint(b: NurbsSurface) -> (f64, f64, f64, f64, usize) {
    let c = [0.0, 0.0, 1e-3, 5e-6, 0.0, 0.0];
    let parts = [Part::new(field(c, 0.0, 100.0), vec![], 30.0), Part::new(b, vec![], 30.0)];
    let runs = shared_edges(&parts, &[], 0.5, 0.01);
    let m: Vec<_> = runs.iter().flat_map(|r| measure(&parts, &[], r, 0.01, 1e-5)).collect();
    let top = |f: &dyn Fn(&surfcore::surfcheck::Sample) -> f64| m.iter().map(f).fold(0.0, f64::max);
    (top(&|m| m.gap), top(&|m| m.angle), top(&|m| jump2(m.ka, m.kb, 1e-5)), top(&|m| jump3(m.ka, m.kb, m.ta, m.tb, 1e-5)), runs.len())
}

#[test]
fn joints_of_known_continuity() {
    let base = [0.0, 0.0, 1e-3, 5e-6, 0.0, 0.0];
    // c (x - 100)^k added beyond x = 100
    let plus = |k: usize, c: f64| {
        let mut q = base;
        for (j, b) in [[1.0, 0.0, 0.0, 0.0], [-100.0, 1.0, 0.0, 0.0], [1e4, -200.0, 1.0, 0.0], [-1e6, 3e4, -300.0, 1.0]][k].iter().enumerate() {
            q[j] += c * b;
        }
        field(q, 100.0, 220.0)
    };
    let (g, a, k, t, n) = joint(plus(3, 0.0));
    assert!(n == 1 && g < 1e-9 && a < 1e-6 && k == 0.0 && t == 0.0, "smooth: {g} {a} {k} {t} {n}");
    let (g, a, k, t, _) = joint(plus(3, 2e-6));
    assert!(g < 1e-9 && a < 1e-6 && k == 0.0 && t > 0.1, "only G2: {g} {a} {k} {t}");
    let (g, a, k, _, _) = joint(plus(2, 1e-3));
    // z'' = 0.005 and 0.007 at the same slope: |ka - kb| / (|ka| + |kb|) = 1 / 6 all along
    assert!(g < 1e-9 && a < 1e-6 && (k - 1.0 / 6.0).abs() < 1e-6, "only G1: {g} {a} {k}");
    let (g, a, _, _, _) = joint(plus(1, 0.01));
    // slopes 0.35 and 0.36
    assert!(g < 1e-9 && (a - (0.36f64.atan() - 0.35f64.atan()).to_degrees()).abs() < 2e-2 * a, "only G0: {g} {a}");
    let (g, ..) = joint(plus(0, 0.03));
    assert!(g > 0.02 && g < 0.0301, "gap: {g}");
}

#[test]
fn sharp_edges_and_folded_back() {
    // a plate and a wall at 90 degrees, then one lying back on it
    let plate = || bez(2, 2, |a, b| Vec3::new(-100.0 * a, 50.0 * b, 0.0));
    for (deg, end) in [(90.0, Vec3::new(0.0, 0.0, 80.0)), (180.0, Vec3::new(-80.0, 0.0, 0.0)), (0.0, Vec3::new(80.0, 0.0, 0.0))] {
        let wall = bez(2, 2, |a, b| end * a + Vec3::new(0.0, 50.0 * b, 0.0));
        let parts = [Part::new(plate(), vec![], 30.0), Part::new(wall, vec![], 30.0)];
        let runs = shared_edges(&parts, &[], 0.5, 0.01);
        assert!(!runs.is_empty());
        let m = measure(&parts, &[], &runs[0], 0.01, 1e-5);
        assert!(m.iter().all(|m| (m.angle - deg).abs() < 1e-6), "{deg}: {:?}", m[0]);
    }
}

#[test]
fn one_surface_alone() {
    // a strip 0.2 wide trimmed out of a plate, slanted
    let plate = bez(4, 4, |a, b| Vec3::new(100.0 * a, 100.0 * b, 0.0));
    let w = 0.002 * f64::sqrt(2.0);
    let strip = Part::new(plate.clone(), vec![vec![(0.1, 0.1), (0.9, 0.9), (0.9 - w / 2.0, 0.9 + w / 2.0), (0.1 - w / 2.0, 0.1 + w / 2.0)]], 30.0);
    let r = single(&strip, 0.005, 0.01);
    assert!((r.width - 0.2).abs() < 1e-3 && r.edges.len() == 4, "{} {:?}", r.width, r.edges);
    let whole = single(&Part::new(plate.clone(), vec![], 30.0), 0.005, 0.01);
    assert!((whole.area - 1e4).abs() < 1e-6 && whole.folds == 0 && whole.back == 0 && whole.waves == 0 && whole.crossings == 0);
    let holed = Part::new(plate, vec![vec![(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], vec![(0.2, 0.2), (0.4, 0.2), (0.4, 0.4), (0.2, 0.4)]], 30.0);
    assert!((single(&holed, 0.005, 0.01).area - 9600.0).abs() < 1e-6);
    // x' at the middle: 15 (the net runs back, the surface does not), then -45 (the surface folds too)
    for (cv, fold) in [([0.0, 90.0, 10.0, 100.0], false), ([0.0, 130.0, -30.0, 100.0], true)] {
        let s = bez(4, 4, |a, b| Vec3::new(cv[(3.0 * a).round() as usize], 100.0 * b, 0.0));
        let r = single(&Part::new(s, vec![], 30.0), 0.005, 0.01);
        assert!(r.back > 0 && (r.folds > 0) == fold, "{} {}", r.back, r.folds);
    }
}

#[test]
fn a_surface_on_another() {
    let s = |x: f64, z: f64| bez(4, 4, move |a, b| Vec3::new(x + 100.0 * a, 100.0 * b, z + 5.0 * a * a));
    let parts = [Part::new(s(0.0, 0.0), vec![], 30.0), Part::new(s(0.0, 0.005), vec![], 30.0), Part::new(s(100.0, 0.0), vec![], 30.0)];
    let d = doubles(&parts, 0.01);
    assert_eq!(d.iter().map(|d| (d.0, d.1)).collect::<Vec<_>>(), [(0, 1), (1, 0)]);
}

#[test]
fn a_surface_in_the_gap() {
    // two plates 0 to 0.4 apart, open: a gap; with a wedge filling it: none
    let plate = |x0: f64, x1: f64, skew: f64| bez(2, 2, move |a, b| Vec3::new(x0 + (x1 - x0) * a + skew * b * (1.0 - a), 50.0 * b, 0.0));
    let part = |s| Part::new(s, vec![], 30.0);
    let wedge = bez(2, 2, |a, b| Vec3::new(0.4 * a * b, 50.0 * b, 0.0));
    let widest = |parts: &[Part]| {
        let runs = shared_edges(parts, &[], 0.5, 0.01);
        runs.iter().flat_map(|r| measure(parts, &[], r, 0.01, 1e-5)).map(|m| m.gap).fold(0.0, f64::max)
    };
    let (a, b) = (|| part(plate(-100.0, 0.0, 0.0)), || part(plate(0.0, 100.0, 0.4)));
    assert!((widest(&[a(), b()]) - 0.4).abs() < 1e-3, "{}", widest(&[a(), b()]));
    assert!(widest(&[a(), b(), part(wedge)]) < 0.01);
}

#[test]
fn trims_a_little_off() {
    // a round of radius 2 (z = x^2 / 4 near 0) running into a plane, tangent along x = 0; its trim stored 0.008 mm beside that line
    let round = bez(3, 2, |a, b| Vec3::new(-1.0 + 2.0 * a, 50.0 * b, if a > 0.4 && a < 0.6 { -0.25 } else { 0.25 }));
    let plane = bez(2, 2, |a, b| Vec3::new(-1.0 + 2.0 * a, 50.0 * b, 0.0));
    let cut = |u0: f64, u1: f64| vec![vec![(u0, 0.0), (u1, 0.0), (u1, 1.0), (u0, 1.0)]];
    let parts = [Part::new(round, cut(0.0, 0.504), 30.0), Part::new(plane, cut(0.5, 1.0), 30.0)];
    let runs = shared_edges(&parts, &[], 0.5, 0.01);
    let long: Vec<_> = runs.iter().filter(|r| r.length() > 10.0).collect();
    assert_eq!(long.len(), 1);
    for m in measure(&parts, &[], long[0], 0.01, 1e-5) {
        // (0.008 mm further round it is 0.23 degrees)
        assert!(m.angle < 0.01, "{}", m.angle);
        assert!((m.ka.abs() - 0.5).abs() < 1e-3 || (m.kb.abs() - 0.5).abs() < 1e-3, "{} {}", m.ka, m.kb);
    }
}

#[test]
fn trims_apart_on_a_small_radius() {
    // a round of radius 2 (z = x^2 / 4 at the edge) against a plane, stored trims up to 0.009 mm apart; the points of the trims are not at the same places
    let round = field([0.0, 0.0, 0.25, 0.0, 0.0, 0.0], -1.0, 3.0);
    let cut = |x: f64, y: &[f64]| y.iter().map(|&q| ((x + 1.0) / 4.0, q)).collect::<Vec<_>>();
    for (tilt, x1, x2, want) in [(0.0, 0.004, -0.004, 0.0), (0.0, -0.004, 0.005, 0.0), (0.0, 0.0, 0.009, 0.0), (0.7, 0.001, -0.001, 0.7)] {
        let plane = field([0.0, f64::to_radians(tilt).tan(), 0.0, 0.0, 0.0, 0.0], -3.0, 1.0);
        let mut a = cut(x1, &[0.8, 0.31, 0.2]);
        a.splice(0..0, [(1.0, 0.0), (1.0, 1.0), ((x1 + 1.0) / 4.0, 1.0)]);
        a.push(((x1 + 1.0) / 4.0, 0.0));
        let u = (x2 + 3.0) / 4.0;
        let b = vec![(0.0, 0.0), (u, 0.0), (u, 0.37), (u, 0.66), (u, 1.0), (0.0, 1.0)];
        let parts = vec![Part::new(round.clone(), vec![a], 30.0), Part::new(plane, vec![b], 30.0)];
        let runs = shared_edges(&parts, &[], 0.5, 0.01);
        let most = runs.iter().flat_map(|r| measure(&parts, &[], r, 0.01, 1e-5)).map(|m| m.angle).filter(|x| !x.is_nan()).fold(0.0, f64::max);
        assert!(!runs.is_empty(), "no joint");
        assert!(most <= want + 0.001 && most >= 0.8 * want, "{tilt} {x1} {x2}: {most}");
    }
}
