// SPDX-License-Identifier: Apache-2.0
//! Surface Fillet sections as Alias 2027.1 builds them, beyond those in `build.rs`: Curvature-Arc, Bias and the
//! sections of Explicit Control's V Degree. Rules worked out from CVs read over the Alias API (2026-12-18,
//! alias_check/FILLET_SECTIONS_2027.md). A shape is a list of CVs in the oblique frame of the two tangent lines:
//! corner at 0, contacts at (1, 0) and (0, 1), angle `theta` between the lines.

use crate::curve::NurbsCurve;
use crate::vec3::Vec3;
use crate::Error;
use std::f64::consts::PI;
use std::sync::OnceLock;

type P2 = (f64, f64);

fn add(a: P2, b: P2, f: f64) -> P2 {
    (a.0 + b.0 * f, a.1 + b.1 * f)
}
fn lerp(a: P2, b: P2, s: f64) -> P2 {
    add((a.0 * (1.0 - s), a.1 * (1.0 - s)), b, s)
}
/// Oblique to plane coordinates (first tangent line along x).
fn plane(p: P2, theta: f64) -> P2 {
    (p.0 + p.1 * theta.cos(), p.1 * theta.sin())
}
fn cross(a: P2, b: P2) -> f64 {
    a.0 * b.1 - a.1 * b.0
}
fn curvature(d1: P2, d2: P2) -> f64 {
    cross(d1, d2) / d1.0.hypot(d1.1).powi(3).max(1e-300)
}

/// Signed curvature in the middle of a Bezier.
fn bezier_mid_curvature(p: &[P2]) -> f64 {
    let n = p.len() - 1;
    let mut q = p.to_vec();
    while q.len() > 3 {
        q = q.windows(2).map(|w| lerp(w[0], w[1], 0.5)).collect();
    }
    let nf = n as f64;
    let (a, b) = (add(q[1], q[0], -1.0), add(q[2], q[1], -1.0));
    let d1 = ((a.0 + b.0) * 0.5 * nf, (a.1 + b.1) * 0.5 * nf);
    let f = nf * (nf - 1.0);
    curvature(d1, ((b.0 - a.0) * f, (b.1 - a.1) * f))
}

// ------------------------------------------------------------------------------------------- Curvature-Arc
/// Knots of the Curvature-Arc section: degree 5, 3 spans.
fn arc_knots() -> Vec<f64> {
    let mut k = vec![0.0; 6];
    k.extend([1.0 / 3.0, 2.0 / 3.0]);
    k.extend([1.0; 6]);
    k
}

/// First and second derivatives of the section's 8 basis functions at t = 0.4, 0.5, 0.6.
fn arc_weights() -> &'static [[[f64; 8]; 2]; 3] {
    static W: OnceLock<[[[f64; 8]; 2]; 3]> = OnceLock::new();
    W.get_or_init(|| {
        let mut w = [[[0.0; 8]; 2]; 3];
        for i in 0..8 {
            let mut pts = vec![Vec3::ZERO; 8];
            pts[i].x = 1.0;
            let c = NurbsCurve::new(5, arc_knots(), pts, None).expect("fixed knots");
            for (j, t) in [0.4, 0.5, 0.6].into_iter().enumerate() {
                let d = c.derivatives(t, 2);
                w[j][0][i] = d[1].x;
                w[j][1][i] = d[2].x;
            }
        }
        w
    })
}

/// Signed curvature of the section with CVs `p` (plane coordinates) at t = 0.4, 0.5 or 0.6 (j = 0, 1, 2).
fn arc_curvature(p: &[P2; 8], j: usize) -> f64 {
    let w = &arc_weights()[j];
    let d = |k: usize| (0..8).fold((0.0, 0.0), |acc, i| add(acc, p[i], w[k][i]));
    curvature(d(0), d(1))
}

/// Distance of P1 and P2 from the corner (contact distance 1): 7/9 and (112 + 49 Arc Range) / 270.
fn arc_legs(range: f64) -> P2 {
    (7.0 / 9.0, (112.0 + 49.0 * range.clamp(0.1, 1.0)) / 270.0)
}

/// Alias' Curvature-Arc section on a planar corner: 8 CVs (degree 5, knots 0, 1/3, 2/3, 1), and the curvature at
/// t = 0.4 over that at 0.5 (1 where the middle is the arc asked for). The middle radius of curvature is that of the
/// G2 Curvature section with the same contacts and Form Factor; P3 (and its mirror P4) makes the curvature at t = 0.4
/// and 0.6 the same. Where no P3 does, Alias comes as near as it can; P3 never goes beyond the line from P2 to P5.
pub fn curvature_arc_shape(form: f64, range: f64, theta: f64) -> (Vec<P2>, f64) {
    arc_shape_of_radius(crate::build::shape_mid_radius(&crate::build::curvature_shape(form.clamp(0.1, 2.0), 2, theta), theta), range, theta)
}

