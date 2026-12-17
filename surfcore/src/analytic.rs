// SPDX-License-Identifier: Apache-2.0
//! Analytic surfaces of B-rep faces (IGES 190 - 198, STEP plane / cylinder / cone / sphere / torus) as exact
//! NURBS patches bounded by the face's edges: angles and heights from the edge points, a small margin, rational
//! quadratic arcs (pieces of at most 90 degrees). Parameters: u along the angle about the axis (plane: x), v along
//! the axis / the latitude / the tube angle (plane: y); the normal S_u x S_v points away from the axis (plane: z).

use crate::surface::NurbsSurface;
use crate::vec3::Vec3;
use crate::Error;
use std::f64::consts::{FRAC_PI_2, PI, TAU};

/// An analytic surface in its frame: origin o, unit axes x, y, z (right-handed, z the axis / plane normal).
#[derive(Clone, Copy, Debug)]
pub enum Analytic {
    Plane { o: Vec3, x: Vec3, y: Vec3, z: Vec3 },
    /// radius r at height 0 along z, semi-angle `semi` (radians; 0: a cylinder)
    Cone { o: Vec3, x: Vec3, y: Vec3, z: Vec3, r: f64, semi: f64 },
    Sphere { o: Vec3, x: Vec3, y: Vec3, z: Vec3, r: f64 },
    Torus { o: Vec3, x: Vec3, y: Vec3, z: Vec3, major: f64, minor: f64 },
}

/// A right-handed frame from an axis and an optional reference direction (made square to the axis).
pub fn frame(axis: Vec3, refdir: Option<Vec3>) -> Option<(Vec3, Vec3, Vec3)> {
    let z = axis.normalized(1e-300)?;
    let seed = refdir
        .and_then(|r| (r - z * r.dot(z)).normalized(1e-9))
        .unwrap_or_else(|| if z.x.abs() < 0.9 { Vec3::new(1.0, 0.0, 0.0) } else { Vec3::new(0.0, 1.0, 0.0) });
    let x = (seed - z * seed.dot(z)).normalized(1e-300)?;
    Some((x, z.cross(x), z))
}

/// Unit-circle rational quadratic arc from theta0 to theta1 on 0..1: (knots, Cartesian CVs (cos, sin), weights).
pub fn rational_arc(theta0: f64, theta1: f64) -> (Vec<f64>, Vec<(f64, f64)>, Vec<f64>) {
    // callers pass at most a full turn (bad input clamped, not looped over)
    let sweep = if (theta1 - theta0).is_finite() { (theta1 - theta0).clamp(-TAU, TAU) } else { FRAC_PI_2 };
    let pieces = ((sweep.abs() / FRAC_PI_2 - 1e-9).ceil() as usize).clamp(1, 4);
    let d = sweep / pieces as f64;
    let wm = (d / 2.0).cos();
    let mut pts = Vec::new();
    let mut w = Vec::new();
    let mut knots = vec![0.0; 3];
    for k in 0..pieces {
        let a = theta0 + d * k as f64;
        let b = a + d;
        let m = (a + b) / 2.0;
        if k == 0 {
            pts.push((a.cos(), a.sin()));
            w.push(1.0);
        }
        pts.push((m.cos() / wm, m.sin() / wm));
        w.push(wm);
        pts.push((b.cos(), b.sin()));
        w.push(1.0);
        if k + 1 < pieces {
            let t = (k + 1) as f64 / pieces as f64;
            knots.push(t);
            knots.push(t);
        }
    }
    knots.extend([1.0, 1.0, 1.0]);
    (knots, pts, w)
}

/// The angle range covering the given angles: the complement of the largest gap; the full turn when no gap is
/// wider than 0.35 rad (about 20 degrees). Returns (start, end, full).
pub fn angle_range(angles: &[f64]) -> (f64, f64, bool) {
    let mut a: Vec<f64> = angles.iter().filter(|x| x.is_finite()).map(|x| x.rem_euclid(TAU)).collect();
    a.sort_by(|x, y| x.total_cmp(y));
    if a.is_empty() {
        return (0.0, TAU, true);
    }
    let mut gap = (a[0] + TAU - a[a.len() - 1], a[a.len() - 1]);
    for k in 1..a.len() {
        if a[k] - a[k - 1] > gap.0 {
            gap = (a[k] - a[k - 1], a[k - 1]);
        }
    }
    if gap.0 < 0.35 {
        return (0.0, TAU, true);
    }
    let start = gap.1 + gap.0;
    (start, start + TAU - gap.0, false)
}

