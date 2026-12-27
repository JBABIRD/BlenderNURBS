// SPDX-License-Identifier: Apache-2.0
//! Object Edit > Align of two surfaces with Alias' own rule and options (alias_check/ALIGN_OPTIONS_2027.md).
//!
//! The slave keeps its degree and spans. At places along its edge the aligned rows are worked out from the
//! master, then CVs are fitted to them. With one span along the edge: as many places as CVs (at their Greville
//! parameters), the rows pass through. With more: the rows keep their tangents at both ends, least squares
//! between (measured with degree 2, 2 spans and degree 3, 4 spans). The rows:
//! - The edge point lies on the master's edge at the same fraction of the arc length as on the slave's own
//!   edge (Position Influence 0), at the same parameter (1), or in between (linear in the parameter). With `planes`
//!   (Alias' rule, found 2026-12-27) not the arc length but a plane cuts the master's edge, see `by_plane`.
//! - G1: the first derivative across keeps its length and turns into the master's direction across the edge
//!   (end mode Edge) or into the slave's own direction projected into the master's tangent plane (Skew).
//! - G2, G3: the derivatives keep their component along the slave's own tangent; the rest follows from the
//!   master.
//! Between the two ends the differences a Skew end makes run out linearly along the edge.

use crate::align::{align_surface, check_slave, solve_start_rows, start_derivative, AlignOptions, AlignResult};
use crate::basis::{clamped_end, clamped_start};
use crate::continuity::Level;
use crate::fit::{basis_row, solve};
use crate::iges_read::pole_side;
use crate::ops::surface_insert_knot;
use crate::surface::{Edge, NurbsSurface};
use crate::{Error, Vec3};

#[derive(Clone, Copy, Debug)]
pub struct AliasAlign {
    pub continuity: Level,
    /// Multiplier on the slave's tangent length (1: kept; Surfcore's own option).
    pub tangent_scale: f64,
    /// Position Influence: 0 the slave's own spacing along the edge, 1 the master's.
    pub influence: f64,
    /// Position Influence 0 by the plane across the slave's edge (Alias) instead of the fraction of arc length.
    pub planes: bool,
    /// With `planes`, what was found later on 2026-12-27 (alias_check/ALIGN_OPTIONS_2027.md, "Two curved edges"): ends that differ by less than
    /// about 8 degrees are not turned onto each other, see `by_plane`; a slave with one span goes along the master as a cubic law says that has
    /// the planes' parameters at 1/3 and 2/3, whatever its number of CVs, and with 4 CVs it meets the master at 0.33 and 0.67.
    pub cubic: bool,
    /// With `cubic`, a slave of degree 4 and up or of several spans (found the same day, alias_check/ALIGN_OPTIONS_2027.md, "More than four CVs"): its edge
    /// goes onto the master's in small steps, see `by_steps`. The value is the distance (0.0065 mm) above which there is a second round.
    pub steps: Option<f64>,
    /// Tangent Balance: the factors on the master's derivatives at the start along the whole edge.
    pub tangent_balance: bool,
    /// Partial: only the stretch of the master's edge beside the slave (cut by the planes at the slave's two
    /// corners that hold its tangent across the edge and its normal).
    pub partial: bool,
    /// Lock Position Row: the edge row stays where it is, the aligned rows move with it.
    pub lock_position: bool,
    /// Blending > Extra CV Rows and Blend factor: so many rows more move along, row i of n by
    /// (1 - i / (n + 1)) ^ factor of what the last aligned row moved.
    pub blend_rows: usize,
    pub blend_factor: f64,
    /// The slave's own direction at the start / end of its edge instead of the master's.
    pub skew: (bool, bool),
    /// Vector: the aligned rows move only along this direction (the edge row goes onto the edge).
    pub vector: Option<Vec3>,
    /// Explicit Control off: the slave gets the master's degree along the edge if its own is lower, and every span is
    /// halved until the edge follows the master's within this.
    pub refine_tol: Option<f64>,
}

impl Default for AliasAlign {
    fn default() -> Self {
        AliasAlign {
            continuity: Level::G0,
            tangent_scale: 1.0,
            influence: 0.0,
            planes: false,
            cubic: false,
            steps: None,
            tangent_balance: false,
            partial: false,
            lock_position: false,
            blend_rows: 0,
            blend_factor: 1.0,
            skew: (false, false),
            vector: None,
            refine_tol: None,
        }
    }
}

/// Arc length along a parameter range and back (five-point Gauss in cells).
struct ArcMap<F: Fn(f64) -> f64> {
    speed: F,
    us: Vec<f64>,
    acc: Vec<f64>,
}

const GAUSS: [(f64, f64); 5] = [
    (0.0, 0.568_888_888_888_888_9),
    (0.538_469_310_105_683_1, 0.478_628_670_499_366_5),
    (-0.538_469_310_105_683_1, 0.478_628_670_499_366_5),
    (0.906_179_845_938_664, 0.236_926_885_056_189_1),
    (-0.906_179_845_938_664, 0.236_926_885_056_189_1),
];

impl<F: Fn(f64) -> f64> ArcMap<F> {
    fn new(speed: F, knots: &[f64], a: f64, b: f64) -> Self {
        let mut ks: Vec<f64> = vec![a];
        ks.extend(knots.iter().copied().filter(|&k| k > a && k < b));
        ks.push(b);
        ks.dedup_by(|x, y| (*x - *y).abs() <= 1e-13 * (b - a).abs());
        let cells = 16usize;
        let mut us = vec![a];
        for w in ks.windows(2) {
            us.extend((1..=cells).map(|i| w[0] + (w[1] - w[0]) * i as f64 / cells as f64));
        }
        let mut map = ArcMap { speed, us, acc: vec![0.0] };
        for i in 1..map.us.len() {
            let d = map.piece(map.us[i - 1], map.us[i]);
            map.acc.push(map.acc[i - 1] + d);
        }
        map
    }

    fn piece(&self, a: f64, b: f64) -> f64 {
        let (c, h) = (0.5 * (a + b), 0.5 * (b - a));
        GAUSS.iter().map(|&(x, w)| w * (self.speed)(c + h * x)).sum::<f64>() * h
    }

