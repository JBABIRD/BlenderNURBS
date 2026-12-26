// SPDX-License-Identifier: Apache-2.0
//! Align: move the first control-point rows of a "slave" curve or surface so it
//! meets a "master" with G0, G1, G2 or G3 continuity.
//!
//! Method: geometric continuity of order k means the slave's derivatives at the
//! joint equal those of a reparameterised master. With master derivatives
//! m1, m2, m3 and shape parameters b1 > 0, b2, b3 (the "beta constraints"):
//!
//!   s1 = b1 m1
//!   s2 = b1^2 m2 + b2 m1
//!   s3 = b1^3 m3 + 3 b1 b2 m2 + b3 m1
//!
//! At a clamped start the k-th derivative depends only on the first k+1
//! control points, and linearly on the (k+1)-th, so the rows are solved one
//! after another. Defaults for b1, b2, b3 keep the slave's own tangent length
//! and tangential components, which disturbs its shape least. For curves the
//! tangential components are taken along the slave's own end tangent, as Alias
//! does (alias_check/ALIGN_CURVE_2027.md); surfaces use the master's tangents.

use crate::basis::{clamped_end, clamped_start};
use crate::continuity::{End, Level};
use crate::curve::NurbsCurve;
use crate::surface::{Edge, NurbsSurface};
use crate::{Error, Vec3};

#[derive(Clone, Copy, Debug)]
pub struct AlignOptions {
    /// Target continuity (G0..G3).
    pub continuity: Level,
    /// Multiplier on the default b1 (1.0 keeps the slave's tangent length).
    pub tangent_scale: f64,
    /// Explicit b2; `None` keeps the slave's tangential second-derivative component.
    pub beta2: Option<f64>,
    /// Explicit b3; `None` keeps the slave's tangential third-derivative component.
    pub beta3: Option<f64>,
}

impl Default for AlignOptions {
    fn default() -> Self {
        AlignOptions { continuity: Level::G2, tangent_scale: 1.0, beta2: None, beta3: None }
    }
}

#[derive(Clone, Debug)]
pub struct AlignResult<T> {
    pub result: T,
    /// The b1, b2, b3 actually used (unused entries are 0).
    pub betas: [f64; 3],
    /// True when the slave has too few control rows to keep its far end untouched.
    pub far_end_affected: bool,
}

/// k-th derivative at the clamped start, from the first k+1 control points.
pub(crate) fn start_derivative(points: &[Vec3], knots: &[f64], p: usize, k: usize) -> Result<Vec3, Error> {
    let mut q: Vec<Vec3> = points[..=k].to_vec();
    for m in 1..=k {
        let mut next = Vec::with_capacity(q.len() - 1);
        for i in 0..q.len() - 1 {
            let den = knots[i + p + 1] - knots[i + m];
            if den <= 0.0 {
                return Err(Error::Invalid("degenerate knot spacing at the joint".into()));
            }
            next.push((q[i + 1] - q[i]) * ((p - m + 1) as f64 / den));
        }
        q = next;
    }
    Ok(q[0])
}

/// Solve control points 0..=k of a clamped-start control polygon so that its
/// derivatives at the start equal `targets[0..=k]` (targets[0] is the point).
pub(crate) fn solve_start_rows(points: &mut [Vec3], knots: &[f64], p: usize, targets: &[Vec3]) -> Result<(), Error> {
    points[0] = targets[0];
    for k in 1..targets.len() {
        let saved = points[k];
        points[k] = Vec3::ZERO;
        let r = start_derivative(points, knots, p, k)?;
        points[k] = Vec3::new(1.0, 0.0, 0.0);
        let c = (start_derivative(points, knots, p, k)? - r).x;
        if c.abs() < 1e-300 {
            points[k] = saved;
            return Err(Error::Invalid("joint row cannot be solved".into()));
        }
        points[k] = (targets[k] - r) / c;
    }
    Ok(())
}

fn beta_targets(m: &[Vec3], b: [f64; 3], k: usize) -> Vec<Vec3> {
    let [b1, b2, b3] = b;
    let mut t = vec![m[0]];
    if k >= 1 {
        t.push(m[1] * b1);
    }
    if k >= 2 {
        t.push(m[2] * (b1 * b1) + m[1] * b2);
    }
    if k >= 3 {
        t.push(m[3] * (b1 * b1 * b1) + m[2] * (3.0 * b1 * b2) + m[1] * b3);
    }
    t
}

fn check_order(continuity: Level) -> Result<usize, Error> {
    continuity.order().ok_or_else(|| Error::Invalid("choose G0, G1, G2 or G3".into()))
}

/// Least-squares betas over a set of (master derivs, slave derivs) pairs.
fn default_betas(pairs: &[(Vec<Vec3>, Vec<Vec3>)], k: usize, opts: &AlignOptions) -> Result<[f64; 3], Error> {
    let mut b = [0.0; 3];
    if k == 0 {
        return Ok(b);
    }
    let m1sq: f64 = pairs.iter().map(|(m, _)| m[1].norm2()).sum();
    if m1sq < 1e-300 {
        return Err(Error::Invalid("master has no tangent at the joint".into()));
    }
    let m1n: f64 = pairs.iter().map(|(m, _)| m[1].norm()).sum();
    let s1n: f64 = pairs.iter().map(|(_, s)| s[1].norm()).sum();
    if !(opts.tangent_scale > 0.0) {
        return Err(Error::Invalid("tangent scale must be positive".into()));
    }
    b[0] = if s1n > 0.0 { s1n / m1n } else { 1.0 } * opts.tangent_scale;
    if k >= 2 {
        b[1] = match opts.beta2 {
            Some(v) => v,
            None => pairs.iter().map(|(m, s)| (s[2] - m[2] * (b[0] * b[0])).dot(m[1])).sum::<f64>() / m1sq,
        };
    }
    if k >= 3 {
        b[2] = match opts.beta3 {
            Some(v) => v,
            None => {
                pairs
                    .iter()
                    .map(|(m, s)| (s[3] - m[3] * b[0].powi(3) - m[2] * (3.0 * b[0] * b[1])).dot(m[1]))
                    .sum::<f64>()
                    / m1sq
            }
        };
    }
    Ok(b)
}

/// Betas for a curve, as Alias 2027 (alias_check/ALIGN_CURVE_2027.md): b1 keeps the slave's tangent length;
/// b2 and b3 keep the slave's second and third derivative components along its OWN original end tangent
/// (so every moved CV keeps its distance along the tangent from the end point, now measured along the
/// master's tangent). Only the components across the tangent change.
fn slave_frame_betas(m: &[Vec3], s: &[Vec3], k: usize, opts: &AlignOptions) -> Result<[f64; 3], Error> {
    let mut b = [0.0; 3];
    if k == 0 {
        return Ok(b);
    }
    let m1n = m[1].norm();
    if m1n < 1e-150 {
        return Err(Error::Invalid("master has no tangent at the joint".into()));
    }
    let s1n = s[1].norm();
    if s1n < 1e-150 {
        return default_betas(&[(m.to_vec(), s.to_vec())], k, opts);
    }
    if !(opts.tangent_scale > 0.0) {
        return Err(Error::Invalid("tangent scale must be positive".into()));
    }
    let tm = m[1] / m1n;
    let ts = s[1] / s1n;
    b[0] = s1n / m1n * opts.tangent_scale;
    if k >= 2 {
        b[1] = match opts.beta2 {
            Some(v) => v,
            None => (s[2].dot(ts) - m[2].dot(tm) * (b[0] * b[0])) / m1n,
        };
    }
    if k >= 3 {
        b[2] = match opts.beta3 {
            Some(v) => v,
            None => (s[3].dot(ts) - (m[3] * b[0].powi(3) + m[2] * (3.0 * b[0] * b[1])).dot(tm)) / m1n,
        };
    }
    Ok(b)
}

pub(crate) fn check_slave(degree: usize, count: usize, knots: &[f64], rational: bool, k: usize) -> Result<bool, Error> {
    if rational {
        return Err(Error::Invalid("the slave must be non-rational (all weights 1)".into()));
    }
    if !clamped_start(knots, degree) {
        return Err(Error::Invalid("the slave's knot vector must be clamped at the joint".into()));
    }
    if degree < k {
        return Err(Error::Invalid(format!("G{k} needs slave degree >= {k} across the joint, it is {degree}")));
    }
    if count < k + 1 {
        return Err(Error::Invalid("the slave has too few control rows".into()));
    }
    Ok(count < 2 * (k + 1))
}

