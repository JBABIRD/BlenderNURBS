// SPDX-License-Identifier: Apache-2.0
//! Diagnostics: deviation (closest points that respect trims), matching across edges
//! (G0 gap, G1 normal angle, G2 relative curvature difference as in ICEM Surf's matching
//! diagnosis), curvature of plane sections, closest points between two curves.

use crate::curve::NurbsCurve;
use crate::iges_read::project_uv;
use crate::surface::NurbsSurface;
use crate::Vec3;

/// Trim loops in (u, v): outer first, then holes. Empty = untrimmed.
pub type Loops = Vec<Vec<(f64, f64)>>;

/// Even-odd test over all loops (empty loops: everything is inside).
pub fn inside_loops(loops: &Loops, uv: (f64, f64)) -> bool {
    let mut real = false;
    let mut inside = false;
    for lp in loops {
        if lp.len() < 3 {
            continue;
        }
        real = true;
        let n = lp.len();
        let mut j = n - 1;
        for i in 0..n {
            let (xi, yi) = lp[i];
            let (xj, yj) = lp[j];
            if (yi > uv.1) != (yj > uv.1) && uv.0 < (xj - xi) * (uv.1 - yi) / (yj - yi) + xi {
                inside = !inside;
            }
            j = i;
        }
    }
    !real || inside
}

/// Result of a closest-point query on a (possibly trimmed) face.
#[derive(Clone, Copy, Debug)]
pub struct Closest {
    pub u: f64,
    pub v: f64,
    pub point: Vec3,
    pub dist: f64,
    /// Unit normal of the surface at (u, v) (zero where degenerate).
    pub normal: Vec3,
    /// True when the closest point lies on a trim boundary (the free projection fell outside).
    pub on_trim: bool,
}

/// A surface with its trim loops and dense boundary samples for closest-point queries.
pub struct Face<'a> {
    pub surface: &'a NurbsSurface,
    pub loops: &'a Loops,
    /// (uv, point) along all loops, each loop closed.
    boundary: Vec<Vec<((f64, f64), Vec3)>>,
}

impl<'a> Face<'a> {
    pub fn new(surface: &'a NurbsSurface, loops: &'a Loops) -> Self {
        let mut boundary = Vec::new();
        for lp in loops.iter().filter(|l| l.len() >= 3) {
            let mut out = Vec::new();
            for i in 0..lp.len() {
                let a = lp[i];
                let b = lp[(i + 1) % lp.len()];
                for k in 0..4 {
                    let t = k as f64 / 4.0;
                    let uv = (a.0 + (b.0 - a.0) * t, a.1 + (b.1 - a.1) * t);
                    out.push((uv, surface.point(uv.0, uv.1)));
                }
            }
            let first = out[0];
            out.push(first);
            boundary.push(out);
        }
        Face { surface, loops, boundary }
    }

    fn at(&self, u: f64, v: f64, p: Vec3, on_trim: bool) -> Closest {
        let d = self.surface.derivatives(u, v, 1);
        let n = self.surface.unit_normal(u, v, d[1][0], d[0][1]);
        Closest { u, v, point: d[0][0], dist: d[0][0].distance(p), normal: n, on_trim }
    }

    /// Closest point of the trimmed face to p. `guess`: start (u, v) for Newton (None: grid search).
    pub fn closest(&self, p: Vec3, guess: Option<(f64, f64)>) -> Closest {
        let (u, v) = project_uv(self.surface, p, guess);
        let free = self.at(u, v, p, false);
        if self.boundary.is_empty() || inside_loops(self.loops, (u, v)) {
            return free;
        }
        // nearest boundary sample, then refine on the two neighbouring segments
        let mut best = (0usize, 0usize, f64::MAX);
        for (li, lp) in self.boundary.iter().enumerate() {
            for (k, (_, q)) in lp.iter().enumerate() {
                let d = q.distance(p);
                if d < best.2 {
                    best = (li, k, d);
                }
            }
        }
        let lp = &self.boundary[best.0];
        let mut cand = (lp[best.1].0, best.2);
        // the two segments at that sample; the loop is closed (its last sample repeats the first), so
        // the first sample's other neighbour is the second-to-last one
        let n = lp.len() - 1;
        let i = best.1 % n;
        for (a, b) in [((i + n - 1) % n, i), (i, i + 1)] {
            let (ua, ub) = (lp[a].0, lp[b].0);
            let f = |t: f64| {
                let uv = (ua.0 + (ub.0 - ua.0) * t, ua.1 + (ub.1 - ua.1) * t);
                (uv, self.surface.point(uv.0, uv.1).distance(p))
            };
            // golden section on [0, 1]
            let (mut lo, mut hi) = (0.0f64, 1.0f64);
            let g = 0.5 * (5f64.sqrt() - 1.0);
            for _ in 0..40 {
                let x1 = hi - g * (hi - lo);
                let x2 = lo + g * (hi - lo);
                if f(x1).1 < f(x2).1 {
                    hi = x2;
                } else {
                    lo = x1;
                }
            }
            let r = f(0.5 * (lo + hi));
            if r.1 < cand.1 {
                cand = r;
            }
        }
        self.at(cand.0 .0, cand.0 .1, p, true)
    }
}