/// The angle range widened by 2 % on each side (not past the full turn).
pub fn widen(r: (f64, f64, bool)) -> (f64, f64) {
    if r.2 {
        return (r.0, r.1);
    }
    let d = ((r.1 - r.0) * 0.02).min((TAU - (r.1 - r.0)) * 0.45);
    (r.0 - d, r.1 + d)
}

fn span(v: &[f64]) -> (f64, f64) {
    let v: Vec<f64> = v.iter().copied().filter(|x| x.is_finite()).collect();
    if v.is_empty() {
        return (0.0, 1.0);
    }
    let (lo, hi) = (v.iter().cloned().fold(f64::MAX, f64::min), v.iter().cloned().fold(f64::MIN, f64::max));
    let d = (hi - lo).max(1e-6) * 0.02;
    (lo - d, hi + d)
}

/// How often a loop winds about the z axis through o (+1 counter-clockwise seen from +z, -1 clockwise, 0 none).
fn winding(loop3: &[Vec3], o: Vec3, x: Vec3, y: Vec3) -> i32 {
    if loop3.len() < 3 {
        return 0;
    }
    let ang = |p: Vec3| ((p - o).dot(y)).atan2((p - o).dot(x));
    let mut total = 0.0;
    for k in 0..loop3.len() {
        let (a, b) = (ang(loop3[k]), ang(loop3[(k + 1) % loop3.len()]));
        let mut d = b - a;
        while d > PI {
            d -= TAU;
        }
        while d < -PI {
            d += TAU;
        }
        total += d;
    }
    (total / TAU).round() as i32
}

/// Tensor product of two rational arcs: CV (i, j) = f(cos_i, sin_i, cos_j, sin_j), weight w_i w_j (exact for
/// surfaces whose point is a sum of products of one circle's and the other's coordinates).
fn arcs2(u: (f64, f64), v: (f64, f64), f: impl Fn(f64, f64, f64, f64) -> Vec3) -> Result<NurbsSurface, Error> {
    let (ku, cu, wu) = rational_arc(u.0, u.1);
    let (kv, cv, wv) = rational_arc(v.0, v.1);
    let mut pts = Vec::with_capacity(cu.len() * cv.len());
    let mut ww = Vec::with_capacity(cu.len() * cv.len());
    for (i, &(ci, si)) in cu.iter().enumerate() {
        for (j, &(cj, sj)) in cv.iter().enumerate() {
            pts.push(f(ci, si, cj, sj));
            ww.push(wu[i] * wv[j]);
        }
    }
    NurbsSurface::new(2, 2, ku, kv, cu.len(), cv.len(), pts, Some(ww))
}

/// The part of an analytic surface over its own parameters: plane x, y; cylinder and cone the angle and the height along
/// the axis; sphere longitude and latitude; torus the angle about the axis and the tube's.
pub fn patch(a: &Analytic, u: (f64, f64), v: (f64, f64)) -> Result<NurbsSurface, Error> {
    if !(u.0.is_finite() && u.1.is_finite() && v.0.is_finite() && v.1.is_finite()) {
        return Err(Error::Invalid("analytic surface with a bad parameter range".into()));
    }
    match *a {
        Analytic::Plane { o, x, y, .. } => {
            let c = |u: f64, v: f64| o + x * u + y * v;
            NurbsSurface::bezier(2, 2, vec![c(u.0, v.0), c(u.0, v.1), c(u.1, v.0), c(u.1, v.1)])
        }
        Analytic::Cone { o, x, y, z, r, semi } => {
            let (ku, cs, w) = rational_arc(u.0, u.1);
            let mut net = Vec::new();
            let mut ww = Vec::new();
            for (k, &(c, s)) in cs.iter().enumerate() {
                for h in [v.0, v.1] {
                    let rr = r + h * semi.tan();
                    net.push(o + x * (rr * c) + y * (rr * s) + z * h);
                    ww.push(w[k]);
                }
            }
            NurbsSurface::new(2, 1, ku, vec![0.0, 0.0, 1.0, 1.0], cs.len(), 2, net, Some(ww))
        }
        Analytic::Sphere { o, x, y, z, r } => arcs2(u, v, |ci, si, cj, sj| o + (x * ci + y * si) * (r * cj) + z * (r * sj)),
        Analytic::Torus { o, x, y, z, major, minor } => {
            arcs2(u, v, |ci, si, cj, sj| o + (x * ci + y * si) * (major + minor * cj) + z * (minor * sj))
        }
    }
}