/// Both surfaces with the same degree and knot vector along u, on [0, 1]: the lower degree raised
/// (exact), the knots of each inserted into the other (shape kept).
fn compatible_u(m: &NurbsSurface, s: &NurbsSurface) -> Result<(NurbsSurface, NurbsSurface), Error> {
    use crate::degree::surface_with_degree;
    use crate::ops::{surface_from_lines, surface_lines};
    fn unit(x: &NurbsSurface) -> NurbsSurface {
        let mut y = x.clone();
        let (a, b) = x.domain_u();
        let d = if b > a { b - a } else { 1.0 };
        y.knots_u = x.knots_u.iter().map(|k| (k - a) / d).collect();
        y
    }
    let (mut m, mut s) = (unit(m), unit(s));
    let p = m.degree_u.max(s.degree_u);
    if m.degree_u < p {
        m = unit(&surface_with_degree(&m, true, p)?.0);
    }
    if s.degree_u < p {
        s = unit(&surface_with_degree(&s, true, p)?.0);
    }
    // interior knots with multiplicities, values within 1e-10 taken as the same knot
    fn interior(k: &[f64], p: usize) -> Vec<(f64, usize)> {
        let mut out: Vec<(f64, usize)> = Vec::new();
        for &x in &k[p + 1..k.len() - p - 1] {
            match out.last_mut() {
                Some((v, n)) if (x - *v).abs() <= 1e-10 => *n += 1,
                _ => out.push((x, 1)),
            }
        }
        out
    }
    fn refine(x: &NurbsSurface, want: &[(f64, usize)]) -> Result<NurbsSurface, Error> {
        let have = interior(&x.knots_u, x.degree_u);
        let mut lines = surface_lines(x, true);
        for &(v, n) in want {
            let got = have.iter().find(|(h, _)| (h - v).abs() <= 1e-10);
            let (val, cur) = match got {
                Some(&(h, c)) => (h, c),
                None => (v, 0),
            };
            if n > cur {
                lines = lines.iter().map(|l| l.insert_knot(val, n - cur)).collect::<Result<_, _>>()?;
            }
        }
        surface_from_lines(&lines, true, x)
    }
    let km = interior(&m.knots_u, p);
    let ks = interior(&s.knots_u, p);
    let mut all: Vec<(f64, usize)> = km.clone();
    for &(v, n) in &ks {
        match all.iter_mut().find(|(h, _)| (*h - v).abs() <= 1e-10) {
            Some(e) => e.1 = e.1.max(n),
            None => all.push((v, n)),
        }
    }
    all.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap());
    let m = refine(&m, &all)?;
    let mut s = refine(&s, &all)?;
    if s.knots_u.len() == m.knots_u.len() {
        s.knots_u = m.knots_u.clone();          // the same values exactly (insertions may differ by 1e-16)
    }
    Ok((m, s))
}

/// Align curve `slave` (at `slave_end`) to curve `master` (at `master_end`).
pub fn align_curve(master: &NurbsCurve, master_end: End, slave: &NurbsCurve, slave_end: End, opts: &AlignOptions) -> Result<AlignResult<NurbsCurve>, Error> {
    let k = check_order(opts.continuity)?;
    let m = if master_end == End::End { master.clone() } else { master.reversed() };
    let mut s = if slave_end == End::Start { slave.clone() } else { slave.reversed() };
    let far = check_slave(s.degree, s.points.len(), &s.knots, s.is_rational(), k)?;
    let md = m.derivatives(m.domain().1, 3);
    let sd = s.derivatives(s.domain().0, 3);
    let betas = slave_frame_betas(&md, &sd, k, opts)?;
    let targets = beta_targets(&md, betas, k);
    solve_start_rows(&mut s.points, &s.knots, s.degree, &targets)?;
    s.weights = None;
    let result = if slave_end == End::Start { s } else { s.reversed() };
    Ok(AlignResult { result, betas, far_end_affected: far })
}

/// Raise a Bezier control polygon by one degree (the curve stays the same).
fn elevate(q: &[Vec3]) -> Vec<Vec3> {
    let n = q.len() - 1;
    let m = (n + 1) as f64;
    (0..=n + 1)
        .map(|i| {
            let f = i as f64 / m;
            let lo = if i > 0 { q[i - 1] * f } else { Vec3::new(0.0, 0.0, 0.0) };
            let hi = if i <= n { q[i] * (1.0 - f) } else { Vec3::new(0.0, 0.0, 0.0) };
            lo + hi
        })
        .collect()
}

/// Starting shape of a blend ("Relaxed", as Alias 2027; alias_check/BLEND_CURVE_2027.md): when the end
/// tangent lines meet ahead of both ends at K, the parabola pa, K, pb; otherwise the cubic whose tangent
/// lengths are a third of the chord's projection on each tangent. Raised to `degree`; the alignment that
/// follows keeps its tangents and moves the next control points for G2/G3. On five Alias blends between
/// lines the result is within 2.4 mm (tangent lengths within 0.3 mm).
fn relaxed_start(pa: Vec3, ta: Vec3, pb: Vec3, tb: Vec3, degree: usize) -> Vec<Vec3> {
    let chord = pb - pa;
    let len = chord.norm();
    // pa + x ta = pb - y tb, least squares; the lines must really meet
    let (a11, a12, a22) = (1.0, ta.dot(tb), 1.0);
    let (r1, r2) = (chord.dot(ta), chord.dot(tb));
    let det = a11 * a22 - a12 * a12;
    let mut cubic: Option<(f64, f64)> = None;
    if det > 1e-8 {
        let x = (r1 * a22 - a12 * r2) / det;
        let y = (a11 * r2 - a12 * r1) / det;
        let k1 = pa + ta * x;
        let k2 = pb - tb * y;
        let floor = 1e-9 * len;
        if x >= -floor && y >= -floor && k1.distance(k2) <= 1e-6 * len.max(1e-300) && (x > floor || y > floor) {
            cubic = Some((2.0 * x.max(0.0) / 3.0, 2.0 * y.max(0.0) / 3.0));
        }
    }
    let (al, be) = cubic.unwrap_or_else(|| {
        let pa_ = r1.max(0.0) / 3.0;
        let pb_ = r2.max(0.0) / 3.0;
        (if pa_ > 1e-9 * len { pa_ } else { len / 3.0 }, if pb_ > 1e-9 * len { pb_ } else { len / 3.0 })
    });
    let tiny = 1e-6 * len;
    let mut q = vec![pa, pa + ta * al.max(tiny), pb - tb * be.max(tiny), pb];
    while q.len() < degree + 1 {
        q = elevate(&q);
    }
    if q.len() > degree + 1 {
        // degree below 3 is not used by blend_curve (degree >= 3); keep the straight polygon
        return (0..=degree).map(|i| pa + chord * (i as f64 / degree as f64)).collect();
    }
    q
}

/// Alias 2027's Relaxed blend between two G2 ends (degree 5): its control points minimise a fixed quadratic
/// form of the six control points, sum G[i][j] P_i . P_j, over the free positions (P1, P2 on the start's
/// tangent line, P3, P4 on the end's, P2 / P3 off them by the curvature of the input curves). Identified from
/// Alias over its Python API (alias_check/BLEND_CURVE_2027.md): the optimality conditions are linear in G,
/// so its rows follow from the measured blends; they reproduce 200 Alias blends (planar at 5..175 degrees,
/// near-parallel, parallel, 30 spatial, two from curved ends) to 1e-4 mm. Rows 1 and 2; rows 3 and 4 by
/// symmetry (G[5 - i][5 - j]); every row sums to zero.
const RELAXED_G2: [[f64; 6]; 2] = [
    [4.224494469050279, -6.337905194949557, -1.50030950129377, 0.293219887208123, 8.143506833446914, -4.823006493461989],
    [0.619778016587838, -1.50030950129377, 1.0, -0.195439474570825, 0.293219887208123, -0.217248927931366],
];

/// The same for Alias' Shape Type Tight (fitted the same way from 34 planar, 12 spatial and 3 near-parallel
/// Alias blends and one from a curved end; held-out cases within 1e-5 mm).
const TIGHT_G2: [[f64; 6]; 2] = [
    [4.010128747901596, -5.194758801007626, -1.695689445384434, 0.24798289586151492, 5.313906387657166, -2.681569785028217],
    [0.7653526129309944, -1.695689445384434, 1.0, -0.14624354741262738, 0.24798289586151492, -0.17140251599544792],
];

