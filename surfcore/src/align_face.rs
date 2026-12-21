// SPDX-License-Identifier: Apache-2.0
//! Align a surface edge to a curve lying on another surface (Alias Align with a trimmed edge as the
//! master, and Alignment Type Project onto an untrimmed surface).
//!
//! The contact curve on the master is found for the slave's own edge parameters (Alias' Position
//! Influence 0: the slave keeps its parameterization): the closest points of the trim edge, or the
//! slave's edge projected along a vector or the master's normals. Along that curve a thin strip of the
//! master is built that shares the slave's degree and knots along the edge: its edge is the contact
//! curve and its derivatives across (up to the third) are those of the master surface in the direction
//! perpendicular to the curve, on the side where the master continues (inside the trim, or away from
//! the slave). The slave is then aligned to the strip's edge with [`align_surface`], so G0..G3 hold to
//! the master surface itself across the curve.

use crate::align::{align_surface, AlignOptions, AlignResult};
use crate::align_alias::{align_surface_alias, AliasAlign};
use crate::fit::{basis_row, solve};
use crate::iges_read::project_uv;
use crate::ops::{ray_surface, surface_insert_knot};
use crate::surface::{Edge, NurbsSurface};
use crate::{Error, Vec3};

/// Where on the master the slave's edge goes.
#[derive(Clone, Debug)]
pub enum FaceTarget {
    /// A trim edge of the master: its (u, v) polyline (a trim loop or part of one). The slave's edge
    /// goes to the closest points of it.
    Trim(Vec<(f64, f64)>),
    /// The slave's edge projected onto the master along this direction (Alias Project, Vector X / Y /
    /// Z / View / Picked).
    Project(Vec3),
    /// Projected along the master's normals (Alias Project, Vector Normal): the closest points.
    Normal,
}

/// Result of [`align_surface_to_face`].
#[derive(Clone, Debug)]
pub struct FaceAlign {
    pub align: AlignResult<NurbsSurface>,
    /// The contact curve on the master in (u, v), along the slave's edge (for a curve on surface).
    pub contact: Vec<(f64, f64)>,
    /// Largest distance between the aligned slave edge and the contact curve (how well the slave's
    /// structure along the edge carries the curve).
    pub gap: f64,
}

fn point_in_loops(p: (f64, f64), loops: &[Vec<(f64, f64)>]) -> bool {
    let mut c = false;
    for lp in loops {
        let n = lp.len();
        if n < 3 {
            continue;
        }
        let mut j = n - 1;
        for i in 0..n {
            let (xi, yi) = lp[i];
            let (xj, yj) = lp[j];
            if (yi > p.1) != (yj > p.1) && p.0 < (xj - xi) * (p.1 - yi) / (yj - yi) + xi {
                c = !c;
            }
            j = i;
        }
    }
    c
}

/// Arc-length (in u, v) positions along a polyline.
fn cumulative(uv: &[(f64, f64)]) -> Vec<f64> {
    let mut acc = vec![0.0];
    for w in uv.windows(2) {
        let d = ((w[1].0 - w[0].0).powi(2) + (w[1].1 - w[0].1).powi(2)).sqrt();
        acc.push(acc.last().unwrap() + d);
    }
    acc
}

fn is_closed(uv: &[(f64, f64)]) -> bool {
    let (a, b) = (uv[0], uv[uv.len() - 1]);
    uv.len() > 3 && (a.0 - b.0).abs() < 1e-12 && (a.1 - b.1).abs() < 1e-12
}

/// The point at length position `t` along a (u, v) polyline (wrapping around a closed one).
fn polyline_at(uv: &[(f64, f64)], t: f64) -> (f64, f64) {
    let acc = cumulative(uv);
    let total = *acc.last().unwrap();
    if total <= 0.0 {
        return uv[0];
    }
    let t = if is_closed(uv) { t.rem_euclid(total) } else { t.clamp(0.0, total) };
    let k = acc.partition_point(|&x| x <= t).clamp(1, uv.len() - 1);
    let (a, b) = (acc[k - 1], acc[k]);
    let f = if b > a { (t - a) / (b - a) } else { 0.0 };
    (uv[k - 1].0 + (uv[k].0 - uv[k - 1].0) * f, uv[k - 1].1 + (uv[k].1 - uv[k - 1].1) * f)
}

