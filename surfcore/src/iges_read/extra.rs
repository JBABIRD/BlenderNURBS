// SPDX-License-Identifier: Apache-2.0
//! The rarer IGES geometry: parametric spline surfaces (114), offset surfaces (140) and curves (130), copious data (106),
//! composite curves (102) as one exact curve, parts of B-splines (their own parameter range inside the knots), and
//! surfaces bounded by model-space curves only (108, 190 - 198).

use super::*;

/// How well an offset is fitted (mm).
const OFFSET_TOL_MM: f64 = 0.01;
/// Longest chain of surfaces built on surfaces (an offset of an offset ...).
const MAX_SURFACE_DEPTH: usize = 4;

/// A curve's own part [a, b] of its parameters, exact (knots kept); the curve itself where that is all of it.
pub(crate) fn crop_curve(c: &NurbsCurve, a: f64, b: f64) -> NurbsCurve {
    let (d0, d1) = c.domain();
    let w = d1 - d0;
    if !(w > 0.0 && b > a) {
        return c.clone();
    }
    let e = 1e-9 * w;
    let (cut_a, cut_b) = (a > d0 + e && a < d1 - e, b < d1 - e && b > d0 + e);
    if !cut_a && !cut_b {
        return c.clone();
    }
    let t = |x: f64| (x - d0) / w;
    let part = || -> Result<NurbsCurve, Error> {
        let mut p = crate::surfaces::normalized(c);
        if cut_b {
            p = crate::ops::curve_split(&p, t(b))?.0; // on 0..t(b)
        }
        if cut_a {
            let (p0, p1) = p.domain();
            p = crate::ops::curve_split(&p, (t(a) - p0) / (p1 - p0))?.1;
            let (lo, hi) = (t(a), if cut_b { t(b) } else { 1.0 });
            let (q0, q1) = p.domain();
            p.knots.iter_mut().for_each(|k| *k = lo + (*k - q0) / (q1 - q0) * (hi - lo));
        }
        p.knots.iter_mut().for_each(|k| *k = d0 + *k * w);
        Ok(p)
    };
    part().unwrap_or_else(|_| c.clone())
}

/// A surface's own part of its parameters, exact (knots kept); the surface itself where that is all of it.
pub(crate) fn crop_surface(s: &NurbsSurface, rect: [f64; 4]) -> NurbsSurface {
    let part = |s: &NurbsSurface, along_u: bool, a: f64, b: f64| -> Option<NurbsSurface> {
        let lines: Vec<NurbsCurve> = crate::ops::surface_lines(s, along_u).iter().map(|l| crop_curve(l, a, b)).collect();
        if lines.iter().any(|l| l.points.len() != lines[0].points.len()) {
            return None;
        }
        crate::ops::surface_from_lines(&lines, along_u, s).ok()
    };
    let s1 = part(s, true, rect[0], rect[1]).unwrap_or_else(|| s.clone());
    part(&s1, false, rect[2], rect[3]).unwrap_or(s1)
}

/// Curves end to end as one exact curve: the highest degree, each piece's knots as given in `knots_at` (start of each
/// piece), sharp joints as knots of full multiplicity.
pub(crate) fn join_exact(pieces: &[NurbsCurve]) -> Result<NurbsCurve, Error> {
    let p = pieces.iter().map(|c| c.degree).max().ok_or_else(bad_params)?;
    let rational = pieces.iter().any(|c| c.weights.is_some());
    let mut knots: Vec<f64> = Vec::new();
    let mut pts: Vec<Vec3> = Vec::new();
    let mut w: Vec<f64> = Vec::new();
    for c in pieces {
        let c = crate::surfaces::clamped(c);
        let c = if c.degree < p { crate::degree::curve_with_degree(&c, p)?.0 } else { c };
        let (a, b) = c.domain();
        let n = c.points.len();
        if knots.is_empty() {
            knots.extend(vec![a; p + 1]);
            pts.extend_from_slice(&c.points);
            w.extend((0..n).map(|i| c.weight(i)));
        } else {
            // the joint's weight from both sides
            let f = w[w.len() - 1] / c.weight(0);
            pts.extend_from_slice(&c.points[1..]);
            w.extend((1..n).map(|i| c.weight(i) * f));
        }
        knots.extend(c.knots[p + 1..n].iter().copied());
        knots.extend(vec![b; p]);
    }
    let l = *knots.last().unwrap_or(&0.0);
    knots.push(l);
    NurbsCurve::new(p, knots, pts, if rational { Some(w) } else { None })
}