    fn total(&self) -> f64 {
        *self.acc.last().unwrap()
    }

    fn length_at(&self, u: f64) -> f64 {
        let k = self.us.partition_point(|&x| x <= u).clamp(1, self.us.len() - 1);
        self.acc[k - 1] + self.piece(self.us[k - 1], u.min(self.us[self.us.len() - 1]))
    }

    fn at_length(&self, s: f64) -> f64 {
        if s <= 0.0 {
            return self.us[0];
        }
        if s >= self.total() {
            return self.us[self.us.len() - 1];
        }
        let k = self.acc.partition_point(|&x| x <= s).clamp(1, self.us.len() - 1);
        let (mut lo, mut hi) = (self.us[k - 1], self.us[k]);
        let want = s - self.acc[k - 1];
        let start = lo;
        let mut u = lo + (hi - lo) * want / (self.acc[k] - self.acc[k - 1]).max(1e-300);
        for _ in 0..60 {
            let f = self.piece(start, u) - want;
            if f > 0.0 {
                hi = u
            } else {
                lo = u
            }
            let v = (self.speed)(u);
            let next = if v > 0.0 { u - f / v } else { 0.5 * (lo + hi) };
            let next = if next >= lo && next <= hi { next } else { 0.5 * (lo + hi) };
            if (next - u).abs() <= 1e-15 * (1.0 + u.abs()) {
                return next;
            }
            u = next;
        }
        u
    }
}

/// Where the plane through `q` with the normal `n` cuts the edge v = `v` of `m` (the cut nearest `q`; none: the
/// end of the edge nearer to the plane).
fn cut_edge(m: &NurbsSurface, v: f64, q: Vec3, n: Vec3) -> f64 {
    let (a, b) = m.domain_u();
    let cells = 64 * (m.count_u - m.degree_u);
    let at = |i: usize| a + (b - a) * i as f64 / cells as f64;
    let f = |u: f64| (m.point(u, v) - q).dot(n);
    let fs: Vec<f64> = (0..=cells).map(|i| f(at(i))).collect();
    let mut best: Option<(f64, f64)> = None;
    for i in 0..cells {
        if fs[i] * fs[i + 1] > 0.0 || (fs[i] == 0.0 && fs[i + 1] == 0.0) {
            continue;
        }
        let (mut lo, mut hi, up) = (at(i), at(i + 1), fs[i + 1] > fs[i]);
        for _ in 0..60 {
            let mid = 0.5 * (lo + hi);
            if (f(mid) > 0.0) == up {
                hi = mid
            } else {
                lo = mid
            }
        }
        let u = 0.5 * (lo + hi);
        let d = m.point(u, v).distance(q);
        if best.map_or(true, |x| d < x.0) {
            best = Some((d, u));
        }
    }
    best.map_or(if fs[0].abs() <= fs[cells].abs() { a } else { b }, |x| x.1)
}

/// The turn (as three columns) that takes the direction `a` to `b` the shortest way.
fn shortest_turn(a: Vec3, b: Vec3) -> Option<impl Fn(Vec3) -> Vec3> {
    let (a, b) = (a.normalized(1e-300)?, b.normalized(1e-300)?);
    let (w, c) = (a.cross(b), a.dot(b));
    if 1.0 + c < 1e-9 {
        return None;
    }
    Some(move |x: Vec3| x + w.cross(x) + w.cross(w.cross(x)) * (1.0 / (1.0 + c)))
}

/// Where Alias lets the places `ts` of the slave's edge (v = `vs`) go on the master's edge v = `vm`, between its parameters `ra`
/// and `rb`: the slave is moved, turned and scaled evenly until the ends of its edge lie on the master's; then the plane through the place,
/// along the slave's direction across the edge and its normal there, cuts the master's edge. None where a plane misses the edge
/// or the cuts do not follow each other (a strongly bent slave: Alias' surface is folded there).
/// `cubic`: where the lines from end to end differ by less than about 8 degrees (cosine over 0.99) nothing is turned: the slave is scaled evenly
/// until the master's end is straight above its own, and what is left at that end runs out linearly in the parameter.
fn by_plane(m: &NurbsSurface, vm: f64, (ra, rb): (f64, f64), s: &NurbsSurface, vs: f64, ts: &[f64], cubic: bool) -> Option<Vec<f64>> {
    let (su0, su1) = s.domain_u();
    let (p0, p1, q0, q1) = (s.point(su0, vs), s.point(su1, vs), m.point(ra, vm), m.point(rb, vm));
    let scale = q0.distance(q1) / p0.distance(p1);
    if !(scale.is_finite() && scale > 0.0) {
        return None;
    }
    let turn = shortest_turn(p1 - p0, q1 - q0)?;
    let (own, new) = (p1 - p0, q1 - q0);
    let gentle = cubic && own.dot(new) > 0.99 * own.norm() * new.norm();
    let (even, rest) = {
        let k = if gentle { new.norm2() / own.dot(new) } else { scale };
        (k, new - own * k)
    };
    let l = ts.len() - 1;
    let mut out = Vec::with_capacity(l + 1);
    for (i, &t) in ts.iter().enumerate() {
        if i == 0 || i == l {
            out.push(if i == 0 { ra } else { rb });
            continue;
        }
        let d = s.derivatives(t, vs, 1);
        let (q, e, across) = if gentle {
            (q0 + (d[0][0] - p0) * even + rest * ((t - su0) / (su1 - su0)), d[1][0] * (even * (su1 - su0)) + rest, d[0][1])
        } else {
            (q0 + turn(d[0][0] - p0) * scale, turn(d[1][0]), turn(d[0][1]))
        };
        let across = across.normalized(1e-300).unwrap_or(Vec3::ZERO);
        let n = (e - across * e.dot(across)).normalized(1e-300)?;
        let u = cut_edge(m, vm, q, n);
        if (m.point(u, vm) - q).dot(n).abs() > 1e-6 * q0.distance(q1) {
            return None;
        }
        out.push(u);
    }
    let up = rb > ra;
    out.windows(2).all(|w| (w[1] > w[0]) == up && w[1] != w[0]).then_some(out)
}

