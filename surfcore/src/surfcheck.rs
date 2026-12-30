// SPDX-License-Identifier: Apache-2.0
//! What the Surface Checker measures on the surfaces of a finished part (lengths in mm):
//!
//! * the shared edges: which surfaces run along each other, each edge once, and along it the gap, the kink, the curvature
//!   and the change of curvature across the edge on both sides (G0 to G3),
//! * each surface for itself: the lengths of its edges, its width, folds, CV rows running back, waves, trims that cross,
//! * surfaces lying on other surfaces.
//!
//! Only numbers come out; what is allowed is decided by the caller.
//!
//! Across an edge both surfaces are cut by the plane square to the edge. The curve of that cut leaves surface a and goes on
//! in surface b. With T its unit tangent and n the surface normal (which lies in the plane), its curvature is k = x''.n and
//! its change per length is k' = x'''.n, x being the cut by its own arc length s. With x(s) = S(u(s), v(s)), w = (u', v'):
//!     x''  = D2S(w, w) + DS(w')              k  = n.D2S(w, w)
//!     x''' = D3S(w, w, w) + 3 D2S(w, w') + DS(w'')      k' = n.(D3S(w, w, w) + 3 D2S(w, w'))
//! and w' from DS(w') = - the part of D2S(w, w) in the tangent plane. None of it depends on the parameters u, v.

use std::collections::HashMap;

use crate::diagnose::{inside_loops, Face, Loops};
use crate::par;
use crate::surface::NurbsSurface;
use crate::Vec3;

type Uv = (f64, f64);

/// Vertices of a trim closer together than this (mm) are one.
const ONE_POINT: f64 = 5e-4;

/// Stored trims lie this far (mm) beside the true edge without anybody seeing it.
const TRIM_FINE: f64 = 2e-3;

/// One edge of a surface: its boundary from corner to corner.
pub struct Side {
    uv: Vec<Uv>,
    p: Vec<Vec3>,
    /// length along the edge up to each vertex
    s: Vec<f64>,
    /// direction in (u, v) per mm at each vertex, rounded over the corners of the stored polyline
    dir: Vec<Uv>,
    /// how far the true edge may lie beside each piece of the stored polyline
    sag: Vec<f64>,
    /// the surface lies to the left of the edge's direction in (u, v)
    left: bool,
    /// an edge without corners: its end is its start
    ring: bool,
}

/// A place on an edge.
struct At {
    uv: Uv,
    dir: Uv,
    sag: f64,
}

impl Side {
    pub fn length(&self) -> f64 {
        *self.s.last().unwrap_or(&0.0)
    }

    fn at(&self, s: f64) -> At {
        let n = self.s.len();
        let k = self.s.partition_point(|&x| x <= s).clamp(1, n - 1) - 1;
        let l = self.s[k + 1] - self.s[k];
        let t = if l > 0.0 { ((s - self.s[k]) / l).clamp(0.0, 1.0) } else { 0.0 };
        let mix = |a: Uv, b: Uv| (a.0 + (b.0 - a.0) * t, a.1 + (b.1 - a.1) * t);
        At { uv: mix(self.uv[k], self.uv[k + 1]), dir: mix(self.dir[k], self.dir[k + 1]), sag: self.sag[k] }
    }
}

/// A surface of the part, ready to be measured.
pub struct Part {
    pub surface: NurbsSurface,
    pub loops: Loops,
    pub trimmed: bool,
    pub sides: Vec<Side>,
    size: f64,
    closed: (bool, bool),
    /// the box around its CVs
    bounds: (Vec3, Vec3),
}

fn sub(a: Uv, b: Uv) -> Uv {
    (a.0 - b.0, a.1 - b.1)
}

fn lerp(a: Uv, b: Uv, t: f64) -> Uv {
    (a.0 + (b.0 - a.0) * t, a.1 + (b.1 - a.1) * t)
}

fn first(s: &NurbsSurface, uv: Uv) -> (Vec3, Vec3, Vec3) {
    let d = s.derivatives(uv.0, uv.1, 1);
    (d[0][0], d[1][0], d[0][1])
}

fn spans(k: &[f64], deg: usize, count: usize) -> Vec<f64> {
    let (lo, hi) = (k[deg], k[count]);
    let eps = 1e-9 * (hi - lo);
    let mut out = vec![lo];
    for &x in &k[deg..=count] {
        if x > out[out.len() - 1] + eps && x < hi - eps {
            out.push(x);
        }
    }
    out.push(hi);
    out
}

impl Part {
    /// `loops` empty: the surface's own four edges. `corner`: a trim turning by more than this (degrees) starts a new edge.
    pub fn new(surface: NurbsSurface, loops: Loops, corner: f64) -> Part {
        let o = surface.points[0];
        let size = surface.points.iter().fold(0.0f64, |m, p| m.max(p.distance(o)));
        let loops: Loops = loops.into_iter().filter(|l| l.len() >= 3).collect();
        let closed = crate::ops::closed_directions(&surface);
        let trimmed = !loops.is_empty();
        let bounds = surface.points.iter().fold((o, o), |b, p| {
            (Vec3::new(b.0.x.min(p.x), b.0.y.min(p.y), b.0.z.min(p.z)), Vec3::new(b.1.x.max(p.x), b.1.y.max(p.y), b.1.z.max(p.z)))
        });
        let mut part = Part { surface, loops, trimmed, sides: Vec::new(), size: size.max(1e-9), closed, bounds };
        part.sides = if trimmed { part.trim_sides(corner) } else { part.own_sides() };
        part
    }

    /// Whether `p` lies in the box round its CVs or up to `d` beside it.
    pub fn reaches(&self, p: Vec3, d: f64) -> bool {
        let (a, b) = self.bounds;
        p.x >= a.x - d && p.y >= a.y - d && p.z >= a.z - d && p.x <= b.x + d && p.y <= b.y + d && p.z <= b.z + d
    }

    fn own_sides(&self) -> Vec<Side> {
        let s = &self.surface;
        let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
        let (ku, kv) = (spans(&s.knots_u, s.degree_u, s.count_u), spans(&s.knots_v, s.degree_v, s.count_v));
        let along = |k: &[f64]| -> Vec<f64> {
            let per = (24usize.div_ceil(k.len() - 1)).max(6);
            let mut t: Vec<f64> = k.windows(2).flat_map(|w| (0..per).map(move |i| w[0] + (w[1] - w[0]) * i as f64 / per as f64)).collect();
            t.push(k[k.len() - 1]);
            t
        };
        let (tu, tv) = (along(&ku), along(&kv));
        let mut out = Vec::new();
        for e in 0..4 {
            let uv: Vec<Uv> = match e {
                0 => tu.iter().map(|&t| (t, v0)).collect(),
                1 => tv.iter().map(|&t| (u1, t)).collect(),
                2 => tu.iter().rev().map(|&t| (t, v1)).collect(),
                _ => tv.iter().rev().map(|&t| (u0, t)).collect(),
            };
            let n = uv.len() - 1;
            out.push(self.side(&uv, &vec![0.0; n], None, true, false));
        }
        out
    }

    /// An edge through the vertices `uv`; `sag` of each piece; `turn`: directions at the vertices (None: each piece's own).
    fn side(&self, uv: &[Uv], sag: &[f64], turn: Option<&[Uv]>, left: bool, ring: bool) -> Side {
        let step = self.size / 40.0;
        let mut out = Side { uv: vec![uv[0]], p: vec![self.surface.point(uv[0].0, uv[0].1)], s: vec![0.0], dir: Vec::new(), sag: Vec::new(), left, ring };
        for k in 0..uv.len() - 1 {
            let (a, b) = (uv[k], uv[k + 1]);
            let pt = |t: f64| {
                let q = lerp(a, b, t);
                self.surface.point(q.0, q.1)
            };
            let (pa, pm, pb) = (out.p[out.p.len() - 1], pt(0.5), pt(1.0));
            let n = (((pa.distance(pm) + pm.distance(pb)) / step).ceil() as usize).clamp(1, 100);
            for j in 1..=n {
                let t = j as f64 / n as f64;
                let q = if j == n { pb } else { pt(t) };
                // (chord and middle point: the arc's length to the fourth order, three times nearer than the chords)
                let l = out.p[out.p.len() - 1].distance(q);
                let at = out.s[out.s.len() - 1] + l;
                out.uv.push(lerp(a, b, t));
                out.p.push(q);
                out.s.push(at);
                out.sag.push(sag[k]);
            }
        }
        // directions per mm
        let n = out.uv.len();
        let piece = |k: usize| {
            let l = (out.s[k + 1] - out.s[k]).max(1e-300);
            let d = sub(out.uv[k + 1], out.uv[k]);
            (d.0 / l, d.1 / l)
        };
        let mut dir = Vec::with_capacity(n);
        if n > 1 {
            for k in 0..n {
                let (a, b) = match (k, ring) {
                    (0, false) => (piece(0), piece(0)),
                    (0, true) => (piece(n - 2), piece(0)),
                    (k, false) if k == n - 1 => (piece(n - 2), piece(n - 2)),
                    (k, true) if k == n - 1 => (piece(n - 2), piece(0)),
                    _ => (piece(k - 1), piece(k)),
                };
                dir.push(lerp(a, b, 0.5));
            }
        } else {
            dir.push((0.0, 0.0));
        }
        if let Some(t) = turn {
            // the ends of an edge that starts or ends at a corner of a curved trim: not the chord's direction
            if !ring && n > 1 {
                dir[0] = t[0];
                dir[n - 1] = t[1];
            }
        }
        out.dir = dir;
        out
    }

