// SPDX-License-Identifier: Apache-2.0
//! Polynomial arcs: the keypoint arcs of Alias (Arc through three points; Alias' defaults
//! are degree 6, one span, non-rational).
//!
//! A circular arc is not exactly polynomial, so each span is a Bezier curve fitted to
//! the circle: end points exact, end tangents exact, the remaining control points by
//! Gauss-Newton on the radial distance. For a 135 degree arc at degree 6 the radial
//! error is about 3e-10 of the radius (Alias' own curve for the same input: about 1e-6).

use crate::curve::NurbsCurve;
use crate::vec3::Vec3;
use crate::Error;

/// A circle in 3D: centre, radius and an orthonormal frame (e1 towards the start point).
#[derive(Debug, Clone, Copy)]
pub struct Circle {
    pub center: Vec3,
    pub radius: f64,
    pub e1: Vec3,
    pub e2: Vec3,
}

impl Circle {
    pub fn at(&self, angle: f64) -> Vec3 {
        self.center + (self.e1 * angle.cos() + self.e2 * angle.sin()) * self.radius
    }
    pub fn tangent(&self, angle: f64) -> Vec3 {
        self.e1 * -angle.sin() + self.e2 * angle.cos()
    }
}

/// The circle through a, b, c and the sweep angle from a to c passing through b.
pub fn circle_through(a: Vec3, b: Vec3, c: Vec3) -> Result<(Circle, f64), Error> {
    let ab = b - a;
    let ac = c - a;
    let n = ab.cross(ac);
    let nn = n.norm2();
    if nn <= 1e-24 * ab.norm2() * ac.norm2() || ab.norm2() == 0.0 || ac.norm2() == 0.0 {
        return Err(Error::Invalid("the three points are on one line".into()));
    }
    let rel = (n.cross(ab) * ac.norm2() + ac.cross(n) * ab.norm2()) / (2.0 * nn);
    let center = a + rel;
    let radius = rel.norm();
    let e1 = (a - center) / radius;
    let normal = n / nn.sqrt();
    let e2 = normal.cross(e1);
    let ang = |p: Vec3| {
        let v = p - center;
        let t = v.dot(e2).atan2(v.dot(e1));
        if t < 0.0 {
            t + 2.0 * std::f64::consts::PI
        } else {
            t
        }
    };
    // with e2 = n x e1 the circle runs a -> b -> c for increasing angle
    let sweep = ang(c);
    Ok((Circle { center, radius, e1, e2 }, sweep))
}

fn bernstein(n: usize, t: f64) -> Vec<f64> {
    let mut b = vec![0.0; n + 1];
    b[0] = 1.0;
    for j in 1..=n {
        let mut saved = 0.0;
        for k in 0..j {
            let tmp = b[k];
            b[k] = saved + (1.0 - t) * tmp;
            saved = t * tmp;
        }
        b[j] = saved;
    }
    b
}