fn relaxed_g2_row(g: &[[f64; 6]; 2], i: usize) -> [f64; 6] {
    match i {
        1 | 2 => g[i - 1],
        _ => {
            let r = g[4 - i];
            [r[5], r[4], r[3], r[2], r[1], r[0]]
        }
    }
}

/// The Relaxed G2 blend's control points (see `RELAXED_G2`): ta / tb the directions of travel at pa / pb,
/// ka / kb the curvature vectors of the input curves there. As Alias, the offsets of P2 / P3 for the
/// curvature (5/4 k a^2 for the tangent length a) are found by iteration, the energy minimised with them held.
fn relaxed_g2(form: &[[f64; 6]; 2], pa: Vec3, ta: Vec3, ka: Vec3, pb: Vec3, tb: Vec3, kb: Vec3) -> Option<Vec<Vec3>> {
    let scale = pa.distance(pb).max(1e-300);
    let dirs = [ta, ta, -tb, -tb];
    // unknowns x: P1 = pa + x0 ta, P2 = pa + x1 ta + oa, P3 = pb - x2 tb + ob, P4 = pb - x3 tb
    let (mut oa, mut ob) = (Vec3::ZERO, Vec3::ZERO);
    for _ in 0..200 {
        let base = [pa, pa, pa + oa, pb + ob, pb, pb];
        let mut m = [[0.0; 4]; 4];
        let mut r = [0.0; 4];
        for i in 1..=4 {
            let g = relaxed_g2_row(form, i);
            let di = dirs[i - 1];
            for j in 0..6 {
                r[i - 1] -= g[j] * base[j].dot(di);
                if (1..=4).contains(&j) {
                    m[i - 1][j - 1] += g[j] * dirs[j - 1].dot(di);
                }
            }
        }
        let x = crate::build::solve4(m, r)?;
        if !x.iter().all(|v| v.is_finite()) {
            return None;
        }
        let (na, nb) = (ka * (1.25 * x[0] * x[0]), kb * (1.25 * x[3] * x[3]));
        let moved = na.distance(oa) + nb.distance(ob);
        oa = na;
        ob = nb;
        let pts = vec![pa, pa + ta * x[0], pa + ta * x[1] + oa, pb - tb * x[2] + ob, pb - tb * x[3], pb];
        if moved <= 1e-12 * scale {
            return Some(pts);
        }
        if !(moved < 1e6 * scale) {
            return None;
        }
    }
    None
}

/// Alias' Relaxed G2 blend at Curve Degree 7 (alias_check/BLEND_CURVE_2027.md): rows 1..6 of the quadratic
/// form of the 8 CVs that Alias' blend minimises (fitted to 28 blends measured over the Alias MCP; P1, P2 on the
/// start tangent line, P5, P6 on the end tangent line, P3 and P4 free).
const RELAXED_G2_7: [[f64; 8]; 6] = [
    [10.86325738908829, -10.000931375931165, -5.357876189574931, -2.083321653339504, -4.246208218417408, 0.7479676289783084, 30.327758983189153, -20.250646563992746],
    [2.3006437711359538, -5.357876189574931, 3.773952076308541, -1.0326815250022017, 0.15669186019067372, 0.042827806053401696, 0.7479676289783084, -0.6315254280897463],
    [1.2730765869363376, -2.083321653339504, -1.0326815250022017, 1.0, 2.8948748392038355, 0.15669186019067372, -4.246208218417408, 2.0375681104282664],
    [2.037568114491625, -4.246208218417408, 0.15669186019067372, 2.8948748392038355, 1.0, -1.0326815250022017, -2.083321653339504, 1.2730765828729789],
    [-0.6315254269631484, 0.7479676289783084, 0.042827806053401696, 0.15669186019067372, -1.0326815250022017, 3.773952076308541, -5.357876189574931, 2.3006437700093563],
    [-20.25064655608854, 30.327758983189153, 0.7479676289783084, -4.246208218417408, -2.083321653339504, -5.357876189574931, -10.000931375931165, 10.863257381184088],
];

/// The degree-7 Relaxed G2 blend: minimum of the form RELAXED_G2_7 with P2 (P5) off the tangent line by
/// 7/6 a^2 times the input's curvature vector (curvature matched; a = the leg P0P1), found as in `relaxed_g2`.
/// Within 1.6e-6 mm of Alias 2027.1 on 9 blends between curved and spatial ends.
fn relaxed_g2_deg7(pa: Vec3, ta: Vec3, ka: Vec3, pb: Vec3, tb: Vec3, kb: Vec3) -> Option<Vec<Vec3>> {
    let scale = pa.distance(pb).max(1e-300);
    let (mut oa, mut ob) = (Vec3::ZERO, Vec3::ZERO);
    for _ in 0..200 {
        let (ca, cb) = (oa, ob);
        let place = move |x: &[f64]| -> [Vec3; 8] {
            [pa, pa + ta * x[0], pa + ta * x[1] + ca, Vec3::new(x[2], x[3], x[4]), Vec3::new(x[5], x[6], x[7]), pb - tb * x[8] + cb, pb - tb * x[9], pb]
        };
        let residual = |x: &[f64]| -> Vec<f64> {
            let p = place(x);
            let mut out = Vec::with_capacity(10);
            for (r, g) in RELAXED_G2_7.iter().enumerate() {
                let i = r + 1;
                let s = (0..8).fold(Vec3::ZERO, |acc, j| acc + p[j] * g[j]);
                match i {
                    1 | 2 => out.push(s.dot(ta)),
                    5 | 6 => out.push(s.dot(tb)),
                    _ => out.extend([s.x, s.y, s.z]),
                }
            }
            out
        };
        let zero = [0.0; 10];
        let r0 = residual(&zero);
        let mut m = vec![vec![0.0; 10]; 10];
        for k in 0..10 {
            let mut e = [0.0; 10];
            e[k] = 1.0;
            let rk = residual(&e);
            for i in 0..10 {
                m[i][k] = rk[i] - r0[i];
            }
        }
        let b: Vec<Vec<f64>> = r0.iter().map(|v| vec![-v]).collect();
        let x: Vec<f64> = crate::ops::solve_dense(m, b).ok()?.into_iter().map(|r| r[0]).collect();
        if !x.iter().all(|v| v.is_finite()) {
            return None;
        }
        let (na, nb) = (ka * (7.0 / 6.0 * x[0] * x[0]), kb * (7.0 / 6.0 * x[9] * x[9]));
        let moved = na.distance(oa) + nb.distance(ob);
        let pts = place(&x).to_vec();
        oa = na;
        ob = nb;
        if moved <= 1e-12 * scale {
            return Some(pts);
        }
        if !(moved < 1e6 * scale) {
            return None;
        }
    }
    None
}

/// Alias' Relaxed G2 blend at Curve Degree 3 (alias_check/BLEND_CURVE_2027.md): rows 1..4 of the quadratic form
/// of the 6 CVs of the 3-span uniform cubic that Alias' blend minimises (fitted to 24 blends between straight ends
/// measured over the Alias MCP; P1, P2 on the start tangent line, P3, P4 on the end tangent line). The form is not
/// symmetric end for end: Alias' degree-3 blend depends on which end was picked first.
const RELAXED_G2_3: [[f64; 6]; 4] = [
    [-0.021854735491561028, 1.1388593542356713, -2.3509198620800174, 1.2983877795816547, 1.2956716845109235, -1.3601442207566712],
    [1.46287378008439, -2.3509198620800174, 1.0, -0.5522892635135744, 1.298133567293473, -0.8577982217842712],
    [-0.8622293858271308, 1.2983877795816547, -0.5522892635135744, 1.0575660191923455, -2.485766137702294, 1.544330988268999],
    [-1.3500843072680273, 1.2956716845109235, 1.298133567293473, -2.485766137702294, 1.4543725617075194, -0.21232736854159479],
];