    fn trim_sides(&self, corner: f64) -> Vec<Side> {
        let mut out = Vec::new();
        for lp in &self.loops {
            // vertices, those at one place taken together
            let mut v: Vec<(Uv, Vec3)> = Vec::with_capacity(lp.len());
            for &q in lp {
                let p = self.surface.point(q.0, q.1);
                if v.last().is_none_or(|l| l.1.distance(p) > ONE_POINT) {
                    v.push((q, p));
                }
            }
            while v.len() > 1 && v[0].1.distance(v[v.len() - 1].1) <= ONE_POINT && self.near_uv(v[0].0, v[v.len() - 1].0) {
                v.pop();
            }
            let n = v.len();
            if n < 2 {
                continue;
            }
            // how much the trim turns at each vertex, on the surface
            let seg = |k: usize| sub(v[(k + 1) % n].0, v[k].0);
            let turn: Vec<f64> = (0..n)
                .map(|k| {
                    let (_, su, sv) = first(&self.surface, v[k].0);
                    let (a, b) = (seg((k + n - 1) % n), seg(k));
                    let (ta, tb) = (su * a.0 + sv * a.1, su * b.0 + sv * b.1);
                    if ta.norm2() > 0.0 && tb.norm2() > 0.0 { ta.angle_deg(tb) } else { 0.0 }
                })
                .collect();
            let is_corner = |k: usize| turn[k] > corner;
            let len = |k: usize| v[k].1.distance(v[(k + 1) % n].1);
            let sag: Vec<f64> = (0..n)
                .map(|k| {
                    let (a, b) = (k, (k + 1) % n);
                    let t = match (is_corner(a), is_corner(b)) {
                        (true, true) => 0.0,
                        (true, false) => turn[b],
                        (false, true) => turn[a],
                        _ => turn[a].max(turn[b]),
                    };
                    len(k) * t.to_radians() / 8.0
                })
                .collect();
            let left = self.left_of(&v.iter().map(|x| x.0).collect::<Vec<_>>());
            let corners: Vec<usize> = (0..n).filter(|&k| is_corner(k)).collect();
            let run = |a: usize, m: usize, ring: bool| {
                let uv: Vec<Uv> = (0..=m).map(|j| v[(a + j) % n].0).collect();
                let sg: Vec<f64> = (0..m).map(|j| sag[(a + j) % n]).collect();
                // the direction at the ends: the first piece's, carried on by half the turn at its other end
                let ends = |k0: usize, k1: usize| {
                    let (d0, d1) = (seg(k0), seg(k1));
                    let (l0, l1) = (len(k0).max(1e-300), len(k1).max(1e-300));
                    let (a, b) = ((d0.0 / l0, d0.1 / l0), (d1.0 / l1, d1.1 / l1));
                    (a.0 + 0.5 * (a.0 - b.0), a.1 + 0.5 * (a.1 - b.1))
                };
                let t = if m >= 2 { [ends(a % n, (a + 1) % n), ends((a + m - 1) % n, (a + m - 2) % n)] } else {
                    let l = len(a % n).max(1e-300);
                    let d = seg(a % n);
                    [(d.0 / l, d.1 / l); 2]
                };
                self.side(&uv, &sg, Some(&t), left, ring)
            };
            if corners.is_empty() {
                out.push(run(0, n, true));
            } else {
                for (i, &a) in corners.iter().enumerate() {
                    let b = corners[(i + 1) % corners.len()];
                    out.push(run(a, if b > a { b - a } else { b + n - a }, false));
                }
            }
        }
        out
    }

    fn near_uv(&self, a: Uv, b: Uv) -> bool {
        let ((u0, u1), (v0, v1)) = (self.surface.domain_u(), self.surface.domain_v());
        (a.0 - b.0).abs() < 0.5 * (u1 - u0) && (a.1 - b.1).abs() < 0.5 * (v1 - v0)
    }

    /// Whether the surface lies to the left of a trim loop.
    fn left_of(&self, v: &[Uv]) -> bool {
        let ((u0, u1), (v0, v1)) = (self.surface.domain_u(), self.surface.domain_v());
        let (lu, lv) = (u1 - u0, v1 - v0);
        let n = v.len();
        let mut votes = 0i32;
        for m in 0..5 {
            let k = m * n / 5;
            let (a, b) = (v[k], v[(k + 1) % n]);
            let d = ((b.0 - a.0) / lu, (b.1 - a.1) / lv);
            let l = d.0.hypot(d.1);
            if l <= 0.0 {
                continue;
            }
            let mid = lerp(a, b, 0.5);
            let e = (1e-3 * l).min(1e-5);
            let off = (-d.1 / l * e * lu, d.0 / l * e * lv);
            let (x, y) = (inside_loops(&self.loops, (mid.0 + off.0, mid.1 + off.1)), inside_loops(&self.loops, (mid.0 - off.0, mid.1 - off.1)));
            votes += x as i32 - y as i32;
        }
        if votes != 0 {
            return votes > 0;
        }
        let area: f64 = (0..n).map(|k| v[k].0 * v[(k + 1) % n].1 - v[(k + 1) % n].0 * v[k].1).sum();
        area > 0.0
    }

    /// The closest place of edge `e` to `p`, from the place `s0`: (place, point, distance beyond an end of the edge).
    fn foot(&self, e: &Side, s0: f64, p: Vec3) -> (f64, Vec3, f64) {
        let l = e.length();
        let mut s = s0.clamp(0.0, l);
        for _ in 0..12 {
            let n = e.s.len();
            let k = e.s.partition_point(|&x| x <= s).clamp(1, n - 1) - 1;
            let len = (e.s[k + 1] - e.s[k]).max(1e-300);
            let uv = lerp(e.uv[k], e.uv[k + 1], ((s - e.s[k]) / len).clamp(0.0, 1.0));
            let d = sub(e.uv[k + 1], e.uv[k]);
            let (q, su, sv) = first(&self.surface, uv);
            let t = su * (d.0 / len) + sv * (d.1 / len);
            let t2 = t.norm2();
            if !(t2 > 0.0) {
                break;
            }
            let ds = (p - q).dot(t) / t2;
            let mut x = s + ds;
            let mut over = 0.0;
            if e.ring {
                x = x.rem_euclid(l);
            } else if x < 0.0 || x > l {
                over = if x < 0.0 { -x } else { x - l };
                x = x.clamp(0.0, l);
            }
            let moved = (x - s).abs();
            s = x;
            if moved < 1e-10 * (1.0 + l) {
                return (s, q, over);
            }
        }
        self.foot_by_pieces(e, s, p)
    }

    /// The same where the steps above do not settle (they jump to and fro over a vertex of a stored trim): the pieces around the place
    /// one by one.
    fn foot_by_pieces(&self, e: &Side, s0: f64, p: Vec3) -> (f64, Vec3, f64) {
        let n = e.s.len() - 1;
        let k0 = e.s.partition_point(|&x| x <= s0).clamp(1, n) - 1;
        let mut best: Option<(f64, f64, Vec3)> = None;
        for j in 0..n.min(7) {
            let i = k0 as isize + j as isize - 3;
            let k = if e.ring { i.rem_euclid(n as isize) as usize } else if i < 0 || i >= n as isize { continue } else { i as usize };
            let d = sub(e.uv[k + 1], e.uv[k]);
            let mut w = 0.5;
            for _ in 0..8 {
                let (q, su, sv) = first(&self.surface, lerp(e.uv[k], e.uv[k + 1], w));
                let t = su * d.0 + sv * d.1;
                if !(t.norm2() > 0.0) {
                    break;
                }
                w = (w + (p - q).dot(t) / t.norm2()).clamp(0.0, 1.0);
            }
            let q = first(&self.surface, lerp(e.uv[k], e.uv[k + 1], w)).0;
            if best.is_none_or(|b| q.distance(p) < b.0) {
                best = Some((q.distance(p), e.s[k] + (e.s[k + 1] - e.s[k]) * w, q));
            }
        }
        let Some((_, s, q)) = best else { return (s0, p, f64::MAX) };
        // beyond an end: the way past it
        let over = if e.ring || (s > 0.0 && s < e.length()) { 0.0 } else { (p - q).dot(self.border(e, s).t).abs() };
        (s, q, over)
    }

