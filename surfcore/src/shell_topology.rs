// SPDX-License-Identifier: Apache-2.0
//! The shared edges and vertices of a shell's faces (STEP and IGES B-rep export). The same steps, in the same order, as
//! the add-on's breptopo.py, whose first lines explain them; here for large shells.

use crate::{NurbsSurface, Vec3};
use std::collections::{BTreeMap, HashMap};

type Uv = (f64, f64);

/// From this many loops on, one shell is worked on by several threads (the shells themselves are done side by side).
const MANY: usize = 600;

/// What runs along a piece of boundary.
#[derive(Clone, Copy, PartialEq, Debug)]
enum Along {
    Nothing,
    /// The piece is a point (a pole).
    Point,
    Loop(usize),
}

/// How a loop uses an edge, or (`vertex`) a point.
#[derive(Clone, Debug, PartialEq)]
pub struct Use {
    pub vertex: bool,
    pub index: usize,
    pub forward: bool,
    /// Along the edge's own direction.
    pub uv: Vec<Uv>,
}

#[derive(Clone, Debug, PartialEq)]
pub struct Face {
    pub flip: bool,
    pub loops: Vec<Vec<Use>>,
}

#[derive(Clone, Debug, PartialEq, Default)]
pub struct Topology {
    pub vertices: Vec<Vec3>,
    /// Points, first and last vertex.
    pub edges: Vec<(Vec<Vec3>, usize, usize)>,
    pub faces: Vec<Option<Face>>,
    pub closed: bool,
    /// Edges of one face only.
    pub free: usize,
}

fn area(l: &[Uv]) -> f64 {
    0.5 * (0..l.len()).map(|k| (l[k], l[(k + 1) % l.len()])).map(|(p, q)| p.0 * q.1 - q.0 * p.1).sum::<f64>()
}

fn clean(l: &[Uv]) -> Vec<Uv> {
    let near = |a: Uv, b: Uv| (a.0 - b.0).abs() <= 1e-14 && (a.1 - b.1).abs() <= 1e-14;
    let mut out: Vec<Uv> = Vec::with_capacity(l.len());
    for &p in l {
        if out.last().is_none_or(|&q| !near(p, q)) {
            out.push(p);
        }
    }
    while out.len() > 1 && near(out[0], out[out.len() - 1]) {
        out.pop();
    }
    out
}

/// Distance from p to the segment ab, and where on it.
fn to_segment(p: Vec3, a: Vec3, b: Vec3) -> (f64, f64) {
    let ab = b - a;
    let l2 = ab.dot(ab);
    let t = if l2 == 0.0 { 0.0 } else { ((p - a).dot(ab) / l2).clamp(0.0, 1.0) };
    ((a + ab * t).distance(p), t)
}

fn lerp(a: Uv, b: Uv, t: f64) -> Uv {
    (a.0 + (b.0 - a.0) * t, a.1 + (b.1 - a.1) * t)
}

/// The points to keep so that the polyline stays within `eps`.
fn thinned(p: &[Vec3], eps: f64) -> Vec<Vec3> {
    let n = p.len();
    if n <= 2 {
        return p.to_vec();
    }
    let mut keep = vec![false; n];
    keep[0] = true;
    keep[n - 1] = true;
    let mut todo = vec![(0, n - 1)];
    while let Some((a, b)) = todo.pop() {
        if b - a < 2 {
            continue;
        }
        let ab = p[b] - p[a];
        let l = ab.norm();
        let (mut far, mut at) = (-1.0, a);
        for (k, q) in p.iter().enumerate().take(b).skip(a + 1) {
            let d = if l < 1e-300 { q.distance(p[a]) } else { (*q - p[a]).cross(ab / l).norm() };
            if d > far {
                (far, at) = (d, k);
            }
        }
        if far > eps {
            keep[at] = true;
            todo.push((a, at));
            todo.push((at, b));
        }
    }
    p.iter().zip(keep).filter(|x| x.1).map(|x| *x.0).collect()
}

/// A quick hash for the cells of the grid.
#[derive(Default, Clone)]
struct CellHash(u64);