/// Length position of the point of a (u, v) polyline closest (in 3D) to `q`.
fn closest_position(uv: &[(f64, f64)], pts: &[Vec3], q: Vec3) -> f64 {
    let acc = cumulative(uv);
    let mut best = (f64::MAX, 0.0);
    for k in 0..uv.len() - 1 {
        let (a, b) = (pts[k], pts[k + 1]);
        let ab = b - a;
        let l2 = ab.norm2();
        let f = if l2 > 0.0 { ((q - a).dot(ab) / l2).clamp(0.0, 1.0) } else { 0.0 };
        let d = (a + ab * f).distance(q);
        if d < best.0 {
            best = (d, acc[k] + (acc[k + 1] - acc[k]) * f);
        }
    }
    best.1
}

/// The stretch of a closed trim polyline that the slave's edge (start, middle, end) runs along: the
/// length positions of the closest points of its ends, going the way that passes its middle (used for a
/// loop without corners).
fn trim_span(uv: &[(f64, f64)], pts: &[Vec3], start: Vec3, mid: Vec3, end: Vec3) -> (f64, f64) {
    let total = *cumulative(uv).last().unwrap();
    let (t0, t1) = (closest_position(uv, pts, start), closest_position(uv, pts, end));
    if !is_closed(uv) || total <= 0.0 {
        return (t0, t1);
    }
    let tm = closest_position(uv, pts, mid);
    // forward from t0 to t1 (mod total) or backward
    let fwd = (t1 - t0).rem_euclid(total);
    let on_fwd = (tm - t0).rem_euclid(total) <= fwd;
    if on_fwd { (t0, t0 + fwd) } else { (t0, t0 - (total - fwd)) }
}

/// 3D point at length position `t` of the polyline (its vertices' 3D points interpolated).
fn polyline_point(uv: &[(f64, f64)], pts: &[Vec3], t: f64) -> Vec3 {
    let acc = cumulative(uv);
    let total = *acc.last().unwrap();
    let t = if is_closed(uv) && total > 0.0 { t.rem_euclid(total) } else { t.clamp(0.0, total) };
    let k = acc.partition_point(|&x| x <= t).clamp(1, uv.len() - 1);
    let (a, b) = (acc[k - 1], acc[k]);
    let f = if b > a { (t - a) / (b - a) } else { 0.0 };
    pts[k - 1] + (pts[k] - pts[k - 1]) * f
}

/// The master edge a slave edge goes to on a trim loop, as Alias (Partial off): the loop is split at its
/// corners (turns above 30 degrees) into edges, the one nearest the slave's edge is taken, and the slave's
/// edge runs over its full extent, start to the end nearer the slave's start. Returns length positions
/// (t0, t1) (t1 may pass the loop's end; positions wrap). A loop without two corners, or an open edge,
/// falls back to the closest points of the slave's ends.
fn trim_edge_span(uv: &[(f64, f64)], pts: &[Vec3], edge: &[Vec3]) -> (f64, f64) {
    let (start, end) = (edge[0], edge[edge.len() - 1]);
    let mid = edge[edge.len() / 2];
    if !is_closed(uv) {
        let total = *cumulative(uv).last().unwrap();
        let (a, b) = (polyline_point(uv, pts, 0.0), polyline_point(uv, pts, total));
        return if start.distance(a) + end.distance(b) <= start.distance(b) + end.distance(a) { (0.0, total) } else { (total, 0.0) };
    }
    let acc = cumulative(uv);
    let total = *acc.last().unwrap();
    let n = uv.len() - 1; // distinct vertices
    let dir = |k: usize| -> Option<(f64, f64)> {
        let (a, b) = (uv[k % n], uv[(k + 1) % n]);
        let d = (b.0 - a.0, b.1 - a.1);
        let l = (d.0 * d.0 + d.1 * d.1).sqrt();
        if l > 1e-14 { Some((d.0 / l, d.1 / l)) } else { None }
    };
    let mut corners: Vec<f64> = Vec::new();
    for k in 0..n {
        // the incoming direction: the last non-degenerate segment before vertex k
        let inc = (1..=n).filter_map(|j| dir((k + n - j) % n)).next();
        let out = dir(k);
        if let (Some(i), Some(o)) = (inc, out) {
            if (i.0 * o.0 + i.1 * o.1).clamp(-1.0, 1.0).acos() > 30f64.to_radians() {
                corners.push(acc[k]);
            }
        }
    }
    if corners.len() < 2 {
        return trim_span(uv, pts, start, mid, end);
    }
    let mut best: Option<(f64, f64, f64)> = None;
    for i in 0..corners.len() {
        let a = corners[i];
        let b = if i + 1 < corners.len() { corners[i + 1] } else { corners[0] + total };
        let samples: Vec<Vec3> = (0..=40).map(|k| polyline_point(uv, pts, a + (b - a) * k as f64 / 40.0)).collect();
        let d: f64 = edge.iter().map(|q| samples.iter().map(|p| p.distance(*q)).fold(f64::MAX, f64::min)).sum::<f64>() / edge.len() as f64;
        if best.map_or(true, |x| d < x.0) {
            best = Some((d, a, b));
        }
    }
    let (_, a, b) = best.unwrap();
    let (pa, pb) = (polyline_point(uv, pts, a), polyline_point(uv, pts, b));
    if start.distance(pa) + end.distance(pb) <= start.distance(pb) + end.distance(pa) { (a, b) } else { (b, a) }
}