    /// Everything the measuring needs of the surface at `s` on edge `e`: the frame just inside the edge.
    fn border(&self, e: &Side, s: f64) -> Border {
        let a = e.at(s);
        let srf = &self.surface;
        let ((u0, u1), (v0, v1)) = (srf.domain_u(), srf.domain_v());
        let sg = if e.left { 1.0 } else { -1.0 };
        let inn = (-a.dir.1 * sg, a.dir.0 * sg);
        // an edge along a knot line inside the surface: the span on the inner side counts
        let nudge = |x: f64, d: f64, lo: f64, hi: f64| (x + d.signum() * if d.abs() > 0.0 { 1e-9 * (hi - lo) } else { 0.0 }).clamp(lo, hi);
        let uv = (nudge(a.uv.0, inn.0, u0, u1), nudge(a.uv.1, inn.1, v0, v1));
        let d = srf.derivatives(uv.0, uv.1, 1);
        let p = srf.point(a.uv.0, a.uv.1);
        let c = d[1][0].cross(d[0][1]);
        let good = c.norm() > 1e-7 * (d[1][0].norm2() + d[0][1].norm2());
        let n = if good { c.normalized(1e-300).unwrap_or(Vec3::ZERO) } else { srf.unit_normal(uv.0, uv.1, d[1][0], d[0][1]) };
        let t = (d[1][0] * a.dir.0 + d[0][1] * a.dir.1).normalized(1e-300).unwrap_or(Vec3::ZERO);
        let inside = d[1][0] * inn.0 + d[0][1] * inn.1;
        // where a knot line of the surface runs along the edge or through its end, the curvature of the span inside counts (behind it its change is another): stored
        // edges lie a trace beside such a line. Which span: by a place 0.001 mm inside, from an end 0.01 mm along the edge (a corner can be pointed)
        let len = e.length();
        let near = if e.ring || len < 0.03 { a.uv } else { e.at(s.clamp(0.01, len - 0.01)).uv };
        let step = 1e-3 / inside.norm().max(1e-300);
        let side = |x: f64, y: f64, knots: &[f64], lo: f64, hi: f64| {
            let (e, small) = (1e-9 * (hi - lo), 1e-2 * (hi - lo));
            let y = y.clamp(x - small, x + small).clamp(lo, hi);
            let (l, h) = (x.min(y) - e, x.max(y) + e);
            let i = knots.partition_point(|&k| k < l);
            match knots[i..].iter().take_while(|&&k| k <= h).filter(|&&k| k > lo && k < hi && k != y).min_by(|a, b| (*a - y).abs().total_cmp(&(*b - y).abs())) {
                Some(&k) => k + e * (y - k).signum(),
                None => x,
            }
        };
        let q = (side(uv.0, near.0 + inn.0 * step, &srf.knots_u, u0, u1), side(uv.1, near.1 + inn.1 * step, &srf.knots_v, v0, v1));
        let d = srf.derivatives(q.0, q.1, 3);
        Border { p, n, t, inside, d, good, sag: a.sag, uv }
    }
}

struct Border {
    p: Vec3,
    n: Vec3,
    t: Vec3,
    /// a direction in the tangent plane, into the surface
    inside: Vec3,
    d: Vec<Vec<Vec3>>,
    good: bool,
    sag: f64,
    uv: Uv,
}

/// Curvature and its change per length of the cut along the unit tangent direction `c` by the plane through `n` (see the top).
pub fn section_change(d: &[Vec<Vec3>], n: Vec3, c: Vec3) -> (f64, f64) {
    let (su, sv) = (d[1][0], d[0][1]);
    let (e, f, g) = (su.dot(su), su.dot(sv), sv.dot(sv));
    let det = e * g - f * f;
    if !(det > 0.0) {
        return (f64::NAN, f64::NAN);
    }
    let split = |x: Vec3| {
        let (p, q) = (x.dot(su), x.dot(sv));
        ((g * p - f * q) / det, (e * q - f * p) / det)
    };
    let (a, b) = split(c);
    let two = d[2][0] * (a * a) + d[1][1] * (2.0 * a * b) + d[0][2] * (b * b);
    let (x, y) = split(two);
    let (a1, b1) = (-x, -y);
    let three = d[3][0] * (a * a * a) + d[2][1] * (3.0 * a * a * b) + d[1][2] * (3.0 * a * b * b) + d[0][3] * (b * b * b);
    let mixed = d[2][0] * (a * a1) + d[1][1] * (a * b1 + b * a1) + d[0][2] * (b * b1);
    (two.dot(n), (three + mixed * 3.0).dot(n))
}

/// |ka - kb| / (|ka| + |kb|) (0 to 1); 0 where the two differ by less than `flat`.
pub fn jump2(ka: f64, kb: f64, flat: f64) -> f64 {
    let d = (ka - kb).abs();
    if !(d > flat) { 0.0 } else { d / (ka.abs() + kb.abs()) }
}

/// The same for the change of curvature: |ka' - kb'| against |ka'| + |kb'|, or against ka^2 + kb^2 where that is more (a nearly
/// circular cut: k^2 is its natural change). 0 where the two differ by less than `flat` over 100 mm.
pub fn jump3(ka: f64, kb: f64, ta: f64, tb: f64, flat: f64) -> f64 {
    let d = (ta - tb).abs();
    if !(d > flat / 100.0) { 0.0 } else { d / (ta.abs() + tb.abs()).max(ka * ka + kb * kb) }
}

/// One place of a shared edge.
#[derive(Clone, Copy, Debug)]
pub struct Sample {
    pub p: Vec3,
    pub gap: f64,
    /// 0: smooth, 180: folded back; NaN at a pole
    pub angle: f64,
    /// the normals point to the same side
    pub same: bool,
    pub ka: f64,
    pub kb: f64,
    pub ta: f64,
    pub tb: f64,
}

/// What is left of `r` when the stored trims may be off by `sa`, `sb` along the surfaces.
fn without_sag(r: Vec3, ia: Vec3, sa: f64, ib: Vec3, sb: f64) -> f64 {
    meeting(r, ia, sa, ib, sb).0
}

/// The same with the ways along both surfaces to where they come closest.
fn meeting(mut r: Vec3, ia: Vec3, sa: f64, ib: Vec3, sb: f64) -> (f64, f64, f64) {
    let (mut a, mut b) = (0.0, 0.0);
    for _ in 0..3 {
        let x = (a + r.dot(ia)).clamp(-sa, sa);
        r = r - ia * (x - a);
        a = x;
        let y = (b + r.dot(ib)).clamp(-sb, sb);
        r = r - ib * (y - b);
        b = y;
    }
    (r.norm(), a, b)
}

fn square_to(x: Vec3, t: Vec3) -> Vec3 {
    (x - t * x.dot(t)).normalized(1e-300).unwrap_or(Vec3::ZERO)
}

/// The way into the surface square to the edge direction `t`, in the surface's own tangent plane. (Not `inside` with its part along `t`
/// taken off: where u and v are of very different scale it leans so far along the edge that the rest is mostly error.)
fn into(b: &Border, t: Vec3) -> Vec3 {
    let own = b.n.cross(b.t);
    let own = if own.dot(b.inside) < 0.0 { -own } else { own };
    let Some(x) = b.n.cross(t).normalized(1e-12) else { return square_to(b.inside, t) };
    if x.dot(own) < 0.0 { -x } else { x }
}

fn compare(a: &Border, b: &Border) -> Sample {
    let (ia, ib) = (into(a, a.t), into(b, a.t));
    let ca = -ia;
    // (at a pole, where an edge is drawn together to a point, there is no direction into the surface)
    let angle = if a.good && b.good { ca.cross(ib).norm().atan2(ca.dot(ib)).to_degrees() } else { f64::NAN };
    let (sa, sb) = (a.n.cross(a.t).dot(ia), b.n.cross(a.t).dot(ib));
    let same = sa * sb <= 0.0;
    let nb = if same { b.n } else { -b.n };
    let bend = |x: &Border, n: Vec3, c: Vec3| {
        // (in the tangent plane where the derivatives were taken)
        let Some(own) = x.d[1][0].cross(x.d[0][1]).normalized(1e-300).filter(|_| x.good) else { return (f64::NAN, f64::NAN) };
        let own = if own.dot(n) < 0.0 { -own } else { own };
        section_change(&x.d, own, square_to(c, own))
    };
    let ((ka, ta), (kb, tb)) = (bend(a, a.n, ca), bend(b, nb, ib));
    Sample { p: a.p, gap: without_sag(b.p - a.p, ia, a.sag, ib, b.sag), angle, same, ka, kb, ta, tb }
}

