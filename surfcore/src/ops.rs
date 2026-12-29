// SPDX-License-Identifier: Apache-2.0
//! Editing operations used by the object- and surface-edit tools: least-squares fitting,
//! rebuild, split, join (attach), extend, offset, planarize, smooth, fillet, projection of
//! curves onto surfaces and surface/surface intersection.
//!
//! Exact where the operation allows it (split, join, extend by extrapolation keep the
//! shape); fitted otherwise (rebuild, offset), with the deviation measurable by the caller.

use crate::arc::fillet_arc;
use crate::basis::{basis_derivatives, find_span, SMALL_DEGREE};
use crate::curve::NurbsCurve;
use crate::degree::{curve_with_degree, surface_with_degree};
use crate::iges_read::{beside_pole, pole_side, project_uv};
use crate::surface::NurbsSurface;
use crate::surfaces::normalized;
use crate::vec3::Vec3;
use crate::Error;

// --------------------------------------------------------------------------- small linear algebra

fn two_rows(m: &mut [Vec<f64>], r: usize, c: usize) -> (&mut Vec<f64>, &Vec<f64>) {
    let (low, high) = m.split_at_mut(r.max(c));
    if r < c { (&mut low[r], &high[0]) } else { (&mut high[0], &low[c]) }
}

pub(crate) fn solve_dense(mut a: Vec<Vec<f64>>, mut b: Vec<Vec<f64>>) -> Result<Vec<Vec<f64>>, Error> {
    let n = a.len();
    for c in 0..n {
        let piv = (c..n).max_by(|&x, &y| a[x][c].abs().partial_cmp(&a[y][c].abs()).unwrap()).unwrap();
        if a[piv][c].abs() < 1e-300 {
            return Err(Error::Invalid("singular system (too few samples for the requested spans)".into()));
        }
        a.swap(c, piv);
        b.swap(c, piv);
        // (a fit's matrix is a band: nothing to take off behind the row's last number)
        let end = a[c].iter().rposition(|x| *x != 0.0).map_or(c, |k| k + 1).max(c);
        for r in 0..n {
            if r != c {
                let f = a[r][c] / a[c][c];
                if f != 0.0 {
                    let (x, y) = two_rows(&mut a, r, c);
                    for (x, y) in x[c..end].iter_mut().zip(&y[c..end]) {
                        *x -= f * y;
                    }
                    let (x, y) = two_rows(&mut b, r, c);
                    for (x, y) in x.iter_mut().zip(y) {
                        *x -= f * y;
                    }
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

fn basis_full(knots: &[f64], p: usize, n: usize, u: f64) -> Vec<f64> {
    let span = find_span(knots, p, n, u);
    let d = basis_derivatives(knots, p, span, u, 0);
    let mut row = vec![0.0; n];
    for r in 0..=p {
        row[span - p + r] = d[0][r];
    }
    row
}

/// Chord-length parameters in [0, 1].
pub fn chord_params(pts: &[Vec3]) -> Vec<f64> {
    let mut t = vec![0.0; pts.len()];
    for k in 1..pts.len() {
        t[k] = t[k - 1] + pts[k].distance(pts[k - 1]).max(1e-300);
    }
    let l = *t.last().unwrap();
    t.iter().map(|x| x / l).collect()
}

fn uniform_knots(p: usize, spans: usize) -> Vec<f64> {
    let mut k = vec![0.0; p + 1];
    k.extend((1..spans).map(|i| i as f64 / spans as f64));
    k.extend(std::iter::repeat(1.0).take(p + 1));
    k
}

/// Least-squares fit of a clamped curve of `degree` with `spans` uniform spans through the
/// points at parameters `params` (chord length when None). End points are interpolated.
pub fn fit_curve(points: &[Vec3], degree: usize, spans: usize, params: Option<&[f64]>) -> Result<NurbsCurve, Error> {
    let p = degree.max(1);
    let spans = spans.max(1);
    let n = spans + p;
    let t: Vec<f64> = match params {
        Some(t) => t.to_vec(),
        None => chord_params(points),
    };
    if points.len() < n {
        return Err(Error::Invalid(format!("fit needs at least {n} samples")));
    }
    fit_curve_knots(points, p, uniform_knots(p, spans), &t)
}

/// [`fit_curve`] with a given clamped knot vector (degree `p`) and parameters `t`.
pub fn fit_curve_knots(points: &[Vec3], p: usize, knots: Vec<f64>, t: &[f64]) -> Result<NurbsCurve, Error> {
    let pts = fit_lines_knots(&[points], p, &knots, t)?.swap_remove(0);
    NurbsCurve::new(if pts.len() == 2 { 1 } else { p }, knots, pts, None)
}

/// The CVs of [`fit_curve`] for several lines of points with the same parameters: one matrix, solved for all of them at once
/// (the same numbers to the last digit as line by line; a fillet fits its 21 rows with every number of spans).
pub fn fit_lines<L: AsRef<[Vec3]>>(lines: &[L], degree: usize, spans: usize, t: &[f64]) -> Result<Vec<Vec<Vec3>>, Error> {
    let (p, spans) = (degree.max(1), spans.max(1));
    fit_lines_knots(lines, p, &uniform_knots(p, spans), t)
}

/// [`fit_lines`] with a given clamped knot vector (degree `p`).
pub fn fit_lines_knots<L: AsRef<[Vec3]>>(lines: &[L], p: usize, knots: &[f64], t: &[f64]) -> Result<Vec<Vec<Vec3>>, Error> {
    let n = knots.len() - p - 1;
    if t.len() < n || lines.iter().any(|l| l.as_ref().len() != t.len()) {
        return Err(Error::Invalid(format!("fit needs at least {n} samples")));
    }
    let ends: Vec<(Vec3, Vec3)> = lines.iter().map(|l| (l.as_ref()[0], l.as_ref()[t.len() - 1])).collect();
    if n == 2 {
        return Ok(ends.iter().map(|&(a, b)| vec![a, b]).collect());
    }
    let m = n - 2;
    let mut ata = vec![vec![0.0; m]; m];
    let mut atb = vec![vec![0.0; 3 * lines.len()]; m];
    let mut rest = vec![0.0; 3 * lines.len()];
    for (k, &u) in t.iter().enumerate() {
        let span = find_span(knots, p, n, u);
        let row = basis_derivatives(knots, p, span, u, 0).swap_remove(0);
        let first = span - p;                               // (the first CV with a share in this point)
        let share = |i: usize| if i >= first && i <= span { row[i - first] } else { 0.0 };
        for ((l, &(p0, pn)), r) in lines.iter().zip(&ends).zip(rest.chunks_exact_mut(3)) {
            let d = l.as_ref()[k] - p0 * share(0) - pn * share(n - 1);
            (r[0], r[1], r[2]) = (d.x, d.y, d.z);
        }
        for i in first.max(1)..=span.min(n - 2) {
            let bi = share(i);
            if bi == 0.0 {
                continue;
            }
            for j in first.max(1)..=span.min(n - 2) {
                ata[i - 1][j - 1] += bi * share(j);
            }
            for (x, r) in atb[i - 1].iter_mut().zip(&rest) {
                *x += bi * r;
            }
        }
    }
    // a whisper of smoothing keeps empty spans well defined
    for (i, row) in ata.iter_mut().enumerate() {
        row[i] += 1e-12;
    }
    let x = solve_dense(ata, atb)?;
    Ok(ends.iter()
        .enumerate()
        .map(|(l, &(p0, pn))| std::iter::once(p0).chain(x.iter().map(|r| Vec3::new(r[3 * l], r[3 * l + 1], r[3 * l + 2]))).chain([pn]).collect())
        .collect())
}

/// Least-squares surface through a grid of points (rows along u, `cols` points along v).
pub fn fit_surface(grid: &[Vec3], rows: usize, cols: usize, du: usize, dv: usize, su: usize, sv: usize) -> Result<NurbsSurface, Error> {
    if grid.len() != rows * cols {
        return Err(Error::Invalid("grid size mismatch".into()));
    }
    // averaged chord parameters in each direction
    let mut tv = vec![0.0; cols];
    for i in 0..rows {
        let c = chord_params(&grid[i * cols..(i + 1) * cols]);
        for j in 0..cols {
            tv[j] += c[j] / rows as f64;
        }
    }
    let mut tu = vec![0.0; rows];
    for j in 0..cols {
        let col: Vec<Vec3> = (0..rows).map(|i| grid[i * cols + j]).collect();
        let c = chord_params(&col);
        for i in 0..rows {
            tu[i] += c[i] / cols as f64;
        }
    }
    let (du, dv) = (du.max(1), dv.max(1));
    fit_surface_knots(grid, rows, cols, du, dv, uniform_knots(du, su.max(1)), uniform_knots(dv, sv.max(1)), &tu, &tv)
}

/// Points on the curve at evenly spaced parameters (n >= 2).
pub fn sample_curve(c: &NurbsCurve, n: usize) -> (Vec<Vec3>, Vec<f64>) {
    let (a, b) = c.domain();
    let t: Vec<f64> = (0..n).map(|k| k as f64 / (n - 1) as f64).collect();
    (t.iter().map(|&x| c.point(a + (b - a) * x)).collect(), t)
}

// --------------------------------------------------------------------------- curves

/// Rebuild with a new degree and number of spans (least squares, ends kept).
pub fn curve_rebuild(c: &NurbsCurve, degree: usize, spans: usize) -> Result<NurbsCurve, Error> {
    let (pts, t) = sample_curve(c, 40 * spans.max(1) + 2 * degree + 20);
    fit_curve(&pts, degree, spans, Some(&t))
}

/// Split at parameter u (shape kept exactly). u must lie inside the domain.
pub fn curve_split(c: &NurbsCurve, u: f64) -> Result<(NurbsCurve, NurbsCurve), Error> {
    let c = normalized(c);
    let p = c.degree;
    let have = c.knots.iter().filter(|&&k| (k - u).abs() < 1e-14).count();
    let c = if have < p { c.insert_knot(u, p - have)? } else { c };
    let k = c.knots.iter().position(|&x| (x - u).abs() < 1e-14).ok_or_else(|| Error::Invalid("split failed".into()))?;
    if k == 0 || k + p >= c.knots.len() - 1 {
        return Err(Error::Invalid("cannot split a curve at its end".into()));
    }
    // CVs 0 .. k-1 belong to the first piece (k = index of first u knot; first piece has k CVs)
    let n1 = k;
    let mut k1: Vec<f64> = c.knots[..n1 + p + 1].to_vec();
    if let Some(l) = k1.last_mut() {
        *l = u;
    }
    let mut k1 = k1;
    k1.truncate(n1 + p + 1);
    let k1: Vec<f64> = k1.iter().map(|&x| x.min(u)).collect();
    let p1: Vec<Vec3> = c.points[..n1].to_vec();
    let w1 = c.weights.as_ref().map(|w| w[..n1].to_vec());
    let p2: Vec<Vec3> = c.points[n1 - 1..].to_vec();
    let w2 = c.weights.as_ref().map(|w| w[n1 - 1..].to_vec());
    let mut k2 = vec![u; p + 1];
    k2.extend(c.knots[k + p..].iter().copied());
    let a = NurbsCurve::new(p, k1, p1, w1)?;
    let b = NurbsCurve::new(p, k2, p2, w2)?;
    Ok((a, b))
}

/// Join two curves end to end (C0 at the joint). They are turned around as needed so that
/// the closest pair of ends meet; the joint is placed half way between them. Returns the
/// curve and the gap that was closed.
pub fn curve_join(a: &NurbsCurve, b: &NurbsCurve) -> Result<(NurbsCurve, f64), Error> {
    let (a0, a1) = (a.point(a.domain().0), a.point(a.domain().1));
    let (b0, b1) = (b.point(b.domain().0), b.point(b.domain().1));
    let opts = [(false, false, a1.distance(b0)), (false, true, a1.distance(b1)), (true, false, a0.distance(b0)), (true, true, a0.distance(b1))];
    let &(ra, rb, gap) = opts.iter().min_by(|x, y| x.2.partial_cmp(&y.2).unwrap()).unwrap();
    let a = if ra { a.reversed() } else { a.clone() };
    let b = if rb { b.reversed() } else { b.clone() };
    let p = a.degree.max(b.degree);
    let a = normalized(&if a.degree < p { curve_with_degree(&a, p)?.0 } else { a });
    let mut b = normalized(&if b.degree < p { curve_with_degree(&b, p)?.0 } else { b });
    // equal weights at the joint
    if let (Some(wa), Some(wb)) = (a.weights.as_ref(), b.weights.as_mut()) {
        let f = wa[wa.len() - 1] / wb[0];
        for w in wb.iter_mut() {
            *w *= f;
        }
    }
    let na = a.points.len();
    let mut knots: Vec<f64> = a.knots[..na].to_vec(); // 0.. up to the last interior of a (p+1 zeros + interior)
    knots.extend(std::iter::repeat(1.0).take(p));
    knots.extend(b.knots[p + 1..].iter().map(|k| k + 1.0));
    let mut pts = a.points.clone();
    let joint = (pts[na - 1] + b.points[0]) * 0.5;
    pts[na - 1] = joint;
    pts.extend(b.points[1..].iter().copied());
    let weights = match (a.weights.as_ref(), b.weights.as_ref()) {
        (None, None) => None,
        _ => {
            let mut w: Vec<f64> = (0..na).map(|i| a.weight(i)).collect();
            w.extend((1..b.points.len()).map(|i| b.weight(i)));
            Some(w)
        }
    };
    let c = NurbsCurve::new(p, knots.iter().map(|k| k / 2.0).collect(), pts, weights)?;
    Ok((c, gap))
}

fn last_span_bezier(c: &NurbsCurve) -> Result<(NurbsCurve, f64, f64), Error> {
    let c = normalized(c);
    let p = c.degree;
    let interior: Vec<f64> = c.knots[p + 1..c.knots.len() - p - 1].to_vec();
    let start = interior.last().copied().unwrap_or(0.0);
    let piece = if start > 0.0 { curve_split(&c, start)?.1 } else { c.clone() };
    Ok((piece, start, 1.0))
}

/// Extend at the end (or start) by `length` (approximately, along the curve), continuing the
/// last span's polynomial: the extension has the same curvature behaviour (G-infinity).
pub fn curve_extend(c: &NurbsCurve, at_end: bool, length: f64) -> Result<NurbsCurve, Error> {
    if !at_end {
        return Ok(curve_extend(&c.reversed(), true, length)?.reversed());
    }
    let c = normalized(c);
    let speed = c.derivatives(1.0, 1)[1].norm().max(1e-300);
    let mut dt = length / speed;
    let mut out = extend_by_param(&c, dt)?;
    let mut last: Option<(f64, f64)> = None;
    for _ in 0..40 {
        // arc length of the added piece
        let s = 1.0 / (1.0 + dt);
        let n = 64;
        let mut got = 0.0;
        let mut prev = out.point(s);
        for k in 1..=n {
            let q = out.point(s + (1.0 - s) * k as f64 / n as f64);
            got += q.distance(prev);
            prev = q;
        }
        if got <= 0.0 || (got - length).abs() < 1e-9 * length.max(1.0) {
            break;
        }
        // far beyond the end the length grows like a power of dt (a short curve made much longer): the power from the
        // last two steps
        let power = match last {
            Some((t, g)) if (got / g).ln().abs() > 1e-12 && (dt / t).ln().abs() > 1e-14 => ((got / g).ln() / (dt / t).ln()).clamp(1.0, 9.0),
            _ => 1.0,
        };
        last = Some((dt, got));
        dt *= (length / got).powf(1.0 / power);
        out = extend_by_param(&c, dt)?;
    }
    Ok(out)
}

fn extend_by_param(c: &NurbsCurve, dt: f64) -> Result<NurbsCurve, Error> {
    let p = c.degree;
    let (bez, k0, k1) = last_span_bezier(c)?;
    let new_end = 1.0 + dt;
    if let Some(w) = &c.weights {
        // rational: the homogeneous curve (w x, w y, w z, w) is a polynomial one; its two halves are continued
        // exactly on the same knots (a refit without weights left a cylinder by millimetres)
        let part = |pts: Vec<Vec3>| NurbsCurve::new(p, c.knots.clone(), pts, None).and_then(|h| extend_by_param(&h, dt));
        let ph = part((0..c.points.len()).map(|i| c.points[i] * w[i]).collect())?;
        let wh: Vec<f64> = part(w.iter().map(|&x| Vec3::new(x, 0.0, 0.0)).collect())?.points.iter().map(|q| q.x).collect();
        let most = wh.iter().fold(0.0f64, |m, x| m.max(x.abs()));
        if wh.iter().any(|&x| x <= 1e-6 * most) {
            return Err(Error::Invalid("a rational (circular) shape cannot be extended this far".into()));
        }
        let pts = ph.points.iter().zip(&wh).map(|(&q, &x)| q / x).collect();
        return NurbsCurve::new(p, ph.knots.clone(), pts, Some(wh));
    }
    // Bezier control points of the last span, evaluated by de Casteljau beyond 1
    let eval = |u: f64| -> Vec3 {
        if u <= k0 + 1e-15 {
            return c.point(u);
        }
        let t = (u - k0) / (k1 - k0);
        let mut q = bez.points.clone();
        for r in 1..q.len() {
            for i in 0..q.len() - r {
                q[i] = q[i] * (1.0 - t) + q[i + 1] * t;
            }
        }
        q[0]
    };
    let mut knots = c.knots.clone();
    let m = knots.len();
    for k in knots[m - p - 1..].iter_mut() {
        *k = new_end;
    }
    let n = c.points.len();
    let g: Vec<f64> = (0..n).map(|i| knots[i + 1..=i + p].iter().sum::<f64>() / p as f64).collect();
    let a: Vec<Vec<f64>> = g.iter().map(|&u| basis_full(&knots, p, n, u)).collect();
    let b: Vec<Vec<f64>> = g.iter().map(|&u| { let q = eval(u); vec![q.x, q.y, q.z] }).collect();
    let x = solve_dense(a, b)?;
    let pts: Vec<Vec3> = x.iter().map(|r| Vec3::new(r[0], r[1], r[2])).collect();
    let s = 1.0 / new_end;
    NurbsCurve::new(p, knots.iter().map(|k| k * s).collect(), pts, None)
}

/// Offset in a plane (normal `normal`) by `distance` (positive = to the left of the tangent).
pub fn curve_offset(c: &NurbsCurve, distance: f64, normal: Vec3) -> Result<NurbsCurve, Error> {
    let spans = (c.span_count() * 2).max(4);
    let (_, t) = sample_curve(c, 30 * spans + 1);
    let (a, b) = c.domain();
    let nrm = normal.normalized(1e-300).unwrap_or(Vec3::new(0.0, 0.0, 1.0));
    let pts: Vec<Vec3> = t
        .iter()
        .map(|&x| {
            let d = c.derivatives(a + (b - a) * x, 1);
            let side = nrm.cross(d[1]).normalized(1e-300).unwrap_or(Vec3::ZERO);
            d[0] + side * distance
        })
        .collect();
    fit_curve(&pts, c.degree.max(3), spans, Some(&t))
}

/// Symmetric 3x3 eigen decomposition (Jacobi). Returns (values, vectors as columns).
fn eig3(m: [[f64; 3]; 3]) -> ([f64; 3], [[f64; 3]; 3]) {
    let mut a = m;
    let mut v = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]];
    for _ in 0..50 {
        let (mut p, mut q, mut big) = (0, 1, 0.0);
        for i in 0..3 {
            for j in i + 1..3 {
                if a[i][j].abs() > big {
                    big = a[i][j].abs();
                    p = i;
                    q = j;
                }
            }
        }
        if big < 1e-15 {
            break;
        }
        let th = 0.5 * (2.0 * a[p][q]).atan2(a[q][q] - a[p][p]);
        let (c, s) = (th.cos(), th.sin());
        for k in 0..3 {
            let (akp, akq) = (a[k][p], a[k][q]);
            a[k][p] = c * akp - s * akq;
            a[k][q] = s * akp + c * akq;
        }
        for k in 0..3 {
            let (apk, aqk) = (a[p][k], a[q][k]);
            a[p][k] = c * apk - s * aqk;
            a[q][k] = s * apk + c * aqk;
        }
        for k in 0..3 {
            let (vkp, vkq) = (v[k][p], v[k][q]);
            v[k][p] = c * vkp - s * vkq;
            v[k][q] = s * vkp + c * vkq;
        }
    }
    ([a[0][0], a[1][1], a[2][2]], v)
}

/// Best-fit plane of points: (centroid, unit normal).
pub fn best_plane(pts: &[Vec3]) -> (Vec3, Vec3) {
    let n = pts.len().max(1) as f64;
    let c = pts.iter().fold(Vec3::ZERO, |a, &p| a + p) / n;
    let mut m = [[0.0; 3]; 3];
    for p in pts {
        let d = [p.x - c.x, p.y - c.y, p.z - c.z];
        for i in 0..3 {
            for j in 0..3 {
                m[i][j] += d[i] * d[j];
            }
        }
    }
    let (vals, vecs) = eig3(m);
    let k = (0..3).min_by(|&a, &b| vals[a].partial_cmp(&vals[b]).unwrap()).unwrap();
    (c, Vec3::new(vecs[0][k], vecs[1][k], vecs[2][k]))
}

/// Project points onto their best-fit plane (Curve Planarize / Planarize Hull).
pub fn planarize(pts: &[Vec3]) -> Vec<Vec3> {
    let (c, n) = best_plane(pts);
    pts.iter().map(|&p| p - n * (p - c).dot(n)).collect()
}

/// Laplacian smoothing of the interior control points (ends fixed).
pub fn smooth_points(pts: &[Vec3], factor: f64, iterations: usize) -> Vec<Vec3> {
    let mut q = pts.to_vec();
    for _ in 0..iterations {
        let prev = q.clone();
        for i in 1..q.len().saturating_sub(1) {
            let avg = (prev[i - 1] + prev[i + 1]) * 0.5;
            q[i] = prev[i] + (avg - prev[i]) * factor;
        }
    }
    q
}

/// Closest parameter on a curve to a point, refined from dense sampling.
pub fn curve_closest(c: &NurbsCurve, p: Vec3) -> f64 {
    c.closest_param(p)
}

/// Fillet arc between two curves lying in a plane with normal `normal`, as Alias' Curve Fillet
/// (defaults: degree 5, 1 span, Center Radius): the section of Alias' Surface Fillet (`fillet_arc`) on a
/// circle scaled so that the curve's radius of curvature at its middle is `r` (measured in Alias 2027.1,
/// alias_check/FILLET_ARC_2027.md). Returns (arc, parameter on a, parameter on b) of the contacts.
pub fn curve_fillet(a: &NurbsCurve, b: &NurbsCurve, r: f64, normal: Vec3) -> Result<(NurbsCurve, f64, f64), Error> {
    curve_fillet_near(a, b, r, normal, None)
}

/// [`curve_fillet`] with the corner chosen by a point on each curve (see `curve_fillet_circle`).
pub fn curve_fillet_near(a: &NurbsCurve, b: &NurbsCurve, r: f64, normal: Vec3, near: Option<(Vec3, Vec3)>) -> Result<(NurbsCurve, f64, f64), Error> {
    let mut rc = r;
    let mut out = curve_fillet_circle(a, b, rc, normal, near)?;
    for _ in 0..6 {
        let (u0, u1) = out.0.domain();
        let d = out.0.derivatives(0.5 * (u0 + u1), 2);
        let k = d[1].cross(d[2]).norm() / d[1].norm().powi(3);
        if !(k > 0.0) {
            break;
        }
        let next = rc * r * k; // scale the circle so that the middle radius 1/k becomes r
        if (next - rc).abs() <= 1e-12 * r {
            break;
        }
        rc = next;
        out = curve_fillet_circle(a, b, rc, normal, near)?;
    }
    Ok(out)
}

/// Curve Fillet's Section Type G1 Circular (Alias): the Surface Fillet's circular section (`fillet_arc`) on the
/// circle of radius `r` tangent to both curves, without the Center Radius scaling of `curve_fillet`.
pub fn curve_fillet_circular(a: &NurbsCurve, b: &NurbsCurve, r: f64, normal: Vec3) -> Result<(NurbsCurve, f64, f64), Error> {
    curve_fillet_circle(a, b, r, normal, None)
}

/// [`curve_fillet_circular`] with the corner chosen by a point on each curve (see `curve_fillet_circle`).
pub fn curve_fillet_circular_near(a: &NurbsCurve, b: &NurbsCurve, r: f64, normal: Vec3, near: Option<(Vec3, Vec3)>) -> Result<(NurbsCurve, f64, f64), Error> {
    curve_fillet_circle(a, b, r, normal, near)
}

/// The fillet on a circle of radius `r` tangent to both curves (contacts, arc through the middle). Curves that cross have
/// four such circles at each crossing: the one whose contacts lie nearest to the two points `near` (on a, on b) is taken;
/// without them any of the closest.
fn curve_fillet_circle(a: &NurbsCurve, b: &NurbsCurve, r: f64, normal: Vec3, near: Option<(Vec3, Vec3)>) -> Result<(NurbsCurve, f64, f64), Error> {
    let nrm = normal.normalized(1e-300).ok_or_else(|| Error::Invalid("fillet needs a plane".into()))?;
    let sample = |c: &NurbsCurve, side: f64| -> Vec<(Vec3, f64)> {
        let (u0, u1) = c.domain();
        (0..=400)
            .map(|k| {
                let u = u0 + (u1 - u0) * k as f64 / 400.0;
                let d = c.derivatives(u, 1);
                let s = nrm.cross(d[1]).normalized(1e-300).unwrap_or(Vec3::ZERO);
                (d[0] + s * (r * side), u)
            })
            .collect()
    };
    // try the four side combinations; keep the closest crossing of the offset polylines
    let mut best: Option<(f64, Vec3)> = None;
    for sa in [-1.0, 1.0] {
        for sb in [-1.0, 1.0] {
            let oa = sample(a, sa);
            let ob = sample(b, sb);
            for i in 0..oa.len() - 1 {
                for j in 0..ob.len() - 1 {
                    if let Some(x) = seg_seg_2d(oa[i].0, oa[i + 1].0, ob[j].0, ob[j + 1].0, nrm) {
                        let (qa, qb) = (a.point(oa[i].1), b.point(ob[j].1));
                        let score = match near {
                            Some((na, nb)) => (qa - na).norm() + (qb - nb).norm(),
                            None => (x - qa).norm() + (x - qb).norm(),
                        };
                        if best.as_ref().map_or(true, |(s, _)| score < *s) {
                            best = Some((score, x));
                        }
                    }
                }
            }
        }
    }
    let (_, center) = best.ok_or_else(|| Error::Invalid("no fillet of that radius fits between the curves".into()))?;
    let ua = a.closest_param(center);
    let ub = b.closest_param(center);
    let pa = a.point(ua);
    let pb = b.point(ub);
    let mid_dir = ((pa - center) + (pb - center)).normalized(1e-300).ok_or_else(|| Error::Invalid("fillet: half circle".into()))?;
    let mid = center + mid_dir * r;
    let arc = fillet_arc(pa, mid, pb)?;
    Ok((arc, ua, ub))
}

fn seg_seg_2d(p1: Vec3, p2: Vec3, q1: Vec3, q2: Vec3, n: Vec3) -> Option<Vec3> {
    // intersection in the plane with normal n (points are in that plane)
    let e1 = (p2 - p1).normalized(1e-300)?;
    let e2 = n.cross(e1);
    let to2 = |v: Vec3| ((v - p1).dot(e1), (v - p1).dot(e2));
    let (ax, ay) = (0.0, 0.0);
    let (bx, by) = to2(p2);
    let (cx, cy) = to2(q1);
    let (dx, dy) = to2(q2);
    let den = (bx - ax) * (dy - cy) - (by - ay) * (dx - cx);
    if den.abs() < 1e-300 {
        return None;
    }
    let t = ((cx - ax) * (dy - cy) - (cy - ay) * (dx - cx)) / den;
    let s = ((cx - ax) * (by - ay) - (cy - ay) * (bx - ax)) / den;
    if (0.0..=1.0).contains(&t) && (0.0..=1.0).contains(&s) {
        Some(p1 + (p2 - p1) * t)
    } else {
        None
    }
}

// --------------------------------------------------------------------------- surfaces

/// The control-point lines of a surface as curves: along u (one per v index) or along v.
pub fn surface_lines(s: &NurbsSurface, along_u: bool) -> Vec<NurbsCurve> {
    let (nu, nv) = (s.count_u, s.count_v);
    let mut out = Vec::new();
    if along_u {
        for j in 0..nv {
            let pts: Vec<Vec3> = (0..nu).map(|i| s.points[i * nv + j]).collect();
            let w = s.weights.as_ref().map(|w| (0..nu).map(|i| w[i * nv + j]).collect());
            out.push(NurbsCurve { degree: s.degree_u, knots: s.knots_u.clone(), points: pts, weights: w });
        }
    } else {
        for i in 0..nu {
            let pts: Vec<Vec3> = s.points[i * nv..(i + 1) * nv].to_vec();
            let w = s.weights.as_ref().map(|w| w[i * nv..(i + 1) * nv].to_vec());
            out.push(NurbsCurve { degree: s.degree_v, knots: s.knots_v.clone(), points: pts, weights: w });
        }
    }
    out
}

/// Rebuild a surface from lines that all have the same degree and knots.
pub fn surface_from_lines(lines: &[NurbsCurve], along_u: bool, other: &NurbsSurface) -> Result<NurbsSurface, Error> {
    let l0 = &lines[0];
    let n_line = l0.points.len();
    let n_lines = lines.len();
    let rational = lines.iter().any(|l| l.weights.is_some());
    let (nu, nv) = if along_u { (n_line, n_lines) } else { (n_lines, n_line) };
    let mut pts = vec![Vec3::ZERO; nu * nv];
    let mut w = vec![1.0; nu * nv];
    for (li, l) in lines.iter().enumerate() {
        for k in 0..n_line {
            let idx = if along_u { k * nv + li } else { li * nv + k };
            pts[idx] = l.points[k];
            w[idx] = l.weight(k);
        }
    }
    let (du, dv, ku, kv) = if along_u {
        (l0.degree, other.degree_v, l0.knots.clone(), other.knots_v.clone())
    } else {
        (other.degree_u, l0.degree, other.knots_u.clone(), l0.knots.clone())
    };
    NurbsSurface::new(du, dv, ku, kv, nu, nv, pts, if rational { Some(w) } else { None })
}

/// Split a surface at parameter t (normalized 0..1) along u or v: two surfaces, shape kept.
pub fn surface_split(s: &NurbsSurface, along_u: bool, t: f64) -> Result<(NurbsSurface, NurbsSurface), Error> {
    let lines: Vec<NurbsCurve> = surface_lines(s, along_u).iter().map(normalized).collect();
    let mut a = Vec::new();
    let mut b = Vec::new();
    for l in &lines {
        let (x, y) = curve_split(l, t)?;
        a.push(x);
        b.push(y);
    }
    Ok((surface_from_lines(&a, along_u, s)?, surface_from_lines(&b, along_u, s)?))
}

/// All Bezier patches of a surface (NURBS to Bezier).
pub fn surface_to_bezier(s: &NurbsSurface) -> Result<Vec<NurbsSurface>, Error> {
    let mut parts = vec![s.clone()];
    for along_u in [true, false] {
        let mut next = Vec::new();
        for p in parts {
            let lines: Vec<NurbsCurve> = surface_lines(&p, along_u).iter().map(normalized).collect();
            let deg = lines[0].degree;
            let mut cuts: Vec<f64> = lines[0].knots[deg + 1..lines[0].knots.len() - deg - 1].to_vec();
            cuts.dedup_by(|a, b| (*a - *b).abs() < 1e-14);
            let mut rest = p;
            let mut done = 0.0;
            for c in cuts {
                let local = (c - done) / (1.0 - done);
                let (x, y) = surface_split(&rest, along_u, local)?;
                next.push(x);
                rest = y;
                done = c;
            }
            next.push(rest);
        }
        parts = next;
    }
    Ok(parts)
}

/// Rebuild a surface with new degrees and spans (least squares on a dense grid).
pub fn surface_rebuild(s: &NurbsSurface, du: usize, dv: usize, su: usize, sv: usize) -> Result<NurbsSurface, Error> {
    let (u0, u1) = s.domain_u();
    let (v0, v1) = s.domain_v();
    let (m, n) = (12 * su + 2 * du + 8, 12 * sv + 2 * dv + 8);
    let mut grid = Vec::with_capacity(m * n);
    for i in 0..m {
        for j in 0..n {
            grid.push(s.point(u0 + (u1 - u0) * i as f64 / (m - 1) as f64, v0 + (v1 - v0) * j as f64 / (n - 1) as f64));
        }
    }
    fit_surface_params(&grid, m, n, du, dv, su, sv)
}

/// Like fit_surface, with evenly spaced parameters (keeps the original parametrization).
pub fn fit_surface_params(grid: &[Vec3], rows: usize, cols: usize, du: usize, dv: usize, su: usize, sv: usize) -> Result<NurbsSurface, Error> {
    let tv: Vec<f64> = (0..cols).map(|j| j as f64 / (cols - 1) as f64).collect();
    let tu: Vec<f64> = (0..rows).map(|i| i as f64 / (rows - 1) as f64).collect();
    fit_surface_knots(grid, rows, cols, du, dv, uniform_knots(du, su), uniform_knots(dv, sv), &tu, &tv)
}

fn span_count(knots: &[f64], p: usize) -> usize {
    let mut k: Vec<f64> = knots[p..knots.len() - p].to_vec();
    k.dedup_by(|a, b| (*a - *b).abs() < 1e-14);
    k.len().saturating_sub(1).max(1)
}

/// Offset surface at `distance` along the normals (refitted with twice the spans).
pub fn surface_offset(s: &NurbsSurface, distance: f64) -> Result<NurbsSurface, Error> {
    let su = (span_count(&s.knots_u, s.degree_u) * 2).max(2);
    let sv = (span_count(&s.knots_v, s.degree_v) * 2).max(2);
    surface_offset_spans(s, distance, su, sv)
}

/// Offset surface within `tol` of the exact offset (checked between the fitted points): fitted on the basis' own
/// knots (scaled to 0..1, degree at least 3), each span split in 1, 2, 4 ... until it fits or a direction has 96
/// spans. Where simple knots do not reach the tolerance, the basis' own knots also keep the basis' continuity less one
/// (an offset is one order less smooth than its basis: circles made of rational pieces and surfaces with double knots
/// are only once differentiable there, and no smooth fit follows them). Returns the surface (on 0..1 x 0..1, the
/// basis' parameters scaled) and the largest deviation found.
pub fn surface_offset_tol(s: &NurbsSurface, distance: f64, tol: f64) -> Result<(NurbsSurface, f64), Error> {
    let (u0, u1) = s.domain_u();
    let (v0, v1) = s.domain_v();
    let breaks = |k: &[f64], p: usize, a: f64, b: f64| -> Vec<f64> {
        let mut v: Vec<f64> = k[p..k.len() - p].iter().map(|x| ((x - a) / (b - a)).clamp(0.0, 1.0)).collect();
        v.dedup_by(|x, y| (*x - *y).abs() < 1e-12);
        if v.len() < 2 {
            v = vec![0.0, 1.0];
        }
        v
    };
    let (bu, bv) = (breaks(&s.knots_u, s.degree_u, u0, u1), breaks(&s.knots_v, s.degree_v, v0, v1));
    let (du, dv) = (s.degree_u.max(3), s.degree_v.max(3));
    let split = |b: &[f64], k: usize| -> Vec<f64> {
        let mut out = vec![b[0]];
        for w in b.windows(2) {
            for j in 1..=k {
                out.push(w[0] + (w[1] - w[0]) * j as f64 / k as f64);
            }
        }
        out
    };
    // multiplicities that keep the basis' continuity less one, per inner break
    let mults = |k: &[f64], p: usize, d: usize, a: f64, b: f64, br: &[f64]| -> Vec<usize> {
        br.iter()
            .map(|&x| {
                let m = k[p + 1..k.len() - p - 1].iter().filter(|&&t| ((t - a) / (b - a) - x).abs() < 1e-12).count();
                if m == 0 { 1 } else { (d + m + 1).saturating_sub(p).clamp(1, d) }
            })
            .collect()
    };
    let (mu, mv) = (mults(&s.knots_u, s.degree_u, du, u0, u1, &bu), mults(&s.knots_v, s.degree_v, dv, v0, v1, &bv));
    // knots on the split breaks; every `every`-th one is a break of the basis, with its multiplicity
    let knots_of = |br: &[f64], p: usize, every: usize, m: Option<&[usize]>| -> Vec<f64> {
        let mut k = vec![0.0; p + 1];
        for (i, &x) in br.iter().enumerate().take(br.len() - 1).skip(1) {
            let n = m.filter(|_| i % every == 0).map_or(1, |m| m[i / every]);
            k.extend(std::iter::repeat(x).take(n));
        }
        k.extend(vec![1.0; p + 1]);
        k
    };
    // samples: degree + 2 (at least 4) in each span plus the ends; checks: the middles between them
    let samples = |br: &[f64], per: usize| -> Vec<f64> {
        let mut t = vec![br[0]];
        for w in br.windows(2) {
            for j in 1..=per {
                t.push(w[0] + (w[1] - w[0]) * j as f64 / per as f64);
            }
        }
        t
    };
    let exact = |a: f64, b: f64| -> Option<Vec3> {
        let (p, n) = s.point_normal(u0 + (u1 - u0) * a, v0 + (v1 - v0) * b);     // (also at a pole)
        (n.norm2() > 0.5).then(|| p + n * distance)
    };
    let mut k = 1usize;
    loop {
        let (ru, rv) = (split(&bu, k), split(&bv, k));
        let (tu, tv) = (samples(&ru, (du + 2).max(4)), samples(&rv, (dv + 2).max(4)));
        if tu.len() * tv.len() > 250_000 {
            // too many spans (or too high a degree) for a fit on its knots: 32 uniform spans each way
            let f = surface_offset_spans_n(s, distance, 32, 32, 4)?;
            let mut dev = 0.0f64;
            for i in 0..64 {
                for j in 0..64 {
                    let (a, b) = ((i as f64 + 0.5) / 64.0, (j as f64 + 0.5) / 64.0);
                    if let Some(q) = exact(a, b) {
                        dev = dev.max(f.point(a, b).distance(q));
                    }
                }
            }
            return Ok((f, dev));
        }
        let mut grid = Vec::with_capacity(tu.len() * tv.len());
        for &a in &tu {
            for &b in &tv {
                // a degenerate point (no normal): its neighbour's offset direction is not known; keep the point
                grid.push(exact(a, b).unwrap_or_else(|| s.point(u0 + (u1 - u0) * a, v0 + (v1 - v0) * b)));
            }
        }
        let fit = |m: Option<(&[usize], &[usize])>| -> Result<(NurbsSurface, f64), Error> {
            let (ku, kv) = (knots_of(&ru, du, k, m.map(|m| m.0)), knots_of(&rv, dv, k, m.map(|m| m.1)));
            let f = fit_surface_knots(&grid, tu.len(), tv.len(), du, dv, ku, kv, &tu, &tv)?;
            let mut dev = 0.0f64;
            for w in tu.windows(2) {
                for z in tv.windows(2) {
                    let (a, b) = ((w[0] + w[1]) / 2.0, (z[0] + z[1]) / 2.0);
                    if let Some(q) = exact(a, b) {
                        dev = dev.max(f.point(a, b).distance(q));
                    }
                }
            }
            Ok((f, dev))
        };
        let (mut f, mut dev) = fit(None)?;
        if !(dev <= tol) && (mu.iter().chain(&mv).any(|&m| m > 1)) {
            if let Ok((f2, d2)) = fit(Some((&mu, &mv))) {
                if d2 < dev || !dev.is_finite() {
                    (f, dev) = (f2, d2);
                }
            }
        }
        let next = k * 2;
        if !dev.is_finite() || dev <= tol || (bu.len() - 1) * next > 96 || (bv.len() - 1) * next > 96 {
            return Ok((f, dev));
        }
        k = next;
    }
}

/// A surface through a grid of points (row-major, `rows` along u) at parameters tu x tv, on the given knots.
#[allow(clippy::too_many_arguments)]
pub fn fit_surface_knots(grid: &[Vec3], rows: usize, cols: usize, du: usize, dv: usize, ku: Vec<f64>, kv: Vec<f64>, tu: &[f64], tv: &[f64]) -> Result<NurbsSurface, Error> {
    let mid = fit_lines_knots(&grid.chunks(cols).take(rows).collect::<Vec<_>>(), dv, &kv, tv)?;
    let nv = mid[0].len();
    let across: Vec<Vec<Vec3>> = (0..nv).map(|k| mid.iter().map(|row| row[k]).collect()).collect();
    let out = fit_lines_knots(&across, du, &ku, tu)?;
    let nu = out[0].len();
    let mut pts = Vec::with_capacity(nu * nv);
    for i in 0..nu {
        for k in 0..nv {
            pts.push(out[k][i]);
        }
    }
    NurbsSurface::new(du, dv, ku, kv, nu, nv, pts, None)
}

fn surface_offset_spans(s: &NurbsSurface, distance: f64, su: usize, sv: usize) -> Result<NurbsSurface, Error> {
    surface_offset_spans_n(s, distance, su, sv, 10)
}

/// The offset fitted to `per` + 8 / span samples each way.
fn surface_offset_spans_n(s: &NurbsSurface, distance: f64, su: usize, sv: usize, per: usize) -> Result<NurbsSurface, Error> {
    let du = s.degree_u.max(3);
    let dv = s.degree_v.max(3);
    let (u0, u1) = s.domain_u();
    let (v0, v1) = s.domain_v();
    let (m, n) = (per * su + 8, per * sv + 8);
    let mut grid = Vec::with_capacity(m * n);
    for i in 0..m {
        for j in 0..n {
            let (u, v) = (u0 + (u1 - u0) * i as f64 / (m - 1) as f64, v0 + (v1 - v0) * j as f64 / (n - 1) as f64);
            let (p, nn) = s.point_normal(u, v);
            grid.push(p + nn * distance);
        }
    }
    fit_surface_params(&grid, m, n, du, dv, su, sv)
}

/// The mean of length / speed over an edge's two corners, from the speeds across the edge on all CV lines. A corner on a side closed to a point (a
/// dome's tip) has no speed but rounding: only the other corner counts there, between two such corners the fastest line (until 2026-12-26 the
/// extension ran off to 1e38 there).
fn corner_step(length: f64, speeds: &[f64]) -> f64 {
    let (a, b) = (speeds[0], speeds[speeds.len() - 1]);
    let most = speeds.iter().fold(0.0f64, |m, &x| m.max(x));
    let still = |x: f64| x <= 1e-9 * most;
    match (still(a), still(b)) {
        (false, false) => 0.5 * (length / a + length / b),
        (true, false) => length / b,
        (false, true) => length / a,
        (true, true) => length / most,
    }
}

/// Extend a surface across one of its edges ("U0", "U1", "V0", "V1") by `length`,
/// continuing every control-point line's last span (curvature continuous).
pub fn surface_extend(s: &NurbsSurface, edge: &str, length: f64) -> Result<NurbsSurface, Error> {
    let (along_u, at_end) = side_of(edge)?;
    // the same parameter step for every line, as Alias 2027 (alias_check/EXTEND_2027.md): the mean over the
    // edge's two corners of length / speed across the edge there
    let lines: Vec<NurbsCurve> = surface_lines(s, along_u).iter().map(normalized).collect();
    extend_lines(s, &lines, along_u, at_end, corner_step(length, &edge_speeds(&lines, at_end)))
}

/// Whether the edge "U0", "U1", "V0" or "V1" is an end of u, and whether it is the far one.
fn side_of(edge: &str) -> Result<(bool, bool), Error> {
    match edge {
        "U0" => Ok((true, false)),
        "U1" => Ok((true, true)),
        "V0" => Ok((false, false)),
        "V1" => Ok((false, true)),
        _ => Err(Error::Invalid("edge must be U0, U1, V0 or V1".into())),
    }
}

/// The speeds of the CV lines (normalized) across the edge they end at.
fn edge_speeds(lines: &[NurbsCurve], at_end: bool) -> Vec<f64> {
    lines.iter().map(|l| l.derivatives(if at_end { 1.0 } else { 0.0 }, 1)[1].norm().max(1e-300)).collect()
}

/// `s` with its CV lines (normalized) carried on by the parameter step `dt`.
fn extend_lines(s: &NurbsSurface, lines: &[NurbsCurve], along_u: bool, at_end: bool, dt: f64) -> Result<NurbsSurface, Error> {
    let mut out = Vec::new();
    for l in lines {
        let e = extend_by_param(&normalized(&if at_end { l.clone() } else { l.reversed() }), dt)?;
        out.push(if at_end { e } else { normalized(&e.reversed()) });
    }
    surface_from_lines(&out, along_u, s)
}

/// [`surface_extend`] for a surface that a ball is to roll on past its edge, not further than makes sense there: on a patch that runs to a point (or
/// nearly to one) the mean of the two corners is up to 20 times `length` at the wide end, and the surface lay over itself; and where the
/// lines across run together, they stop before they meet: behind that the surface shows its other side (fillets up to 90 degrees off, 2026-12-26).
/// What is regular that far comes out as from `surface_extend`.
/// Beyond the length `plain` it also stops where its normal has turned by a right angle: from there on a dome's rim curls under itself.
/// `both`: the edge across is still to be carried on (the lines across may turn once round together, else the surface lies over itself behind the tip).
pub(crate) fn surface_extend_regular(s: &NurbsSurface, edge: &str, length: f64, both: bool, plain: f64) -> Result<NurbsSurface, Error> {
    /// How many times `length` the widest place may be carried on by.
    const WIDEST: f64 = 4.0;
    let (along_u, at_end) = side_of(edge)?;
    let lines: Vec<NurbsCurve> = surface_lines(s, along_u).iter().map(normalized).collect();
    let speeds = edge_speeds(&lines, at_end);
    let most = speeds.iter().fold(0.0f64, |m, &x| m.max(x));
    let mut dt = corner_step(length, &speeds).min(WIDEST * length / most);
    let free = (FULL_TURN - turned(s, along_u, (0.0, 1.0), 0.0, f64::MAX).0).max(0.0) * if both { 0.5 } else { 1.0 };
    let sure = dt * (plain / length).min(1.0);
    for _ in 0..12 {
        let e = extend_lines(s, &lines, along_u, at_end, dt)?;
        let old = 1.0 / (1.0 + dt);
        let range = if at_end { (old, 1.0) } else { (1.0 - old, 0.0) };
        let bent = if dt > sure { bent_share(&e, along_u, range) } else { 1.0 };
        if bent < 1.0 {
            dt = sure.max(0.95 * bent * dt);
            continue;
        }
        let share = regular_share(&e, along_u, at_end, dt).min(turned(&e, along_u, range, dt, free).1);
        if share >= 1.0 {
            return Ok(e);
        }
        dt *= 0.9 * share.max(0.05);
    }
    Ok(s.clone()) // (folded right at its edge)
}

/// [`surface_extend_regular`] at one edge, taken in the order U0, U1, V0, V1; a side closed to a point stays as it is (there is nothing across it).
pub fn surface_carry_on(s: &NurbsSurface, edge: &str, length: f64) -> Result<NurbsSurface, Error> {
    let (along_u, at_end) = side_of(edge)?;
    if crate::iges_read::pole_side(s, along_u, !at_end) {
        return Ok(s.clone());
    }
    surface_extend_regular(s, edge, length, !at_end, length)
}

/// Degrees the lines across may turn round on a surface carried on at both sides.
const FULL_TURN: f64 = 345.0;

/// How far the lines across (along v for `along_u`) turn within the surface on the way from `range.0` to `range.1` (shares of the domain), in degrees,
/// the largest of the places along them; and the share of the way (0 .. 1) after which one of them has turned by `most`. A fan of lines
/// from a tip turns by its opening angle, the straight lines of a pipe not at all.
fn turned(s: &NurbsSurface, along_u: bool, range: (f64, f64), dt: f64, most: f64) -> (f64, f64) {
    let steps = (24.0 * dt.clamp(1.0, 8.0)) as usize;
    let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
    let mut out: (f64, f64) = (0.0, 1.0);
    for y in [0.0, 0.05, 0.3, 0.7, 0.95, 1.0] {
        let frame = |m: usize| -> Option<(Vec3, Vec3)> {
            let x = range.0 + (range.1 - range.0) * m as f64 / steps as f64;
            let (a, b) = if along_u { (x, y) } else { (y, x) };
            let (u, v) = (u0 + (u1 - u0) * a, v0 + (v1 - v0) * b);
            let d = s.derivatives(u, v, 1);
            Some(((if along_u { d[0][1] } else { d[1][0] }).normalized(1e-300)?, s.point_normal(u, v).1))
        };
        let mut sum: f64 = 0.0;
        let mut last = frame(0);
        for m in 1..=steps {
            let next = frame(m);
            if let (Some((t, _)), Some((q, n))) = (last, next) {
                if let Some(t) = (t - n * t.dot(n)).normalized(1e-9) {
                    sum += t.angle_deg(q);
                }
            }
            if sum > most {
                out.1 = out.1.min((m - 1) as f64 / steps as f64);
                break;
            }
            last = next;
        }
        out.0 = out.0.max(sum);
    }
    out
}

/// The share of the way from `range.0` to `range.1` (as for [`turned`]) on which the normal stays within a right angle of the one at its start.
fn bent_share(s: &NurbsSurface, along_u: bool, range: (f64, f64)) -> f64 {
    const STEPS: usize = 32;
    let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
    let normal = |x: f64, y: f64| {
        let (a, b) = if along_u { (x, y) } else { (y, x) };
        s.point_normal(u0 + (u1 - u0) * a, v0 + (v1 - v0) * b).1
    };
    let mut good = STEPS;
    for y in [0.02, 0.25, 0.5, 0.75, 0.98] {
        let first = normal(range.0, y);
        if let Some(m) = (1..=good).find(|&m| normal(range.0 + (range.1 - range.0) * m as f64 / STEPS as f64, y).dot(first) < 0.0) {
            good = m - 1;
        }
    }
    good as f64 / STEPS as f64
}

/// The share of the part added to `e` (from a surface with the parameter length 1 made longer by `dt`) that does not fold: across every place of the
/// old edge the surface's normal turns steadily, and its area does not shrink to nothing.
fn regular_share(e: &NurbsSurface, along_u: bool, at_end: bool, dt: f64) -> f64 {
    const STEPS: usize = 16;
    let ((u0, u1), (v0, v1)) = (e.domain_u(), e.domain_v());
    let area = |x: f64, y: f64| {
        let x = if at_end { x } else { 1.0 - x };
        let (a, b) = if along_u { (x, y) } else { (y, x) };
        let d = e.derivatives(u0 + (u1 - u0) * a, v0 + (v1 - v0) * b, 1);
        d[1][0].cross(d[0][1])
    };
    let places = [0.0, 0.02, 0.1, 0.25, 0.4, 0.5, 0.6, 0.75, 0.9, 0.98, 1.0];
    let first: Vec<Vec3> = places.iter().map(|&y| area(1.0 / (1.0 + dt), y)).collect();
    let most = first.iter().map(|n| n.norm()).fold(0.0, f64::max);
    let mut good = STEPS;
    for (&y, &n0) in places.iter().zip(&first) {
        if n0.norm() <= 1e-6 * most {
            continue;                            // (the corner at a tip)
        }
        let mut last = n0;
        for m in 1..=good {
            let n = area((1.0 + dt * m as f64 / STEPS as f64) / (1.0 + dt), y);
            if n.dot(last) <= 0.0 || n.norm() < 0.05 * n0.norm() {
                good = m - 1;
                break;
            }
            last = n;
        }
    }
    good as f64 / STEPS as f64
}

/// Join two surfaces that share an edge into one (C0 across the joint).
pub fn surface_join(a: &NurbsSurface, b: &NurbsSurface) -> Result<(NurbsSurface, f64), Error> {
    use crate::surface::Edge;
    let edges = [Edge::U0, Edge::U1, Edge::V0, Edge::V1];
    let mut best = (f64::MAX, Edge::U0, Edge::U0);
    // two sides closed to a point (the tips of two parts of a dome) are joined only when no other two edges run along each other: they lie on one
    // point there, and a pair of real edges beside them lost to that
    let size = cv_size(a).max(cv_size(b));
    let point = |c: &NurbsCurve| c.points.iter().all(|q| q.distance(c.points[0]) <= 1e-9 * size);
    let mut tips: Option<(f64, Edge, Edge)> = None;
    for &ea in &edges {
        let ca = a.edge_curve(ea);
        let (x0, x1) = (ca.point(ca.domain().0), ca.point(ca.domain().1));
        for &eb in &edges {
            let cb = b.edge_curve(eb);
            let (y0, y1) = (cb.point(cb.domain().0), cb.point(cb.domain().1));
            let d = (x0.distance(y0) + x1.distance(y1)).min(x0.distance(y1) + x1.distance(y0));
            if point(&ca) && point(&cb) {
                if tips.is_none_or(|t| d < t.0) {
                    tips = Some((d, ea, eb));
                }
            } else if d < best.0 {
                best = (d, ea, eb);
            }
        }
    }
    if let Some(t) = tips.filter(|t| t.0 < best.0) {
        let c = a.edge_curve(best.1);
        if best.0 > 0.1 * c.point(c.domain().0).distance(c.point(c.domain().1)) {
            best = t;
        }
    }
    let (_, ea, eb) = best;
    let a2 = a.with_edge_at_v1(ea);
    let mut b2 = b.with_edge_at_v0(eb);
    // same running direction in u
    let (pa, pb) = (a2.point(a2.domain_u().0, a2.domain_v().1), b2.point(b2.domain_u().0, b2.domain_v().0));
    let (pa1, pb1) = (a2.point(a2.domain_u().1, a2.domain_v().1), b2.point(b2.domain_u().1, b2.domain_v().0));
    if pa.distance(pb) + pa1.distance(pb1) > pa.distance(pb1) + pa1.distance(pb) {
        b2 = b2.reversed_u();
    }
    // compatible in u: lines along u of each made compatible with the other's first line
    let la: Vec<NurbsCurve> = surface_lines(&a2, true);
    let lb: Vec<NurbsCurve> = surface_lines(&b2, true);
    let ra = la[0].clone();
    let rb = lb[0].clone();
    let la2: Vec<NurbsCurve> = la.iter().map(|l| crate::surfaces::make_compatible(&[l.clone(), rb.clone()], 1).map(|v| v[0].clone())).collect::<Result<_, _>>()?;
    let lb2: Vec<NurbsCurve> = lb.iter().map(|l| crate::surfaces::make_compatible(&[l.clone(), ra.clone()], 1).map(|v| v[0].clone())).collect::<Result<_, _>>()?;
    let a3 = surface_from_lines(&la2, true, &a2)?;
    let b3 = surface_from_lines(&lb2, true, &b2)?;
    // join every line along v
    let va = surface_lines(&a3, false);
    let vb = surface_lines(&b3, false);
    let mut joined = Vec::new();
    let mut gap: f64 = 0.0;
    for (x, y) in va.iter().zip(&vb) {
        let x0 = normalized(x);
        let y0 = normalized(y);
        // fixed orientation: x end meets y start
        let g = x0.point(1.0).distance(y0.point(0.0));
        gap = gap.max(g);
        joined.push(join_fixed(&x0, &y0)?);
    }
    let k0 = joined[0].knots.clone();
    for j in joined.iter_mut() {
        j.knots = k0.clone();
    }
    Ok((surface_from_lines(&joined, false, &a3)?, gap))
}

fn join_fixed(a: &NurbsCurve, b: &NurbsCurve) -> Result<NurbsCurve, Error> {
    let p = a.degree.max(b.degree);
    let a = if a.degree < p { normalized(&curve_with_degree(a, p)?.0) } else { a.clone() };
    let b = if b.degree < p { normalized(&curve_with_degree(b, p)?.0) } else { b.clone() };
    let na = a.points.len();
    let mut knots: Vec<f64> = a.knots[..na].to_vec();
    knots.extend(std::iter::repeat(1.0).take(p));
    knots.extend(b.knots[p + 1..].iter().map(|k| k + 1.0));
    let mut pts = a.points.clone();
    pts[na - 1] = (pts[na - 1] + b.points[0]) * 0.5;
    pts.extend(b.points[1..].iter().copied());
    let weights = match (a.weights.as_ref(), b.weights.as_ref()) {
        (None, None) => None,
        _ => {
            let f = a.weight(na - 1) / b.weight(0);
            let mut w: Vec<f64> = (0..na).map(|i| a.weight(i)).collect();
            w.extend((1..b.points.len()).map(|i| b.weight(i) * f));
            Some(w)
        }
    };
    NurbsCurve::new(p, knots.iter().map(|k| k / 2.0).collect(), pts, weights)
}

/// Raise a surface's degree so both directions are at least `min` (exact).
pub fn surface_min_degree(s: &NurbsSurface, min: usize) -> Result<NurbsSurface, Error> {
    let mut s = s.clone();
    if s.degree_u < min {
        s = surface_with_degree(&s, true, min)?.0;
    }
    if s.degree_v < min {
        s = surface_with_degree(&s, false, min)?.0;
    }
    Ok(s)
}

// --------------------------------------------------------------------------- projection and intersection

/// Point on the surface hit by the line p + t*dir: (u, v, point), or None. With a guess the hit found from it; without one
/// the hit nearest to p.
pub fn ray_surface(s: &NurbsSurface, p: Vec3, dir: Vec3, guess: Option<(f64, f64)>) -> Option<(f64, f64, Vec3)> {
    let d = dir.normalized(1e-300)?;
    ray_one(s, p, d, guess, closed_directions(s), cv_size(s))
}

/// [`ray_surface`] of many points along one direction (`guesses[i]` for point i, none past its end): the same results,
/// the surface's closed directions and size found once and the points shared out among the cores.
pub fn ray_surface_many(s: &NurbsSurface, pts: &[Vec3], dir: Vec3, guesses: Option<&[(f64, f64)]>) -> Vec<Option<(f64, f64, Vec3)>> {
    ray_surface_each(s, pts, &[dir], guesses)
}

/// [`ray_surface_many`] with a direction for each point (`dirs[i]`, the last one past its end).
pub fn ray_surface_each(s: &NurbsSurface, pts: &[Vec3], dirs: &[Vec3], guesses: Option<&[(f64, f64)]>) -> Vec<Option<(f64, f64, Vec3)>> {
    let (closed, size) = (closed_directions(s), cv_size(s));
    let idx: Vec<usize> = (0..pts.len()).collect();
    // (starting a thread costs about as much as 10 rays: only for large batches)
    crate::par::map_if(pts.len() >= 1024, &idx, 64, |&i| {
        let d = dirs.get(i).or(dirs.last()).and_then(|d| d.normalized(1e-300))?;
        ray_one(s, pts[i], d, guesses.and_then(|g| g.get(i).copied()), closed, size)
    })
}

pub(crate) fn ray_one(s: &NurbsSurface, p: Vec3, d: Vec3, guess: Option<(f64, f64)>, closed: (bool, bool), size: f64) -> Option<(f64, f64, Vec3)> {
    match guess {
        Some(g) => ray_from_sized(s, p, d, g, closed, size),
        None => ray_hits_sized(s, p, d, closed, size).into_iter().min_by(|x, y| x.2.distance(p).total_cmp(&y.2.distance(p))),
    }
}

/// The largest distance of a CV from the first one (the scale of [`ray_from`]'s miss test).
pub(crate) fn cv_size(s: &NurbsSurface) -> f64 {
    s.points.iter().fold(0.0f64, |m, x| m.max(x.distance(s.points[0])))
}

/// The hits of the line p + t*d with the surface, each found from a place of a 20 x 20 grid that lies closer to the line
/// than its neighbours (both walls of a pipe).
fn ray_hits(s: &NurbsSurface, p: Vec3, d: Vec3, closed: (bool, bool)) -> Vec<(f64, f64, Vec3)> {
    ray_hits_sized(s, p, d, closed, cv_size(s))
}

fn ray_hits_sized(s: &NurbsSurface, p: Vec3, d: Vec3, closed: (bool, bool), size: f64) -> Vec<(f64, f64, Vec3)> {
    const N: usize = 20;
    let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
    let at = |i: usize, j: usize| (u0 + (u1 - u0) * i as f64 / N as f64, v0 + (v1 - v0) * j as f64 / N as f64);
    let mut off = vec![0.0; (N + 1) * (N + 1)];
    for i in 0..=N {
        for j in 0..=N {
            let (u, v) = at(i, j);
            let q = s.point(u, v) - p;
            off[i * (N + 1) + j] = (q - d * q.dot(d)).norm();
        }
    }
    let tips = [pole_side(s, true, true), pole_side(s, true, false), pole_side(s, false, true), pole_side(s, false, false)];
    for k in 1..=N {                // (rounding must not make one of its other places the nearest)
        for (tip, at, one) in [(tips[0], k, 0), (tips[1], N * (N + 1) + k, N * (N + 1)), (tips[2], k * (N + 1), 0), (tips[3], k * (N + 1) + N, N)] {
            if tip {
                off[at] = off[one];
            }
        }
    }
    let mut starts = Vec::new();
    for i in 0..=N {
        for j in 0..=N {
            let o = off[i * (N + 1) + j];
            let mut least = true;
            for a in i.saturating_sub(1)..=(i + 1).min(N) {
                for b in j.saturating_sub(1)..=(j + 1).min(N) {
                    least &= off[a * (N + 1) + b] >= o;
                }
            }
            // (a side closed to a point is one place, not N + 1: they would leave no room for the others)
            let again = (j > 0 && (i == 0 && tips[0] || i == N && tips[1])) || (i > 0 && (j == 0 && tips[2] || j == N && tips[3]));
            if least && !again {
                starts.push((o, at(i, j)));
            }
        }
    }
    starts.sort_by(|x, y| x.0.total_cmp(&y.0));
    let mut out: Vec<(f64, f64, Vec3)> = Vec::new();
    for &(_, g) in starts.iter().take(12) {
        if let Some(h) = ray_from_sized(s, p, d, g, closed, size) {
            if !out.iter().any(|x| x.2.distance(h.2) <= 1e-7 * (1.0 + h.2.distance(p))) {
                out.push(h);
            }
        }
    }
    out
}

/// The hit of the line p + t*d (d a unit vector) found from the parameters `guess`; a closed direction runs on over its seam.
fn ray_from(s: &NurbsSurface, p: Vec3, d: Vec3, guess: (f64, f64), closed: (bool, bool)) -> Option<(f64, f64, Vec3)> {
    ray_from_sized(s, p, d, guess, closed, cv_size(s))
}

///
/// At a side closed to a point (a dome's tip) the surface has no direction along that side and the steps end there: they go on from the places
/// beside it, and the hit nearest to the guess counts (until 2026-12-26 a curve projected from a tip began 5 mm further on).
fn ray_from_sized(s: &NurbsSurface, p: Vec3, d: Vec3, guess: (f64, f64), closed: (bool, bool), size: f64) -> Option<(f64, f64, Vec3)> {
    let (hit, end) = ray_steps(s, p, d, guess, closed, size);
    let mut beside = beside_pole(s, end);
    if hit.is_some_and(|h| beside.is_empty() || { let o = h.2 - p; (o - d * o.dot(d)).norm() <= 1e-9 * size }) {
        return hit;
    }
    if beside.is_empty() {
        beside = beside_pole(s, guess);
    }
    if beside.is_empty() {
        return None;
    }
    let from = s.point(guess.0, guess.1);
    let better = beside.into_iter()
        .filter_map(|b| ray_steps(s, p, d, b, closed, size).0)
        .min_by(|x, y| x.2.distance(from).total_cmp(&y.2.distance(from)));
    better.or(hit)
}

/// The steps of [`ray_from`] from one place: the hit, and where they ended.
fn ray_steps(s: &NurbsSurface, p: Vec3, d: Vec3, guess: (f64, f64), closed: (bool, bool), size: f64) -> (Option<(f64, f64, Vec3)>, (f64, f64)) {
    let (u0, u1) = s.domain_u();
    let (v0, v1) = s.domain_v();
    let (mut u, mut v) = guess;
    let keep = |x: f64, lo: f64, hi: f64, round: bool| {
        if round && (x < lo || x > hi) && x.is_finite() { lo + (x - lo).rem_euclid(hi - lo) } else { x.clamp(lo, hi) }
    };
    let small = s.degree_u <= SMALL_DEGREE && s.degree_v <= SMALL_DEGREE;
    let first = |u: f64, v: f64| {
        if small {
            let d = s.derivs2(u, v, 1); // (without allocating)
            return (d[0][0], d[1][0], d[0][1]);
        }
        let d = s.derivatives(u, v, 1);
        (d[0][0], d[1][0], d[0][1])
    };
    const STEPS: usize = 40;
    let mut been = [(f64::NAN, f64::NAN); 8]; // the places before this one, the latest first
    for n in 1..=STEPS {
        let (at, along_u, along_v) = first(u, v);
        let q = at - p;
        // residual: component of q perpendicular to d
        let r = q - d * q.dot(d);
        let su = along_u - d * along_u.dot(d);
        let sv = along_v - d * along_v.dot(d);
        let a = su.dot(su);
        let b = su.dot(sv);
        let c = sv.dot(sv);
        let f = r.dot(su);
        let g = r.dot(sv);
        let det = a * c - b * b;
        if det.abs() < 1e-300 {
            break;
        }
        let du = (c * f - b * g) / det;
        let dv = (a * g - b * f) / det;
        been.rotate_right(1);
        been[0] = (u, v);
        u = keep(u - du, u0, u1, closed.0);
        v = keep(v - dv, v0, v1, closed.1);
        if du.abs() + dv.abs() < 1e-14 {
            break;
        }
        // rounding keeps the last steps above that limit on a large surface: once a place comes back the steps go round in
        // these few until the last one, so where that ends is known
        if let Some(k) = been.iter().position(|&b| b == (u, v)) {
            let left = (STEPS - n) % (k + 1);
            if left > 0 {
                (u, v) = been[k - left];
            }
            break;
        }
    }
    let q = s.point(u, v);
    let off = q - p;
    let miss = (off - d * off.dot(d)).norm();
    (if miss <= 1e-6 * size.max(1.0) { Some((u, v, q)) } else { None }, (u, v))
}

/// Project a curve onto a surface, along `dir` or along the surface normal (dir None).
/// Returns the (u, v) polyline and the 3D points of the curve on surface.
pub fn project_curve(c: &NurbsCurve, s: &NurbsSurface, dir: Option<Vec3>, samples: usize) -> (Vec<(f64, f64)>, Vec<Vec3>) {
    if dir.is_some() {
        let mut uv = Vec::new();
        let mut pts = Vec::new();
        for h in project_samples(c, s, dir, samples).into_iter().filter_map(|x| x.2) {
            uv.push((h.0, h.1));
            pts.push(h.2);
        }
        return (uv, pts);
    }
    let (a, b) = c.domain();
    let closed = closed_directions(s);
    let mut uv = Vec::new();
    let mut pts = Vec::new();
    let mut guess = None;
    for k in 0..samples {
        let p = c.point(a + (b - a) * k as f64 / (samples - 1) as f64);
        let (u, v) = project_wrap(s, p, guess, closed);
        guess = Some((u, v));
        uv.push((u, v));
        pts.push(s.point(u, v));
    }
    (uv, pts)
}

type Hit = (f64, f64, Vec3);

/// The projection of one point of a curve (along the unit vector `d`, or along the surface's normal), None where it misses
/// the surface: the hit nearest to the curve's last one `prev`, on the same wall of a pipe.
fn project_point(s: &NurbsSurface, p: Vec3, d: Option<Vec3>, prev: Option<(Hit, Vec3)>, closed: (bool, bool), size: f64) -> Option<Hit> {
    let Some(d) = d else {
        let (u, v) = project_wrap(s, p, prev.map(|(h, _)| (h.0, h.1)), closed);
        let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
        let dd = s.derivatives(u, v, 1);
        let off = p - dd[0][0];
        let past = |along: Vec3, t: f64, lo: f64, hi: f64| {
            let x = along.normalized(1e-300).map_or(0.0, |n| n.dot(off));
            (t <= lo && x < -1e-7 * size) || (t >= hi && x > 1e-7 * size)
        };
        // (at a dome's tip the direction along the closed side is only rounding: nothing lies beyond that one)
        let tip_u = (u <= u0 || u >= u1) && pole_side(s, true, u <= u0);
        let tip_v = (v <= v0 || v >= v1) && pole_side(s, false, v <= v0);
        if (!closed.0 && !tip_v && past(dd[1][0], u, u0, u1)) || (!closed.1 && !tip_u && past(dd[0][1], v, v0, v1)) {
            return None;            // beyond the edge: no normal of the surface reaches the point
        }
        return Some((u, v, dd[0][0]));
    };
    match prev {
        Some((h, p0)) => {
            let hit = ray_from(s, p, d, (h.0, h.1), closed);
            if let Some(x) = hit {
                if x.2.distance(h.2) <= 2.0 * p.distance(p0) {
                    return hit;
                }
            }
            hit.into_iter().chain(ray_hits(s, p, d, closed)).min_by(|x, y| x.2.distance(h.2).total_cmp(&y.2.distance(h.2)))
        }
        None => ray_hits(s, p, d, closed).into_iter().min_by(|x, y| x.2.distance(p).total_cmp(&y.2.distance(p))),
    }
}

/// Even samples of a curve and their projections: (parameter, point, hit).
fn project_samples(c: &NurbsCurve, s: &NurbsSurface, dir: Option<Vec3>, samples: usize) -> Vec<(f64, Vec3, Option<Hit>)> {
    let (a, b) = c.domain();
    let closed = closed_directions(s);
    let size = s.points.iter().fold(0.0f64, |m, x| m.max(x.distance(s.points[0])));
    let d = match dir {
        Some(d) => match d.normalized(1e-300) { Some(d) => Some(d), None => return Vec::new() },
        None => None,
    };
    let mut prev: Option<(Hit, Vec3)> = None;
    let mut out = Vec::with_capacity(samples);
    for k in 0..samples {
        let t = a + (b - a) * k as f64 / (samples - 1) as f64;
        let p = c.point(t);
        let h = project_point(s, p, d, prev, closed, size);
        prev = h.map(|h| (h, p));
        out.push((t, p, h));
    }
    out
}

/// [`project_curve`] as connected pieces: split where the curve leaves the surface (the pieces run to the exact place) and
/// where the projection jumps from one part of the surface to another. A piece can still cross the seam of a closed surface.
pub fn project_curve_pieces(c: &NurbsCurve, s: &NurbsSurface, dir: Option<Vec3>, samples: usize) -> Vec<(Vec<(f64, f64)>, Vec<Vec3>)> {
    let closed = closed_directions(s);
    let size = s.points.iter().fold(0.0f64, |m, x| m.max(x.distance(s.points[0])));
    let d = dir.and_then(|d| d.normalized(1e-300));
    let smp = project_samples(c, s, dir, samples);
    let mut steps: Vec<f64> = smp.windows(2).filter_map(|w| Some(w[0].2?.2.distance(w[1].2?.2))).collect();
    steps.sort_by(f64::total_cmp);
    let usual = steps.get(steps.len() / 2).copied().unwrap_or(0.0);
    type At = (f64, Vec3, Hit);
    // the last place with a hit between a sample with one and its neighbour without
    let edge = |hit: At, miss: f64| -> At {
        let (mut x, mut no) = (hit, miss);
        for _ in 0..48 {
            let t = 0.5 * (x.0 + no);
            let p = c.point(t);
            match project_point(s, p, d, Some((x.2, x.1)), closed, size) {
                Some(h) if h.2.distance(x.2.2) <= 4.0 * usual + 4.0 * p.distance(x.1) => x = (t, p, h),
                _ => no = t,
            }
        }
        x
    };
    // points between two hits that lie far apart (a wall seen almost edge on), or None where the projection jumps
    fn between(c: &NurbsCurve, s: &NurbsSurface, d: Option<Vec3>, x: &At, y: &At, most: f64, closed: (bool, bool), size: f64, depth: usize) -> Option<Vec<At>> {
        if x.2.2.distance(y.2.2) <= most {
            return Some(Vec::new());
        }
        if depth == 0 {
            return None;
        }
        let t = 0.5 * (x.0 + y.0);
        let p = c.point(t);
        let m = (t, p, project_point(s, p, d, Some((x.2, x.1)), closed, size)?);
        let mut out = between(c, s, d, x, &m, most, closed, size, depth - 1)?;
        out.push(m);
        out.extend(between(c, s, d, &m, y, most, closed, size, depth - 1)?);
        Some(out)
    }
    let mut pieces: Vec<Vec<At>> = Vec::new();
    let mut cur: Vec<At> = Vec::new();
    for k in 0..smp.len() {
        let (t, p, h) = smp[k];
        let before = if k > 0 { Some(smp[k - 1]) } else { None };
        match (h, before) {
            (Some(h), Some((t0, _, None))) => cur = vec![edge((t, p, h), t0), (t, p, h)],
            (Some(h), _) => {
                let y = (t, p, h);
                if let Some(x) = cur.last().copied() {
                    match between(c, s, d, &x, &y, 4.0 * usual, closed, size, 16) {
                        Some(m) => cur.extend(m),
                        None => pieces.push(std::mem::take(&mut cur)),
                    }
                }
                cur.push(y);
            }
            (None, _) => {
                if let Some(x) = cur.last().copied() {
                    cur.push(edge(x, t));
                    pieces.push(std::mem::take(&mut cur));
                }
            }
        }
    }
    pieces.push(cur);
    if pieces.len() > 1 {           // a closed curve that starts over the surface: its last stretch runs on into the first
        if let (Some(x), Some(y)) = (pieces[pieces.len() - 1].last(), pieces[0].first()) {
            if x.1.distance(y.1) <= 1e-9 * size && x.2.2.distance(y.2.2) <= 1e-9 * size {
                let mut last = pieces.pop().unwrap();
                last.pop();
                last.append(&mut pieces[0]);
                pieces[0] = last;
            }
        }
    }
    let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
    let snap = |x: f64, lo: f64, hi: f64| if x - lo < 1e-7 * (hi - lo) { lo } else if hi - x < 1e-7 * (hi - lo) { hi } else { x };
    pieces
        .into_iter()
        .map(|mut q| {
            q.dedup_by(|y, x| y.2.2.distance(x.2.2) <= 1e-12 * size);
            let n = q.len();
            let uv = q.iter().enumerate()
                .map(|(k, x)| if k == 0 || k + 1 == n { (snap(x.2.0, u0, u1), snap(x.2.1, v0, v1)) } else { (x.2.0, x.2.1) })
                .collect();
            (uv, q.iter().map(|x| x.2.2).collect())
        })
        .filter(|q: &(Vec<(f64, f64)>, Vec<Vec3>)| q.0.len() >= 2)
        .collect()
}

/// A traced intersection: (point, (u, v) on a, (u, v) on b).
type Traced = Vec<(Vec3, (f64, f64), (f64, f64))>;

/// Intersection curves of two surfaces: each a list of (point, (u, v) on a, (u, v) on b).
///
/// A curve that runs along a line of the search grid lies in the triangles on both sides of it and could break into pieces there that
/// overlap by thousandths of a mm. A curve can only end at an edge of one of the surfaces (or where they touch): with an end inside both,
/// the search runs again on up to two shifted grids, and their curves are taken when fewer of them end like that.
pub fn intersect_surfaces(a: &NurbsSurface, b: &NurbsSurface, steps: usize) -> Vec<Traced> {
    let mut best = intersect_on_grid(a, b, steps, 0.0);
    let mut loose = loose_ends(a, b, steps, &best);
    for shift in [0.137, 0.291] {
        if loose == 0 {
            break;
        }
        let other = intersect_on_grid(a, b, steps, shift);
        let n = loose_ends(a, b, steps, &other);
        if n < loose {
            (best, loose) = (other, n);
        }
    }
    best
}

/// How many ends of open curves lie inside both surfaces, more than a quarter of a grid cell from every edge.
fn loose_ends(a: &NurbsSurface, b: &NurbsSurface, steps: usize, curves: &[Traced]) -> usize {
    let inner = |s: &NurbsSurface, q: (f64, f64)| {
        [(q.0, s.domain_u()), (q.1, s.domain_v())].iter().all(|&(x, (lo, hi))| (x - lo).min(hi - x) > 0.25 * (hi - lo) / steps as f64)
    };
    curves.iter().filter(|c| c.len() >= 2).map(|c| {
        let (p, q) = (&c[0], &c[c.len() - 1]);
        let len: f64 = c.windows(2).map(|w| w[0].0.distance(w[1].0)).sum();
        if p.0.distance(q.0) <= 1e-6 * len {
            return 0;                       // closed
        }
        [p, q].iter().filter(|e| inner(a, e.1) && inner(b, e.2)).count()
    }).sum()
}

/// `intersect_surfaces` on one grid: its inner lines moved by `shift` of a cell.
fn intersect_on_grid(a: &NurbsSurface, b: &NurbsSurface, steps: usize, shift: f64) -> Vec<Traced> {
    let at = |i: usize| if i == 0 || i == steps { i as f64 / steps as f64 } else { (i as f64 + shift) / steps as f64 };
    let tri = |s: &NurbsSurface| -> (Vec<Vec3>, Vec<(f64, f64)>, Vec<[usize; 3]>) {
        let (u0, u1) = s.domain_u();
        let (v0, v1) = s.domain_v();
        let mut p = Vec::new();
        let mut uv = Vec::new();
        for i in 0..=steps {
            for j in 0..=steps {
                let (u, v) = if shift == 0.0 {
                    (u0 + (u1 - u0) * i as f64 / steps as f64, v0 + (v1 - v0) * j as f64 / steps as f64)
                } else {
                    (u0 + (u1 - u0) * at(i), v0 + (v1 - v0) * at(j))
                };
                p.push(s.point(u, v));
                uv.push((u, v));
            }
        }
        let r = steps + 1;
        let mut t = Vec::new();
        for i in 0..steps {
            for j in 0..steps {
                let q = i * r + j;
                t.push([q, q + r, q + r + 1]);
                t.push([q, q + r + 1, q + 1]);
            }
        }
        (p, uv, t)
    };
    let (pa, _uva, ta) = tri(a);
    let (pb, _uvb, tb) = tri(b);
    let bbox = |p: &[Vec3], t: &[usize; 3]| {
        let xs = [p[t[0]], p[t[1]], p[t[2]]];
        let lo = Vec3::new(xs.iter().map(|q| q.x).fold(f64::MAX, f64::min), xs.iter().map(|q| q.y).fold(f64::MAX, f64::min), xs.iter().map(|q| q.z).fold(f64::MAX, f64::min));
        let hi = Vec3::new(xs.iter().map(|q| q.x).fold(f64::MIN, f64::max), xs.iter().map(|q| q.y).fold(f64::MIN, f64::max), xs.iter().map(|q| q.z).fold(f64::MIN, f64::max));
        (lo, hi)
    };
    let bb_b: Vec<(Vec3, Vec3)> = tb.iter().map(|t| bbox(&pb, t)).collect();
    let mut segs: Vec<(Vec3, Vec3)> = Vec::new();
    for t1 in &ta {
        let (lo1, hi1) = bbox(&pa, t1);
        for (k, t2) in tb.iter().enumerate() {
            let (lo2, hi2) = bb_b[k];
            if lo1.x > hi2.x || lo2.x > hi1.x || lo1.y > hi2.y || lo2.y > hi1.y || lo1.z > hi2.z || lo2.z > hi1.z {
                continue;
            }
            if let Some(sg) = tri_tri(&[pa[t1[0]], pa[t1[1]], pa[t1[2]]], &[pb[t2[0]], pb[t2[1]], pb[t2[2]]]) {
                segs.push(sg);
            }
        }
    }
    // chain segments into polylines
    let size = pa.iter().chain(pb.iter()).fold(0.0f64, |m, x| m.max(x.distance(pa[0])));
    let eps = 1e-7 * size.max(1.0);
    let mut used = vec![false; segs.len()];
    let mut chains: Vec<Vec<Vec3>> = Vec::new();
    for s0 in 0..segs.len() {
        if used[s0] {
            continue;
        }
        used[s0] = true;
        let mut chain = vec![segs[s0].0, segs[s0].1];
        for _dir in 0..2 {
            loop {
                let end = *chain.last().unwrap();
                let mut found = None;
                for (k, sg) in segs.iter().enumerate() {
                    if used[k] {
                        continue;
                    }
                    if sg.0.distance(end) < eps {
                        found = Some((k, sg.1));
                        break;
                    }
                    if sg.1.distance(end) < eps {
                        found = Some((k, sg.0));
                        break;
                    }
                }
                match found {
                    Some((k, nxt)) => {
                        used[k] = true;
                        chain.push(nxt);
                    }
                    None => break,
                }
            }
            chain.reverse();
        }
        if chain.len() >= 3 {
            chains.push(chain);
        }
    }
    // refine every point onto both surfaces (alternating projections)
    let (ca, cb) = (closed_directions(a), closed_directions(b));
    let mut out = Vec::new();
    for ch in chains {
        let mut pts = Vec::new();
        let mut ga = None;
        let mut gb = None;
        for p in ch {
            let mut q = p;
            let (mut ua, mut ub);
            for it in 0..30 {
                ua = project_wrap(a, q, ga, ca);
                ub = project_wrap(b, q, gb, cb);
                if it == 0 {
                    // the previous point's (u, v) can mislead the projection (after a pole, where u
                    // is arbitrary, or across a seam): when it lands far from the point (more than
                    // a quarter of a tessellation cell), also project from scratch, keep the closer
                    let far = 0.25 * size.max(1e-300) / steps as f64;
                    if a.point(ua.0, ua.1).distance(q) > far {
                        let f0 = project_uv(a, q, None);
                        if a.point(f0.0, f0.1).distance(q) < a.point(ua.0, ua.1).distance(q) {
                            ua = f0;
                        }
                    }
                    if b.point(ub.0, ub.1).distance(q) > far {
                        let f0 = project_uv(b, q, None);
                        if b.point(f0.0, f0.1).distance(q) < b.point(ub.0, ub.1).distance(q) {
                            ub = f0;
                        }
                    }
                }
                let fa = a.derivatives(ua.0, ua.1, 1);
                let fb = b.derivatives(ub.0, ub.1, 1);
                let na = a.unit_normal(ua.0, ua.1, fa[1][0], fa[0][1]);
                let nb = b.unit_normal(ub.0, ub.1, fb[1][0], fb[0][1]);
                // closest point to q on the line where both tangent planes meet
                let (ra, rb) = (na.dot(fa[0][0] - q), nb.dot(fb[0][0] - q));
                let c = na.dot(nb);
                let det = 1.0 - c * c;
                let nq = if det.abs() < 1e-12 {
                    (fa[0][0] + fb[0][0]) * 0.5
                } else {
                    let l1 = (ra - c * rb) / det;
                    let l2 = (rb - c * ra) / det;
                    q + na * l1 + nb * l2
                };
                let step = nq.distance(q);
                q = nq;
                ga = Some(ua);
                gb = Some(ub);
                if step < 1e-13 * size.max(1.0) {
                    break;
                }
            }
            ua = project_wrap(a, q, ga, ca);
            ub = project_wrap(b, q, gb, cb);
            ga = Some(ua);
            gb = Some(ub);
            pts.push((q, ua, ub));
        }
        // a chain that is one point in space (along a degenerate edge, e.g. a pole) is no curve
        let len: f64 = pts.windows(2).map(|w| w[0].0.distance(w[1].0)).sum();
        if len > 1e-6 * size.max(1e-300) {
            out.push(pts);
        }
    }
    out
}

fn tri_tri(t1: &[Vec3; 3], t2: &[Vec3; 3]) -> Option<(Vec3, Vec3)> {
    // segment where triangle 1 crosses the plane of triangle 2, clipped to both triangles
    let n2 = (t2[1] - t2[0]).cross(t2[2] - t2[0]);
    let n1 = (t1[1] - t1[0]).cross(t1[2] - t1[0]);
    if n1.norm2() == 0.0 || n2.norm2() == 0.0 {
        return None;
    }
    let cut = |t: &[Vec3; 3], n: Vec3, o: Vec3| -> Option<(Vec3, Vec3)> {
        let d: Vec<f64> = t.iter().map(|p| (*p - o).dot(n)).collect();
        let mut pts = Vec::new();
        for i in 0..3 {
            let j = (i + 1) % 3;
            if (d[i] > 0.0) != (d[j] > 0.0) {
                let s = d[i] / (d[i] - d[j]);
                pts.push(t[i] + (t[j] - t[i]) * s);
            }
        }
        if pts.len() == 2 {
            Some((pts[0], pts[1]))
        } else {
            None
        }
    };
    let (a0, a1) = cut(t1, n2, t2[0])?;
    let (b0, b1) = cut(t2, n1, t1[0])?;
    // both segments lie on the line of the two planes: intersect the intervals
    let dir = n1.cross(n2).normalized(1e-300)?;
    let (sa0, sa1) = (a0.dot(dir), a1.dot(dir));
    let (sb0, sb1) = (b0.dot(dir), b1.dot(dir));
    let (lo_a, hi_a, pa_lo, pa_hi) = if sa0 <= sa1 { (sa0, sa1, a0, a1) } else { (sa1, sa0, a1, a0) };
    let (lo_b, hi_b, pb_lo, pb_hi) = if sb0 <= sb1 { (sb0, sb1, b0, b1) } else { (sb1, sb0, b1, b0) };
    let lo = lo_a.max(lo_b);
    let hi = hi_a.min(hi_b);
    if hi <= lo {
        return None;
    }
    let p_lo = if lo_a >= lo_b { pa_lo } else { pb_lo };
    let p_hi = if hi_a <= hi_b { pa_hi } else { pb_hi };
    Some((p_lo, p_hi))
}

/// In which directions (u, v) a surface is closed: its two ends are the same curve (a pipe, a ring).
pub fn closed_directions(s: &NurbsSurface) -> (bool, bool) {
    let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
    let size = s.points.iter().fold(0.0f64, |m, x| m.max(x.distance(s.points[0])));
    let same = |p: &dyn Fn(f64) -> (Vec3, Vec3)| {
        (0..=8).all(|k| { let (x, y) = p(k as f64 / 8.0); x.distance(y) <= 1e-7 * size })
            && (1..8).any(|k| { let (x, y) = (p(0.0).0, p(k as f64 / 8.0).0); x.distance(y) > 1e-3 * size })
    };
    (same(&|t| { let v = v0 + (v1 - v0) * t; (s.point(u0, v), s.point(u1, v)) }),
     same(&|t| { let u = u0 + (u1 - u0) * t; (s.point(u, v0), s.point(u, v1)) }))
}

/// [`project_uv`] on a surface closed in the directions `closed` ([`closed_directions`]): a search that stops at the
/// seam goes on from its other side (from the last point of a curve that crosses the seam it stayed there).
pub(crate) fn project_wrap(s: &NurbsSurface, p: Vec3, guess: Option<(f64, f64)>, closed: (bool, bool)) -> (f64, f64) {
    let mut best = project_uv(s, p, guess);
    if !closed.0 && !closed.1 {
        return best;
    }
    let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
    for along_u in [true, false] {
        if !(if along_u { closed.0 } else { closed.1 }) {
            continue;
        }
        let (t, lo, hi) = if along_u { (best.0, u0, u1) } else { (best.1, v0, v1) };
        if t != lo && t != hi {
            continue;
        }
        let other = if t == lo { hi } else { lo };
        let w = project_uv(s, p, Some(if along_u { (other, best.1) } else { (best.0, other) }));
        if s.point(w.0, w.1).distance(p) < s.point(best.0, best.1).distance(p) * (1.0 - 1e-12) {
            best = w;
        }
    }
    best
}

/// A (u, v) line on a closed surface that starts or ends on the seam: its end points take the side of the seam the
/// line comes from (both sides are the same point in space).
pub(crate) fn seam_ends(s: &NurbsSurface, uv: &mut [(f64, f64)], closed: (bool, bool)) {
    let n = uv.len();
    if n < 3 {
        return;
    }
    let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
    for (e, i) in [(0, 1), (n - 1, n - 2)] {
        if closed.0 && (uv[e].0 - uv[i].0).abs() > 0.5 * (u1 - u0) {
            uv[e].0 = if uv[i].0 - u0 < u1 - uv[i].0 { u0 } else { u1 };
        }
        if closed.1 && (uv[e].1 - uv[i].1).abs() > 0.5 * (v1 - v0) {
            uv[e].1 = if uv[i].1 - v0 < v1 - uv[i].1 { v0 } else { v1 };
        }
    }
}

/// The distinct knots of a domain, its ends included.
fn span_ends(knots: &[f64], deg: usize) -> Vec<f64> {
    let mut out = knots[deg..knots.len() - deg].to_vec();
    out.dedup();
    out
}

/// The closest point looked for span by span, each on its own, where the CVs come nearer than dist: the search over the
/// whole surface stops at an edge (knots repeated degree times) and can start on the wrong side of a thin shape (a
/// bevelled profile: one point in thirty came out up to 8 mm off). None: nothing nearer.
pub(crate) fn closest_on_parts(s: &NurbsSurface, p: Vec3, mut dist: f64) -> Option<(f64, f64, f64)> {
    let (cu, cv) = (span_ends(&s.knots_u, s.degree_u), span_ends(&s.knots_v, s.degree_v));
    // the CVs a part depends on, along one direction
    let range = |knots: &[f64], deg: usize, n: usize, a: f64, b: f64| {
        let first = knots.iter().rposition(|&x| x <= a).unwrap_or(deg).max(deg) - deg;
        let last = knots.iter().position(|&x| x >= b).unwrap_or(n).saturating_sub(1).min(n - 1);
        (first.min(last), last)
    };
    let mut parts: Vec<(f64, (f64, f64), (f64, f64))> = Vec::new();
    for a in cu.windows(2) {
        let (i0, i1) = range(&s.knots_u, s.degree_u, s.count_u, a[0], a[1]);
        for c in cv.windows(2) {
            let (j0, j1) = range(&s.knots_v, s.degree_v, s.count_v, c[0], c[1]);
            let (mut lo, mut hi) = (Vec3::new(f64::MAX, f64::MAX, f64::MAX), Vec3::new(f64::MIN, f64::MIN, f64::MIN));
            for i in i0..=i1 {
                for q in &s.points[i * s.count_v + j0..=i * s.count_v + j1] {
                    lo = Vec3::new(lo.x.min(q.x), lo.y.min(q.y), lo.z.min(q.z));
                    hi = Vec3::new(hi.x.max(q.x), hi.y.max(q.y), hi.z.max(q.z));
                }
            }
            let out = |x: f64, a: f64, b: f64| (a - x).max(x - b).max(0.0);
            let d = Vec3::new(out(p.x, lo.x, hi.x), out(p.y, lo.y, hi.y), out(p.z, lo.z, hi.z)).norm();
            if d < dist {
                parts.push((d, (a[0], a[1]), (c[0], c[1])));
            }
        }
    }
    parts.sort_by(|x, y| x.0.total_cmp(&y.0));
    let mut found = None;
    for (d, (a, b), (c, e)) in parts {
        if d >= dist {
            break;
        }
        // just inside: the derivatives at the far end are those of this part
        let within = |a: f64, b: f64, end: f64| if b < end { b - 1e-13 * (b - a) } else { b };
        let (b, e) = (within(a, b, cu[cu.len() - 1]), within(c, e, cv[cv.len() - 1]));
        let mut best = (f64::MAX, a, c);
        for i in 0..=6 {
            for j in 0..=6 {
                let (u, v) = (a + (b - a) * i as f64 / 6.0, c + (e - c) * j as f64 / 6.0);
                let x = s.point(u, v).distance(p);
                if x < best.0 {
                    best = (x, u, v);
                }
            }
        }
        let (u, v) = crate::iges_read::project_down_in(s, p, (best.1, best.2), (a, b), (c, e));
        let x = s.point(u, v).distance(p);
        if x < dist * (1.0 - 1e-9) {
            dist = x;
            found = Some((u, v, x));
        }
    }
    found
}

/// [`surface_closest`] of many points, each on its own, on all cores.
pub fn surface_closest_each(s: &NurbsSurface, pts: &[Vec3]) -> Vec<(f64, f64, f64)> {
    crate::par::map_if(pts.len() > 64, pts, 16, |&p| surface_closest(s, p))
}

/// Closest point on a surface: (u, v, distance).
pub fn surface_closest(s: &NurbsSurface, p: Vec3) -> (f64, f64, f64) {
    let (mut u, mut v) = project_uv(s, p, None);
    let mut dist = s.point(u, v).distance(p);
    let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
    let size = s.points.iter().fold(0.0f64, |m, x| m.max(x.distance(s.points[0])));
    if dist > 1e-9 * size {
        if let Some(w) = closest_on_parts(s, p, dist) {
            (u, v, dist) = w;
        }
    }
    // a closed surface: a search that stopped at the seam goes on from its other side
    for along_u in [true, false] {
        let (t, lo, hi) = if along_u { (u, u0, u1) } else { (v, v0, v1) };
        if t != lo && t != hi {
            continue;
        }
        let other = if t == lo { hi } else { lo };
        let g = if along_u { (other, v) } else { (u, other) };
        let size = s.points.iter().fold(0.0f64, |m, x| m.max(x.distance(s.points[0])));
        if s.point(g.0, g.1).distance(s.point(u, v)) <= 1e-9 * size {
            let w = project_uv(s, p, Some(g));
            let d = s.point(w.0, w.1).distance(p);
            if d < dist * (1.0 - 1e-12) {
                (u, v, dist) = (w.0, w.1, d);
            }
        }
    }
    (u, v, dist)
}

/// Insert a knot (normalized parameter t) along u or v; shape kept.
pub fn surface_insert_knot(s: &NurbsSurface, along_u: bool, t: f64) -> Result<NurbsSurface, Error> {
    let lines: Vec<NurbsCurve> = surface_lines(s, along_u).iter().map(normalized).collect();
    let out: Vec<NurbsCurve> = lines.iter().map(|l| l.insert_knot(t, 1)).collect::<Result<_, _>>()?;
    surface_from_lines(&out, along_u, s)
}