/// Least-squares fit of values at `us` in the B-spline basis (degree `p`, `knots`, `m` coefficients).
fn fit_row(knots: &[f64], p: usize, m: usize, us: &[f64], vals: &[Vec3]) -> Result<Vec<Vec3>, Error> {
    let rows: Vec<Vec<f64>> = us.iter().map(|&u| basis_row(knots, p, m, u, 0)).collect();
    let mut normal: Vec<(Vec<f64>, Vec3)> = (0..m).map(|_| (vec![0.0; m], Vec3::ZERO)).collect();
    for (r, y) in rows.iter().zip(vals) {
        for a in 0..m {
            if r[a] == 0.0 {
                continue;
            }
            for b in 0..m {
                normal[a].0[b] += r[a] * r[b];
            }
            normal[a].1 = normal[a].1 + *y * r[a];
        }
    }
    solve(normal, m)
}

/// Align the `slave_edge` of `slave` to a curve on `master` (see the module text). `trims`: the
/// master's trim loops in (u, v) (empty: untrimmed); they decide on which side of the curve the master
/// continues. `refine_tol`: `None` keeps the slave's degree and spans along the edge (Alias Explicit
/// Control on); `Some(tol)` inserts knots until the slave's edge follows the curve within `tol`.
pub fn align_surface_to_face(
    master: &NurbsSurface,
    target: &FaceTarget,
    trims: &[Vec<(f64, f64)>],
    slave: &NurbsSurface,
    slave_edge: Edge,
    opts: &AlignOptions,
    refine_tol: Option<f64>,
) -> Result<FaceAlign, Error> {
    if master.is_rational() {
        return Err(Error::Invalid("Align needs a non-rational master surface".into()));
    }
    match target {
        FaceTarget::Project(v) => return align_surface_project(master, Some(*v), slave, slave_edge, opts.continuity, refine_tol),
        FaceTarget::Normal => return align_surface_project(master, None, slave, slave_edge, opts.continuity, refine_tol),
        FaceTarget::Trim(_) => {}
    }
    let (strip, s, uv, gap) = strip_along(master, target, trims, slave.with_edge_at_v0(slave_edge), refine_tol)?;
    let mut align = align_surface(&strip, Edge::V1, &s, Edge::V0, opts)?;
    align.result = align.result.undo_edge_at_v0(slave_edge);
    Ok(FaceAlign { align, contact: uv, gap })
}

