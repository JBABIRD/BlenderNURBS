// SPDX-License-Identifier: Apache-2.0
//! Surface Fillet between two sets of surfaces (Alias: Surface Fillet with several surfaces picked
//! for each side), with the section types G1 Circular, G1 Tangent, G2 and G3 Curvature and Alias'
//! Explicit Control (degree along and across, spans along) and Surface Type (one surface, one per
//! pair of input surfaces, or Bezier surfaces: one per span).
//!
//! The ball rolls along every pair (surface of set A, surface of set B) on the inputs extended
//! beyond their edges. A pair counts where both contacts lie on the original surfaces and the ball
//! does not cut into another input; the pieces of the pairs are joined into chains where they meet
//! (a contact passes from one input to its neighbour). At the ends of a chain the fillet runs out to
//! the edges of the inputs as with two surfaces: each end runs from the edge of the A surface to the
//! edge of the B surface. A chain is fitted as one surface (knots at the joins), then split at the
//! joins (Multiple) or at every knot (Bezier).

use crate::build::{extend_open, ball_radius_for_center, fillet_core_ex, outside, shape_mid_radius, unit_normal, Section, FILLET_TOL_PER_RADIUS};
use crate::diagnose::{inside_loops, Loops};
use crate::iges_read::project_uv;
use crate::ops::{closed_directions, fit_curve_knots, project_wrap, seam_ends, surface_split, surface_to_bezier};
use crate::surface::NurbsSurface;
use crate::vec3::Vec3;
use crate::Error;

/// Alias' Surface Type of the result.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum FilletSurfaceType {
    /// One surface per chain.
    Single,
    /// One surface per pair of input surfaces (Alias default).
    Multiple,
    /// One single-span (Bezier) surface per span along.
    Bezier,
}

/// Options of [`fillet_sets`].
#[derive(Clone, Debug)]
pub struct FilletOptions {
    pub section: Section,
    /// Ball radius, or the radius of curvature in the middle of the section when `center` is set
    /// (G1 Tangent / G2 / G3 with Specify = Center Radius).
    pub radius: f64,
    pub center: bool,
    /// Degree along the fillet (Alias' U degree).
    pub degree_along: usize,
    /// Degree across (Alias' V degree); 0 or less than the section needs = the section's degree.
    pub degree_across: usize,
    /// Spans along each piece; 0 = the fewest within `tol`.
    pub spans_along: usize,
    pub max_spans: usize,
    /// Fit tolerance; 0 = 0.001 x radius.
    pub tol: f64,
    pub surface_type: FilletSurfaceType,
    /// Trim loops (uv) of the inputs of set A / set B, by index; missing or empty = untrimmed. A contact
    /// counts only inside its surface's trim (Alias: the fillet runs to the trimmed edges).
    pub trims_a: Vec<Loops>,
    pub trims_b: Vec<Loops>,
}

impl Default for FilletOptions {
    fn default() -> Self {
        FilletOptions {
            section: Section::Circular,
            radius: 10.0,
            center: false,
            degree_along: 5,
            degree_across: 0,
            spans_along: 0,
            max_spans: 24,
            tol: 0.0,
            surface_type: FilletSurfaceType::Multiple,
            trims_a: Vec::new(),
            trims_b: Vec::new(),
        }
    }
}

/// One fillet surface of the result: its chain, and the contact polylines (uv) on the inputs it
/// touches: (on set A?, index in its set, polyline).
#[derive(Clone, Debug)]
pub struct FilletPiece {
    pub surface: NurbsSurface,
    pub chain: usize,
    pub contacts: Vec<(bool, usize, Vec<(f64, f64)>)>,
}

/// A pair's ball fillet on the extended inputs, and the part of it that counts.
struct Raw {
    i: usize,
    j: usize,
    f: NurbsSurface,
    t0: f64,
    t1: f64,
}