/// A stretch along which two surfaces run beside each other: on edge `side` of `a` from `s0` to `s1`.
#[derive(Clone, Debug)]
pub struct Run {
    pub a: usize,
    pub b: usize,
    side: usize,
    s0: f64,
    s1: f64,
    /// places found on b: (on a, b's edge, place on it)
    feet: Vec<(f64, usize, f64)>,
    /// a third surface shares it
    pub several: bool,
    /// a line of repeated knots inside surface a (= b): (along u?, knot)
    pub inner: Option<(bool, f64)>,
}

impl Run {
    pub fn length(&self) -> f64 {
        self.s1 - self.s0
    }

    /// Its line on surface a, points at most `step` apart.
    pub fn line(&self, parts: &[Part], step: f64) -> Vec<Vec3> {
        let part = &parts[self.a];
        let Some(e) = part.sides.get(self.side) else { return Vec::new() };
        let n = ((self.length() / step).ceil() as usize).clamp(8, 400);
        (0..=n).map(|i| e.at(self.s0 + self.length() * i as f64 / n as f64).uv).map(|q| part.surface.point(q.0, q.1)).collect()
    }
}

struct Met {
    s: f64,
    /// (surface, edge, place, gap)
    with: Vec<(usize, usize, f64, f64)>,
}

/// The shared edges of all parts (`skip`: those left out). `search`: the largest gap looked at; surfaces within `same` of a border both
/// belong to it, of several farther away only the nearest.
pub fn shared_edges(parts: &[Part], skip: &[bool], search: f64, same: f64) -> Vec<Run> {
    let off = |i: usize| skip.get(i).copied().unwrap_or(false);
    let mut steps: Vec<f64> = parts.iter().map(|p| p.size / 40.0).collect();
    steps.sort_by(|a, b| a.total_cmp(b));
    let cell = (2.0 * steps.get(steps.len() / 2).copied().unwrap_or(1.0)).max(2.0 * search).max(1e-9);
    let key = |p: Vec3| ((p.x / cell).floor() as i64, (p.y / cell).floor() as i64, (p.z / cell).floor() as i64);
    let faces: Vec<usize> = (0..parts.len()).collect();
    let pieces = par::map(&faces, 32, |&f| {
        let mut out: Vec<((i64, i64, i64), (u32, u32, u32))> = Vec::new();
        if off(f) {
            return out;
        }
        for (e, side) in parts[f].sides.iter().enumerate() {
            if side.length() <= ONE_POINT {
                continue;
            }
            for k in 0..side.p.len() - 1 {
                let (a, b) = (side.p[k], side.p[k + 1]);
                let l = a.distance(b);
                let n = ((l / cell).ceil() as usize).clamp(1, 10_000);
                let g = search + 0.02 * l;
                let r = Vec3::new(g, g, g);
                let from = out.len();
                for j in 0..n {
                    let (x, y) = (a + (b - a) * (j as f64 / n as f64), a + (b - a) * ((j + 1) as f64 / n as f64));
                    let lo = key(Vec3::new(x.x.min(y.x), x.y.min(y.y), x.z.min(y.z)) - r);
                    let hi = key(Vec3::new(x.x.max(y.x), x.y.max(y.y), x.z.max(y.z)) + r);
                    for cx in lo.0..=hi.0 {
                        for cy in lo.1..=hi.1 {
                            for cz in lo.2..=hi.2 {
                                let c = (cx, cy, cz);
                                if !out[from..].iter().any(|o| o.0 == c) {
                                    out.push((c, (f as u32, e as u32, k as u32)));
                                }
                            }
                        }
                    }
                }
            }
        }
        out
    });
    let mut grid: HashMap<(i64, i64, i64), Vec<(u32, u32, u32)>> = HashMap::new();
    for (c, w) in pieces.into_iter().flatten() {
        grid.entry(c).or_default().push(w);
    }
    // the neighbours at places along every edge
    let met: Vec<Vec<Vec<Met>>> = par::map(&faces, 8, |&f| {
        let part = &parts[f];
        if off(f) {
            return Vec::new();
        }
        part.sides
            .iter()
            .enumerate()
            .map(|(e, side)| {
                let l = side.length();
                if l <= ONE_POINT {
                    return Vec::new();
                }
                let n = ((l / (part.size / 60.0)).ceil() as usize).clamp(12, 160);
                (0..=n)
                    .map(|i| {
                        let s = l * i as f64 / n as f64;
                        Met { s, with: neighbours(parts, f, e, s, &grid, key, search, same) }
                    })
                    .collect()
            })
            .collect()
    });
    // stretches with the same neighbour; of the two directions of a pair the one with more places
    let mut by_pair: HashMap<(usize, usize), [Vec<Run>; 2]> = HashMap::new();
    for (f, sides) in met.iter().enumerate() {
        for (e, line) in sides.iter().enumerate() {
            let mut others: Vec<usize> = line.iter().flat_map(|m| m.with.iter().map(|w| w.0)).collect();
            others.sort_unstable();
            others.dedup();
            for g in others {
                let hits: Vec<(usize, &(usize, usize, f64, f64))> =
                    line.iter().enumerate().filter_map(|(i, m)| m.with.iter().find(|w| w.0 == g).map(|w| (i, w))).collect();
                let mut from = 0;
                for i in 1..=hits.len() {
                    if i < hits.len() && hits[i].0 - hits[i - 1].0 <= 2 {
                        continue;
                    }
                    let h = &hits[from..i];
                    from = i;
                    if let Some(r) = stretch(parts, f, e, g, line, h, search, same) {
                        by_pair.entry((f.min(g), f.max(g))).or_default()[(f > g) as usize].push(r);
                    }
                }
            }
        }
    }
    let mut out: Vec<Run> = Vec::new();
    for ((a, b), [x, y]) in by_pair {
        let count = |r: &[Run]| r.iter().map(|r| r.feet.len()).sum::<usize>();
        if a == b {
            // a seam: from one of its two edges only
            out.extend(x.into_iter().filter(|r| r.feet.iter().filter(|w| w.1 > r.side).count() * 2 > r.feet.len()));
        } else {
            out.extend(if count(&y) > count(&x) { y } else { x });
        }
    }
    for (f, part) in parts.iter().enumerate() {
        if !off(f) {
            out.extend(inner_lines(part, f));
        }
    }
    out.sort_by(|x, y| (x.a.min(x.b), x.a.max(x.b), x.side).cmp(&(y.a.min(y.b), y.a.max(y.b), y.side)).then(x.s0.total_cmp(&y.s0)));
    out
}

#[allow(clippy::too_many_arguments)]
fn neighbours(
    parts: &[Part],
    f: usize,
    e: usize,
    s: f64,
    grid: &HashMap<(i64, i64, i64), Vec<(u32, u32, u32)>>,
    key: impl Fn(Vec3) -> (i64, i64, i64),
    search: f64,
    same: f64,
) -> Vec<(usize, usize, f64, f64)> {
    let part = &parts[f];
    let side = &part.sides[e];
    let a = side.at(s);
    let (p, su, sv) = first(&part.surface, a.uv);
    let Some(t) = (su * a.dir.0 + sv * a.dir.1).normalized(1e-300) else { return Vec::new() };
    let Some(near) = grid.get(&key(p)) else { return Vec::new() };
    // the nearest piece of each edge
    let mut best: Vec<(usize, usize, f64, f64)> = Vec::new();
    for &(g, h, k) in near {
        let (g, h, k) = (g as usize, h as usize, k as usize);
        if g == f && (h == e || !(part.closed.0 || part.closed.1)) {
            continue;
        }
        let o = &parts[g].sides[h];
        let (x, y) = (o.p[k], o.p[k + 1]);
        let xy = y - x;
        let l2 = xy.norm2();
        if !(l2 > 0.0) {
            continue;
        }
        if g == f && part.near_uv(o.uv[k], a.uv) {
            continue;
        }
        let w = ((p - x).dot(xy) / l2).clamp(0.0, 1.0);
        let d = (x + xy * w).distance(p);
        if d > search + 0.02 * l2.sqrt() {
            continue;
        }
        let at = o.s[k] + (o.s[k + 1] - o.s[k]) * w;
        match best.iter_mut().find(|b| b.0 == g && b.1 == h) {
            Some(b) if d < b.3 => *b = (g, h, at, d),
            Some(_) => {}
            None => best.push((g, h, at, d)),
        }
    }
    let ia = {
        let sg = if side.left { 1.0 } else { -1.0 };
        square_to(su * (-a.dir.1 * sg) + sv * (a.dir.0 * sg), t)
    };
    let mut out: Vec<(usize, usize, f64, f64)> = Vec::new();
    let mut beside: Vec<f64> = Vec::new();
    for (g, h, at, _) in best {
        let (op, o) = (&parts[g], &parts[g].sides[h]);
        let (q, pt, over) = op.foot(o, at, p);
        if over > 1e-6 {
            continue;
        }
        let b = o.at(q);
        let (_, bu, bv) = first(&op.surface, b.uv);
        let Some(tb) = (bu * b.dir.0 + bv * b.dir.1).normalized(1e-300) else { continue };
        let sg = if o.left { 1.0 } else { -1.0 };
        let ib = square_to(bu * (-b.dir.1 * sg) + bv * (b.dir.0 * sg), tb);
        let gap = without_sag(pt - p, ia, a.sag, ib, b.sag);
        // a shared edge runs along both; borders that open like a pair of scissors only meet in a point
        if gap > search || t.dot(tb).abs() < if gap > same { 0.9962 } else { 0.866 } {
            continue;
        }
        // (at a corner both edges of the other surface are equally near: the one that runs along counts)
        let along = t.dot(tb).abs();
        match out.iter().position(|b| b.0 == g) {
            Some(i) if gap < out[i].3 - 1e-6 || (gap < out[i].3 + 1e-6 && along > beside[i]) => {
                out[i] = (g, h, q, gap);
                beside[i] = along;
            }
            Some(_) => {}
            None => {
                out.push((g, h, q, gap));
                beside.push(along);
            }
        }
    }
    let least = out.iter().fold(f64::MAX, |m, w| m.min(w.3));
    out.retain(|w| w.3 <= same.max(3.0 * least));
    out
}