/// The surface as a NURBS patch covering the face's loops (model-space points; the outer loop first when the
/// file says which it is).
pub fn bounded(a: &Analytic, loops: &[Vec<Vec3>]) -> Result<NurbsSurface, Error> {
    let all: Vec<Vec3> = loops.iter().flatten().copied().filter(|p| p.x.is_finite() && p.y.is_finite() && p.z.is_finite()).collect();
    if all.len() < 2 {
        return Err(Error::Invalid("analytic face without edges".into()));
    }
    let ok = |v: f64| v.is_finite() && v > 1e-12;
    let bad = match *a {
        Analytic::Plane { .. } => false,
        Analytic::Cone { r, semi, .. } => !(r.is_finite() && r >= 0.0 && semi.is_finite() && semi.abs() < FRAC_PI_2 - 1e-6 && (r > 1e-12 || semi.abs() > 1e-9)),
        Analytic::Sphere { r, .. } => !ok(r),
        Analytic::Torus { major, minor, .. } => !(ok(major) && ok(minor)),
    };
    if bad {
        return Err(Error::Invalid("analytic surface with a bad radius or angle".into()));
    }
    match *a {
        Analytic::Plane { o, x, y, .. } => {
            let xs: Vec<f64> = all.iter().map(|p| (*p - o).dot(x)).collect();
            let ys: Vec<f64> = all.iter().map(|p| (*p - o).dot(y)).collect();
            patch(a, span(&xs), span(&ys))
        }
        Analytic::Cone { o, x, y, z, r, semi } => {
            let angles: Vec<f64> = all.iter().map(|p| ((*p - o).dot(y)).atan2((*p - o).dot(x))).collect();
            let hs: Vec<f64> = all.iter().map(|p| (*p - o).dot(z)).collect();
            let (t0, t1) = widen(angle_range(&angles));
            let (mut h0, mut h1) = span(&hs);
            if semi.abs() > 1e-12 {
                // not past the apex
                let apex = -r / semi.tan();
                if apex > (h0 + h1) / 2.0 {
                    h1 = h1.min(apex);
                } else {
                    h0 = h0.max(apex);
                }
            }
            patch(a, (t0, t1), (h0, h1))
        }
        Analytic::Sphere { o, x, y, z, r } => {
            let lon: Vec<f64> = all.iter().map(|p| ((*p - o).dot(y)).atan2((*p - o).dot(x))).collect();
            let lat: Vec<f64> = all.iter().map(|p| ((*p - o).dot(z) / r).clamp(-1.0, 1.0).asin()).collect();
            let range = angle_range(&lon);
            let (t0, t1) = widen(range);
            let (mut p0, mut p1) = span(&lat);
            if range.2 && loops.len() == 1 {
                // one loop round the axis: a cap, on the side the loop's direction says (counter-clockwise about
                // +z, the face to its left: the north cap)
                if winding(&loops[0], o, x, y) >= 0 {
                    p1 = FRAC_PI_2;
                } else {
                    p0 = -FRAC_PI_2;
                }
            }
            let (p0, p1) = (p0.max(-FRAC_PI_2), p1.min(FRAC_PI_2));
            if !(p1 > p0) {
                return Err(Error::Invalid("sphere face: no latitude range".into()));
            }
            patch(a, (t0, t1), (p0, p1))
        }
        Analytic::Torus { o, x, y, z, major, .. } => {
            let th: Vec<f64> = all.iter().map(|p| ((*p - o).dot(y)).atan2((*p - o).dot(x))).collect();
            let ph: Vec<f64> = all
                .iter()
                .map(|p| {
                    let d = *p - o;
                    let rho = (d.dot(x).powi(2) + d.dot(y).powi(2)).sqrt();
                    d.dot(z).atan2(rho - major)
                })
                .collect();
            let (t0, t1) = widen(angle_range(&th));
            let (p0, p1) = widen(angle_range(&ph));
            patch(a, (t0, t1), (p0, p1))
        }
    }
}

/// Whether the surface closes on itself in u (`dir` 0) or v (1): its two opposite edges coincide.
pub(crate) fn closed_in(s: &NurbsSurface, dir: usize) -> bool {
    let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
    let size = s.points.iter().fold(0.0f64, |m, p| m.max(p.x.abs()).max(p.y.abs()).max(p.z.abs())).max(1e-9);
    (0..=6).all(|k| {
        let t = k as f64 / 6.0;
        let (a, b) = if dir == 0 {
            let v = v0 + (v1 - v0) * t;
            (s.point(u0, v), s.point(u1, v))
        } else {
            let u = u0 + (u1 - u0) * t;
            (s.point(u, v0), s.point(u, v1))
        };
        a.distance(b) < 1e-9 * size
    })
}