/// The degree-3 Relaxed G2 blend: minimum of the form RELAXED_G2_3 with P2 (P3) off the tangent line by
/// 3 a^2 times the input's curvature vector (curvature matched on the uniform 3-span cubic; a = the leg P0P1).
/// Within 8e-7 mm of Alias 2027.1 on 36 blends (straight, curved and spatial ends).
fn relaxed_g2_deg3(pa: Vec3, ta: Vec3, ka: Vec3, pb: Vec3, tb: Vec3, kb: Vec3) -> Option<Vec<Vec3>> {
    let scale = pa.distance(pb).max(1e-300);
    let (mut oa, mut ob) = (Vec3::ZERO, Vec3::ZERO);
    for _ in 0..200 {
        let (ca, cb) = (oa, ob);
        let place = move |x: &[f64]| -> [Vec3; 6] { [pa, pa + ta * x[0], pa + ta * x[1] + ca, pb - tb * x[2] + cb, pb - tb * x[3], pb] };
        let residual = |x: &[f64]| -> Vec<f64> {
            let p = place(x);
            RELAXED_G2_3
                .iter()
                .enumerate()
                .map(|(r, g)| {
                    let s = (0..6).fold(Vec3::ZERO, |acc, j| acc + p[j] * g[j]);
                    s.dot(if r < 2 { ta } else { tb })
                })
                .collect()
        };
        let r0 = residual(&[0.0; 4]);
        let mut m = vec![vec![0.0; 4]; 4];
        for k in 0..4 {
            let mut e = [0.0; 4];
            e[k] = 1.0;
            let rk = residual(&e);
            for i in 0..4 {
                m[i][k] = rk[i] - r0[i];
            }
        }
        let b: Vec<Vec<f64>> = r0.iter().map(|v| vec![-v]).collect();
        let x: Vec<f64> = crate::ops::solve_dense(m, b).ok()?.into_iter().map(|r| r[0]).collect();
        if !x.iter().all(|v| v.is_finite()) {
            return None;
        }
        let (na, nb) = (ka * (3.0 * x[0] * x[0]), kb * (3.0 * x[3] * x[3]));
        let moved = na.distance(oa) + nb.distance(ob);
        let pts = place(&x).to_vec();
        oa = na;
        ob = nb;
        if moved <= 1e-12 * scale {
            return Some(pts);
        }
        if !(moved < 1e6 * scale) {
            return None;
        }
    }
    None
}

/// Alias' blend at Curve Degree 2 (alias_check/BLEND_CURVE_2027.md): rows 1..3 of the quadratic form of the 5 CVs
/// of the 3-span uniform quadratic that Alias' blend minimises (fitted to 20 blends measured over the Alias MCP;
/// P1 on the start tangent line, P3 on the end tangent line, P2 free). Tangent only (G1): a quadratic cannot also
/// match curvature, and Alias ignores it. Not symmetric end for end, as degree 3.
const RELAXED_G1_2: [[f64; 5]; 3] = [
    [-0.17533492971288558, 0.5216264400119064, -0.6866666663634496, 0.5052668321912139, -0.1648916761267851],
    [0.19999999967915416, -0.6866666663634496, 1.0, -0.7666666668643612, 0.2533333335486567],
    [-0.1453439660162567, 0.5052668321912139, -0.7666666668643612, 0.6443401810871026, -0.23759638039769854],
];

/// The degree-2 blend: minimum of the form RELAXED_G1_2 (a linear solve). Within 2.1e-6 mm of Alias 2027.1 on 20
/// blends (straight, curved and spatial ends).
fn relaxed_g1_deg2(pa: Vec3, ta: Vec3, pb: Vec3, tb: Vec3) -> Option<Vec<Vec3>> {
    let place = |x: &[f64]| -> [Vec3; 5] { [pa, pa + ta * x[0], Vec3::new(x[1], x[2], x[3]), pb - tb * x[4], pb] };
    let residual = |x: &[f64]| -> Vec<f64> {
        let p = place(x);
        let s: Vec<Vec3> = RELAXED_G1_2.iter().map(|g| (0..5).fold(Vec3::ZERO, |acc, j| acc + p[j] * g[j])).collect();
        vec![s[0].dot(ta), s[1].x, s[1].y, s[1].z, s[2].dot(tb)]
    };
    let r0 = residual(&[0.0; 5]);
    let mut m = vec![vec![0.0; 5]; 5];
    for k in 0..5 {
        let mut e = [0.0; 5];
        e[k] = 1.0;
        let rk = residual(&e);
        for i in 0..5 {
            m[i][k] = rk[i] - r0[i];
        }
    }
    let b: Vec<Vec<f64>> = r0.iter().map(|v| vec![-v]).collect();
    let x: Vec<f64> = crate::ops::solve_dense(m, b).ok()?.into_iter().map(|r| r[0]).collect();
    if !x.iter().all(|v| v.is_finite()) {
        return None;
    }
    Some(place(&x).to_vec())
}

/// Blend curve: a single Bezier span from curve `a` (at `end_a`) to curve `b`
/// (at `end_b`), meeting each with its own continuity (G0..G3).
/// Degree is `level_a + level_b + 1` (at least 3), so the two ends are
/// controlled by separate control points. `tangent_scale_a/b` scale the
/// default tangent lengths (1.0 = Alias' Relaxed shape: `relaxed_g2` for G2 at both ends, else `relaxed_start`).
pub fn blend_curve(
    a: &NurbsCurve,
    end_a: End,
    b: &NurbsCurve,
    end_b: End,
    level_a: Level,
    level_b: Level,
    tangent_scale_a: f64,
    tangent_scale_b: f64,
) -> Result<NurbsCurve, Error> {
    blend_curve_shaped(a, end_a, b, end_b, level_a, level_b, tangent_scale_a, tangent_scale_b, false)
}

/// `blend_curve` with Alias' Shape Type: Relaxed (`tight` false, the default) or Tight. Tight applies to
/// G2 at both ends with tangent scales 1 (Alias' blend options); otherwise the Relaxed shape is used.
#[allow(clippy::too_many_arguments)]
pub fn blend_curve_shaped(
    a: &NurbsCurve,
    end_a: End,
    b: &NurbsCurve,
    end_b: End,
    level_a: Level,
    level_b: Level,
    tangent_scale_a: f64,
    tangent_scale_b: f64,
    tight: bool,
) -> Result<NurbsCurve, Error> {
    blend_curve_degree(a, end_a, b, end_b, level_a, level_b, tangent_scale_a, tangent_scale_b, tight, 0)
}

