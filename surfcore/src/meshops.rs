// SPDX-License-Identifier: Apache-2.0
//! Triangle mesh operations for the Mesh palette: smoothing, reduction within a deviation, crossing triangles,
//! triangulation of a closed border, and triangles for a point cloud that closes round an object.
//! Plain arrays: points `[f64; 3]`, triangles `[u32; 3]`.

use std::cmp::Ordering;
use std::collections::{BinaryHeap, HashMap, HashSet};

pub type P = [f64; 3];
pub type T = [u32; 3];

fn sub(a: P, b: P) -> P {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}
fn add(a: P, b: P) -> P {
    [a[0] + b[0], a[1] + b[1], a[2] + b[2]]
}
fn mul(a: P, s: f64) -> P {
    [a[0] * s, a[1] * s, a[2] * s]
}
fn dot(a: P, b: P) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}
fn cross(a: P, b: P) -> P {
    [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
}
fn len(a: P) -> f64 {
    dot(a, a).sqrt()
}
fn unit(a: P) -> P {
    let l = len(a);
    if l > 0.0 { mul(a, 1.0 / l) } else { a }
}
fn dist2(a: P, b: P) -> f64 {
    let d = sub(a, b);
    dot(d, d)
}

/// Squared distance of a point from a segment.
fn seg_dist2(p: P, a: P, b: P) -> f64 {
    let d = sub(b, a);
    let l = dot(d, d);
    let t = if l > 0.0 { (dot(sub(p, a), d) / l).clamp(0.0, 1.0) } else { 0.0 };
    dist2(p, add(a, mul(d, t)))
}

/// Squared distance of a point from a triangle.
pub fn tri_dist2(p: P, a: P, b: P, c: P) -> f64 {
    let n = cross(sub(b, a), sub(c, a));
    let nn = dot(n, n);
    if nn > 0.0 {
        let inside = dot(cross(sub(b, a), sub(p, a)), n) >= 0.0
            && dot(cross(sub(c, b), sub(p, b)), n) >= 0.0
            && dot(cross(sub(a, c), sub(p, c)), n) >= 0.0;
        if inside {
            let h = dot(sub(p, a), n);
            return h * h / nn;
        }
    }
    seg_dist2(p, a, b).min(seg_dist2(p, b, c)).min(seg_dist2(p, c, a))
}

fn neighbours(n: usize, tris: &[T]) -> Vec<Vec<u32>> {
    let mut nb: Vec<Vec<u32>> = vec![Vec::new(); n];
    for t in tris {
        for k in 0..3 {
            let (a, b) = (t[k], t[(k + 1) % 3]);
            if a == b {
                continue;
            }
            if !nb[a as usize].contains(&b) {
                nb[a as usize].push(b);
            }
            if !nb[b as usize].contains(&a) {
                nb[b as usize].push(a);
            }
        }
    }
    nb
}

/// Alias' Mesh Smooth. `radius` 0: every vertex goes to the mean of its neighbours. Else a bilateral filter: every
/// vertex moves along its normal (the mean of its triangles' unit normals) by the mean height of the vertices within
/// the radius that are connected to it, weighted exp(-d^2 / 2 r^2) exp(-h^2 / 2 s^2), s the spread of the heights.
/// Vertices with `fixed` stay. `limit` > 0 (Alias' Restrict): the smoothing stops where the greatest movement from the
/// start reaches it. Returns the points and the iterations done.
pub fn smooth(points: &[P], tris: &[T], iterations: usize, radius: f64, fixed: &[bool], limit: f64) -> (Vec<P>, usize) {
    let n = points.len();
    let nb = neighbours(n, tris);
    let start = points.to_vec();
    let mut v = points.to_vec();
    let mut mark = vec![u32::MAX; n];
    let mut ball: Vec<u32> = Vec::new();
    for it in 0..iterations {
        let mut w = v.clone();
        if radius <= 0.0 {
            for i in 0..n {
                if fixed[i] || nb[i].is_empty() {
                    continue;
                }
                let mut s = [0.0; 3];
                for &j in &nb[i] {
                    s = add(s, v[j as usize]);
                }
                w[i] = mul(s, 1.0 / nb[i].len() as f64);
            }
        } else {
            let mut nrm = vec![[0.0; 3]; n];
            for t in tris {
                let [a, b, c] = [v[t[0] as usize], v[t[1] as usize], v[t[2] as usize]];
                let u = unit(cross(sub(b, a), sub(c, a)));
                for &k in t {
                    nrm[k as usize] = add(nrm[k as usize], u);
                }
            }
            for i in 0..n {
                if fixed[i] || nb[i].is_empty() {
                    continue;
                }
                let (p, m) = (v[i], unit(nrm[i]));
                // the vertices within the radius reached over edges inside it
                ball.clear();
                ball.push(i as u32);
                mark[i] = i as u32;
                let mut at = 0;
                while at < ball.len() {
                    for &j in &nb[ball[at] as usize] {
                        if mark[j as usize] != i as u32 && dist2(v[j as usize], p) <= radius * radius {
                            mark[j as usize] = i as u32;
                            ball.push(j);
                        }
                    }
                    at += 1;
                }
                let k = ball.len() - 1;
                if k == 0 {
                    continue;
                }
                let hs: Vec<(f64, f64)> =
                    ball[1..].iter().map(|&j| sub(v[j as usize], p)).map(|d| (dot(d, m), dot(d, d))).collect();
                let mean = hs.iter().map(|h| h.0).sum::<f64>() / k as f64;
                let var = hs.iter().map(|h| (h.0 - mean) * (h.0 - mean)).sum::<f64>() / k as f64;
                let flat = var.sqrt() <= 1e-12 * radius;
                let (mut sw, mut sh) = (0.0, 0.0);
                for (h, d2) in hs {
                    let mut g = (-d2 / (2.0 * radius * radius)).exp();
                    if !flat {
                        g *= (-h * h / (2.0 * var)).exp();
                    }
                    sw += g;
                    sh += g * h;
                }
                if sw > 0.0 {
                    w[i] = add(p, mul(m, sh / sw));
                }
            }
            mark.iter_mut().for_each(|x| *x = u32::MAX);
        }
        if limit > 0.0 && (0..n).any(|i| dist2(w[i], start[i]) > limit * limit) {
            // the share of this step that keeps every vertex within the limit
            let mut share = 1.0f64;
            for i in 0..n {
                let (a, d) = (sub(v[i], start[i]), sub(w[i], v[i]));
                let (qa, qb, qc) = (dot(d, d), dot(a, d), dot(a, a) - limit * limit);
                if qa > 0.0 && dist2(w[i], start[i]) > limit * limit {
                    share = share.min(((-qb + (qb * qb - qa * qc).max(0.0).sqrt()) / qa).clamp(0.0, 1.0));
                }
            }
            for i in 0..n {
                v[i] = add(v[i], mul(sub(w[i], v[i]), share));
            }
            return (v, it + 1);
        }
        v = w;
    }
    (v, iterations)
}

struct Job {
    key: f64,
    v: u32,
    w: u32,
    stamp: u32,
}
impl PartialEq for Job {
    fn eq(&self, o: &Self) -> bool {
        self.cmp(o) == Ordering::Equal
    }
}
impl Eq for Job {}
impl PartialOrd for Job {
    fn partial_cmp(&self, o: &Self) -> Option<Ordering> {
        Some(self.cmp(o))
    }
}
impl Ord for Job {
    fn cmp(&self, o: &Self) -> Ordering {
        o.key.total_cmp(&self.key).then(o.v.cmp(&self.v)).then(o.w.cmp(&self.w))
    }
}

fn ekey(a: u32, b: u32) -> (u32, u32) {
    (a.min(b), a.max(b))
}

/// The share of a new triangle's longest side (over the mesh's diagonal) in the cost of taking a vertex out; the rest is how
/// far the triangles' normals turn (1 - cos). Fitted to Alias' four recorded results.
const LONG_SIDE: f64 = 0.009;

/// Costs closer than 1 / KEY are equal.
const KEY: f64 = 1e7;

struct Reducer<'a> {
    p: &'a [P],
    tris: Vec<T>,
    alive: Vec<bool>,
    vt: Vec<Vec<u32>>,
    /// per triangle: the removed vertices nearest to it
    held: Vec<Vec<u32>>,
    /// vertices that stay: on a border, or where the mesh is no surface
    fixed: Vec<bool>,
    scale: f64,
}