/// The same for a trim edge or a curve on surface with Alias' rule and options (align_alias.rs).
pub fn align_surface_to_trim(
    master: &NurbsSurface,
    trim: &[(f64, f64)],
    trims: &[Vec<(f64, f64)>],
    slave: &NurbsSurface,
    slave_edge: Edge,
    o: &AliasAlign,
) -> Result<FaceAlign, Error> {
    if master.is_rational() {
        return Err(Error::Invalid("Align needs a non-rational master surface".into()));
    }
    let s = slave.with_edge_at_v0(slave_edge);
    let (a, b) = s.domain_u();
    let size = s.edge_curve(Edge::V0).points.windows(2).map(|w| w[0].distance(w[1])).sum::<f64>().max(1e-12);
    // the strip follows the curve closely, whatever the slave's own structure (the slave is fitted to it later)
    let mut guide = NurbsSurface { weights: None, ..s.clone() };
    while guide.count_u - guide.degree_u < 8 {
        let mut ks = guide.knots_u.clone();
        ks.retain(|k| *k >= a && *k <= b);
        ks.dedup_by(|x, y| (*x - *y).abs() < 1e-12);
        for w in ks.windows(2) {
            guide = surface_insert_knot(&guide, true, 0.5 * (w[0] + w[1]))?;
        }
    }
    let (strip, _, uv, _) = strip_along(master, &FaceTarget::Trim(trim.to_vec()), trims, guide, Some(1e-9 * size))?;
    let align = align_surface_alias(&strip, Edge::V1, slave, slave_edge, o)?;
    let r = align.result.with_edge_at_v0(slave_edge);
    let v0 = r.domain_v().0;
    let gap = (0..=40)
        .map(|i| {
            let q = r.point(a + (b - a) * i as f64 / 40.0, v0);
            uv.windows(2)
                .map(|w| {
                    let (p0, p1) = (master.point(w[0].0, w[0].1), master.point(w[1].0, w[1].1));
                    let d = p1 - p0;
                    let f = if d.norm2() > 0.0 { ((q - p0).dot(d) / d.norm2()).clamp(0.0, 1.0) } else { 0.0 };
                    master.point(w[0].0 + (w[1].0 - w[0].0) * f, w[0].1 + (w[1].1 - w[0].1) * f).distance(q)
                })
                .fold(f64::MAX, f64::min)
        })
        .fold(0.0, f64::max);
    Ok(FaceAlign { align, contact: uv, gap })
}