/// Bezier control points of degree `n` approximating the arc from angle a0 to a1.
pub fn fit_arc_span(c: &Circle, a0: f64, a1: f64, n: usize) -> Vec<Vec3> {
    let p0 = c.at(a0);
    let pn = c.at(a1);
    let t0 = c.tangent(a0);
    let t1 = c.tangent(a1);
    let sweep = a1 - a0;
    if n == 1 {
        return vec![p0, pn];
    }
    if n == 2 && sweep < 0.99 * std::f64::consts::PI {
        // tangent intersection
        let d = c.radius * (sweep / 2.0).tan();
        return vec![p0, p0 + t0 * d, pn];
    }
    // Start: linear least squares on points at evenly spaced angles (works for any sweep,
    // also a full circle), then the radial Gauss-Newton below refines it.
    let mut cp = {
        let m = 8 * n + 8;
        let ts: Vec<f64> = (0..=m).map(|k| k as f64 / m as f64).collect();
        let free = n - 1; // P1 .. P(n-1)
        let mut ata = vec![vec![0.0; free]; free];
        let mut atb = vec![[0.0f64; 3]; free];
        for &t in &ts {
            let b = bernstein(n, t);
            let q = c.at(a0 + sweep * t) - p0 * b[0] - pn * b[n];
            for i in 0..free {
                for j in 0..free {
                    ata[i][j] += b[i + 1] * b[j + 1];
                }
                atb[i][0] += b[i + 1] * q.x;
                atb[i][1] += b[i + 1] * q.y;
                atb[i][2] += b[i + 1] * q.z;
            }
        }
        let mut out = vec![p0];
        let cols: Vec<Vec<f64>> = (0..3)
            .map(|d| solve_small(ata.clone(), atb.iter().map(|r| r[d]).collect()).unwrap_or(vec![0.0; free]))
            .collect();
        for i in 0..free {
            out.push(Vec3::new(cols[0][i], cols[1][i], cols[2][i]));
        }
        out.push(pn);
        out
    };
    // the end tangent lines are exact: put P1 and P(n-1) on them
    let s0 = (cp[1] - p0).dot(t0).abs().max(1e-9 * c.radius);
    let s1 = (pn - cp[n - 1]).dot(t1).abs().max(1e-9 * c.radius);
    cp[1] = p0 + t0 * s0;
    cp[n - 1] = pn - t1 * s1;
    // Symmetric about the bisector of the arc: unknowns are the tangent length s, the 2D
    // positions of P2 .. P(m) with m = (n-1)/2, and for even n the height of the middle CV.
    let mid = 0.5 * (a0 + a1);
    let bis = c.e1 * mid.cos() + c.e2 * mid.sin(); // unit direction of the bisector
    let to2 = |v: Vec3| [(v - c.center).dot(c.e1), (v - c.center).dot(c.e2)];
    let from2 = |x: f64, y: f64| c.center + c.e1 * x + c.e2 * y;
    let reflect = |p: Vec3| {
        let v = p - c.center;
        c.center + bis * (2.0 * v.dot(bis)) - v
    };
    let half = (n - 1) / 2; // CVs P1..P(half) are free (P1 on the tangent)
    let mut x: Vec<f64> = vec![(cp[1] - p0).norm()];
    for p in &cp[2..=half.max(1)] {
        if half >= 2 {
            let q = to2(*p);
            x.push(q[0]);
            x.push(q[1]);
        }
    }
    let even = n % 2 == 0;
    if even {
        x.push((cp[n / 2] - c.center).dot(bis));
    }
    let build = |x: &[f64]| -> Vec<Vec3> {
        let mut first = vec![p0, p0 + t0 * x[0]];
        for i in 0..half.saturating_sub(1) {
            first.push(from2(x[1 + 2 * i], x[2 + 2 * i]));
        }
        let mut out = first.clone();
        if even {
            out.push(c.center + bis * x[x.len() - 1]);
        }
        for p in first.iter().rev() {
            out.push(reflect(*p));
        }
        out
    };
    let samples: Vec<f64> = (1..64).map(|k| k as f64 / 64.0).collect();
    let resid = |x: &[f64]| -> Vec<f64> {
        let p = build(x);
        samples
            .iter()
            .map(|&t| {
                let b = bernstein(n, t);
                let q = p.iter().zip(&b).fold(Vec3::ZERO, |acc, (pp, bb)| acc + *pp * *bb);
                (q - c.center).norm() - c.radius
            })
            .collect()
    };
    // Gauss-Newton with a numerical Jacobian and step halving
    for _ in 0..50 {
        let r0 = resid(&x);
        let e0: f64 = r0.iter().map(|v| v * v).sum();
        let m = x.len();
        let mut jac = vec![vec![0.0; m]; r0.len()];
        for j in 0..m {
            let h = 1e-7 * c.radius.max(1e-9);
            let mut xp = x.clone();
            xp[j] += h;
            let rp = resid(&xp);
            for (i, v) in rp.iter().enumerate() {
                jac[i][j] = (v - r0[i]) / h;
            }
        }
        let mut a = vec![vec![0.0; m]; m];
        let mut g = vec![0.0; m];
        for (i, row) in jac.iter().enumerate() {
            for p in 0..m {
                g[p] += row[p] * r0[i];
                for q in 0..m {
                    a[p][q] += row[p] * row[q];
                }
            }
        }
        for p in 0..m {
            a[p][p] *= 1.0 + 1e-12;
        }
        let Some(dx) = solve_small(a, g) else { break };
        let mut step = 1.0;
        let mut improved = false;
        while step > 1e-6 {
            let xn: Vec<f64> = x.iter().zip(&dx).map(|(v, d)| v - step * d).collect();
            let en: f64 = resid(&xn).iter().map(|v| v * v).sum();
            if en < e0 {
                x = xn;
                improved = true;
                break;
            }
            step *= 0.5;
        }
        if !improved || e0 < 1e-30 * c.radius * c.radius {
            break;
        }
    }
    build(&x)
}