impl Reducer<'_> {
    fn ring(&self, v: u32) -> Vec<u32> {
        let mut r: Vec<u32> = self.vt[v as usize].iter().flat_map(|&t| self.tris[t as usize]).filter(|&x| x != v).collect();
        r.sort_unstable();
        r.dedup();
        r
    }

    /// The cost of moving v onto its neighbour w, when that is possible and costs less than `most`.
    fn cost(&self, v: u32, w: u32, ring: &[u32], most: f64) -> Option<f64> {
        let p = self.p;
        let star = &self.vt[v as usize];
        let (mut turn, mut long, mut shared) = (0.0f64, 0.0f64, 0);
        for &t in star {
            let q = self.tris[t as usize];
            if q.contains(&w) {
                shared += 1;
                continue;
            }
            let old = q.map(|x| p[x as usize]);
            let new = q.map(|x| p[if x == v { w } else { x } as usize]);
            let no = cross(sub(old[1], old[0]), sub(old[2], old[0]));
            let nn = cross(sub(new[1], new[0]), sub(new[2], new[0]));
            let longest = dist2(new[0], new[1]).max(dist2(new[1], new[2])).max(dist2(new[2], new[0]));
            let area = len(nn);
            let c = dot(no, nn) / (len(no) * area).max(1e-300);
            if area <= 1e-6 * longest || c <= 0.2 {
                return None;
            }
            turn = turn.max(1.0 - c);
            long = long.max(longest);
        }
        let key = ((turn + LONG_SIDE * long.sqrt() / self.scale) * KEY).round();
        if shared != 2 || star.len() < 3 || key >= most {
            return None;
        }
        // v and w may have no other common neighbours than the shared triangles' third corners
        let of_w = self.ring(w);
        if ring.iter().filter(|x| of_w.binary_search(x).is_ok()).count() != 2 {
            return None;
        }
        Some(key)
    }

    /// The triangles round v after moving it onto w.
    fn fan(&self, v: u32, w: u32) -> Vec<[P; 3]> {
        let star = self.vt[v as usize].iter().map(|&t| self.tris[t as usize]);
        star.filter(|q| !q.contains(&w)).map(|q| q.map(|x| self.p[if x == v { w } else { x } as usize])).collect()
    }

    /// The greatest distance of v and of the vertices taken out before it from the triangles `fan`.
    fn off(&self, v: u32, fan: &[[P; 3]]) -> f64 {
        let mut e = 0.0f64;
        for &x in self.vt[v as usize].iter().flat_map(|&t| &self.held[t as usize]).chain([&v]) {
            let q = self.p[x as usize];
            e = e.max(fan.iter().map(|f| tri_dist2(q, f[0], f[1], f[2])).fold(f64::INFINITY, f64::min));
        }
        e.sqrt()
    }

    fn best(&self, v: u32, stamp: u32) -> Option<Job> {
        if self.fixed[v as usize] || self.vt[v as usize].is_empty() {
            return None;
        }
        let ring = self.ring(v);
        let mut job: Option<Job> = None;
        for &w in &ring {
            // (equal cost: the first vertex, whatever the rounding)
            if let Some(key) = self.cost(v, w, &ring, job.as_ref().map_or(f64::INFINITY, |j| j.key)) {
                job = Some(Job { key, v, w, stamp });
            }
        }
        job
    }
}