/// The cubic law of `by_plane` along the slave's edge (0 to 1) as Bernstein coefficients. None: no law, or one that turns back.
fn cubic_law(m: &NurbsSurface, vm: f64, (ra, rb): (f64, f64), s: &NurbsSurface, vs: f64) -> Option<[f64; 4]> {
    let (a, b) = s.domain_u();
    let at = |f: f64| a + (b - a) * f;
    let u = by_plane(m, vm, (ra, rb), s, vs, &[a, at(1.0 / 3.0), at(2.0 / 3.0), b], true)?;
    let c = [u[0], (-5.0 * u[0] + 18.0 * u[1] - 9.0 * u[2] + 2.0 * u[3]) / 6.0, (2.0 * u[0] - 9.0 * u[1] + 18.0 * u[2] - 5.0 * u[3]) / 6.0, u[3]];
    let up = rb > ra;
    (0..200).all(|i| (cubic_at(&c, (i + 1) as f64 / 200.0) > cubic_at(&c, i as f64 / 200.0)) == up).then_some(c)
}

fn cubic_at(c: &[f64; 4], f: f64) -> f64 {
    let g = 1.0 - f;
    c[0] * g * g * g + c[1] * 3.0 * f * g * g + c[2] * 3.0 * f * f * g + c[3] * f * f * f
}

/// What Alias' small steps along the edge gave: the places on the slave's edge, their parameters on the master's edge and the edge's CVs.
struct Steps {
    ts: Vec<f64>,
    us: Vec<f64>,
    edge: Vec<Vec3>,
}

/// The slave's edge with more than four CVs (degree 3 and up). It is first moved by a cubic in the parameter that brings it onto the master's edge at 0, 1/3,
/// 2/3 and 1 (where `cubic_law` says). Then, 28 times: each inner CV moves by what the edge misses the master's edge by (to its closest point) at the CV's own
/// place, that is where its basis function is largest, on a grid of 1/100. If a place is still further than `tol` away, once more. (Slow for the wave
/// between neighbouring CVs: with degree 5 a third of it is left, which is what Alias' result shows.)
fn by_steps(m: &NurbsSurface, vm: f64, ends: (f64, f64), s: &NurbsSurface, vs: f64, tol: f64) -> Option<Steps> {
    let (p, n, ks) = (s.degree_u, s.count_u, &s.knots_u);
    if p < 3 || n < 5 || s.weights.is_some() {
        return None;
    }
    let law = cubic_law(m, vm, ends, s, vs)?;
    let (a, b) = s.domain_u();
    let at = |f: f64| a + (b - a) * f;
    // the cubic: its values at 0, 1/3, 2/3, 1, then its powers of the parameter (0 to 1)
    let v: Vec<Vec3> = [0.0, 1.0 / 3.0, 2.0 / 3.0, 1.0].iter().map(|&f| m.point(cubic_at(&law, f), vm) - s.point(at(f), vs)).collect();
    let c1 = v[0] * -5.5 + v[1] * 9.0 - v[2] * 4.5 + v[3];
    let c2 = v[0] * 9.0 - v[1] * 22.5 + v[2] * 18.0 - v[3] * 4.5;
    let c3 = v[0] * -4.5 + v[1] * 13.5 - v[2] * 13.5 + v[3] * 4.5;
    let q = p as f64;
    let mut edge: Vec<Vec3> = (0..n)
        .map(|i| {
            // (its polar form at the CV's knots: exact in the slave's degree and spans)
            let mut e = [1.0, 0.0, 0.0, 0.0];
            for k in &ks[i + 1..=i + p] {
                let x = (k - a) / (b - a);
                for j in (1..4).rev() {
                    e[j] += e[j - 1] * x;
                }
            }
            s.cp(i, 0) + v[0] + c1 * (e[1] / q) + c2 * (e[2] * 2.0 / (q * (q - 1.0))) + c3 * (e[3] * 6.0 / (q * (q - 1.0) * (q - 2.0)))
        })
        .collect();
    let grid: Vec<Vec<f64>> = (0..=100).map(|j| basis_row(ks, p, n, at(f64::from(j) / 100.0), 0)).collect();
    let peak: Vec<usize> = (0..n).map(|i| (0..=100).fold(0, |best, j| if grid[j][i] > grid[best][i] + 1e-12 { j } else { best })).collect();
    let mut us: Vec<f64> = peak.iter().map(|&j| cubic_at(&law, j as f64 / 100.0)).collect();
    (us[0], us[n - 1]) = ends;
    (edge[0], edge[n - 1]) = (m.point(ends.0, vm), m.point(ends.1, vm));
    let lim = (ends.0.min(ends.1), ends.0.max(ends.1));
    let misses = |edge: &[Vec3], us: &mut [f64]| -> Vec<Vec3> {
        (0..n)
            .map(|i| {
                if i == 0 || i + 1 == n {
                    return Vec3::ZERO;
                }
                let x = edge.iter().zip(&grid[peak[i]]).fold(Vec3::ZERO, |r, (c, w)| r + *c * *w);
                for _ in 0..20 {
                    let d = m.derivatives(us[i], vm, 2);
                    let r = d[0][0] - x;
                    let (f, g) = (r.dot(d[1][0]), d[1][0].norm2() + r.dot(d[2][0]));
                    let g = if g > 1e-3 * d[1][0].norm2() { g } else { d[1][0].norm2() };
                    let next = if g > 0.0 { (us[i] - f / g).clamp(lim.0, lim.1) } else { us[i] };
                    let done = (next - us[i]).abs() <= 1e-13 * (lim.1 - lim.0);
                    us[i] = next;
                    if done {
                        break;
                    }
                }
                m.point(us[i], vm) - x
            })
            .collect()
    };
    for round in 0..2 {
        if round > 0 && misses(&edge, &mut us).iter().all(|d| d.norm() <= tol) {
            break;
        }
        for _ in 0..28 {
            let by = misses(&edge, &mut us);
            for (c, d) in edge.iter_mut().zip(by) {
                *c = *c + d;
            }
        }
    }
    misses(&edge, &mut us);
    let up = ends.1 > ends.0;
    us.windows(2).all(|w| (w[1] > w[0]) == up && w[1] != w[0]).then(|| Steps { ts: peak.iter().map(|&j| at(j as f64 / 100.0)).collect(), us, edge })
}

