// SPDX-License-Identifier: Apache-2.0
//! Change the degree of a curve, or of a surface in one direction.
//!
//! Raising the degree is exact: the new curve is the same point set. Every
//! distinct interior knot keeps its continuity, so its multiplicity grows by
//! the degree difference (a single-span Bezier curve stays one span). The new
//! control points come from collocation at the Greville abscissae of the new
//! spline space, which contains the old curve, so the solve reproduces it.
//!
//! Lowering the degree cannot keep every shape. The spans stay the same and
//! the control points are a least-squares fit (end points kept); the largest
//! deviation is returned so the caller can show it.
//!
//! The change is linear in the control points: one matrix, applied to every
//! row of a surface (and to weighted points for rational geometry).

use crate::basis::{basis_derivatives, find_span};
use crate::curve::NurbsCurve;
use crate::surface::NurbsSurface;
use crate::vec3::Vec3;
use crate::Error;

/// New knots plus the matrix that maps old control points to new ones.
pub struct DegreeMap {
    pub degree: usize,
    pub knots: Vec<f64>,
    /// new_count x old_count
    pub matrix: Vec<Vec<f64>>,
    pub exact: bool,
}

fn distinct(knots: &[f64]) -> Vec<(f64, usize)> {
    let mut out: Vec<(f64, usize)> = Vec::new();
    for &k in knots {
        match out.last_mut() {
            Some((v, m)) if *v == k => *m += 1,
            _ => out.push((k, 1)),
        }
    }
    out
}

fn basis_at(knots: &[f64], p: usize, n: usize, u: f64) -> Vec<f64> {
    let span = find_span(knots, p, n, u);
    let d = basis_derivatives(knots, p, span, u, 0);
    let mut row = vec![0.0; n];
    for r in 0..=p {
        row[span - p + r] = d[0][r];
    }
    row
}

/// Solve A X = B for X (A: n x n, B: n x m), Gaussian elimination with pivoting.
fn solve_matrix(mut a: Vec<Vec<f64>>, mut b: Vec<Vec<f64>>) -> Result<Vec<Vec<f64>>, Error> {
    let n = a.len();
    for c in 0..n {
        let piv = (c..n).max_by(|&x, &y| a[x][c].abs().partial_cmp(&a[y][c].abs()).unwrap()).unwrap();
        if a[piv][c].abs() < 1e-14 {
            return Err(Error::Invalid("degree change: singular system".into()));
        }
        a.swap(c, piv);
        b.swap(c, piv);
        for r in 0..n {
            if r == c {
                continue;
            }
            let f = a[r][c] / a[c][c];
            if f != 0.0 {
                let (ac, bc) = (a[c].clone(), b[c].clone());
                for k in c..n {
                    a[r][k] -= f * ac[k];
                }
                for k in 0..bc.len() {
                    b[r][k] -= f * bc[k];
                }
            }
        }
    }
    for r in 0..n {
        let d = a[r][r];
        for v in b[r].iter_mut() {
            *v /= d;
        }
    }
    Ok(b)
}

/// The map from a degree-`p` spline space (knots, `count` control points) to degree `new_p`.
pub fn degree_map(knots: &[f64], p: usize, count: usize, new_p: usize) -> Result<DegreeMap, Error> {
    if new_p == 0 {
        return Err(Error::Invalid("degree must be at least 1".into()));
    }
    let (a, b) = (knots[p], knots[count]);
    // The new space is clamped on the domain [a, b]: knots outside it (an unclamped end) and knots a rounding away from
    // an end or from each other (a split leaves 0.4999999999999999 next to 0.5) do not make knots of their own. Before,
    // every distinct value at or beyond an end added a whole clamp, so such a knot vector had too many knots for its
    // points and the collocation was singular.
    let tol = 1e-12 * (b - a).abs().max(a.abs()).max(b.abs()).max(1e-300);
    let mut dk: Vec<(f64, usize)> = Vec::new();
    for (v, m) in distinct(knots) {
        if v <= a + tol || v >= b - tol {
            continue;
        }
        match dk.last_mut() {
            Some((w, mm)) if v - *w <= tol => *mm += m,
            _ => dk.push((v, m)),
        }
    }
    let raise = new_p >= p;
    let mut new_knots: Vec<f64> = std::iter::repeat(a).take(new_p + 1).collect();
    for &(v, m) in &dk {
        let mm = if raise { m + (new_p - p) } else { m.saturating_sub(p - new_p).max(1) }.min(new_p);
        new_knots.extend(std::iter::repeat(v).take(mm));
    }
    new_knots.extend(std::iter::repeat(b).take(new_p + 1));
    let n_new = new_knots.len() - new_p - 1;
    if n_new < new_p + 1 {
        return Err(Error::Invalid("too few control points for that degree".into()));
    }
    if raise {
        // collocation at the Greville abscissae of the new space
        let g: Vec<f64> = (0..n_new)
            .map(|i| new_knots[i + 1..=i + new_p].iter().sum::<f64>() / new_p as f64)
            .collect();
        let am: Vec<Vec<f64>> = g.iter().map(|&u| basis_at(&new_knots, new_p, n_new, u)).collect();
        let bm: Vec<Vec<f64>> = g.iter().map(|&u| basis_at(knots, p, count, u)).collect();
        let matrix = solve_matrix(am, bm)?;
        return Ok(DegreeMap { degree: new_p, knots: new_knots, matrix, exact: true });
    }
    // lowering: least squares on dense samples, end control points kept
    let spans = dk.len() + 1;
    let s = 24 * spans + 2;
    let samples: Vec<f64> = (0..s).map(|k| a + (b - a) * k as f64 / (s - 1) as f64).collect();
    let mut ata = vec![vec![0.0; n_new]; n_new];
    let mut atb = vec![vec![0.0; count]; n_new];
    for &u in &samples {
        let an = basis_at(&new_knots, new_p, n_new, u);
        let bo = basis_at(knots, p, count, u);
        for i in 0..n_new {
            if an[i] == 0.0 {
                continue;
            }
            for j in 0..n_new {
                ata[i][j] += an[i] * an[j];
            }
            for j in 0..count {
                atb[i][j] += an[i] * bo[j];
            }
        }
    }
    // keep the end points: replace the first and last equations
    for (row, src) in [(0usize, 0usize), (n_new - 1, count - 1)] {
        ata[row] = vec![0.0; n_new];
        ata[row][row] = 1.0;
        atb[row] = vec![0.0; count];
        atb[row][src] = 1.0;
    }
    let matrix = solve_matrix(ata, atb)?;
    Ok(DegreeMap { degree: new_p, knots: new_knots, matrix, exact: false })
}

