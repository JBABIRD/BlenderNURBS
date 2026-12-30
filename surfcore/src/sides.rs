// SPDX-License-Identifier: Apache-2.0
//! Unify Object Normals: which way round the faces of a part lie to each other along their boundaries (`meets`), and how much a
//! set of triangles closes round a point of it (`turning`).
//!
//! A boundary is run through with its face on the left, seen against the face's normal. Where two faces go on into each other with
//! their normals on the same side, their boundaries run against each other, whatever the angle between the faces.

use std::collections::HashMap;

use crate::adjacency::{boundary_distance, derivs1, seg_closest, FaceBoundary, Sample};
use crate::meshops::{Bvh, P, T};
use crate::occlusion::hits;
use crate::vec3::Vec3;

/// Two faces along each other. Lengths along the boundary of the one with the finer samples.
#[derive(Debug, Clone, Default)]
pub struct Meet {
    pub a: usize,
    pub b: usize,
    /// the largest distance between the boundaries
    pub gap: f64,
    /// the boundaries run against each other (the normals agree) / the same way (they do not)
    pub against: f64,
    pub along: f64,
    /// both faces lie on the same side of the boundary, one on the other (within 10 degrees), with normals alike / opposite
    pub on_alike: f64,
    pub on_opposite: f64,
    /// how far the faces go on into each other: 1 smoothly, 0 folded back (the mean)
    pub open: f64,
    /// the length where no third boundary runs along with them
    pub lone: f64,
    /// found with the wide search, between boundaries that meet nothing within the narrow one
    pub wide: bool,
}

/// A face's boundary: its length, and what of it meets no other boundary (its own other side, a seam, counts as met).
#[derive(Debug, Clone, Copy, Default)]
pub struct Rim {
    pub length: f64,
    pub free: f64,
}

/// A loop's samples; `inward`: into the face, square to the boundary.
struct Loop {
    s: Vec<Sample>,
    way: Vec<Vec3>,
    inward: Vec<Vec3>,
    len: Vec<f64>,
}

type Uv = (f64, f64);

fn inside(p: Uv, l: &[Uv]) -> bool {
    let mut c = false;
    for (k, a) in l.iter().enumerate() {
        let b = l[(k + 1) % l.len()];
        if (a.1 > p.1) != (b.1 > p.1) && p.0 < (b.0 - a.0) * (p.1 - a.1) / (b.1 - a.1) + a.0 {
            c = !c;
        }
    }
    c
}

fn area(l: &[Uv]) -> f64 {
    (0..l.len()).map(|k| (l[k], l[(k + 1) % l.len()])).map(|(a, b)| 0.5 * (a.0 * b.1 - b.0 * a.1)).sum()
}

/// The loops with the face on their left: outlines counter-clockwise, holes clockwise. What is a hole is seen from how many
/// other loops go round it (a face may have several outlines).
fn directed(loops: &[Vec<Uv>]) -> Vec<Vec<Uv>> {
    let mut ls: Vec<Vec<Uv>> = loops
        .iter()
        .map(|l| {
            let mut l = l.clone();
            l.dedup();
            while l.len() > 1 && l.first() == l.last() {
                l.pop();
            }
            l
        })
        .filter(|l| l.len() > 2)
        .collect();
    let boxes: Vec<[f64; 4]> = ls
        .iter()
        .map(|l| l.iter().fold([f64::MAX, f64::MAX, f64::MIN, f64::MIN], |b, p| [b[0].min(p.0), b[1].min(p.1), b[2].max(p.0), b[3].max(p.1)]))
        .collect();
    let hole: Vec<bool> = (0..ls.len())
        .map(|i| {
            let round = (0..ls.len()).filter(|&j| {
                let (a, b) = (&boxes[i], &boxes[j]);
                i != j && a[0] >= b[0] && a[1] >= b[1] && a[2] <= b[2] && a[3] <= b[3] && {
                    // (most of three points: one of them may lie on the other loop)
                    let n = ls[i].len();
                    [0, n / 3, 2 * n / 3].iter().filter(|&&k| inside(ls[i][k], &ls[j])).count() >= 2
                }
            });
            round.count() % 2 == 1
        })
        .collect();
    for (l, h) in ls.iter_mut().zip(hole) {
        if (area(l) < 0.0) != h {
            l.reverse();
        }
    }
    ls
}