/// Trim loops on a surface that closes on itself (a full turn): loops projected onto it jump across the seam.
/// Loops going round it no time are unwrapped and moved into the domain (seam edges land on one side). Loops going
/// round once are cut at the seam and paired from the lowest up, each pair one band loop; with an odd number, the
/// one next to a pole (a degenerate edge) is a cap closed along it (without a pole: the side its direction
/// says). The outer loop stays first.
pub fn seam_loops(s: &NurbsSurface, loops: Vec<Vec<(f64, f64)>>) -> Vec<Vec<(f64, f64)>> {
    let mut loops = loops;
    for dir in 0..2 {
        if closed_in(s, dir) {
            loops = seam_loops_u(s, loops, dir);
        }
    }
    loops
}

fn seam_loops_u(s: &NurbsSurface, loops: Vec<Vec<(f64, f64)>>, dir: usize) -> Vec<Vec<(f64, f64)>> {
    // work as if the closed direction were u
    let sw = |p: (f64, f64)| if dir == 0 { p } else { (p.1, p.0) };
    let ((u0, u1), (v0, v1)) = if dir == 0 { (s.domain_u(), s.domain_v()) } else { (s.domain_v(), s.domain_u()) };
    let w = u1 - u0;
    if !(w > 0.0) {
        return loops;
    }
    // a degenerate edge (a pole) at v0 or v1
    let pole = |v: f64| {
        let p = |u: f64| if dir == 0 { s.point(u, v) } else { s.point(v, u) };
        let a = p(u0);
        let size = s.points.iter().fold(0.0f64, |m, q| m.max(q.x.abs()).max(q.y.abs()).max(q.z.abs())).max(1e-9);
        (1..=8).all(|k| p(u0 + w * k as f64 / 8.0).distance(a) < 1e-9 * size)
    };
    let (pole0, pole1) = (pole(v0), pole(v1));
    let on_pole = |a: (f64, f64), b: (f64, f64)| {
        let e = 1e-9 * (v1 - v0).abs().max(1e-300);
        (pole0 && (a.1 - v0).abs() <= e && (b.1 - v0).abs() <= e) || (pole1 && (a.1 - v1).abs() <= e && (b.1 - v1).abs() <= e)
    };
    let mut plain: Vec<Vec<(f64, f64)>> = Vec::new();
    let mut ups: Vec<Vec<(f64, f64)>> = Vec::new();
    let mut downs: Vec<Vec<(f64, f64)>> = Vec::new();
    let mut first_wrapped = None;
    for (li, l) in loops.into_iter().enumerate() {
        let l: Vec<(f64, f64)> = l.into_iter().map(sw).collect();
        if l.len() < 2 {
            plain.push(l);
            continue;
        }
        // unwrap, the closing step included (a step along a pole is a real step across the domain, not a wrap:
        // a sphere face's loop runs up the seam on one side, across the pole and down the other side)
        let mut un = vec![l[0]];
        let mut shift = 0.0;
        for k in 1..=l.len() {
            let (a, b) = (l[k - 1], l[k % l.len()]);
            let du = b.0 - a.0;
            if !on_pole(a, b) {
                if du > w / 2.0 {
                    shift -= w;
                } else if du < -w / 2.0 {
                    shift += w;
                }
            }
            un.push((b.0 + shift, b.1));
        }
        let turns = ((un[un.len() - 1].0 - un[0].0) / w).round() as i64;
        if turns == 0 {
            un.pop();
            // a loop across the seam: cut into its parts on each turn of the domain, each moved into it (the
            // trimmed display fills even-odd, so the parts are separate loops); before, the loop was moved and
            // clamped into the domain, which flattened the part beyond the seam
            let (lo, hi) = un.iter().fold((f64::MAX, f64::MIN), |m, p| (m.0.min(p.0), m.1.max(p.0)));
            let eps = 1e-9 * w;
            let (k0, k1) = (((lo + eps - u0) / w).floor() as i64, ((hi - eps - u0) / w).floor() as i64);
            if k0 == k1 {
                let k = k0 as f64;
                plain.push(un.into_iter().map(|p| ((p.0 - k * w).clamp(u0, u1), p.1)).collect());
            } else {
                let mut parts = 0;
                // (slivers just past the seam, from points a hair across it, are dropped)
                let least = (1e-9 * w * (v1 - v0).abs()).max(1e-5 * poly_area(&un).abs());
                for k in k0..=k1 {
                    let a = u0 + k as f64 * w;
                    let part = clip_band(&un, a, a + w);
                    if part.len() >= 3 && poly_area(&part).abs() > least {
                        plain.push(part.into_iter().map(|p| ((p.0 - k as f64 * w).clamp(u0, u1), p.1)).collect());
                        parts += 1;
                    }
                }
                if parts == 0 {
                    let k = (((lo + hi) / 2.0 - u0) / w).floor();
                    plain.push(un.into_iter().map(|p| ((p.0 - k * w).clamp(u0, u1), p.1)).collect());
                }
            }
            continue;
        }
        if turns.abs() != 1 {
            plain.push(l);
            continue;
        }
        first_wrapped.get_or_insert(li);
        // cut at the first seam line s = u0 + m w after the start, run from s to s +- w, moved onto u0..u1
        let up = turns > 0;
        let a = un[0].0;
        let m = if up { ((a - u0) / w).floor() + 1.0 } else { ((a - u0) / w).ceil() - 1.0 };
        let sline = u0 + m * w;
        // the open polyline once round, then again shifted a turn, cut to [s, s + w] (up) or [s - w, s] (down)
        let mut twice: Vec<(f64, f64)> = un.clone();
        let step = if up { w } else { -w };
        twice.extend(un.iter().skip(1).map(|p| (p.0 + step, p.1)));
        let (lo, hi) = if up { (sline, sline + w) } else { (sline - w, sline) };
        let mut out: Vec<(f64, f64)> = Vec::new();
        let mut inside = false;
        for k in 1..twice.len() {
            let (p, q) = (twice[k - 1], twice[k]);
            let enter = sline;
            let exit = if up { hi } else { lo };
            if !inside {
                let crosses = if up { p.0 <= enter && q.0 > enter } else { p.0 >= enter && q.0 < enter };
                if crosses {
                    let t = (enter - p.0) / (q.0 - p.0);
                    out.push((enter, p.1 + t * (q.1 - p.1)));
                    inside = true;
                } else {
                    continue;
                }
            }
            let leaves = if up { q.0 >= exit } else { q.0 <= exit };
            if leaves {
                let t = (exit - p.0) / (q.0 - p.0);
                out.push((exit, p.1 + t * (q.1 - p.1)));
                break;
            }
            out.push(q);
        }
        let off = if up { u0 - sline } else { u1 - sline };
        let out: Vec<(f64, f64)> = out.into_iter().map(|p| ((p.0 + off).clamp(u0, u1), p.1)).collect();
        if up {
            ups.push(out);
        } else {
            downs.push(out);
        }
    }
    if ups.is_empty() && downs.is_empty() {
        return plain.into_iter().map(|l| l.into_iter().map(sw).collect()).collect();
    }
    let mean_v = |l: &Vec<(f64, f64)>| l.iter().map(|p| p.1).sum::<f64>() / l.len().max(1) as f64;
    // all loops going round, lowest first, each as running +u (flag: it ran -u in the file)
    let mut all: Vec<(Vec<(f64, f64)>, bool)> = ups.into_iter().map(|l| (l, false)).collect();
    all.extend(downs.into_iter().map(|l| (l, true)));
    all.sort_by(|a, b| mean_v(&a.0).total_cmp(&mean_v(&b.0)));
    let as_up = |(l, down): (Vec<(f64, f64)>, bool)| -> Vec<(f64, f64)> {
        if down {
            l.into_iter().rev().collect()
        } else {
            l
        }
    };
    let mut wrapped: Vec<Vec<(f64, f64)>> = Vec::new();
    let mut rest: Vec<(Vec<(f64, f64)>, bool)> = all;
    if rest.len() % 2 == 1 {
        // one cap: next to the pole, else the side its direction says (the face on its left)
        let take_low = if pole0 != pole1 { pole0 } else { rest[0].1 };
        let cap = if take_low { rest.remove(0) } else { rest.pop().unwrap() };
        let mut poly = as_up(cap);
        if take_low {
            // the face below it: run -u along the loop, then along v0
            poly.reverse();
            poly.extend([(u0, v0), (u1, v0)]);
        } else {
            poly.extend([(u1, v1), (u0, v1)]);
        }
        wrapped.push(poly);
    }
    // the others two by two: a band between each pair
    let mut it = rest.into_iter();
    while let (Some(lo), Some(hi)) = (it.next(), it.next()) {
        let mut poly = as_up(lo);
        poly.extend(as_up(hi).into_iter().rev());
        wrapped.push(poly);
    }
    // outer first: the wrapped loops replace the outer loop when it was one of them
    let mut out: Vec<Vec<(f64, f64)>> = Vec::new();
    if first_wrapped == Some(0) {
        out.extend(wrapped);
        out.extend(plain);
    } else {
        out.extend(plain);
        out.extend(wrapped);
    }
    out.into_iter().map(|l| l.into_iter().map(sw).collect()).collect()
}