/// A slave with one span (`cubic`): the places along its edge (0 to 1) and where they go on the master's edge. None: no cubic law, or one that
/// turns back.
fn by_cubic(m: &NurbsSurface, vm: f64, (ra, rb): (f64, f64), s: &NurbsSurface, vs: f64, n: usize) -> Option<(Vec<f64>, Vec<f64>)> {
    let (a, b) = s.domain_u();
    let c = cubic_law(m, vm, (ra, rb), s, vs)?;
    let fs: Vec<f64> = if n == 4 { vec![0.0, 0.33, 0.67, 1.0] } else { (0..n).map(|i| i as f64 / (n - 1) as f64).collect() };
    let us = fs.iter().enumerate().map(|(i, &f)| if i == 0 { ra } else if i + 1 == n { rb } else { cubic_at(&c, f) }).collect();
    Some((fs.into_iter().map(|f| a + (b - a) * f).collect(), us))
}

/// The parameter of the point of the edge v = `v` of `m` closest to `q`.
fn closest_on_edge(m: &NurbsSurface, v: f64, q: Vec3) -> f64 {
    let (a, b) = m.domain_u();
    let n = 64 * (m.count_u - m.degree_u);
    let at = |i: usize| a + (b - a) * i as f64 / n as f64;
    let mut best = (f64::MAX, a);
    for i in 0..=n {
        let d = m.point(at(i), v).distance(q);
        if d < best.0 {
            best = (d, at(i));
        }
    }
    let mut u = best.1;
    for _ in 0..30 {
        let d = m.derivatives(u, v, 2);
        let r = d[0][0] - q;
        let (f, g) = (r.dot(d[1][0]), d[1][0].norm2() + r.dot(d[2][0]));
        let step = if g > 0.0 { f / g } else { 0.0 };
        let next = (u - step).clamp(a, b);
        if (next - u).abs() <= 1e-15 * (b - a) {
            break;
        }
        u = next;
    }
    u
}

/// x, y with r = x a + y b in the plane of a and b (least squares).
fn in_plane(a: Vec3, b: Vec3, r: Vec3) -> (f64, f64) {
    let (g11, g12, g22) = (a.norm2(), a.dot(b), b.norm2());
    let det = g11 * g22 - g12 * g12;
    if det.abs() < 1e-300 {
        return (if g11 > 0.0 { r.dot(a) / g11 } else { 0.0 }, 0.0);
    }
    let (p, q) = (r.dot(a), r.dot(b));
    ((g22 * p - g12 * q) / det, (g11 * q - g12 * p) / det)
}

/// The master and the slave's own derivatives at one place of the edge.
struct Place {
    /// Where along the used stretch of the master's edge (0 start, 1 end).
    w: f64,
    /// d[a][b]: a times along the edge, b times across it (out of the master).
    d: Vec<Vec<Vec3>>,
    n: Vec3,
    /// The slave's CVs across, at this place.
    col: Vec<Vec3>,
    /// The slave's own derivatives across.
    own: Vec<Vec3>,
    /// The slave is closed to a point here too: its CVs only go along with the edge.
    still: bool,
}

impl Place {
    /// Second derivative across for the coefficients `c` (across, along), without those of the second order.
    fn n2(&self, c: (f64, f64)) -> Vec3 {
        self.d[0][2] * (c.0 * c.0) + self.d[1][1] * (2.0 * c.0 * c.1) + self.d[2][0] * (c.1 * c.1)
    }
    /// The third, for first order `c` and second order `e`.
    fn n3(&self, c: (f64, f64), e: (f64, f64)) -> Vec3 {
        let d = &self.d;
        d[0][3] * c.0.powi(3)
            + d[1][2] * (3.0 * c.1 * c.0 * c.0)
            + d[2][1] * (3.0 * c.1 * c.1 * c.0)
            + d[3][0] * c.1.powi(3)
            + (d[0][2] * (c.0 * e.0) + d[1][1] * (c.1 * e.0 + e.1 * c.0) + d[2][0] * (c.1 * e.1)) * 3.0
    }
    fn tangent(&self, c: (f64, f64)) -> Vec3 {
        self.d[0][1] * c.0 + self.d[1][0] * c.1
    }
    fn flat(&self, v: Vec3) -> Vec3 {
        v - self.n * v.dot(self.n)
    }
}

/// The master's derivatives (as [`Place::d`]) in a corner where its edge ends on a side closed to a point (a dome's tip). The derivative across
/// the edge is only rounding there: in its place the direction it has just beside the tip (the mixed derivative), with the normal curvature that
/// the master has there along it (none at a sharp tip, where it grows without bound: the second value).
fn at_tip(m: &NurbsSurface, u: f64, vm: f64, start: bool) -> (Vec<Vec<Vec3>>, bool) {
    let (a, b) = m.domain_u();
    let (mut d, inward) = (m.derivatives(u, vm, 3), if start { 1.0 } else { -1.0 });
    let n = m.point_normal(u, vm).1;
    let step = |x: f64| u + inward * x * (b - a);
    let mut t = d[1][1] * (inward * (b - a));
    if t.norm() <= 1e-6 * d[1][0].norm() * (b - a) {
        t = m.derivatives(step(1e-3), vm, 1)[0][1] * 1e3;
    }
    let t = t - n * t.dot(n);
    let bend = |x: f64| {
        let f = m.frame(step(x), vm);
        f.normal * f.normal_curvature(t)
    };
    let (near, by) = (bend(1e-4), bend(1e-3));
    let sharp = near.norm() > 3.0 * by.norm() && near.norm() * t.norm() > 1e-3;
    d[0][1] = t;
    d[0][2] = if sharp { Vec3::ZERO } else { n * (near.dot(n) * t.norm2()) };
    for (i, j) in [(0, 3), (1, 2), (2, 1)] {
        d[i][j] = Vec3::ZERO;
    }
    // (how the normal turns along the edge: the second fundamental form's mixed part, in the length of `t`)
    d[1][1] = if sharp { Vec3::ZERO } else { n * (m.derivatives(step(1e-4), vm, 1)[1][1].dot(m.frame(step(1e-4), vm).normal) * inward * (b - a)) };
    (d, sharp)
}