impl Reader {
    /// Parametric spline surface (114): M x N bicubic patches on breakpoints TU, TV; patch (i, j) is
    /// the sum of c(k, l) s^k t^l with s = u - TU(i), t = v - TV(j), the 16 coefficients with the power of s running
    /// fastest, for X, then Y, then Z. The list holds a filler patch after each row of N and a filler row at the end (as
    /// the entity is defined); writers that leave them out are read too. Exact as bicubic Bezier patches in the file's
    /// parameters.
    pub(super) fn surface114(&self, de: usize) -> Result<NurbsSurface, Error> {
        let p = self.p(de).ok_or_else(|| Error::Invalid(format!("entity {de} missing")))?;
        let (m, n) = (cnt(pget(p, 3)), cnt(pget(p, 4)));
        let base = m.checked_add(n).and_then(|x| x.checked_add(7)).ok_or_else(bad_params)?;
        let have = p.len().saturating_sub(base);
        let need = |row: usize| m.checked_sub(1).and_then(|r| r.checked_mul(row)).and_then(|x| x.checked_add(n)).and_then(|x| x.checked_mul(48));
        if m == 0 || n == 0 {
            return Err(bad_params());
        }
        // with the fillers a whole list has (M + 1)(N + 1) patches, without them M N
        let row = if need(n + 1).map_or(false, |x| x <= have) {
            n + 1
        } else if need(n).map_or(false, |x| x <= have) {
            n
        } else {
            return Err(bad_params());
        };
        let breaks = |at: usize, k: usize| -> Result<Vec<f64>, Error> {
            let t: Vec<f64> = (0..=k).map(|j| num(&p[at + j])).collect();
            if t.windows(2).all(|w| w[1] > w[0]) && t.iter().all(|x| x.is_finite()) {
                Ok(t)
            } else {
                Err(Error::Invalid("parametric spline surface with breakpoints not increasing".into()))
            }
        };
        let (tu, tv) = (breaks(5, m)?, breaks(6 + m, n)?);
        // power basis on 0..1 to Bezier: b_i = sum over k <= i of C(i, k) / C(3, k) a_k
        const T: [[f64; 4]; 4] = [[1.0, 0.0, 0.0, 0.0], [1.0, 1.0 / 3.0, 0.0, 0.0], [1.0, 2.0 / 3.0, 1.0 / 3.0, 0.0], [1.0, 1.0, 1.0, 1.0]];
        let (nu, nv) = (3 * m + 1, 3 * n + 1);
        let xf = self.transform(de, 0);
        let mut pts = vec![Vec3::ZERO; nu * nv];
        for i in 0..m {
            let hu = tu[i + 1] - tu[i];
            for j in 0..n {
                let hv = tv[j + 1] - tv[j];
                let at = base + 48 * (i * row + j);
                let mut bez = [[[0.0f64; 3]; 4]; 4];
                for c in 0..3 {
                    let mut a = [[0.0f64; 4]; 4]; // a[k][l]: s^k t^l, scaled to the patch
                    for (l, pl) in [1.0, hv, hv * hv, hv * hv * hv].into_iter().enumerate() {
                        for (k, pk) in [1.0, hu, hu * hu, hu * hu * hu].into_iter().enumerate() {
                            a[k][l] = num(&p[at + 16 * c + 4 * l + k]) * pk * pl;
                        }
                    }
                    for (r, tr) in T.iter().enumerate() {
                        for (q, tq) in T.iter().enumerate() {
                            bez[r][q][c] = (0..4).map(|k| (0..4).map(|l| tr[k] * tq[l] * a[k][l]).sum::<f64>()).sum();
                        }
                    }
                }
                for (r, br) in bez.iter().enumerate() {
                    for (q, b) in br.iter().enumerate() {
                        // (a shared edge keeps the first patch's CVs)
                        if (i > 0 && r == 0) || (j > 0 && q == 0) {
                            continue;
                        }
                        pts[(3 * i + r) * nv + 3 * j + q] = xf.apply(Vec3::new(b[0], b[1], b[2]));
                    }
                }
            }
        }
        let knots = |t: &[f64]| {
            let l = t.len() - 1;
            let mut k = vec![t[0]; 4];
            t[1..l].iter().for_each(|&x| k.extend([x; 3]));
            k.extend([t[l]; 4]);
            k
        };
        NurbsSurface::new(3, 3, knots(&tu), knots(&tv), nu, nv, pts, None)
    }

