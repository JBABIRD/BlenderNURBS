// SPDX-License-Identifier: Apache-2.0
//! Surface Fillet's Flow Control (Start / Interior / End) and Modify Range as Alias 2027.1 (alias_check/FILLET_FLOW_2027.md):
//! where a fillet ends when its two surfaces do not end at the same place, and where the surfaces of a set meet.
//!
//! The ball fillet is built on the inputs made longer; an end (or a joint) is a line across it, given per row of the section as
//! a place along the fillet (a length, measured on its middle row). The lines:
//! - square: the same place in every row;
//! - Connect Ends: the plane through both ends, square to the corner's plane;
//! - Edge Align: leaves each surface along its own end edge, between them the cubic Hermite blend over the section's parameter.

use crate::build::{edge_tangent, extend_by, outside, unit_normal};
use crate::diagnose::inside_loops;
use crate::iges_read::project_uv;
use crate::ops::{closed_directions, project_wrap, seam_ends};
use crate::surface::NurbsSurface;
use crate::vec3::Vec3;
use crate::Error;

/// Rows across the section in which the ends are given.
pub(crate) const ROWS: usize = 21;
/// Auto: an edge that runs on by more than this per length toward the corner ends square (Extend).
const MAX_SLOPE: f64 = 0.7;
/// Auto: the gap at the corner, in chords of the section, above which the end is square (Extend).
const MAX_GAP: f64 = 1.2;
/// AutoNear: how far one surface may run on beyond the end of the other, in chords of the section there, measured along the contact line that is
/// longer between the two ends; beyond that the fillet ends where the first of the two surfaces ends (measured 2.994 .. 3.003 on flat inputs with
/// corners of 60, 90 and 120 degrees, radius 3, 6 and 12 mm, 3.00 .. 3.01 on curved ones).
const MAX_BEYOND: f64 = 3.0;
/// Edge Align takes an edge's direction up to 80 degrees off square (tan 80 degrees; Alias: between slopes 5.6 and 5.8, corners of 60, 90 and 120 degrees).
const STEEPEST: f64 = 5.671_281_819_617_709;
/// Edge Align's middle CVs in Alias: off the cubic raised to degree 5 by this part of the way between the two ends, whatever the edges' slopes
/// (`steep`; 11 recordings, 20 .. 200 mm). Histories from before 2026-12-27: BLEND_SHIFT of the way between the cubic's inner CVs.
const SHIFT: f64 = 0.000386;
/// Alias' middle CVs of Edge Align lie at 0.30035 / 0.69965 of the way where the cubic raised to degree 5 has 0.3 / 0.7.
const BLEND_SHIFT: f64 = 0.00035;
/// How far an end line may be off the ball's surface between the contacts, in chords of the section, when the fillet's sections follow it: above
/// that the surface soon folds.
const MAX_OFF: f64 = 0.025;

/// Alias' Flow Control values. (Free, Ignore Junctions and User Defined gave Extend's results in Alias.)
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Flow {
    /// Auto as it was until 2026-12-27: however far the one surface runs on, the fillet goes with it.
    Auto,
    /// Alias' Auto: Default's end where one surface runs on by more than three chords.
    AutoNear,
    Default,
    Extend,
    Connect,
    EdgeAlign,
}

#[derive(Clone, Copy, Debug)]
pub struct Flows {
    pub start: Flow,
    pub interior: Flow,
    pub end: Flow,
    /// Modify Range: fractions of the Default run; each acts only where that end's flow is Default.
    pub range: (f64, f64),
    /// The start is where the surface begins (a variable radius counts from there); else see [`runs_back`].
    pub own_start: bool,
    /// An end line that the sections cannot follow ([`Track::held`]) is laid square, [`take_note`] tells (off: histories from before
    /// 2026-12-27, whose fillets folded there).
    pub held: bool,
    /// Edge Align where a surface's edge lies within 10 degrees of the fillet's direction, as Alias (off: histories from before 2026-12-27, whose
    /// limit was 5.7 degrees and which end square there).
    pub steep: bool,
}

/// What the last fillets did with explicit end lines: bit 0 / 1: the start / the end laid square instead; and how far a line kept is off the
/// ball's surface between the contacts.
static NOTE: std::sync::Mutex<(u8, f64)> = std::sync::Mutex::new((0, 0.0));

/// (start laid square, end laid square, the largest distance from the ball's surface of an end line kept) since it was last asked.
pub fn take_note() -> (bool, bool, f64) {
    let (bits, off) = std::mem::replace(&mut *NOTE.lock().unwrap_or_else(|e| e.into_inner()), (0, 0.0));
    (bits & 1 != 0, bits & 2 != 0, off)
}

impl Flow {
    fn is_auto(self) -> bool {
        matches!(self, Flow::Auto | Flow::AutoNear)
    }
}

impl Flows {
    pub fn all(f: Flow) -> Flows {
        Flows { start: f, interior: f, end: f, range: (0.0, 1.0), own_start: false, held: false, steep: false }
    }
}