impl std::hash::Hasher for CellHash {
    fn finish(&self) -> u64 {
        self.0 ^ (self.0 >> 29)
    }
    fn write(&mut self, b: &[u8]) {
        b.iter().for_each(|&x| self.write_u64(x as u64));
    }
    fn write_i64(&mut self, x: i64) {
        self.write_u64(x as u64);
    }
    fn write_u64(&mut self, x: u64) {
        self.0 = (self.0.rotate_left(5) ^ x).wrapping_mul(0x517c_c1b7_2722_0a95);
    }
}

type Cell = (i64, i64, i64);

struct Grid<T> {
    cell: f64,
    cells: HashMap<Cell, Vec<T>, std::hash::BuildHasherDefault<CellHash>>,
}

impl<T: Copy + PartialEq> Grid<T> {
    fn new(cell: f64) -> Self {
        Grid { cell, cells: HashMap::default() }
    }
    fn key(&self, p: Vec3) -> Cell {
        ((p.x / self.cell).floor() as i64, (p.y / self.cell).floor() as i64, (p.z / self.cell).floor() as i64)
    }
    fn range(a: Cell, b: Cell) -> impl Iterator<Item = Cell> {
        (a.0.min(b.0)..=a.0.max(b.0)).flat_map(move |x| (a.1.min(b.1)..=a.1.max(b.1)).flat_map(move |y| (a.2.min(b.2)..=a.2.max(b.2)).map(move |z| (x, y, z))))
    }
    fn add(&mut self, item: T, a: Vec3, b: Vec3) {
        for c in Self::range(self.key(a), self.key(b)) {
            self.cells.entry(c).or_default().push(item);
        }
    }
    /// What lies in the cells within `r` of p, each once.
    fn near(&self, p: Vec3, r: f64, out: &mut Vec<T>) {
        out.clear();
        let d = Vec3::new(r, r, r);
        for c in Self::range(self.key(p - d), self.key(p + d)) {
            for it in self.cells.get(&c).into_iter().flatten() {
                if !out.contains(it) {
                    out.push(*it);
                }
            }
        }
    }
}

#[derive(Clone)]
struct Loop {
    face: usize,
    index: usize,
    u: Vec<Uv>,
    p: Vec<Vec3>,
    /// A point of the loop as it was given.
    orig: Vec<bool>,
    lab: Vec<Along>,
    gap: Vec<f64>,
}

/// A stretch of a loop along one neighbour.
struct Run {
    of: usize,
    lab: Along,
    u: Vec<Uv>,
    p: Vec<Vec3>,
    orig: Vec<bool>,
    v0: usize,
    v1: usize,
}

fn all_the_same(l: &[Along]) -> bool {
    l.windows(2).all(|w| w[0] == w[1])
}

/// A surface and its (u, v) loops.
pub type Outlined<'a> = (&'a NurbsSurface, Vec<Vec<Uv>>);

/// The topology of the faces (surface, (u, v) loops, the outer one first; no loops: left out). `tol`: the largest gap between
/// two faces' boundaries that still makes a shared edge.
pub fn build(faces: &[Outlined], tol: f64) -> Topology {
    match sample(faces, tol) {
        Some(s) => sew(faces, &s, tol),
        None => Topology { faces: faces.iter().map(|_| None).collect(), ..Default::default() },
    }
}

/// The topology sewn as tightly as it goes, and the tolerance used: `tol` / 100, / 10 or whole, the next one only when it
/// leaves fewer edges open. A wide tolerance joins what is apart on small faces.
pub fn build_tight(faces: &[Outlined], tol: f64) -> (Topology, f64) {
    let Some(s) = sample(faces, tol) else { return (build(faces, tol), tol) };
    let mut best = (sew(faces, &s, tol / 100.0), tol / 100.0);
    for wider in [tol / 10.0, tol] {
        if best.0.free == 0 {
            break;
        }
        let t = sew(faces, &s, wider);
        if t.free < best.0.free {
            best = (t, wider);
        }
    }
    best
}

/// The boundaries as dense points, and which one runs along each segment within the widest tolerance.
struct Sampled {
    loops: Vec<Loop>,
    grid: Grid<(u32, u32)>,
    diag: f64,
    h: f64,
}