    /// Offset surface (140): the base surface moved by D along its unit normal, on the side the indicator vector
    /// (NX, NY, NZ) points to. Fitted on the base's knots within 0.01 mm (a note says where it is not); the base's
    /// parameters are kept.
    pub(super) fn offset140(&self, de: usize, window: Option<(f64, f64)>, depth: usize) -> Result<(NurbsSurface, UvMap), Error> {
        let p = self.p(de).ok_or_else(|| Error::Invalid(format!("entity {de} missing")))?;
        if depth >= MAX_SURFACE_DEPTH {
            return Err(Error::Invalid(format!("offset surface {de}: nested too deep")));
        }
        let ind = Vec3::new(num(pget(p, 1)), num(pget(p, 2)), num(pget(p, 3)));
        let d = num(pget(p, 4));
        let (s, map) = self.surface_window(cnt(pget(p, 5)), window, depth + 1)?;
        if !d.is_finite() || d.abs() > MAX_COORD {
            return Err(Error::Invalid(format!("offset surface {de}: bad distance")));
        }
        let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
        let mut side = 0.0;
        for i in 0..5 {
            for j in 0..5 {
                let g = s.derivatives(u0 + (u1 - u0) * (i as f64 + 0.5) / 5.0, v0 + (v1 - v0) * (j as f64 + 0.5) / 5.0, 1);
                if let Some(n) = g[1][0].cross(g[0][1]).normalized(1e-300) {
                    side += n.dot(ind);
                }
            }
        }
        let d = if side < 0.0 { -d } else { d };
        let tol = OFFSET_TOL_MM / self.unit_mm.max(1e-12);
        let (mut o, dev) = crate::ops::surface_offset_tol(&s, d, tol)?;
        if dev > tol {
            self.note(de, format!("offset surface {de}: fitted within {:.3} mm (more than {OFFSET_TOL_MM})", dev * self.unit_mm));
        }
        o.knots_u.iter_mut().for_each(|k| *k = u0 + *k * (u1 - u0));
        o.knots_v.iter_mut().for_each(|k| *k = v0 + *k * (v1 - v0));
        let xf = self.transform(de, 0);
        o.points.iter_mut().for_each(|q| *q = xf.apply(*q));
        Ok((o, map))
    }