/// An input surface with its trim (empty loops: untrimmed).
#[derive(Clone, Copy)]
pub(crate) struct Face<'a> {
    pub s: &'a NurbsSurface,
    pub loops: &'a [Vec<(f64, f64)>],
}

impl Face<'_> {
    /// Does point `p` (on or near the surface) lie on the face: inside the natural edges and the trim?
    pub fn holds(&self, p: Vec3) -> bool {
        if outside(self.s, p) {
            return false;
        }
        if self.loops.iter().all(|l| l.len() < 3) {
            return true;
        }
        inside_loops(&self.loops.to_vec(), project_uv(self.s, p, None))
    }

    /// Direction of the face's edge (trimmed or natural) at `p`, a point on it within `near`.
    fn edge(&self, p: Vec3, near: f64) -> Option<Vec3> {
        let (u, v) = project_uv(self.s, p, None);
        let d = self.s.derivatives(u, v, 1);
        let (su, sv) = (d[1][0], d[0][1]);
        let mut best: Option<(f64, Vec3)> = None;
        for lp in self.loops.iter().filter(|l| l.len() > 2) {
            for k in 0..lp.len() {
                let (q, r) = (lp[k], lp[(k + 1) % lp.len()]);
                let (a, dir) = (su * (q.0 - u) + sv * (q.1 - v), su * (r.0 - q.0) + sv * (r.1 - q.1));
                let l2 = dir.dot(dir);
                if l2 <= 1e-24 * near * near {
                    continue;
                }
                let dist = (a + dir * (-a.dot(dir) / l2).clamp(0.0, 1.0)).norm();
                if best.is_none_or(|b| dist < b.0) {
                    best = Some((dist, dir));
                }
            }
        }
        match best {
            Some((dist, dir)) if dist <= near => dir.normalized(1e-300),
            _ => edge_tangent(self.s, p),
        }
    }

    /// How far the face goes beyond `p` in direction `dir`.
    fn beyond(&self, p: Vec3, dir: Vec3) -> f64 {
        let mut far: f64 = 0.0;
        let mut see = |u: f64, v: f64| far = far.max((self.s.point(u, v) - p).dot(dir));
        if self.loops.iter().any(|l| l.len() > 2) {
            self.loops.iter().flatten().for_each(|&(u, v)| see(u, v));
        } else {
            let ((u0, u1), (v0, v1)) = (self.s.domain_u(), self.s.domain_v());
            for k in 0..=16 {
                let w = k as f64 / 16.0;
                let (u, v) = (u0 + (u1 - u0) * w, v0 + (v1 - v0) * w);
                for (x, y) in [(u, v0), (u, v1), (u0, v), (u1, v)] {
                    see(x, y);
                }
            }
        }
        far
    }
}

/// Point of the fillet `f` at section parameter `s` and place `t` along it (both 0 .. 1).
pub(crate) fn at(f: &NurbsSurface, s: f64, t: f64) -> Vec3 {
    let (u0, u1) = f.domain_u();
    let (v0, v1) = f.domain_v();
    f.point(u0 + (u1 - u0) * s, v0 + (v1 - v0) * t)
}