fn at(f: &NurbsSurface, s: f64, t: f64) -> Vec3 {
    let (u0, u1) = f.domain_u();
    let (v0, v1) = f.domain_v();
    f.point(u0 + (u1 - u0) * s, v0 + (v1 - v0) * t)
}

/// An input surface with its trim (empty loops: untrimmed).
#[derive(Clone, Copy)]
struct Face<'a> {
    s: &'a NurbsSurface,
    loops: &'a [Vec<(f64, f64)>],
}

impl Face<'_> {
    /// Does point `p` (on or near the surface) lie on the face: inside the natural edges and the trim?
    fn holds(&self, p: Vec3) -> bool {
        if outside(self.s, p) {
            return false;
        }
        if self.loops.iter().all(|l| l.len() < 3) {
            return true;
        }
        inside_loops(&self.loops.to_vec(), project_uv(self.s, p, None))
    }
}

fn faces<'a>(srfs: &'a [NurbsSurface], trims: &'a [Loops]) -> Vec<Face<'a>> {
    srfs.iter()
        .enumerate()
        .map(|(k, s)| Face { s, loops: trims.get(k).map(|l| l.as_slice()).unwrap_or(&[]) })
        .collect()
}

fn bisect(ok: &dyn Fn(f64) -> bool, mut good: f64, mut bad: f64) -> f64 {
    for _ in 0..50 {
        let m = 0.5 * (good + bad);
        if ok(m) {
            good = m
        } else {
            bad = m
        }
    }
    good
}

/// The longest run of `f` (normalized along) where both contacts lie on `a` and `b`.
fn valid_run(f: &NurbsSurface, a: Face, b: Face) -> Option<(f64, f64)> {
    let ok = |t: f64| a.holds(at(f, 0.0, t)) && b.holds(at(f, 1.0, t));
    let n = 120usize;
    let ts: Vec<f64> = (0..=n).map(|k| k as f64 / n as f64).collect();
    let flags: Vec<bool> = ts.iter().map(|&t| ok(t)).collect();
    let mut best: Option<(usize, usize)> = None;
    let mut k = 0;
    while k <= n {
        if flags[k] {
            let s = k;
            while k < n && flags[k + 1] {
                k += 1;
            }
            if k > s && best.is_none_or(|(a0, a1)| k - s > a1 - a0) {
                best = Some((s, k));
            }
        }
        k += 1;
    }
    let (k0, k1) = best?;
    let t0 = if k0 == 0 { 0.0 } else { bisect(&ok, ts[k0], ts[k0 - 1]) };
    let t1 = if k1 == n { 1.0 } else { bisect(&ok, ts[k1], ts[k1 + 1]) };
    (t1 > t0).then_some((t0, t1))
}

/// Where the contact on side `s01` (0 = A at u0, 1 = B at u1) leaves its surface, going from `from`
/// toward `to` (normalized along); `to` when it stays on.
fn leave(f: &NurbsSurface, srf: Face, s01: f64, from: f64, to: f64) -> f64 {
    let inside = |t: f64| srf.holds(at(f, s01, t));
    let n = 100;
    let mut last = from;
    for k in 1..=n {
        let t = from + (to - from) * k as f64 / n as f64;
        if !inside(t) {
            return bisect(&inside, last, t);
        }
        last = t;
    }
    to
}