/// [`curvature_arc_shape`] for a middle `radius` of curvature (contact distance 1).
fn arc_shape_of_radius(radius: f64, range: f64, theta: f64) -> (Vec<P2>, f64) {
    let (p1, p2) = arc_legs(range);
    // P3 = (x, y) by w = x - y and s = x + y; the section turns clockwise: curvature -1 / radius
    let oblique = |w: f64, s: f64| {
        let (x, y) = (0.5 * (s + w), 0.5 * (s - w));
        [(1.0, 0.0), (p1, 0.0), (p2, 0.0), (x, y), (y, x), (0.0, p2), (0.0, p1), (0.0, 1.0)]
    };
    let cvs = |w: f64, s: f64| oblique(w, s).map(|p| plane(p, theta));
    // the middle curvature is linear in s (the middle tangent depends on w only)
    let sum = |w: f64| {
        let (k0, k1) = (arc_curvature(&cvs(w, 0.0), 1), arc_curvature(&cvs(w, 1.0), 1));
        (-1.0 / radius - k0) / (k1 - k0)
    };
    let off = |w: f64| -arc_curvature(&cvs(w, sum(w)), 0) * radius - 1.0;
    // from the line P2 P5 (s = p2) inward
    let (step, w1) = (0.01, 1.3);
    let mut w0 = -0.7;
    while w0 < w1 && sum(w0) > p2 {
        w0 += step;
    }
    if w0 > -0.7 {
        let (mut lo, mut hi) = (w0 - step, w0);
        for _ in 0..60 {
            let m = 0.5 * (lo + hi);
            if sum(m) > p2 { lo = m } else { hi = m }
        }
        w0 = hi;
    }
    let mut best = (w0, off(w0).abs());
    let (mut prev, mut fp) = (w0, off(w0));
    let mut root = None;
    while prev < w1 {
        let w = prev + step;
        let f = off(w);
        if f * fp <= 0.0 && (f - fp).abs() < 1.0 {
            let (mut lo, mut hi) = (prev, w);
            for _ in 0..60 {
                let m = 0.5 * (lo + hi);
                if off(m) * fp > 0.0 { lo = m } else { hi = m }
            }
            root = Some(0.5 * (lo + hi));
            break;
        }
        if f.abs() < best.1 {
            best = (w, f.abs());
        }
        (prev, fp) = (w, f);
    }
    let w = root.unwrap_or_else(|| {
        let g = 0.5 * (5f64.sqrt() - 1.0);
        let (mut a, mut b) = ((best.0 - step).max(w0), best.0 + step);
        for _ in 0..60 {
            let (p, q) = (b - g * (b - a), a + g * (b - a));
            if off(p).abs() < off(q).abs() { b = q } else { a = p }
        }
        0.5 * (a + b)
    });
    (oblique(w, sum(w)).to_vec(), 1.0 + off(w))
}