fn sample(faces: &[Outlined], tol: f64) -> Option<Sampled> {
    let ev = |f: usize, q: Uv| faces[f].0.point(q.0, q.1);
    // loops, oriented, and their points for the size
    let mut raw: Vec<(usize, usize, Vec<Uv>)> = Vec::new();
    for (f, (_, loops)) in faces.iter().enumerate() {
        for (k, l) in loops.iter().enumerate() {
            let mut l = clean(l);
            if l.len() < 3 {
                continue;
            }
            let a = area(&l);
            if (k == 0 && a < 0.0) || (k > 0 && a > 0.0) {
                l.reverse();
            }
            raw.push((f, k, l));
        }
    }
    if raw.is_empty() || tol.is_nan() || tol <= 0.0 {
        return None;
    }
    let many = raw.len() >= MANY;
    let first: Vec<(Vec<Vec3>, Vec<Vec3>)> = crate::par::map_if(many, &raw, 64, |(f, _, l)| {
        (l.iter().map(|&q| ev(*f, q)).collect(), (0..l.len()).map(|k| ev(*f, lerp(l[k], l[(k + 1) % l.len()], 0.5))).collect())
    });
    let (mut lo, mut hi) = (Vec3::new(f64::MAX, f64::MAX, f64::MAX), Vec3::new(f64::MIN, f64::MIN, f64::MIN));
    for p in first.iter().flat_map(|x| x.0.iter().chain(&x.1)) {
        if !(p.x + p.y + p.z).is_finite() {
            return None;
        }
        lo = Vec3::new(lo.x.min(p.x), lo.y.min(p.y), lo.z.min(p.z));
        hi = Vec3::new(hi.x.max(p.x), hi.y.max(p.y), hi.z.max(p.z));
    }
    let diag = match (hi - lo).norm() {
        d if !d.is_finite() => return None,
        d if d > 0.0 => d,
        _ => 1.0,
    };
    let h = (diag / 800.0).max(tol * 0.5).max(1e-12);
    let eps0 = 1e-9 * diag;
    // dense points
    let jobs: Vec<usize> = (0..raw.len()).collect();
    let mut loops: Vec<Loop> = crate::par::map_if(many, &jobs, 64, |&i| {
        let ((f, index, l), (p0, pm)) = (&raw[i], &first[i]);
        let m = l.len();
        let (mut u, mut orig) = (Vec::new(), Vec::new());
        for k in 0..m {
            let len = pm[k].distance(p0[k]) + p0[(k + 1) % m].distance(pm[k]);
            let n = (len / h).ceil().clamp(1.0, 4000.0) as usize;
            for j in 0..n {
                u.push(lerp(l[k], l[(k + 1) % m], j as f64 / n as f64));
                orig.push(j == 0);
            }
        }
        let p = u.iter().map(|&q| ev(*f, q)).collect();
        Loop { face: *f, index: *index, u, p, orig, lab: Vec::new(), gap: Vec::new() }
    });
    // which boundary runs along each segment
    let mut grid: Grid<(u32, u32)> = Grid::new((2.0 * h).max(2.0 * tol));
    for (g, l) in loops.iter().enumerate() {
        let n = l.p.len();
        (0..n).for_each(|k| grid.add((g as u32, k as u32), l.p[k], l.p[(k + 1) % n]));
    }
    let labels: Vec<(Vec<Along>, Vec<f64>)> = crate::par::map_if(many, &jobs, 32, |&g| {
        let l = &loops[g];
        let n = l.p.len();
        let (mut lab, mut gap) = (vec![Along::Nothing; n], vec![0.0; n]);
        let mut found = Vec::new();
        for k in 0..n {
            let (a, b) = (l.p[k], l.p[(k + 1) % n]);
            let ln = (b - a).norm();
            if ln <= eps0 {
                lab[k] = Along::Point;
                continue;
            }
            let (mid, dir) = ((a + b) / 2.0, (b - a) / ln);
            let mut bd = tol;
            grid.near(mid, tol, &mut found);
            for &(g2, k2) in &found {
                let (g2, k2) = (g2 as usize, k2 as usize);
                let l2 = &loops[g2];
                if g2 == g {
                    let dk = k2.abs_diff(k);
                    if dk.min(n - dk) <= 3 {
                        continue; // itself, or its neighbours in the same loop
                    }
                }
                let (a2, b2) = (l2.p[k2], l2.p[(k2 + 1) % l2.p.len()]);
                let d2 = b2 - a2;
                let len2 = d2.norm();
                if len2 <= eps0 || dir.dot(d2).abs() / len2 < 0.8 {
                    continue;
                }
                let at = (mid - a2).dot(d2) / (len2 * len2);
                if (-at).max(at - 1.0) * len2 > 0.25 * ln {
                    continue; // beyond its end: two boundaries meeting end to end on one line are not shared
                }
                let d = to_segment(mid, a2, b2).0;
                if d <= bd {
                    lab[k] = Along::Loop(g2);
                    bd = d;
                }
            }
            gap[k] = if lab[k] == Along::Nothing { 0.0 } else { bd };
        }
        (lab, gap)
    });
    for (l, (lab, gap)) in loops.iter_mut().zip(labels) {
        l.lab = lab;
        l.gap = gap;
    }
    Some(Sampled { loops, grid, diag, h })
}