/// `blend_curve_shaped` with Alias' Curve Degree (0 = from the continuities, as before). Degree 2, 3 or 7, Relaxed,
/// tangent scales 1: Alias' blend of that degree for any constraint pair (`relaxed_deg_blend`; the degree caps the
/// continuities: 2 to G1, 3 to G2). Degree 5, Relaxed, tangent scales 1: Alias' default blend (`relaxed_alias_blend`,
/// `relaxed_g2` for G2 / G2). Degree 1: the straight line between the blend points. Any other degree above the one
/// the continuities need: the blend of that lower degree, raised exactly (not compared with Alias).
#[allow(clippy::too_many_arguments)]
pub fn blend_curve_degree(
    a: &NurbsCurve,
    end_a: End,
    b: &NurbsCurve,
    end_b: End,
    level_a: Level,
    level_b: Level,
    tangent_scale_a: f64,
    tangent_scale_b: f64,
    tight: bool,
    degree: usize,
) -> Result<NurbsCurve, Error> {
    if degree == 1 {
        // Alias' Curve Degree 1: the straight line between the two blend points (any continuity)
        let pa = a.point(if end_a == End::End { a.domain().1 } else { a.domain().0 });
        let pb = b.point(if end_b == End::End { b.domain().1 } else { b.domain().0 });
        return NurbsCurve::new(1, vec![0.0, 0.0, 1.0, 1.0], vec![pa, pb], None);
    }
    if matches!(degree, 2 | 3 | 7) && !tight && tangent_scale_a == 1.0 && tangent_scale_b == 1.0 {
        // Alias' Relaxed blend at Curve Degree 2, 3 or 7: the measured form of the (capped) constraint pair
        if let Some(c) = relaxed_deg_blend(a, end_a, b, end_b, level_a, level_b, degree) {
            return Ok(c);
        }
    }
    if degree == 2 && level_a != Level::G0 && level_b != Level::G0 && !tight && tangent_scale_a == 1.0 && tangent_scale_b == 1.0 {
        let pa = a.point(if end_a == End::End { a.domain().1 } else { a.domain().0 });
        let pb = b.point(if end_b == End::End { b.domain().1 } else { b.domain().0 });
        let da = a.derivatives(if end_a == End::End { a.domain().1 } else { a.domain().0 }, 1)[1];
        let db = b.derivatives(if end_b == End::End { b.domain().1 } else { b.domain().0 }, 1)[1];
        let ta = (if end_a == End::End { da } else { -da }).normalized(1e-300);
        let tb = (if end_b == End::Start { db } else { -db }).normalized(1e-300);
        if let (Some(ta), Some(tb)) = (ta, tb) {
            if pa.distance(pb) > 1e-12 {
                if let Some(pts) = relaxed_g1_deg2(pa, ta, pb, tb) {
                    return NurbsCurve::new(2, vec![0.0, 0.0, 0.0, 1.0, 2.0, 3.0, 3.0, 3.0], pts, None);
                }
            }
        }
    }
    if degree == 5 && !tight && tangent_scale_a == 1.0 && tangent_scale_b == 1.0 && !(level_a == Level::G2 && level_b == Level::G2) {
        // Alias' default blend (Relaxed, degree 5): the measured rule of each constraint pair
        if let Some(c) = relaxed_alias_blend(a, end_a, b, end_b, level_a, level_b) {
            return Ok(c);
        }
    }
    if degree > 0 {
        let natural = (check_order(level_a)? + check_order(level_b)? + 1).max(3);
        if (degree == 7 || degree == 3) && natural == 5 && level_a == Level::G2 && level_b == Level::G2 && !tight && tangent_scale_a == 1.0 && tangent_scale_b == 1.0 {
            let pa = a.point(if end_a == End::End { a.domain().1 } else { a.domain().0 });
            let pb = b.point(if end_b == End::End { b.domain().1 } else { b.domain().0 });
            let da = a.derivatives(if end_a == End::End { a.domain().1 } else { a.domain().0 }, 1)[1];
            let db = b.derivatives(if end_b == End::End { b.domain().1 } else { b.domain().0 }, 1)[1];
            let ta = (if end_a == End::End { da } else { -da }).normalized(1e-300);
            let tb = (if end_b == End::Start { db } else { -db }).normalized(1e-300);
            if let (Some(ta), Some(tb)) = (ta, tb) {
                if pa.distance(pb) > 1e-12 {
                    let (ka, kb) = (end_curvature(a, end_a), end_curvature(b, end_b));
                    if degree == 3 {
                        if let Some(pts) = relaxed_g2_deg3(pa, ta, ka, pb, tb, kb) {
                            return NurbsCurve::new(3, vec![0.0, 0.0, 0.0, 0.0, 1.0, 2.0, 3.0, 3.0, 3.0, 3.0], pts, None);
                        }
                    } else if let Some(pts) = relaxed_g2_deg7(pa, ta, ka, pb, tb, kb) {
                        return NurbsCurve::bezier(pts);
                    }
                }
            }
        }
        let base = blend_curve_shaped_auto(a, end_a, b, end_b, level_a, level_b, tangent_scale_a, tangent_scale_b, tight)?;
        if degree > base.degree {
            return Ok(crate::degree::curve_with_degree(&base, degree)?.0);
        }
        return Ok(base);
    }
    blend_curve_shaped_auto(a, end_a, b, end_b, level_a, level_b, tangent_scale_a, tangent_scale_b, tight)
}

/// One side of an Alias Relaxed blend: the blend point, the direction from it into the blend, the input
/// curve's curvature vector there and that vector's derivative by arc length, moving along the input in the
/// direction `t` (the blend continues the input that way at the start side, and runs back along it at the end side).
struct BlendSide {
    p: Vec3,
    t: Vec3,
    k: Vec3,
    j: Vec3,
}

fn blend_side(c: &NurbsCurve, e: End) -> Option<BlendSide> {
    let u = if e == End::End { c.domain().1 } else { c.domain().0 };
    let d = c.derivatives(u, 3);
    let (a, b, cc) = (d[1], d[2], d[3]);
    let q = a.norm2();
    if !(q > 1e-300) {
        return None;
    }
    // the direction from the blend point into the blend: out of a's end at the start side, back along b at the
    // end side; both are +a' at an End and -a' at a Start
    let s = if e == End::End { 1.0 } else { -1.0 };
    let speed = q.sqrt();
    let ab = a.dot(b);
    let k = b * (1.0 / q) - a * (ab / (q * q));
    let dk = cc * (1.0 / q) - b * (2.0 * ab / (q * q)) - (a * (b.norm2() + a.dot(cc)) + b * ab) * (1.0 / (q * q))
        + a * (4.0 * ab * ab / (q * q * q));
    Some(BlendSide { p: c.point(u), t: a * (s / speed), k, j: dk * (s / speed) })
}

/// Alias 2027.1's Relaxed blend (Curve Degree 5, Uniform) for the constraint pair of `form` (src/blend_forms.rs),
/// solved by `relaxed_solve`. Uniform integer knots, n - 5 spans.
fn relaxed_form(form: &crate::blend_forms::BlendForm, sa: &BlendSide, sb: &BlendSide) -> Option<Vec<Vec3>> {
    let n = form.n;
    relaxed_solve(5, &relaxed_form_knots(n), &|i, j| form.g[i * n + j], form.ga, form.gb, sa, sb, &[])
}

/// The minimum of a Relaxed blend form (Alias 2027.1): the CVs minimise the form's quadratic sum `g(i, j)` over
/// the free positions, the first `ga` CVs after the start on the start's tangent line and the last `gb` before the
/// end on the end's, P2 (G2) and P3 (G3) off those lines by the input's curvature and its change (the blend's
/// second and third derivatives there match the input's normal parts); found by iteration as for `relaxed_g2`.
/// `fixed` CVs are kept where given. Any degree and clamped knots (n = knots - degree - 1 CVs).
#[allow(clippy::too_many_arguments)]
fn relaxed_solve(
    deg: usize,
    knots: &[f64],
    g: &dyn Fn(usize, usize) -> f64,
    ga: usize,
    gb: usize,
    sa: &BlendSide,
    sb: &BlendSide,
    fixed: &[(usize, Vec3)],
) -> Option<Vec<Vec3>> {
    let n = knots.len().checked_sub(deg + 1)?;
    if n < deg + 1 || (ga >= 2 && deg < 2) || (gb >= 2 && deg < 2) {
        return None;
    }
    let fixed_at = |i: usize| fixed.iter().find(|f| f.0 == i).map(|f| f.1);
    let dd = crate::basis::basis_derivatives(knots, deg, deg, knots[deg], deg.min(3));
    let scale = sa.p.distance(sb.p).max(1e-300);
    let mut offs = vec![Vec3::ZERO; n];
    for _ in 0..500 {
        let mut base = vec![Vec3::ZERO; n];
        base[0] = sa.p;
        base[n - 1] = sb.p;
        let mut unknowns: Vec<(usize, Vec3)> = Vec::new();
        for i in 1..n - 1 {
            if let Some(p) = fixed_at(i) {
                base[i] = p;
            } else if i <= ga {
                base[i] = sa.p + offs[i];
                unknowns.push((i, sa.t));
            } else if n - 1 - i <= gb {
                base[i] = sb.p + offs[i];
                unknowns.push((i, sb.t));
            } else {
                for axis in [Vec3::new(1.0, 0.0, 0.0), Vec3::new(0.0, 1.0, 0.0), Vec3::new(0.0, 0.0, 1.0)] {
                    unknowns.push((i, axis));
                }
            }
        }
        let mut pts = base.clone();
        if !unknowns.is_empty() {
            let m = unknowns.len();
            let mut am = vec![vec![0.0; m]; m];
            let mut rb = vec![vec![0.0]; m];
            for (pi, &(i, di)) in unknowns.iter().enumerate() {
                for (qi, &(j, dj)) in unknowns.iter().enumerate() {
                    am[pi][qi] = g(i, j) * di.dot(dj);
                }
                rb[pi][0] = -(0..n).map(|j| g(i, j) * base[j].dot(di)).sum::<f64>();
            }
            let x = crate::ops::solve_dense(am, rb).ok()?;
            for (pi, &(i, di)) in unknowns.iter().enumerate() {
                if !x[pi][0].is_finite() {
                    return None;
                }
                pts[i] = pts[i] + di * x[pi][0];
            }
        }
        let mut new = vec![Vec3::ZERO; n];
        for (side, level, at_start) in [(sa, ga, true), (sb, gb, false)] {
            if level < 2 {
                continue;
            }
            let idx = |i: usize| if at_start { i } else { n - 1 - i };
            let q: Vec<Vec3> = (0..=deg).map(|i| pts[idx(i)]).collect();
            let comb = |k: usize, q: &[Vec3]| (0..=deg).fold(Vec3::ZERO, |acc, r| acc + q[r] * dd[k][r]);
            let t = side.t;
            let v = comb(1, &q).dot(t);
            let c2 = comb(2, &q);
            let vp = c2.dot(t);
            let normal = |w: Vec3| w - t * w.dot(t);
            let o2 = (side.k * (v * v) - normal(c2)) * (1.0 / dd[2][2]);
            let free2 = fixed_at(idx(2)).is_none();
            if free2 {
                new[idx(2)] = offs[idx(2)] + o2;
            }
            if level >= 3 && deg >= 3 && fixed_at(idx(3)).is_none() {
                let mut qn = q.clone();
                if free2 {
                    qn[2] = qn[2] + o2;
                }
                let want3 = side.k * (3.0 * v * vp) + side.j * (v * v * v);
                new[idx(3)] = offs[idx(3)] + (normal(want3) - normal(comb(3, &qn))) * (1.0 / dd[3][3]);
            }
        }
        let moved: f64 = new.iter().zip(&offs).map(|(a, b)| a.distance(*b)).sum();
        offs = new;
        if moved <= 1e-12 * scale {
            return Some(pts);
        }
        if !(moved < 1e6 * scale) {
            return None;
        }
    }
    None
}