/// The samples of a face's loops, about `size` / 100 apart, the size taken from the boundary itself (a small face can be cut out of
/// a large plane), and that step.
fn sampled(f: &FaceBoundary, tol: f64) -> (Vec<Loop>, f64) {
    let loops = directed(f.loops);
    let (mut lo, mut hi) = (Vec3::new(f64::MAX, f64::MAX, f64::MAX), Vec3::new(f64::MIN, f64::MIN, f64::MIN));
    for l in &loops {
        for k in 0..l.len() {
            let (a, b) = (l[k], l[(k + 1) % l.len()]);
            for p in [f.surface.point(a.0, a.1), f.surface.point(0.5 * (a.0 + b.0), 0.5 * (a.1 + b.1))] {
                lo = Vec3::new(lo.x.min(p.x), lo.y.min(p.y), lo.z.min(p.z));
                hi = Vec3::new(hi.x.max(p.x), hi.y.max(p.y), hi.z.max(p.z));
            }
        }
    }
    let size = if lo.x > hi.x { 1e-9 } else { (hi - lo).norm().max(1e-9) };
    let step = (size / 100.0).max(tol).min(size / 20.0);
    let mut out = Vec::new();
    for uv in &loops {
        let m = uv.len();
        let mut s: Vec<Sample> = Vec::new();
        for k in 0..m {
            let (a, b) = (uv[k], uv[(k + 1) % m]);
            let at = |t: f64| (a.0 + (b.0 - a.0) * t, a.1 + (b.1 - a.1) * t);
            let on = |t: f64| f.surface.point(at(t).0, at(t).1);
            let (pa, pm, pb) = (on(0.0), on(0.5), on(1.0));
            let n = (((pa.distance(pm) + pm.distance(pb)) / step).ceil() as usize).clamp(1, 200);
            for j in 0..n {
                let uv = at(j as f64 / n as f64);
                let (p, su, sv) = derivs1(f.surface, uv.0, uv.1);
                s.push(Sample { p, n: f.surface.unit_normal(uv.0, uv.1, su, sv), uv, sag: 0.0 });
            }
        }
        let m = s.len();
        let (mut way, mut inward, mut len) = (Vec::with_capacity(m), Vec::with_capacity(m), Vec::with_capacity(m));
        for k in 0..m {
            let (uva, uvb, pa, pb) = (s[k].uv, s[(k + 1) % m].uv, s[k].p, s[(k + 1) % m].p);
            // (the first and last points of a loop in the parameters may be one place)
            s[k].sag = f.surface.point(0.5 * (uva.0 + uvb.0), 0.5 * (uva.1 + uvb.1)).distance((pa + pb) * 0.5);
            let d = pb - pa;
            let w = d.normalized(1e-12 * size).unwrap_or(Vec3::new(0.0, 0.0, 0.0));
            let n = (s[k].n + s[(k + 1) % m].n).normalized(1e-12).unwrap_or(s[k].n);
            way.push(w);
            inward.push(n.cross(w));
            len.push(if w.norm2() > 0.0 { d.norm() } else { 0.0 });
        }
        out.push(Loop { s, way, inward, len });
    }
    (out, step)
}

type Cell = (i64, i64, i64);

