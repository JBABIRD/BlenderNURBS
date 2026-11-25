// SPDX-License-Identifier: Apache-2.0
//! Surface creation from curves: Extrude, Revolve, Skin, Square (Coons patch).
//!
//! Alias defaults, read in Alias 2027:
//! * Revolve: Freeform (non-rational), not periodic, sweep 360, 1 segment, degree 5, 1 span.
//!   Each profile control point travels on the same fitted Bezier arc (see `arc`), scaled
//!   by its distance to the axis, so every isoparm in the sweep direction is that arc.
//! * Square: degree 3 x 3 (higher when the boundary curves have a higher degree).
//! * Skin: two curves give a ruled surface; more curves are interpolated across.

use crate::arc::{fit_arc_span, Circle};
use crate::curve::NurbsCurve;
use crate::degree::curve_with_degree;
use crate::fit::{basis_row, solve};
use crate::surface::NurbsSurface;
use crate::vec3::Vec3;
use crate::Error;

/// A periodic (unclamped) curve rewritten with clamped ends; same shape.
pub fn clamped(c: &NurbsCurve) -> NurbsCurve {
    let p = c.degree;
    let (a, b) = c.domain();
    let n = c.knots.len();
    let is_clamped = c.knots[..=p].iter().all(|&k| k == a) && c.knots[n - p - 1..].iter().all(|&k| k == b);
    if is_clamped || c.weights.is_some() {
        return c.clone();
    }
    let mut knots = vec![a; p + 1];
    knots.extend(c.knots.iter().copied().filter(|&k| k > a && k < b));
    knots.extend(std::iter::repeat(b).take(p + 1));
    let m = knots.len() - p - 1;
    let g: Vec<f64> = (0..m).map(|i| knots[i + 1..=i + p].iter().sum::<f64>() / p as f64).collect();
    let rows: Vec<(Vec<f64>, Vec3)> = g.iter().map(|&u| (basis_row(&knots, p, m, u, 0), c.point(u))).collect();
    match solve(rows, m).and_then(|pts| NurbsCurve::new(p, knots, pts, None)) {
        Ok(out) => out,
        Err(_) => c.clone(),
    }
}

/// Same curve on the parameter domain [0, 1] (periodic curves are clamped first).
pub fn normalized(c: &NurbsCurve) -> NurbsCurve {
    let c = &clamped(c);
    let (a, b) = c.domain();
    let s = if b > a { 1.0 / (b - a) } else { 1.0 };
    let mut out = c.clone();
    // keep only the knots that matter (clamped curves: domain = whole vector)
    out.knots = c.knots.iter().map(|k| ((k - a) * s).clamp(0.0, 1.0)).collect();
    out
}

fn distinct_with_mult(knots: &[f64], p: usize) -> Vec<(f64, usize)> {
    let mut out: Vec<(f64, usize)> = Vec::new();
    for &k in &knots[p + 1..knots.len() - p - 1] {
        match out.last_mut() {
            Some((v, m)) if (*v - k).abs() < 1e-12 => *m += 1,
            _ => out.push((k, 1)),
        }
    }
    out
}

/// Curves made compatible: same degree, domain [0, 1] and knot vector. Shapes unchanged.
pub fn make_compatible(curves: &[NurbsCurve], min_degree: usize) -> Result<Vec<NurbsCurve>, Error> {
    let p = curves.iter().map(|c| c.degree).max().unwrap_or(1).max(min_degree);
    let mut cs: Vec<NurbsCurve> = Vec::new();
    for c in curves {
        let n = normalized(c);
        let e = if n.degree < p { curve_with_degree(&n, p)?.0 } else { n };
        cs.push(e);
    }
    // union of interior knots with the largest multiplicity
    let mut all: Vec<(f64, usize)> = Vec::new();
    for c in &cs {
        for (k, m) in distinct_with_mult(&c.knots, c.degree) {
            if let Some(e) = all.iter_mut().find(|(v, _)| (*v - k).abs() < 1e-10) {
                e.1 = e.1.max(m);
            } else {
                all.push((k, m));
            }
        }
    }
    all.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap());
    let mut out = Vec::new();
    for c in cs {
        let have = distinct_with_mult(&c.knots, c.degree);
        let mut c2 = c;
        for &(k, m) in &all {
            let h = have.iter().find(|(v, _)| (*v - k).abs() < 1e-10).map(|x| x.1).unwrap_or(0);
            if m > h {
                // snap to the shared value so all knot vectors are identical
                c2 = c2.insert_knot(k, m - h)?;
            }
        }
        // identical numbers (insertion keeps the original value of existing knots)
        let mut ks = vec![0.0; p + 1];
        for &(k, m) in &all {
            ks.extend(std::iter::repeat(k).take(m));
        }
        ks.extend(std::iter::repeat(1.0).take(p + 1));
        if ks.len() == c2.knots.len() {
            c2.knots = ks;
        }
        out.push(c2);
    }
    Ok(out)
}