pub(crate) fn bisect(ok: &dyn Fn(f64) -> bool, mut good: f64, mut bad: f64) -> f64 {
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

/// The longest run of `f` (normalized along, looked at in `n` steps) where both contacts lie on `a` and `b`.
pub(crate) fn valid_run(f: &NurbsSurface, a: Face, b: Face, n: usize) -> Option<(f64, f64)> {
    let ok = |t: f64| a.holds(at(f, 0.0, t)) && b.holds(at(f, 1.0, t));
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

/// Going from `from` toward `to`, the last place where `inside` still holds; `to` when it never stops.
pub(crate) fn leave(inside: &dyn Fn(f64) -> bool, from: f64, to: f64) -> f64 {
    let n = 100;
    let mut last = from;
    for k in 1..=n {
        let t = from + (to - from) * k as f64 / n as f64;
        if !inside(t) {
            return bisect(inside, last, t);
        }
        last = t;
    }
    to
}

/// The ball fillet between `a` and `b` on the inputs made longer by `base` (`build`), made longer still where a flow needs it:
/// Alias ends a fillet where the last of the two surfaces ends, however far the other one has to be carried on for that.
/// `wanted`: whether its start / end in its own direction are ends of the whole fillet.
pub(crate) fn reach(a: Face, b: Face, base: f64, flows: &Flows, wanted: [bool; 2], build: &dyn Fn(&NurbsSurface, &NurbsSurface) -> Option<NurbsSurface>) -> Option<NurbsSurface> {
    let mut by = [[base; 4]; 2];
    let build = |by: &[[f64; 4]; 2]| build(&extend_by(a.s, by[0], base).ok()?, &extend_by(b.s, by[1], base).ok()?);
    let mut f = build(&by)?;
    if flows.start == Flow::Default && flows.end == Flow::Default || crate::build::NEAR_REACH.get() {
        return Some(f);
    }
    for _ in 0..3 {
        let Some((t0, t1)) = valid_run(&f, a, b, 480) else { break };
        let closed = at(&f, 0.5, 0.0).distance(at(&f, 0.5, 1.0)) < 1e-6 * base;
        let mut more = false;
        for (from, to) in [(t0, 0.0), (t1, 1.0)] {
            if closed || !wanted[to as usize] {
                continue;
            }
            let dir = at(&f, 0.5, to) - at(&f, 0.5, (to - 0.02f64).abs());
            let Some(dir) = dir.normalized(1e-300) else { continue };
            for (k, (on, other)) in [(a, b), (b, a)].into_iter().enumerate() {
                let s = k as f64;
                if leave(&|t| on.holds(at(&f, s, t)), from, to) != to {
                    continue;
                }
                // (a surface that is not flat is not carried on further than four times its own length)
                let flat = other.s.degree_u == 1 && other.s.degree_v == 1;
                let own = other.beyond(at(&f, 1.0 - s, from), dir) + other.beyond(at(&f, 1.0 - s, from), dir * -1.0);
                let mut need = (on.beyond(at(&f, s, to), dir) + base).min(if flat { f64::MAX } else { 4.0 * own + base });
                if ![flows.start, flows.end].iter().any(|&f| matches!(f, Flow::Auto | Flow::Extend | Flow::Connect | Flow::EdgeAlign)) {
                    // (Alias' Auto does not follow it further than this)
                    let chord = at(&f, 0.0, from).distance(at(&f, 1.0, from));
                    need = need.min((MAX_BEYOND + 1.0) * chord + base);
                }
                for (e, out) in outward(other.s).into_iter().enumerate() {
                    if out.dot(dir) > 0.3 && by[1 - k][e] + need > by[1 - k][e] {
                        by[1 - k][e] += need;
                        more = true;
                    }
                }
            }
        }
        if !more {
            break;
        }
        let Some(mut g) = build(&by) else { break };
        let Some((r0, r1)) = valid_run(&g, a, b, 480) else { break };
        let was = at(&f, 0.5, t0);
        if at(&g, 0.5, r1).distance(was) < at(&g, 0.5, r0).distance(was) {
            g = g.reversed_v();
        }
        f = g;
    }
    Some(f)
}

/// Unit directions out of `s` across the middles of its edges U0, U1, V0, V1.
fn outward(s: &NurbsSurface) -> [Vec3; 4] {
    let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
    let (um, vm) = (0.5 * (u0 + u1), 0.5 * (v0 + v1));
    let du = |u: f64| s.derivatives(u, vm, 1)[1][0].normalized(1e-300).unwrap_or(Vec3::ZERO);
    let dv = |v: f64| s.derivatives(um, v, 1)[0][1].normalized(1e-300).unwrap_or(Vec3::ZERO);
    [du(u0) * -1.0, du(u1), dv(v0) * -1.0, dv(v1)]
}

/// A stretch of a fillet between one surface of each side: its ball fillet `f` from `from` to `to` (0 .. 1 along `f`).
pub(crate) struct Part<'a> {
    pub f: &'a NurbsSurface,
    pub a: Face<'a>,
    pub b: Face<'a>,
    /// The surfaces' numbers in their sets.
    pub ids: [usize; 2],
    pub from: f64,
    pub to: f64,
}

/// The parts of a fillet one after the other; places along it are lengths on the middle row, 0 at the first part's `from`.
pub(crate) struct Track<'a> {
    parts: Vec<Part<'a>>,
    /// Where the parts begin, and the end of the last.
    starts: Vec<f64>,
}

/// One end of a fillet or a joint on one side: what the surface does there.
struct Side {
    /// How far the surface's edge runs on along the fillet per length toward the corner (None: no edge there).
    slope: Option<f64>,
    /// Unit direction in the surface, square to the fillet, toward the corner.
    toward: Vec3,
    /// d/ds of the fillet: its part toward the corner, and along the fillet; and the fillet's speed along.
    arm: f64,
    drift: f64,
    speed: f64,
}