#[allow(clippy::too_many_arguments)]
fn stretch(parts: &[Part], f: usize, e: usize, g: usize, line: &[Met], hits: &[(usize, &(usize, usize, f64, f64))], search: f64, same: f64) -> Option<Run> {
    if hits.len() < 2 {
        return None;
    }
    let side = &parts[f].sides[e];
    let widest = hits.iter().fold(0.0f64, |m, h| m.max(h.1 .3));
    // the ends lie between the last place that has the neighbour and the next one that has not
    let end = |i: usize, w: &(usize, usize, f64, f64), next: Option<usize>| {
        let s = line[i].s;
        let Some(j) = next else { return s };
        let (mut yes, mut no) = (s, line[j].s);
        let mut at = w.2;
        for _ in 0..12 {
            let x = 0.5 * (yes + no);
            let p = parts[f].border(side, x);
            let (q, _, over) = parts[g].foot(&parts[g].sides[w.1], at, p.p);
            let b = parts[g].border(&parts[g].sides[w.1], q);
            let c = compare(&p, &b);
            if over <= 1e-6 && c.gap <= search && c.gap <= same.max(1.5 * w.3) && p.t.dot(b.t).abs() > 0.866 {
                yes = x;
                at = q;
            } else {
                no = x;
            }
        }
        yes
    };
    let (i0, w0) = hits[0];
    let (i1, w1) = hits[hits.len() - 1];
    let s0 = end(i0, w0, i0.checked_sub(1));
    let s1 = end(i1, w1, if i1 + 1 < line.len() { Some(i1 + 1) } else { None });
    let l = s1 - s0;
    if l < 3.0 * widest.max(ONE_POINT) || (hits.len() < 3 && l < 0.15 * side.length()) {
        return None;
    }
    let several = hits.iter().filter(|h| line[h.0].with.iter().filter(|w| w.3 <= same).count() > 1).count() * 2 > hits.len();
    Some(Run { a: f, b: g, side: e, s0, s1, feet: hits.iter().map(|h| (line[h.0].s, h.1 .1, h.1 .2)).collect(), several, inner: None })
}

/// Lines of knots repeated twice or more inside a surface, the parts of them inside its trim: there the surface can break like at an edge.
fn inner_lines(part: &Part, f: usize) -> Vec<Run> {
    let s = &part.surface;
    let mut out = Vec::new();
    for along_u in [true, false] {
        let (k, deg, n) = if along_u { (&s.knots_u, s.degree_u, s.count_u) } else { (&s.knots_v, s.degree_v, s.count_v) };
        let (lo, hi) = (k[deg], k[n]);
        let eps = 1e-9 * (hi - lo);
        let mut i = deg + 1;
        while i < n {
            let mut j = i + 1;
            while j < n && k[j] - k[i] <= eps {
                j += 1;
            }
            if j - i >= 2 && k[i] > lo + eps && k[i] < hi - eps {
                let (a, b) = if along_u { s.domain_v() } else { s.domain_u() };
                let m = 64;
                let on: Vec<bool> = (0..=m)
                    .map(|q| {
                        let t = a + (b - a) * (q as f64).clamp(1e-6, m as f64 - 1e-6) / m as f64;
                        inside_loops(&part.loops, if along_u { (k[i], t) } else { (t, k[i]) })
                    })
                    .collect();
                let mut from = None;
                for q in 0..=m + 1 {
                    match (q <= m && on[q], from) {
                        (true, None) => from = Some(q),
                        (false, Some(w)) => {
                            if q - 1 > w {
                                let at = |x: usize| a + (b - a) * x as f64 / m as f64;
                                out.push(Run { a: f, b: f, side: usize::MAX, s0: at(w), s1: at(q - 1), feet: Vec::new(), several: false, inner: Some((along_u, k[i])) });
                            }
                            from = None;
                        }
                        _ => {}
                    }
                }
            }
            i = j;
        }
    }
    out
}

fn measure_at(parts: &[Part], r: &Run, s: f64) -> Option<Sample> {
    let pa = &parts[r.a];
    if let Some((along_u, knot)) = r.inner {
        let ((u0, u1), (v0, v1)) = (pa.surface.domain_u(), pa.surface.domain_v());
        let e = 1e-9 * if along_u { u1 - u0 } else { v1 - v0 };
        let one = |sg: f64| {
            let uv = if along_u { (knot + sg * e, s) } else { (s, knot + sg * e) };
            let d = pa.surface.derivatives(uv.0, uv.1, 3);
            let c = d[1][0].cross(d[0][1]);
            let good = c.norm() > 1e-7 * (d[1][0].norm2() + d[0][1].norm2());
            let (t, x) = if along_u { (d[0][1], d[1][0]) } else { (d[1][0], d[0][1]) };
            Some(Border { p: d[0][0], n: c.normalized(1e-300)?, t: t.normalized(1e-300)?, inside: x * sg, d, good, sag: 0.0, uv })
        };
        let (a, b) = (one(-1.0)?, one(1.0)?);
        return Some(compare(&a, &b));
    }
    let a = pa.border(&pa.sides[r.side], s);
    if a.t.norm2() == 0.0 || a.n.norm2() == 0.0 {
        return None;
    }
    // from the nearest place already found; at a corner of b the neighbouring one may be the right one
    let k = r.feet.partition_point(|w| w.0 < s);
    let mut best: Option<(f64, usize, f64)> = None;
    for w in [k.checked_sub(1), Some(k)].into_iter().flatten().filter_map(|i| r.feet.get(i)) {
        let (q, pt, over) = parts[r.b].foot(&parts[r.b].sides[w.1], w.2, a.p);
        let d = pt.distance(a.p);
        if best.is_none_or(|b| d < b.0 - 1e-12) && (over <= 1e-6 || d <= 0.05 * r.length()) {
            best = Some((d, w.1, q));
        }
    }
    // at an end of that edge: a trim can have a corner nobody meant, behind it b's next edge goes on along a
    if let Some((d, h, q)) = best {
        let pb = &parts[r.b];
        let near = 1e-3 * r.length().min(1.0);
        if d > 1e-4 && !pb.sides[h].ring && (q < near || q > pb.sides[h].length() - near) {
            let mut least = d - 1e-6;
            for (g, e) in pb.sides.iter().enumerate().filter(|x| x.0 != h) {
                for (s0, end) in [(0.0, e.p[0]), (e.length(), e.p[e.p.len() - 1])] {
                    if end.distance(a.p) > 10.0 * d + near {
                        continue;
                    }
                    let (s, pt, _) = pb.foot(e, s0, a.p);
                    if pt.distance(a.p) < least {
                        least = pt.distance(a.p);
                        best = Some((least, g, s));
                    }
                }
            }
        }
    }
    let (_, h, q) = best?;
    let b = parts[r.b].border(&parts[r.b].sides[h], q);
    if b.n.norm2() == 0.0 {
        return None;
    }
    let m = compare(&a, &b);
    if a.t.dot(b.t).abs() < 0.7 {
        // (round a corner of b: its next edge leads away, across it there is nothing to compare)
        return Some(Sample { angle: f64::NAN, ka: f64::NAN, kb: f64::NAN, ta: f64::NAN, tb: f64::NAN, ..m });
    }
    if !(m.angle > 0.0 && m.angle < 45.0) {
        return Some(m);
    }
    Some(Sample { angle: least_kink(pa, &a, &parts[r.b], &b, &m), ..m })
}