/// Extrude: the profile moved along `vector`. u = profile, v = extrusion (degree 1).
pub fn extrude(profile: &NurbsCurve, vector: Vec3) -> Result<NurbsSurface, Error> {
    let c = normalized(profile);
    let n = c.points.len();
    let mut pts = Vec::with_capacity(2 * n);
    let mut w = Vec::with_capacity(2 * n);
    for i in 0..n {
        pts.push(c.points[i]);
        pts.push(c.points[i] + vector);
        w.push(c.weight(i));
        w.push(c.weight(i));
    }
    NurbsSurface::new(c.degree, 1, c.knots.clone(), vec![0.0, 0.0, 1.0, 1.0], n, 2, pts, c.weights.as_ref().map(|_| w))
}

/// Revolve the profile around the axis through `origin` along `axis` by `sweep_deg`.
/// u = profile, v = revolution: `spans` Bezier pieces of `degree` (Alias: 5, 1).
pub fn revolve(profile: &NurbsCurve, origin: Vec3, axis: Vec3, sweep_deg: f64, degree: usize, spans: usize) -> Result<NurbsSurface, Error> {
    let ax = axis.normalized(1e-300).ok_or_else(|| Error::Invalid("the axis has no direction".into()))?;
    if degree == 0 || spans == 0 || !(sweep_deg.abs() > 0.0) {
        return Err(Error::Invalid("degree, spans and sweep must be positive".into()));
    }
    let c = normalized(profile);
    // the unit arc in a reference frame (radius 1, centre 0)
    let unit = Circle { center: Vec3::ZERO, radius: 1.0, e1: Vec3::new(1.0, 0.0, 0.0), e2: Vec3::new(0.0, 1.0, 0.0) };
    let sweep = sweep_deg.to_radians();
    let mut arc: Vec<Vec3> = Vec::new();
    let mut kv = vec![0.0; degree + 1];
    for s in 0..spans {
        let a0 = sweep * s as f64 / spans as f64;
        let a1 = sweep * (s + 1) as f64 / spans as f64;
        let mut seg = if degree == 1 {
            vec![unit.at(a0), unit.at(a1)]
        } else {
            fit_arc_span(&unit, a0.min(a1), a0.max(a1), degree)
        };
        if a1 < a0 {
            seg.reverse();
        }
        if s > 0 {
            seg.remove(0);
            kv.extend(std::iter::repeat(s as f64 / spans as f64).take(degree));
        }
        arc.extend(seg);
    }
    kv.extend(std::iter::repeat(1.0).take(degree + 1));
    let nu = c.points.len();
    let nv = arc.len();
    let mut pts = Vec::with_capacity(nu * nv);
    let mut w = Vec::with_capacity(nu * nv);
    for i in 0..nu {
        let p = c.points[i];
        let foot = origin + ax * (p - origin).dot(ax);
        let rv = p - foot;
        let r = rv.norm();
        let e1 = if r > 0.0 { rv / r } else { Vec3::ZERO };
        let e2 = ax.cross(e1);
        for q in &arc {
            pts.push(foot + (e1 * q.x + e2 * q.y) * r);
            w.push(c.weight(i));
        }
    }
    NurbsSurface::new(c.degree, degree, c.knots.clone(), kv, nu, nv, pts, c.weights.as_ref().map(|_| w))
}