    /// Offset curve (130): C(t) + f V x T / |V x T| (V the normal of the curve's plane, T the tangent), for t in
    /// TT1..TT2; f constant (flag 1), linear between D1 at TD1 and D2 at TD2 (flag 2) or a coordinate of another
    /// curve (flag 3), over the arc length (type 1) or the parameter (type 2). Fitted within 0.01 mm on the curve's
    /// knots, in the curve's parameter.
    pub(super) fn offset130(&self, de: usize, depth: usize) -> Result<NurbsCurve, Error> {
        let p = self.p(de).ok_or_else(|| Error::Invalid(format!("entity {de} missing")))?;
        let bad = |why: &str| Error::Invalid(format!("offset curve {de}: {why}"));
        if depth >= MAX_SURFACE_DEPTH {
            return Err(bad("nested too deep"));
        }
        let base = self.exact_curve_at(cnt(pget(p, 1)), depth + 1)?;
        let (flag, dim, by_param) = (int(pget(p, 2)), cnt(pget(p, 4)), int(pget(p, 5)) == 2);
        let v: Vec<f64> = (6..15).map(|k| num(pget(p, k))).collect();
        if !v.iter().all(|x| x.is_finite() && x.abs() <= MAX_COORD) {
            return Err(bad("bad numbers"));
        }
        let n = Vec3::new(v[4], v[5], v[6]).normalized(1e-300).ok_or_else(|| bad("no normal"))?;
        let (t0, t1) = if v[8] > v[7] { (base.1.apply(v[7]), base.1.apply(v[8])) } else { base.0.domain() };
        let c = crop_curve(&base.0, t0, t1);
        let (t0, t1) = c.domain();
        let len: Vec<f64> = if by_param || flag == 1 {
            Vec::new()
        } else {
            let k = 2048;
            let q: Vec<Vec3> = (0..=k).map(|j| c.point(t0 + (t1 - t0) * j as f64 / k as f64)).collect();
            let mut l = vec![0.0];
            for j in 1..q.len() {
                l.push(l[j - 1] + q[j].distance(q[j - 1]));
            }
            l
        };
        let func = if flag == 3 { Some(self.exact_curve_at(cnt(pget(p, 3)), depth + 1)?.0) } else { None };
        let dist = |t: f64| -> f64 {
            let s = if by_param || len.is_empty() {
                t
            } else {
                let x = ((t - t0) / (t1 - t0) * 2048.0).clamp(0.0, 2048.0);
                let j = (x.floor() as usize).min(2047);
                len[j] + (len[j + 1] - len[j]) * (x - j as f64)
            };
            match (&func, flag) {
                (Some(f), _) => {
                    let q = f.point(s.clamp(f.domain().0, f.domain().1));
                    [q.x, q.y, q.z][dim.clamp(1, 3) - 1]
                }
                (None, 2) if (v[3] - v[1]).abs() > 1e-300 => v[0] + (v[2] - v[0]) * (s - v[1]) / (v[3] - v[1]),
                _ => v[0],
            }
        };
        // the tangent at `tt`: one-sided at the ends of a piece, where it is the piece's own
        let exact = |t: f64, tt: f64| -> Vec3 { c.point(t) + n.cross(c.derivatives(tt, 1)[1]).normalized(1e-300).unwrap_or(Vec3::ZERO) * dist(t) };
        // sharp corners stay sharp: the pieces between knots of full multiplicity are offset one by one and joined
        let mut cuts = vec![t0];
        let mut k = c.degree + 1;
        while k < c.points.len() {
            let mult = c.knots[k..c.points.len()].iter().take_while(|x| (**x - c.knots[k]).abs() < 1e-12 * (t1 - t0)).count().max(1);
            if mult >= c.degree && c.knots[k] > cuts[cuts.len() - 1] && c.knots[k] < t1 {
                let (a, b) = (c.derivatives(c.knots[k] - 1e-7 * (t1 - t0), 1)[1], c.derivatives(c.knots[k] + 1e-7 * (t1 - t0), 1)[1]);
                if a.normalized(1e-300).zip(b.normalized(1e-300)).map_or(false, |(a, b)| a.distance(b) > 1e-4) {
                    cuts.push(c.knots[k]);
                }
            }
            k += mult;
        }
        cuts.push(t1);
        if cuts.len() > 10_000 {
            return Err(bad("too many pieces"));
        }
        let tol = OFFSET_TOL_MM / self.unit_mm.max(1e-12);
        let mut worst = 0.0f64;
        let mut parts = Vec::new();
        for w in cuts.windows(2) {
            let e = 1e-12 * (w[1] - w[0]);
            let mut br: Vec<f64> = vec![w[0]];
            br.extend(c.knots.iter().copied().filter(|&x| x > w[0] + e && x < w[1] - e));
            br.push(w[1]);
            br.dedup_by(|a, b| (*a - *b).abs() <= e);
            let deg = c.degree.max(3);
            let mut k = 1usize;
            let (f, dev) = loop {
                let mut ks = vec![w[0]; deg + 1];
                let mut ts = vec![w[0]];
                for (bi, b) in br.windows(2).enumerate() {
                    for j in 1..=k {
                        let x = b[0] + (b[1] - b[0]) * j as f64 / k as f64;
                        let x0 = b[0] + (b[1] - b[0]) * (j - 1) as f64 / k as f64;
                        for q in 1..=deg + 3 {
                            ts.push(x0 + (x - x0) * q as f64 / (deg + 3) as f64);
                        }
                        if j == k && bi + 2 < br.len() {
                            // the curve's own knot: its continuity less one
                            let m = c.knots.iter().filter(|&&t| (t - x).abs() <= e).count();
                            ks.extend(vec![x; (deg + m + 1).saturating_sub(c.degree).clamp(1, deg)]);
                        } else if j < k {
                            ks.push(x);
                        }
                    }
                }
                ks.extend(vec![w[1]; deg + 1]);
                if ks.len() > 600 && k > 1 || ks.len() > 2000 {
                    return Err(bad("too many spans to fit"));
                }
                let (lo, hi) = (w[0] + 1e-9 * (w[1] - w[0]), w[1] - 1e-9 * (w[1] - w[0]));
                let q: Vec<Vec3> = ts.iter().map(|&t| exact(t, t.clamp(lo, hi))).collect();
                let f = crate::ops::fit_curve_knots(&q, deg, ks, &ts)?;
                let dev = ts.windows(2).map(|z| { let t = (z[0] + z[1]) / 2.0; f.point(t).distance(exact(t, t)) }).fold(0.0, f64::max);
                if !dev.is_finite() || dev <= tol * 0.1 || (br.len() - 1) * k * 2 > 128 {
                    break (f, dev);
                }
                k *= 2;
            };
            worst = worst.max(dev);
            parts.push(f);
        }
        if worst > tol {
            self.note(de, format!("offset curve {de}: fitted within {:.3} mm (more than {OFFSET_TOL_MM})", worst * self.unit_mm));
        }
        // pieces that no longer meet at a corner: joined by straight lines, each over a sliver of the parameter
        let mut all: Vec<NurbsCurve> = Vec::new();
        for f in parts {
            if let Some(l) = all.last() {
                let (a, b) = (l.point(l.domain().1), f.point(f.domain().0));
                if a.distance(b) > 1e-9 * (1.0 + a.norm()) {
                    let t = f.domain().0;
                    let mut f = f;
                    let h = 1e-6 * (f.domain().1 - t);
                    f.knots.iter_mut().for_each(|k| if *k <= t { *k = t + h });
                    all.push(NurbsCurve::new(1, vec![t, t, t + h, t + h], vec![a, b], None)?);
                    all.push(f);
                    continue;
                }
            }
            all.push(f);
        }
        let mut o = if all.len() == 1 { all.remove(0) } else { join_exact(&all)? };
        let xf = self.transform(de, 0);
        o.points.iter_mut().for_each(|q| *q = xf.apply(*q));
        Ok(o)
    }