/// The strip of the master along the curve (see the module text), in the structure of the slave `s` (its edge at
/// v0) along the edge; with `refine_tol` knots are added to `s` until the strip follows the curve within it, or 64
/// spans. Returns (strip, s, contact curve, gap).
#[allow(clippy::type_complexity)]
fn strip_along(
    master: &NurbsSurface,
    target: &FaceTarget,
    trims: &[Vec<(f64, f64)>],
    mut s: NurbsSurface,
    refine_tol: Option<f64>,
) -> Result<(NurbsSurface, NurbsSurface, Vec<(f64, f64)>, f64), Error> {
    let trim_pts: Option<(Vec<(f64, f64)>, Vec<Vec3>)> = match target {
        FaceTarget::Trim(uv) => {
            if uv.len() < 2 {
                return Err(Error::Invalid("the trim edge has too few points".into()));
            }
            let uv = uv.clone();      // a closed loop repeats its first point at the end; else an open edge
            let pts = uv.iter().map(|&(u, v)| master.point(u, v)).collect();
            Some((uv, pts))
        }
        _ => None,
    };
    for _round in 0..7 {
        let (a, b) = s.domain_u();
        let v0 = s.domain_v().0;
        let p = s.degree_u;
        let spans = s.count_u - p;
        let n = (spans * 10).max(s.count_u * 4).max(24) + 1;
        let us: Vec<f64> = (0..n).map(|i| a + (b - a) * i as f64 / (n - 1) as f64).collect();
        // contact points on the master for the slave's edge points
        let mut uv: Vec<(f64, f64)> = Vec::with_capacity(n);
        let mut guess = None;
        let trim_path = trim_pts.as_ref().map(|(tu, tp)| {
            let edge: Vec<Vec3> = (0..=16).map(|k| s.point(a + (b - a) * k as f64 / 16.0, v0)).collect();
            trim_edge_span(tu, tp, &edge)
        });
        for &u in &us {
            let e = s.point(u, v0);
            let w = match target {
                FaceTarget::Trim(_) => {
                    // the slave's parameter maps proportionally onto the master's trim edge, end to end
                    // (Alias, Partial off: the slave runs over the master edge's full extent)
                    let (tu, _tp) = trim_pts.as_ref().unwrap();
                    let (t0, t1) = trim_path.unwrap();
                    polyline_at(tu, t0 + (t1 - t0) * (u - a) / (b - a))
                }
                FaceTarget::Project(d) => {
                    let hit = ray_surface(master, e, *d, guess).or_else(|| ray_surface(master, e, *d, None));
                    match hit {
                        Some((hu, hv, q)) if (q - e).cross(d.normalized(1e-300).unwrap_or(*d)).norm() < 1e-6 * (1.0 + e.norm()) => (hu, hv),
                        _ => return Err(Error::Invalid(
                            "the projected edge leaves the master surface: the alignment cannot be completed (as Alias)".into())),
                    }
                }
                FaceTarget::Normal => project_uv(master, e, guess),
            };
            guess = Some(w);
            uv.push(w);
        }
        let c: Vec<Vec3> = uv.iter().map(|&(u, v)| master.point(u, v)).collect();
        // the side where the master continues: inside the trim, else away from the slave
        let mut frames = Vec::with_capacity(n);
        let mut vote = 0.0;
        for i in 0..n {
            let (u, v) = uv[i];
            let d = master.derivatives(u, v, 3);
            let (su, sv) = (d[1][0], d[0][1]);
            let nrm = su.cross(sv).normalized(1e-300).ok_or_else(|| Error::Invalid("the master has no normal on the curve".into()))?;
            // across the curve: perpendicular to it in (u, v) (any direction across gives the master's
            // tangent plane and curvature; this one keeps the strip polynomial where the curve is)
            let (ia, ib) = ((i + 1).min(n - 1), i.saturating_sub(1));
            let tuv = (uv[ia].0 - uv[ib].0, uv[ia].1 - uv[ib].1);
            let tl = (tuv.0 * tuv.0 + tuv.1 * tuv.1).sqrt();
            if !(tl > 0.0) || nrm.norm() == 0.0 {
                return Err(Error::Invalid("the contact curve degenerates to a point".into()));
            }
            let w = (-tuv.1 / tl, tuv.0 / tl);
            let bdir = su * w.0 + sv * w.1;
            if trims.is_empty() {
                let slave_in = s.derivatives(us[i], v0, 1)[0][1];
                vote -= bdir.dot(slave_in).signum();
            } else {
                let (du, dv) = master.domain_u();
                let eps = 1e-4 * ((dv - du).abs() + (master.domain_v().1 - master.domain_v().0).abs());
                let wl = (w.0 * w.0 + w.1 * w.1).sqrt().max(1e-300);
                let probe = (u + w.0 / wl * eps, v + w.1 / wl * eps);
                vote += if point_in_loops(probe, trims) { 1.0 } else { -1.0 };
            }
            frames.push((d, w));
        }
        let sgn = if vote >= 0.0 { 1.0 } else { -1.0 };
        // strip rows: the master along the curve and across it, as a cubic Bezier ending at the curve
        let h = 1.0;
        let mut rows: Vec<Vec<Vec3>> = vec![Vec::with_capacity(n); 4];
        for (d, w) in &frames {
            let (mu, mv) = (w.0 * sgn, w.1 * sgn);
            let d1 = d[1][0] * mu + d[0][1] * mv;
            let d2 = d[2][0] * (mu * mu) + d[1][1] * (2.0 * mu * mv) + d[0][2] * (mv * mv);
            let d3 = d[3][0] * (mu * mu * mu) + d[2][1] * (3.0 * mu * mu * mv) + d[1][2] * (3.0 * mu * mv * mv) + d[0][3] * (mv * mv * mv);
            let i = rows[0].len();
            let pt = c[i];
            // derivatives along v toward the curve (v = h at the curve): P' = -D1, P'' = D2, P''' = -D3
            let (q1, q2, q3) = (d1 * -1.0, d2, d3 * -1.0);
            rows[3].push(pt);
            rows[2].push(pt - q1 * (h / 3.0));
            rows[1].push(pt - q1 * (2.0 * h / 3.0) + q2 * (h * h / 6.0));
            rows[0].push(pt - q1 * h + q2 * (h * h / 2.0) - q3 * (h * h * h / 6.0));
        }
        let m = s.count_u;
        let fitted: Vec<Vec<Vec3>> = rows.iter().map(|r| fit_row(&s.knots_u, p, m, &us, r)).collect::<Result<_, _>>()?;
        let mut pts = Vec::with_capacity(m * 4);
        for i in 0..m {
            for row in &fitted {
                pts.push(row[i]);
            }
        }
        let strip = NurbsSurface::new(p, 3, s.knots_u.clone(), vec![0.0, 0.0, 0.0, 0.0, h, h, h, h], m, 4, pts, None)?;
        let gap = us.iter().zip(&c).map(|(&u, q)| strip.point(u, h).distance(*q)).fold(0.0, f64::max);
        let refine = matches!(refine_tol, Some(tol) if gap > tol) && spans < 64;
        if refine {
            let ks: Vec<f64> = {
                let mut k = s.knots_u.clone();
                k.dedup_by(|x, y| (*x - *y).abs() < 1e-12);
                k
            };
            for w in ks.windows(2) {
                s = surface_insert_knot(&s, true, 0.5 * (w[0] + w[1]))?;
            }
            continue;
        }
        return Ok((strip, s, uv, gap));
    }
    Err(Error::Invalid("Align: the slave's edge could not follow the curve within the tolerance".into()))
}