/// Fewer triangles, as Alias' Mesh Reduce: vertices are moved onto a neighbour one at a time (and so removed; the others
/// stay where they are), the one that changes the mesh least first, until `target` vertices are left (0: no such end) or
/// the next one would leave a removed vertex farther than `tol` from the mesh (0: no limit). The vertices of borders stay.
/// Returns the triangles (old vertex numbers) and the greatest distance of a removed vertex.
pub fn reduce(points: &[P], tris: &[T], tol: f64, target: usize) -> (Vec<T>, f64) {
    let n = points.len();
    let mut vt: Vec<Vec<u32>> = vec![Vec::new(); n];
    let mut uses: HashMap<(u32, u32), u32> = HashMap::with_capacity(tris.len() * 2);
    let (mut lo, mut hi) = ([f64::INFINITY; 3], [f64::NEG_INFINITY; 3]);
    for (i, t) in tris.iter().enumerate() {
        for k in 0..3 {
            vt[t[k] as usize].push(i as u32);
            *uses.entry(ekey(t[k], t[(k + 1) % 3])).or_insert(0) += 1;
            for c in 0..3 {
                lo[c] = lo[c].min(points[t[k] as usize][c]);
                hi[c] = hi[c].max(points[t[k] as usize][c]);
            }
        }
    }
    let mut fixed = vec![false; n];
    for (&(a, b), &c) in &uses {
        if c != 2 || a == b {
            fixed[a as usize] = true;
            fixed[b as usize] = true;
        }
    }
    let mut left = vt.iter().filter(|x| !x.is_empty()).count();
    let mut r = Reducer {
        p: points,
        tris: tris.to_vec(),
        alive: vec![true; tris.len()],
        vt,
        held: vec![Vec::new(); tris.len()],
        fixed: Vec::new(),
        scale: if tris.is_empty() { 1.0 } else { len(sub(hi, lo)).max(1e-300) },
    };
    for (v, f) in fixed.iter_mut().enumerate() {
        *f |= r.ring(v as u32).len() != r.vt[v].len(); // several fans at one vertex
    }
    r.fixed = fixed;
    let mut stamp = vec![0u32; n];
    let mut heap: BinaryHeap<Job> = (0..n as u32).filter_map(|v| r.best(v, 0)).collect();
    let mut most = 0.0f64;
    while left > target {
        let Some(j) = heap.pop() else { break };
        let (v, w) = (j.v, j.w);
        if j.stamp != stamp[v as usize] {
            continue;
        }
        if r.cost(v, w, &r.ring(v), f64::INFINITY).is_none() {
            continue; // (the mesh beyond w has changed)
        }
        let e = r.off(v, &r.fan(v, w));
        if tol > 0.0 && e > tol {
            break;
        }
        most = most.max(e);
        left -= 1;
        let star = std::mem::take(&mut r.vt[v as usize]);
        let mut loose = vec![v];
        let mut fan = Vec::new();
        for &t in &star {
            loose.append(&mut r.held[t as usize]);
            if r.tris[t as usize].contains(&w) {
                r.alive[t as usize] = false;
                for x in r.tris[t as usize] {
                    if x != v {
                        r.vt[x as usize].retain(|&y| y != t);
                    }
                }
            } else {
                for x in r.tris[t as usize].iter_mut() {
                    if *x == v {
                        *x = w;
                    }
                }
                r.vt[w as usize].push(t);
                fan.push(t);
            }
        }
        for x in loose {
            let near = fan.iter().map(|&t| {
                let q = r.tris[t as usize];
                (tri_dist2(points[x as usize], points[q[0] as usize], points[q[1] as usize], points[q[2] as usize]), t)
            });
            if let Some((_, t)) = near.min_by(|a, b| a.0.total_cmp(&b.0)) {
                r.held[t as usize].push(x);
            }
        }
        for x in r.ring(w).into_iter().chain([w]) {
            stamp[x as usize] += 1;
            if let Some(job) = r.best(x, stamp[x as usize]) {
                heap.push(job);
            }
        }
    }
    let out = r.tris.iter().zip(&r.alive).filter(|(_, &a)| a).map(|(t, _)| *t).collect();
    (out, most)
}

// ------------------------------------------------------------------------------------------ crossing triangles

/// A node: its box, and (first, count | LEAF) or (left child, right child).
pub(crate) struct Bvh {
    nodes: Vec<(P, P, u32, u32)>,
    order: Vec<u32>,
}
const LEAF: u32 = 1 << 31;