/// A difference at the two ends spread over the edge.
fn lerp(e: &[(f64, f64); 2], w: f64) -> (f64, f64) {
    (e[0].0 * (1.0 - w) + e[1].0 * w, e[0].1 * (1.0 - w) + e[1].1 * w)
}

/// The coefficients (across, along) of the first to third derivative on the master's tangents.
///
/// `tip`: the master's edge ends in a side closed to a point. Its lines across the edge run round that point in ever smaller circles, and what they
/// bend within the surface would throw the rows out there: with G2 and G3 the rows go straight on over the master instead.
fn coefficients(places: &[Place], k: usize, o: &AliasAlign, tip: bool) -> Result<Vec<[(f64, f64); 3]>, Error> {
    let np = places.len();
    let mut out = vec![[(0.0, 0.0); 3]; np];
    if k == 0 {
        return Ok(out);
    }
    if places.iter().any(|p| p.d[0][1].norm() < 1e-150) {
        return Err(Error::Invalid("master has no tangent at the joint".into()));
    }
    let skews = [o.skew.0, o.skew.1];
    let any = o.skew.0 || o.skew.1;
    let ends = [0usize, np - 1];
    let len = |p: &Place| p.own[1].norm() * o.tangent_scale;
    let own_dir = |p: &Place| p.own[1].normalized(1e-300);

    // first derivative
    let balance = len(&places[0]) / places[0].d[0][1].norm();
    let mean = places.iter().map(len).sum::<f64>() / places.iter().map(|p| p.d[0][1].norm()).sum::<f64>();
    let base: Vec<f64> = places
        .iter()
        .map(|p| {
            let b = if o.tangent_balance { balance } else { len(p) / p.d[0][1].norm() };
            if b > 0.0 {
                b
            } else if mean > 0.0 {
                mean
            } else {
                1.0
            }
        })
        .collect();
    let mut diff = [(0.0, 0.0); 2];
    for e in 0..2 {
        let p = &places[ends[e]];
        if !skews[e] {
            continue;
        }
        let flat = p.flat(p.own[1]);
        if flat.norm() > 1e-9 * p.own[1].norm() && flat.norm() > 1e-150 {
            let l = base[ends[e]] * p.d[0][1].norm();
            let c = in_plane(p.d[0][1], p.d[1][0], flat * (l / flat.norm()));
            if c.0 > 1e-9 * base[ends[e]] {
                // (not back into the master)
                diff[e] = (c.0 - base[ends[e]], c.1);
            }
        }
    }
    if tip {
        // (the master's derivative across runs out to nothing at the tip: the difference is spread as a length)
        for (i, p) in places.iter().enumerate() {
            let part = |e: usize| diff[e].0 * places[ends[e]].d[0][1].norm() / p.d[0][1].norm();
            let x = lerp(&[(part(0), diff[0].1), (part(1), diff[1].1)], p.w);
            out[i][0] = (base[i] + x.0, x.1);
        }
    }
    for (i, p) in places.iter().enumerate().filter(|_| !tip) {
        let x = lerp(&diff, p.w);
        out[i][0] = (base[i] + x.0, x.1);
    }
    if k < 2 {
        return Ok(out);
    }

    // higher derivatives: the component along the tangent as the slave's own along its own tangent
    let along = |p: &Place, c: (f64, f64), rest: Vec3, side: f64, order: usize| -> f64 {
        let dir = p.tangent(c).normalized(1e-300).unwrap_or(Vec3::ZERO);
        let own = own_dir(p).map_or(0.0, |t| p.own[order].dot(t));
        (own - (rest + p.d[1][0] * side).dot(dir)) / p.d[0][1].dot(dir)
    };
    if tip {
        let beside = |p: &Place, r: Vec3| -in_plane(p.d[0][1], p.d[1][0], p.flat(r)).1;
        for (i, p) in places.iter().enumerate() {
            let rest = p.n2(out[i][0]);
            let side = beside(p, rest);
            out[i][1] = (along(p, out[i][0], rest, side, 2), side);
            if k == 3 {
                let rest = p.n3(out[i][0], out[i][1]);
                let side = beside(p, rest);
                out[i][2] = (along(p, out[i][0], rest, side, 3), side);
            }
        }
        return Ok(out);
    }
    let own2: Vec<f64> = places
        .iter()
        .enumerate()
        .map(|(i, p)| if any { in_plane(p.d[0][1], p.d[1][0], p.flat(p.own[2]) - p.flat(p.n2(out[i][0]))).1 } else { 0.0 })
        .collect();
    let mut gone = [(0.0, 0.0); 2];
    for e in 0..2 {
        if !skews[e] {
            gone[e].1 = own2[ends[e]];
        }
    }
    let even = |b: Vec<f64>| if o.tangent_balance { vec![b[0]; b.len()] } else { b };
    let base2: Vec<f64> = places.iter().zip(&base).map(|(p, &b)| along(p, (b, 0.0), p.n2((b, 0.0)), 0.0, 2)).collect();
    let base2 = even(base2);
    let mut diff2 = [(0.0, 0.0); 2];
    for e in 0..2 {
        let i = ends[e];
        if skews[e] {
            let p = &places[i];
            diff2[e].0 = along(p, out[i][0], p.n2(out[i][0]), own2[i], 2) - base2[i];
        }
    }
    for (i, p) in places.iter().enumerate() {
        out[i][1] = (base2[i] + lerp(&diff2, p.w).0, if any { own2[i] - lerp(&gone, p.w).1 } else { 0.0 });
    }
    if k < 3 {
        return Ok(out);
    }

    // third derivative: the same along the tangent, nothing beside it
    let base3: Vec<f64> = (0..np)
        .map(|i| {
            let b = (base[i], 0.0);
            along(&places[i], b, places[i].n3(b, (base2[i], 0.0)), 0.0, 3)
        })
        .collect();
    let base3 = even(base3);
    let mut diff3 = [(0.0, 0.0); 2];
    for e in 0..2 {
        let i = ends[e];
        if skews[e] {
            let p = &places[i];
            let rest = p.flat(p.n3(out[i][0], out[i][1]));
            let dir = p.tangent(out[i][0]).normalized(1e-300).unwrap_or(Vec3::ZERO);
            let own = own_dir(p).map_or(0.0, |d| p.own[3].dot(d));
            let c = in_plane(p.d[0][1], p.d[1][0], dir * own - rest);
            diff3[e] = (c.0 - base3[i], c.1);
        }
    }
    for (i, p) in places.iter().enumerate() {
        let x = lerp(&diff3, p.w);
        out[i][2] = (base3[i] + x.0, x.1);
    }
    Ok(out)
}