    /// The points of copious data (106): interpretation 1 (x, y pairs at a common z), 2 (x, y, z) or 3 (x, y, z and a
    /// vector).
    pub(super) fn copious106(&self, de: usize) -> Result<Vec<Vec3>, Error> {
        let p = self.p(de).ok_or_else(|| Error::Invalid(format!("entity {de} missing")))?;
        let (ip, n) = (int(pget(p, 1)), cnt(pget(p, 2)));
        let (at, step) = match ip {
            1 => (4, 2),
            2 => (3, 3),
            3 => (3, 6),
            _ => return Err(Error::Invalid(format!("copious data {de}: interpretation {ip}"))),
        };
        if n.checked_mul(step).and_then(|x| x.checked_add(at)).map_or(true, |x| x > p.len()) {
            return Err(bad_params());
        }
        let xf = self.transform(de, 0);
        let z = num(pget(p, 3));
        Ok((0..n)
            .map(|k| {
                let i = at + k * step;
                xf.apply(Vec3::new(num(&p[i]), num(&p[i + 1]), if ip == 1 { z } else { num(&p[i + 2]) }))
            })
            .collect())
    }

    /// A line through copious data's points (106), its parameter 0, 1, 2 ... at them.
    pub(super) fn polyline106(&self, de: usize) -> Result<NurbsCurve, Error> {
        let mut pts = self.copious106(de)?;
        if self.dirs.get(&de).map_or(false, |d| d.form == 63) && pts.len() > 2 && pts[0].distance(pts[pts.len() - 1]) > 1e-12 {
            pts.push(pts[0]); // a closed area
        }
        if pts.len() < 2 {
            return Err(Error::Invalid(format!("copious data {de} has no points")));
        }
        let n = pts.len() - 1;
        let mut k = vec![0.0; 2];
        k.extend((1..n).map(|i| i as f64));
        k.extend([n as f64; 2]);
        NurbsCurve::new(1, k, pts, None)
    }