pub(crate) fn solve_small(mut a: Vec<Vec<f64>>, mut b: Vec<f64>) -> Option<Vec<f64>> {
    let n = b.len();
    for c in 0..n {
        let piv = (c..n).max_by(|&i, &j| a[i][c].abs().partial_cmp(&a[j][c].abs()).unwrap())?;
        if a[piv][c].abs() < 1e-300 {
            return None;
        }
        a.swap(c, piv);
        b.swap(c, piv);
        for r in c + 1..n {
            let f = a[r][c] / a[c][c];
            for k in c..n {
                a[r][k] -= f * a[c][k];
            }
            b[r] -= f * b[c];
        }
    }
    let mut x = vec![0.0; n];
    for r in (0..n).rev() {
        let s: f64 = (r + 1..n).map(|k| a[r][k] * x[k]).sum();
        x[r] = (b[r] - s) / a[r][r];
    }
    Some(x)
}

/// Several spans of Alias' keypoint arcs (Arc (3 Point) with Spans 2, alias_check/arc6_2027.json): ONE
/// B-spline of `degree` with simple interior knots (C(degree-1)) at equal angles, knots in radians
/// (0, sweep / spans, ..., sweep). Ends and end tangent directions exact, the other CVs by Gauss-Newton on
/// the radial distance (Alias' own fit is not known: its 2-span arcs are within 0.03 .. 0.35 mm of this one
/// up to 180 degrees, r 100).
fn arc_bspline(c: &Circle, sweep: f64, degree: usize, spans: usize) -> Result<NurbsCurve, Error> {
    let p = degree;
    let n = p + spans; // control points
    let mut knots = vec![0.0; p + 1];
    knots.extend((1..spans).map(|s| sweep * s as f64 / spans as f64));
    knots.extend(std::iter::repeat(sweep).take(p + 1));
    let p0 = c.at(0.0);
    let pn = c.at(sweep);
    let t0 = c.tangent(0.0);
    let to2 = |v: Vec3| [(v - c.center).dot(c.e1), (v - c.center).dot(c.e2)];
    let from2 = |x: f64, y: f64| c.center + c.e1 * x + c.e2 * y;
    // start: least squares on the circle at the knots' angles (ends fixed)
    let m = 16 * n + 16;
    let us: Vec<f64> = (0..=m).map(|k| sweep * k as f64 / m as f64).collect();
    let rows: Vec<Vec<f64>> = us.iter().map(|&u| crate::fit::basis_row(&knots, p, n, u, 0)).collect();
    let free = n - 2;
    let mut ata = vec![vec![0.0; free]; free];
    let mut atb = vec![[0.0f64; 2]; free];
    for (row, &u) in rows.iter().zip(&us) {
        let q = to2(c.at(u));
        let q = [q[0] - row[0] * to2(p0)[0] - row[n - 1] * to2(pn)[0], q[1] - row[0] * to2(p0)[1] - row[n - 1] * to2(pn)[1]];
        for i in 0..free {
            for j in 0..free {
                ata[i][j] += row[i + 1] * row[j + 1];
            }
            atb[i][0] += row[i + 1] * q[0];
            atb[i][1] += row[i + 1] * q[1];
        }
    }
    let cx = solve_small(ata.clone(), atb.iter().map(|r| r[0]).collect()).ok_or_else(|| Error::Invalid("arc fit is singular".into()))?;
    let cy = solve_small(ata, atb.iter().map(|r| r[1]).collect()).ok_or_else(|| Error::Invalid("arc fit is singular".into()))?;
    let start: Vec<Vec3> = (0..free).map(|i| from2(cx[i], cy[i])).collect();
    // Symmetric about the bisector of the arc (as Alias' arcs): unknowns are the end arm (along the exact
    // tangent), the 2D positions of P2 .. P(half-1) and, for an odd count, the height of the middle CV.
    let mid = 0.5 * sweep;
    let bis = c.e1 * mid.cos() + c.e2 * mid.sin();
    let reflect = |q: Vec3| {
        let v = q - c.center;
        c.center + bis * (2.0 * v.dot(bis)) - v
    };
    let half = n / 2; // P0 .. P(half-1) mirror onto P(n-1) .. P(n-half)
    let odd = n % 2 == 1;
    let mut x = vec![(start[0] - p0).dot(t0).abs().max(1e-9 * c.radius)];
    for q in start.iter().take(half - 1).skip(1) {
        // start[i] is P(i+1)
        let v = to2(*q);
        x.push(v[0]);
        x.push(v[1]);
    }
    if odd {
        x.push((start[half - 1] - c.center).dot(bis));
    }
    let build = |x: &[f64]| -> Vec<Vec3> {
        let mut first = vec![p0, p0 + t0 * x[0]];
        for i in 0..half.saturating_sub(2) {
            first.push(from2(x[1 + 2 * i], x[2 + 2 * i]));
        }
        first.truncate(half);
        let mut out = first.clone();
        if odd {
            out.push(c.center + bis * x[x.len() - 1]);
        }
        out.extend(first.iter().rev().map(|q| reflect(*q)));
        out
    };
    let samples: Vec<Vec<f64>> = (1..16 * n).map(|k| crate::fit::basis_row(&knots, p, n, sweep * k as f64 / (16 * n) as f64, 0)).collect();
    let resid = |x: &[f64]| -> Vec<f64> {
        let pts = build(x);
        samples
            .iter()
            .map(|row| {
                let q = pts.iter().zip(row).fold(Vec3::ZERO, |acc, (pp, bb)| acc + *pp * *bb);
                (q - c.center).norm() - c.radius
            })
            .collect()
    };
    // Levenberg-Marquardt with a numerical Jacobian
    let mut lambda = 1e-3;
    let mut r0 = resid(&x);
    let mut e0: f64 = r0.iter().map(|v| v * v).sum();
    for _ in 0..200 {
        let mm = x.len();
        let mut jac = vec![vec![0.0; mm]; r0.len()];
        for j in 0..mm {
            let h = 1e-7 * c.radius.max(1e-9);
            let mut xp = x.clone();
            xp[j] += h;
            for (i, v) in resid(&xp).iter().enumerate() {
                jac[i][j] = (v - r0[i]) / h;
            }
        }
        let mut a = vec![vec![0.0; mm]; mm];
        let mut g = vec![0.0; mm];
        for (i, row) in jac.iter().enumerate() {
            for pp in 0..mm {
                g[pp] += row[pp] * r0[i];
                for qq in 0..mm {
                    a[pp][qq] += row[pp] * row[qq];
                }
            }
        }
        let mut accepted = false;
        while lambda < 1e12 {
            let mut ad = a.clone();
            for pp in 0..mm {
                ad[pp][pp] += lambda * a[pp][pp].max(1e-300);
            }
            let Some(dx) = solve_small(ad, g.clone()) else { break };
            let xn: Vec<f64> = x.iter().zip(&dx).map(|(v, d)| v - d).collect();
            let rn = resid(&xn);
            let en: f64 = rn.iter().map(|v| v * v).sum();
            if en < e0 {
                let small = e0 - en < 1e-14 * e0;
                x = xn;
                r0 = rn;
                e0 = en;
                lambda = (lambda * 0.3).max(1e-12);
                accepted = !small;
                break;
            }
            lambda *= 10.0;
        }
        if !accepted || e0 < 1e-30 * c.radius * c.radius {
            break;
        }
    }
    NurbsCurve::new(p, knots, build(&x), None)
}