/// The kink at a place where the two stored edges need not be the true one. Trims lie a little beside it, and on a radius of 2 mm a
/// hundredth of a millimetre alone turns the surface by 0.3 degrees. So both surfaces are looked at in one place, not each at its own
/// border: at the one border, at the other and, between trims, as far beyond as they are inaccurate (at least TRIM_FINE, half of what they lie apart up to
/// 0.01 mm, the error of their chords). The least kink of these counts (none where it changes its sign between them). Where one surface ends more than
/// 0.01 mm before the other's border, it is a gap and each counts at its own.
fn least_kink(pa: &Part, a: &Border, pb: &Part, b: &Border, m: &Sample) -> f64 {
    let c = -into(a, a.t);
    let e = (b.p - a.p).dot(c);
    let normal = |p: &Part, b: &Border, q: Vec3| {
        let ((u0, u1), (v0, v1)) = (p.surface.domain_u(), p.surface.domain_v());
        let mut uv = b.uv;
        for step in 0..6 {
            let (s, su, sv) = first(&p.surface, uv);
            let n = su.cross(sv).normalized(1e-300)?;
            let r = q - s;
            let left = r - n * r.dot(n);
            if left.norm() < 1e-7 || step == 5 {
                // (a surface that ends a trace before it goes on straight)
                return (left.norm() < 0.01).then_some(n);
            }
            let (e, f, g) = (su.dot(su), su.dot(sv), sv.dot(sv));
            let det = e * g - f * f;
            if !(det > 0.0) {
                return None;
            }
            let (x, y) = (r.dot(su), r.dot(sv));
            let to = (uv.0 + (g * x - f * y) / det, uv.1 + (e * y - f * x) / det);
            let (nu, nv) = (to.0.clamp(u0, u1), to.1.clamp(v0, v1));
            uv = if (nu, nv) == to {
                to
            } else {
                // at the surface's end: the nearest place along it, of the two directions
                let along_v = (nu, (uv.1 + (y - f * (nu - uv.0)) / g).clamp(v0, v1));
                let along_u = ((uv.0 + (x - f * (nv - uv.1)) / e).clamp(u0, u1), nv);
                let far = |to: Uv| (r - su * (to.0 - uv.0) - sv * (to.1 - uv.1)).norm2();
                if far(along_v) < far(along_u) { along_v } else { along_u }
            };
        }
        None
    };
    let kink = |x: f64| {
        let q = a.p + c * x;
        let (na, nb) = (normal(pa, a, q)?, normal(pb, b, q)?);
        let (na, nb) = (square_to(na, a.t), square_to(if m.same { nb } else { -nb }, a.t));
        Some(na.cross(nb).dot(a.t).atan2(na.dot(nb)).to_degrees())
    };
    let fine = if pa.trimmed && pb.trimmed { TRIM_FINE.max((0.5 * e.abs()).min(0.005)).max(a.sag).max(b.sag) } else { 0.0 };
    let (lo, hi) = (e.min(0.0), e.max(0.0));
    let at = [lo - fine, lo, hi, hi + fine];
    let mut got: Vec<Option<f64>> = at.iter().map(|&x| kink(x)).collect();
    // a surface that ends between them: as far as it goes
    for (i, j) in [(1, 0), (2, 1), (1, 2), (2, 3)] {
        if let (Some(_), None) = (got[i], got[j]) {
            let (mut yes, mut no) = (at[i], at[j]);
            for _ in 0..12 {
                let x = 0.5 * (yes + no);
                if let Some(v) = kink(x) {
                    (yes, got[j]) = (x, Some(v));
                } else {
                    no = x;
                }
            }
        }
    }
    let got: Vec<f64> = got.into_iter().flatten().collect();
    if got.is_empty() {
        return m.angle;
    }
    if got.windows(2).any(|w| w[0] * w[1] <= 0.0) { 0.0 } else { got.iter().fold(m.angle, |k, x| k.min(x.abs())) }
}

/// The gaps of a stretch that are none: where a third surface joins the first one (nearer than `same`), the two are no neighbours
/// (beside the tip of a surface between them their edges come close).
fn covered(parts: &[Part], skip: &[bool], r: &Run, same: f64, open: &[Vec3]) -> Vec<bool> {
    let mut out = vec![false; open.len()];
    let Some(&o) = open.first() else { return out };
    let (mut lo, mut hi) = (o, o);
    for p in open {
        lo = Vec3::new(lo.x.min(p.x), lo.y.min(p.y), lo.z.min(p.z));
        hi = Vec3::new(hi.x.max(p.x), hi.y.max(p.y), hi.z.max(p.z));
    }
    for (c, part) in parts.iter().enumerate() {
        if c == r.a || c == r.b || skip.get(c).copied().unwrap_or(false) {
            continue;
        }
        let (a, b) = part.bounds;
        if a.x > hi.x + same || a.y > hi.y + same || a.z > hi.z + same || b.x < lo.x - same || b.y < lo.y - same || b.z < lo.z - same {
            continue;
        }
        let face = Face::new(&part.surface, &part.loops);
        for (p, o) in open.iter().zip(&mut out) {
            if !*o && p.x >= a.x - same && p.y >= a.y - same && p.z >= a.z - same && p.x <= b.x + same && p.y <= b.y + same && p.z <= b.z + same {
                *o = face.closest(*p, None).dist <= same;
            }
        }
    }
    out
}

/// The measurements along a shared edge in order; the places of the largest gap, kink and jumps are searched for between the even ones.
/// Left out are the places where a third surface lies in the gap (`skip`, `same`: as in shared_edges).
pub fn measure(parts: &[Part], skip: &[bool], r: &Run, same: f64, flat: f64) -> Vec<Sample> {
    let m = along(parts, r, flat);
    let open: Vec<Vec3> = m.iter().filter(|m| m.gap > same).map(|m| m.p).collect();
    if open.is_empty() {
        return m;
    }
    let mut shut = covered(parts, skip, r, same, &open).into_iter();
    m.into_iter().filter(|m| m.gap <= same || !shut.next().unwrap_or(false)).collect()
}

fn along(parts: &[Part], r: &Run, flat: f64) -> Vec<Sample> {
    let k = if r.inner.is_some() { 24 } else {
        let s = &parts[r.a].surface;
        (4 * (spans(&s.knots_u, s.degree_u, s.count_u).len().max(spans(&s.knots_v, s.degree_v, s.count_v).len()) - 1)).clamp(24, 64)
    };
    let mut out: Vec<(f64, Sample)> = (0..=k)
        .filter_map(|i| {
            // (not in the very corners: a knot line of the neighbour can end there, the span beyond would be taken)
            let s = r.s0 + (r.s1 - r.s0) * (i as f64 / k as f64).clamp(1e-4, 1.0 - 1e-4);
            measure_at(parts, r, s).map(|m| (s, m))
        })
        .collect();
    let what: [&dyn Fn(&Sample) -> f64; 4] =
        [&|m| m.gap, &|m| m.angle, &|m| jump2(m.ka, m.kb, flat), &|m| jump3(m.ka, m.kb, m.ta, m.tb, flat)];
    let step = (r.s1 - r.s0) / k as f64;
    let even = out.len();
    for f in what {
        let Some(top) = out[..even].iter().filter(|m| !f(&m.1).is_nan()).max_by(|x, y| f(&x.1).total_cmp(&f(&y.1))).copied() else { continue };
        if !(f(&top.1) > 0.0) {
            continue;
        }
        let (mut at, mut h) = (top, step);
        for _ in 0..3 {
            let c = at.0;
            for j in [-0.75, -0.5, -0.25, 0.25, 0.5, 0.75] {
                let s = c + h * j;
                if s <= r.s0 || s >= r.s1 {
                    continue;
                }
                if let Some(m) = measure_at(parts, r, s) {
                    if f(&m) > f(&at.1) {
                        at = (s, m);
                    }
                }
            }
            h *= 0.25;
        }
        if at.0 != top.0 {
            out.push(at);
        }
    }
    out.sort_by(|x, y| x.0.total_cmp(&y.0));
    out.into_iter().map(|x| x.1).collect()
}

/// What is measured on one surface alone. Places are points on it.
#[derive(Clone, Debug, Default)]
pub struct Single {
    /// (length, middle) of every edge; an own edge drawn together to a point has the length 0
    pub edges: Vec<(f64, Vec3)>,
    /// the width of the rectangle with the same area and border
    pub width: f64,
    pub area: f64,
    pub middle: Vec3,
    pub normal: Vec3,
    /// places where the normal turns over between two points close together, and one of them
    pub folds: usize,
    pub fold_at: Vec3,
    /// CVs where a row turns back, or cells of the net seen from behind, and the surface at one of them
    pub back: usize,
    pub back_at: Vec3,
    /// the most changes of side along a line of the surface, and where
    pub waves: usize,
    pub wave_at: Vec3,
    /// trims that cross: how many times, the largest length cut off, and where
    pub crossings: usize,
    pub crossing: f64,
    pub crossing_at: Vec3,
}