/// Skin through curves (in order): ruled for two, interpolated (degree <= 3) for more.
/// u = along the curves, v = across.
pub fn skin(curves: &[NurbsCurve]) -> Result<NurbsSurface, Error> {
    if curves.len() < 2 {
        return Err(Error::Invalid("Skin needs at least two curves".into()));
    }
    let cs = make_compatible(curves, 1)?;
    let nu = cs[0].points.len();
    let ns = cs.len();
    let p = cs[0].degree;
    let ku = cs[0].knots.clone();
    let rational = cs.iter().any(|c| c.weights.is_some());
    // section parameters: average chord length between the control polygons
    let mut t = vec![0.0; ns];
    for s in 1..ns {
        let d: f64 = (0..nu).map(|i| cs[s].points[i].distance(cs[s - 1].points[i])).sum::<f64>() / nu as f64;
        t[s] = t[s - 1] + d.max(1e-12);
    }
    let total = t[ns - 1];
    for x in t.iter_mut() {
        *x /= total;
    }
    let q = (ns - 1).min(3);
    let mut kv = vec![0.0; q + 1];
    let nv;
    let mut cols: Vec<Vec<Vec3>> = Vec::with_capacity(nu); // per u-index: CVs across
    let mut colw: Vec<Vec<f64>> = Vec::with_capacity(nu);
    if q == 1 || ns == 2 {
        kv.extend(t[1..ns - 1].iter().copied());
        kv.extend([1.0, 1.0]);
        nv = ns;
        for i in 0..nu {
            cols.push((0..ns).map(|s| cs[s].points[i] * cs[s].weight(i)).collect());
            colw.push((0..ns).map(|s| cs[s].weight(i)).collect());
        }
    } else {
        // interpolation with knots by averaging (degree q), natural end conditions
        nv = ns;
        for j in 1..ns - q {
            kv.push(t[j..j + q].iter().sum::<f64>() / q as f64);
        }
        kv.extend(std::iter::repeat(1.0).take(q + 1));
        for i in 0..nu {
            let rows: Vec<(Vec<f64>, Vec3)> =
                (0..ns).map(|s| (basis_row(&kv, q, nv, t[s], 0), cs[s].points[i] * cs[s].weight(i))).collect();
            cols.push(solve(rows, nv)?);
            let wrows: Vec<(Vec<f64>, Vec3)> =
                (0..ns).map(|s| (basis_row(&kv, q, nv, t[s], 0), Vec3::new(cs[s].weight(i), 0.0, 0.0))).collect();
            colw.push(solve(wrows, nv)?.iter().map(|v| v.x).collect());
        }
    }
    let mut pts = Vec::with_capacity(nu * nv);
    let mut w = Vec::with_capacity(nu * nv);
    for i in 0..nu {
        for j in 0..nv {
            pts.push(cols[i][j] / colw[i][j]);
            w.push(colw[i][j]);
        }
    }
    NurbsSurface::new(p, q, ku, kv, nu, nv, pts, if rational { Some(w) } else { None })
}

fn close(a: Vec3, b: Vec3, tol: f64) -> bool {
    a.distance(b) <= tol
}

