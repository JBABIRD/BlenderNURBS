// SPDX-License-Identifier: Apache-2.0
//! The walls of a part made of sheet or of a moulding, from its faces' triangles: which faces lie opposite each other through
//! the material and how far, which faces run on into each other, and where the material ends (the narrow faces along its
//! border). The data behind Pick B-Side; which faces make up a side is decided there (bside.py).
//!
//! Nothing is taken from the faces' own normals: neighbours are turned alike along their shared edges (two faces turned alike
//! run along it in opposite directions), and which way is out follows from how often rays leave the part.

use crate::meshops::{Bvh, P, T};
use std::collections::HashMap;

fn sub(a: P, b: P) -> P {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}
fn along(a: P, d: P, t: f64) -> P {
    [a[0] + d[0] * t, a[1] + d[1] * t, a[2] + d[2] * t]
}
fn mul(a: P, t: f64) -> P {
    [a[0] * t, a[1] * t, a[2] * t]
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

/// Two faces along a common edge.
#[derive(Debug, Clone)]
pub struct Contact {
    pub a: usize,
    pub b: usize,
    pub length: f64,
    /// the share of the edge at which the material ends there (a rim beside a side, or both sides meeting in a sharp edge)
    pub end: f64,
}

#[derive(Debug, Clone, Default)]
pub struct Walls {
    pub area: Vec<f64>,
    /// per face: the share of it that closes the end of a wall
    pub end: Vec<f64>,
    /// per face: the share of it with another face opposite, through a wall
    pub wall: Vec<f64>,
    /// per face: its area vector, pointing out of the material
    pub vector: Vec<P>,
    pub contacts: Vec<Contact>,
    /// (face, face opposite through a wall, area, mean wall thickness there); not the same both ways
    pub opposite: Vec<(usize, usize, f64, f64)>,
    /// the usual wall thickness, 0 when nothing lies opposite anything
    pub thickness: f64,
    /// the largest distance that counted as a wall
    pub limit: f64,
    /// thinnest and thickest wall (the middle 96 % of the walls' area)
    pub range: (f64, f64),
}

struct Edge {
    a: P,
    b: P,
    /// into the face, across the edge
    m: P,
    n: P,
    face: u32,
    sag: f64,
}

struct Model {
    tris: Vec<[P; 3]>,
    normal: Vec<P>,
    face: Vec<u32>,
    turn: Vec<f64>,
    tree: Bvh,
}

struct Hit {
    t: f64,
    tri: u32,
    /// cosine between the ray and the outward normal: above 0 the ray leaves the material
    out: f64,
}

impl Model {
    /// How far along the ray (d of length 1) triangle i is met.
    fn meet(&self, i: u32, o: P, d: P) -> Option<f64> {
        let [a, b, c] = self.tris[i as usize];
        let (e, f) = (sub(b, a), sub(c, a));
        let h = cross(d, f);
        let det = dot(e, h);
        if det == 0.0 {
            return None;
        }
        let s = sub(o, a);
        let u = dot(s, h) / det;
        let q = cross(s, e);
        let v = dot(d, q) / det;
        (u >= -1e-9 && v >= -1e-9 && u + v <= 1.0 + 1e-9).then(|| dot(f, q) / det)
    }
    fn out(&self, i: u32) -> P {
        mul(self.normal[i as usize], self.turn[self.face[i as usize] as usize])
    }
    /// The nearest triangle met between `near` and `far`; exits: only where the ray leaves the material.
    fn first(&self, o: P, d: P, near: f64, far: f64, exits: bool) -> Option<Hit> {
        let mut best: Option<Hit> = None;
        let mut far = far;
        self.tree.ray_near(o, d, far, |i| {
            if let Some(t) = self.meet(i, o, d) {
                if t > near && t < far {
                    let out = dot(self.out(i), d);
                    if !exits || out > 0.0 {
                        far = t;
                        best = Some(Hit { t, tri: i, out });
                    }
                }
            }
            far
        });
        best
    }
    /// How many skins the ray passes (several at one place count once: faces meeting there, doubled faces).
    fn skins(&self, o: P, d: P, near: f64) -> usize {
        let mut ts = Vec::new();
        self.tree.ray_near(o, d, f64::INFINITY, |i| {
            if let Some(t) = self.meet(i, o, d) {
                if t > near {
                    ts.push(t);
                }
            }
            f64::INFINITY
        });
        ts.sort_by(f64::total_cmp);
        let mut n = 0;
        let mut last = f64::NEG_INFINITY;
        for t in ts {
            if t - last > near {
                n += 1;
            }
            last = t;
        }
        n
    }
    /// Whether the material ends at p (outward normal n): a little below p a short line square to n leaves it on both sides, square to
    /// them, and beside p there is nothing. That is the narrow face between two sides, not a step in one of them. way: the direction
    /// of that line where it is known.
    fn ends(&self, p: P, n: P, way: Option<P>, limit: f64, usual: f64) -> bool {
        let h = if n[2].abs() < 0.9 { [0.0, 0.0, 1.0] } else { [1.0, 0.0, 0.0] };
        let u = unit(cross(h, n));
        let v = cross(n, u);
        let near = NEAR.min(0.02 * usual);
        for share in [0.35, 0.12] {
            let deep = share * usual;
            let below = self.first(p, mul(n, -1.0), near, 3.0 * deep, false).map_or(deep, |h| deep.min(0.45 * h.t));
            let above = self.first(p, n, near, 3.0 * deep, false).map_or(deep, |h| deep.min(0.4 * h.t));
            let (q, r) = (along(p, n, -below), along(p, n, above));
            for k in 0..if way.is_some() { 1 } else { 8 } {
                let a = std::f64::consts::PI * k as f64 / 8.0;
                let s = way.unwrap_or(along(mul(u, a.cos()), v, a.sin()));
                let Some(x) = self.first(q, s, 0.0, limit, false).filter(|h| h.out > SQUARE) else { continue };
                let w = mul(s, -1.0);
                let Some(y) = self.first(q, w, 0.0, 1.1 * limit - x.t, false).filter(|h| h.out > SQUARE) else { continue };
                if self.first(r, s, 0.0, x.t + 0.2 * deep, false).is_none() && self.first(r, w, 0.0, y.t + 0.2 * deep, false).is_none() {
                    return true;
                }
            }
        }
        false
    }
}

/// Nearer than this (mm) a ray is still at its start.
const NEAR: f64 = 0.02;
/// The cosine from which a line leaves a side square (41 degrees: near a rounded edge it does not quite).
const SQUARE: f64 = 0.75;
/// A wall's sides are at least so many times wider than it is thick (bside.py has it too).
const SLENDER: f64 = 8.0;
/// The cosine from which two faces are opposite each other.
const FACING: f64 = 0.85;

/// The border edges of a face's triangles.
fn borders(points: &[P], tris: &[T], face: u32) -> (Vec<Edge>, f64) {
    let mut es: Vec<(u32, u32, u32, u32)> = Vec::with_capacity(3 * tris.len());
    for (k, t) in tris.iter().enumerate() {
        if t[0] == t[1] || t[1] == t[2] || t[2] == t[0] {
            continue;
        }
        for j in 0..3 {
            let (a, b) = (t[j], t[(j + 1) % 3]);
            es.push((a.min(b), a.max(b), k as u32, j as u32));
        }
    }
    es.sort_unstable();
    let mut out: Vec<Edge> = Vec::new();
    let mut from: HashMap<u32, usize> = HashMap::new();
    let mut ends: Vec<u32> = Vec::new();
    let mut total = 0.0;
    let mut i = 0;
    while i < es.len() {
        let mut j = i + 1;
        while j < es.len() && (es[j].0, es[j].1) == (es[i].0, es[i].1) {
            j += 1;
        }
        if j == i + 1 {
            let t = tris[es[i].2 as usize];
            let c = es[i].3 as usize;
            let (ia, ib) = (t[c], t[(c + 1) % 3]);
            let (a, b, o) = (points[ia as usize], points[ib as usize], points[t[(c + 2) % 3] as usize]);
            let n = unit(cross(sub(b, a), sub(o, a)));
            let m = unit(cross(n, sub(b, a)));
            if len(sub(b, a)) > 1e-9 && dot(n, n) > 0.0 {
                total += len(sub(b, a));
                from.insert(ia, out.len());
                ends.push(ib);
                out.push(Edge { a, b, m, n, face, sag: 0.0 });
            }
        }
        i = j;
    }
    // how far the true edge may run beside its chord: from the turn to the next chord (a corner is none)
    for i in 0..out.len() {
        if let Some(&j) = from.get(&ends[i]) {
            let (d, e) = (sub(out[i].b, out[i].a), sub(out[j].b, out[j].a));
            let turn = (dot(d, e) / (len(d) * len(e)).max(1e-300)).clamp(-1.0, 1.0).acos();
            if turn < 0.9 {
                out[i].sag = out[i].sag.max(len(d) * turn / 8.0);
                out[j].sag = out[j].sag.max(len(e) * turn / 8.0);
            }
        }
    }
    (out, total)
}

/// Where a face's edge passes another face.
struct Joint {
    a: u32,
    b: u32,
    p: P,
    /// into a and into b, and their triangles' normals
    ma: P,
    mb: P,
    na: P,
    nb: P,
    length: f64,
    alike: bool,
    /// b lies on a there, and another face goes on from a (two bodies that touch)
    folded: bool,
    /// several faces go on from a there
    many: bool,
}

/// All joints, and per edge how much of it (its length) runs along nothing.
fn joints(edges: &[Edge], round: &[f64], gap: f64) -> (Vec<Joint>, Vec<f64>) {
    let boxes: Vec<(P, P)> = edges
        .iter()
        .map(|e| {
            let g = gap + 1.5 * e.sag;
            (std::array::from_fn(|k| e.a[k].min(e.b[k]) - g), std::array::from_fn(|k| e.a[k].max(e.b[k]) + g))
        })
        .collect();
    let tree = Bvh::new(&boxes);
    let ids: Vec<u32> = (0..edges.len() as u32).collect();
    let found = crate::par::map(&ids, 256, |&i| {
        let e = &edges[i as usize];
        let d = sub(e.b, e.a);
        let l = len(d);
        let d = mul(d, 1.0 / l);
        let n = ((l / (round[e.face as usize] / 80.0).max(1e-6)).ceil() as usize).clamp(1, 64);
        let mut out: Vec<Joint> = Vec::new();
        let mut near: Vec<u32> = Vec::new();
        let mut best: Vec<(u32, f64, u32)> = Vec::new();
        let mut lone = 0.0;
        for k in 0..n {
            let p = along(e.a, d, l * (k as f64 + 0.5) / n as f64);
            let g = 1.5 * e.sag;
            let mut seam = false;       // (a closed surface's two ends)
            near.clear();
            best.clear();
            tree.query(&(p.map(|x| x - g), p.map(|x| x + g)), &mut near);
            for &j in &near {
                let o = &edges[j as usize];
                if j == i {
                    continue;
                }
                let w = sub(o.b, o.a);
                let lw = len(w);
                if (dot(w, d) / lw).abs() < 0.8 {
                    continue;
                }
                let t = (dot(sub(p, o.a), w) / (lw * lw)).clamp(0.0, 1.0);
                let r = len(sub(p, along(o.a, w, t)));
                if r <= gap + 1.5 * (e.sag + o.sag) {
                    if o.face == e.face {
                        seam |= r <= gap && dot(w, d) < 0.0;
                        continue;
                    }
                    match best.iter_mut().find(|b| b.0 == o.face) {
                        Some(b) if r < b.1 => *b = (o.face, r, j),
                        Some(_) => {}
                        None => best.push((o.face, r, j)),
                    }
                }
            }
            if best.is_empty() && !seam {
                lone += l / n as f64;
            }
            let least = best.iter().map(|b| b.1).fold(f64::INFINITY, f64::min);
            best.retain(|b| b.1 <= 1.5 * least + 0.25 * gap + 1.5 * e.sag);
            let folded = |j: u32| dot(edges[j as usize].n, e.n).abs() > 0.985 && dot(edges[j as usize].m, e.m) > 0.985;
            let on = best.iter().filter(|b| !folded(b.2)).count();
            for &(f, _, j) in &best {
                let o = &edges[j as usize];
                out.push(Joint {
                    a: e.face, b: f, p, ma: e.m, mb: o.m, na: e.n, nb: o.n, length: l / n as f64,
                    alike: dot(sub(o.b, o.a), d) < 0.0, folded: on > 0 && folded(j), many: on > 1,
                });
            }
        }
        (out, lone)
    });
    let (js, lone): (Vec<Vec<Joint>>, Vec<f64>) = found.into_iter().unzip();
    (js.into_iter().flatten().collect(), lone)
}

type Shared = Vec<(u32, u32, f64, f64)>;
type Pairs = HashMap<(u32, u32), Vec<u32>>;

/// The joints by pairs of faces, and the pairs with a common edge: (a, b, its length, the length along which they are turned alike less
/// the rest).
fn common(all: &[Joint], gap: f64) -> (Pairs, Shared) {
    let mut pairs: Pairs = HashMap::new();
    for (k, j) in all.iter().enumerate().filter(|j| !j.1.folded) {
        pairs.entry((j.a.min(j.b), j.a.max(j.b))).or_default().push(k as u32);
    }
    let mut keys: Vec<(u32, u32)> = pairs.keys().copied().collect();
    keys.sort_unstable();
    // (a small face's edge may pass between two samples of a large one: the longer finding of the two counts)
    let mut shared = Vec::new();
    for &(a, b) in &keys {
        let (mut la, mut lb, mut s) = (0.0, 0.0, 0.0);
        for &k in &pairs[&(a, b)] {
            let j = &all[k as usize];
            if j.a == a { la += j.length } else { lb += j.length }
            s += if j.alike { j.length } else { -j.length };
        }
        let l = f64::max(la, lb);
        if l > 2.0 * gap {
            shared.push((a, b, l, s));
        }
    }
    (pairs, shared)
}

/// Which faces have a common edge (a, b, its length, the share of it at which more faces meet: several bodies that touch), and per face
/// the length of its border and how much of that has no neighbour.
#[allow(clippy::type_complexity)]
pub fn neighbours(faces: &[(Vec<P>, Vec<T>)], gap: f64) -> (Vec<(usize, usize, f64, f64)>, Vec<(f64, f64)>) {
    let ids: Vec<usize> = (0..faces.len()).collect();
    let edged = crate::par::map(&ids, 16, |&i| borders(&faces[i].0, &faces[i].1, i as u32));
    let round: Vec<f64> = edged.iter().map(|e| e.1).collect();
    let edges: Vec<Edge> = edged.into_iter().flat_map(|e| e.0).collect();
    let (all, lone) = joints(&edges, &round, gap);
    let mut open: Vec<(f64, f64)> = round.iter().map(|&r| (r, 0.0)).collect();
    for (e, l) in edges.iter().zip(&lone) {
        open[e.face as usize].1 += l;
    }
    let (pairs, shared) = common(&all, gap);
    let near = shared
        .iter()
        .map(|s| {
            let js = &pairs[&(s.0, s.1)];
            let sum = |many: bool| js.iter().map(|&k| &all[k as usize]).filter(|j| !many || j.many).map(|j| j.length).sum::<f64>();
            (s.0 as usize, s.1 as usize, s.2, sum(true) / sum(false))
        })
        .collect();
    (near, open)
}

fn root(up: &mut [(u32, f64)], i: u32) -> (u32, f64) {
    let (mut r, mut s) = (i, 1.0);
    while up[r as usize].0 != r {
        s *= up[r as usize].1;
        r = up[r as usize].0;
    }
    up[i as usize] = (r, s);
    (r, s)
}

/// The usual wall thickness and the largest one that belongs with it, from (distance, area) of all places with a face opposite.
fn usual(found: &[(f64, f64)]) -> (f64, f64) {
    const STEP: f64 = 0.06;
    if found.is_empty() {
        return (0.0, 0.0);
    }
    let low = found.iter().map(|f| f.0).fold(f64::INFINITY, f64::min);
    let bin = |d: f64| ((d / low).ln() / STEP) as usize;
    let n = found.iter().map(|f| bin(f.0)).max().unwrap_or(0) + 1;
    let mut raw = vec![0.0; n];
    for f in found {
        raw[bin(f.0)] += f.1;
    }
    let smooth: Vec<f64> = (0..n as i64)
        .map(|i| (-4i64..=4).filter(|k| i + k >= 0 && i + k < n as i64).map(|k| raw[(i + k) as usize] * (-(k * k) as f64 / 6.0).exp()).sum())
        .collect();
    let top = (0..n).max_by(|&a, &b| smooth[a].total_cmp(&smooth[b])).unwrap_or(0);
    let (mut last, mut i) = (top, top);
    while i < n && i - last <= 2 {
        if smooth[i] >= 0.05 * smooth[top] {
            last = i;
        }
        i += 1;
    }
    let at = |i: usize| low * ((i as f64 + 0.5) * STEP).exp();
    // (the mean of what is in the peak, not the middle of a bin)
    let (mut s, mut w) = (0.0, 0.0);
    for f in found.iter().filter(|f| (f.0 / at(top)).ln().abs() < 2.5 * STEP) {
        s += f.0 * f.1;
        w += f.1;
    }
    let t = if w > 0.0 { s / w } else { at(top) };
    (t, (1.25 * at(last)).clamp(2.0 * t, 5.0 * t))
}

/// The walls of the part made of `faces` (points in mm, triangles). gap: the largest gap (mm) between neighbours; thickness: the largest
/// wall thickness (mm), 0: found, from what is not much thicker than at face `start` (a part among others in one file). A part that is
/// not `SLENDER` times wider than its walls is only measured, without its ends; so is every one without `ends`.
pub fn walls(faces: &[(Vec<P>, Vec<T>)], gap: f64, thickness: f64, start: usize, ends: bool) -> Walls {
    let nf = faces.len();
    let ids: Vec<usize> = (0..nf).collect();
    // ---- edges and neighbours
    let edged = crate::par::map(&ids, 16, |&i| borders(&faces[i].0, &faces[i].1, i as u32));
    let round: Vec<f64> = edged.iter().map(|e| e.1).collect();
    let edges: Vec<Edge> = edged.into_iter().flat_map(|e| e.0).collect();
    let (all, _) = joints(&edges, &round, gap);
    let (pairs, shared) = common(&all, gap);
    // ---- all turned alike: along the longest common edges first
    let mut order: Vec<usize> = (0..shared.len()).collect();
    order.sort_by(|&x, &y| shared[y].3.abs().total_cmp(&shared[x].3.abs()).then(x.cmp(&y)));
    let mut up: Vec<(u32, f64)> = (0..nf as u32).map(|i| (i, 1.0)).collect();
    for k in order {
        let (a, b, _, s) = shared[k];
        let ((ra, sa), (rb, sb)) = (root(&mut up, a), root(&mut up, b));
        if ra != rb {
            up[rb as usize] = (ra, sa * sb * if s >= 0.0 { 1.0 } else { -1.0 });
        }
    }
    let part: Vec<(u32, f64)> = (0..nf as u32).map(|i| root(&mut up, i)).collect();
    // ---- the triangles, and places spread over every face
    let mut tris = Vec::new();
    let mut normal = Vec::new();
    let mut face = Vec::new();
    let mut area = vec![0.0; nf];
    let mut vector = vec![[0.0; 3]; nf];
    // (face, place, the triangle's normal, area it stands for)
    let mut spots: Vec<(u32, P, P, f64)> = Vec::new();
    for (i, (ps, ts)) in faces.iter().enumerate() {
        let begin = tris.len();
        for t in ts {
            let q = t.map(|k| ps[k as usize]);
            let c = cross(sub(q[1], q[0]), sub(q[2], q[0]));
            let a = 0.5 * len(c);
            if a > 0.0 {
                tris.push(q);
                normal.push(unit(c));
                face.push(i as u32);
                area[i] += a;
                vector[i] = along(vector[i], c, 0.5);
            }
        }
        let n = if area[i] > 0.0 { 24 + (24.0 * (area[i] / (round[i] * round[i]).max(1e-300) * 16.0).min(1.0)) as usize } else { 0 };
        let mut sum = 0.0;
        let mut k = 0;
        for j in begin..tris.len() {
            let q: [P; 3] = tris[j];
            sum += 0.5 * len(cross(sub(q[1], q[0]), sub(q[2], q[0])));
            while k < n && (k as f64 + 0.5) / n as f64 * area[i] <= sum * (1.0 + 1e-12) {
                let (mut u, mut v) = (((k + 1) as f64 * 0.754_877_666).fract(), ((k + 1) as f64 * 0.569_840_291).fract());
                if u + v > 1.0 {
                    (u, v) = (1.0 - u, 1.0 - v);
                }
                spots.push((i as u32, along(along(q[0], sub(q[1], q[0]), u), sub(q[2], q[0]), v), normal[j], area[i] / n as f64));
                k += 1;
            }
        }
    }
    let boxes: Vec<(P, P)> = tris
        .iter()
        .map(|q: &[P; 3]| {
            let f = |m: fn(f64, f64) -> f64| [0, 1, 2].map(|k| m(m(q[0][k], q[1][k]), q[2][k]));
            (f(f64::min), f(f64::max))
        })
        .collect();
    let mut md = Model { tris, normal, face, turn: part.iter().map(|p| p.1).collect(), tree: Bvh::new(&boxes) };
    // ---- which way is out: per connected piece, a ray that leaves the part for good passes an even number of skins from outside
    let mut of_part: HashMap<u32, Vec<usize>> = HashMap::new();
    for (k, s) in spots.iter().enumerate() {
        of_part.entry(part[s.0 as usize].0).or_default().push(k);
    }
    let mut ask: Vec<(u32, usize)> = Vec::new();
    for (&r, ks) in &of_part {
        let total: f64 = ks.iter().map(|&k| spots[k].3).sum();
        let (mut sum, mut n) = (0.0, 0);
        for &k in ks {
            sum += spots[k].3;
            while n < 60 && (n as f64 + 0.5) / 60.0 * total <= sum {
                ask.push((r, k));
                n += 1;
            }
        }
    }
    ask.sort_unstable();
    let ways: Vec<P> = (0..9)
        .map(|i| {
            let (z, a) = (1.0 - (2 * i + 1) as f64 / 9.0 + 0.013, 2.399_963 * i as f64 + 0.37);
            let r = (1.0 - z * z).max(0.0).sqrt();
            [r * a.cos(), r * a.sin(), z]
        })
        .collect();
    let votes = crate::par::map(&ask, 8, |&(_, k)| {
        let (f, p, n, _) = spots[k];
        let n = mul(n, md.turn[f as usize]);
        let mut v = 0.0;
        for &d in &ways {
            let c = dot(d, n);
            if c.abs() > 0.25 {
                let even = md.skins(p, d, NEAR) % 2 == 0;
                v += if even == (c > 0.0) { 1.0 } else { -1.0 };
            }
        }
        v
    });
    let mut vote: HashMap<u32, f64> = HashMap::new();
    for (&(r, _), v) in ask.iter().zip(&votes) {
        *vote.entry(r).or_default() += v;
    }
    for i in 0..nf {
        if vote.get(&part[i].0).copied().unwrap_or(0.0) < 0.0 {
            md.turn[i] = -md.turn[i];
        }
        vector[i] = mul(vector[i], md.turn[i]);
    }
    // ---- through the material
    let through = crate::par::map(&spots, 64, |&(f, p, n, _)| {
        let d = mul(n, -md.turn[f as usize]);
        md.first(p, d, NEAR, f64::INFINITY, true).filter(|h| h.out > FACING).map(|h| (h.t, md.face[h.tri as usize]))
    });
    let mut here: Vec<f64> = through.iter().zip(&spots).filter(|(_, s)| s.0 as usize == start).filter_map(|(h, _)| h.map(|h| h.0)).collect();
    here.sort_by(f64::total_cmp);
    let most = if thickness > 0.0 { thickness } else { here.get(here.len() / 2).map_or(f64::INFINITY, |t| 4.0 * t) };
    let found: Vec<(f64, f64)> = through.iter().zip(&spots).filter_map(|(h, s)| h.map(|h| (h.0, s.3)))
        .filter(|h| h.0 <= most).collect();
    let (t, mut limit) = usual(&found);
    if thickness > 0.0 {
        limit = thickness;
    }
    let bare: Vec<Contact> = shared.iter().map(|s| Contact { a: s.0 as usize, b: s.1 as usize, length: s.2, end: 0.0 }).collect();
    let mut out = Walls { area, end: vec![0.0; nf], wall: vec![0.0; nf], vector, thickness: t, limit, ..Default::default() };
    if t <= 0.0 || (0.5 * out.area.iter().sum::<f64>()).sqrt() < SLENDER * t {
        out.contacts = bare;
        return out;
    }
    let mut facing: HashMap<(u32, u32), (f64, f64)> = HashMap::new();
    let mut thick: Vec<(f64, f64)> = Vec::new();
    for (h, s) in through.iter().zip(&spots) {
        if let Some((d, g)) = h.filter(|h| h.0 <= limit) {
            let e = facing.entry((s.0, g)).or_default();
            e.0 += s.3;
            e.1 += s.3 * d;
            thick.push((d, s.3));
            if g != s.0 {
                out.wall[s.0 as usize] += s.3 / out.area[s.0 as usize];
            }
        }
    }
    out.opposite = facing.iter().map(|(&(a, b), &(w, d))| (a as usize, b as usize, w, d / w)).collect();
    out.opposite.sort_by_key(|x| (x.0, x.1));
    thick.sort_by(|a, b| a.0.total_cmp(&b.0));
    let total: f64 = thick.iter().map(|x| x.1).sum();
    let share = |q: f64| {
        let mut s = 0.0;
        thick.iter().find(|x| { s += x.1; s >= q * total }).or(thick.last()).map_or(0.0, |x| x.0)
    };
    out.range = (share(0.02), share(0.98));
    if !ends {
        out.contacts = bare;
        return out;
    }
    // ---- where the material ends: on the faces and beside their common edges
    let asked: Vec<(usize, bool)> = through.iter().map(|h| h.is_some_and(|h| h.0 <= limit)).enumerate().collect();
    let ended = crate::par::map(&asked, 32, |&(i, wall)| {
        let (f, p, n, _) = spots[i];
        !wall && md.ends(p, mul(n, md.turn[f as usize]), None, limit, t)
    });
    for (e, s) in ended.iter().zip(&spots) {
        if *e {
            out.end[s.0 as usize] += s.3 / out.area[s.0 as usize];
        }
    }
    let step: Vec<f64> = (0..nf).map(|i| (0.2 * t).min(0.3 * out.area[i] / round[i].max(1e-300))).collect();
    let mut places: Vec<(u32, u32)> = Vec::new();
    for (k, s) in shared.iter().enumerate() {
        let js = &pairs[&(s.0, s.1)];
        let n = js.len().min(9);
        places.extend((0..n).map(|i| (k as u32, js[(2 * i + 1) * js.len() / (2 * n)])));
    }
    let edge_ends = crate::par::map(&places, 16, |&(_, j)| {
        let j = &all[j as usize];
        let (na, nb) = (mul(j.na, md.turn[j.a as usize]), mul(j.nb, md.turn[j.b as usize]));
        // both sides meeting in a sharp edge
        if dot(na, nb) < -0.6 && dot(j.ma, nb) < 0.0 {
            return true;
        }
        md.ends(along(j.p, j.ma, step[j.a as usize]), na, Some(j.ma), limit, t)
            || md.ends(along(j.p, j.mb, step[j.b as usize]), nb, Some(j.mb), limit, t)
    });
    let mut sums = vec![(0.0, 0.0); shared.len()];
    for (&(k, j), &e) in places.iter().zip(&edge_ends) {
        let l = all[j as usize].length;
        sums[k as usize].0 += l;
        if e {
            sums[k as usize].1 += l;
        }
    }
    out.contacts = shared.iter().zip(&sums)
        .map(|(s, e)| Contact { a: s.0 as usize, b: s.1 as usize, length: s.2, end: if e.0 > 0.0 { e.1 / e.0 } else { 0.0 } }).collect();
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    fn quad(a: P, b: P, c: P, d: P) -> (Vec<P>, Vec<T>) {
        (vec![a, b, c, d], vec![[0, 1, 2], [0, 2, 3]])
    }

    /// A box, its faces in the order bottom, top, four sides; every second one turned over.
    fn plate(x: f64, y: f64, z: f64) -> Vec<(Vec<P>, Vec<T>)> {
        let mut f = vec![
            quad([0.0, 0.0, 0.0], [0.0, y, 0.0], [x, y, 0.0], [x, 0.0, 0.0]),
            quad([0.0, 0.0, z], [x, 0.0, z], [x, y, z], [0.0, y, z]),
            quad([0.0, 0.0, 0.0], [x, 0.0, 0.0], [x, 0.0, z], [0.0, 0.0, z]),
            quad([x, 0.0, 0.0], [x, y, 0.0], [x, y, z], [x, 0.0, z]),
            quad([x, y, 0.0], [0.0, y, 0.0], [0.0, y, z], [x, y, z]),
            quad([0.0, y, 0.0], [0.0, 0.0, 0.0], [0.0, 0.0, z], [0.0, y, z]),
        ];
        for k in [1, 3, 5] {
            for t in &mut f[k].1 {
                t.swap(1, 2);
            }
        }
        f
    }

    #[test]
    fn a_plate() {
        let (near, open) = neighbours(&plate(100.0, 80.0, 2.0)[1..], 0.1);
        assert_eq!(near.len(), 8);
        assert!((open.iter().map(|o| o.1).sum::<f64>() - 360.0).abs() < 1e-6, "{open:?}");
        let w = walls(&plate(100.0, 80.0, 2.0), 0.1, 0.0, 0, true);
        assert!((w.thickness - 2.0).abs() < 1e-9 && w.limit >= 4.0, "{w:?}");
        assert_eq!(w.contacts.len(), 12);
        for i in 0..2 {
            assert!(w.end[i] < 0.1 && w.wall[i] > 0.99, "{w:?}");
        }
        for i in 2..6 {
            assert!(w.end[i] > 0.85 && w.wall[i] == 0.0, "{i} {w:?}");
        }
        // the edges beside the rim end the wall, whichever way the faces were turned; the area vectors point outwards
        assert!(w.contacts.iter().all(|c| c.a > 1 || c.end > 0.7), "{:?}", w.contacts);
        let want: [P; 6] = [[0.0, 0.0, -8000.0], [0.0, 0.0, 8000.0], [0.0, -200.0, 0.0], [160.0, 0.0, 0.0], [0.0, 200.0, 0.0], [-160.0, 0.0, 0.0]];
        for (v, x) in w.vector.iter().zip(want) {
            assert!(len(sub(*v, x)) < 1e-6, "{v:?} {x:?}");
        }
    }

    #[test]
    fn a_step_is_no_end() {
        // a plate 2 mm thick with a step of 1.5 mm in its upper side: the riser is as narrow as a rim
        let y = 60.0;
        let f = vec![
            quad([0.0, 0.0, 0.0], [0.0, y, 0.0], [100.0, y, 0.0], [100.0, 0.0, 0.0]),
            quad([0.0, 0.0, 2.0], [50.0, 0.0, 2.0], [50.0, y, 2.0], [0.0, y, 2.0]),
            quad([50.0, 0.0, 2.0], [50.0, 0.0, 3.5], [50.0, y, 3.5], [50.0, y, 2.0]),
            quad([50.0, 0.0, 3.5], [100.0, 0.0, 3.5], [100.0, y, 3.5], [50.0, y, 3.5]),
            quad([0.0, y, 0.0], [0.0, 0.0, 0.0], [0.0, 0.0, 2.0], [0.0, y, 2.0]),
            quad([100.0, 0.0, 0.0], [100.0, y, 0.0], [100.0, y, 3.5], [100.0, 0.0, 3.5]),
        ];
        let w = walls(&f, 0.1, 0.0, 0, true);
        assert!(w.end[2] < 0.1 && w.end[4] > 0.8 && w.end[5] > 0.8, "{:?}", w.end);
        let c = |a, b| w.contacts.iter().find(|c| (c.a, c.b) == (a, b)).unwrap().end;
        assert!(c(1, 2) < 0.2 && c(2, 3) < 0.2, "{:?}", w.contacts);
    }

    #[test]
    fn two_bodies_touching() {
        // a plate on another one of the same size: at the edges between them four faces meet, those lying on each other do not go on
        let mut f = plate(100.0, 80.0, 2.0);
        f.extend(plate(100.0, 80.0, 2.0).into_iter().map(|(p, t)| (p.into_iter().map(|q| [q[0], q[1], q[2] + 2.0]).collect(), t)));
        let (near, open) = neighbours(&f, 0.1);
        assert!(near.iter().all(|n| (n.0, n.1) != (1, 6)) && open.iter().all(|o| o.1 == 0.0), "{near:?}");
        // (the upright edges of one plate end where those of the other begin: no contact)
        assert!(near.iter().all(|n| (n.3 > 0.99) == (n.0 == 1 || n.1 == 1 || n.0 == 6 || n.0 < 6 && n.1 >= 6)), "{near:?}");
    }

    #[test]
    fn nothing() {
        assert_eq!(walls(&[], 0.1, 0.0, 0, true).thickness, 0.0);
        assert_eq!(walls(&[(vec![], vec![])], 0.1, 0.0, 0, true).area, vec![0.0]);
    }
}