/// Continuity of `slave` along `slave_edge` with the surface `master` it was aligned to (an edge on a trim
/// curve or a projected curve): (largest gap to the master, largest angle between the normals in degrees,
/// largest relative difference of the normal curvature across the edge, 0 when both are flat).
pub fn face_edge_continuity(slave: &NurbsSurface, slave_edge: Edge, master: &NurbsSurface, samples: usize) -> (f64, f64, f64) {
    let s = slave.with_edge_at_v0(slave_edge);
    let (a, b) = s.domain_u();
    let v0 = s.domain_v().0;
    let (mut gap, mut ang, mut dk): (f64, f64, f64) = (0.0, 0.0, 0.0);
    let mut guess = None;
    for k in 0..=samples.max(2) {
        let u = a + (b - a) * k as f64 / samples.max(2) as f64;
        let d = s.derivatives(u, v0, 2);
        let p = d[0][0];
        let (mut mu, mut mv) = project_uv(master, p, guess);
        if p.distance(master.point(mu, mv)) > 1e-6 * s.point(a, v0).distance(s.point(b, v0)).max(p.distance(s.point(a, v0))) {
            // the search can stop at the seam of a closed master: look on its other side too
            let (u2, v2, d2) = crate::ops::surface_closest(master, p);
            if d2 < p.distance(master.point(mu, mv)) {
                (mu, mv) = (u2, v2);
            }
        }
        guess = Some((mu, mv));
        gap = gap.max(p.distance(master.point(mu, mv)));
        let dm = master.derivatives(mu, mv, 2);
        let (Some(nm), Some(ns)) = (dm[1][0].cross(dm[0][1]).normalized(1e-300), d[1][0].cross(d[0][1]).normalized(1e-300)) else { continue };
        ang = ang.max(ns.dot(nm).abs().clamp(0.0, 1.0).acos().to_degrees());
        // normal curvature in the slave's direction across the edge, on the slave and on the master
        let t = d[0][1];
        let ks = d[0][2].dot(ns) / t.norm2().max(1e-300);
        let (g11, g12, g22) = (dm[1][0].dot(dm[1][0]), dm[1][0].dot(dm[0][1]), dm[0][1].dot(dm[0][1]));
        let det = g11 * g22 - g12 * g12;
        if det.abs() < 1e-300 {
            continue;
        }
        let (r1, r2) = (dm[1][0].dot(t), dm[0][1].dot(t));
        let (x, y) = ((g22 * r1 - g12 * r2) / det, (g11 * r2 - g12 * r1) / det);
        let tt = dm[1][0] * x + dm[0][1] * y;
        let km = (dm[2][0] * (x * x) + dm[1][1] * (2.0 * x * y) + dm[0][2] * (y * y)).dot(nm) / tt.norm2().max(1e-300);
        let ks = ks * ns.dot(nm).signum();
        let scale = ks.abs().max(km.abs());
        if scale > 1e-9 {
            dk = dk.max((ks - km).abs() / scale);
        }
    }
    (gap, ang, dk)
}

/// Least-squares solve of scalar unknowns: rows (coefficients, rhs).
fn solve_scalar(rows: &[(Vec<f64>, f64)], m: usize) -> Result<Vec<f64>, Error> {
    let mut normal: Vec<(Vec<f64>, Vec3)> = (0..m).map(|_| (vec![0.0; m], Vec3::ZERO)).collect();
    for (r, y) in rows {
        for a in 0..m {
            if r[a] == 0.0 {
                continue;
            }
            for b in 0..m {
                normal[a].0[b] += r[a] * r[b];
            }
            normal[a].1.x += r[a] * y;
        }
    }
    // a tiny ridge keeps columns that no sample reaches at 0
    for (a, row) in normal.iter_mut().enumerate() {
        row.0[a] += 1e-12;
    }
    Ok(solve(normal, m)?.into_iter().map(|v| v.x).collect())
}