/// Fillet between the surface sets `a` and `b`; `sides_a[i]` / `sides_b[j]` (+1 / -1) choose the
/// side of each surface (along its normal) the ball rolls on.
pub fn fillet_sets(a: &[NurbsSurface], b: &[NurbsSurface], sides_a: &[f64], sides_b: &[f64], o: &FilletOptions) -> Result<Vec<FilletPiece>, Error> {
    if a.is_empty() || b.is_empty() || sides_a.len() != a.len() || sides_b.len() != b.len() {
        return Err(Error::Invalid("fillet: give at least one surface on each side".into()));
    }
    let (fa, fb) = (faces(a, &o.trims_a), faces(b, &o.trims_b));
    let shaped = !matches!(o.section, Section::Circular);
    let tol = if o.tol > 0.0 { o.tol } else { FILLET_TOL_PER_RADIUS * o.radius };
    // the ball radius: with Center Radius from the corner angle in the middle (as G1 Tangent)
    let rho = if shaped && o.center {
        let raws = pieces(&fa, &fb, sides_a, sides_b, o.radius, &Section::Circular, tol, 5)?;
        let r = raws
            .iter()
            .max_by(|x, y| (x.t1 - x.t0).total_cmp(&(y.t1 - y.t0)))
            .ok_or_else(|| Error::Invalid("the ball does not fit between the surfaces (try the other sides)".into()))?;
        let tm = 0.5 * (r.t0 + r.t1);
        let (pa, pm, pb) = (at(&r.f, 0.0, tm), at(&r.f, 0.5, tm), at(&r.f, 1.0, tm));
        let chord = pb.distance(pa);
        let sag = pm.distance((pa + pb) * 0.5);
        let phi = 4.0 * (2.0 * sag / chord.max(1e-300)).atan();
        if !(phi > 1e-3 && phi < std::f64::consts::PI - 1e-3) {
            return Err(Error::Invalid("the surfaces meet almost tangentially: no fillet with this section".into()));
        }
        let theta = std::f64::consts::PI - phi;
        let shape = o.section.shape(theta).unwrap();
        let d = o.radius / shape_mid_radius(&shape, theta);
        let planar = d / (phi / 2.0).tan();
        // on curved inputs the section's own middle radius (Alias 2027.1): solved at the middle station
        ball_radius_for_center(fa[r.i].s, fb[r.j].s, &o.section, o.radius, (pa + pb) * 0.5, planar).unwrap_or(planar)
    } else {
        o.radius
    };
    let raws = pieces(&fa, &fb, sides_a, sides_b, rho, &o.section, tol, 5)?;
    if raws.is_empty() {
        return Err(Error::Invalid("the ball does not fit between the surfaces (try the other sides)".into()));
    }
    // join the pieces into chains: an end meets another piece's end where both contacts coincide
    let end_pts = |r: &Raw, e: usize| {
        let t = if e == 0 { r.t0 } else { r.t1 };
        (at(&r.f, 0.0, t), at(&r.f, 1.0, t))
    };
    let near = 0.05 * rho;
    let mut link: Vec<[Option<(usize, usize)>; 2]> = vec![[None, None]; raws.len()];
    for p in 0..raws.len() {
        for e in 0..2 {
            let (pa, pb) = end_pts(&raws[p], e);
            let mut best: Option<(f64, usize, usize)> = None;
            for q in 0..raws.len() {
                if q == p {
                    continue;
                }
                for e2 in 0..2 {
                    let (qa, qb) = end_pts(&raws[q], e2);
                    let d = pa.distance(qa) + pb.distance(qb);
                    if d < near && best.is_none_or(|x| d < x.0) {
                        best = Some((d, q, e2));
                    }
                }
            }
            link[p][e] = best.map(|x| (x.1, x.2));
        }
    }
    // walk the chains from their free ends (then any closed loops)
    let mut used = vec![false; raws.len()];
    let mut chains: Vec<Vec<(usize, bool)>> = Vec::new(); // (piece, reversed)
    let mut starts: Vec<(usize, usize)> = Vec::new();
    for p in 0..raws.len() {
        for e in 0..2 {
            if link[p][e].is_none() {
                starts.push((p, e));
            }
        }
    }
    for p in 0..raws.len() {
        starts.push((p, 0));
    }
    for (p, e) in starts {
        if used[p] {
            continue;
        }
        let mut chain = Vec::new();
        let (mut cur, mut enter) = (p, e);
        loop {
            used[cur] = true;
            chain.push((cur, enter == 1));
            let exit = 1 - enter;
            match link[cur][exit] {
                Some((q, e2)) if !used[q] => {
                    cur = q;
                    enter = e2;
                }
                _ => break,
            }
        }
        chains.push(chain);
    }
    let du = o.degree_across.max(o.section.degree()).min(9);
    let dv = o.degree_along.clamp(1, 9);
    let mut out = Vec::new();
    for (ci, chain) in chains.iter().enumerate() {
        // a chain that runs back into its start (round a pipe of several surfaces) has no free ends
        let ((first, rev0), (last, rev1)) = (chain[0], chain[chain.len() - 1]);
        let ring = chain.len() > 1 && link[last][if rev1 { 0 } else { 1 }] == Some((first, if rev0 { 1 } else { 0 }));
        out.extend(fit_chain(a, b, &raws, chain, ring, ci, du, dv, tol, o)?);
    }
    Ok(out)
}

