// SPDX-License-Identifier: Apache-2.0
//! Inversions (Surface Checker): made-up skins with lakes of known depth and size, and skins without any.

use surfcore::hollows::{hollows, Hollows};
use surfcore::surfcheck::{measure, shared_edges, Part};
use surfcore::{NurbsSurface, Vec3};

const N: usize = 5;
type Poly = [[f64; N]; N];

fn bin(n: usize, k: usize) -> f64 {
    (0..k).fold(1.0, |b, i| b * (n - i) as f64 / (i + 1) as f64)
}

/// Polynomial over x0..x1 as Bezier values of degree 4.
fn bern(c: &[f64; N], x0: f64, x1: f64) -> [f64; N] {
    let mut q = [0.0; N];
    for (k, ck) in c.iter().enumerate() {
        for (j, qj) in q.iter_mut().enumerate().take(k + 1) {
            *qj += ck * bin(k, j) * x0.powi((k - j) as i32) * (x1 - x0).powi(j as i32);
        }
    }
    std::array::from_fn(|i| (0..=i).map(|j| bin(i, j) / bin(N - 1, j) * q[j]).sum())
}

/// z = sum c[i][j] x^i y^j over a rectangle, exactly; `at`: where a point (x, y, z) comes to lie.
fn field(c: &Poly, x: (f64, f64), y: (f64, f64), at: &dyn Fn(Vec3) -> Vec3) -> NurbsSurface {
    let by: Vec<[f64; N]> = c.iter().map(|r| bern(r, y.0, y.1)).collect();
    let z: Vec<[f64; N]> = (0..N).map(|j| bern(&std::array::from_fn(|i| by[i][j]), x.0, x.1)).collect();
    let l = |a: (f64, f64), i: usize| a.0 + (a.1 - a.0) * i as f64 / (N - 1) as f64;
    let p = (0..N * N).map(|k| at(Vec3::new(l(x, k / N), l(y, k % N), z[k % N][k / N]))).collect();
    NurbsSurface::bezier(N, N, p).unwrap()
}

/// z = -a (r^2 / b^2 - 1)^2: a lake `a` deep with its rim at the radius b, hollow in every direction up to b / sqrt(3).
fn dent(a: f64, b: f64) -> Poly {
    let (q, w) = (1.0 / (b * b), 1.0 / b.powi(4));
    let mut c = [[0.0; N]; N];
    c[0][0] = -a;
    (c[2][0], c[0][2]) = (2.0 * a * q, 2.0 * a * q);
    (c[4][0], c[0][4], c[2][2]) = (-a * w, -a * w, -2.0 * a * w);
    c
}

fn look(parts: &[Part], outside: &[f64], least: f64) -> Hollows {
    let runs = shared_edges(parts, &[], 0.5, 0.01);
    let joints: Vec<(usize, f64)> = runs.iter().enumerate().filter_map(|(i, r)| {
        let m = measure(parts, &[], r, 0.01, 1e-5);
        let ang = m.iter().map(|m| m.angle).fold(0.0, f64::max);
        (ang < 5.0).then_some((i, m.iter().map(|m| m.gap).fold(0.0, f64::max)))
    }).collect();
    hollows(parts, outside, &runs, &joints, 5.0, least)
}

fn one(s: NurbsSurface) -> Vec<Part> {
    vec![Part::new(s, vec![], 30.0)]
}

fn close(a: f64, b: f64, tol: f64, what: &str) {
    assert!((a - b).abs() <= tol * b.abs(), "{what}: {a}, not {b}");
}

/// Turned and moved: nothing depends on how the part stands.
fn turned(p: Vec3) -> Vec3 {
    let (s, c) = 0.7f64.sin_cos();
    let q = Vec3::new(p.x, p.y * c - p.z * s, p.y * s + p.z * c);
    let (s, c) = 1.9f64.sin_cos();
    Vec3::new(q.x * c - q.y * s + 1500.0, q.x * s + q.y * c - 300.0, q.z + 700.0)
}

#[test]
fn a_dent_of_known_depth() {
    for (a, b) in [(0.02, 60.0), (0.1, 150.0), (1.0, 100.0), (0.05, 25.0)] {
        for at in [&(|p| p) as &dyn Fn(Vec3) -> Vec3, &turned] {
            let h = look(&one(field(&dent(a, b), (-200.0, 210.0), (-190.0, 200.0), at)), &[1.0], 0.005);
            assert_eq!(h.lakes.len(), 1, "{a} {b}");
            let l = &h.lakes[0];
            close(l.depth, a, 0.01, "depth");
            assert!(l.bottom.distance(at(Vec3::new(0.0, 0.0, -a))) < 0.05 * b, "bottom {:?}", l.bottom);
            let d = 2.0 * b / 3f64.sqrt();
            close(l.length, d, 0.01, "length");
            close(l.width, d, 0.01, "width");
            close(l.area, std::f64::consts::PI / 4.0 * d * d, 0.01, "area");
            // (at the middle z'' = 4 a / b^2)
            close(l.radius, b * b / (4.0 * a), 0.05, "radius");
            assert!(l.open < 1e-9 && l.wall == 0.0 && l.outline.len() == 1);
        }
        // seen from the other side it is a bump with a ring round it: nothing closed inside the skin
        let h = look(&one(field(&dent(a, b), (-200.0, 210.0), (-190.0, 200.0), &|p| p)), &[-1.0], 0.005);
        assert!(h.lakes.iter().all(|l| l.open > 0.2), "{a} {b}: {:?}", h.lakes.iter().map(|l| (l.depth, l.open)).collect::<Vec<_>>());
    }
}