fn apply(matrix: &[Vec<f64>], pts: &[Vec3], w: Option<&[f64]>) -> (Vec<Vec3>, Option<Vec<f64>>) {
    match w {
        None => (
            matrix.iter().map(|row| row.iter().zip(pts).fold(Vec3::ZERO, |acc, (&c, &p)| acc + p * c)).collect(),
            None,
        ),
        Some(w) => {
            let mut out_p = Vec::new();
            let mut out_w = Vec::new();
            for row in matrix {
                let mut hp = Vec3::ZERO;
                let mut hw = 0.0;
                for ((&c, &p), &wi) in row.iter().zip(pts).zip(w) {
                    hp += p * (c * wi);
                    hw += c * wi;
                }
                out_p.push(hp / hw);
                out_w.push(hw);
            }
            (out_p, Some(out_w))
        }
    }
}

/// Largest distance between two curves on the same domain, sampled densely.
pub fn curve_deviation(a: &NurbsCurve, b: &NurbsCurve) -> f64 {
    let (u0, u1) = a.domain();
    let n = 64 * a.span_count().max(b.span_count()).max(1);
    (0..=n)
        .map(|k| {
            let u = u0 + (u1 - u0) * k as f64 / n as f64;
            a.point(u).distance(b.point(u))
        })
        .fold(0.0, f64::max)
}

/// The curve with a new degree, and the largest deviation from the original (0 when raised).
pub fn curve_with_degree(c: &NurbsCurve, new_p: usize) -> Result<(NurbsCurve, f64), Error> {
    if new_p == c.degree {
        return Ok((c.clone(), 0.0));
    }
    let map = degree_map(&c.knots, c.degree, c.points.len(), new_p)?;
    let (pts, w) = apply(&map.matrix, &c.points, c.weights.as_deref());
    let out = NurbsCurve::new(new_p, map.knots, pts, w)?;
    let dev = curve_deviation(c, &out);
    Ok((out, dev))
}

/// The surface with a new degree in u (`along_u`) or v, and the largest deviation.
pub fn surface_with_degree(s: &NurbsSurface, along_u: bool, new_p: usize) -> Result<(NurbsSurface, f64), Error> {
    let (p, knots, count) = if along_u { (s.degree_u, &s.knots_u, s.count_u) } else { (s.degree_v, &s.knots_v, s.count_v) };
    if new_p == p {
        return Ok((s.clone(), 0.0));
    }
    let map = degree_map(knots, p, count, new_p)?;
    let n_new = map.matrix.len();
    let (cu, cv) = (s.count_u, s.count_v);
    let (nu, nv) = if along_u { (n_new, cv) } else { (cu, n_new) };
    let mut pts = vec![Vec3::ZERO; nu * nv];
    let mut wts = s.weights.as_ref().map(|_| vec![1.0; nu * nv]);
    let lines = if along_u { cv } else { cu };
    for l in 0..lines {
        let idx: Vec<usize> = if along_u { (0..cu).map(|i| i * cv + l).collect() } else { (0..cv).map(|j| l * cv + j).collect() };
        let line_p: Vec<Vec3> = idx.iter().map(|&k| s.points[k]).collect();
        let line_w: Option<Vec<f64>> = s.weights.as_ref().map(|w| idx.iter().map(|&k| w[k]).collect());
        let (np, nw) = apply(&map.matrix, &line_p, line_w.as_deref());
        for (k, q) in np.into_iter().enumerate() {
            let t = if along_u { k * nv + l } else { l * nv + k };
            pts[t] = q;
            if let (Some(ws), Some(nw)) = (wts.as_mut(), nw.as_ref()) {
                ws[t] = nw[k];
            }
        }
    }
    let (ku, kv) = if along_u { (map.knots.clone(), s.knots_v.clone()) } else { (s.knots_u.clone(), map.knots.clone()) };
    let (du, dv) = if along_u { (new_p, s.degree_v) } else { (s.degree_u, new_p) };
    let out = NurbsSurface::new(du, dv, ku, kv, nu, nv, pts, wts)?;
    // deviation on a grid
    let (u0, u1) = s.domain_u();
    let (v0, v1) = s.domain_v();
    let n = 24;
    let mut dev: f64 = 0.0;
    for a in 0..=n {
        for b in 0..=n {
            let u = u0 + (u1 - u0) * a as f64 / n as f64;
            let v = v0 + (v1 - v0) * b as f64 / n as f64;
            dev = dev.max(s.point(u, v).distance(out.point(u, v)));
        }
    }
    Ok((out, dev))
}