/// Ways along a line of constant v (`across` false) or u inside the loops: pairs of parameters.
fn inside_ways(part: &Part, across: bool, at: f64) -> Vec<(f64, f64)> {
    let (lo, hi) = if across { part.surface.domain_v() } else { part.surface.domain_u() };
    if part.loops.is_empty() {
        return vec![(lo, hi)];
    }
    let mut x = Vec::new();
    for lp in &part.loops {
        for i in 0..lp.len() {
            let (a, b) = (lp[i], lp[(i + 1) % lp.len()]);
            let ((a0, a1), (b0, b1)) = if across { ((a.1, a.0), (b.1, b.0)) } else { (a, b) };
            if (a1 > at) != (b1 > at) {
                x.push(a0 + (b0 - a0) * (at - a1) / (b1 - a1));
            }
        }
    }
    x.sort_by(|a, b| a.total_cmp(b));
    x.chunks_exact(2).map(|c| (c[0], c[1])).filter(|c| c.1 > c.0).collect()
}

fn bounds(part: &Part) -> (Uv, Uv) {
    let ((u0, u1), (v0, v1)) = (part.surface.domain_u(), part.surface.domain_v());
    if part.loops.is_empty() {
        return ((u0, v0), (u1, v1));
    }
    let mut b = ((f64::MAX, f64::MAX), (f64::MIN, f64::MIN));
    for q in part.loops.iter().flatten() {
        b = ((b.0 .0.min(q.0), b.0 .1.min(q.1)), (b.1 .0.max(q.0), b.1 .1.max(q.1)));
    }
    b
}

/// A point well inside the trim.
fn middle(part: &Part) -> Uv {
    let b = bounds(part);
    let mut best = (-1.0, (0.5 * (b.0 .0 + b.1 .0), 0.5 * (b.0 .1 + b.1 .1)));
    for f in [0.5, 0.37, 0.63, 0.25, 0.75, 0.1, 0.9] {
        let v = b.0 .1 + (b.1 .1 - b.0 .1) * f;
        for (x, y) in inside_ways(part, false, v) {
            if y - x > best.0 {
                best = (y - x, (0.5 * (x + y), v));
            }
        }
        if best.0 > 0.2 * (b.1 .0 - b.0 .0) {
            break;
        }
    }
    best.1
}

/// The area inside the trim, by its border (a strip of a hair's width in a large surface comes out right).
pub(crate) fn area(part: &Part) -> f64 {
    let s = &part.surface;
    let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
    let own: Loops = vec![vec![(u0, v0), (u1, v0), (u1, v1), (u0, v1)]];
    let loops = if part.loops.is_empty() { &own } else { &part.loops };
    let mid = middle(part).0;
    let ku = spans(&s.knots_u, s.degree_u, s.count_u);
    let kv = spans(&s.knots_v, s.degree_v, s.count_v).len() - 1;
    const X: [f64; 4] = [0.069_431_844_202_973_71, 0.330_009_478_207_571_9, 0.669_990_521_792_428_1, 0.930_568_155_797_026_3];
    const W: [f64; 4] = [0.173_927_422_568_726_9, 0.326_072_577_431_273_1, 0.326_072_577_431_273_1, 0.173_927_422_568_726_9];
    let size = |u: f64, v: f64| {
        let (_, a, b) = first(s, (u, v));
        a.cross(b).norm()
    };
    // the area between u = mid and u, per v
    let strip = |u: f64, v: f64| {
        let (lo, hi, sg) = if u < mid { (u, mid, -1.0) } else { (mid, u, 1.0) };
        let mut cut: Vec<f64> = vec![lo];
        cut.extend(ku.iter().copied().filter(|&k| k > lo && k < hi));
        cut.push(hi);
        sg * cut.windows(2).map(|w| (0..4).map(|i| W[i] * size(w[0] + (w[1] - w[0]) * X[i], v)).sum::<f64>() * (w[1] - w[0])).sum::<f64>()
    };
    let mut sum = 0.0;
    for lp in loops {
        let mut one = 0.0;
        for i in 0..lp.len() {
            let (a, b) = (lp[i], lp[(i + 1) % lp.len()]);
            let dv = b.1 - a.1;
            if dv == 0.0 {
                continue;
            }
            let n = ((dv.abs() / (v1 - v0) * 4.0 * kv as f64).ceil() as usize).clamp(1, 200);
            for j in 0..n {
                let (p, q) = (lerp(a, b, j as f64 / n as f64), lerp(a, b, (j + 1) as f64 / n as f64));
                for (x, w) in [(0.211_324_865_405_187_1, 0.5), (0.788_675_134_594_812_9, 0.5)] {
                    let m = lerp(p, q, x);
                    one += w * (q.1 - p.1) * strip(m.0, m.1);
                }
            }
        }
        // outer loops count, holes (the surface on their other side) are taken off
        let left = if part.loops.is_empty() { true } else { part.left_of(lp) };
        sum += if left { one } else { -one };
    }
    sum.abs()
}

fn folds(part: &Part, fine: bool, out: &mut Single) {
    let s = &part.surface;
    let (b0, b1) = bounds(part);
    let per = if fine { 24 } else { 6 };
    let count = |k: Vec<f64>| ((k.len() - 1) * per).clamp(12, if fine { 240 } else { 60 });
    let (nu, nv) = (count(spans(&s.knots_u, s.degree_u, s.count_u)), count(spans(&s.knots_v, s.degree_v, s.count_v)));
    let mut above: Vec<Option<Vec3>> = Vec::new();
    for j in 0..nv {
        let v = b0.1 + (b1.1 - b0.1) * (j as f64 + 0.5) / nv as f64;
        let ways = inside_ways(part, false, v);
        let mut row: Vec<Option<Vec3>> = Vec::with_capacity(nu);
        for i in 0..nu {
            let u = b0.0 + (b1.0 - b0.0) * (i as f64 + 0.5) / nu as f64;
            let mut n = None;
            if ways.iter().any(|w| w.0 < u && u < w.1) {
                let (p, a, b) = first(s, (u, v));
                let c = a.cross(b);
                if c.norm() > 1e-6 * a.norm() * b.norm() {
                    n = c.normalized(1e-300);
                }
                let over = |m: Option<&Option<Vec3>>| matches!((n, m), (Some(x), Some(Some(y))) if x.dot(*y) < -0.5);
                if over(row.last()) || over(above.get(i)) {
                    if out.folds == 0 {
                        out.fold_at = p;
                    }
                    out.folds += 1;
                }
            }
            row.push(n);
        }
        above = row;
    }
}

/// CV rows running back on themselves, cells of the net seen from behind.
fn net(part: &Part, out: &mut Single) {
    let s = &part.surface;
    let (nu, nv) = (s.count_u, s.count_v);
    let grev = |k: &[f64], d: usize, i: usize| k[i + 1..=i + d].iter().sum::<f64>() / d as f64;
    let gu: Vec<f64> = (0..nu).map(|i| grev(&s.knots_u, s.degree_u, i)).collect();
    let gv: Vec<f64> = (0..nv).map(|j| grev(&s.knots_v, s.degree_v, j)).collect();
    let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
    let mut bad: Vec<Uv> = Vec::new();
    let mut row = |cv: Vec<(Vec3, Uv)>| {
        let whole: f64 = cv.windows(2).map(|w| w[0].0.distance(w[1].0)).sum();
        let mut last: Option<Vec3> = None;
        for w in cv.windows(2) {
            let leg = w[1].0 - w[0].0;
            if leg.norm() <= 1e-4 * whole {
                continue;
            }
            // (turning by more than 150 degrees: a rounding never does)
            if last.is_some_and(|l| l.dot(leg) < -0.866 * l.norm() * leg.norm()) {
                bad.push(w[0].1);
            }
            last = Some(leg);
        }
    };
    for j in 0..nv {
        row((0..nu).map(|i| (s.cp(i, j), (gu[i], gv[j]))).collect());
    }
    for i in 0..nu {
        row((0..nv).map(|j| (s.cp(i, j), (gu[i], gv[j]))).collect());
    }
    let mut cells = Vec::new();
    for i in 0..nu - 1 {
        for j in 0..nv - 1 {
            let c = (s.cp(i + 1, j + 1) - s.cp(i, j)).cross(s.cp(i, j + 1) - s.cp(i + 1, j));
            cells.push((c, (0.5 * (gu[i] + gu[i + 1]), 0.5 * (gv[j] + gv[j + 1]))));
        }
    }
    let mut size: Vec<f64> = cells.iter().map(|c| c.0.norm()).collect();
    size.sort_by(|a, b| a.total_cmp(b));
    let least = 1e-2 * size[size.len() / 2];
    for (c, q) in cells {
        if c.norm() <= least {
            continue;
        }
        let q = (q.0.clamp(u0, u1), q.1.clamp(v0, v1));
        let (_, a, b) = first(s, q);
        let n = a.cross(b);
        if n.norm() > 1e-6 * a.norm() * b.norm() && c.dot(n) < -0.2 * c.norm() * n.norm() {
            bad.push(q);
        }
    }
    out.back = bad.len();
    if let Some(q) = bad.get(bad.len() / 2) {
        out.back_at = s.point(q.0.clamp(u0, u1), q.1.clamp(v0, v1));
    }
}