/// Arc from a through b to c as a polynomial NURBS curve of `degree` (Alias' keypoint arcs). One span:
/// a Bezier curve, parameter = arc length. Several spans (degree 2 and more): one B-spline with simple
/// interior knots, knots in radians, as Alias (`arc_bspline`); degree 1: a polyline.
pub fn arc_three_points(a: Vec3, b: Vec3, c: Vec3, degree: usize, spans: usize) -> Result<NurbsCurve, Error> {
    if degree == 0 || spans == 0 {
        return Err(Error::Invalid("degree and spans must be at least 1".into()));
    }
    let (circle, sweep) = circle_through(a, b, c)?;
    if spans > 1 && degree > 1 {
        return arc_bspline(&circle, sweep, degree, spans);
    }
    let len = sweep * circle.radius;
    let mut pts: Vec<Vec3> = Vec::new();
    let mut knots = vec![0.0; degree + 1];
    for s in 0..spans {
        let a0 = sweep * s as f64 / spans as f64;
        let a1 = sweep * (s + 1) as f64 / spans as f64;
        let mut seg = fit_arc_span(&circle, a0, a1, degree);
        if s > 0 {
            seg.remove(0);
            knots.extend(std::iter::repeat(len * s as f64 / spans as f64).take(degree));
        }
        pts.extend(seg);
    }
    knots.extend(std::iter::repeat(len).take(degree + 1));
    NurbsCurve::new(degree, knots, pts, None)
}