impl<'a> Track<'a> {
    pub fn new(parts: Vec<Part<'a>>) -> Track<'a> {
        let mut starts = vec![0.0];
        for p in &parts {
            let m = |k: usize| at(p.f, 0.5, p.from + (p.to - p.from) * k as f64 / 64.0);
            let len: f64 = (1..=64).map(|k| m(k).distance(m(k - 1))).sum();
            starts.push(starts[starts.len() - 1] + len.max(1e-300));
        }
        Track { parts, starts }
    }

    fn part(&self, y: f64) -> usize {
        (1..self.parts.len()).rev().find(|&k| y >= self.starts[k]).unwrap_or(0)
    }

    fn rate(&self, k: usize) -> f64 {
        (self.parts[k].to - self.parts[k].from) / (self.starts[k + 1] - self.starts[k])
    }

    fn t(&self, k: usize, y: f64) -> f64 {
        (self.parts[k].from + (y - self.starts[k]) * self.rate(k)).clamp(0.0, 1.0)
    }

    /// The place of the along parameter `t` of part `k`.
    pub fn place(&self, k: usize, t: f64) -> f64 {
        self.starts[k] + (t - self.parts[k].from) / self.rate(k)
    }

    /// The ends of what is there of the first and the last part.
    fn limits(&self) -> (f64, f64) {
        let n = self.parts.len() - 1;
        let (r0, r1) = (self.rate(0), self.rate(n));
        let lo = (if r0 > 0.0 { 0.0 } else { 1.0 } - self.parts[0].from) / r0;
        let hi = self.starts[n] + (if r1 > 0.0 { 1.0 } else { 0.0 } - self.parts[n].from) / r1;
        (lo, hi)
    }

    pub fn point(&self, s: f64, y: f64) -> Vec3 {
        let k = self.part(y);
        at(self.parts[k].f, s, self.t(k, y))
    }

    /// Point, d/ds and d/dy.
    fn frame(&self, s: f64, y: f64) -> (Vec3, Vec3, Vec3) {
        let k = self.part(y);
        let f = self.parts[k].f;
        let ((u0, u1), (v0, v1)) = (f.domain_u(), f.domain_v());
        let d = f.derivatives(u0 + (u1 - u0) * s, v0 + (v1 - v0) * self.t(k, y), 1);
        (d[0][0], d[1][0] * (u1 - u0), d[0][1] * ((v1 - v0) * self.rate(k)))
    }

    fn face(&self, k: usize, side: usize) -> Face<'a> {
        if side == 0 { self.parts[k].a } else { self.parts[k].b }
    }

    fn holds(&self, side: usize, y: f64) -> bool {
        self.face(self.part(y), side).holds(self.point(side as f64, y))
    }

    /// Chord of the section at `y`, and the distance from a contact to the corner of the tangent lines there.
    fn section(&self, y: f64, a: &Side, b: &Side) -> (f64, f64) {
        let d = self.point(1.0, y) - self.point(0.0, y);
        let c = d.norm();
        let turn = (a.toward.dot(d) - b.toward.dot(d)) / c.max(1e-300);
        (c, c / turn.max(1e-3))
    }

    /// Side 0 or 1 at `y`; `edge`: the direction of the surface's edge there.
    fn side(&self, side: usize, y: f64, edge: Option<Vec3>) -> Option<Side> {
        let s = side as f64;
        let (p, ds, dy) = self.frame(s, y);
        let speed = dy.norm();
        let along = dy.normalized(1e-300)?;
        let srf = self.face(self.part(y), side).s;
        let (u, v) = project_uv(srf, p, None);
        let mut toward = unit_normal(srf, u, v)?.cross(along).normalized(1e-9)?;
        if toward.dot(self.point(1.0 - s, y) - p) < 0.0 {
            toward = toward * -1.0;
        }
        let slope = edge.map(|e| {
            let c = e.dot(toward);
            if c.abs() < 1e-6 { f64::INFINITY } else { e.dot(along) / c }
        });
        Some(Side { slope, toward, arm: ds.dot(toward), drift: ds.dot(along), speed })
    }

    /// Alias' Edge Align line from `ya` on side A to `yb` on side B, leaving them with the slopes `ma`, `mb`.
    fn edge_align(&self, ya: f64, yb: f64, a: &Side, b: &Side, ma: f64, mb: f64, steep: bool) -> Vec<f64> {
        let c1 = ya + (ma * a.arm - a.drift) / a.speed / 3.0;
        let c2 = yb - (mb * b.arm - b.drift) / b.speed / 3.0;
        rows().map(|s| {
            let r = 1.0 - s;
            let shift = if steep { SHIFT * (yb - ya) } else { BLEND_SHIFT * (c2 - c1) } * 10.0 * s * s * r * r * (r - s);
            ya * r * r * r + 3.0 * c1 * s * r * r + 3.0 * c2 * s * s * r + yb * s * s * s + shift
        }).collect()
    }

    /// Alias' Connect Ends line: the plane through both ends, square to the corner's plane.
    fn connect(&self, ya: f64, yb: f64) -> Vec<f64> {
        let ym = 0.5 * (ya + yb);
        let (m0, m1) = (self.point(0.0, ym), self.point(1.0, ym));
        let across = m1 - m0;
        let (pa, pb) = (self.point(0.0, ya), self.point(1.0, yb));
        let sag = self.point(0.5, ym) - (m0 + m1) * 0.5;
        let normal = if sag.norm() > 1e-6 * across.norm() { (pb - pa).cross(sag).normalized(1e-300) } else { None };
        rows().map(|s| {
            let part = (self.point(s, ym) - m0).dot(across) / across.dot(across).max(1e-300);
            let guess = ya + (yb - ya) * part;
            let Some(n) = normal.filter(|_| s > 0.0 && s < 1.0) else { return guess };
            let mut y = guess;
            for _ in 0..30 {
                let (p, _, dy) = self.frame(s, y);
                let step = (p - pa).dot(n) / dy.dot(n);
                if !step.is_finite() || (y - step - guess).abs() > across.norm() + (yb - ya).abs() {
                    return guess;
                }
                y -= step;
                if step.abs() < 1e-12 * across.norm() {
                    break;
                }
            }
            y
        }).collect()
    }