/// The Curvature-Arc section between the contacts `fa`, `fb` (`arms` from the corner of the tangent lines along the unit
/// directions `ta`, `tb`), with the surfaces' curvature vectors `ka`, `kb` along the section; `base` = the G2 Curvature
/// section there, whose middle curvature it takes (as Alias, also on curved surfaces). A curved side's third CV leaves
/// its tangent line by 5/2 |k| arm^2 (G2; as Alias). There Alias' two ends differ in length by 1 .. 2 % by a rule not
/// found; here both keep the planar distances, the curvature at t = 0.4, 0.5 and 0.6 is the arc's as in Alias
/// (measured: the curves within 0.041 and 0.011 mm at radius 10 mm, floor radius 200 mm).
#[allow(clippy::too_many_arguments)]
pub fn curvature_arc_section(form: f64, range: f64, fa: Vec3, fb: Vec3, ta: Vec3, tb: Vec3, arms: (f64, f64), ka: Vec3, kb: Vec3, base: &NurbsCurve) -> Result<NurbsCurve, Error> {
    let d = 0.5 * (arms.0 + arms.1);
    let corner = (fa + ta * arms.0 + fb + tb * arms.1) * 0.5;
    let ex = -ta;
    let ey = (-tb - ex * ex.dot(-tb)).normalized(1e-12).ok_or_else(|| Error::Invalid("degenerate fillet section".into()))?;
    let theta = ex.dot(-tb).clamp(-1.0, 1.0).acos();
    let curved = ka.norm().max(kb.norm()) * d > 1e-9;
    // (on curved inputs the flat shape of the curved G2 section's own middle radius, not of the flat one's: from there P3 and P4 have
    // next to nothing left to do)
    let middle = || {
        let b = base.derivatives(0.5, 2);
        curvature((b[1].dot(ex), b[1].dot(ey)), (b[2].dot(ex), b[2].dot(ey)))
    };
    let (shape, ratio) = if curved { arc_shape_of_radius(1.0 / (middle().abs() * d), range, theta) } else { curvature_arc_shape(form, range, theta) };
    let mut p = [(0.0, 0.0); 8];
    for (q, &s) in p.iter_mut().zip(&shape) {
        *q = plane((s.0 * arms.0, s.1 * arms.1), theta);
    }
    if curved {
        let lift = |arm: f64| 2.5 * (2.0 / 9.0 * arm).powi(2);
        p[2] = add(p[2], (ka.dot(ex), ka.dot(ey)), lift(arms.0));
        p[5] = add(p[5], (kb.dot(ex), kb.dot(ey)), lift(arms.1));
        let k = middle();
        let want = [k * ratio, k, k * ratio];
        // P3, P4: the least change that gives the three curvatures. The middle one holds; the outer two give way where only a long
        // way round would reach them: a corner with no arc has them at their largest, there they hardly answer to P3 at all (they
        // ran 0.9 mm off at a contact distance of 8 mm, 2026-12-23)
        let res = |p: &[P2; 8]| -> [f64; 3] { std::array::from_fn(|j| arc_curvature(p, j) / want[j] - 1.0) };
        let start = [p[3].0, p[3].1, p[4].0, p[4].1];
        let (weight, stay) = ([1.0, 1e6, 1.0], 3e-3 / (d * d));
        for _ in 0..60 {
            let r = res(&p);
            let h = 1e-6 * d;
            let col = |v: usize| {
                let moved = |s: f64| {
                    let mut q = p;
                    if v % 2 == 0 { q[3 + v / 2].0 += s } else { q[3 + v / 2].1 += s }
                    res(&q)
                };
                let (a, b) = (moved(h), moved(-h));
                [(a[0] - b[0]) / (2.0 * h), (a[1] - b[1]) / (2.0 * h), (a[2] - b[2]) / (2.0 * h)]
            };
            let jac: [[f64; 3]; 4] = std::array::from_fn(col);
            let now = [p[3].0, p[3].1, p[4].0, p[4].1];
            let m: Vec<Vec<f64>> = (0..4)
                .map(|i| (0..4).map(|k| (0..3).map(|c| weight[c] * jac[i][c] * jac[k][c]).sum::<f64>() + if i == k { stay } else { 0.0 }).collect())
                .collect();
            let rhs: Vec<f64> = (0..4).map(|i| -(0..3).map(|c| weight[c] * jac[i][c] * r[c]).sum::<f64>() - stay * (now[i] - start[i])).collect();
            let Some(dz) = crate::arc::solve_small(m, rhs) else { break };
            let len = dz.iter().map(|x| x * x).sum::<f64>().sqrt();
            let f = (0.05 * d / len.max(1e-300)).min(1.0);
            p[3] = add(p[3], (dz[0], dz[1]), f);
            p[4] = add(p[4], (dz[2], dz[3]), f);
            if len < 1e-10 * d {
                break;
            }
        }
    }
    let mut pts: Vec<Vec3> = p.iter().map(|q| corner + ex * q.0 + ey * q.1).collect();
    (pts[0], pts[7]) = (fa, fb);
    NurbsCurve::new(5, arc_knots(), pts, None)
}

