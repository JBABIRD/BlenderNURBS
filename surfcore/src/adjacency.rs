// SPDX-License-Identifier: Apache-2.0
//! Which faces of a model touch, and how well: the data behind Pick Chain.
//!
//! Every face boundary (its trim loops, mapped to 3D) is sampled densely. A sample of
//! face A is matched to face B when B's boundary passes within `search` of it. For each
//! pair of faces that share a real edge (enough matched boundary length running along
//! both boundaries, not just a corner), the result reports the largest gap along the shared edge and the largest
//! angle between the two surface normals there (orientation ignored, so 0..90 degrees).
//! Pick Chain then spreads over pairs within its G0 / G1 tolerances.

use std::collections::HashMap;

use crate::surface::NurbsSurface;
use crate::vec3::Vec3;

pub struct FaceBoundary<'a> {
    pub surface: &'a NurbsSurface,
    pub loops: &'a [Vec<(f64, f64)>],
}

#[derive(Debug, Clone)]
pub struct Contact {
    pub a: usize,
    pub b: usize,
    pub max_gap: f64,
    pub max_angle_deg: f64,
    pub shared_length: f64,
}

struct Sample {
    p: Vec3,
    n: Vec3,
}

fn normal_at(s: &NurbsSurface, u: f64, v: f64) -> Vec3 {
    let d = s.derivatives(u, v, 1);
    d[1][0].cross(d[0][1]).normalized(1e-300).unwrap_or(Vec3::ZERO)
}

/// Dense 3D samples of all loops of a face (each loop closed).
fn sample_face(f: &FaceBoundary, step: f64) -> Vec<Vec<Sample>> {
    let mut out = Vec::new();
    for lp in f.loops {
        if lp.len() < 2 {
            continue;
        }
        let mut uv: Vec<(f64, f64)> = lp.clone();
        if uv.first() != uv.last() {
            uv.push(uv[0]);
        }
        let mut samples = Vec::new();
        for k in 0..uv.len() - 1 {
            let (a, b) = (uv[k], uv[k + 1]);
            let pa = f.surface.point(a.0, a.1);
            let pb = f.surface.point(b.0, b.1);
            let n = ((pa.distance(pb) / step).ceil() as usize).clamp(1, 400);
            for j in 0..n {
                let t = j as f64 / n as f64;
                let (u, v) = (a.0 + (b.0 - a.0) * t, a.1 + (b.1 - a.1) * t);
                samples.push(Sample { p: f.surface.point(u, v), n: normal_at(f.surface, u, v) });
            }
        }
        out.push(samples);
    }
    out
}

fn seg_closest(p: Vec3, a: Vec3, b: Vec3) -> (f64, f64) {
    let ab = b - a;
    let l2 = ab.norm2();
    let t = if l2 == 0.0 { 0.0 } else { ((p - a).dot(ab) / l2).clamp(0.0, 1.0) };
    ((a + ab * t).distance(p), t)
}