/// A corner of more than 10 degrees at b.
fn turns(a: Vec3, b: Vec3, c: Vec3, eps: f64) -> bool {
    let (d1, d2) = (b - a, c - b);
    let (n1, n2) = (d1.norm(), d2.norm());
    n1 > eps && n2 > eps && d1.dot(d2) < 10f64.to_radians().cos() * n1 * n2
}

fn sew(faces: &[Outlined], sampled: &Sampled, tol: f64) -> Topology {
    let ev = |f: usize, q: Uv| faces[f].0.point(q.0, q.1);
    let (grid, diag, h) = (&sampled.grid, sampled.diag, sampled.h);
    let eps0 = 1e-9 * diag;
    let mut loops = sampled.loops.clone();
    for l in loops.iter_mut() {
        for (lab, gap) in l.lab.iter_mut().zip(&mut l.gap) {
            if matches!(lab, Along::Loop(_)) && *gap > tol {
                (*lab, *gap) = (Along::Nothing, 0.0);
            }
        }
        // single stray segments take their neighbours' label
        let (n, lab) = (l.lab.len(), &mut l.lab);
        if n >= 3 {
            for k in 0..n {
                let (p, q) = (lab[(k + n - 1) % n], lab[(k + 1) % n]);
                if lab[k] != p && p == q {
                    lab[k] = p;
                }
            }
        }
    }
    let many = loops.len() >= MANY;
    let jobs: Vec<usize> = (0..loops.len()).collect();
    // the loops' corners: a neighbour that ends beside a longer edge ends at one of its own
    let corners: Vec<Vec<Vec3>> = crate::par::map_if(many, &jobs, 32, |&g| {
        let (l, n) = (&loops[g], loops[g].p.len());
        (0..n).filter(|&k| l.orig[k] && turns(l.p[(k + n - 1) % n], l.p[k], l.p[(k + 1) % n], eps0)).map(|k| l.p[k]).collect()
    });
    // where the neighbour changes, refined by bisection: (segment, part of it, (u, v), point, before, after)
    type Cut = (usize, f64, Uv, Vec3, Along, Along);
    let cuts: Vec<Vec<Cut>> = crate::par::map_if(many, &jobs, 32, |&g| {
        let l = &loops[g];
        let n = l.p.len();
        let run_gap = |k0: usize, step: usize| {
            let (mut k, mut m) = (k0, 0.0f64);
            for _ in 0..n {
                if l.lab[k] != l.lab[k0] {
                    break;
                }
                m = m.max(l.gap[k]);
                k = (k + step) % n;
            }
            m
        };
        let mut out = Vec::new();
        let mut found = Vec::new();
        for k in (0..n).filter(|&k| l.lab[(k + n - 1) % n] != l.lab[k]) {
            let (ia, ib, ic) = ((k + n - 1) % n, k, (k + 1) % n);
            let (before, after) = (l.lab[ia], l.lab[k]);
            let at = |s: f64| if s <= 1.0 { lerp(l.u[ia], l.u[ib], s) } else { lerp(l.u[ib], l.u[ic], s - 1.0) };
            if l.orig[ib] && turns(l.p[ia], l.p[ib], l.p[ic], eps0) {
                continue; // a corner of the loop itself: the cut stays on it
            }
            if before == Along::Loop(g) || after == Along::Loop(g) {
                continue; // along its own loop (a seam): nothing to refine against
            }
            // at the corner of the neighbour that ends here
            let way = l.p[ic] - l.p[ia];
            let mut best: Option<(f64, f64)> = None;
            for t in [before, after] {
                let Along::Loop(t) = t else { continue };
                for &c in &corners[t] {
                    if (l.p[ia] - c).dot(way) >= 0.0 || (l.p[ic] - c).dot(way) <= 0.0 || c.distance(l.p[ib]) > way.norm() + tol {
                        continue;
                    }
                    let (mut a, mut b) = (0.0, 2.0);
                    for _ in 0..50 {
                        let m = (a + b) / 2.0;
                        let q = at(m);
                        if (ev(l.face, q) - c).dot(way) < 0.0 { a = m } else { b = m }
                    }
                    let (s, q) = ((a + b) / 2.0, at((a + b) / 2.0));
                    let d = ev(l.face, q).distance(c);
                    if d <= tol && best.is_none_or(|b| d < b.0) {
                        best = Some((d, s));
                    }
                }
            }
            if let Some((_, s)) = best {
                if (s - 1.0).abs() >= 1e-9 {
                    let q = at(s);
                    out.push((if s < 1.0 { ia } else { ib }, if s < 1.0 { s } else { s - 1.0 }, q, ev(l.face, q), before, after));
                }
                continue;
            }
            let (target, want_first, thr) = match (before, after) {
                (Along::Loop(t), _) => (t, false, 3.0 * run_gap(ia, n - 1)),
                (_, Along::Loop(t)) => (t, true, 3.0 * run_gap(k, 1)),
                _ => continue,
            };
            let thr = thr.max(1e-10 * diag).min(tol);
            let mut near = |s: f64| {
                let q = at(s);
                let p = ev(l.face, q);
                grid.near(p, tol, &mut found);
                let l2 = &loops[target];
                found.iter().filter(|x| x.0 as usize == target)
                    .map(|x| to_segment(p, l2.p[x.1 as usize], l2.p[(x.1 as usize + 1) % l2.p.len()]).0)
                    .fold(f64::INFINITY, f64::min) <= thr
            };
            let (mut a, mut b) = (0.0, 2.0);
            if near(a) == want_first || near(b) != want_first {
                continue;
            }
            for _ in 0..40 {
                let m = (a + b) / 2.0;
                if near(m) == want_first { b = m } else { a = m }
            }
            let s: f64 = if want_first { b } else { a };
            if (s - 1.0).abs() < 1e-9 {
                continue;
            }
            let q = at(s);
            out.push((if s < 1.0 { ia } else { ib }, if s < 1.0 { s } else { s - 1.0 }, q, ev(l.face, q), before, after));
        }
        out
    });
    for (l, mut new) in loops.iter_mut().zip(cuts) {
        // from the end of the loop, so that the numbers stay right
        new.sort_by(|x, y| (y.0, y.1).partial_cmp(&(x.0, x.1)).unwrap_or(std::cmp::Ordering::Equal));
        for (seg, _t, q, p, before, after) in new {
            let j = seg + 1;
            l.u.insert(j, q);
            l.p.insert(j, p);
            l.orig.insert(j, true);
            l.lab.insert(j, after);
            l.lab[seg] = before;
            let g = l.gap[seg];
            l.gap.insert(j, g);
        }
    }
    // a neighbour whose run starts and ends at one corner (a band closed round its seam, against a ring whose seam is elsewhere):
    // cut there too
    let mut split: Vec<Vec<bool>> = loops.iter().map(|l| vec![false; l.p.len()]).collect();
    let mut more: Vec<(usize, Vec3, usize)> = Vec::new();
    for (g2, l) in loops.iter().enumerate() {
        let n = l.p.len();
        for k in 0..n {
            let (a, b) = (l.lab[(k + n - 1) % n], l.lab[k]);
            if a != b && turns(l.p[(k + n - 1) % n], l.p[k], l.p[(k + 1) % n], eps0) {
                more.extend([a, b].iter().filter_map(|&x| match x { Along::Loop(g) if g != g2 => Some((g, l.p[k], g2)), _ => None }));
            }
        }
    }
    for (g, c, g2) in more {
        let l = &mut loops[g];
        let n = l.p.len();
        if (0..n).any(|k| (split[g][k] || l.lab[(k + n - 1) % n] != l.lab[k]) && l.p[k].distance(c) <= tol) {
            continue;
        }
        let near = (0..n).filter(|&k| l.lab[k] == Along::Loop(g2)).map(|k| (to_segment(c, l.p[k], l.p[(k + 1) % n]), k))
            .min_by(|x, y| x.0.0.total_cmp(&y.0.0));
        let Some(((_, t), k)) = near.filter(|x| x.0.0 <= tol) else { continue };
        if t <= 1e-9 || t >= 1.0 - 1e-9 {
            let k = (k + usize::from(t > 0.5)) % n;
            split[g][k] = true;
            l.orig[k] = true;
            continue;
        }
        let (q0, q1, way) = (l.u[k], l.u[(k + 1) % n], l.p[(k + 1) % n] - l.p[k]);
        let (mut a, mut b) = (0.0, 1.0);
        for _ in 0..50 {
            let m = (a + b) / 2.0;
            if (ev(l.face, lerp(q0, q1, m)) - c).dot(way) < 0.0 { a = m } else { b = m }
        }
        let q = lerp(q0, q1, (a + b) / 2.0);
        l.u.insert(k + 1, q);
        l.p.insert(k + 1, ev(l.face, q));
        l.orig.insert(k + 1, true);
        let (x, y) = (l.lab[k], l.gap[k]);
        l.lab.insert(k + 1, x);
        l.gap.insert(k + 1, y);
        split[g].insert(k + 1, true);
    }
    // loops along one neighbour all the way round: both start at the same point
    for g in 0..loops.len() {
        let Along::Loop(g2) = loops[g].lab[0] else { continue };
        if g2 <= g || split[g].contains(&true) || split[g2].contains(&true) || !all_the_same(&loops[g].lab) || loops[g2].lab[0] != Along::Loop(g) || !all_the_same(&loops[g2].lab) {
            continue;
        }
        let p0 = loops[g].p[0];
        loops[g].orig[0] = true;
        let l = &mut loops[g2];
        let n = l.p.len();
        let (mut best, mut k2, mut t) = (f64::INFINITY, 0, 0.0);
        for k in 0..n {
            let (d, x) = to_segment(p0, l.p[k], l.p[(k + 1) % n]);
            if d < best {
                (best, k2, t) = (d, k, x);
            }
        }
        let start = if 1e-9 < t && t < 1.0 - 1e-9 {
            let q = lerp(l.u[k2], l.u[(k2 + 1) % n], t);
            l.u.insert(k2 + 1, q);
            l.p.insert(k2 + 1, ev(l.face, q));
            l.orig.insert(k2 + 1, true);
            let (a, b) = (l.lab[k2], l.gap[k2]);
            l.lab.insert(k2 + 1, a);
            l.gap.insert(k2 + 1, b);
            k2 + 1
        } else {
            let s = (k2 + usize::from(t >= 0.5)) % n;
            l.orig[s] = true;
            s
        };
        l.u.rotate_left(start);
        l.p.rotate_left(start);
        l.orig.rotate_left(start);
        l.lab.rotate_left(start);
        l.gap.rotate_left(start);
    }
    // runs, and their ends merged into vertices
    let mut runs: Vec<Run> = Vec::new();
    let mut by_loop: Vec<Vec<usize>> = vec![Vec::new(); loops.len()];
    for (g, l) in loops.iter().enumerate() {
        let n = l.p.len();
        let cuts: Vec<usize> = (0..n).filter(|&k| l.lab[(k + n - 1) % n] != l.lab[k] || split[g].get(k) == Some(&true)).collect();
        let spans: Vec<(usize, usize)> = if cuts.is_empty() {
            vec![(0, n)]
        } else {
            cuts.iter().enumerate().map(|(i, &c)| (c, match (cuts[(i + 1) % cuts.len()] + n - c) % n { 0 => n, m => m })).collect()
        };
        for (start, count) in spans {
            let at = |j: usize| (start + j) % n;
            by_loop[g].push(runs.len());
            runs.push(Run {
                of: g, lab: l.lab[start], u: (0..=count).map(|j| l.u[at(j)]).collect(), p: (0..=count).map(|j| l.p[at(j)]).collect(),
                orig: (0..=count).map(|j| l.orig[at(j)]).collect(), v0: 0, v1: 0,
            });
        }
    }
    let mut sums: Vec<(Vec3, f64)> = Vec::new();
    let mut vgrid: Grid<u32> = Grid::new(tol.max(1e-12) * 2.0);
    let mut found = Vec::new();
    for r in runs.iter_mut() {
        for end in 0..2 {
            let p = if end == 0 { r.p[0] } else { r.p[r.p.len() - 1] };
            vgrid.near(p, tol, &mut found);
            let v = match found.iter().map(|&v| v as usize).find(|&v| (sums[v].0 / sums[v].1).distance(p) <= tol) {
                Some(v) => {
                    sums[v].0 = sums[v].0 + p;
                    sums[v].1 += 1.0;
                    v
                }
                None => {
                    sums.push((p, 1.0));
                    vgrid.add(sums.len() as u32 - 1, p, p);
                    sums.len() - 1
                }
            };
            if end == 0 { r.v0 = v } else { r.v1 = v }
        }
    }
    let vertices: Vec<Vec3> = sums.iter().map(|s| s.0 / s.1).collect();
    // pair the runs into shared edges
    let mut partner: Vec<Option<usize>> = vec![None; runs.len()];
    let mut same = vec![false; runs.len()];
    let ends = |r: &Run| (r.v0.min(r.v1), r.v0.max(r.v1));
    let nearest = |p: Vec3, q: &[Vec3]| {
        let mut best = (f64::INFINITY, 0);
        for k in 0..q.len() - 1 {
            let d = to_segment(p, q[k], q[k + 1]).0;
            if d < best.0 {
                best = (d, k);
            }
        }
        best
    };
    for i in 0..runs.len() {
        let r = &runs[i];
        let Along::Loop(other) = r.lab else { continue };
        if partner[i].is_some() {
            continue;
        }
        let k = ((r.p.len() - 1) / 2).min(r.p.len() - 2);
        let (pm, dm) = (r.p[k], r.p[k + 1] - r.p[k]);
        let mut best: Option<(f64, usize, usize)> = None;
        for &j in &by_loop[other] {
            let q = &runs[j];
            if j == i || partner[j].is_some() || q.lab != Along::Loop(r.of) || ends(q) != ends(r) {
                continue;
            }
            let (d, k) = nearest(pm, &q.p);
            if d <= 2.0 * tol + 2.0 * h && best.is_none_or(|b| d < b.0) {
                best = Some((d, j, k));
            }
        }
        if let Some((_, j, k)) = best {
            partner[i] = Some(j);
            partner[j] = Some(i);
            let sd = dm.dot(runs[j].p[k + 1] - runs[j].p[k]) > 0.0;
            same[i] = sd;
            same[j] = sd;
        }
    }
    // edges and their uses
    let eps = (tol * 0.05).min(h * 0.05).max(1e-9 * diag);
    let uv_of = |r: &Run| -> Vec<Uv> { (0..r.u.len()).filter(|&j| j == 0 || j + 1 == r.u.len() || r.orig[j]).map(|j| r.u[j]).collect() };
    let mut edges = Vec::new();
    let mut uses: Vec<Option<Use>> = vec![None; runs.len()];
    let mut free = 0;
    for i in 0..runs.len() {
        if uses[i].is_some() {
            continue;
        }
        let r = &runs[i];
        if r.lab == Along::Point {
            uses[i] = Some(Use { vertex: true, index: r.v0, forward: true, uv: uv_of(r) });
            continue;
        }
        let mut p = r.p.clone();
        let last = p.len() - 1;
        p[0] = vertices[r.v0];
        p[last] = vertices[r.v1];
        edges.push((thinned(&p, eps), r.v0, r.v1));
        let index = edges.len() - 1;
        uses[i] = Some(Use { vertex: false, index, forward: true, uv: uv_of(r) });
        match partner[i] {
            Some(j) => {
                let mut uv = uv_of(&runs[j]);
                if !same[i] {
                    uv.reverse();
                }
                uses[j] = Some(Use { vertex: false, index, forward: same[i], uv });
            }
            None => free += 1,
        }
    }
    // faces
    let mut out: Vec<Option<Face>> = faces.iter().map(|f| (!f.1.is_empty()).then(|| Face { flip: false, loops: Vec::new() })).collect();
    let closed = !edges.is_empty() && runs.iter().zip(&partner).all(|(r, p)| p.is_some() || r.lab == Along::Point);
    let mut beside: BTreeMap<usize, Vec<(usize, bool)>> = BTreeMap::new();
    for (i, p) in partner.iter().enumerate() {
        let Some(j) = p else { continue };
        let (a, b) = (loops[runs[i].of].face, loops[runs[*j].of].face);
        if a != b {
            beside.entry(a).or_default().push((b, same[i]));
        }
    }
    // (the loops are in the faces' order, each face's in its own)
    debug_assert!(loops.windows(2).all(|w| (w[0].face, w[0].index) < (w[1].face, w[1].index)));
    for (l, r) in loops.iter().zip(&by_loop) {
        if let Some(f) = &mut out[l.face] {
            f.loops.push(r.iter().filter_map(|&i| uses[i].take()).collect());
        }
    }
    // neighbours alike (a shared edge runs both ways), closed shells outwards
    let mut flip: Vec<Option<bool>> = vec![None; faces.len()];
    for s in 0..faces.len() {
        if out[s].is_none() || flip[s].is_some() {
            continue;
        }
        flip[s] = Some(false);
        let (mut part, mut todo) = (vec![s], vec![s]);
        while let Some(f) = todo.pop() {
            for &(g, sd) in beside.get(&f).into_iter().flatten() {
                if flip[g].is_none() {
                    flip[g] = Some(flip[f].unwrap_or(false) ^ sd);
                    part.push(g);
                    todo.push(g);
                }
            }
        }
        if part.iter().filter(|&&c| flip[c] == Some(true)).count() * 2 > part.len() {
            part.iter().for_each(|&c| flip[c] = flip[c].map(|x| !x));
        }
    }
    if closed {
        let mut samples: Vec<(Vec3, Vec3)> = Vec::new();
        for (f, (s, l)) in faces.iter().enumerate() {
            let l: Vec<Vec<Uv>> = l.iter().map(|l| clean(l)).collect();
            let sign = if flip[f] == Some(true) { -1.0 } else { 1.0 };
            samples.extend(inside_samples(&l).into_iter().map(|q| s.point_normal(q.0, q.1)).map(|(p, n)| (p, n * sign)));
        }
        let mut votes = 0;
        for d in [(1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (-1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, -1.0)].map(|d| Vec3::new(d.0, d.1, d.2)) {
            let mut best: Option<(f64, Vec3)> = None;
            for (p, n) in &samples {
                if best.is_none_or(|b| p.dot(d) > b.0) {
                    best = Some((p.dot(d), *n));
                }
            }
            if let Some((_, n)) = best {
                votes += if n.dot(d) >= 0.0 { 1 } else { -1 };
            }
        }
        if votes < 0 {
            flip.iter_mut().for_each(|f| *f = f.map(|x| !x));
        }
    }
    for (f, x) in out.iter_mut().zip(flip) {
        if let Some(f) = f {
            f.flip = x.unwrap_or(false);
        }
    }
    Topology { vertices, edges, faces: out, closed, free }
}

fn inside(p: Uv, l: &[Uv]) -> bool {
    let mut c = false;
    for i in 0..l.len() {
        let (a, b) = (l[i], l[(i + 1) % l.len()]);
        if (a.1 > p.1) != (b.1 > p.1) && p.0 < (b.0 - a.0) * (p.1 - a.1) / (b.1 - a.1) + a.0 {
            c = !c;
        }
    }
    c
}

/// Points inside the outer loop and outside the holes, on a grid.
fn inside_samples(l: &[Vec<Uv>]) -> Vec<Uv> {
    let Some(outer) = l.first().filter(|o| o.len() >= 3) else { return Vec::new() };
    let (mut a, mut b) = (outer[0], outer[0]);
    for p in outer {
        a = (a.0.min(p.0), a.1.min(p.1));
        b = (b.0.max(p.0), b.1.max(p.1));
    }
    let n = 9;
    (0..n * n).map(|k| (a.0 + (b.0 - a.0) * ((k / n) as f64 + 0.5) / n as f64, a.1 + (b.1 - a.1) * ((k % n) as f64 + 0.5) / n as f64))
        .filter(|&p| inside(p, outer) && !l[1..].iter().any(|h| h.len() >= 3 && inside(p, h))).collect()
}