// ------------------------------------------------------------------------------------------------------ Bias
/// Alias' Bias section: degree 7 on the tangent lines' side of the corner, all from the cubic circle approximation C of
/// the ball's arc. Bias Factor b (0 .. 1; small: toward the first contact; 1 - b mirrors b), Knee Ratio k:
/// - E: where C's normal at t = b meets the first tangent line (b = 0.5: the corner);
/// - P1: the same at t = u b, u = 0.1 + 8/9 (1 - k) within 0.1 .. 0.9; P6 as far from its contact as P1, for small b as
///   in C raised to degree 7 up to b = 0.2 (measured: 0.201 already takes P1's distance, at every angle and Knee Ratio);
/// - P3, P4 at s from E toward P1, P6, and P2, P5 at min(2 s, (1 + s) / 2); s (at least 0.05) so that the radius of
///   curvature at t = 0.5 is k x C's radius of curvature at t = b.
pub fn bias_shape(bias: f64, knee: f64, theta: f64) -> Vec<P2> {
    if bias > 0.5 {
        return bias_shape(1.0 - bias, knee, theta).into_iter().rev().map(|(x, y)| (y, x)).collect();
    }
    let b = bias.max(1e-3);
    let leg = 4.0 / 3.0 * (0.25 * (PI - theta)).tan() * (0.5 * theta).tan();
    let c = [(1.0, 0.0), (1.0 - leg, 0.0), (0.0, 1.0 - leg), (0.0, 1.0)].map(|p| plane(p, theta));
    let at = |t: f64| {
        let q: Vec<P2> = c.windows(2).map(|w| lerp(w[0], w[1], t)).collect();
        let r: Vec<P2> = q.windows(2).map(|w| lerp(w[0], w[1], t)).collect();
        let d1 = add(r[1], r[0], -1.0);
        let d2 = add(add(q[2], q[1], -2.0), q[0], 1.0);
        (lerp(r[0], r[1], t), (3.0 * d1.0, 3.0 * d1.1), (6.0 * d2.0, 6.0 * d2.1))
    };
    // where the normal at t meets the first tangent line (distance from the corner)
    let foot = |t: f64| {
        let (p, d, _) = at(t);
        p.0 + p.1 * d.1 / d.0
    };
    let (_, d1, d2) = at(b);
    let target = knee / curvature(d1, d2).abs().max(1e-300);
    let e = (foot(b), 0.0);
    let e = if b >= 0.5 { (0.0, 0.0) } else { e };
    let p1 = foot((0.1 + (1.0 - knee) * 8.0 / 9.0).clamp(0.1, 0.9) * b);
    let p6 = if b <= 0.2 + 1e-9 { 1.0 - 3.0 / 7.0 * leg } else { p1 };
    let cvs = |s: f64| {
        let m = (2.0 * s).min(0.5 * (1.0 + s));
        let (a, f) = ((p1, 0.0), (0.0, p6));
        vec![(1.0, 0.0), a, lerp(e, a, m), lerp(e, a, s), lerp(e, f, s), lerp(e, f, m), f, (0.0, 1.0)]
    };
    let flat = |s: f64| {
        let q: Vec<P2> = cvs(s).into_iter().map(|p| plane(p, theta)).collect();
        bezier_mid_curvature(&q).abs() * target <= 1.0
    };
    let mut lo = 0.05;
    if flat(lo) {
        return cvs(lo);
    }
    let mut hi = lo;
    while !flat(hi) && hi < 0.999 {
        lo = hi;
        hi = (hi + 0.01).min(0.999);
    }
    for _ in 0..60 {
        let m = 0.5 * (lo + hi);
        if flat(m) { hi = m } else { lo = m }
    }
    cvs(0.5 * (lo + hi))
}

// ------------------------------------------------------------------------------- Explicit Control: V Degree
/// The polygon `q` (plane coordinates, its first and last edge along the tangent lines) as a shape.
fn to_shape(q: &[P2]) -> Vec<P2> {
    let n = q.len() - 1;
    let (t0, t1, dd) = (add(q[1], q[0], -1.0), add(q[n], q[n - 1], -1.0), add(q[n], q[0], -1.0));
    let det = cross(t0, t1);
    let c = add(q[0], t0, cross(dd, t1) / det);
    let (e1, e2) = (add(q[0], c, -1.0), add(q[n], c, -1.0));
    let det = cross(e1, e2);
    let mut out: Vec<P2> = q.iter().map(|&p| { let v = add(p, c, -1.0); (cross(v, e2) / det, cross(e1, v) / det) }).collect();
    (out[0], out[n]) = ((1.0, 0.0), (0.0, 1.0));
    out
}