#[test]
fn over_several_faces_and_trims() {
    let (a, b) = (0.1, 110.0);
    let c = dent(a, b);
    let (x, y) = ([-200.0, 13.0, 210.0], [-190.0, -21.0, 200.0]);
    let mut parts = Vec::new();
    let mut outside = Vec::new();
    for i in 0..2 {
        for j in 0..2 {
            let mut s = field(&c, (x[i], x[i + 1]), (y[j], y[j + 1]), &turned);
            // (one with its normal to the other side)
            if i + j == 1 {
                let n = N;
                s = NurbsSurface::bezier(n, n, (0..n * n).map(|k| s.points[(n - 1 - k / n) * n + k % n]).collect()).unwrap();
            }
            outside.push(if i + j == 1 { -1.0 } else { 1.0 });
            parts.push(Part::new(s, vec![], 30.0));
        }
    }
    let l = look(&parts, &outside, 0.005).lakes;
    assert_eq!(l.len(), 1);
    close(l[0].depth, a, 0.01, "depth over four faces");
    close(l[0].length, 2.0 * b / 3f64.sqrt(), 0.01, "length over four faces");
    assert_eq!(l[0].faces.len(), 4);
    // one of them missing: a hole in the skin, the water runs off
    let l = look(&parts[..3], &outside[..3], 0.005).lakes;
    assert!(l.iter().all(|l| l.depth < 0.6 * a));
    // a wavy trimmed border right through, each side with its own points
    let big = || field(&c, (-200.0, 210.0), (-190.0, 200.0), &turned);
    let line = |n: usize| (0..=n).map(move |i| { let t = i as f64 / n as f64; (0.45 + 0.06 * (9.0 * t).sin(), t) });
    let mut left: Vec<(f64, f64)> = vec![(0.0, 1.0), (0.0, 0.0)];
    left.extend(line(157));
    let mut right: Vec<(f64, f64)> = vec![(1.0, 0.0), (1.0, 1.0)];
    right.extend(line(91).collect::<Vec<_>>().into_iter().rev());
    let parts = [Part::new(big(), vec![left], 30.0), Part::new(big(), vec![right], 30.0)];
    let l = look(&parts, &[1.0, 1.0], 0.005).lakes;
    assert_eq!(l.len(), 1);
    close(l[0].depth, a, 0.01, "depth over a trim");
    close(l[0].length, 2.0 * b / 3f64.sqrt(), 0.015, "length over a trim");
    assert_eq!(l[0].faces.len(), 2);
}

#[test]
fn none_where_nothing_is_closed() {
    let (x, y) = ((-200.0, 210.0), (-190.0, 200.0));
    let mut c = [[0.0; N]; N];
    assert!(look(&one(field(&c, x, y, &turned)), &[1.0], 0.005).lakes.is_empty(), "flat");
    c[0][2] = 1.0 / 800.0;
    assert!(look(&one(field(&c, x, y, &turned)), &[1.0], 0.005).lakes.is_empty(), "valley");
    c[2][0] = -1.0 / 6000.0;
    assert!(look(&one(field(&c, x, y, &turned)), &[1.0], 0.005).lakes.is_empty(), "saddle");
    c[0][2] = -1.0 / 3000.0;
    assert!(look(&one(field(&c, x, y, &turned)), &[1.0], 0.005).lakes.is_empty(), "bulged");
    // hollow all over: open along the whole border
    c[2][0] = 1.0 / 6000.0;
    c[0][2] = 1.0 / 3000.0;
    let h = look(&one(field(&c, x, y, &turned)), &[1.0], 0.005);
    assert!(h.lakes.len() == 1 && h.lakes[0].open > 0.99 && h.hollow > 0.999 * h.area);
}

#[test]
fn a_wall_behind() {
    let c = dent(0.1, 110.0);
    let (x, y) = ((-200.0, 210.0), (-190.0, 200.0));
    let mut parts = one(field(&c, x, y, &|p| p));
    parts.extend(one(field(&c, x, y, &|p| Vec3::new(p.x, p.y, p.z - 1.2))));
    let h = look(&parts, &[1.0, -1.0], 0.005);
    // (bent down along its border: the upper side bulges on the whole)
    assert!(h.bend[0] < 0.0 && h.bend[1] > 0.0);
    let l = h.lakes.iter().find(|l| l.open < 0.1).unwrap();
    assert!((l.wall - 1.2).abs() < 0.02, "{}", l.wall);
}