impl Bvh {
    pub(crate) fn new(boxes: &[(P, P)]) -> Bvh {
        let mut b = Bvh { nodes: Vec::new(), order: (0..boxes.len() as u32).collect() };
        if !boxes.is_empty() {
            let mut order = std::mem::take(&mut b.order);
            b.split(boxes, &mut order, 0);
            b.order = order;
        }
        b
    }
    fn split(&mut self, boxes: &[(P, P)], idx: &mut [u32], first: u32) -> u32 {
        let (mut lo, mut hi) = ([f64::INFINITY; 3], [f64::NEG_INFINITY; 3]);
        for &i in idx.iter() {
            for k in 0..3 {
                lo[k] = lo[k].min(boxes[i as usize].0[k]);
                hi[k] = hi[k].max(boxes[i as usize].1[k]);
            }
        }
        let me = self.nodes.len();
        self.nodes.push((lo, hi, first, idx.len() as u32 | LEAF));
        if idx.len() > 6 {
            let ax = (0..3).max_by(|&a, &b| (hi[a] - lo[a]).total_cmp(&(hi[b] - lo[b]))).unwrap();
            let mid = idx.len() / 2;
            let c = |i: u32| boxes[i as usize].0[ax] + boxes[i as usize].1[ax];
            idx.select_nth_unstable_by(mid, |&a, &b| c(a).total_cmp(&c(b)));
            let (l, r) = idx.split_at_mut(mid);
            let a = self.split(boxes, l, first);
            let b = self.split(boxes, r, first + mid as u32);
            self.nodes[me].2 = a;
            self.nodes[me].3 = b;
        }
        me as u32
    }
    /// Whether `hit` is true of any item whose box the ray from o along d passes.
    pub(crate) fn ray_any(&self, o: P, d: P, hit: impl Fn(u32) -> bool) -> bool {
        let inv = d.map(|x| 1.0 / x);
        let mut stack = [0u32; 64]; // (the tree halves its items: never deeper than 32)
        let mut n = usize::from(!self.nodes.is_empty());
        while n > 0 {
            n -= 1;
            let (lo, hi, a, c) = &self.nodes[stack[n] as usize];
            let (mut t0, mut t1) = (0.0f64, f64::INFINITY);
            for k in 0..3 {
                if d[k] == 0.0 {
                    // (along the box's sides: between them or not)
                    if o[k] < lo[k] || o[k] > hi[k] {
                        t1 = -1.0;
                    }
                    continue;
                }
                let (x, y) = ((lo[k] - o[k]) * inv[k], (hi[k] - o[k]) * inv[k]);
                t0 = t0.max(x.min(y));
                t1 = t1.min(x.max(y));
            }
            if t1 < 0.0 || t0 > t1 * (1.0 + 1e-12) {
                continue;
            }
            if c & LEAF != 0 {
                if self.order[*a as usize..(*a + (c & !LEAF)) as usize].iter().any(|&i| hit(i)) {
                    return true;
                }
            } else {
                stack[n] = *a;
                stack[n + 1] = *c;
                n += 2;
            }
        }
        false
    }
    /// Every item whose box is nearer to p than what `look` returned last (a squared distance), the nearer boxes first.
    fn nearest(&self, p: P, mut look: impl FnMut(u32) -> f64) {
        if self.nodes.is_empty() {
            return;
        }
        let gap = |i: u32| {
            let (lo, hi, _, _) = &self.nodes[i as usize];
            (0..3).map(|k| (lo[k] - p[k]).max(p[k] - hi[k]).max(0.0).powi(2)).sum::<f64>()
        };
        let mut best = f64::INFINITY;
        let mut stack = [(0.0f64, 0u32); 64];
        stack[0] = (gap(0), 0);
        let mut n = 1;
        while n > 0 {
            n -= 1;
            let (d, i) = stack[n];
            if d > best {
                continue;
            }
            let (_, _, a, c) = &self.nodes[i as usize];
            if c & LEAF != 0 {
                for &j in &self.order[*a as usize..(*a + (c & !LEAF)) as usize] {
                    best = look(j);
                }
            } else {
                let (x, y) = ((gap(*a), *a), (gap(*c), *c));
                let (near, far) = if x.0 <= y.0 { (x, y) } else { (y, x) };
                stack[n] = far;
                stack[n + 1] = near;
                n += 2;
            }
        }
    }
    fn query(&self, b: &(P, P), out: &mut Vec<u32>) {
        if self.nodes.is_empty() {
            return;
        }
        let mut stack = vec![0u32];
        while let Some(i) = stack.pop() {
            let (lo, hi, a, c) = &self.nodes[i as usize];
            if (0..3).any(|k| lo[k] > b.1[k] || hi[k] < b.0[k]) {
                continue;
            }
            if c & LEAF != 0 {
                out.extend_from_slice(&self.order[*a as usize..(*a + (c & !LEAF)) as usize]);
            } else {
                stack.push(*a);
                stack.push(*c);
            }
        }
    }
}

/// The point of segment a-b nearest to p.
fn seg_closest(p: P, a: P, b: P) -> P {
    let d = sub(b, a);
    let l = dot(d, d);
    add(a, mul(d, if l > 0.0 { (dot(sub(p, a), d) / l).clamp(0.0, 1.0) } else { 0.0 }))
}

/// The point of a triangle nearest to p (one without an area: of its sides).
fn tri_closest(p: P, a: P, b: P, c: P) -> P {
    let n = cross(sub(b, a), sub(c, a));
    let nn = dot(n, n);
    if nn > 0.0
        && dot(cross(sub(b, a), sub(p, a)), n) >= 0.0
        && dot(cross(sub(c, b), sub(p, b)), n) >= 0.0
        && dot(cross(sub(a, c), sub(p, c)), n) >= 0.0
    {
        return sub(p, mul(n, dot(sub(p, a), n) / nn));
    }
    let (q, r, s) = (seg_closest(p, a, b), seg_closest(p, b, c), seg_closest(p, c, a));
    let (x, y, z) = (dist2(p, q), dist2(p, r), dist2(p, s));
    if x <= y && x <= z { q } else if y <= z { r } else { s }
}

/// Triangles kept for many questions: the nearest place, the first one a ray meets.
pub struct MeshTree {
    points: Vec<P>,
    tris: Vec<T>,
    tree: Bvh,
}

/// No triangle.
pub const NONE: u32 = u32::MAX;

impl MeshTree {
    pub fn new(points: Vec<P>, tris: Vec<T>) -> MeshTree {
        let boxes: Vec<(P, P)> = tris
            .iter()
            .map(|t| {
                let q = t.map(|i| points[i as usize]);
                let f = |m: fn(f64, f64) -> f64| [0, 1, 2].map(|k| m(m(q[0][k], q[1][k]), q[2][k]));
                (f(f64::min), f(f64::max))
            })
            .collect();
        let tree = Bvh::new(&boxes);
        MeshTree { points, tris, tree }
    }
    fn corners(&self, i: u32) -> [P; 3] {
        self.tris[i as usize].map(|k| self.points[k as usize])
    }
    /// The nearest place to every point and its triangle (of several exactly as near the first one; NONE: no triangles).
    pub fn nearest(&self, at: &[P]) -> Vec<(P, u32)> {
        crate::par::map_if(at.len() > 200, at, 256, |&p| {
            let mut best = (f64::INFINITY, p, NONE);
            self.tree.nearest(p, |i| {
                let [a, b, c] = self.corners(i);
                let q = tri_closest(p, a, b, c);
                let d = dist2(p, q);
                if d < best.0 || d == best.0 && i < best.2 {
                    best = (d, q, i);
                }
                best.0
            });
            (best.1, best.2)
        })
    }
    /// The first triangle every ray (from, direction) meets within `far` times its direction's length, from either side, and how far
    /// along (in lengths of the direction).
    pub fn rays(&self, rays: &[(P, P)], far: f64) -> Vec<(f64, u32)> {
        crate::par::map_if(rays.len() > 200, rays, 256, |&(o, d)| {
            let best = std::cell::Cell::new((far, NONE));
            self.tree.ray_any(o, d, |i| {
                let [a, b, c] = self.corners(i);
                let (e, f) = (sub(b, a), sub(c, a));
                let h = cross(d, f);
                let det = dot(e, h);
                if det != 0.0 {
                    let s = sub(o, a);
                    let u = dot(s, h) / det;
                    let q = cross(s, e);
                    let v = dot(d, q) / det;
                    let t = dot(f, q) / det;
                    // (a hair over the sides: no ray slips through between two triangles)
                    if u >= -1e-12 && v >= -1e-12 && u + v <= 1.0 + 1e-12 && t >= 0.0 {
                        let (was, j) = best.get();
                        if t < was || t == was && i < j {
                            best.set((t, i));
                        }
                    }
                }
                false
            });
            best.get()
        })
    }
}