    /// Auto: whether Edge Align's line from `ya` to `yb` is not too oblique.
    fn suits(&self, ya: f64, yb: f64, a: &Side, b: &Side, ma: f64, mb: f64) -> bool {
        if ma.abs().max(mb.abs()) > MAX_SLOPE * (1.0 + 1e-6) {
            return false;
        }
        let (c, d) = self.section(0.5 * (ya + yb), a, b);
        let gap = ya - yb;
        !(gap.abs() > c && (gap + d * (ma - mb)).abs() > MAX_GAP * c)
    }

    /// Whether one surface runs on too far beyond the end of the other for Alias' Auto (the surfaces stop at `ys`).
    fn beyond(&self, ys: [f64; 2]) -> bool {
        let length = |s: f64| {
            let p = |k: usize| self.point(s, ys[0] + (ys[1] - ys[0]) * k as f64 / 32.0);
            (1..=32).map(|k| p(k).distance(p(k - 1))).sum::<f64>()
        };
        // (the end of the surface that stops first: the one whose own contact is not on it any more at the other's end)
        let first = if self.holds(0, ys[1]) { ys[1] } else { ys[0] };
        let chord = self.point(0.0, first).distance(self.point(1.0, first));
        length(0.0).max(length(1.0)) > MAX_BEYOND * chord
    }

    /// The line at an end: the surfaces stop at `ys` (A, B; `edges`: the directions of their edges there).
    fn end(&self, flow: Flow, upper: bool, ys: [f64; 2], edges: [Option<Vec3>; 2], steep: bool) -> Vec<f64> {
        let (near, far) = if (ys[0] < ys[1]) == upper { (ys[0], ys[1]) } else { (ys[1], ys[0]) };
        let square = |y: f64| vec![y; ROWS];
        match flow {
            Flow::Default => square(near),
            Flow::Extend => square(far),
            Flow::Connect => self.connect(ys[0], ys[1]),
            Flow::AutoNear if self.beyond(ys) => square(near),
            Flow::Auto | Flow::AutoNear | Flow::EdgeAlign => {
                let (Some(a), Some(b)) = (self.side(0, ys[0], edges[0]), self.side(1, ys[1], edges[1])) else { return square(far) };
                let (mut ma, mut mb) = (a.slope.unwrap_or(0.0), b.slope.unwrap_or(0.0));
                if steep && flow == Flow::EdgeAlign {
                    // an edge nearly along the fillet gives no direction: that surface is left toward the other one's end
                    let chord = self.point(1.0, ys[1]) - self.point(0.0, ys[0]);
                    if ma.abs() > STEEPEST {
                        ma = (ys[1] - ys[0]) * a.speed / chord.dot(a.toward);
                    }
                    if mb.abs() > STEEPEST {
                        mb = (ys[1] - ys[0]) * b.speed / chord.dot(b.toward);
                    }
                    return if ma.is_finite() && mb.is_finite() { self.edge_align(ys[0], ys[1], &a, &b, ma, mb, steep) } else { square(far) };
                }
                if flow.is_auto() && !self.suits(ys[0], ys[1], &a, &b, ma, mb) || !usable(ma) || !usable(mb) {
                    return square(far);
                }
                self.edge_align(ys[0], ys[1], &a, &b, ma, mb, steep)
            }
        }
    }

    /// [`Track::beyond`] where the fillet could not be built to the end of the longer surface (`lim`: a tip of the other one, nothing to carry on):
    /// what is left of that surface counts too.
    fn cut_short(&self, ys: [f64; 2], lim: f64, k: usize) -> bool {
        let s = match (ys[0] == lim, ys[1] == lim) {
            (true, false) => 0,
            (false, true) => 1,
            _ => return false,
        };
        let near = ys[1 - s];
        let side = s as f64;
        let p = |k: usize| self.point(side, near + (lim - near) * k as f64 / 32.0);
        let length: f64 = (1..=32).map(|k| p(k).distance(p(k - 1))).sum();
        let out = self.frame(side, lim).2 * (lim - near).signum();
        let left = out.normalized(1e-300).map_or(0.0, |d| self.face(k, s).beyond(p(32), d));
        length + left > MAX_BEYOND * self.point(0.0, near).distance(self.point(1.0, near))
    }