/// The series in the tangent leg of [`fillet_arc`]: 1 + theta^2/96 + ...
pub(crate) fn fillet_leg_factor(th: f64) -> f64 {
    const K: [f64; 5] = [0.01041665354622463, 8.681204519259337e-05, 1.4218209987857017e-06, 1.4268188549960943e-09, 6.919645510067036e-10];
    let t2 = th * th;
    let mut g = 1.0;
    let mut tp = 1.0;
    for k in K {
        tp *= t2;
        g += k * tp;
    }
    g
}

/// Alias' fillet section (Surface Fillet, G1 Circular; measured in Alias 2027.1 between planes at
/// 5 .. 175 degrees, alias_check/FILLET_ARC_2027.md): one degree-5 Bezier span from `a` through `b`
/// to `c` with curvature 1/r at both ends (P2 off the tangent line by 5/4 a^2 / r), the middle of
/// the curve on the circle, symmetric about the bisector, and the tangent leg a = r theta / 5
/// (1 + theta^2/96 + ...): a series fitted to Alias' 35 sections (within 1.1e-8 r of them).
/// Outside 0 .. 185 degrees (or for a degenerate input) the general fit `arc_three_points`.
pub fn fillet_arc(a: Vec3, b: Vec3, c: Vec3) -> Result<NurbsCurve, Error> {
    let (circle, th) = circle_through(a, b, c)?;
    if !(th > 1e-6 && th < 185f64.to_radians()) {
        return arc_three_points(a, b, c, 5, 1);
    }
    let leg = th / 5.0 * fillet_leg_factor(th); // unit radius
    let h = 1.25 * leg * leg;
    let (ch, sh) = ((0.5 * th).cos(), (0.5 * th).sin());
    // the middle of the curve on the circle: (2 P0 + 10 P1 + 20 P2) . m = 32 (m the bisector)
    let s = (32.0 - 12.0 * ch - 10.0 * leg * sh - 20.0 * (1.0 - h) * ch) / (20.0 * sh);
    let (ct, st) = (th.cos(), th.sin());
    let unit = [(1.0, 0.0), (1.0, leg), (1.0 - h, s)];
    let mirror = |p: (f64, f64)| (ct * p.0 + st * p.1, st * p.0 - ct * p.1);
    let mut uv: Vec<(f64, f64)> = unit.to_vec();
    uv.extend(unit.iter().rev().map(|&p| mirror(p)));
    let pts: Vec<Vec3> = uv.iter().map(|&(x, y)| circle.center + (circle.e1 * x + circle.e2 * y) * circle.radius).collect();
    let len = th * circle.radius;
    let mut knots = vec![0.0; 6];
    knots.extend([len; 6]);
    NurbsCurve::new(5, knots, pts, None)
}