/// Whether segment a-b passes through the inside of triangle t (`eps` off its plane and its sides).
fn pierces(a: P, b: P, t: &[P; 3], eps: f64) -> bool {
    let n = unit(cross(sub(t[1], t[0]), sub(t[2], t[0])));
    let (da, db) = (dot(sub(a, t[0]), n), dot(sub(b, t[0]), n));
    if !(da > eps && db < -eps || da < -eps && db > eps) {
        return false;
    }
    let q = add(a, mul(sub(b, a), da / (da - db)));
    (0..3).all(|k| {
        let (u, v) = (t[k], t[(k + 1) % 3]);
        dot(cross(sub(v, u), sub(q, u)), n) > eps * len(sub(v, u))
    })
}

/// Whether two triangles of one plane overlap by more than `eps`.
fn overlap_flat(a: &[P; 3], b: &[P; 3], eps: f64) -> bool {
    let n = unit(cross(sub(a[1], a[0]), sub(a[2], a[0])));
    if b.iter().any(|&p| dot(sub(p, a[0]), n).abs() > eps) {
        return false;
    }
    let range = |q: &[P; 3], ax: P| {
        q.iter().fold((f64::INFINITY, f64::NEG_INFINITY), |m, &p| (m.0.min(dot(p, ax)), m.1.max(dot(p, ax))))
    };
    for (s, t) in [(a, b), (b, a)] {
        for k in 0..3 {
            let ax = unit(cross(n, sub(s[(k + 1) % 3], s[k])));
            let (u, v) = (range(s, ax), range(t, ax));
            if u.1 - v.0 <= eps || v.1 - u.0 <= eps {
                return false;
            }
        }
    }
    true
}

/// Pairs of triangles that cross or lie over each other (triangles that share an edge are not counted: those are folded
/// edges).
pub fn crossing_triangles(points: &[P], tris: &[T]) -> Vec<(u32, u32)> {
    let get = |t: &T| [points[t[0] as usize], points[t[1] as usize], points[t[2] as usize]];
    let boxes: Vec<(P, P)> = tris
        .iter()
        .map(|t| {
            let q = get(t);
            let f = |m: fn(f64, f64) -> f64| [0, 1, 2].map(|k| m(m(q[0][k], q[1][k]), q[2][k]));
            (f(f64::min), f(f64::max))
        })
        .collect();
    let tree = Bvh::new(&boxes);
    let mut out = Vec::new();
    let mut near = Vec::new();
    for (i, t) in tris.iter().enumerate() {
        near.clear();
        tree.query(&boxes[i], &mut near);
        let a = get(t);
        for &j in near.iter().filter(|&&j| j as usize > i) {
            let u = &tris[j as usize];
            let same: Vec<usize> = (0..3).filter(|&k| u.contains(&t[k])).collect();
            if same.len() >= 2 {
                continue;
            }
            let b = get(u);
            let size = len(sub(a[1], a[0])).max(len(sub(a[2], a[0]))).max(len(sub(b[1], b[0]))).max(len(sub(b[2], b[0])));
            let eps = 1e-6 * size;
            let hit = if let Some(&k) = same.first() {
                let m = u.iter().position(|&x| x == t[k]).unwrap();
                pierces(a[(k + 1) % 3], a[(k + 2) % 3], &b, eps) || pierces(b[(m + 1) % 3], b[(m + 2) % 3], &a, eps)
            } else {
                (0..3).any(|k| pierces(a[k], a[(k + 1) % 3], &b, eps) || pierces(b[k], b[(k + 1) % 3], &a, eps))
            };
            if hit || overlap_flat(&a, &b, eps) {
                out.push((i as u32, j));
            }
        }
    }
    out
}

// ------------------------------------------------------------------------------------------ a border closed

/// Triangles between the points of a closed border (in its order) with the least area, whatever its shape in space.
pub fn border_triangles(b: &[P]) -> Vec<T> {
    let n = b.len();
    if n < 3 {
        return Vec::new();
    }
    let area = |i: usize, j: usize, k: usize| 0.5 * len(cross(sub(b[j], b[i]), sub(b[k], b[i])));
    let mut w = vec![0.0f64; n * n];
    let mut s = vec![0usize; n * n];
    for d in 2..n {
        for i in 0..n - d {
            let k = i + d;
            let (mut best, mut at) = (f64::INFINITY, i + 1);
            for m in i + 1..k {
                let c = w[i * n + m] + w[m * n + k] + area(i, m, k);
                if c < best {
                    best = c;
                    at = m;
                }
            }
            w[i * n + k] = best;
            s[i * n + k] = at;
        }
    }
    let mut out = Vec::with_capacity(n - 2);
    let mut stack = vec![(0, n - 1)];
    while let Some((i, k)) = stack.pop() {
        if k < i + 2 {
            continue;
        }
        let m = s[i * n + k];
        out.push([i as u32, m as u32, k as u32]);
        stack.push((i, m));
        stack.push((m, k));
    }
    out
}

// ------------------------------------------------------------------------------------------ a point cloud