    /// The end `line` from `ys.0` to `ys.1` where the fillet can follow it: inside what was built of it (beyond a side closed to a point there is
    /// nothing; else the plane through both ends) and near enough to a curve of the sections' own degree. Returns it with its distance from
    /// that curve; None: neither.
    fn held(&self, line: Vec<f64>, ys: [f64; 2]) -> Option<(Vec<f64>, f64)> {
        let (lo, hi) = self.limits();
        let eps = 1e-6 * self.starts[self.parts.len()];
        let inside = |l: &[f64]| l.iter().all(|&y| y >= lo - eps && y <= hi + eps);
        let line = if inside(&line) { line } else { Some(self.connect(ys[0], ys[1])).filter(|l| inside(l))? };
        let f = self.parts[0].f;
        if f.degree_u < 3 {
            return Some((line, 0.0));
        }
        let pts: Vec<Vec3> = rows().zip(&line).map(|(s, &y)| self.point(s, y)).collect();
        let c = crate::ops::fit_curve(&pts, f.degree_u, f.knots_u.len() - 2 * f.degree_u - 1, Some(&rows().collect::<Vec<_>>())).ok()?;
        let off = rows().zip(&pts).fold(0.0f64, |m, (s, p)| m.max(c.point(s).distance(*p)));
        (off <= MAX_OFF * self.point(0.0, ys[0]).distance(self.point(1.0, ys[0]))).then_some((line, off))
    }

    /// The lines at the joints (where the surface changes on side A or B), in their order.
    fn joints(&self, flow: Flow, near: f64, steep: bool) -> Vec<Vec<f64>> {
        let usable = |m: f64| if steep { m.abs() <= STEEPEST } else { usable(m) };
        let n = self.parts.len();
        let square = |y: f64| vec![y; ROWS];
        // (place, the surfaces that end there: their edges)
        let mut js: Vec<(f64, [Option<Vec3>; 2], [bool; 2])> = Vec::new();
        for k in 1..n {
            let y = self.starts[k];
            let mut j = (y, [None, None], [false, false]);
            for side in 0..2 {
                if self.parts[k - 1].ids[side] != self.parts[k].ids[side] {
                    let p = self.point(side as f64, y);
                    j.1[side] = self.face(k - 1, side).edge(p, near).or_else(|| self.face(k, side).edge(p, near));
                    j.2[side] = true;
                }
            }
            js.push(j);
        }
        if matches!(flow, Flow::Default | Flow::Extend) {
            return js.iter().map(|j| square(j.0)).collect();
        }
        let line = |ya: f64, yb: f64, a: &Side, b: &Side, ma: f64, mb: f64| {
            if flow == Flow::Connect { self.connect(ya, yb) } else { self.edge_align(ya, yb, a, b, ma, mb, steep) }
        };
        let mut out = Vec::new();
        let mut k = 0;
        while k < js.len() {
            let (y, e, on) = js[k];
            k += 1;
            // Auto: joints of both sides close to each other become one
            if flow.is_auto() && k < js.len() && on[0] != on[1] && js[k].2[0] != js[k].2[1] && js[k].2 != on {
                let (ya, yb) = if on[0] { (y, js[k].0) } else { (js[k].0, y) };
                let (ea, eb) = if on[0] { (e[0], js[k].1[1]) } else { (js[k].1[0], e[1]) };
                if let (Some(a), Some(b)) = (self.side(0, ya, ea), self.side(1, yb, eb)) {
                    let (ma, mb) = (a.slope.unwrap_or(0.0), b.slope.unwrap_or(0.0));
                    if self.suits(ya, yb, &a, &b, ma, mb) {
                        out.push(self.edge_align(ya, yb, &a, &b, ma, mb, steep));
                        k += 1;
                        continue;
                    }
                }
            }
            let (Some(a), Some(b)) = (self.side(0, y, e[0]), self.side(1, y, e[1])) else {
                out.push(square(y));
                continue;
            };
            let (ma, mb) = (a.slope.unwrap_or(0.0), b.slope.unwrap_or(0.0));
            if !usable(ma) || !usable(mb) || flow.is_auto() && !self.suits(y, y, &a, &b, ma, mb) {
                out.push(square(y));
            } else if on[0] && on[1] {
                out.push(line(y, y, &a, &b, ma, mb));
            } else {
                // the other surface goes on: met squarely where this one's edge, run on straight, comes out at the corner
                let (_, d) = self.section(y, &a, &b);
                let there = y + d * (ma + mb);
                out.push(if on[0] { line(y, there, &a, &b, ma, 0.0) } else { line(there, y, &a, &b, 0.0, mb) });
            }
        }
        out
    }

    /// Where the contact of `side` lies on its surfaces.
    fn on(&self, side: usize) -> (f64, f64) {
        let (lo, hi) = self.limits();
        let inside = |y: f64| self.holds(side, y);
        (leave(&inside, 0.0, lo), leave(&inside, self.starts[self.parts.len()], hi))
    }