    /// The curves a composite curve (102) is made of, in order, nested ones unfolded: (entity, the composite's own
    /// placements on top of the entity's).
    pub(super) fn composite_parts(&self, de: usize) -> Result<Vec<(usize, Xf)>, Error> {
        let mut out = Vec::new();
        let mut stack = vec![(de, Xf::ident(), 0usize)];
        while let Some((c, outer, depth)) = stack.pop() {
            if self.etype(c) != 102 {
                out.push((c, outer));
                if out.len() > 1_000_000 {
                    return Err(bad_params());
                }
                continue;
            }
            if depth > 16 {
                return Err(Error::Invalid("curve nesting too deep".into()));
            }
            let p = self.p(c).ok_or_else(|| Error::Invalid(format!("entity {c} missing")))?;
            let n = cnt(pget(p, 1));
            if n > p.len() {
                return Err(bad_params());
            }
            let own = self.transform(c, 0).then(&outer);
            for k in (0..n).rev() {
                stack.push((cnt(pget(p, 2 + k)), own, depth + 1));
            }
            if stack.len() > 1_000_000 {
                return Err(bad_params());
            }
        }
        Ok(out)
    }

    /// Composite curve (102) as one exact curve, with the map from its IGES parameter (the parts' ranges one after the
    /// other, from 0) to the curve's and its range.
    pub(super) fn composite102(&self, de: usize, depth: usize) -> Result<(NurbsCurve, PMap, (f64, f64)), Error> {
        if depth >= MAX_SURFACE_DEPTH {
            return Err(Error::Invalid("curve nesting too deep".into()));
        }
        let mut parts = Vec::new();
        let mut segs = Vec::new();
        let mut t = 0.0;
        for (c, outer) in self.composite_parts(de)? {
            if matches!(self.etype(c), 116 | 132) {
                continue; // a point between two curves
            }
            let (c, map, (a, b)) = self.exact_curve_at(c, depth + 1)?;
            if map.lin.is_some() || !map.segs.is_empty() || !(b > a) {
                return Err(Error::Invalid("composite curve nested in a composite curve's part".into()));
            }
            let mut c = crop_curve(&c, map.apply(a), map.apply(b));
            let shift = a - t;
            c.knots.iter_mut().for_each(|k| *k -= shift);
            c.points.iter_mut().for_each(|q| *q = outer.apply(*q));
            segs.push(Seg { t1: t + b - a, shift, arc: map.arc });
            t += b - a;
            parts.push(c);
        }
        if parts.is_empty() {
            return Err(Error::Invalid(format!("curve {de} is empty")));
        }
        let c = if parts.len() == 1 { parts.remove(0) } else { join_exact(&parts)? };
        Ok((c, PMap { lin: None, arc: None, segs }, (0.0, t)))
    }

    /// A free composite curve (102) as one curve when its parts meet (0.001 mm) with the same tangent (0.1 degree).
    pub(super) fn smooth102(&self, de: usize) -> Option<NurbsCurve> {
        let mut ends: Vec<(Vec3, Vec3, Vec3, Vec3)> = Vec::new();
        for (c, outer) in self.composite_parts(de).ok()? {
            if matches!(self.etype(c), 116 | 132) {
                continue;
            }
            let (c, map, (a, b)) = self.exact_curve_at(c, 1).ok()?;
            let (a, b) = (map.apply(a), map.apply(b));
            let at = |t: f64| {
                let d = c.derivatives(t, 1);
                let p = outer.apply(d[0]);
                (p, (outer.apply(d[0] + d[1]) - p).normalized(1e-300))
            };
            let ((p, dp), (q, dq)) = (at(a), at(b));
            ends.push((p, dp?, q, dq?));
        }
        let tol = 1e-3 / self.unit_mm.max(1e-12);
        let smooth = ends.windows(2).all(|w| w[0].2.distance(w[1].0) <= tol && w[0].3.dot(w[1].1) >= 0.1f64.to_radians().cos());
        (ends.len() > 1 && smooth).then(|| self.composite102(de, 0).ok().map(|r| r.0)).flatten()
    }