/// The points project_uv looks at for its start (25 x 25 over the domain), kept for many queries of one surface.
struct SearchGrid {
    start: (f64, f64),
    at: Vec<((f64, f64), Vec3)>,
}

impl SearchGrid {
    fn new(s: &NurbsSurface) -> Self {
        let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
        let mut at = Vec::with_capacity(625);
        for i in 0..=24 {
            for j in 0..=24 {
                let (u, v) = (u0 + (u1 - u0) * i as f64 / 24.0, v0 + (v1 - v0) * j as f64 / 24.0);
                at.push(((u, v), s.point(u, v)));
            }
        }
        SearchGrid { start: (u0, v0), at }
    }

    /// The same (u, v) as project_uv's own search.
    fn nearest(&self, p: Vec3) -> (f64, f64) {
        let mut best = (self.start, f64::MAX);
        for &(uv, q) in &self.at {
            let d = q.distance(p);
            if d < best.1 {
                best = (uv, d);
            }
        }
        best.0
    }
}

/// Closest points on a face for many points; each query starts from the previous result when
/// that is closer than a fresh grid search would need (points given in order along a path).
pub fn face_closest_many(face: &Face, pts: &[Vec3]) -> Vec<Closest> {
    let many = pts.len() > 64;
    // (a few points: project_uv's own search, which keeps the grid; a deviation's minimum is searched for point by point on the same surface)
    let grid = many.then(|| SearchGrid::new(face.surface));
    let fresh = crate::par::map_if(many, pts, 16, |&p| face.closest(p, grid.as_ref().map(|g| g.nearest(p))));
    // nearly always the point before keeps its fresh result: started from that on all cores, again where it did not
    let at: Vec<usize> = (1..pts.len()).collect();
    let next = crate::par::map_if(many, &at, 16, |&i| face.closest(pts[i], Some((fresh[i - 1].u, fresh[i - 1].v))));
    let mut out: Vec<Closest> = Vec::with_capacity(pts.len());
    let mut other = false; // the point before took another result than its fresh one
    for (i, &c) in fresh.iter().enumerate() {
        let w = match i {
            0 => c,
            _ if other => face.closest(pts[i], Some((out[i - 1].u, out[i - 1].v))),
            _ => next[i - 1],
        };
        other = w.dist < c.dist - 1e-12;
        out.push(if other { w } else { c });
    }
    out
}

/// [`face_closest_many`] of an untrimmed surface for many paths at once, on all cores: the same results path by path.
pub fn surface_closest_runs(s: &NurbsSurface, runs: &[&[Vec3]]) -> Vec<Vec<Closest>> {
    let none = Loops::new();
    let face = Face::new(s, &none);
    let work = |r: &&[Vec3]| face_closest_many(&face, r);
    // (starting the threads takes about as long as ten points)
    crate::par::map_if(runs.len() > 1 && runs.iter().map(|r| r.len()).sum::<usize>() >= 64, runs, 1, work)
}

/// Closest point on a curve for many points: (u, point).
pub fn curve_closest_many(c: &NurbsCurve, pts: &[Vec3]) -> Vec<(f64, Vec3)> {
    crate::par::map_if(pts.len() > 64, pts, 16, |&p| {
        let u = c.closest_param(p);
        (u, c.point(u))
    })
}

/// Samples of a curve between normalized parameters t0..t1 (0..1 of the domain): `per_span`
/// points per knot span (Alias' "# Per Span"), or, with `by_length`, `per_span` x spans points
/// evenly by arc length. Returns (u, point, unit tangent).
pub fn curve_samples(c: &NurbsCurve, per_span: usize, t0: f64, t1: f64, by_length: bool) -> Vec<(f64, Vec3, Vec3)> {
    let (lo, hi) = c.domain();
    let (a, b) = (lo + (hi - lo) * t0.clamp(0.0, 1.0), lo + (hi - lo) * t1.clamp(0.0, 1.0));
    let (a, b) = if a <= b { (a, b) } else { (b, a) };
    let all = c.sample_params(per_span.max(1));
    let mut us: Vec<f64> = all.into_iter().filter(|&u| u > a && u < b).collect();
    us.insert(0, a);
    us.push(b);
    if by_length {
        // dense polyline, then even arc length
        let n = (us.len() - 1).max(1);
        let dense: Vec<f64> = (0..=n * 16).map(|i| a + (b - a) * i as f64 / (n * 16) as f64).collect();
        let pts: Vec<Vec3> = dense.iter().map(|&u| c.point(u)).collect();
        let mut acc = vec![0.0];
        for w in pts.windows(2) {
            acc.push(acc.last().unwrap() + w[0].distance(w[1]));
        }
        let total = *acc.last().unwrap();
        us = (0..=n)
            .map(|i| {
                let s = total * i as f64 / n as f64;
                let k = acc.partition_point(|&x| x < s).clamp(1, acc.len() - 1);
                let f = if acc[k] > acc[k - 1] { (s - acc[k - 1]) / (acc[k] - acc[k - 1]) } else { 0.0 };
                dense[k - 1] + (dense[k] - dense[k - 1]) * f
            })
            .collect();
    }
    us.iter()
        .map(|&u| {
            let d = c.derivatives(u, 1);
            (u, d[0], d[1].normalized(1e-300).unwrap_or(Vec3::ZERO))
        })
        .collect()
}