/// The CVs of the degree 2 / 3 / 7 blend of `form` (src/blend_forms_deg.rs): its fixed CVs from the blend of its
/// base form (Alias solves those pairs in two steps), the rest from its own form.
fn deg_form_points(form: &crate::blend_forms_deg::DegForm, sa: &BlendSide, sb: &BlendSide) -> Option<Vec<Vec3>> {
    let n = form.knots.len() - form.deg - 1;
    let mut fixed = Vec::new();
    if let Some(b) = form.base {
        let bp = if b == "S22" {
            relaxed_g2_deg7(sa.p, sa.t, sa.k, sb.p, -sb.t, sb.k)?
        } else {
            deg_form_points(crate::blend_forms_deg::DEG_FORMS.iter().find(|f| f.key == b)?, sa, sb)?
        };
        fixed = form.fixed.iter().map(|&i| (i, bp[i])).collect();
    }
    let g = |i: usize, j: usize| if i == 0 || i + 1 >= n { 0.0 } else { form.g[(i - 1) * n + j] };
    relaxed_solve(form.deg, form.knots, &g, form.ga, form.gb, sa, sb, &fixed)
}

/// Alias 2027.1's Relaxed blend at Curve Degree 2, 3 or 7 for any pair of continuities: the degree caps them (2:
/// G1, 3: G2, 7: G3; Alias builds the lower continuity silently). G0 / G0: the straight line (one span); G1 / G1
/// at degree 2 and G2 / G2 at degrees 3 and 7: their own functions; every other pair: its measured form
/// (src/blend_forms_deg.rs, start = curve `a`, not symmetric end for end). None when the ends are degenerate.
fn relaxed_deg_blend(a: &NurbsCurve, end_a: End, b: &NurbsCurve, end_b: End, level_a: Level, level_b: Level, degree: usize) -> Option<NurbsCurve> {
    let cap = match degree {
        2 => 1,
        3 => 2,
        7 => 3,
        _ => return None,
    };
    let (ga, gb) = (level_a.order()?.min(cap), level_b.order()?.min(cap));
    let (sa, sb) = (blend_side(a, end_a)?, blend_side(b, end_b)?);
    if sa.p.distance(sb.p) < 1e-12 {
        return None;
    }
    if ga == 0 && gb == 0 {
        let pts = (0..=degree).map(|i| sa.p + (sb.p - sa.p) * (i as f64 / degree as f64)).collect();
        return NurbsCurve::bezier(pts).ok();
    }
    match (degree, ga, gb) {
        (2, 1, 1) => {
            let pts = relaxed_g1_deg2(sa.p, sa.t, sb.p, -sb.t)?;
            return NurbsCurve::new(2, vec![0.0, 0.0, 0.0, 1.0, 2.0, 3.0, 3.0, 3.0], pts, None).ok();
        }
        (3, 2, 2) => {
            let pts = relaxed_g2_deg3(sa.p, sa.t, sa.k, sb.p, -sb.t, sb.k)?;
            return NurbsCurve::new(3, vec![0.0, 0.0, 0.0, 0.0, 1.0, 2.0, 3.0, 3.0, 3.0, 3.0], pts, None).ok();
        }
        (7, 2, 2) => return NurbsCurve::bezier(relaxed_g2_deg7(sa.p, sa.t, sa.k, sb.p, -sb.t, sb.k)?).ok(),
        _ => {}
    }
    let form = crate::blend_forms_deg::DEG_FORMS.iter().find(|f| f.deg == degree && f.ga == ga && f.gb == gb)?;
    let pts = deg_form_points(form, &sa, &sb)?;
    NurbsCurve::new(degree, form.knots.to_vec(), pts, None).ok()
}

fn relaxed_form_knots(n: usize) -> Vec<f64> {
    let spans = n - 5;
    let mut k = vec![0.0; 6];
    k.extend((1..spans).map(|i| i as f64));
    k.extend(std::iter::repeat(spans as f64).take(6));
    k
}

/// Alias 2027.1's Relaxed degree-5 blend for any pair of G0..G3 other than G2 / G2 (that one: `relaxed_g2`):
/// 1 span (6 CVs) up to G2 / G2, 2 spans when one side is G3, 3 when both are. None when there is no form for the
/// pair or the ends are degenerate.
fn relaxed_alias_blend(a: &NurbsCurve, end_a: End, b: &NurbsCurve, end_b: End, level_a: Level, level_b: Level) -> Option<NurbsCurve> {
    let (ga, gb) = (level_a.order()?, level_b.order()?);
    let (sa, sb) = (blend_side(a, end_a)?, blend_side(b, end_b)?);
    if sa.p.distance(sb.p) < 1e-12 {
        return None;
    }
    let (lo, hi, flip) = if ga <= gb { (ga, gb, false) } else { (gb, ga, true) };
    let form = crate::blend_forms::RELAXED_FORMS.iter().find(|f| f.ga == lo && f.gb == hi)?;
    let mut pts = if flip { relaxed_form(form, &sb, &sa)? } else { relaxed_form(form, &sa, &sb)? };
    if flip {
        pts.reverse();
    }
    NurbsCurve::new(5, relaxed_form_knots(form.n), pts, None).ok()
}

/// Curvature vector of a curve at one end (the same whichever way the curve runs).
fn end_curvature(c: &NurbsCurve, e: End) -> Vec3 {
    let d = c.derivatives(if e == End::End { c.domain().1 } else { c.domain().0 }, 2);
    let s2 = d[1].norm2();
    if s2 < 1e-300 {
        return Vec3::ZERO;
    }
    (d[2] - d[1] * (d[2].dot(d[1]) / s2)) * (1.0 / s2)
}