/// The usable piece of every pair's ball fillet (on the extended inputs).
#[allow(clippy::too_many_arguments)]
fn pieces(fa: &[Face], fb: &[Face], sides_a: &[f64], sides_b: &[f64], rho: f64, section: &Section, tol: f64, deg: usize) -> Result<Vec<Raw>, Error> {
    let ext = |f: &Face| extend_open(f.s, 2.0 * rho).unwrap_or_else(|_| f.s.clone());
    let ae: Vec<NurbsSurface> = fa.iter().map(ext).collect();
    let be: Vec<NurbsSurface> = fb.iter().map(ext).collect();
    let (a, b): (Vec<&NurbsSurface>, Vec<&NurbsSurface>) = (fa.iter().map(|f| f.s).collect(), fb.iter().map(|f| f.s).collect());
    let mut out = Vec::new();
    for i in 0..a.len() {
        for j in 0..b.len() {
            let Ok((f, _, _)) = fillet_core_ex(&ae[i], &be[j], rho, sides_a[i], sides_b[j], tol, 1, section, deg, Some(&|p, q| fa[i].holds(p) && fb[j].holds(q))) else { continue };
            let Some((t0, t1)) = valid_run(&f, fa[i], fb[j]) else { continue };
            // the ball must not cut into another input (in the middle of the piece)
            let tm = 0.5 * (t0 + t1);
            let pa = at(&f, 0.0, tm);
            let (u, v) = project_uv(a[i], pa, None);
            let Some(n) = unit_normal(a[i], u, v) else { continue };
            let c = pa + n * (rho * sides_a[i]);
            // (a part trimmed away does not count)
            let cuts = fa
                .iter()
                .enumerate()
                .filter(|&(k, _)| k != i)
                .map(|(_, s)| s)
                .chain(fb.iter().enumerate().filter(|&(k, _)| k != j).map(|(_, s)| s))
                .any(|face| {
                    let (u, v) = project_uv(face.s, c, None);
                    let q = face.s.point(u, v);
                    q.distance(c) < rho * (1.0 - 1e-3) && face.holds(q)
                });
            if !cuts {
                out.push(Raw { i, j, f, t0, t1 });
            }
        }
    }
    Ok(out)
}