/// Signed area of a closed polygon (shoelace).
fn poly_area(p: &[(f64, f64)]) -> f64 {
    let n = p.len();
    (0..n).map(|k| p[k].0 * p[(k + 1) % n].1 - p[(k + 1) % n].0 * p[k].1).sum::<f64>() / 2.0
}

/// The part of a closed polygon with a <= x <= b (Sutherland-Hodgman against the two lines; a concave polygon
/// cut into several pieces comes out as one loop joined along the lines, which an even-odd fill reads right).
fn clip_band(p: &[(f64, f64)], a: f64, b: f64) -> Vec<(f64, f64)> {
    fn clip(p: &[(f64, f64)], keep: impl Fn(f64) -> bool, x: f64) -> Vec<(f64, f64)> {
        let mut out = Vec::new();
        let n = p.len();
        for k in 0..n {
            let (c, d) = (p[k], p[(k + 1) % n]);
            let (ic, id) = (keep(c.0), keep(d.0));
            if ic {
                out.push(c);
            }
            if ic != id {
                let t = (x - c.0) / (d.0 - c.0);
                out.push((x, c.1 + t * (d.1 - c.1)));
            }
        }
        out
    }
    let p = clip(p, |x| x >= a, a);
    if p.is_empty() {
        return p;
    }
    clip(&p, |x| x <= b, b)
}