    /// All lines of a fillet that is no ring: its start, the joints (`inner`), its end.
    pub fn lines(&self, flows: &Flows, inner: bool) -> Result<Vec<Vec<f64>>, Error> {
        let (lo, hi) = self.limits();
        let total = self.starts[self.parts.len()];
        let near = 1e-3 * self.point(0.0, 0.5 * total).distance(self.point(1.0, 0.5 * total));
        let on = [self.on(0), self.on(1)];
        let back = !flows.own_start && self.runs_back(0.5 * total);
        let (first, last) = if back { (flows.end, flows.start) } else { (flows.start, flows.end) };
        let end = |upper: bool, flow: Flow| {
            let ys = [0, 1].map(|s: usize| if upper { on[s].1 } else { on[s].0 });
            let k = if upper { self.parts.len() - 1 } else { 0 };
            // (a contact still on its surface where the fillet stops has no edge there)
            let edges = [0, 1].map(|s: usize| if ys[s] == if upper { hi } else { lo } { None } else { self.face(k, s).edge(self.point(s as f64, ys[s]), near) });
            let short = flows.held && flow == Flow::AutoNear && self.cut_short(ys, if upper { hi } else { lo }, k);
            let line = self.end(if short { Flow::Default } else { flow }, upper, ys, edges, flows.steep);
            if !flows.held || line.iter().all(|&y| y == line[0]) {
                return line;
            }
            let kept = self.held(line, ys);
            if !flow.is_auto() {
                let mut note = NOTE.lock().unwrap_or_else(|e| e.into_inner());
                match &kept {
                    Some((_, off)) => note.1 = note.1.max(*off),
                    None => note.0 |= if upper == back { 1 } else { 2 },
                }
            }
            kept.map_or_else(|| self.end(Flow::Extend, upper, ys, edges, flows.steep), |k| k.0)
        };
        let (mut start, mut stop) = (end(false, first), end(true, last));
        // Modify Range: fractions of the Default run, counted from the fillet's own start
        let (d0, d1) = (on[0].0.max(on[1].0), on[0].1.min(on[1].1));
        let (r0, r1) = (flows.range.0.clamp(0.0, 1.0), flows.range.1.clamp(0.0, 1.0));
        let (r0, r1) = if back { (1.0 - r1, 1.0 - r0) } else { (r0, r1) };
        if first == Flow::Default {
            start = vec![d0 + (d1 - d0) * r0; ROWS];
        }
        if last == Flow::Default {
            stop = vec![d0 + (d1 - d0) * r1; ROWS];
        }
        let gap = 1e-6 * total;
        let before = |p: &[f64], q: &[f64]| p.iter().zip(q).all(|(x, y)| y - x > gap);
        if !before(&start, &stop) {
            return Err(Error::Invalid("nothing is left of the fillet between its ends (Flow Control, Modify Range)".into()));
        }
        let chain = |mid: Vec<Vec<f64>>| {
            let mut out = vec![start.clone()];
            let mut crossed = false;
            for l in mid {
                if !before(&start, &l) || !before(&l, &stop) {
                    continue;                   // at or beyond an end: no joint
                }
                if before(&out[out.len() - 1], &l) { out.push(l) } else { crossed = true }
            }
            out.push(stop.clone());
            (out, crossed)
        };
        if !inner {
            return Ok(vec![start, stop]);
        }
        let (out, crossed) = chain(self.joints(flows.interior, near, flows.steep));
        // (joints that run into each other: square ones)
        Ok(if crossed { chain(self.joints(Flow::Default, near, flows.steep)).0 } else { out })
    }

    /// Whether the track runs from the fillet's end to its start: the start is the end against (normal of A) x (normal of B),
    /// both toward the ball. (All of Alias' recorded parts fit this; the rule itself is not recorded.)
    fn runs_back(&self, y: f64) -> bool {
        let (pa, pb) = (self.point(0.0, y), self.point(1.0, y));
        let k = self.part(y);
        let normal = |side: usize, p: Vec3, other: Vec3| {
            let srf = self.face(k, side).s;
            let (u, v) = project_uv(srf, p, None);
            let n = unit_normal(srf, u, v)?;
            Some(if n.dot(other - p) < 0.0 { n * -1.0 } else { n })
        };
        match (normal(0, pa, pb), normal(1, pb, pa)) {
            (Some(na), Some(nb)) => na.cross(nb).dot(self.frame(0.5, y).2) > 0.0,
            _ => false,
        }
    }