/// One sample of a matching diagnosis across an edge.
#[derive(Clone, Copy, Debug)]
pub struct MatchSample {
    pub pa: Vec3,
    pub pb: Vec3,
    /// Δ0: position gap.
    pub gap: f64,
    /// Δ1: angle between the normals in degrees (orientation ignored).
    pub angle_deg: f64,
    /// Normal curvature across the edge on a and on b (b's sign follows a's normal).
    pub ka: f64,
    pub kb: f64,
    /// Δ2: |ka - kb| / (|ka| + |kb|), 0 where both are flat.
    pub d2: f64,
    /// Unit normal of a, and the direction across the edge in a's tangent plane.
    pub na: Vec3,
    pub across: Vec3,
}

/// Matching diagnosis: surface a at the (u, v) samples `uvs_a` along an edge (in order) against
/// face b. The cross direction is a's normal x the edge tangent (a's derivative along the samples' uv direction).
pub fn edge_match(a: &NurbsSurface, uvs_a: &[(f64, f64)], b: &Face) -> Vec<MatchSample> {
    let fa: Vec<_> = uvs_a.iter().map(|&(u, v)| a.frame_in(u, v)).collect();
    let pts: Vec<Vec3> = fa.iter().map(|f| f.point).collect();
    let cb = face_closest_many(b, &pts);
    let n = pts.len();
    (0..n)
        .map(|i| {
            let (p, q) = (if i > 0 { i - 1 } else { i }, if i + 1 < n { i + 1 } else { i });
            let f = &fa[i];
            // the edge's tangent: the surface derivative along the samples' uv direction (exact on an
            // isoparametric edge, as Alias 2027.1 measures); the chord of the neighbours as a fallback
            let (du, dv) = (uvs_a[q].0 - uvs_a[p].0, uvs_a[q].1 - uvs_a[p].1);
            let t = (f.su * du + f.sv * dv)
                .normalized(1e-300)
                .or_else(|| (pts[q] - pts[p]).normalized(1e-300))
                .unwrap_or(Vec3::ZERO);
            let across = f.normal.cross(t).normalized(1e-300).unwrap_or(Vec3::ZERO);
            let c = cb[i];
            let fb = b.surface.frame_in(c.u, c.v);
            let sgn = if f.normal.dot(fb.normal) < 0.0 { -1.0 } else { 1.0 };
            let ka = f.normal_curvature(across);
            let kb = sgn * fb.normal_curvature(across);
            let s = ka.abs() + kb.abs();
            let d2 = if s < 1e-12 { 0.0 } else { (ka - kb).abs() / s };
            let cosang = f.normal.dot(fb.normal).abs().min(1.0);
            MatchSample {
                pa: f.point,
                pb: c.point,
                gap: c.dist,
                angle_deg: cosang.acos().to_degrees(),
                ka,
                kb,
                d2,
                na: f.normal,
                across,
            }
        })
        .collect()
}

/// Curvature vector of a plane section of `s` at (u, v): the section curve's tangent is
/// n x plane_normal; its curvature follows from the normal curvature (Meusnier).
/// Returns (point, curvature vector) - zero vector where the plane is tangent to the surface.
pub fn section_curvature(s: &NurbsSurface, uv: (f64, f64), plane_normal: Vec3) -> (Vec3, Vec3) {
    let f = s.frame(uv.0, uv.1);
    let t = match f.normal.cross(plane_normal).normalized(1e-12) {
        Some(t) => t,
        None => return (f.point, Vec3::ZERO),
    };
    let m = plane_normal.cross(t); // in the plane, across the section
    let c = m.dot(f.normal);
    if c.abs() < 1e-9 {
        return (f.point, Vec3::ZERO);
    }
    let kn = f.normal_curvature(t);
    (f.point, m * (kn / c))
}

/// Closest pair between two curves: (ua, ub, distance). Coarse sampling of a, closest on b,
/// then alternating refinement.
pub fn curve_curve_closest(a: &NurbsCurve, b: &NurbsCurve) -> (f64, f64, f64) {
    let mut best = (0.0, 0.0, f64::MAX);
    for u in a.sample_params(16) {
        let p = a.point(u);
        let w = b.closest_param(p);
        let d = b.point(w).distance(p);
        if d < best.2 {
            best = (u, w, d);
        }
    }
    let (mut ua, mut ub) = (best.0, best.1);
    for _ in 0..50 {
        let na = a.closest_param_near(b.point(ub), ua);
        let nb = b.closest_param_near(a.point(na), ub);
        let done = (na - ua).abs() < 1e-14 && (nb - ub).abs() < 1e-14;
        ua = na;
        ub = nb;
        if done {
            break;
        }
    }
    (ua, ub, a.point(ua).distance(b.point(ub)))
}