/// Alias Project alignment: every CV of the slave's first rows moves only along the projection vector
/// (or along the master's normal, `dir` None): the edge row so that the edge lies on the master, the next
/// rows so that the slave is tangent (G1), curvature continuous (G2) and curvature-rate continuous (G3) to
/// the master along the edge; the other coordinates of the CVs stay (alias_check/ALIGN_FACE_2027.md).
pub fn align_surface_project(
    master: &NurbsSurface,
    dir: Option<Vec3>,
    slave: &NurbsSurface,
    slave_edge: Edge,
    continuity: crate::continuity::Level,
    refine_tol: Option<f64>,
) -> Result<FaceAlign, Error> {
    use crate::basis::{basis_derivatives, find_span};
    if master.is_rational() || slave.is_rational() {
        return Err(Error::Invalid("Align needs non-rational surfaces".into()));
    }
    let k = continuity.order().ok_or_else(|| Error::Invalid("choose G0, G1, G2 or G3".into()))?;
    let d = match dir {
        Some(v) => Some(v.normalized(1e-300).ok_or_else(|| Error::Invalid("the projection vector is zero".into()))?),
        None => None,
    };
    let mut s = slave.with_edge_at_v0(slave_edge);
    for _round in 0..7 {
        let (a, b) = s.domain_u();
        let (p, q) = (s.degree_u, s.degree_v);
        let (m, nv) = (s.count_u, s.count_v);
        if nv < k + 1 {
            return Err(Error::Invalid("the slave has too few CV rows for this continuity".into()));
        }
        let v0 = s.domain_v().0;
        let span = find_span(&s.knots_v, q, nv, v0);
        let dv = basis_derivatives(&s.knots_v, q, span, v0, k.max(1));
        // D[r][j]: r-th derivative at the edge of the j-th basis function across (clamped: j <= r count)
        let dk = |r: usize, j: usize| -> f64 { if span == q && j <= q { dv[r][j] } else { 0.0 } };
        let spans = m - p;
        let n = (spans * 10).max(m * 4).max(24) + 1;
        let us: Vec<f64> = (0..n).map(|i| a + (b - a) * i as f64 / (n - 1) as f64).collect();
        let rows_n: Vec<Vec<f64>> = us.iter().map(|&u| crate::fit::basis_row(&s.knots_u, p, m, u, 0)).collect();
        // per column the direction its CVs move in
        let mut guess = None;
        let mut dirs = Vec::with_capacity(m);
        for i in 0..m {
            let c = s.cp(i, 0);
            dirs.push(match d {
                Some(v) => v,
                None => {
                    let (mu, mv) = project_uv(master, c, guess);
                    guess = Some((mu, mv));
                    let dd = master.derivatives(mu, mv, 1);
                    dd[1][0].cross(dd[0][1]).normalized(1e-300).ok_or_else(|| Error::Invalid("the master has no normal".into()))?
                }
            });
        }
        let mut cv: Vec<Vec<Vec3>> = (0..m).map(|i| (0..nv).map(|j| s.cp(i, j)).collect()).collect();
        // row 0: the edge onto the master
        let mut guess = None;
        let mut targets = Vec::with_capacity(n);
        for &u in &us {
            let e = s.point(u, v0);
            let (mu, mv) = match d {
                Some(v) => match ray_surface(master, e, v, guess).or_else(|| ray_surface(master, e, v, None)) {
                    Some((hu, hv, hit)) if (hit - e).cross(v).norm() < 1e-6 * (1.0 + e.norm()) => (hu, hv),
                    _ => return Err(Error::Invalid(
                        "the projected edge leaves the master surface: the alignment cannot be completed (as Alias)".into())),
                },
                None => project_uv(master, e, guess),
            };
            guess = Some((mu, mv));
            targets.push(master.point(mu, mv));
        }
        // minimize |sum_i N_i (P_i + l_i d_i) - C|^2 over the scalars l_i
        {
            let mut eqs = Vec::with_capacity(3 * n);
            for (mi, row) in rows_n.iter().enumerate() {
                let cur: Vec3 = (0..m).fold(Vec3::ZERO, |acc, i| acc + cv[i][0] * row[i]);
                let r = targets[mi] - cur;
                for c in 0..3 {
                    let coef: Vec<f64> = (0..m).map(|i| row[i] * [dirs[i].x, dirs[i].y, dirs[i].z][c]).collect();
                    eqs.push((coef, [r.x, r.y, r.z][c]));
                }
            }
            let l = solve_scalar(&eqs, m)?;
            for i in 0..m {
                cv[i][0] = cv[i][0] + dirs[i] * l[i];
            }
        }
        // the master's frame at the new edge
        let mut frames = Vec::with_capacity(n);
        let mut guess = None;
        let mut gap: f64 = 0.0;
        let mut uv = Vec::with_capacity(n);
        for (mi, row) in rows_n.iter().enumerate() {
            let e: Vec3 = (0..m).fold(Vec3::ZERO, |acc, i| acc + cv[i][0] * row[i]);
            let start = match guess {
                Some(g) => g,
                None => project_uv(master, targets[mi], None),
            };
            let (mu, mv) = project_uv(master, e, Some(start));
            guess = Some((mu, mv));
            gap = gap.max(master.point(mu, mv).distance(e));
            uv.push((mu, mv));
            frames.push(master.derivatives(mu, mv, 3));
        }
        if matches!(refine_tol, Some(tol) if gap > tol) && spans < 64 {
            let mut ks = s.knots_u.clone();
            ks.dedup_by(|x, y| (*x - *y).abs() < 1e-12);
            for w in ks.windows(2) {
                s = surface_insert_knot(&s, true, 0.5 * (w[0] + w[1]))?;
            }
            continue;
        }
        // the cross derivatives of the slave along the edge: s_r(t) = sum_i N_i(t) sum_j D_rj P_ij
        let cross = |cv: &Vec<Vec<Vec3>>, r: usize, row: &[f64]| -> Vec3 {
            (0..m).fold(Vec3::ZERO, |acc, i| {
                let col = (0..=r.min(nv - 1)).fold(Vec3::ZERO, |c, j| c + cv[i][j] * dk(r, j));
                acc + col * row[i]
            })
        };
        for r in 1..=k {
            let mut eqs = Vec::with_capacity(n);
            for (mi, row) in rows_n.iter().enumerate() {
                let f = &frames[mi];
                let (su, sv) = (f[1][0], f[0][1]);
                let nrm = match su.cross(sv).normalized(1e-300) {
                    Some(x) => x,
                    None => continue,
                };
                let s1 = cross(&cv, 1, row);
                let (g11, g12, g22) = (su.dot(su), su.dot(sv), sv.dot(sv));
                let det = g11 * g22 - g12 * g12;
                if det.abs() < 1e-300 {
                    continue;
                }
                // (du, dv) of a tangent vector
                let tang = |x: Vec3| -> (f64, f64) {
                    let (r1, r2) = (su.dot(x), sv.dot(x));
                    ((g22 * r1 - g12 * r2) / det, (g11 * r2 - g12 * r1) / det)
                };
                let want = match r {
                    1 => 0.0,
                    2 => {
                        let (x, y) = tang(s1);
                        (f[2][0] * (x * x) + f[1][1] * (2.0 * x * y) + f[0][2] * (y * y)).dot(nrm)
                    }
                    _ => {
                        let (x, y) = tang(s1);
                        let s2 = cross(&cv, 2, row);
                        let quad = f[2][0] * (x * x) + f[1][1] * (2.0 * x * y) + f[0][2] * (y * y);
                        let (x2, y2) = tang(s2 - quad);
                        let cubic = f[3][0] * (x * x * x) + f[2][1] * (3.0 * x * x * y) + f[1][2] * (3.0 * x * y * y) + f[0][3] * (y * y * y);
                        let mixed = f[2][0] * (x * x2) + f[1][1] * (x * y2 + x2 * y) + f[0][2] * (y * y2);
                        (cubic + mixed * 3.0).dot(nrm)
                    }
                };
                let cur = cross(&cv, r, row).dot(nrm);
                let coef: Vec<f64> = (0..m).map(|i| row[i] * dk(r, r) * dirs[i].dot(nrm)).collect();
                eqs.push((coef, want - cur));
            }
            if eqs.iter().all(|(c, _)| c.iter().all(|x| x.abs() < 1e-14)) {
                return Err(Error::Invalid("the vector lies in the master's tangent plane: the CVs cannot move along it".into()));
            }
            let l = solve_scalar(&eqs, m)?;
            for i in 0..m {
                cv[i][r] = cv[i][r] + dirs[i] * l[i];
            }
        }
        let mut out = s.clone();
        for i in 0..m {
            for j in 0..nv {
                let idx = out.idx(i, j);
                out.points[idx] = cv[i][j];
            }
        }
        out.weights = None;
        let far = nv < 2 * (k + 1);
        return Ok(FaceAlign {
            align: AlignResult { result: out.undo_edge_at_v0(slave_edge), betas: [0.0; 3], far_end_affected: far },
            contact: uv,
            gap,
        });
    }
    Err(Error::Invalid("Align: the slave's edge could not follow the projection within the tolerance".into()))
}