/// The boundary segments (face, loop, segment) by the cells they come within `search` of.
fn grid(all: &[(Vec<Loop>, f64)], use_it: &dyn Fn(usize, usize, usize) -> bool, search: f64, cell: f64) -> HashMap<Cell, Vec<(u32, u32, u32)>> {
    let key = |p: Vec3| ((p.x / cell).floor() as i64, (p.y / cell).floor() as i64, (p.z / cell).floor() as i64);
    let mut out: HashMap<Cell, Vec<(u32, u32, u32)>> = HashMap::new();
    let mut keys: Vec<Cell> = Vec::new();
    for (fi, (loops, _)) in all.iter().enumerate() {
        for (li, l) in loops.iter().enumerate() {
            let n = l.s.len();
            for k in 0..n {
                if l.len[k] <= 0.0 || !use_it(fi, li, k) {
                    continue;
                }
                let (a, b) = (l.s[k].p, l.s[(k + 1) % n].p);
                let pieces = ((a.distance(b) / cell).ceil() as usize).clamp(1, 100_000);
                let g = search + 1.5 * l.s[k].sag;
                let r = Vec3::new(g, g, g);
                keys.clear();
                for j in 0..pieces {
                    let (pa, pb) = (a + (b - a) * (j as f64 / pieces as f64), a + (b - a) * ((j + 1) as f64 / pieces as f64));
                    let lo = Vec3::new(pa.x.min(pb.x), pa.y.min(pb.y), pa.z.min(pb.z)) - r;
                    let hi = Vec3::new(pa.x.max(pb.x), pa.y.max(pb.y), pa.z.max(pb.z)) + r;
                    let (ka, kb) = (key(lo), key(hi));
                    for x in ka.0..=kb.0 {
                        for y in ka.1..=kb.1 {
                            for z in ka.2..=kb.2 {
                                keys.push((x, y, z));
                            }
                        }
                    }
                }
                keys.sort_unstable();
                keys.dedup();
                for &c in &keys {
                    out.entry(c).or_default().push((fi as u32, li as u32, k as u32));
                }
            }
        }
    }
    out
}

/// What one face's samples find: per other face the sums, and per loop and segment whether anything (its own seam too) is there.
struct Found {
    to: Vec<Meet>,
    met: Vec<Vec<bool>>,
}