/// Alias' Bridge Fillet section (measured in Alias 2027.1 on ribs with tilted walls,
/// alias_check/BRIDGE_FILLET_2027.md): one degree-5 Bezier span from `a` over `b` to `c`, the quintic
/// Hermite interpolant of the circle parametrized by arc length (position and first derivative)
/// at t = 0, at t = the arc fraction of `b` (the contact with the bridge surface) and at t = 1. The
/// legs are r theta / 5. Matches Alias' sections within 1e-7 mm.
pub fn bridge_arc(a: Vec3, b: Vec3, c: Vec3) -> Result<NurbsCurve, Error> {
    let (circle, th) = circle_through(a, b, c)?;
    let v = b - circle.center;
    let mut ab = v.dot(circle.e2).atan2(v.dot(circle.e1));
    if ab < 0.0 {
        ab += 2.0 * std::f64::consts::PI;
    }
    let tb = ab / th;
    if !(tb > 0.05 && tb < 0.95) {
        return fillet_arc(a, b, c);
    }
    let n = 5;
    let d = |t: f64| -> Vec<f64> {
        // derivatives of the Bernstein polynomials of degree 5
        let low = bernstein(n - 1, t);
        (0..=n).map(|i| n as f64 * ((if i >= 1 { low[i - 1] } else { 0.0 }) - (if i < n { low[i] } else { 0.0 }))).collect()
    };
    let rows = vec![bernstein(n, 0.0), d(0.0), bernstein(n, tb), d(tb), bernstein(n, 1.0), d(1.0)];
    let r = circle.radius;
    let rhs: Vec<Vec3> = [0.0, tb, 1.0].iter().flat_map(|&t| [circle.at(th * t), circle.tangent(th * t) * (r * th)]).collect();
    let cols: Vec<Vec<f64>> = (0..3)
        .map(|k| {
            let b: Vec<f64> = rhs.iter().map(|p| [p.x, p.y, p.z][k]).collect();
            solve_small(rows.clone(), b)
        })
        .collect::<Option<Vec<_>>>()
        .ok_or_else(|| Error::Invalid("bridge fillet section: singular interpolation".into()))?;
    let pts: Vec<Vec3> = (0..=n).map(|i| Vec3::new(cols[0][i], cols[1][i], cols[2][i])).collect();
    let len = th * r;
    let mut knots = vec![0.0; 6];
    knots.extend([len; 6]);
    NurbsCurve::new(5, knots, pts, None)
}

/// The bridge fillet's section of degree `deg` (Alias' Explicit Control (Section) V Degree, 2027.1, measured
/// 2026-12-14 on a semicircle, t_b = 0.5): the circle by arc length is interpolated with position and tangent at
/// both ends; an odd degree adds position and tangent at the bridge contact t_b, an even one its position only;
/// the remaining conditions are positions spread evenly over each half (0 .. t_b, t_b .. 1): degree 6 at t_b / 2,
/// t_b, (1 + t_b) / 2, degree 7 the tangent at t_b too. Degrees 5, 6, 7 match Alias within 4e-7 mm (the spread
/// for t_b other than 0.5 and degrees 8, 9 not compared). Degree 5 is `bridge_arc`.
pub fn bridge_arc_degree(a: Vec3, b: Vec3, c: Vec3, deg: usize) -> Result<NurbsCurve, Error> {
    if deg <= 5 {
        return bridge_arc(a, b, c);
    }
    let (circle, th) = circle_through(a, b, c)?;
    let v = b - circle.center;
    let mut ab = v.dot(circle.e2).atan2(v.dot(circle.e1));
    if ab < 0.0 {
        ab += 2.0 * std::f64::consts::PI;
    }
    let tb = ab / th;
    let n = deg;
    let r = circle.radius;
    let len = th * r;
    if !(tb > 0.05 && tb < 0.95) {
        let f = fillet_arc(a, b, c)?;
        return elevate_bezier(&f, n);
    }
    let d = |t: f64| -> Vec<f64> {
        let low = bernstein(n - 1, t);
        (0..=n).map(|i| n as f64 * ((if i >= 1 { low[i - 1] } else { 0.0 }) - (if i < n { low[i] } else { 0.0 }))).collect()
    };
    let mut rows = vec![bernstein(n, 0.0), d(0.0), bernstein(n, 1.0), d(1.0), bernstein(n, tb)];
    let mut rhs = vec![circle.at(0.0), circle.tangent(0.0) * len, circle.at(th), circle.tangent(th) * len, circle.at(th * tb)];
    if n % 2 == 1 {
        rows.push(d(tb));
        rhs.push(circle.tangent(th * tb) * len);
    }
    let k = (n + 1 - rows.len()) / 2;
    for j in 1..=k {
        for t in [tb * j as f64 / (k + 1) as f64, tb + (1.0 - tb) * j as f64 / (k + 1) as f64] {
            rows.push(bernstein(n, t));
            rhs.push(circle.at(th * t));
        }
    }
    let cols: Vec<Vec<f64>> = (0..3)
        .map(|q| {
            let bb: Vec<f64> = rhs.iter().map(|p| [p.x, p.y, p.z][q]).collect();
            solve_small(rows.clone(), bb)
        })
        .collect::<Option<Vec<_>>>()
        .ok_or_else(|| Error::Invalid("bridge fillet section: singular interpolation".into()))?;
    let pts: Vec<Vec3> = (0..=n).map(|i| Vec3::new(cols[0][i], cols[1][i], cols[2][i])).collect();
    let mut knots = vec![0.0; n + 1];
    knots.extend(vec![len; n + 1]);
    NurbsCurve::new(n, knots, pts, None)
}