/// Where along the slave's edge the rows are worked out: the Greville parameters with one span; with more, four to
/// a span, and at each end two close ones for the tangent (see `fit_places`).
fn places_along(knots: &[f64], p: usize, n: usize) -> Vec<f64> {
    let (a, b) = (knots[p], knots[n]);
    if n == p + 1 {
        return (0..n).map(|i| (knots[i + 1..=i + p].iter().sum::<f64>() / p as f64).clamp(a, b)).collect();
    }
    let mut ks = knots[p..=n].to_vec();
    ks.dedup_by(|x, y| (*x - *y).abs() <= 1e-12 * (b - a));
    let mut ts: Vec<f64> = ks.windows(2).flat_map(|w| (0..4 * p).map(move |i| w[0] + (w[1] - w[0]) * i as f64 / (4 * p) as f64)).collect();
    ts.push(b);
    let (h0, h1) = (NEAR * (ks[1] - ks[0]), NEAR * (ks[ks.len() - 1] - ks[ks.len() - 2]));
    ts.splice(1..1, [h0, 2.0 * h0, 3.0 * h0].map(|h| a + h));
    let last = ts.len() - 1;
    ts.splice(last..last, [3.0 * h1, 2.0 * h1, h1].map(|h| b - h));
    ts
}

/// Distance of the places for the end tangents, as part of the end span.
const NEAR: f64 = 1e-3;

/// The CVs along the edge (degree `p`, `n` CVs) for the values at the places.
fn fit_places(knots: &[f64], p: usize, n: usize, ts: &[f64], rows: &[Vec<f64>], vals: Vec<Vec3>) -> Result<Vec<Vec3>, Error> {
    if n == vals.len() {
        return solve(rows.iter().cloned().zip(vals).collect(), n);
    }
    let l = vals.len() - 1;
    // the end tangents from four values each
    let slope = |v: [Vec3; 4], h: f64| (v[0] * -11.0 + v[1] * 18.0 - v[2] * 9.0 + v[3] * 2.0) / (6.0 * h);
    let d0 = slope([vals[0], vals[1], vals[2], vals[3]], ts[1] - ts[0]);
    let d1 = slope([vals[l], vals[l - 1], vals[l - 2], vals[l - 3]], ts[l] - ts[l - 1]);
    let mut cv = vec![Vec3::ZERO; n];
    let fixed = |i: usize| i == 0 || i == 1 || i + 2 >= n;
    cv[0] = vals[0];
    cv[n - 1] = vals[l];
    if n == 3 {
        // (not with more than one span of a degree above 1)
        cv[1] = (vals[0] + vals[l]) * 0.5;
    } else {
        cv[1] = vals[0] + d0 * ((knots[p + 1] - knots[1]) / p as f64);
        cv[n - 2] = vals[l] + d1 * ((knots[n + p - 1] - knots[n - 1]) / p as f64);
    }
    let free: Vec<usize> = (0..n).filter(|&i| !fixed(i)).collect();
    if p == 1 {
        // a polyline: its corners
        for i in 1..n - 1 {
            let k = ts.iter().position(|t| (t - knots[i + 1]).abs() < 1e-9).unwrap_or(0);
            cv[i] = vals[k];
        }
        return Ok(cv);
    }
    if free.is_empty() {
        return Ok(cv);
    }
    let m = free.len();
    let mut normal: Vec<(Vec<f64>, Vec3)> = vec![(vec![0.0; m], Vec3::ZERO); m];
    for (row, v) in rows.iter().zip(&vals) {
        let rest = (0..n).filter(|&i| fixed(i)).fold(*v, |r, i| r - cv[i] * row[i]);
        for a in 0..m {
            for b in 0..m {
                normal[a].0[b] += row[free[a]] * row[free[b]];
            }
            normal[a].1 = normal[a].1 + rest * row[free[a]];
        }
    }
    for (i, v) in free.iter().zip(solve(normal, m)?) {
        cv[*i] = v;
    }
    Ok(cv)
}

/// One place's CVs across when the rows may move only along `v`, and what each aligned row moved by.
fn along_vector(p: &Place, s: &NurbsSurface, k: usize, v: Vec3) -> Result<(Vec<Vec3>, Vec<Vec3>), Error> {
    let (q, knots) = (s.degree_v, &s.knots_v);
    let mut col = p.col.clone();
    col[0] = p.d[0][0];
    let mut moved = vec![col[0] - p.col[0]];
    let (mut c, mut e) = ((0.0, 0.0), (0.0, 0.0));
    for j in 1..=k {
        let want = match j {
            1 => 0.0,
            2 => p.n2(c).dot(p.n),
            _ => p.n3(c, e).dot(p.n),
        };
        let at = start_derivative(&col, knots, q, j)?.dot(p.n);
        let mut one = vec![Vec3::ZERO; col.len()];
        one[j] = v;
        let step = start_derivative(&one, knots, q, j)?;
        if step.dot(p.n).abs() < 1e-6 * step.norm() {
            return Err(Error::Invalid("the vector lies in the master's tangent plane".into()));
        }
        let by = v * ((want - at) / step.dot(p.n));
        col[j] = col[j] + by;
        moved.push(by);
        let now = start_derivative(&col, knots, q, j)?;
        if j == 1 {
            c = in_plane(p.d[0][1], p.d[1][0], now);
        } else if j == 2 {
            e = in_plane(p.d[0][1], p.d[1][0], now - p.n2(c));
        }
    }
    Ok((col, moved))
}