/// The `k` nearest points of every point, nearest first (a grid with about two points a cell).
pub fn nearest(points: &[P], k: usize) -> Vec<Vec<u32>> {
    let n = points.len();
    if n < 2 {
        return vec![Vec::new(); n];
    }
    let k = k.min(n - 1);
    let (mut lo, mut hi) = ([f64::INFINITY; 3], [f64::NEG_INFINITY; 3]);
    for p in points {
        for a in 0..3 {
            lo[a] = lo[a].min(p[a]);
            hi[a] = hi[a].max(p[a]);
        }
    }
    let s = sub(hi, lo);
    // a surface's points: about n / 2 cells on the three sides of the box that holds all but the outermost hundredth each way
    // (a few stray points far away must not put all the others into one cell)
    let e = [0, 1, 2].map(|a| {
        let mut x: Vec<f64> = points.iter().map(|p| p[a]).collect();
        let m = n / 100;
        let top = *x.select_nth_unstable_by(n - 1 - m, f64::total_cmp).1;
        top - *x.select_nth_unstable_by(m, f64::total_cmp).1
    });
    let face = (e[0] * e[1] + e[1] * e[2] + e[2] * e[0]).max(1e-300);
    let cell = (2.0 * face / n as f64).sqrt().max(1e-5 * len(s)).max(1e-300);
    let at = |p: P| [0, 1, 2].map(|a| ((p[a] - lo[a]) / cell).floor() as i64);
    let top = at(hi);
    let mut grid: HashMap<[i64; 3], Vec<u32>> = HashMap::new();
    for (i, p) in points.iter().enumerate() {
        grid.entry(at(*p)).or_default().push(i as u32);
    }
    points
        .iter()
        .enumerate()
        .map(|(i, &p)| {
            let c = at(p);
            let mut found: Vec<(f64, u32)> = Vec::new();
            let mut r = 0i64;
            let look = |x: i64, y: i64, z: i64, found: &mut Vec<(f64, u32)>| {
                if let Some(g) = grid.get(&[x, y, z]) {
                    found.extend(g.iter().filter(|&&j| j as usize != i).map(|&j| (dist2(points[j as usize], p), j)));
                }
            };
            loop {
                let lim = [0, 1, 2].map(|a| ((c[a] - r).max(0), (c[a] + r).min(top[a])));
                if (2 * r + 1).pow(3) as usize > 4 * grid.len() {
                    // a cloud far from even: every cell not looked at yet
                    for (q, g) in &grid {
                        if (0..3).any(|a| (q[a] - c[a]).abs() >= r) {
                            found.extend(g.iter().filter(|&&j| j as usize != i).map(|&j| (dist2(points[j as usize], p), j)));
                        }
                    }
                } else {
                    for x in lim[0].0..=lim[0].1 {
                        for y in lim[1].0..=lim[1].1 {
                            if (x - c[0]).abs() == r || (y - c[1]).abs() == r {
                                for z in lim[2].0..=lim[2].1 {
                                    look(x, y, z, &mut found);
                                }
                            } else {
                                for z in [c[2] - r, c[2] + r] {
                                    look(x, y, z, &mut found);
                                }
                            }
                        }
                    }
                }
                found.sort_by(|a, b| a.0.total_cmp(&b.0).then(a.1.cmp(&b.1)));
                found.truncate(k);
                if found.len() == k && found[k - 1].0 <= (r as f64 * cell).powi(2) || (2 * r + 1).pow(3) as usize > 4 * grid.len() {
                    break;
                }
                r += 1;
            }
            found.into_iter().map(|x| x.1).collect()
        })
        .collect()
}

/// The eigenvector of the least eigenvalue of a symmetric 3 x 3 matrix (Jacobi).
fn least_axis(mut a: [[f64; 3]; 3]) -> P {
    let mut v = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]];
    for _ in 0..30 {
        let (mut p, mut q, mut m) = (0, 1, a[0][1].abs());
        for (i, j) in [(0, 2), (1, 2)] {
            if a[i][j].abs() > m {
                (p, q, m) = (i, j, a[i][j].abs());
            }
        }
        if m <= 1e-18 * (a[0][0].abs() + a[1][1].abs() + a[2][2].abs()) {
            break;
        }
        let th = (a[q][q] - a[p][p]) / (2.0 * a[p][q]);
        let t = if th == 0.0 { 1.0 } else { th.signum() / (th.abs() + (th * th + 1.0).sqrt()) };
        let c = 1.0 / (t * t + 1.0).sqrt();
        let s = t * c;
        for row in a.iter_mut() {
            let (x, y) = (row[p], row[q]);
            row[p] = c * x - s * y;
            row[q] = s * x + c * y;
        }
        for k in 0..3 {
            let (x, y) = (a[p][k], a[q][k]);
            a[p][k] = c * x - s * y;
            a[q][k] = s * x + c * y;
        }
        for row in v.iter_mut() {
            let (x, y) = (row[p], row[q]);
            row[p] = c * x - s * y;
            row[q] = s * x + c * y;
        }
    }
    let k = (0..3).min_by(|&i, &j| a[i][i].total_cmp(&a[j][j])).unwrap();
    [v[0][k], v[1][k], v[2][k]]
}