/// A single-span (Bezier) curve raised to degree `to` (same shape).
fn elevate_bezier(f: &NurbsCurve, to: usize) -> Result<NurbsCurve, Error> {
    let mut p: Vec<Vec3> = f.points.clone();
    while p.len() - 1 < to {
        let m = p.len() - 1;
        let mut q = vec![p[0]];
        for i in 1..=m {
            let a = i as f64 / (m + 1) as f64;
            q.push(p[i - 1] * a + p[i] * (1.0 - a));
        }
        q.push(p[m]);
        p = q;
    }
    let (k0, k1) = (f.knots[0], f.knots[f.knots.len() - 1]);
    let mut knots = vec![k0; to + 1];
    knots.extend(vec![k1; to + 1]);
    NurbsCurve::new(to, knots, p, None)
}

/// Full circle as one open curve starting at `start` (Alias keypoint circle: degree 6, one span). Several
/// spans: one B-spline with simple interior knots as the keypoint arcs (`arc_bspline`; for the circle by
/// analogy, not measured in Alias).
pub fn circle_open(center: Vec3, start: Vec3, normal: Vec3, degree: usize, spans: usize) -> Result<NurbsCurve, Error> {
    if spans > 1 && degree > 1 {
        let r = start.distance(center);
        if r <= 0.0 {
            return Err(Error::Invalid("the circle needs a radius".into()));
        }
        let e1 = (start - center) / r;
        let nn = normal - e1 * normal.dot(e1);
        if nn.norm() < 1e-12 {
            return Err(Error::Invalid("the radius lies along the view direction".into()));
        }
        let e2 = (nn / nn.norm()).cross(e1);
        return arc_bspline(&Circle { center, radius: r, e1, e2 }, 2.0 * std::f64::consts::PI, degree, spans);
    }
    circle_pieces(center, start, normal, degree, spans)
}

/// Full circle as `spans` Bezier pieces of `degree` joined with tangent continuity (knot multiplicity =
/// degree), parameter = arc length (the tube's section).
pub fn circle_pieces(center: Vec3, start: Vec3, normal: Vec3, degree: usize, spans: usize) -> Result<NurbsCurve, Error> {
    let r = start.distance(center);
    if r <= 0.0 {
        return Err(Error::Invalid("the circle needs a radius".into()));
    }
    let e1 = (start - center) / r;
    let nn = normal - e1 * normal.dot(e1);
    if nn.norm() < 1e-12 {
        return Err(Error::Invalid("the radius lies along the view direction".into()));
    }
    let nrm = nn / nn.norm();
    let e2 = nrm.cross(e1);
    let circle = Circle { center, radius: r, e1, e2 };
    let sweep = 2.0 * std::f64::consts::PI;
    let len = sweep * r;
    let mut pts: Vec<Vec3> = Vec::new();
    let mut knots = vec![0.0; degree + 1];
    for s in 0..spans {
        let a0 = sweep * s as f64 / spans as f64;
        let a1 = sweep * (s + 1) as f64 / spans as f64;
        let mut seg = fit_arc_span(&circle, a0, a1, degree);
        if s > 0 {
            seg.remove(0);
            knots.extend(std::iter::repeat(len * s as f64 / spans as f64).take(degree));
        }
        pts.extend(seg);
    }
    knots.extend(std::iter::repeat(len).take(degree + 1));
    NurbsCurve::new(degree, knots, pts, None)
}