/// How often lines of the surface change the side they bend to; a wave counts from the height `least` (mm).
fn waves(part: &Part, least: f64, out: &mut Single) {
    let s = &part.surface;
    let (b0, b1) = bounds(part);
    for across in [false, true] {
        let (k, d0, d1, c0, c1) =
            if across { (spans(&s.knots_v, s.degree_v, s.count_v), b0.0, b1.0, b0.1, b1.1) } else { (spans(&s.knots_u, s.degree_u, s.count_u), b0.1, b1.1, b0.0, b1.0) };
        let n = ((k.len() - 1) * 8).clamp(24, 240);
        for f in [0.1, 0.3, 0.5, 0.7, 0.9] {
            let at = d0 + (d1 - d0) * f;
            for (x, y) in inside_ways(part, across, at) {
                let m = ((n as f64 * (y - x) / (c1 - c0)).ceil() as usize).max(8);
                // stretches bending to one side: (sign, length, sum of curvature x length, middle)
                let mut lobes: Vec<(f64, f64, f64, Vec3)> = Vec::new();
                let mut last: Option<Vec3> = None;
                for i in 0..=m {
                    let t = x + (y - x) * i as f64 / m as f64;
                    let uv = if across { (at, t) } else { (t, at) };
                    let g = s.frame(uv.0, uv.1);
                    let kn = g.normal_curvature(if across { g.sv } else { g.su });
                    let l = last.map_or(0.0, |q| q.distance(g.point));
                    last = Some(g.point);
                    match lobes.last_mut() {
                        Some(w) if w.0 * kn >= 0.0 => {
                            w.1 += l;
                            w.2 += l * kn;
                        }
                        _ => lobes.push((kn.signum(), l, l * kn, g.point)),
                    }
                }
                let mut sides: Vec<(f64, Vec3)> = Vec::new();
                for w in lobes {
                    if (w.2 * w.1).abs() / 8.0 >= least && sides.last().is_none_or(|q| q.0 != w.0) {
                        sides.push((w.0, w.3));
                    }
                }
                if sides.len() > out.waves + 1 {
                    out.waves = sides.len() - 1;
                    out.wave_at = sides[sides.len() / 2].1;
                }
            }
        }
    }
}

fn crossings(part: &Part, least: f64, out: &mut Single) {
    struct Seg {
        a: Uv,
        b: Uv,
        lp: usize,
        k: usize,
    }
    let mut segs = Vec::new();
    let mut long: Vec<Vec<f64>> = Vec::new();
    for (l, lp) in part.loops.iter().enumerate() {
        let mut acc = vec![0.0];
        for k in 0..lp.len() {
            let (a, b) = (lp[k], lp[(k + 1) % lp.len()]);
            let len = part.surface.point(a.0, a.1).distance(part.surface.point(b.0, b.1));
            acc.push(acc[k] + len);
            if a != b {
                segs.push(Seg { a, b, lp: l, k });
            }
        }
        long.push(acc);
    }
    segs.sort_by(|x, y| x.a.0.min(x.b.0).total_cmp(&y.a.0.min(y.b.0)));
    let side = |a: Uv, b: Uv, c: Uv| (b.0 - a.0) * (c.1 - a.1) - (b.1 - a.1) * (c.0 - a.0);
    for i in 0..segs.len() {
        let x = &segs[i];
        let hi = x.a.0.max(x.b.0);
        let (lo1, hi1) = (x.a.1.min(x.b.1), x.a.1.max(x.b.1));
        for y in &segs[i + 1..] {
            if y.a.0.min(y.b.0) > hi {
                break;
            }
            if y.a.1.min(y.b.1) > hi1 || y.a.1.max(y.b.1) < lo1 {
                continue;
            }
            let (o1, o2) = (side(x.a, x.b, y.a), side(x.a, x.b, y.b));
            let (o3, o4) = (side(y.a, y.b, x.a), side(y.a, y.b, x.b));
            if !(o1 * o2 < 0.0 && o3 * o4 < 0.0) {
                continue;
            }
            let t = o3 / (o3 - o4);
            let q = lerp(x.a, x.b, t);
            // the piece of the loop between the two places
            let cut = if x.lp == y.lp {
                let acc = &long[x.lp];
                let whole = acc[acc.len() - 1];
                let w = o1 / (o1 - o2);
                let (p, r) = (acc[x.k] + (acc[x.k + 1] - acc[x.k]) * t, acc[y.k] + (acc[y.k + 1] - acc[y.k]) * w);
                let d = (p - r).abs();
                d.min(whole - d)
            } else {
                *long[x.lp].last().unwrap_or(&0.0)
            };
            if cut < least {
                continue;
            }
            out.crossings += 1;
            if cut > out.crossing {
                out.crossing = cut;
                out.crossing_at = part.surface.point(q.0, q.1);
            }
        }
    }
}

/// `wave`: the height a wave must have, `cross`: the length a crossing must cut off (mm).
pub fn single(part: &Part, wave: f64, cross: f64) -> Single {
    let mut out = Single::default();
    for e in &part.sides {
        let l = e.length();
        out.edges.push((if l <= ONE_POINT && !part.trimmed { 0.0 } else { l }, part.surface.point(e.at(0.5 * l).uv.0, e.at(0.5 * l).uv.1)));
    }
    let round: f64 = out.edges.iter().map(|e| e.0).sum();
    out.area = area(part);
    let q = 0.25 * round * round - 4.0 * out.area;
    out.width = if q > 0.0 { 0.5 * (0.5 * round - q.sqrt()) } else { 0.25 * round };
    let m = middle(part);
    (out.middle, out.normal) = part.surface.point_normal(m.0, m.1);
    net(part, &mut out);
    folds(part, out.back > 0, &mut out);
    waves(part, wave, &mut out);
    crossings(part, cross, &mut out);
    out
}

/// Surfaces lying on another one within `tol`: (which, on which, largest distance, a point of it).
pub fn doubles(parts: &[Part], tol: f64) -> Vec<(usize, usize, f64, Vec3)> {
    let faces: Vec<usize> = (0..parts.len()).collect();
    let pts: Vec<Vec<Vec3>> = par::map(&faces, 16, |&f| {
        let part = &parts[f];
        let m = middle(part);
        let mut out = vec![part.surface.point(m.0, m.1)];
        let (b0, b1) = bounds(part);
        for j in 0..5 {
            let v = b0.1 + (b1.1 - b0.1) * (j as f64 + 0.5) / 5.0;
            for (x, y) in inside_ways(part, false, v) {
                out.extend([0.1, 0.5, 0.9].iter().map(|t| part.surface.point(x + (y - x) * t, v)));
            }
        }
        for e in &part.sides {
            let l = e.length();
            out.extend((0..6).map(|i| {
                let q = e.at(l * i as f64 / 6.0).uv;
                part.surface.point(q.0, q.1)
            }));
        }
        out
    });
    let grow = |p: &[Vec3], g: f64| {
        let mut b = (Vec3::new(f64::MAX, f64::MAX, f64::MAX), Vec3::new(f64::MIN, f64::MIN, f64::MIN));
        for q in p {
            b.0 = Vec3::new(b.0.x.min(q.x), b.0.y.min(q.y), b.0.z.min(q.z));
            b.1 = Vec3::new(b.1.x.max(q.x), b.1.y.max(q.y), b.1.z.max(q.z));
        }
        let r = Vec3::new(g, g, g);
        (b.0 - r, b.1 + r)
    };
    let small: Vec<_> = pts.iter().map(|p| grow(p, 0.0)).collect();
    // (the whole edges, not six points of each: a curved one reaches farther)
    let large: Vec<_> = parts.iter().map(|p| grow(&p.surface.points, tol)).collect();
    let mut order = faces.clone();
    order.sort_by(|&a, &b| large[a].0.x.total_cmp(&large[b].0.x));
    par::map(&faces, 8, |&a| {
        let mut out = Vec::new();
        for &b in &order {
            if large[b].0.x > small[a].0.x {
                break;
            }
            let (s, l) = (&small[a], &large[b]);
            if b == a || l.1.x < s.1.x || l.0.y > s.0.y || l.1.y < s.1.y || l.0.z > s.0.z || l.1.z < s.1.z {
                continue;
            }
            let face = Face::new(&parts[b].surface, &parts[b].loops);
            let mut far = (0.0f64, pts[a][0]);
            if pts[a].iter().all(|&p| {
                let d = face.closest(p, None).dist;
                if d > far.0 {
                    far = (d, p);
                }
                d <= tol
            }) {
                out.push((a, b, far.0, pts[a][0]));
            }
        }
        out
    })
    .into_iter()
    .flatten()
    .collect()
}