    /// The contact lines of `side` between the places `y0` and `y1`, as far as they lie on the surfaces: (surface, uv line).
    pub fn contacts(&self, side: usize, y0: f64, y1: f64, count: usize) -> Vec<(usize, Vec<(f64, f64)>)> {
        let (on0, on1) = self.on(side);
        let (y0, y1) = (y0.max(on0), y1.min(on1));
        let n = self.parts.len();
        let mut out = Vec::new();
        let mut k = 0;
        while k < n {
            let id = self.parts[k].ids[side];
            let first = k;
            while k + 1 < n && self.parts[k + 1].ids[side] == id {
                k += 1;
            }
            let from = if first == 0 { y0 } else { y0.max(self.starts[first]) };
            let to = if k + 1 == n { y1 } else { y1.min(self.starts[k + 1]) };
            k += 1;
            if to - from <= 1e-9 * self.starts[n] {
                continue;
            }
            let srf = self.face(first, side).s;
            let closed = closed_directions(srf);
            let mut guess = None;
            let mut line: Vec<(f64, f64)> = (0..count)
                .map(|m| {
                    let uv = project_wrap(srf, self.point(side as f64, from + (to - from) * m as f64 / (count - 1) as f64), guess, closed);
                    guess = Some(uv);
                    uv
                })
                .collect();
            seam_ends(srf, &mut line, closed);
            out.push((id, line));
        }
        out
    }
}

/// Explicit Edge Align or Connect Ends along an edge nearly parallel to the fillet makes no line.
fn usable(slope: f64) -> bool {
    slope.abs() < 10.0
}

fn rows() -> impl Iterator<Item = f64> {
    (0..ROWS).map(|i| i as f64 / (ROWS - 1) as f64)
}

/// Cut the fillet `f` between `a` (at u0) and `b` (at u1), built on the inputs made longer, as Flow Control asks. Returns it with
/// its contact lines (uv).
#[allow(clippy::type_complexity)]
pub(crate) fn cut(f: &NurbsSurface, a: Face, b: Face, flows: &Flows, tol: f64, min_spans: usize) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>), Error> {
    let (t0, t1) = valid_run(f, a, b, 480).ok_or_else(|| Error::Invalid("the fillet lies outside the surfaces".into()))?;
    let track = Track::new(vec![Part { f, a, b, ids: [0, 0], from: t0, to: t1 }]);
    // a ring (round a pipe) that lies on both surfaces all the way has no ends to cut
    let ring = t0 == 0.0 && t1 == 1.0 && [0.0, 0.5, 1.0].iter().all(|&s| at(f, s, 0.0).distance(at(f, s, 1.0)) < 1e-6 * at(f, s, 0.0).distance(at(f, s, 0.5)));
    let lines = if ring { vec![vec![0.0; ROWS], vec![track.starts[1]; ROWS]] } else { track.lines(flows, false)? };
    let cols = if crate::build::is_closer() { crate::build::CLOSE_COLS } else { 121 };
    let mut grid = Vec::with_capacity(ROWS * cols);
    for (i, s) in rows().enumerate() {
        let (y0, y1) = (lines[0][i], lines[1][i]);
        grid.extend((0..cols).map(|j| track.point(s, y0 + (y1 - y0) * j as f64 / (cols - 1) as f64)));
    }
    let su = f.knots_u.len() - 2 * f.degree_u - 1;
    // the inputs' normals along the fillet's two contact rows, for the angle test of the fit
    let project = |srf: &NurbsSurface, row: usize| -> Vec<(f64, f64)> {
        let closed = closed_directions(srf);
        let mut guess = None;
        (0..cols)
            .map(|j| {
                let uv = project_wrap(srf, grid[row * cols + j], guess, closed);
                guess = Some(uv);
                uv
            })
            .collect()
    };
    let (pa, pb) = (project(a.s, 0), project(b.s, ROWS - 1));
    let own = |side: usize, j: usize| {
        let r = side * (ROWS - 1);
        let (_, ds, dy) = track.frame(side as f64, lines[0][r] + (lines[1][r] - lines[0][r]) * j as f64 / (cols - 1) as f64);
        Some(ds.cross(dy))
    };
    let normals = crate::build::contact_normals(&grid, ROWS, cols, [(a.s, &pa), (b.s, &pb)], tol, &own);
    let best = crate::build::fit_along(&grid, ROWS, cols, f.degree_u, f.degree_v, su.max(1), min_spans, tol, &normals)?;
    let contact = |side: usize| {
        let r = side * (ROWS - 1);
        track.contacts(side, lines[0][r], lines[1][r], cols).pop().map(|x| x.1).ok_or_else(|| Error::Invalid("the fillet does not touch both surfaces".into()))
    };
    Ok((best, contact(0)?, contact(1)?))
}

/// [`cut`] for a fillet made elsewhere (Build Theoretical) on the inputs made longer.
#[allow(clippy::type_complexity)]
pub fn fillet_ends(f: &NurbsSurface, a: (&NurbsSurface, &[Vec<(f64, f64)>]), b: (&NurbsSurface, &[Vec<(f64, f64)>]), flows: &Flows, tol: f64) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>), Error> {
    cut(f, Face { s: a.0, loops: a.1 }, Face { s: b.0, loops: b.1 }, flows, tol, 1)
}