/// Align `slave_edge` of `slave` to `master_edge` of `master` (see the module text).
pub fn align_surface_alias(
    master: &NurbsSurface,
    master_edge: Edge,
    slave: &NurbsSurface,
    slave_edge: Edge,
    o: &AliasAlign,
) -> Result<AlignResult<NurbsSurface>, Error> {
    let k = o.continuity.order().ok_or_else(|| Error::Invalid("choose G0, G1, G2 or G3".into()))?;
    if !(o.tangent_scale > 0.0) {
        return Err(Error::Invalid("tangent scale must be positive".into()));
    }
    let vector = match o.vector {
        Some(v) => Some(v.normalized(1e-300).ok_or_else(|| Error::Invalid("the vector is zero".into()))?),
        None => None,
    };
    let mut m = master.with_edge_at_v1(master_edge);
    let mut s = slave.with_edge_at_v0(slave_edge);
    if !clamped_start(&s.knots_u, s.degree_u) || !clamped_end(&s.knots_u, s.degree_u) {
        // closed along the edge: the master's parameters, as before
        let opts = AlignOptions { continuity: o.continuity, tangent_scale: o.tangent_scale, ..Default::default() };
        return align_surface(master, master_edge, slave, slave_edge, &opts);
    }
    let far = check_slave(s.degree_v, s.count_v, &s.knots_v, s.is_rational(), k)?;
    s.weights = None;
    let vm = m.domain_v().1;
    let vs = s.domain_v().0;
    let (su0, su1) = s.domain_u();
    let (p0, p1) = (s.point(su0, vs), s.point(su1, vs));
    {
        let (a, b) = m.domain_u();
        let (q0, q1) = (m.point(a, vm), m.point(b, vm));
        if q0.distance(p1) + q1.distance(p0) < q0.distance(p0) + q1.distance(p1) {
            m = m.reversed_u();
        }
    }
    let m = m;
    let (mu0, mu1) = m.domain_u();
    let tips = (pole_side(&m, true, true), pole_side(&m, true, false));
    if k > 0 && pole_side(&m, false, false) {
        return Err(Error::Invalid("the master has no normal at the joint".into()));     // (its edge is a point)
    }
    let map = ArcMap::new(|u| m.derivatives(u, vm, 1)[1][0].norm(), &m.knots_u, mu0, mu1);
    let (ra, rb) = if o.partial {
        // the plane at the slave's corner that holds its tangent across the edge and its normal
        let cut = |u: f64, q: Vec3| -> f64 {
            let d = s.derivatives(u, vs, 1);
            let (e, t) = (d[1][0], d[0][1].normalized(1e-300).unwrap_or(Vec3::ZERO));
            cut_edge(&m, vm, q, e - t * e.dot(t))
        };
        let (a, b) = (cut(su0, p0), cut(su1, p1));
        if (b - a).abs() < 1e-9 * (mu1 - mu0) {
            return Err(Error::Invalid("Partial: the slave's edge does not run along the master's edge".into()));
        }
        (a, b)
    } else {
        (mu0, mu1)
    };
    let (la, lb) = (map.length_at(ra), map.length_at(rb));

    if o.refine_tol.is_some() && s.degree_u < m.degree_u {
        s = crate::degree::surface_with_degree(&s, true, m.degree_u)?.0;
        s.weights = None;
    }
    let mut round = 0;
    loop {
        let (pu, nu, nv) = (s.degree_u, s.count_u, s.count_v);
        let steps = match o.steps {
            Some(tol) if o.planes && o.cubic && o.influence == 0.0 && o.refine_tol.is_none() && (k < 2 || !(tips.0 || tips.1)) => by_steps(&m, vm, (ra, rb), &s, vs, tol),
            _ => None,
        };
        let law = match &steps {
            Some(x) => Some((x.ts.clone(), x.us.clone())),
            None if o.planes && o.cubic && nu == pu + 1 && nu > 3 => by_cubic(&m, vm, (ra, rb), &s, vs, nu),
            None => None,
        };
        let (ts, cuts) = law.map_or_else(|| (places_along(&s.knots_u, pu, nu), None), |x| (x.0, Some(x.1)));
        let rows: Vec<Vec<f64>> = ts.iter().map(|&t| basis_row(&s.knots_u, pu, nu, t, 0)).collect();
        let mut places = Vec::with_capacity(ts.len());
        let mut tipped = [false; 2];
        {
            let own = ArcMap::new(|u| s.derivatives(u, vs, 1)[1][0].norm(), &s.knots_u, su0, su1);
            let cuts = if o.planes { cuts.or_else(|| by_plane(&m, vm, (ra, rb), &s, vs, &ts, o.cubic)) } else { None };
            for (i, (&t, row)) in ts.iter().zip(&rows).enumerate() {
                // where on the master's edge the slave's parameter goes
                let f = (t - su0) / (su1 - su0);
                let g = if own.total() > 0.0 { own.length_at(t) / own.total() } else { f };
                let u = cuts.as_ref().map_or_else(|| map.at_length(la + (lb - la) * g), |c| c[i]);
                let u = u * (1.0 - o.influence) + (ra + (rb - ra) * f) * o.influence;
                let near = 1e-9 * (mu1 - mu0);
                let tip = tips.0 && u - mu0 <= near || tips.1 && mu1 - u <= near;
                tipped[0] |= tip && t <= su0;
                tipped[1] |= tip && t >= su1;
                let (d, sharp) = if tip && k > 0 { at_tip(&m, u, vm, u - mu0 <= near) } else { (m.derivatives(u, vm, 3), false) };
                let n = d[0][1].cross(d[1][0]).normalized(1e-300).unwrap_or(Vec3::ZERO);
                if k > 0 && n.norm() == 0.0 {
                    return Err(Error::Invalid("the master has no normal at the joint".into()));
                }
                let col: Vec<Vec3> =
                    (0..nv).map(|j| (0..nu).fold(Vec3::ZERO, |a, i| a + s.cp(i, j) * row[i])).collect();
                let own = (0..=k).map(|r| start_derivative(&col, &s.knots_v, s.degree_v, r)).collect::<Result<Vec<_>, _>>()?;
                let reach = col.iter().map(|c| c.distance(col[0])).fold(0.0, f64::max);
                let still = reach <= 1e-9 * p0.distance(p1);
                if sharp && !still && k > 1 {
                    return Err(Error::Invalid("the master's edge ends in a sharp point, where its curvature has no limit: G1 at most".into()));
                }
                places.push(Place { w: ((u - ra) / (rb - ra)).clamp(0.0, 1.0), d, n, col, own, still });
            }
        }
        // the rows at the places, then the CVs through them
        let mut values: Vec<Vec<Vec3>> = Vec::with_capacity(ts.len());
        let mut moves: Vec<Vec<Vec3>> = Vec::new();
        let cs = if vector.is_none() { coefficients(&places, k, o, tipped[0] || tipped[1])? } else { Vec::new() };
        for (i, p) in places.iter().enumerate() {
            if p.still {
                let by = p.d[0][0] - p.col[0];
                values.push(p.col.iter().map(|&c| c + by).collect());
                moves.push(vec![by; k + 1]);
                continue;
            }
            if let Some(v) = vector {
                let (col, moved) = along_vector(p, &s, k, v)?;
                values.push(col);
                moves.push(moved);
                continue;
            }
            let c = cs[i];
            let mut targets = vec![p.d[0][0]];
            if k >= 1 {
                targets.push(p.tangent(c[0]));
            }
            if k >= 2 {
                targets.push(p.n2(c[0]) + p.tangent(c[1]));
            }
            if k >= 3 {
                targets.push(p.n3(c[0], c[1]) + p.tangent(c[2]));
            }
            let mut col = p.col.clone();
            solve_start_rows(&mut col, &s.knots_v, s.degree_v, &targets)?;
            values.push(col);
        }
        if vector.is_none() && nu > pu + 1 && values.len() > 3 {
            // at a tip the higher derivatives are taken from the three places beside it, h, 2 h and 3 h away
            let l = values.len() - 1;
            for (at, by) in [(0, [1, 2, 3]), (l, [l - 1, l - 2, l - 3])] {
                if tipped[usize::from(at > 0)] && !places[at].still {
                    if k == 3 && values[by[0]][3].distance(values[by[2]][3]) > 0.1 * p0.distance(p1) {
                        // (its curvature differs by direction there: the change of it beside the tip grows without bound)
                        return Err(Error::Invalid("the master's edge ends in a point where its curvature is not the same all round: G2 at most".into()));
                    }
                    for j in 2..=k {
                        values[at][j] = (values[by[0]][j] - values[by[1]][j]) * 3.0 + values[by[2]][j];
                    }
                }
            }
        }
        let through = |vals: Vec<Vec3>| fit_places(&s.knots_u, pu, nu, &ts, &rows, vals);
        let mut out = s.clone();
        for j in 0..=k {
            let by_vector = vector.is_some() && j > 0;
            let cv = through(if by_vector { &moves } else { &values }.iter().map(|x| x[j]).collect())?;
            for i in 0..nu {
                let idx = s.idx(i, j);
                out.points[idx] = if by_vector { s.points[idx] + cv[i] } else { cv[i] };
            }
        }
        if let Some(x) = &steps {
            // the edge as the steps left it; the other aligned rows go with it
            for i in 0..nu {
                let by = x.edge[i] - out.cp(i, 0);
                for j in 0..if vector.is_some() { 1 } else { k + 1 } {
                    let idx = s.idx(i, j);
                    out.points[idx] = out.points[idx] + by;
                }
            }
        }
        if let Some(tol) = o.refine_tol {
            let n = 10 * (nu - pu);
            let (mut gap, mut angle): (f64, f64) = (0.0, 0.0);
            for i in 0..n {
                let d = out.derivatives(su0 + (su1 - su0) * (i as f64 + 0.5) / n as f64, vs, 1);
                let e = m.derivatives(closest_on_edge(&m, vm, d[0][0]), vm, 1);
                gap = gap.max(e[0][0].distance(d[0][0]));
                let (x, y) = (d[1][0].cross(d[0][1]), e[1][0].cross(e[0][1]));
                angle = angle.max(x.cross(y).norm().atan2(x.dot(y).abs()));
            }
            // (with Vector and Lock Position Row the normals are not asked for)
            let turned = k > 0 && vector.is_none() && !o.lock_position && angle > 0.05f64.to_radians();
            if (gap > tol || turned) && round < 6 && nu - pu < 64 {
                let mut ks = s.knots_u.clone();
                ks.dedup_by(|x, y| (*x - *y).abs() < 1e-12);
                // (the insertion works on lines normalised to 0..1: the knots are put back on the slave's own domain)
                let (a0, b0) = (ks[0], ks[ks.len() - 1]);
                for w in ks.windows(2) {
                    s = surface_insert_knot(&s, true, (0.5 * (w[0] + w[1]) - a0) / (b0 - a0))?;
                }
                for x in s.knots_u.iter_mut() {
                    *x = a0 + *x * (b0 - a0);
                }
                s.weights = None;
                round += 1;
                continue;
            }
        }
        for i in 0..nu {
            if o.lock_position {
                let by = out.cp(i, 0) - s.cp(i, 0);
                for j in 0..=k {
                    let idx = s.idx(i, j);
                    out.points[idx] = out.points[idx] - by;
                }
            }
            let last = out.cp(i, k) - s.cp(i, k);
            for x in 1..=o.blend_rows.min(nv - 1 - k) {
                let w = (1.0 - x as f64 / (o.blend_rows + 1) as f64).powf(o.blend_factor);
                let idx = s.idx(i, k + x);
                out.points[idx] = s.points[idx] + last * w;
            }
        }
        let betas = cs.first().map_or([0.0; 3], |c| [c[0].0, c[1].0, c[2].0]);
        return Ok(AlignResult { result: out.undo_edge_at_v0(slave_edge), betas, far_end_affected: far });
    }
}