/// Triangles for a point cloud lying on a surface of any shape (a closed object too): round every point the Delaunay
/// triangles of its neighbours seen along the local normal; those that all three corners find come first, then those two
/// find, as long as no edge gets more than two triangles and the triangles round a point stay one fan. No edge longer
/// than `max_edge` (0: no limit). The triangles of each part are turned one way.
pub fn cloud_triangles(points: &[P], max_edge: f64) -> Vec<T> {
    let n = points.len();
    let near = nearest(points, 24);
    let mut votes: HashMap<T, u32> = HashMap::new();
    for i in 0..n {
        let p = points[i];
        let nb: Vec<u32> = near[i].iter().copied().filter(|&j| dist2(points[j as usize], p) > 0.0).collect();
        if nb.len() < 3 {
            continue;
        }
        let m = nb.len().min(12);
        let c = mul(nb[..m].iter().fold(p, |s, &j| add(s, points[j as usize])), 1.0 / (m + 1) as f64);
        let mut a = [[0.0; 3]; 3];
        for q in nb[..m].iter().map(|&j| points[j as usize]).chain([p]) {
            let d = sub(q, c);
            for x in 0..3 {
                for y in 0..3 {
                    a[x][y] += d[x] * d[y];
                }
            }
        }
        let nrm = least_axis(a);
        let ex = unit(if nrm[0].abs() < 0.9 { cross(nrm, [1.0, 0.0, 0.0]) } else { cross(nrm, [0.0, 1.0, 0.0]) });
        let ey = cross(nrm, ex);
        // seen along the normal, distances kept (a point round a bend does not come nearer)
        let q: Vec<[f64; 2]> = nb
            .iter()
            .map(|&j| {
                let d = sub(points[j as usize], p);
                let (x, y) = (dot(d, ex), dot(d, ey));
                let l = (x * x + y * y).sqrt();
                let s = if l > 1e-12 * len(d) { len(d) / l } else { 0.0 };
                [x * s, y * s]
            })
            .collect();
        // the next corner of the fan of Delaunay triangles round p: the greatest angle over the edge p-a
        let next = |from: usize, side: f64| -> Option<usize> {
            let a = q[from];
            let mut best: Option<(f64, usize)> = None;
            for (j, b) in q.iter().enumerate() {
                let turn = side * (a[0] * b[1] - a[1] * b[0]);
                if j == from || turn <= 1e-9 * (a[0].hypot(a[1]) * b[0].hypot(b[1])) {
                    continue;
                }
                let (u, v) = ([-b[0], -b[1]], [a[0] - b[0], a[1] - b[1]]);
                let cosine = (u[0] * v[0] + u[1] * v[1]) / (u[0].hypot(u[1]) * v[0].hypot(v[1])).max(1e-300);
                if best.is_none_or(|x| cosine < x.0) {
                    best = Some((cosine, j));
                }
            }
            best.map(|x| x.1)
        };
        for side in [1.0, -1.0] {
            let (mut at, mut closed) = (0usize, false);
            for _ in 0..nb.len() {
                let Some(j) = next(at, side) else { break };
                let mut t = [i as u32, nb[at], nb[j]];
                t.sort_unstable();
                *votes.entry(t).or_insert(0) += 1;
                at = j;
                if at == 0 {
                    closed = true;
                    break;
                }
            }
            if closed {
                break;
            }
        }
    }
    let longest = |t: &T| {
        let q = t.map(|x| points[x as usize]);
        dist2(q[0], q[1]).max(dist2(q[1], q[2])).max(dist2(q[2], q[0]))
    };
    let mut todo: Vec<(u32, f64, T)> = votes
        .into_iter()
        .map(|(t, c)| (c.min(3), longest(&t), t))
        .filter(|x| x.0 >= 2 && (max_edge <= 0.0 || x.1 <= max_edge * max_edge))
        .collect();
    todo.sort_by(|a, b| b.0.cmp(&a.0).then(a.1.total_cmp(&b.1)).then(a.2.cmp(&b.2)));
    let mut uses: HashMap<(u32, u32), Vec<u32>> = HashMap::new();
    let mut fans: Vec<Vec<(u32, u32)>> = vec![Vec::new(); n];
    let mut out: Vec<T> = Vec::new();
    for (_, _, t) in todo {
        let e = [ekey(t[0], t[1]), ekey(t[1], t[2]), ekey(t[2], t[0])];
        if e.iter().any(|k| uses.get(k).is_some_and(|u| u.len() >= 2)) {
            continue;
        }
        // a point already closed round takes no more
        let full = |v: u32| {
            let f = &fans[v as usize];
            let ends: HashSet<u32> = f.iter().flat_map(|x| [x.0, x.1]).collect();
            !f.is_empty() && ends.len() == f.len()
        };
        if t.iter().any(|&v| full(v)) {
            continue;
        }
        for k in e {
            uses.entry(k).or_default().push(out.len() as u32);
        }
        fans[t[0] as usize].push((t[1], t[2]));
        fans[t[1] as usize].push((t[2], t[0]));
        fans[t[2] as usize].push((t[0], t[1]));
        out.push(t);
    }
    // one direction per part
    let mut seen = vec![false; out.len()];
    for s in 0..out.len() {
        if seen[s] {
            continue;
        }
        seen[s] = true;
        let mut stack = vec![s];
        while let Some(i) = stack.pop() {
            let t = out[i];
            for k in 0..3 {
                let (a, b) = (t[k], t[(k + 1) % 3]);
                for &j in &uses[&ekey(a, b)] {
                    let j = j as usize;
                    if !seen[j] {
                        seen[j] = true;
                        let u = out[j];
                        if (0..3).any(|m| u[m] == a && u[(m + 1) % 3] == b) {
                            out[j] = [u[0], u[2], u[1]];
                        }
                        stack.push(j);
                    }
                }
            }
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    fn grid(nx: usize, ny: usize, f: impl Fn(f64, f64) -> f64) -> (Vec<P>, Vec<T>) {
        let mut p = Vec::new();
        let mut t = Vec::new();
        for j in 0..=ny {
            for i in 0..=nx {
                p.push([i as f64, j as f64, f(i as f64, j as f64)]);
            }
        }
        let m = nx as u32;
        for j in 0..ny {
            for i in 0..nx {
                let q = (j * (nx + 1) + i) as u32;
                t.push([q, q + 1, q + m + 2]);
                t.push([q, q + m + 2, q + m + 1]);
            }
        }
        (p, t)
    }

    #[test]
    fn a_flat_sheet_reduces_to_its_border() {
        let (p, t) = grid(20, 12, |_, _| 0.0);
        let (r, e) = reduce(&p, &t, 0.01, 0);
        assert!(r.len() <= 64 && e < 1e-9, "{}", r.len());   // (62: the border alone)
    }

    #[test]
    fn a_wavy_sheet_stays_within_the_tolerance() {
        let (p, t) = grid(40, 40, |x, y| 2.0 * (x / 6.0).sin() * (y / 7.0).cos());
        let (r, e) = reduce(&p, &t, 0.1, 0);
        assert!(r.len() < t.len() / 2 && e <= 0.1, "{} {e}", r.len());
        for q in &p {
            let d = r.iter().map(|t| tri_dist2(*q, p[t[0] as usize], p[t[1] as usize], p[t[2] as usize])).fold(f64::INFINITY, f64::min);
            assert!(d.sqrt() <= 0.1 + 1e-9, "{}", d.sqrt());
        }
        let mut uses: HashMap<(u32, u32), u32> = HashMap::new();
        for t in &r {
            for k in 0..3 {
                *uses.entry(ekey(t[k], t[(k + 1) % 3])).or_insert(0) += 1;
            }
        }
        assert!(uses.values().all(|&c| c <= 2));
        let half: std::collections::HashSet<u32> = reduce(&p, &t, 0.0, p.len() / 2).0.into_iter().flatten().collect();
        assert_eq!(half.len(), p.len() / 2);
    }

    #[test]
    fn crossing_and_touching() {
        let p = vec![[0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [0.0, 10.0, 0.0], [2.0, 2.0, -5.0], [2.0, 2.0, 5.0], [30.0, 2.0, 5.0], [10.0, 10.0, 0.0]];
        assert_eq!(crossing_triangles(&p, &[[0, 1, 2], [3, 4, 5]]), vec![(0, 1)]);
        assert!(crossing_triangles(&p, &[[0, 1, 2], [1, 6, 2]]).is_empty());
        let (p, t) = grid(10, 10, |x, y| (x * y * 0.1).sin());
        assert!(crossing_triangles(&p, &t).is_empty());
    }

    #[test]
    fn nearest_place_and_first_hit() {
        let (p, mut t) = grid(30, 30, |x, y| (x * 0.7).sin() + (y * 0.3).cos());
        t.push([5, 5, 40]); // (without an area)
        let tree = MeshTree::new(p.clone(), t.clone());
        let at: Vec<P> = (0..900).map(|i| [(i % 37) as f64 * 0.93 - 2.0, (i % 41) as f64 * 0.87 - 2.0, (i % 11) as f64 - 5.0]).collect();
        for (&x, (q, i)) in at.iter().zip(tree.nearest(&at)) {
            let all = t.iter().map(|t| tri_dist2(x, p[t[0] as usize], p[t[1] as usize], p[t[2] as usize])).fold(f64::INFINITY, f64::min);
            assert!((dist2(x, q) - all).abs() < 1e-12 * (1.0 + all), "{x:?}");
            let c = t[i as usize].map(|k| p[k as usize]);
            assert!(tri_dist2(q, c[0], c[1], c[2]) < 1e-20);
        }
        let rays: Vec<(P, P)> = at.iter().map(|a| ([a[0], a[1], 10.0], [0.0, 0.0, -2.0])).collect();
        for ((o, _), (s, i)) in rays.iter().zip(tree.rays(&rays, f64::INFINITY)) {
            let on = (0.0..=30.0).contains(&o[0]) && (0.0..=30.0).contains(&o[1]);
            assert_eq!(i != NONE, on, "{o:?}");
            if on {
                assert!(dist2([o[0], o[1], 10.0 - 2.0 * s], tree.nearest(&[[o[0], o[1], 10.0 - 2.0 * s]])[0].0) < 1e-20);
            }
        }
        assert_eq!(tree.rays(&rays[100..101], 1.0)[0].1, NONE); // (ends before it)
        assert_eq!(MeshTree::new(Vec::new(), Vec::new()).nearest(&at[..1])[0].1, NONE);
    }

    #[test]
    fn a_square_border_gets_two_triangles() {
        let t = border_triangles(&[[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.0], [0.0, 1.0, 0.0]]);
        assert_eq!(t.len(), 2);
    }

    #[test]
    fn a_cloud_on_a_sphere_closes() {
        let n = 800;
        let g = std::f64::consts::PI * (3.0 - 5f64.sqrt());
        let p: Vec<P> = (0..n)
            .map(|i| {
                let z = 1.0 - 2.0 * (i as f64 + 0.5) / n as f64;
                let r = (1.0 - z * z).sqrt();
                [r * (g * i as f64).cos(), r * (g * i as f64).sin(), z]
            })
            .collect();
        let t = cloud_triangles(&p, 0.0);
        assert_eq!(t.len(), 2 * n - 4);
        let vol: f64 = t.iter().map(|t| dot(p[t[0] as usize], cross(p[t[1] as usize], p[t[2] as usize]))).sum::<f64>() / 6.0;
        assert!((vol.abs() - 4.0 / 3.0 * std::f64::consts::PI).abs() < 0.05, "{vol}");
    }

    #[test]
    fn stray_points_do_not_change_the_neighbours() {
        let (mut p, _) = grid(40, 40, |x, y| (x * 0.7).sin() + (y * 0.3).cos() + 0.013 * x * y);
        p.push([5000.0, 4000.0, -9000.0]);
        p.push([0.0, 0.0, 70.0]);
        for (i, got) in nearest(&p, 9).iter().enumerate() {
            let mut d: Vec<(f64, u32)> = (0..p.len()).filter(|&j| j != i).map(|j| (dist2(p[j], p[i]), j as u32)).collect();
            d.sort_by(|a, b| a.0.total_cmp(&b.0).then(a.1.cmp(&b.1)));
            assert_eq!(*got, d[..9].iter().map(|x| x.1).collect::<Vec<_>>(), "{i}");
        }
        // 1700 points in some 800 cells, not in one: no cell of theirs holds more than a few of them
        let t = std::time::Instant::now();
        let many: Vec<P> = (0..60_000).map(|i| [(i % 245) as f64, (i / 245) as f64, 0.0]).chain([[1e5, 1e5, 1e5]]).collect();
        assert_eq!(nearest(&many, 12).len(), 60_001);
        assert!(t.elapsed().as_secs_f64() < 20.0, "{:?}", t.elapsed());
    }

    #[test]
    fn smoothing_stops_at_the_limit() {
        let (p, t) = grid(10, 10, |x, y| if x == 5.0 && y == 5.0 { 1.0 } else { 0.0 });
        let fixed = vec![false; p.len()];
        let (q, _) = smooth(&p, &t, 4, 2.0, &fixed, 0.3);
        let d = p.iter().zip(&q).map(|(a, b)| dist2(*a, *b).sqrt()).fold(0.0, f64::max);
        assert!((d - 0.3).abs() < 1e-9, "{d}");
    }
}