    /// A face on a surface without parameters of its own in the file (190 - 198): bounded by the model-space curves of
    /// its boundaries, which are projected onto it.
    pub(super) fn analytic_bounded(&self, sptr: usize, loops3: &[Vec<Vec3>], has_outer: bool) -> Result<(NurbsSurface, Vec<Vec<(f64, f64)>>, bool), Error> {
        let a = self.analytic_surface(sptr)?;
        let loops3: Vec<Vec<Vec3>> = loops3.iter().filter(|l| l.len() >= 3).cloned().collect();
        let surf = crate::analytic::bounded(&a, if has_outer { &loops3 } else { &[] })
            .or_else(|_| crate::analytic::bounded(&a, &loops3))?;
        let loops = project_loops(&surf, &loops3, has_outer);
        let natural = !has_outer && loops.len() == 1;
        Ok((surf, loops, natural))
    }

    /// A B-rep face on a surface whose file parameters are not the NURBS' own (108, 120, 122, offsets of these): the
    /// edges' model curves projected.
    pub(super) fn brep_projected(&self, p: &[String], sptr: usize, n: usize, has_outer: bool) -> Result<(NurbsSurface, Vec<Vec<(f64, f64)>>, bool), Error> {
        let mut loops3 = Vec::new();
        for k in 0..n {
            let l = self.brep_loop_points(cnt(pget(p, 4 + k)))?;
            if l.len() >= 3 {
                loops3.push(l);
            }
        }
        let surf = if self.etype(sptr) == 108 {
            let all: Vec<Vec3> = loops3.iter().flatten().copied().collect();
            self.plane108(sptr, &all)?
        } else {
            self.surface_window(sptr, None, 0)?.0
        };
        let loops = project_loops(&surf, &loops3, has_outer);
        let natural = !has_outer && loops.len() == 1;
        Ok((surf, loops, natural))
    }

    /// Entities of `etypes` that nothing read, as one line per type for the warnings.
    pub(super) fn unread(&self, skipped: &[(i64, usize)]) -> Vec<String> {
        let mut by: std::collections::BTreeMap<i64, (usize, usize)> = Default::default();
        for &(t, de) in skipped {
            let e = by.entry(t).or_insert((0, de));
            e.0 += 1;
        }
        by.into_iter().map(|(t, (n, de))| format!("{} {t}: {n} not read (first: {de})", geometry_name(t).unwrap_or("entity type"))).collect()
    }
}

/// Model-space loops projected onto a surface, in (u, v); the natural boundary first when the file names no outer loop.
fn project_loops(surf: &NurbsSurface, loops3: &[Vec<Vec3>], has_outer: bool) -> Vec<Vec<(f64, f64)>> {
    let proj = Projector::new(surf);
    let mut loops = Vec::new();
    if !has_outer {
        loops.push(natural_loop(surf));
    }
    for l in loops3 {
        let mut uv: Vec<(f64, f64)> = Vec::new();
        let mut guess = None;
        for q in l {
            let x = proj.project(*q, guess);
            guess = Some(x);
            push_unique(&mut uv, x);
        }
        if uv.len() > 1 && uv[0] == uv[uv.len() - 1] {
            uv.pop();
        }
        loops.push(uv);
    }
    crate::analytic::seam_loops(surf, loops)
}

/// Geometry that stands by itself and is not read (solids given by their building blocks, flashes ...).
pub(super) fn geometry_name(t: i64) -> Option<&'static str> {
    Some(match t {
        106 => "copious data",
        108 => "unbounded plane",
        125 => "flash",
        140 => "offset surface",
        150 => "block",
        152 => "right angular wedge",
        154 => "right circular cylinder",
        156 => "right circular cone frustum",
        158 => "sphere",
        160 => "torus",
        162 => "solid of revolution",
        164 => "solid of linear extrusion",
        168 => "ellipsoid",
        180 => "Boolean tree",
        182 => "selected component",
        184 => "solid assembly",
        190 | 192 | 194 | 196 | 198 => "unbounded analytic surface",
        430 => "solid instance",
        _ => return None,
    })
}