/// Alias' circular section of degree 3, 4, 5 ([`crate::arc::fillet_arc`]) or 6 for a unit circle turning by `sweep`: 3
/// the cubic with legs 4/3 tan(sweep / 4); 4 the middle on the circle, legs as below; 6 with curvature 1 at both ends and in the middle, the middle on the circle, legs as the degree
/// 5 arc's (sweep / n times the same series).
fn circle_polygon(sweep: f64, n: usize) -> Vec<P2> {
    let (ct, st) = (sweep.cos(), sweep.sin());
    let mirror = |p: P2| (ct * p.0 + st * p.1, st * p.0 - ct * p.1);
    if n == 5 {
        let at = |a: f64| Vec3::new(a.cos(), a.sin(), 0.0);
        if let Ok(c) = crate::arc::fillet_arc(at(0.0), at(0.5 * sweep), at(sweep)) {
            return c.points.iter().map(|p| (p.x, p.y)).collect();
        }
    }
    if n == 3 {
        let l = 4.0 / 3.0 * (0.25 * sweep).tan();
        return vec![(1.0, 0.0), (1.0, l), mirror((1.0, l)), mirror((1.0, 0.0))];
    }
    let a = sweep / n as f64 * crate::arc::fillet_leg_factor(sweep);
    let m = ((0.5 * sweep).cos(), (0.5 * sweep).sin());
    if n == 4 {
        let r = (16.0 - 2.0 * m.0 - 8.0 * (m.0 + a * m.1)) / 6.0;
        return vec![(1.0, 0.0), (1.0, a), (m.0 * r, m.1 * r), mirror((1.0, a)), mirror((1.0, 0.0))];
    }
    let h = 1.2 * a * a;
    let cvs = |s: f64| {
        let half = [(1.0, 0.0), (1.0, a), (1.0 - h, s)];
        // the middle on the circle: (2 P0 + 12 P1 + 30 P2) . m + 20 r = 64
        let r = (64.0 - 2.0 * half.iter().zip([1.0, 6.0, 15.0]).map(|(p, w)| w * (p.0 * m.0 + p.1 * m.1)).sum::<f64>()) / 20.0;
        let mut q = half.to_vec();
        q.push((m.0 * r, m.1 * r));
        q.extend(half.iter().rev().map(|&p| mirror(p)));
        q
    };
    let f = |s: f64| bezier_mid_curvature(&cvs(s)) - 1.0;
    let (mut s0, mut s1) = (2.0 * a, 2.02 * a);
    let mut f0 = f(s0);
    for _ in 0..50 {
        let f1 = f(s1);
        if (s1 - s0).abs() < 1e-15 || f1 == f0 {
            break;
        }
        let s2 = s1 - f1 * (s1 - s0) / (f1 - f0);
        (s0, f0, s1) = (s1, f1, s2);
    }
    cvs(s1)
}

/// The degrees across that have a section of their own under Explicit Control (the others raise the section).
pub fn has_degree(kind: &str, n: usize) -> bool {
    matches!((kind, n), ("CIRCULAR" | "TANGENT", 3 | 4 | 6) | ("CURVATURE", 6 | 7))
}

/// Alias' section of degree `n` (see [`has_degree`]) under Explicit Control. CIRCULAR: [`circle_polygon`]. TANGENT: that
/// polygon with its edges made shorter or longer, evenly from 1 at the ends to `form` in the middle (n = 5 that way is
/// [`crate::build::g1_tangent_shape`]); degree 3 has the arms 1, form, 1, degree 4 the arms 1, form, form, 1. CURVATURE: two
/// arms on each tangent line, the others turning as the raised directions of the degree 5 section's three inner arms,
/// lengths evenly from 1 to `form` (degree 7 measured on Symmetric Fillet).
pub fn degree_shape(kind: &str, n: usize, form: f64, theta: f64) -> Vec<P2> {
    let sweep = PI - theta;
    let unit = |p: P2| { let l = p.0.hypot(p.1).max(1e-300); (p.0 / l, p.1 / l) };
    let half = ((n - 1) / 2) as f64;
    let fac = |k: usize| 1.0 + (form - 1.0) * k.min(n - 1 - k) as f64 / half;
    let dir = |a: f64| (-a.sin(), a.cos());
    let edges: Vec<P2> = match kind {
        "CURVATURE" => {
            let mut e = vec![dir(0.0), dir(0.5 * sweep), dir(sweep)];
            while e.len() < n - 2 {
                let m = e.len() as f64;
                let mut up = vec![e[0]];
                up.extend((1..e.len()).map(|i| lerp(e[i], e[i - 1], i as f64 / m)));
                up.push(e[e.len() - 1]);
                e = up;
            }
            e.insert(0, dir(0.0));
            e.push(dir(sweep));
            e.into_iter().map(unit).collect()
        }
        "TANGENT" if n == 3 => vec![dir(0.0), dir(0.5 * sweep), dir(sweep)],
        "TANGENT" if n == 4 => circle_polygon(sweep, 4).windows(2).map(|w| unit(add(w[1], w[0], -1.0))).collect(),
        _ => circle_polygon(sweep, n).windows(2).map(|w| add(w[1], w[0], -1.0)).collect(),
    };
    let mut q = vec![(0.0, 0.0)];
    for (k, &e) in edges.iter().enumerate() {
        q.push(add(q[k], e, if kind == "CIRCULAR" { 1.0 } else { fac(k) }));
    }
    to_shape(&q)
}