#[allow(clippy::too_many_arguments)]
fn blend_curve_shaped_auto(
    a: &NurbsCurve,
    end_a: End,
    b: &NurbsCurve,
    end_b: End,
    level_a: Level,
    level_b: Level,
    tangent_scale_a: f64,
    tangent_scale_b: f64,
    tight: bool,
) -> Result<NurbsCurve, Error> {
    let ka = check_order(level_a)?;
    let kb = check_order(level_b)?;
    let degree = (ka + kb + 1).max(3);
    let pa = a.point(if end_a == End::End { a.domain().1 } else { a.domain().0 });
    let pb = b.point(if end_b == End::End { b.domain().1 } else { b.domain().0 });
    if pa.distance(pb) < 1e-12 {
        return Err(Error::Invalid("the two curve ends touch; nothing to blend".into()));
    }
    // directions of travel along the blend at its two ends (out of a, into b)
    let da = a.derivatives(if end_a == End::End { a.domain().1 } else { a.domain().0 }, 1)[1];
    let db = b.derivatives(if end_b == End::End { b.domain().1 } else { b.domain().0 }, 1)[1];
    let ta = (if end_a == End::End { da } else { -da }).normalized(1e-300);
    let tb = (if end_b == End::Start { db } else { -db }).normalized(1e-300);
    // curvature vectors of the inputs at the ends (the same whichever way the curve runs)
    let curv = |c: &NurbsCurve, e: End| -> Vec3 {
        let d = c.derivatives(if e == End::End { c.domain().1 } else { c.domain().0 }, 2);
        let s2 = d[1].norm2();
        if s2 < 1e-300 {
            return Vec3::ZERO;
        }
        (d[2] - d[1] * (d[2].dot(d[1]) / s2)) * (1.0 / s2)
    };
    if let (Some(ta), Some(tb)) = (ta, tb) {
        if level_a == Level::G2 && level_b == Level::G2 && degree == 5 && tangent_scale_a == 1.0 && tangent_scale_b == 1.0 {
            // already G2 at both ends; the alignment would turn a tangent that runs backwards (Alias builds
            // those between near-parallel ends) forwards
            let form = if tight { &TIGHT_G2 } else { &RELAXED_G2 };
            if let Some(pts) = relaxed_g2(form, pa, ta, curv(a, end_a), pb, tb, curv(b, end_b)) {
                return NurbsCurve::bezier(pts);
            }
        }
    }
    let pts = match (ta, tb) {
        (Some(ta), Some(tb)) if level_a == Level::G2 && level_b == Level::G2 && degree == 5 => {
            relaxed_g2(&RELAXED_G2, pa, ta, curv(a, end_a), pb, tb, curv(b, end_b)).unwrap_or_else(|| relaxed_start(pa, ta, pb, tb, degree))
        }
        (Some(ta), Some(tb)) => relaxed_start(pa, ta, pb, tb, degree),
        _ => (0..=degree).map(|i| pa + (pb - pa) * (i as f64 / degree as f64)).collect(),
    };
    let start = NurbsCurve::bezier(pts)?;
    let step1 = align_curve(a, end_a, &start, End::Start, &AlignOptions { continuity: level_a, tangent_scale: tangent_scale_a, ..Default::default() })?;
    let step2 = align_curve(b, end_b, &step1.result, End::End, &AlignOptions { continuity: level_b, tangent_scale: tangent_scale_b, ..Default::default() })?;
    Ok(step2.result)
}

/// Blend surface between edge `edge_a` of `a` and edge `edge_b` of `b`, with
/// its own continuity on each side (G0..G3). The two edges must be compatible
/// (same degree, knots and control-point count along the edge). Across the
/// blend the degree is `level_a + level_b + 1` (at least 3), so each side is
/// controlled by its own control rows. The result runs v = 0 at `a`, v = 1 at `b`.
#[allow(clippy::too_many_arguments)]
pub fn blend_surface(
    a: &NurbsSurface,
    edge_a: Edge,
    b: &NurbsSurface,
    edge_b: Edge,
    level_a: Level,
    level_b: Level,
    tangent_scale_a: f64,
    tangent_scale_b: f64,
) -> Result<NurbsSurface, Error> {
    blend_surface_arc(a, edge_a, b, edge_b, level_a, level_b, tangent_scale_a, tangent_scale_b, TangentLaw::Chord)
}

/// How long a G1 / G1 blend's tangents are (alias_check/FREEFORM_BLEND_2027.md).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum TangentLaw {
    /// A third of the chord at the two ends of the edges, linear in between.
    Chord,
    /// Alias 2027.1 between natural edges: at the ends chord / 3 / cos2(turn / 4), the handles of a circular arc, linear in
    /// between; where a tangent points away from the other edge a third of the chord, all along the edges.
    Alias,
    /// Alias 2027.1 with a trim edge: the same lengths, taken all along the edges.
    AliasAlong,
}

/// The tangents' reach on one side of a blend.
#[derive(Clone)]
enum Reach {
    /// The chord at the slave's u start and u end.
    Ends(f64, f64),
    /// b1 per control point along the master's edge.
    Columns(Vec<f64>),
}

/// The tangents of `TangentLaw::Alias` / `AliasAlong` on both sides (edges at V1, compatible, running the same way).
fn blend_tangents(ma: &NurbsSurface, mb: &NurbsSurface, along: bool) -> Result<(Option<Reach>, Option<Reach>), Error> {
    use crate::basis::{basis_derivatives, find_span};
    let (p, n, kn) = (ma.degree_u, ma.count_u, &ma.knots_u);
    let sides = [ma, mb].map(|m| (0..n).map(|i| column(m, i).derivatives(m.domain_v().1, 1)).collect::<Vec<_>>());
    let at = |t: f64| -> (Vec<f64>, [Vec3; 4]) {
        let span = find_span(kn, p, n, t);
        let b = &basis_derivatives(kn, p, span, t, 0)[0];
        let mut row = vec![0.0; n];
        let mut x = [Vec3::default(); 4];
        for (j, w) in b.iter().enumerate() {
            let i = span - p + j;
            row[i] = *w;
            for s in 0..2 {
                x[2 * s] = x[2 * s] + sides[s][i][0] * *w;
                x[2 * s + 1] = x[2 * s + 1] + sides[s][i][1] * *w;
            }
        }
        (row, x)
    };
    let sites: Vec<_> = (0..n).map(|i| at(kn[i + 1..=i + p].iter().sum::<f64>() / p as f64)).collect();
    if sites.iter().any(|(_, x)| x[1].norm() < 1e-300 || x[3].norm() < 1e-300) {
        return Err(Error::Invalid("master has no tangent at the joint".into()));
    }
    // (edges that share a corner have no chord there: that says nothing about the direction)
    let none = 1e-9 * sites.iter().map(|(_, x)| x[0].distance(x[2])).fold(0.0, f64::max);
    let facing = sites
        .iter()
        .all(|(_, x)| x[0].distance(x[2]) <= none || (x[1].dot(x[2] - x[0]) > 0.0 && x[3].dot(x[0] - x[2]) > 0.0));
    let reach: Vec<f64> = sites
        .iter()
        .map(|(_, x)| {
            let turn = (-x[1].dot(x[3]) / (x[1].norm() * x[3].norm())).clamp(-1.0, 1.0).acos();
            x[0].distance(x[2]) / if facing { (turn / 4.0).cos().powi(2) } else { 1.0 }
        })
        .collect();
    if facing && !along {
        let ends = Reach::Ends(reach[0], reach[n - 1]);
        return Ok((Some(ends.clone()), Some(ends)));
    }
    // (so that the row b1 D is as long as asked at the Greville points)
    let solve = |s: usize| -> Result<Vec<f64>, Error> {
        let rows = sites
            .iter()
            .map(|(row, x)| {
                let d = x[2 * s + 1] * (1.0 / x[2 * s + 1].norm());
                row.iter().zip(&sides[s]).map(|(w, c)| w * c[1].dot(d)).collect()
            })
            .collect();
        Ok(crate::ops::solve_dense(rows, reach.iter().map(|r| vec![*r]).collect())?.into_iter().map(|r| r[0]).collect())
    };
    let (b0, b1) = (solve(0)?, solve(1)?);
    // tangents that turn wildly along the edge: the lengths of the two ends are safer than ones that change sign
    if b0.iter().chain(&b1).any(|x| *x < 0.0) {
        let ends = Reach::Ends(reach[0], reach[n - 1]);
        return Ok((Some(ends.clone()), Some(ends)));
    }
    Ok((Some(Reach::Columns(b0)), Some(Reach::Columns(b1))))
}