/// Surface of revolution: `profile` turned about the axis through o along z, from angle t0 to t1 measured from x
/// (u: the angle, exact rational arcs; v: the profile).
pub fn revolution(profile: &crate::curve::NurbsCurve, o: Vec3, x: Vec3, y: Vec3, z: Vec3, t0: f64, t1: f64) -> Result<NurbsSurface, Error> {
    let _ = y;
    let (ku, cs, wu) = rational_arc(t0, t1);
    let nv = profile.points.len();
    let mut pts = Vec::with_capacity(cs.len() * nv);
    let mut ww = Vec::with_capacity(cs.len() * nv);
    for (i, &(c, s)) in cs.iter().enumerate() {
        for (j, &q) in profile.points.iter().enumerate() {
            let d = q - o;
            let h = d.dot(z);
            let r = d - z * h;
            // r turned by the arc's angle about z (r measured from x: the arc's angles are relative to x)
            let rx = r.dot(x);
            let ry = r.dot(z.cross(x));
            let (cx, cy) = (rx * c - ry * s, rx * s + ry * c);
            pts.push(o + z * h + x * cx + z.cross(x) * cy);
            ww.push(wu[i] * profile.weights.as_ref().map_or(1.0, |w| w[j]));
        }
    }
    NurbsSurface::new(2, profile.degree, ku, profile.knots.clone(), cs.len(), nv, pts, Some(ww))
}

/// Surface of linear extrusion: `profile` moved along the unit direction d from h0 to h1 (u: the profile, v: d).
pub fn extrusion(profile: &crate::curve::NurbsCurve, d: Vec3, h0: f64, h1: f64) -> Result<NurbsSurface, Error> {
    let n = profile.points.len();
    let mut pts = Vec::with_capacity(2 * n);
    let mut ww = Vec::with_capacity(2 * n);
    for (i, &q) in profile.points.iter().enumerate() {
        let w = profile.weights.as_ref().map_or(1.0, |w| w[i]);
        pts.push(q + d * h0);
        pts.push(q + d * h1);
        ww.extend([w, w]);
    }
    let rational = profile.weights.is_some();
    NurbsSurface::new(profile.degree, 1, profile.knots.clone(), vec![0.0, 0.0, 1.0, 1.0], n, 2, pts, if rational { Some(ww) } else { None })
}