/// Periodic (closed, smooth everywhere) circle, as Alias' Curves > Circle (defaults: degree 5,
/// 12 spans). The control points sit on a regular polygon, scaled so that the curve passes
/// through the circle at every knot; it runs clockwise around `normal` from the start point.
pub fn circle_periodic(center: Vec3, start: Vec3, normal: Vec3, degree: usize, spans: usize) -> Result<NurbsCurve, Error> {
    let r = start.distance(center);
    if r <= 0.0 || spans < 3 || degree == 0 {
        return Err(Error::Invalid("the circle needs a radius, at least 3 spans and degree 1 or more".into()));
    }
    let e1 = (start - center) / r;
    let nn = normal - e1 * normal.dot(e1);
    if nn.norm() < 1e-12 {
        return Err(Error::Invalid("the radius lies along the view direction".into()));
    }
    let nrm = nn / nn.norm();
    let e2 = nrm.cross(e1);
    let p = degree;
    let n = spans + p; // stored control points (the first p repeat at the end)
    let d = 2.0 * std::f64::consts::PI / spans as f64;
    let phase = (p as f64 - 1.0) / 2.0;
    let unit = |k: usize| {
        let a = (phase - k as f64) * d; // clockwise around the normal
        e1 * a.cos() + e2 * a.sin()
    };
    let knots: Vec<f64> = (0..n + p + 1).map(|k| k as f64 - p as f64).collect();
    let pts: Vec<Vec3> = (0..n).map(|k| center + unit(k % spans)).collect();
    let probe = NurbsCurve::new(p, knots.clone(), pts, None)?;
    let at_knot = (probe.point(0.0) - center).norm();
    let scale = r / at_knot;
    let pts: Vec<Vec3> = (0..n).map(|k| center + unit(k % spans) * scale).collect();
    NurbsCurve::new(p, knots, pts, None)
}

/// Periodic ellipse (Alias Ellipse: periodic, degree 3, 36 spans, minor/major ratio 0.5).
/// The curve passes through the ellipse at every knot, at evenly spaced parametric angles,
/// clockwise around `normal` from the end of the major axis.
pub fn ellipse_periodic(center: Vec3, major_end: Vec3, normal: Vec3, ratio: f64, degree: usize, spans: usize) -> Result<NurbsCurve, Error> {
    let a = major_end.distance(center);
    if a <= 0.0 || spans < 3 || degree == 0 || !(ratio > 0.0) {
        return Err(Error::Invalid("the ellipse needs an axis, a positive ratio, at least 3 spans".into()));
    }
    let e1 = (major_end - center) / a;
    let nn = normal - e1 * normal.dot(e1);
    if nn.norm() < 1e-12 {
        return Err(Error::Invalid("the axis lies along the view direction".into()));
    }
    let e2 = (nn / nn.norm()).cross(e1);
    let b = a * ratio;
    let p = degree;
    let nsp = spans;
    // value of the uniform B-spline basis at a knot: weights w[j] for CV offsets
    let probe_knots: Vec<f64> = (0..(2 * p + 2)).map(|k| k as f64).collect();
    let span = crate::basis::find_span(&probe_knots, p, p + 1, p as f64);
    let w = crate::basis::basis_derivatives(&probe_knots, p, span, p as f64, 0)[0].clone();
    // which CV offset sits under the knot point: curve(u=0) = sum_j w[j] * P[j - p + span - ...]
    // With knots k - p (k = 0..), u = 0 is knot index p; the non-zero basis there are N_{span-p..span}.
    let first = span - p; // index of the first non-zero basis at u = 0, relative to CV 0
    let phase = (p as f64 - 1.0) / 2.0;
    let d = 2.0 * std::f64::consts::PI / nsp as f64;
    // target point for the knot that sits at CV-offset `first` .. with angle 0 at u = 0
    let target = |m: usize| {
        let ang = -(m as f64) * d;
        (a * ang.cos(), b * ang.sin())
    };
    // circulant system: for knot m (u = m), sum_j w[j] Q[(m + first + j) mod N] = target(m)
    let mut mat = vec![vec![0.0; nsp]; nsp];
    let mut rx = vec![0.0; nsp];
    let mut ry = vec![0.0; nsp];
    for m in 0..nsp {
        for (j, wj) in w.iter().enumerate() {
            mat[m][(m + first + j) % nsp] += wj;
        }
        let (x, y) = target(m);
        rx[m] = x;
        ry[m] = y;
    }
    let _ = phase;
    let qx = solve_small(mat.clone(), rx).ok_or_else(|| Error::Invalid("ellipse system is singular".into()))?;
    let qy = solve_small(mat, ry).ok_or_else(|| Error::Invalid("ellipse system is singular".into()))?;
    let n = nsp + p;
    let knots: Vec<f64> = (0..n + p + 1).map(|k| k as f64 - p as f64).collect();
    let pts: Vec<Vec3> = (0..n).map(|k| center + e1 * qx[k % nsp] + e2 * qy[k % nsp]).collect();
    NurbsCurve::new(p, knots, pts, None)
}