fn look(all: &[(Vec<Loop>, f64)], faces: &[FaceBoundary], fi: usize, use_it: &(dyn Fn(usize, usize, usize) -> bool + Sync), g: &HashMap<Cell, Vec<(u32, u32, u32)>>,
        search: f64, cell: f64) -> Found {
    let key = |p: Vec3| ((p.x / cell).floor() as i64, (p.y / cell).floor() as i64, (p.z / cell).floor() as i64);
    let mut to: Vec<Meet> = Vec::new();
    let mut met: Vec<Vec<bool>> = all[fi].0.iter().map(|l| vec![false; l.s.len()]).collect();
    let mut best: Vec<(u32, f64, u32, u32, f64)> = Vec::new();
    for (li, l) in all[fi].0.iter().enumerate() {
        let n = l.s.len();
        for k in 0..n {
            if l.len[k] <= 0.0 || !use_it(fi, li, k) {
                continue;
            }
            let (uva, uvb) = (l.s[k].uv, l.s[(k + 1) % n].uv);
            // the middle of the segment, on the surface: its ends may be corners
            let p = faces[fi].surface.point(0.5 * (uva.0 + uvb.0), 0.5 * (uva.1 + uvb.1));
            let Some(cands) = g.get(&key(p)) else { continue };
            best.clear();
            for &(fj, lj, kj) in cands {
                let o = &all[fj as usize].0[lj as usize];
                let m = o.s.len();
                let own = fj as usize == fi;
                if own && lj as usize == li {
                    let d = (kj as usize).abs_diff(k);
                    if d.min(n - d) <= 3 {
                        continue;
                    }
                }
                let kj_ = kj as usize;
                if o.way[kj_].dot(l.way[k]).abs() < 0.866 {
                    continue;
                }
                let (d, t) = seg_closest(p, o.s[kj_].p, o.s[(kj_ + 1) % m].p);
                if d > search + 1.5 * o.s[kj_].sag {
                    continue;
                }
                // past the end of the other boundary is not along it; at a point between two of its segments, nearest to both, it is
                if t <= 0.0 || t >= 1.0 {
                    let e = if t <= 0.0 { (kj_ + m - 1) % m } else { (kj_ + 1) % m };
                    let (_, te) = seg_closest(p, o.s[e].p, o.s[(e + 1) % m].p);
                    if o.way[e].dot(o.way[kj_]) < 0.866 || (if t <= 0.0 { te < 1.0 } else { te > 0.0 }) {
                        continue;
                    }
                }
                match best.iter_mut().find(|e| e.0 == fj) {
                    Some(e) if d < e.1 => *e = (fj, d, lj, kj, t),
                    Some(_) => {}
                    None => best.push((fj, d, lj, kj, t)),
                }
            }
            // the nearest ones only: on a strip narrower than the search its other edge is near too
            let nearest = best.iter().fold(f64::MAX, |m, e| m.min(e.1));
            best.retain(|e| e.1 <= 3.0 * nearest + 0.1 * search);
            let lone = best.len() == 1;
            for &(fj, d, lj, kj, t) in &best {
                let (fj, kj) = (fj as usize, kj as usize);
                let o = &all[fj].0[lj as usize];
                let sag = o.s[kj].sag;
                let d = if 6.0 * sag * t * (1.0 - t) > 1e-3 * search { boundary_distance(faces[fj].surface, &o.s, kj, t, p, 1e-6 * search).min(d + sag) } else { d };
                if d > search {
                    continue;
                }
                met[li][k] = true;
                if fj == fi {
                    continue;
                }
                let e = match to.iter().position(|e| e.b == fj) {
                    Some(i) => &mut to[i],
                    None => {
                        to.push(Meet { a: fi, b: fj, ..Default::default() });
                        to.last_mut().unwrap()
                    }
                };
                let (len, c) = (l.len[k], l.inward[k].dot(o.inward[kj]).clamp(-1.0, 1.0));
                e.gap = e.gap.max(d);
                if l.way[k].dot(o.way[kj]) < 0.0 {
                    e.against += len;
                } else {
                    e.along += len;
                }
                if c > 0.985 {
                    if l.s[k].n.dot(o.s[kj].n) > 0.0 {
                        e.on_alike += len;
                    } else {
                        e.on_opposite += len;
                    }
                }
                e.open += 0.5 * (1.0 - c) * len;
                e.lone += if lone { len } else { 0.0 };
            }
        }
    }
    Found { to, met }
}

/// One round: the meets of every pair from the face with the finer samples, and what met something.
fn round(all: &[(Vec<Loop>, f64)], faces: &[FaceBoundary], use_it: &(dyn Fn(usize, usize, usize) -> bool + Sync), search: f64, wide: bool) -> (Vec<Meet>, Vec<Vec<Vec<bool>>>) {
    let mut steps: Vec<f64> = all.iter().map(|x| x.1).collect();
    steps.sort_by(f64::total_cmp);
    let typical = steps.get(steps.len() / 2).copied().unwrap_or(1e-3);
    let cell = (typical * 4.0).max(search * 2.0).max(1e-12);
    let g = grid(all, use_it, search, cell);
    let ids: Vec<usize> = (0..all.len()).collect();
    let found = crate::par::map(&ids, 8, |&i| look(all, faces, i, use_it, &g, search, cell));
    let mut pairs: HashMap<(usize, usize), Meet> = HashMap::new();
    let mut met = Vec::with_capacity(all.len());
    for f in found {
        for m in f.to {
            let (a, b) = (m.a, m.b);
            // from three samples on (a corner touches with one), and longer than the search reaches
            let step = all[a].1;
            if m.against + m.along < (2.5 * step).max(3.0 * search).min(0.2 * all[a].0.iter().flat_map(|l| &l.len).sum::<f64>()) {
                continue;
            }
            let e = pairs.entry((a.min(b), a.max(b)));
            match e {
                std::collections::hash_map::Entry::Occupied(mut o) => {
                    if step < all[o.get().a].1 {
                        o.insert(m);
                    }
                }
                std::collections::hash_map::Entry::Vacant(v) => {
                    v.insert(m);
                }
            }
        }
        met.push(f.met);
    }
    let mut out: Vec<Meet> = pairs
        .into_values()
        .map(|mut m| {
            m.open /= m.against + m.along;
            m.wide = wide;
            (m.a, m.b) = (m.a.min(m.b), m.a.max(m.b));
            m
        })
        .collect();
    out.sort_by_key(|m| (m.a, m.b));
    (out, met)
}

