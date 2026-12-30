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
    /// The items whose boxes the ray from o along d passes within `far` (in lengths of d), the nearer boxes first; `look` returns the new `far`.
    pub(crate) fn ray_near(&self, o: P, d: P, mut far: f64, mut look: impl FnMut(u32) -> f64) {
        let inv = d.map(|x| 1.0 / x);
        let enter = |i: u32, far: f64| {
            let (lo, hi, _, _) = &self.nodes[i as usize];
            let (mut t0, mut t1) = (0.0f64, far);
            for k in 0..3 {
                if d[k] == 0.0 {
                    if o[k] < lo[k] || o[k] > hi[k] {
                        return f64::INFINITY;
                    }
                    continue;
                }
                let (x, y) = ((lo[k] - o[k]) * inv[k], (hi[k] - o[k]) * inv[k]);
                t0 = t0.max(x.min(y));
                t1 = t1.min(x.max(y));
            }
            if t0 > t1 * (1.0 + 1e-12) { f64::INFINITY } else { t0 }
        };
        let mut stack = [(0.0f64, 0u32); 64];
        let mut n = 0;
        if !self.nodes.is_empty() {
            stack[0] = (enter(0, far), 0);
            n = 1;
        }
        while n > 0 {
            n -= 1;
            let (t, i) = stack[n];
            if t == f64::INFINITY || t > far {
                continue;
            }
            let (_, _, a, c) = &self.nodes[i as usize];
            if c & LEAF != 0 {
                for &j in &self.order[*a as usize..(*a + (c & !LEAF)) as usize] {
                    far = look(j);
                }
            } else {
                let (x, y) = ((enter(*a, far), *a), (enter(*c, far), *c));
                let (near, later) = if x.0 <= y.0 { (x, y) } else { (y, x) };
                stack[n] = later;
                stack[n + 1] = near;
                n += 2;
            }
        }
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
    pub(crate) fn query(&self, b: &(P, P), out: &mut Vec<u32>) {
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

/// Triangles between the points of a closed border (in its order) with the least area, whatever its shape in space. `taken`: pairs of
/// the border's points that must not be joined across the hole (the mesh has a side there already); empty when that leaves no way.
pub fn border_triangles(b: &[P], taken: &[[u32; 2]]) -> Vec<T> {
    let n = b.len();
    if n < 3 {
        return Vec::new();
    }
    let area = |i: usize, j: usize, k: usize| 0.5 * len(cross(sub(b[j], b[i]), sub(b[k], b[i])));
    let mut w = vec![0.0f64; n * n];
    let mut s = vec![0usize; n * n];
    for t in taken {
        let (i, k) = (t[0].min(t[1]) as usize, t[0].max(t[1]) as usize);
        if k < n && k > i + 1 && (i, k) != (0, n - 1) {
            w[i * n + k] = f64::INFINITY;
        }
    }
    for d in 2..n {
        for i in 0..n - d {
            let k = i + d;
            if w[i * n + k] == f64::INFINITY {
                continue;
            }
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
    if w[n - 1] == f64::INFINITY {
        return Vec::new();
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

// ------------------------------------------------------------------------------------------ a thin plate over many points

/// Least squares |A x - b| for a sparse A (`a`: row, column, value; numbers at the same place add up) with `n` unknowns whose rows join
/// neighbours of a mesh only: the normal equations, the unknowns numbered so that they are a narrow band (reverse Cuthill-McKee),
/// Cholesky. b: `d` numbers a row, so is the answer. None when the unknowns are not held.
pub fn sparse_least_squares(a: &[(u32, u32, f64)], rows: usize, n: usize, b: &[f64], d: usize) -> Option<Vec<f64>> {
    let mut at: Vec<Vec<(u32, f64)>> = vec![Vec::new(); rows];
    for &(r, c, v) in a {
        at[r as usize].push((c, v));
    }
    let mut normal: Vec<Vec<(u32, f64)>> = vec![Vec::new(); n];
    let mut rhs = vec![0.0; n * d];
    for (r, row) in at.iter_mut().enumerate() {
        row.sort_unstable_by_key(|x| x.0);
        row.dedup_by(|x, y| {
            let same = x.0 == y.0;
            if same {
                y.1 += x.1;
            }
            same
        });
        for &(i, v) in row.iter() {
            for k in 0..d {
                rhs[i as usize * d + k] += v * b[r * d + k];
            }
            normal[i as usize].extend(row.iter().map(|&(j, w)| (j, v * w)));
        }
    }
    let mut trace = 0.0;
    for (i, row) in normal.iter_mut().enumerate() {
        row.sort_unstable_by_key(|x| x.0);
        row.dedup_by(|x, y| {
            let same = x.0 == y.0;
            if same {
                y.1 += x.1;
            }
            same
        });
        trace += row.iter().find(|x| x.0 as usize == i).map_or(0.0, |x| x.1);
    }
    if n == 0 || trace <= 0.0 {
        return None;
    }
    let held = BandCholesky::new(&normal, 1e-14 * trace / n as f64)?;
    Some(held.solve(&rhs, d))
}

/// A x = b for a symmetric A with only positive curvature, most of it 0 (`a`: row, column, value of every number that is not 0, both
/// halves, each place once): the unknowns numbered to a narrow band, Cholesky, the rest worked in once more. None when A is not such a matrix or
/// so close to one that does not hold its unknowns that another way of solving would give other numbers.
pub fn sparse_symmetric_solve(a: &[(u32, u32, f64)], n: usize, b: &[f64], d: usize) -> Option<Vec<f64>> {
    let mut rows: Vec<Vec<(u32, f64)>> = vec![Vec::new(); n];
    for &(i, j, v) in a {
        rows[i as usize].push((j, v));
    }
    let held = BandCholesky::new(&rows, 0.0)?;
    let (least, most) = held.l.iter().fold((f64::MAX, 0.0f64), |m, (_, v)| (m.0.min(v[v.len() - 1]), m.1.max(v[v.len() - 1])));
    if (least / most).powi(2) < 1e-8 {
        return None;
    }
    let mut x = held.solve(b, d);
    let mut left = b.to_vec();
    for (i, row) in rows.iter().enumerate() {
        for &(j, v) in row {
            for c in 0..d {
                left[i * d + c] -= v * x[j as usize * d + c];
            }
        }
    }
    x.iter_mut().zip(held.solve(&left, d)).for_each(|(x, y)| *x += y);
    Some(x)
}

/// A symmetric matrix as L times transposed L, its unknowns numbered so that they are a narrow band (reverse Cuthill-McKee).
struct BandCholesky {
    order: Vec<u32>,
    /// every row of L from its first number on: (where that is, the numbers to the diagonal)
    l: Vec<(usize, Vec<f64>)>,
}

impl BandCholesky {
    fn new(normal: &[Vec<(u32, f64)>], more: f64) -> Option<BandCholesky> {
        let n = normal.len();
        // the numbering: rings round a point at the rim, backwards
        let ring = |from: usize, seen: &mut Vec<bool>| {
            let mut order = vec![from as u32];
            seen[from] = true;
            let mut i = 0;
            while i < order.len() {
                let mut next: Vec<u32> = normal[order[i] as usize].iter().map(|x| x.0).filter(|&j| !seen[j as usize]).collect();
                next.sort_unstable_by_key(|&j| (normal[j as usize].len(), j));
                next.iter().for_each(|&j| seen[j as usize] = true);
                order.extend(next);
                i += 1;
            }
            order
        };
        let (mut order, mut seen) = (Vec::with_capacity(n), vec![false; n]);
        for i in 0..n {
            if !seen[i] {
                let mut from = i;
                for _ in 0..2 {
                    from = *ring(from, &mut seen.clone()).last().unwrap() as usize;
                }
                order.extend(ring(from, &mut seen));
            }
        }
        order.reverse();
        let mut place = vec![0usize; n];
        order.iter().enumerate().for_each(|(k, &i)| place[i as usize] = k);
        // Cholesky, every row kept from its first number on
        let mut l: Vec<(usize, Vec<f64>)> = Vec::with_capacity(n);
        for k in 0..n {
            let row = &normal[order[k] as usize];
            let first = row.iter().map(|e| place[e.0 as usize]).min().unwrap_or(k).min(k);
            let mut v = vec![0.0; k + 1 - first];
            for e in row {
                let c = place[e.0 as usize];
                if c <= k {
                    v[c - first] = e.1;
                }
            }
            v[k - first] += more;
            for j in first..k {
                let (fj, lj) = &l[j];
                let lo = first.max(*fj);
                let s: f64 = dots(&v[lo - first..j - first], &lj[lo - fj..j - fj]);
                v[j - first] = (v[j - first] - s) / lj[j - fj];
            }
            let s = v[k - first] - dots(&v[..k - first], &v[..k - first]);
            if s.is_nan() || s <= 0.0 {
                return None;
            }
            v[k - first] = s.sqrt();
            l.push((first, v));
        }
        Some(BandCholesky { order, l })
    }

    fn solve(&self, rhs: &[f64], d: usize) -> Vec<f64> {
        let (order, l) = (&self.order, &self.l);
        let n = l.len();
        let mut x = vec![0.0; n * d];
        for (k, (first, v)) in l.iter().enumerate() {
            for c in 0..d {
                let mut y = rhs[order[k] as usize * d + c];
                for j in *first..k {
                    y -= v[j - first] * x[j * d + c];
                }
                x[k * d + c] = y / v[k - first];
            }
        }
        for k in (0..n).rev() {
            let (first, v) = &l[k];
            for c in 0..d {
                x[k * d + c] /= v[k - first];
                for j in *first..k {
                    x[j * d + c] -= v[j - first] * x[k * d + c];
                }
            }
        }
        let mut out = vec![0.0; n * d];
        for k in 0..n {
            out[order[k] as usize * d..][..d].copy_from_slice(&x[k * d..][..d]);
        }
        out
    }
}

/// The product of two rows, eight numbers at a time.
fn dots(a: &[f64], b: &[f64]) -> f64 {
    let mut s = [0.0; 8];
    let (p, q) = (a.chunks_exact(8), b.chunks_exact(8));
    let rest: f64 = p.remainder().iter().zip(q.remainder()).map(|(x, y)| x * y).sum();
    for (x, y) in p.zip(q) {
        for i in 0..8 {
            s[i] += x[i] * y[i];
        }
    }
    s.iter().sum::<f64>() + rest
}

// ------------------------------------------------------------------------------------------ a point cloud

/// The `k` nearest points of every point, nearest first (a grid with about two points a cell).
pub fn nearest(points: &[P], k: usize) -> Vec<Vec<u32>> {
    nearest_of(points, &(0..points.len() as u32).collect::<Vec<_>>(), k)
}

/// The same for the points numbered in `who` only.
fn nearest_of(points: &[P], who: &[u32], k: usize) -> Vec<Vec<u32>> {
    let n = points.len();
    if n < 2 {
        return vec![Vec::new(); who.len()];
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
    crate::par::map_if(who.len() > 500, who, 256, |&i| {
            let (i, p) = (i as usize, points[i as usize]);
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
}

/// The eigenvector of the least eigenvalue of a symmetric 3 x 3 matrix (Jacobi) and the three eigenvalues, the least first.
fn least_axis(mut a: [[f64; 3]; 3]) -> (P, [f64; 3]) {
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
    let mut o = [0, 1, 2];
    o.sort_by(|&i, &j| a[i][i].total_cmp(&a[j][j]));
    let k = o[0];
    ([v[0][k], v[1][k], v[2][k]], o.map(|i| a[i][i].max(0.0)))
}

/// What a cloud's point knows of the points round it.
struct Around {
    near: Vec<u32>,
    normal: P,
}

/// The neighbours of every point and the direction square to the surface there. A point whose neighbours all lie along one line (a
/// scanner's lines, dense along and far apart) looks farther; of 12, 24 and 48 neighbours those count that lie flattest (few at a
/// rounded edge, many in a scan's noise).
fn around(points: &[P]) -> Vec<Around> {
    let axes = |p: P, nb: &[u32]| {
        let c = mul(nb.iter().fold(p, |s, &j| add(s, points[j as usize])), 1.0 / (nb.len() + 1) as f64);
        let mut a = [[0.0; 3]; 3];
        for q in nb.iter().map(|&j| points[j as usize]).chain([p]) {
            let d = sub(q, c);
            for x in 0..3 {
                for y in 0..3 {
                    a[x][y] += d[x] * d[y];
                }
            }
        }
        least_axis(a)
    };
    let look = |i: usize, near: Vec<u32>| {
        let p = points[i];
        let near: Vec<u32> = near.into_iter().filter(|&j| dist2(points[j as usize], p) > 0.0).collect();
        let (mut best, mut need): (Option<(f64, P)>, usize) = (None, 0);
        for m in [12, 24, 48, 96, 192, 384] {
            if m > 12 && near.len() <= m / 2 || best.is_some_and(|b| m > 48 || b.0 < 0.01) {
                break;
            }
            let (n, e) = axes(p, &near[..m.min(near.len())]);
            if e[1] > 0.05 * e[2] && best.is_none_or(|b| e[0] / e[1] < 0.7 * b.0) {
                if best.is_none() {
                    need = m;
                }
                best = Some((e[0] / e[1], n));
            }
        }
        (best, need, near)
    };
    let n = points.len();
    let mut out: Vec<Around> = Vec::with_capacity(n);
    let mut lines: Vec<u32> = Vec::new();
    let all: Vec<u32> = (0..n as u32).collect();
    let first = nearest(points, 48);
    for (i, (b, need, mut near)) in crate::par::map_if(n > 500, &all, 256, |&i| look(i as usize, first[i as usize].clone())).into_iter().enumerate() {
        if b.is_none() || need > 24 {
            lines.push(i as u32);
        }
        near.truncate(24);
        out.push(Around { near, normal: b.map_or([0.0; 3], |b| b.1) });
    }
    if !lines.is_empty() && n > 49 {
        let near = nearest_of(points, &lines, 384);
        let at: Vec<usize> = (0..lines.len()).collect();
        for (&i, (b, need, mut near)) in lines.iter().zip(crate::par::map_if(at.len() > 100, &at, 64, |&k| look(lines[k] as usize, near[k].clone()))) {
            near.truncate(4 * need.max(24));
            out[i as usize] = Around { near, normal: b.map_or([0.0; 3], |b| b.1) };
        }
    }
    out
}

/// Turn the normals of neighbours one way: from the highest point of each part (its normal up) over the flattest ways first. Between two
/// points the surface is taken as an arc: over a sharp edge too the second normal is the first one mirrored in the plane between them.
/// Neighbours: joined by a triangle of `found`.
fn one_way(points: &[P], a: &mut [Around], found: &[T]) {
    let n = points.len();
    let mut links: Vec<Vec<u32>> = vec![Vec::new(); n];
    for t in found {
        for k in 0..3 {
            links[t[k] as usize].push(t[(k + 1) % 3]);
            links[t[(k + 1) % 3] as usize].push(t[k]);
        }
    }
    links.iter_mut().for_each(|l| {
        l.sort_unstable();
        l.dedup();
    });
    let over = |a: &[Around], i: u32, j: u32| {
        let (e, n) = (unit(sub(points[j as usize], points[i as usize])), a[i as usize].normal);
        sub(n, mul(e, 2.0 * dot(e, n)))
    };
    let mut order: Vec<u32> = (0..n as u32).collect();
    order.sort_by(|&i, &j| points[j as usize][2].total_cmp(&points[i as usize][2]).then(i.cmp(&j)));
    let mut done = vec![false; n];
    // (least first: how much the normals differ, in steps that sort as whole numbers; the point; the one it comes from)
    let mut heap: BinaryHeap<std::cmp::Reverse<(u64, u32, u32)>> = BinaryHeap::new();
    for s in order {
        if done[s as usize] {
            continue;
        }
        if a[s as usize].normal[2] < 0.0 {
            a[s as usize].normal = mul(a[s as usize].normal, -1.0);
        }
        heap.push(std::cmp::Reverse((0, s, s)));
        while let Some(std::cmp::Reverse((_, i, from))) = heap.pop() {
            if done[i as usize] {
                continue;
            }
            done[i as usize] = true;
            if dot(a[i as usize].normal, over(a, from, i)) < 0.0 {
                a[i as usize].normal = mul(a[i as usize].normal, -1.0);
            }
            for &j in &links[i as usize] {
                if !done[j as usize] {
                    let c = 1.0 - dot(over(a, i, j), a[j as usize].normal).abs();
                    heap.push(std::cmp::Reverse(((c.max(0.0) * 1e12) as u64, j, i)));
                }
            }
        }
    }
}

/// Two directions square to a unit vector and to each other, so that x, y, n turn right.
fn frame(n: P) -> (P, P) {
    let ex = unit(if n[0].abs() < 0.9 { cross(n, [1.0, 0.0, 0.0]) } else { cross(n, [0.0, 1.0, 0.0]) });
    (ex, cross(n, ex))
}

/// The Delaunay triangles round point i of its neighbours, seen along the normal there.
fn fan(points: &[P], i: usize, a: &Around) -> Vec<T> {
    let p = points[i];
    let nb = &a.near;
    if nb.len() < 2 || a.normal == [0.0; 3] {
        return Vec::new();
    }
    let (ex, ey) = frame(a.normal);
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
    let mut out = Vec::new();
    for side in [1.0, -1.0] {
        let mut at = 0usize;
        for _ in 0..nb.len() {
            let Some(j) = next(at, side) else { break };
            let mut t = [i as u32, nb[at], nb[j]];
            t.sort_unstable();
            out.push(t);
            at = j;
            if at == 0 {
                return out;
            }
        }
    }
    out
}

/// Triangles for a point cloud lying on a surface of any shape (a closed object too): round every point the Delaunay triangles of its
/// neighbours seen along the surface's normal there; those that all three corners find come first, then those two find, then those of one
/// that close a notch or are no longer than the points' distance allows. All are turned one way (the points' normals); a triangle is taken only when no side gets a second triangle on the
/// same hand and it lies over no other at any of its corners, so every side has at most two triangles and they run one way round.
/// No edge longer than `max_edge` (0: no limit).
pub fn cloud_triangles(points: &[P], max_edge: f64) -> Vec<T> {
    let n = points.len();
    // points exactly on a grid have several Delaunay triangulations: every point sees the same tiny shifts, so that all choose the same
    let (lo, hi) = points.iter().fold(([f64::INFINITY; 3], [f64::NEG_INFINITY; 3]), |(l, h), p| {
        ([0, 1, 2].map(|k| l[k].min(p[k])), [0, 1, 2].map(|k| h[k].max(p[k])))
    });
    let tiny = 1e-5 * len(sub(hi, lo)) / (n as f64).sqrt().max(1.0);
    let moved: Vec<P> = points
        .iter()
        .enumerate()
        .map(|(i, p)| {
            let mut h = (i as u64 + 1).wrapping_mul(0x9E37_79B9_7F4A_7C15);
            [0, 1, 2].map(|k| {
                h ^= h >> 29;
                h = h.wrapping_mul(0xBF58_476D_1CE4_E5B9);
                h ^= h >> 32;
                p[k] + tiny * ((h & 0xFFFF_FFFF) as f64 / 4_294_967_296.0 - 0.5)
            })
        })
        .collect();
    let mut a = around(points);
    let all: Vec<u32> = (0..n as u32).collect();
    let mut found: Vec<T> = crate::par::map_if(n > 500, &all, 256, |&i| fan(&moved, i as usize, &a[i as usize])).into_iter().flatten().collect();
    found.sort_unstable();
    one_way(points, &mut a, &found);
    let longest = |t: &T| {
        let q = t.map(|x| points[x as usize]);
        dist2(q[0], q[1]).max(dist2(q[1], q[2])).max(dist2(q[2], q[0]))
    };
    let mut todo: Vec<(u32, f64, T)> = Vec::new();
    for g in found.chunk_by(|a, b| a == b) {
        let mut t = g[0];
        let e = longest(&t);
        if max_edge > 0.0 && e > max_edge * max_edge {
            continue;
        }
        let q = t.map(|x| points[x as usize]);
        if len(cross(sub(q[1], q[0]), sub(q[2], q[0]))) <= 1e-5 * e {
            continue;                                // (three points in a line)
        }
        let up = t.iter().fold([0.0; 3], |s, &x| add(s, a[x as usize].normal));
        if dot(cross(sub(q[1], q[0]), sub(q[2], q[0])), up) < 0.0 {
            t.swap(1, 2);
        }
        todo.push((g.len().min(3) as u32, e, t));
    }
    todo.sort_by(|a, b| b.0.cmp(&a.0).then(a.1.total_cmp(&b.1)).then(a.2.cmp(&b.2)));
    let frames: Vec<(P, P)> = a.iter().map(|x| frame(x.normal)).collect();
    let turn = std::f64::consts::TAU;
    let sector = |v: u32, x: u32, y: u32| {
        let (ex, ey) = frames[v as usize];
        let at = |j: u32| {
            let d = sub(moved[j as usize], moved[v as usize]);
            dot(d, ey).atan2(dot(d, ex))
        };
        let s = at(x);
        (s, (at(y) - s).rem_euclid(turn))
    };
    let mut sides: HashSet<(u32, u32)> = HashSet::with_capacity(3 * todo.len());
    let mut fans: Vec<Vec<(f64, f64)>> = vec![Vec::new(); n];
    let mut out: Vec<T> = Vec::new();
    let mut add_one = |t: T, joined: usize, sides: &mut HashSet<(u32, u32)>| {
        let e = [(t[0], t[1]), (t[1], t[2]), (t[2], t[0])];
        if e.iter().any(|x| sides.contains(x)) || joined > 0 && e.iter().filter(|x| sides.contains(&(x.1, x.0))).count() < joined {
            return false;
        }
        let w = [sector(t[0], t[1], t[2]), sector(t[1], t[2], t[0]), sector(t[2], t[0], t[1])];
        for (&v, &(s, d)) in t.iter().zip(&w) {
            if d <= 0.0 || d >= 0.5 * turn {
                return false;
            }
            if fans[v as usize].iter().any(|&(r, f)| {
                let gap = (s - r).rem_euclid(turn);
                gap < f - 1e-9 || turn - gap < d - 1e-9
            }) {
                return false;
            }
        }
        sides.extend(e);
        for (&v, &x) in t.iter().zip(&w) {
            fans[v as usize].push(x);
        }
        out.push(t);
        true
    };
    let one = todo.partition_point(|x| x.0 > 1);
    for x in &todo[..one] {
        add_one(x.2, 0, &mut sides);
    }
    // (over a sharp edge every corner of a square of points may see another half of it: those not much longer than the least triangle that
    // several see at their corners, or than four points in a row)
    let mut apart: Vec<f64> = (0..n).map(|i| a[i].near.get(3).map_or(0.0, |&j| dist2(points[i], points[j as usize]))).collect();
    let mut least = vec![f64::INFINITY; n];
    for x in &todo[..one] {
        x.2.iter().for_each(|&i| least[i as usize] = least[i as usize].min(x.1));
    }
    apart.iter_mut().zip(&least).filter(|x| x.1.is_finite()).for_each(|(a, &l)| *a = a.max(l));
    let mut rest: Vec<(T, bool)> = todo[one..].iter().map(|x| (x.2, x.1 <= 4.0 * x.2.iter().map(|&i| apart[i as usize]).sum::<f64>() / 3.0)).collect();
    for joined in [2, 1, 2] {
        loop {
            let before = rest.len();
            rest.retain(|&(t, short)| !((joined > 1 || short) && add_one(t, joined, &mut sides)));
            if rest.len() == before {
                break;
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
        let q = [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.0], [0.0, 1.0, 0.0]];
        assert_eq!(border_triangles(&q, &[]).len(), 2);
        let across = |t: &[T], a: u32, b: u32| t.iter().all(|t| t.contains(&a) && t.contains(&b));
        assert!(across(&border_triangles(&q, &[[2, 0]]), 1, 3) && across(&border_triangles(&q, &[[1, 3]]), 0, 2));
        assert!(border_triangles(&q, &[[1, 3], [0, 2]]).is_empty());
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

    /// Every side at most twice, the two ways round; (sides with one triangle, volume).
    fn whole(p: &[P], t: &[T]) -> (usize, f64) {
        let mut way: HashSet<(u32, u32)> = HashSet::new();
        for t in t {
            for k in 0..3 {
                assert!(way.insert((t[k], t[(k + 1) % 3])), "a side twice the same way: {t:?}");
            }
        }
        let vol: f64 = t.iter().map(|t| dot(p[t[0] as usize], cross(p[t[1] as usize], p[t[2] as usize]))).sum::<f64>() / 6.0;
        (way.iter().filter(|x| !way.contains(&(x.1, x.0))).count(), vol)
    }

    #[test]
    fn clouds_of_a_box_on_a_grid_and_at_random() {
        // the corners and sides once each: 12 x 8 x 6 cells
        let (a, b, c) = (12, 8, 6);
        let mut p: Vec<P> = Vec::new();
        for i in 0..=a {
            for j in 0..=b {
                for k in 0..=c {
                    if i == 0 || i == a || j == 0 || j == b || k == 0 || k == c {
                        p.push([i as f64, j as f64, k as f64]);
                    }
                }
            }
        }
        let t = cloud_triangles(&p, 0.0);
        let (open, vol) = whole(&p, &t);
        assert_eq!((t.len(), open), (2 * p.len() - 4, 0));
        assert!((vol - 576.0).abs() < 1e-9, "{vol}");
        // the same with sharp edges between coarse cells, turned
        let mut q: Vec<P> = Vec::new();
        for i in 0..=24 {
            for j in 0..=16 {
                for k in 0..=10 {
                    if i == 0 || i == 24 || j == 0 || j == 16 || k == 0 || k == 10 {
                        let (x, y, z) = (i as f64, j as f64, k as f64);
                        q.push([0.8 * x - 0.6 * y, 0.6 * (0.6 * x + 0.8 * y) - 0.8 * z, 0.8 * (0.6 * x + 0.8 * y) + 0.6 * z].map(|v| (v as f32) as f64));
                    }
                }
            }
        }
        let t = cloud_triangles(&q, 0.0);
        let (open, vol) = whole(&q, &t);
        assert_eq!((t.len(), open), (2 * q.len() - 4, 0));
        assert!((vol - 3840.0).abs() < 1e-3, "{vol}");
        // a ball's points at random: some close together, some far apart
        let mut h = 7u64;
        let mut rnd = || {
            h ^= h << 13;
            h ^= h >> 7;
            h ^= h << 17;
            (h >> 11) as f64 / (1u64 << 53) as f64
        };
        let q: Vec<P> = (0..4000)
            .map(|_| {
                let (z, f) = (2.0 * rnd() - 1.0, std::f64::consts::TAU * rnd());
                let r = (1.0 - z * z).sqrt();
                [r * f.cos(), r * f.sin(), z]
            })
            .collect();
        let t = cloud_triangles(&q, 0.0);
        let (open, _) = whole(&q, &t);
        assert!(t.len() > 7950 && open < 40, "{} {open}", t.len());
    }

    #[test]
    fn sparse_symmetric_solve_finds_the_numbers() {
        // springs between neighbours of a 30 x 20 grid and to the ground
        let (w, h) = (30u32, 20u32);
        let n = (w * h) as usize;
        let mut full = vec![0.0; n * n];
        for i in 0..w * h {
            full[i as usize * (n + 1)] += 0.01 + (i % 7) as f64;
            for j in [(i % w + 1 < w).then_some(i + 1), (i + w < w * h).then_some(i + w)].into_iter().flatten() {
                let (i, j, k) = (i as usize, j as usize, 1.0 + (i % 3) as f64);
                full[i * (n + 1)] += k;
                full[j * (n + 1)] += k;
                full[i * n + j] -= k;
                full[j * n + i] -= k;
            }
        }
        let want: Vec<f64> = (0..2 * n).map(|i| (i as f64).sin() * 100.0).collect();
        let b: Vec<f64> = (0..2 * n).map(|i| (0..n).map(|j| full[i / 2 * n + j] * want[2 * j + i % 2]).sum()).collect();
        let a: Vec<_> = (0..n * n).filter(|&i| full[i] != 0.0).map(|i| ((i / n) as u32, (i % n) as u32, full[i])).collect();
        let x = sparse_symmetric_solve(&a, n, &b, 2).unwrap();
        assert!(x.iter().zip(&want).all(|(x, y)| (x - y).abs() < 1e-11), "{:?}", x.iter().zip(&want).map(|(x, y)| (x - y).abs()).fold(0.0, f64::max));
        assert!(sparse_symmetric_solve(&[(0, 0, 1.0), (1, 1, 1e-9)], 2, &[1.0, 1.0], 1).is_none(), "nearly not held");
        assert!(sparse_symmetric_solve(&[(0, 0, 1.0), (0, 1, 2.0), (1, 0, 2.0), (1, 1, 1.0)], 2, &[1.0, 1.0], 1).is_none(), "a saddle");
    }

    #[test]
    fn sparse_least_squares_of_a_plate() {
        // u_xx = 0 along a chain held at both ends by heavy rows: the straight line
        let n = 50;
        let mut a: Vec<(u32, u32, f64)> = vec![(0, 0, 100.0), (1, n - 1, 100.0)];
        for i in 1..n - 1 {
            a.extend([(i + 1, i - 1, 1.0), (i + 1, i, -1.5), (i + 1, i, -0.5), (i + 1, i + 1, 1.0)]);
        }
        let mut b = vec![0.0; 2 * n as usize];
        (b[0], b[1], b[2], b[3]) = (100.0, 0.0, 300.0, 700.0);
        let x = sparse_least_squares(&a, n as usize, n as usize, &b, 2).unwrap();
        for i in 0..n as usize {
            let s = i as f64 / 49.0;
            assert!((x[2 * i] - 1.0 - 2.0 * s).abs() < 1e-5 && (x[2 * i + 1] - 7.0 * s).abs() < 1e-5, "{i} {:?}", &x[2 * i..2 * i + 2]);
        }
        assert!(sparse_least_squares(&[], 1, 2, &[0.0], 1).is_none());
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