/// Contacts between faces. `search`: largest gap that is still looked at (use a few times
/// the G0 tolerance, so the caller can change tolerances without recomputing).
pub fn face_contacts(faces: &[FaceBoundary], search: f64) -> Vec<Contact> {
    // model size and sampling step
    let mut lo = Vec3::new(f64::MAX, f64::MAX, f64::MAX);
    let mut hi = Vec3::new(f64::MIN, f64::MIN, f64::MIN);
    for f in faces {
        for p in &f.surface.points {
            lo = Vec3::new(lo.x.min(p.x), lo.y.min(p.y), lo.z.min(p.z));
            hi = Vec3::new(hi.x.max(p.x), hi.y.max(p.y), hi.z.max(p.z));
        }
    }
    let diag = (hi - lo).norm().max(1e-9);
    // fine enough for the part: a search distance as large as the part (small parts, default tolerance)
    // must not make the samples so coarse that whole edges are missed
    let step = (diag / 2000.0).max(search * 0.5).min(diag / 200.0);
    let samples: Vec<Vec<Vec<Sample>>> = faces.iter().map(|f| sample_face(f, step)).collect();
    // spatial hash of boundary segments
    let cell = (step * 4.0).max(search * 2.0);
    let key = |p: Vec3| ((p.x / cell).floor() as i64, (p.y / cell).floor() as i64, (p.z / cell).floor() as i64);
    let mut grid: HashMap<(i64, i64, i64), Vec<(usize, usize, usize)>> = HashMap::new();
    for (fi, loops) in samples.iter().enumerate() {
        for (li, lp) in loops.iter().enumerate() {
            let n = lp.len();
            for k in 0..n {
                let (a, b) = (lp[k].p, lp[(k + 1) % n].p);
                let (ka, kb) = (key(a), key(b));
                for x in ka.0.min(kb.0) - 1..=ka.0.max(kb.0) + 1 {
                    for y in ka.1.min(kb.1) - 1..=ka.1.max(kb.1) + 1 {
                        for z in ka.2.min(kb.2) - 1..=ka.2.max(kb.2) + 1 {
                            grid.entry((x, y, z)).or_default().push((fi, li, k));
                        }
                    }
                }
            }
        }
    }
    // per ordered pair: matched length, max gap, max angle
    let mut acc: HashMap<(usize, usize), (f64, f64, f64)> = HashMap::new();
    for (fi, loops) in samples.iter().enumerate() {
        for lp in loops {
            let n = lp.len();
            for k in 0..n {
                let s = &lp[k];
                let seg_len = s.p.distance(lp[(k + 1) % n].p);
                let dir = (lp[(k + 1) % n].p - s.p).normalized(1e-300);
                let Some(cands) = grid.get(&key(s.p)) else { continue };
                let mut best: HashMap<usize, (f64, Vec3)> = HashMap::new();
                for &(fj, lj, kj) in cands {
                    if fj == fi {
                        continue;
                    }
                    let other = &samples[fj][lj];
                    let m = other.len();
                    let (a, b) = (&other[kj], &other[(kj + 1) % m]);
                    let (d, t) = seg_closest(s.p, a.p, b.p);
                    // a shared edge runs along both boundaries: skip boundaries that only cross here
                    let along = match (dir, (b.p - a.p).normalized(1e-300)) {
                        (Some(x), Some(y)) => x.dot(y).abs() > 0.866,
                        _ => false,
                    };
                    // past the end of the other boundary (beyond a corner) is not along it
                    let inside = (t > 0.0 && t < 1.0) || d <= 1e-9 * diag;
                    if d <= search && along && inside {
                        let nn = (a.n * (1.0 - t) + b.n * t).normalized(1e-300).unwrap_or(a.n);
                        let e = best.entry(fj).or_insert((f64::MAX, nn));
                        if d < e.0 {
                            *e = (d, nn);
                        }
                    }
                }
                for (fj, (d, nn)) in best {
                    let ang = if s.n.norm2() > 0.0 && nn.norm2() > 0.0 {
                        let c = s.n.dot(nn).abs().min(1.0);
                        c.acos().to_degrees()
                    } else {
                        0.0
                    };
                    let e = acc.entry((fi, fj)).or_insert((0.0, 0.0, 0.0));
                    e.0 += seg_len;
                    e.1 = e.1.max(d);
                    e.2 = e.2.max(ang);
                }
            }
        }
    }
    // a real shared edge: matched from both sides, longer than a few sample steps
    let mut out = Vec::new();
    for (&(a, b), &(len_ab, gap_ab, ang_ab)) in &acc {
        if a >= b {
            continue;
        }
        let Some(&(len_ba, gap_ba, ang_ba)) = acc.get(&(b, a)) else { continue };
        let shared = len_ab.min(len_ba);
        if shared < 6.0 * step {
            continue; // touching at a corner only
        }
        out.push(Contact { a, b, max_gap: gap_ab.max(gap_ba), max_angle_deg: ang_ab.max(ang_ba), shared_length: shared });
    }
    out.sort_by(|x, y| (x.a, x.b).cmp(&(y.a, y.b)));
    out
}

/// Faces reached from `start` over contacts within the tolerances (G0 only when `tangent_deg` is None).
pub fn chain(contacts: &[Contact], start: usize, gap: f64, tangent_deg: Option<f64>) -> Vec<usize> {
    let mut seen = vec![start];
    let mut todo = vec![start];
    while let Some(f) = todo.pop() {
        for c in contacts {
            let other = if c.a == f { c.b } else if c.b == f { c.a } else { continue };
            if c.max_gap > gap || tangent_deg.is_some_and(|t| c.max_angle_deg > t) || seen.contains(&other) {
                continue;
            }
            seen.push(other);
            todo.push(other);
        }
    }
    seen.sort();
    seen
}