/// Which faces run along each other within `tol`, and, of the boundaries that then are free, within `wide` (0: not looked for).
pub fn meets(faces: &[FaceBoundary], tol: f64, wide: f64) -> (Vec<Meet>, Vec<Rim>) {
    let all: Vec<(Vec<Loop>, f64)> = crate::par::map(faces, 8, |f| sampled(f, tol));
    let (mut out, met) = round(&all, faces, &|_, _, _| true, tol, false);
    let rims = all
        .iter()
        .zip(&met)
        .map(|((loops, _), m)| {
            let mut r = Rim::default();
            for (l, m) in loops.iter().zip(m) {
                for (x, on) in l.len.iter().zip(m) {
                    r.length += x;
                    r.free += if *on { 0.0 } else { *x };
                }
            }
            r
        })
        .collect();
    if wide > tol {
        out.extend(round(&all, faces, &|f, l, k| !met[f][l][k], wide, true).0);
    }
    (out, rims)
}

/// For each point `at` (on a triangle of the set) the winding number of the set's triangles there, without the triangle it lies
/// in: 0.5 on a closed set with its normals outside, -0.5 with them inside, near 0 on a flat sheet; on an open bulging one between.
pub fn turning(points: &[P], tris: &[T], at: &[(P, u32)]) -> Vec<f64> {
    let q: Vec<[P; 3]> = tris.iter().map(|t| t.map(|i| points[i as usize])).collect();
    crate::par::map(at, 4, |&(p, own)| {
        let mut sum = 0.0;
        for (i, t) in q.iter().enumerate() {
            if i as u32 == own {
                continue;
            }
            sum += half_angle(t, &p);
        }
        sum / (2.0 * std::f64::consts::PI)
    })
}

/// Half the solid angle of a triangle seen from p, positive where p is behind it.
fn half_angle(t: &[P; 3], p: &P) -> f64 {
    let [a, b, c] = t.map(|x| [x[0] - p[0], x[1] - p[1], x[2] - p[2]]);
    let dot = |x: &P, y: &P| x[0] * y[0] + x[1] * y[1] + x[2] * y[2];
    let (la, lb, lc) = (dot(&a, &a).sqrt(), dot(&b, &b).sqrt(), dot(&c, &c).sqrt());
    let det = a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0]);
    let den = la * lb * lc + dot(&a, &b) * lc + dot(&b, &c) * la + dot(&c, &a) * lb;
    if det == 0.0 { 0.0 } else { det.atan2(den) }
}

/// The winding number at each point, in shares: what the triangles with the number 0, 1 ... below n in `of` add to it (points x n).
pub fn turning_shares(points: &[P], tris: &[T], of: &[u32], n: usize, at: &[P]) -> Vec<Vec<f64>> {
    let q: Vec<[P; 3]> = tris.iter().map(|t| t.map(|i| points[i as usize])).collect();
    crate::par::map(at, 4, |p| {
        let mut sum = vec![0.0; n];
        for (t, &k) in q.iter().zip(of) {
            sum[k as usize] += half_angle(t, p) / (2.0 * std::f64::consts::PI);
        }
        sum
    })
}