/// Fit one chain of pieces as one surface with knots at the joins, then split it as asked.
#[allow(clippy::too_many_arguments)]
fn fit_chain(a: &[NurbsSurface], b: &[NurbsSurface], raws: &[Raw], chain: &[(usize, bool)], ring: bool, ci: usize, du: usize, dv: usize, tol: f64, o: &FilletOptions) -> Result<Vec<FilletPiece>, Error> {
    let rows = 21usize;
    let np = chain.len();
    let (fa, fb) = (faces(a, &o.trims_a), faces(b, &o.trims_b));
    // end lines of each piece in its own along parameter: (t on A at s = 0, t on B at s = 1)
    let mut lines: Vec<((f64, f64), (f64, f64))> = Vec::with_capacity(np);
    for (k, &(p, rev)) in chain.iter().enumerate() {
        let r = &raws[p];
        let (ts, te) = if rev { (r.t1, r.t0) } else { (r.t0, r.t1) };
        let outer_end = |t: f64, beyond: f64| (leave(&r.f, fa[r.i], 0.0, t, beyond), leave(&r.f, fb[r.j], 1.0, t, beyond));
        let start = if k == 0 && !ring { outer_end(ts, if rev { 1.0 } else { 0.0 }) } else { (ts, ts) };
        let end = if k + 1 == np && !ring { outer_end(te, if rev { 0.0 } else { 1.0 }) } else { (te, te) };
        lines.push((start, end));
    }
    let tp = |l: (f64, f64), s: f64| l.0 + (l.1 - l.0) * s;
    let sample = |k: usize, s: f64, w: f64| {
        let r = &raws[chain[k].0];
        let (st, en) = lines[k];
        let (t0, t1) = (tp(st, s), tp(en, s));
        at(&r.f, s, t0 + (t1 - t0) * w)
    };
    // length of each piece along its middle, for the parameters and the sample density
    let lens: Vec<f64> = (0..np)
        .map(|k| (1..=40).map(|m| sample(k, 0.5, m as f64 / 40.0).distance(sample(k, 0.5, (m - 1) as f64 / 40.0))).sum::<f64>().max(1e-300))
        .collect();
    let total: f64 = lens.iter().sum();
    let mut bounds = vec![0.0];
    for l in &lens {
        let last = *bounds.last().unwrap();
        bounds.push(last + l / total);
    }
    *bounds.last_mut().unwrap() = 1.0;
    let cols_of: Vec<usize> = lens.iter().map(|l| ((l / total * 121.0 * np as f64).round() as usize).clamp(31, 361)).collect();
    // the grid: piece by piece, the join columns shared (averaged)
    let mut tv: Vec<f64> = Vec::new();
    let mut colpts: Vec<Vec<Vec3>> = Vec::new(); // per column, the rows
    for k in 0..np {
        let nc = cols_of[k];
        for c in 0..nc {
            let w = c as f64 / (nc - 1) as f64;
            let col: Vec<Vec3> = (0..rows).map(|i| sample(k, i as f64 / (rows - 1) as f64, w)).collect();
            if c == 0 && k > 0 {
                let prev = colpts.last_mut().unwrap();
                for (x, y) in prev.iter_mut().zip(&col) {
                    *x = (*x + *y) * 0.5;
                }
                continue;
            }
            tv.push(bounds[k] + (bounds[k + 1] - bounds[k]) * w);
            colpts.push(col);
        }
    }
    let tu: Vec<f64> = (0..rows).map(|i| i as f64 / (rows - 1) as f64).collect();
    let knots_for = |spans: &[usize]| {
        let mut kv = vec![0.0; dv + 1];
        for k in 0..np {
            for m in 0..spans[k] {
                if k == 0 && m == 0 {
                    continue;
                }
                kv.push(bounds[k] + (bounds[k + 1] - bounds[k]) * m as f64 / spans[k] as f64);
            }
        }
        kv.extend(std::iter::repeat_n(1.0, dv + 1));
        kv
    };
    let fit = |spans: &[usize]| -> Result<NurbsSurface, Error> {
        let kv = knots_for(spans);
        // along each row, then across each CV column (1 span across: Bezier sections)
        let mut along: Vec<Vec<Vec3>> = Vec::with_capacity(rows);
        for i in 0..rows {
            let pts: Vec<Vec3> = colpts.iter().map(|c| c[i]).collect();
            along.push(fit_curve_knots(&pts, dv, kv.clone(), &tv)?.points);
        }
        let nv = along[0].len();
        let mut ku = vec![0.0; du + 1];
        ku.extend(std::iter::repeat_n(1.0, du + 1));
        let mut cvs = vec![Vec3::ZERO; (du + 1) * nv];
        for jv in 0..nv {
            let col: Vec<Vec3> = (0..rows).map(|i| along[i][jv]).collect();
            let c = fit_curve_knots(&col, du, ku.clone(), &tu)?;
            for iu in 0..=du {
                cvs[iu * nv + jv] = c.points[iu];
            }
        }
        NurbsSurface::new(du, dv, ku, kv, du + 1, nv, cvs, None)
    };
    let dev_of = |g: &NurbsSurface, k: usize| -> f64 {
        let mut dev: f64 = 0.0;
        for (jc, &t) in tv.iter().enumerate() {
            if t < bounds[k] - 1e-12 || t > bounds[k + 1] + 1e-12 {
                continue;
            }
            for i in (0..rows).step_by(2) {
                dev = dev.max(g.point(tu[i], t).distance(colpts[jc][i]));
            }
        }
        dev
    };
    let max_sp = |k: usize| ((cols_of[k] - 1) / 2).clamp(1, o.max_spans.max(1));
    let mut spans: Vec<usize> = (0..np).map(|k| if o.spans_along > 0 { o.spans_along.min(max_sp(k)) } else { 1 }).collect();
    let mut g = fit(&spans)?;
    if o.spans_along == 0 {
        for _ in 0..64 {
            let mut more = false;
            for k in 0..np {
                if spans[k] < max_sp(k) && dev_of(&g, k) > tol {
                    spans[k] += 1;
                    more = true;
                }
            }
            if !more {
                break;
            }
            g = fit(&spans)?;
        }
    }
    // the contact polylines of each piece on its inputs
    let mut contacts_of: Vec<Vec<(bool, usize, Vec<(f64, f64)>)>> = Vec::with_capacity(np);
    for k in 0..np {
        let r = &raws[chain[k].0];
        let poly = |srf: &NurbsSurface, s: f64| -> Vec<(f64, f64)> {
            let mut guess = None;
            let closed = closed_directions(srf);
            let mut line: Vec<(f64, f64)> = (0..=60)
                .map(|m| {
                    let uv = project_wrap(srf, sample(k, s, m as f64 / 60.0), guess, closed);
                    guess = Some(uv);
                    uv
                })
                .collect();
            seam_ends(srf, &mut line, closed);
            line
        };
        contacts_of.push(vec![(true, r.i, poly(&a[r.i], 0.0)), (false, r.j, poly(&b[r.j], 1.0))]);
    }
    let mut out = Vec::new();
    match o.surface_type {
        FilletSurfaceType::Single => {
            out.push(FilletPiece { surface: g, chain: ci, contacts: contacts_of.into_iter().flatten().collect() });
        }
        FilletSurfaceType::Multiple | FilletSurfaceType::Bezier => {
            let mut rest = g;
            let mut done = 0.0;
            let mut parts = Vec::with_capacity(np);
            for k in 0..np {
                if k + 1 == np {
                    parts.push(rest.clone());
                    break;
                }
                let local = (bounds[k + 1] - done) / (1.0 - done);
                let (x, y) = surface_split(&rest, false, local)?;
                parts.push(x);
                rest = y;
                done = bounds[k + 1];
            }
            for (k, part) in parts.into_iter().enumerate() {
                if o.surface_type == FilletSurfaceType::Multiple {
                    out.push(FilletPiece { surface: part, chain: ci, contacts: contacts_of[k].clone() });
                } else {
                    // only along: across the sections are single spans already
                    for (m, bz) in surface_to_bezier(&part)?.into_iter().enumerate() {
                        let contacts = if m == 0 { contacts_of[k].clone() } else { Vec::new() };
                        out.push(FilletPiece { surface: bz, chain: ci, contacts });
                    }
                }
            }
        }
    }
    Ok(out)
}