/// Square: the Coons patch bounded by four curves that meet at their ends (any order and
/// direction). Degree at least `min_degree` (Alias: 3). Returns the surface and the largest
/// corner gap found.
pub fn square(curves: &[NurbsCurve], min_degree: usize) -> Result<(NurbsSurface, f64), Error> {
    if curves.len() != 4 {
        return Err(Error::Invalid("Square needs four boundary curves".into()));
    }
    let ends: Vec<(Vec3, Vec3)> = curves.iter().map(|c| { let (a, b) = c.domain(); (c.point(a), c.point(b)) }).collect();
    let size = ends.iter().map(|(a, b)| a.distance(*b)).fold(0.0, f64::max).max(1e-12);
    let tol = 0.05 * size;
    // bottom = curve 0 as given; left starts at bottom.start, right at bottom.end
    let (b0, b1) = ends[0];
    let mut left = None;
    let mut right = None;
    for k in 1..4 {
        let (a, b) = ends[k];
        if left.is_none() && (close(a, b0, tol) || close(b, b0, tol)) {
            left = Some((k, close(b, b0, tol) && !close(a, b0, tol)));
        } else if right.is_none() && (close(a, b1, tol) || close(b, b1, tol)) {
            right = Some((k, close(b, b1, tol) && !close(a, b1, tol)));
        }
    }
    let (Some((li, lrev)), Some((ri, rrev))) = (left, right) else {
        return Err(Error::Invalid("the four curves do not form a closed boundary (ends must meet)".into()));
    };
    let ti = (1..4).find(|k| *k != li && *k != ri).unwrap();
    let orient = |c: &NurbsCurve, rev: bool| if rev { c.reversed() } else { c.clone() };
    let bottom = curves[0].clone();
    let lc = orient(&curves[li], lrev);
    let rc = orient(&curves[ri], rrev);
    let (lt, rt) = (lc.point(lc.domain().1), rc.point(rc.domain().1));
    let (t0, t1) = ends[ti];
    let trev = t0.distance(rt) + t1.distance(lt) < t0.distance(lt) + t1.distance(rt);
    let top = orient(&curves[ti], trev);
    let uc = make_compatible(&[bottom, top], min_degree)?;
    let vc = make_compatible(&[lc, rc], min_degree)?;
    let (cb, ct, cl, cr) = (&uc[0], &uc[1], &vc[0], &vc[1]);
    if cb.is_rational() || ct.is_rational() || cl.is_rational() || cr.is_rational() {
        return Err(Error::Invalid("Square: rational boundary curves are not supported yet".into()));
    }
    let gap = [
        cb.points[0].distance(cl.points[0]),
        cb.points.last().unwrap().distance(cr.points[0]),
        ct.points[0].distance(*cl.points.last().unwrap()),
        ct.points.last().unwrap().distance(*cr.points.last().unwrap()),
    ]
    .into_iter()
    .fold(0.0, f64::max);
    let (pu, pv) = (cb.degree, cl.degree);
    let (nu, nv) = (cb.points.len(), cl.points.len());
    let ku = cb.knots.clone();
    let kv = cl.knots.clone();
    // Ruled in v between bottom and top, raised to degree pv with knots kv: a line in v
    // evaluated through the Greville points of the v space is exact for degree >= 1.
    let gv: Vec<f64> = (0..nv).map(|j| kv[j + 1..=j + pv].iter().sum::<f64>() / pv as f64).collect();
    let gu: Vec<f64> = (0..nu).map(|i| ku[i + 1..=i + pu].iter().sum::<f64>() / pu as f64).collect();
    // corners (averaged where curves do not meet exactly)
    let c00 = (cb.points[0] + cl.points[0]) * 0.5;
    let c10 = (*cb.points.last().unwrap() + cr.points[0]) * 0.5;
    let c01 = (ct.points[0] + *cl.points.last().unwrap()) * 0.5;
    let c11 = (*ct.points.last().unwrap() + *cr.points.last().unwrap()) * 0.5;
    let mut pts = vec![Vec3::ZERO; nu * nv];
    for i in 0..nu {
        for j in 0..nv {
            let (s, t) = (gu[i], gv[j]);
            // control points of linear functions in a B-spline space equal their values at the Greville points
            let r1 = cb.points[i] * (1.0 - t) + ct.points[i] * t;
            let r2 = cl.points[j] * (1.0 - s) + cr.points[j] * s;
            let bl = c00 * ((1.0 - s) * (1.0 - t)) + c10 * (s * (1.0 - t)) + c01 * ((1.0 - s) * t) + c11 * (s * t);
            pts[i * nv + j] = r1 + r2 - bl;
        }
    }
    Ok((NurbsSurface::new(pu, pv, ku, kv, nu, nv, pts, None)?, gap))
}