/// `blend_surface` with the tangents' lengths by `law`.
#[allow(clippy::too_many_arguments)]
pub fn blend_surface_arc(
    a: &NurbsSurface,
    edge_a: Edge,
    b: &NurbsSurface,
    edge_b: Edge,
    level_a: Level,
    level_b: Level,
    tangent_scale_a: f64,
    tangent_scale_b: f64,
    law: TangentLaw,
) -> Result<NurbsSurface, Error> {
    let ka = check_order(level_a)?;
    let kb = check_order(level_b)?;
    if a.is_rational() || b.is_rational() {
        return Err(Error::Invalid("Blend Surface needs non-rational surfaces".into()));
    }
    let ma = a.with_edge_at_v1(edge_a);
    let mut mb = b.with_edge_at_v1(edge_b);
    let row = |s: &NurbsSurface| -> Vec<Vec3> { (0..s.count_u).map(|i| s.cp(i, s.count_v - 1)).collect() };
    {
        let (ra, rb) = (row(&ma), row(&mb));
        if ra[0].distance(rb[rb.len() - 1]) < ra[0].distance(rb[0]) {
            mb = mb.reversed_u();
        }
    }
    // As Alias: the edges made compatible (the lower degree raised, the knots of each inserted into the
    // other), at least degree 2 along (Alias' blend between two straight edges is degree 2).
    let (mut ma, mut mb) = compatible_u(&ma, &mb)?;
    if ma.degree_u < 2 {
        use crate::degree::surface_with_degree;
        ma = surface_with_degree(&ma, true, 2)?.0;
        mb = surface_with_degree(&mb, true, 2)?.0;
        mb.knots_u = ma.knots_u.clone();
    }
    let ra = row(&ma);
    let rb = row(&mb);
    let same_knots = ma.knots_u.len() == mb.knots_u.len()
        && ma.knots_u.iter().zip(&mb.knots_u).all(|(x, y)| (x - y).abs() <= 1e-12 * (1.0 + x.abs()));
    if ma.degree_u != mb.degree_u || ma.count_u != mb.count_u || !same_knots {
        return Err(Error::Invalid(
            "edges are not compatible: same degree, knots and control-point count are required along both edges".into(),
        ));
    }
    if !(clamped_end(&ma.knots_v, ma.degree_v) && clamped_end(&mb.knots_v, mb.degree_v)) {
        return Err(Error::Invalid("both surfaces must be clamped at the chosen edges".into()));
    }
    let degree = (ka + kb + 1).max(3);
    let nv = degree + 1;
    let mut pts = Vec::with_capacity(ma.count_u * nv);
    for i in 0..ma.count_u {
        for j in 0..nv {
            let t = j as f64 / degree as f64;
            pts.push(ra[i] + (rb[i] - ra[i]) * t);
        }
    }
    let ruled = NurbsSurface::new(ma.degree_u, degree, ma.knots_u.clone(), crate::basis::bezier_knots(degree), ma.count_u, nv, pts, None)?;
    let n = ra.len();
    let (reach_a, reach_b) = match law {
        TangentLaw::Chord => (None, None),
        _ if ka != 1 || kb != 1 => (None, None),
        _ => blend_tangents(&ma, &mb, law == TangentLaw::AliasAlong)?,
    };
    let ends = Reach::Ends(ra[0].distance(rb[0]), ra[n - 1].distance(rb[n - 1]));
    let (reach_a, reach_b) = (reach_a.unwrap_or_else(|| ends.clone()), reach_b.unwrap_or(ends));
    let s1 = align_surface_inner(&ma, Edge::V1, &ruled, Edge::V0, &AlignOptions { continuity: level_a, tangent_scale: tangent_scale_a, ..Default::default() }, Some(reach_a))?;
    let s2 = align_surface_inner(&mb, Edge::V1, &s1.result, Edge::V1, &AlignOptions { continuity: level_b, tangent_scale: tangent_scale_b, ..Default::default() }, Some(reach_b))?;
    Ok(s2.result)
}

fn column(s: &NurbsSurface, i: usize) -> NurbsCurve {
    NurbsCurve {
        degree: s.degree_v,
        knots: s.knots_v.clone(),
        points: (0..s.count_v).map(|j| s.cp(i, j)).collect(),
        weights: None,
    }
}

/// Align surface `slave` (edge `slave_edge`) to surface `master` (edge `master_edge`).
///
/// Both surfaces must be non-rational and share the same degree, knots and
/// control-point count along the common boundary (make them compatible first
/// with knot insertion / degree elevation). The boundary may run in opposite
/// directions on the two surfaces.
pub fn align_surface(master: &NurbsSurface, master_edge: Edge, slave: &NurbsSurface, slave_edge: Edge, opts: &AlignOptions) -> Result<AlignResult<NurbsSurface>, Error> {
    align_surface_inner(master, master_edge, slave, slave_edge, opts, None)
}

/// Align with b1 per control column (Freeform Blend, as Alias 2027: alias_check/FREEFORM_BLEND_2027.md):
/// `chords` = the blend's chord at the slave's u start and u end; b1 there makes the slave's first
/// derivative across as long as the chord (a cubic's tangent CV a third of the chord from the edge), and
/// in between b1 runs linearly with the chord length along the master edge's control polygon. The
/// returned betas hold the first column's b1.
fn align_surface_inner(
    master: &NurbsSurface,
    master_edge: Edge,
    slave: &NurbsSurface,
    slave_edge: Edge,
    opts: &AlignOptions,
    chords: Option<Reach>,
) -> Result<AlignResult<NurbsSurface>, Error> {
    let k = check_order(opts.continuity)?;
    if master.is_rational() {
        return Err(Error::Invalid("surface Align needs a non-rational master".into()));
    }
    let m = master.with_edge_at_v1(master_edge);
    let mut s = slave.with_edge_at_v0(slave_edge);
    // make the boundary run the same way on both
    let (mu0, mu1) = m.domain_u();
    let (su0, su1) = s.domain_u();
    let m_start = m.point(mu0, m.domain_v().1);
    let s_v0 = s.domain_v().0;
    let flip = m_start.distance(s.point(su1, s_v0)) < m_start.distance(s.point(su0, s_v0));
    if flip {
        s = s.reversed_u();
    }
    let _ = mu1;
    // Alias makes the boundaries compatible itself: same degree along the edge (the lower one raised,
    // exact), the same knots (each side gets the other's, shape kept). Only the slave changes; the
    // master copy is refined for the computation only. The slave keeps its own u range.
    let (su0, su1) = s.domain_u();
    let (m2, s2) = compatible_u(&m, &s)?;
    let m = m2;
    s = s2;
    let same_knots = m.knots_u.len() == s.knots_u.len()
        && m.knots_u.iter().zip(&s.knots_u).all(|(a, b)| (a - b).abs() <= 1e-12 * (1.0 + a.abs()));
    if m.degree_u != s.degree_u || m.count_u != s.count_u || !same_knots {
        return Err(Error::Invalid(
            "boundaries are not compatible: same degree, knots and control-point count are required along the shared edge".into(),
        ));
    }
    let far = check_slave(s.degree_v, s.count_v, &s.knots_v, s.is_rational(), k)?;

    let v_end = m.domain_v().1;
    let v_start = s.domain_v().0;
    let pairs: Vec<(Vec<Vec3>, Vec<Vec3>)> = (0..m.count_u)
        .map(|i| (column(&m, i).derivatives(v_end, 3), column(&s, i).derivatives(v_start, 3)))
        .collect();
    let mut betas = default_betas(&pairs, k, opts)?;
    let per_column: Option<Vec<f64>> = match chords {
        Some(Reach::Columns(b)) if k >= 1 => {
            if b.len() != m.count_u {
                return Err(Error::Invalid("blend tangents do not fit the edge".into()));
            }
            Some(b.iter().map(|x| x * opts.tangent_scale).collect())
        }
        Some(Reach::Ends(c0, c1)) if k >= 1 => {
            let (c0, c1) = if flip { (c1, c0) } else { (c0, c1) };
            let n = m.count_u;
            let (m0, m1) = (pairs[0].0[1].norm(), pairs[n - 1].0[1].norm());
            if m0 < 1e-300 || m1 < 1e-300 {
                return Err(Error::Invalid("master has no tangent at the joint".into()));
            }
            let (b0, b1) = (c0 / m0 * opts.tangent_scale, c1 / m1 * opts.tangent_scale);
            let edge: Vec<Vec3> = (0..n).map(|i| m.cp(i, m.count_v - 1)).collect();
            let mut acc = vec![0.0; n];
            for i in 1..n {
                acc[i] = acc[i - 1] + edge[i].distance(edge[i - 1]);
            }
            let total = acc[n - 1];
            Some(
                (0..n)
                    .map(|i| {
                        let f = if total > 0.0 { acc[i] / total } else { i as f64 / (n - 1).max(1) as f64 };
                        b0 + (b1 - b0) * f
                    })
                    .collect(),
            )
        }
        _ => None,
    };
    if let Some(b) = &per_column {
        betas[0] = b[0];
    }
    for (i, (md, _)) in pairs.iter().enumerate() {
        let mut bi = betas;
        if let Some(b) = &per_column {
            bi[0] = b[i];
        }
        let targets = beta_targets(md, bi, k);
        let mut col: Vec<Vec3> = (0..s.count_v).map(|j| s.cp(i, j)).collect();
        solve_start_rows(&mut col, &s.knots_v, s.degree_v, &targets)?;
        for (j, p) in col.into_iter().enumerate() {
            let idx = s.idx(i, j);
            s.points[idx] = p;
        }
    }
    s.weights = None;
    s.knots_u = s.knots_u.iter().map(|k| su0 + k * (su1 - su0)).collect();
    if flip {
        s = s.reversed_u();
    }
    Ok(AlignResult { result: s.undo_edge_at_v0(slave_edge), betas, far_end_affected: far })
}