/// For each (point, unit normal) on the triangles, over `n` directions: +1 where the side the normal points to is outside and the other one
/// inside by the number of triangles a ray meets, -1 the other way round (the mean); and the share of directions with both sides inside.
/// It does not matter which way round the triangles are; bodies may touch.
pub fn parity(points: &[P], tris: &[T], at: &[(P, P)], n: usize, lift: f64) -> Vec<(f64, f64)> {
    let q: Vec<[P; 3]> = tris.iter().map(|t| t.map(|i| points[i as usize])).collect();
    let boxes: Vec<(P, P)> = q.iter().map(|t| ([0, 1, 2].map(|k| t[0][k].min(t[1][k]).min(t[2][k])), [0, 1, 2].map(|k| t[0][k].max(t[1][k]).max(t[2][k])))).collect();
    let edges: Vec<[P; 3]> = q.iter().map(|t| [t[0], [0, 1, 2].map(|k| t[1][k] - t[0][k]), [0, 1, 2].map(|k| t[2][k] - t[0][k])]).collect();
    let tree = Bvh::new(&boxes);
    let golden = std::f64::consts::PI * (3.0 - 5f64.sqrt());
    let dirs: Vec<P> = (0..n.max(1))
        .map(|i| {
            let z = 1.0 - 2.0 * (i as f64 + 0.4137) / n.max(1) as f64;
            let (r, a) = ((1.0 - z * z).sqrt(), golden * i as f64 + 0.7311);
            [r * a.cos(), r * a.sin(), z]
        })
        .collect();
    crate::par::map(at, 16, |&(p, w)| {
        let (mut side, mut both) = (0i64, 0usize);
        for &d in &dirs {
            let odd = [lift, -lift].map(|l| {
                let o: P = [0, 1, 2].map(|k| p[k] + l * w[k]);
                let met = std::cell::Cell::new(0u32);
                tree.ray_any(o, d, |i| {
                    met.set(met.get() + u32::from(hits(o, d, &edges[i as usize])));
                    false
                });
                met.get() % 2 == 1
            });
            match odd {
                [false, true] => side += 1,
                [true, false] => side -= 1,
                [true, true] => both += 1,
                _ => {}
            }
        }
        (side as f64 / dirs.len() as f64, both as f64 / dirs.len() as f64)
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::surface::NurbsSurface;

    /// A flat patch p + u a + v b (its normal a x b).
    fn plate(p: [f64; 3], a: [f64; 3], b: [f64; 3]) -> NurbsSurface {
        let v = |x: [f64; 3]| Vec3::from_array(x);
        let (p, a, b) = (v(p), v(a), v(b));
        let k = vec![0.0, 0.0, 1.0, 1.0];
        NurbsSurface::new(1, 1, k.clone(), k, 2, 2, vec![p, p + b, p + a, p + a + b], None).unwrap()
    }
    fn whole() -> Vec<Vec<Uv>> {
        vec![vec![(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]]
    }
    fn run(s: &[NurbsSurface], tol: f64, wide: f64) -> (Vec<Meet>, Vec<Rim>) {
        let l = whole();
        let f: Vec<FaceBoundary> = s.iter().map(|s| FaceBoundary { surface: s, loops: &l }).collect();
        meets(&f, tol, wide)
    }

    #[test]
    fn neighbours_run_against_each_other() {
        let x = [100.0, 0.0, 0.0];
        let y = [0.0, 100.0, 0.0];
        let (m, r) = run(&[plate([0.0; 3], x, y), plate([100.0, 0.0, 0.0], x, y), plate([200.0, 0.0, 0.0], y, x)], 0.2, 0.0);
        assert_eq!(m.iter().map(|m| (m.a, m.b)).collect::<Vec<_>>(), [(0, 1), (1, 2)]);
        assert!(m[0].against > 95.0 && m[0].along == 0.0 && m[0].open > 0.999, "{:?}", m[0]);
        assert!(m[1].along > 95.0 && m[1].against == 0.0, "{:?}", m[1]);
        assert!((r[0].length - 400.0).abs() < 1e-6 && (r[0].free - 300.0).abs() < 8.0 && (r[1].free - 200.0).abs() < 8.0, "{r:?}");
    }

    #[test]
    fn a_corner_is_no_contact_and_a_gap_is_wide() {
        let (x, y) = ([100.0, 0.0, 0.0], [0.0, 100.0, 0.0]);
        assert!(run(&[plate([0.0; 3], x, y), plate([100.0, 100.0, 0.0], x, y)], 0.2, 0.0).0.is_empty());
        let s = [plate([0.0; 3], x, y), plate([104.0, 0.0, 0.0], x, y)];
        assert!(run(&s, 0.2, 0.0).0.is_empty());
        let m = run(&s, 0.2, 10.0).0;
        assert!(m.len() == 1 && m[0].wide && m[0].against > 90.0 && (m[0].gap - 4.0).abs() < 1e-6, "{m:?}");
    }

    #[test]
    fn one_on_the_other() {
        let (x, y) = ([100.0, 0.0, 0.0], [0.0, 100.0, 0.0]);
        let m = run(&[plate([0.0; 3], x, y), plate([0.0; 3], y, x)], 0.2, 0.0).0;
        assert!(m.len() == 1 && m[0].on_opposite > 380.0 && m[0].on_alike == 0.0, "{m:?}");
    }

    #[test]
    fn a_box_turns_once() {
        let p: Vec<P> = (0..8).map(|i| [(i & 1) as f64, (i >> 1 & 1) as f64, (i >> 2 & 1) as f64]).collect();
        let quads = [[0u32, 2, 3, 1], [4, 5, 7, 6], [0, 1, 5, 4], [2, 6, 7, 3], [0, 4, 6, 2], [1, 3, 7, 5]];
        let t: Vec<T> = quads.iter().flat_map(|q| [[q[0], q[1], q[2]], [q[0], q[2], q[3]]]).collect();
        let mid = |i: usize| t[i].iter().fold([0.0; 3], |a, &j| std::array::from_fn(|k| a[k] + p[j as usize][k] / 3.0));
        let at: Vec<(P, u32)> = (0..t.len()).map(|i| (mid(i), i as u32)).collect();
        for w in turning(&p, &t, &at) {
            assert!((w - 0.5).abs() < 1e-9, "{w}");
        }
        assert!(turning(&p, &t[..2], &at[..2]).iter().all(|w| w.abs() < 1e-12));
        // inside a closed box 1, outside 0, in the shares of its triangles
        let of: Vec<u32> = (0..t.len() as u32).map(|i| i % 5).collect();
        let w = turning_shares(&p, &t, &of, 5, &[[0.5, 0.4, 0.3], [1.5, 0.4, 0.3]]);
        assert!((w[0].iter().sum::<f64>() - 1.0).abs() < 1e-9 && w[1].iter().sum::<f64>().abs() < 1e-9 && w[0].len() == 5);
        // the same by counting, whichever way round the triangles are
        let up = |i: usize| -> P { let m = mid(i); [0, 1, 2].map(|k| if m[k] == 0.0 { -1.0 } else if m[k] == 1.0 { 1.0 } else { 0.0 }) };
        let turned: Vec<T> = t.iter().enumerate().map(|(i, t)| if i % 3 == 0 { [t[0], t[2], t[1]] } else { *t }).collect();
        let on: Vec<(P, P)> = (0..t.len()).map(|i| (mid(i), up(i))).collect();
        assert!(parity(&p, &turned, &on, 9, 1e-6).iter().all(|x| *x == (1.0, 0.0)));
    }
}
