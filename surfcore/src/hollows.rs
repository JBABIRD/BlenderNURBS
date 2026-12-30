// SPDX-License-Identifier: Apache-2.0
//! Inversions (Surface Checker): places where the outside of a skin is hollow in every direction, a shallow lake in a skin that is not. All lengths in mm.
//!
//! The faces are laid out in triangles and joined across their smooth shared edges. At every point the two principal curvatures are known, positive where the
//! surface bends towards the outside. A valley is hollow across and straight or bulged along; where both are positive the surface is a bowl.
//!
//! The depth is that of the water that can stand there. For an attitude of the part (the direction d that is up) the water rises from the lowest point until
//! it finds the lowest way out over the rim, or over a border of the skin: the depth is the height between the two, along d. Of all attitudes the one with the
//! deepest water counts, so the number does not depend on how the part stands. At the lowest point d is the surface's own normal.
//! First all faces are searched with points `step` apart, then the surroundings of each place again with fine ones.

use std::cmp::Reverse;
use std::collections::{BinaryHeap, HashMap, HashSet};

use crate::meshops::MeshTree;
use crate::par;
use crate::surfcheck::{area, Part, Run};
use crate::trimmesh::{simplify, Inside};
use crate::Vec3;

type Uv = (f64, f64);
type Seg = (Vec3, Vec3);

/// Curvature (1/mm) from which a direction counts as hollow: a radius of 10 km, 0.0003 mm over 100 mm.
const FLAT: f64 = 1e-7;
/// Points of a face in one direction, at least and at most.
const FEW: usize = 6;
const MANY: usize = 300;
/// A wall behind the skin is looked for up to this depth.
const WALL: f64 = 8.0;

/// One inversion.
#[derive(Clone, Debug, Default)]
pub struct Lake {
    pub depth: f64,
    /// the lowest point and the direction that is up
    pub bottom: Vec3,
    pub up: Vec3,
    /// where the water runs over
    pub spill: Vec3,
    /// of the area hollow in every direction: the sides of the smallest rectangle round it, its area
    pub length: f64,
    pub width: f64,
    pub area: f64,
    /// the smallest radius in it (a twentieth of the points may bend more: a torn corner is not meant)
    pub radius: f64,
    /// the share of its outline along borders of the skin (free ones and design edges)
    pub open: f64,
    /// the surfaces it covers, the largest share first
    pub faces: Vec<(usize, f64)>,
    /// how far behind its lowest point another surface lies back to back with it (0: none near)
    pub wall: f64,
    /// the area as triangles (three points each) and its outline
    pub fill: Vec<Vec3>,
    pub outline: Vec<Vec<Vec3>>,
}

#[derive(Default)]
pub struct Hollows {
    pub lakes: Vec<Lake>,
    /// triangles hollow in at least one direction: at each corner the point and smallest / largest curvature (-1..1; from 0 on a bowl; -2: not hollow)
    pub map: Vec<(Vec3, f64)>,
    /// the area looked at, and that hollow in every direction
    pub area: f64,
    pub hollow: f64,
    /// per surface: how much it bends towards the outside in all (the mean curvature times the area): the outside of a wall is the side with less of it
    pub bend: Vec<f64>,
}

struct Mesh {
    p: Vec<Vec3>,
    uv: Vec<Uv>,
    n: Vec<Vec3>,
    /// smallest and largest curvature towards the outside
    k: Vec<(f64, f64)>,
    tris: Vec<[usize; 3]>,
}

/// Values from `lo` to `hi` about `h` apart, those within `fine` (from, to, distance) closer together.
fn lines(lo: f64, hi: f64, n: usize, fine: Option<(f64, f64, usize)>) -> Vec<f64> {
    let even = |a: f64, b: f64, n: usize| (0..=n).map(move |i| if i == n { b } else { a + (b - a) * i as f64 / n as f64 });
    let Some((a, b, m)) = fine else { return even(lo, hi, n).collect() };
    let (a, b) = (a.max(lo), b.min(hi));
    if !(b > a) {
        return even(lo, hi, n).collect();
    }
    let part = |l: f64| ((n as f64 * l / (hi - lo)).ceil() as usize).max(1);
    let mut out: Vec<f64> = Vec::new();
    if a > lo {
        out.extend(even(lo, a, part(a - lo)));
        out.pop();
    }
    out.extend(even(a, b, m));
    if b < hi {
        out.pop();
        out.extend(even(b, hi, part(hi - b)));
    }
    out
}

/// A face in triangles. `sign`: 1 where its normal points outside, else -1. `window`: the part of (u, v) wanted fine, with the number of steps.
fn mesh(part: &Part, sign: f64, step: f64, window: Option<(Uv, Uv, usize)>) -> Mesh {
    let s = &part.surface;
    let ((mut u0, mut u1), (mut v0, mut v1)) = (s.domain_u(), s.domain_v());
    if part.trimmed {
        let (d0, d1) = ((u0, v0), (u1, v1));
        (u0, u1, v0, v1) = (f64::MAX, f64::MIN, f64::MAX, f64::MIN);
        for &(u, v) in part.loops.iter().flatten() {
            (u0, u1, v0, v1) = (u0.min(u), u1.max(u), v0.min(v), v1.max(v));
        }
        (u0, v0, u1, v1) = (u0.max(d0.0), v0.max(d0.1), u1.min(d1.0), v1.min(d1.1));
    }
    let mut out = Mesh { p: vec![], uv: vec![], n: vec![], k: vec![], tris: vec![] };
    if !(u1 > u0 && v1 > v0) {
        return out;
    }
    let long = |a: Uv, b: Uv| {
        let at = |t: f64| s.point(a.0 + (b.0 - a.0) * t, a.1 + (b.1 - a.1) * t);
        (0..8).map(|i| at(i as f64 / 8.0).distance(at((i + 1) as f64 / 8.0))).sum::<f64>()
    };
    let mid = (0.5 * (u0 + u1), 0.5 * (v0 + v1));
    let lu = long((u0, v0), (u1, v0)).max(long((u0, mid.1), (u1, mid.1))).max(long((u0, v1), (u1, v1)));
    let lv = long((u0, v0), (u0, v1)).max(long((mid.0, v0), (mid.0, v1))).max(long((u1, v0), (u1, v1)));
    let inner = |k: &[f64], a: f64, b: f64| {
        let mut n = 1;
        for w in k.windows(2) {
            n += (w[1] > w[0] && w[1] > a && w[1] < b) as usize;
        }
        n
    };
    // (three in each span, as long as they are not much closer than asked for)
    let count = |l: f64, spans: usize| ((l / step).ceil() as usize).max(FEW).max((3 * spans).min((3.0 * l / step).ceil() as usize)).min(MANY);
    let (nu, nv) = (count(lu, inner(&s.knots_u, u0, u1)), count(lv, inner(&s.knots_v, v0, v1)));
    let gu = lines(u0, u1, nu, window.map(|w| (w.0 .0, w.1 .0, w.2)));
    let gv = lines(v0, v1, nv, window.map(|w| (w.0 .1, w.1 .1, w.2)));
    let mut uv: Vec<Uv> = Vec::new();
    let mut tris: Vec<[usize; 3]> = Vec::new();
    let mut whole = !part.trimmed;
    if part.trimmed {
        // in steps, so that a triangle is about as long as wide
        let (su, sv) = (nu as f64 / (u1 - u0), nv as f64 / (v1 - v0));
        let to = |q: Uv| ((q.0 - u0) * su, (q.1 - v0) * sv);
        let near = |q: Uv| window.is_some_and(|w| q.0 >= w.0 .0 && q.0 <= w.1 .0 && q.1 >= w.0 .1 && q.1 <= w.1 .1);
        let fine = window.map_or(1.0, |w| (((w.1 .0 - w.0 .0) * su).max((w.1 .1 - w.0 .1) * sv) / w.2 as f64).clamp(0.01, 1.0));
        let mut pts: Vec<Uv> = Vec::new();
        let mut edges = Vec::new();
        let mut loops = Vec::new();
        for lp in &part.loops {
            let mut lp: Vec<Uv> = lp.iter().map(|&q| to(q)).collect();
            while lp.len() > 1 && lp[0] == lp[lp.len() - 1] {
                lp.pop();
            }
            let lp = simplify(&lp, 0.02 * fine);
            let m = lp.len();
            if m < 3 {
                continue;
            }
            let base = pts.len();
            for i in 0..m {
                let (a, b) = (lp[i], lp[(i + 1) % m]);
                let l = (b.0 - a.0).hypot(b.1 - a.1);
                let n = l.ceil().max(1.0) as usize;
                for j in 0..n {
                    let at = |t: f64| (a.0 + (b.0 - a.0) * t, a.1 + (b.1 - a.1) * t);
                    let (t0, t1) = (j as f64 / n as f64, (j + 1) as f64 / n as f64);
                    let c = at(0.5 * (t0 + t1));
                    let f = if near((u0 + c.0 / su, v0 + c.1 / sv)) { (l / n as f64 / fine).ceil().max(1.0) as usize } else { 1 };
                    pts.extend((0..f).map(|k| at(t0 + (t1 - t0) * k as f64 / f as f64)));
                }
            }
            let n = pts.len() - base;
            edges.extend((0..n).map(|k| (base + k, base + (k + 1) % n)));
            loops.push(pts[base..].to_vec());
        }
        let inside = Inside::new(&loops);
        for &v in &gv {
            for &u in &gu {
                let q = to((u, v));
                if inside.test(q.0, q.1) {
                    pts.push(q);
                }
            }
        }
        if let Some(t) = crate::cdt::triangulate(&pts, &edges) {
            for t in t {
                let (a, b, c) = (pts[t[0]], pts[t[1]], pts[t[2]]);
                let flat = ((b.0 - a.0) * (c.1 - a.1) - (b.1 - a.1) * (c.0 - a.0)).abs() < 1e-9;
                if !flat && inside.test((a.0 + b.0 + c.0) / 3.0, (a.1 + b.1 + c.1) / 3.0) {
                    tris.push(t);
                }
            }
            uv = pts.iter().map(|q| ((u0 + q.0 / su).clamp(u0, u1), (v0 + q.1 / sv).clamp(v0, v1))).collect();
        } else {
            whole = true;
        }
    }
    if whole {
        // (trims that cross: the cells wholly inside)
        let (n, m) = (gu.len(), gv.len());
        uv = gv.iter().flat_map(|&v| gu.iter().map(move |&u| (u, v))).collect();
        let inside = Inside::new(&part.loops);
        let ok: Vec<bool> = uv.iter().map(|q| !part.trimmed || inside.test(q.0, q.1)).collect();
        for j in 0..m - 1 {
            for i in 0..n - 1 {
                let a = j * n + i;
                let q = [a, a + 1, a + n + 1, a + n];
                for t in if (i + j) % 2 == 0 { [[0, 1, 2], [0, 2, 3]] } else { [[0, 1, 3], [1, 2, 3]] } {
                    let t = t.map(|c| q[c]);
                    if t.iter().all(|&c| ok[c]) {
                        tris.push(t);
                    }
                }
            }
        }
    }
    let mut new = vec![usize::MAX; uv.len()];
    for t in &mut tris {
        for i in t.iter_mut() {
            if new[*i] == usize::MAX {
                new[*i] = out.uv.len();
                out.uv.push(uv[*i]);
            }
            *i = new[*i];
        }
    }
    for &(u, v) in &out.uv {
        let d = s.derivatives(u, v, 2);
        let (a, b) = (d[1][0], d[0][1]);
        let c = a.cross(b);
        let n = s.unit_normal(u, v, a, b) * sign;
        let (e, f, g) = (a.dot(a), a.dot(b), b.dot(b));
        let det = e * g - f * f;
        out.p.push(d[0][0]);
        out.n.push(n);
        // (at a pole there is no curvature to read)
        out.k.push(if c.norm() > 1e-7 * (e + g) && det > 0.0 {
            let (l, m, k) = (d[2][0].dot(n), d[1][1].dot(n), d[0][2].dot(n));
            let h = 0.5 * (e * k - 2.0 * f * m + g * l) / det;
            let r = (h * h - (l * k - m * m) / det).max(0.0).sqrt();
            (h - r, h + r)
        } else {
            (-FLAT, FLAT)
        });
    }
    // (turned to the outside, so that a view shows them from there only)
    for t in &mut tris {
        let [a, b, c] = t.map(|i| out.p[i]);
        if (b - a).cross(c - a).dot(out.n[t[0]] + out.n[t[1]] + out.n[t[2]]) < 0.0 {
            t.swap(1, 2);
        }
    }
    out.tris = tris;
    out
}

/// Faces in triangles, joined.
struct Skin {
    p: Vec<Vec3>,
    uv: Vec<Uv>,
    n: Vec<Vec3>,
    k: Vec<(f64, f64)>,
    face: Vec<u32>,
    tris: Vec<[u32; 3]>,
    /// the neighbours of point i: next[first[i]..first[i + 1]]
    first: Vec<u32>,
    next: Vec<u32>,
    /// on a border of the skin: the water runs off
    edge: Vec<bool>,
    /// the triangles' sides along borders of the skin
    free: Vec<(u32, u32)>,
}

fn away(p: Vec3, s: &Seg) -> f64 {
    let d = s.1 - s.0;
    let l = d.norm2();
    let t = if l > 0.0 { ((p - s.0).dot(d) / l).clamp(0.0, 1.0) } else { 0.0 };
    (s.0 + d * t).distance(p)
}

impl Skin {
    fn new(meshes: Vec<(usize, Mesh)>, joints: &[(usize, usize, Vec<Vec3>, f64)]) -> Skin {
        let total: usize = meshes.iter().map(|m| m.1.p.len()).sum();
        let mut s = Skin { p: Vec::with_capacity(total), uv: Vec::with_capacity(total), n: Vec::with_capacity(total), k: Vec::with_capacity(total),
                           face: Vec::with_capacity(total), tris: Vec::new(), first: Vec::new(), next: Vec::new(), edge: vec![false; total], free: Vec::new() };
        // (each face's sides without a second triangle)
        let mut borders: HashMap<usize, Vec<(u32, u32)>> = HashMap::new();
        let mut links: Vec<(u32, u32)> = Vec::new();
        let bare: Vec<Vec<(u32, u32)>> = par::map(&meshes, 8, |(_, m)| {
            let mut e: Vec<(usize, usize, usize, usize)> = m.tris.iter().flat_map(|t| [(t[0], t[1]), (t[1], t[2]), (t[2], t[0])])
                .map(|(a, b)| (a.min(b), a.max(b), a, b)).collect();
            e.sort_unstable();
            let one = |i: usize| (i == 0 || (e[i - 1].0, e[i - 1].1) != (e[i].0, e[i].1)) && (i + 1 == e.len() || (e[i + 1].0, e[i + 1].1) != (e[i].0, e[i].1));
            (0..e.len()).filter(|&i| one(i)).map(|i| (e[i].2 as u32, e[i].3 as u32)).collect()
        });
        for ((f, m), b) in meshes.into_iter().zip(bare) {
            let o = s.p.len() as u32;
            s.tris.extend(m.tris.iter().map(|t| t.map(|i| i as u32 + o)));
            s.face.extend(std::iter::repeat_n(f as u32, m.p.len()));
            s.p.extend(m.p);
            s.uv.extend(m.uv);
            s.n.extend(m.n);
            s.k.extend(m.k);
            borders.insert(f, b.into_iter().map(|(a, b)| (a + o, b + o)).collect());
        }
        for t in &s.tris {
            links.extend([(t[0], t[1]), (t[1], t[2]), (t[2], t[0])]);
        }
        // across the joints: each point of one border with both ends of the nearest side of the other
        let p = &s.p;
        let got = par::map(joints, 8, |(a, b, line, gap)| {
            let (Some(ba), Some(bb)) = (borders.get(a), borders.get(b)) else { return (Vec::new(), Vec::new()) };
            let segs: Vec<Seg> = line.windows(2).map(|w| (w[0], w[1])).collect();
            // the sides that run along the joint, with their place on it
            let along = |sides: &[(u32, u32)]| -> Vec<(u32, u32)> {
                let (mut lo, mut hi) = (line[0], line[0]);
                for q in line {
                    lo = Vec3::new(lo.x.min(q.x), lo.y.min(q.y), lo.z.min(q.z));
                    hi = Vec3::new(hi.x.max(q.x), hi.y.max(q.y), hi.z.max(q.z));
                }
                sides.iter().copied().filter(|&(i, j)| {
                    let (x, y) = (p[i as usize], p[j as usize]);
                    let l = x.distance(y);
                    let m = (x + y) * 0.5;
                    let tol = gap + 0.12 * l + 1e-3;
                    if m.x < lo.x - tol || m.y < lo.y - tol || m.z < lo.z - tol || m.x > hi.x + tol || m.y > hi.y + tol || m.z > hi.z + tol {
                        return false;
                    }
                    let Some(c) = segs.iter().min_by(|a, b| away(m, a).total_cmp(&away(m, b))) else { return false };
                    // (not a side that starts at the joint's end and leaves it)
                    away(m, c) <= tol && (l <= 1e-3 || (y - x).dot(c.1 - c.0).abs() >= 0.7 * l * c.0.distance(c.1))
                }).collect()
            };
            let (sa, sb) = (along(&ba), along(&bb));
            let mut links = Vec::new();
            for (from, to) in [(&sa, &sb), (&sb, &sa)] {
                let mut pts: Vec<u32> = from.iter().flat_map(|e| [e.0, e.1]).collect();
                pts.sort_unstable();
                pts.dedup();
                for i in pts {
                    let q = p[i as usize];
                    let near = to.iter().filter(|e| e.0 != i && e.1 != i)
                        .map(|e| (away(q, &(p[e.0 as usize], p[e.1 as usize])), e)).min_by(|x, y| x.0.total_cmp(&y.0));
                    if let Some((d, e)) = near {
                        if d <= gap + 0.5 * p[e.0 as usize].distance(p[e.1 as usize]) + 1e-3 {
                            links.extend([(i, e.0), (i, e.1)]);
                        }
                    }
                }
            }
            (links, [sa, sb].concat())
        });
        let mut shut: HashSet<(u32, u32)> = HashSet::new();
        for (l, e) in got {
            links.extend(l);
            shut.extend(e);
        }
        for b in borders.values() {
            for e in b {
                // (an edge drawn together to a point is no border)
                if !shut.contains(e) && s.p[e.0 as usize].distance(s.p[e.1 as usize]) > 1e-6 {
                    s.edge[e.0 as usize] = true;
                    s.edge[e.1 as usize] = true;
                    s.free.push(*e);
                }
            }
        }
        s.free.sort_unstable();
        let mut deg = vec![0u32; total + 1];
        for &(a, b) in &links {
            deg[a as usize + 1] += 1;
            deg[b as usize + 1] += 1;
        }
        for i in 0..total {
            deg[i + 1] += deg[i];
        }
        let mut at = deg.clone();
        s.next = vec![0; 2 * links.len()];
        for &(a, b) in &links {
            s.next[at[a as usize] as usize] = b;
            at[a as usize] += 1;
            s.next[at[b as usize] as usize] = a;
            at[b as usize] += 1;
        }
        s.first = deg;
        s
    }

    fn near(&self, i: u32) -> &[u32] {
        &self.next[self.first[i as usize] as usize..self.first[i as usize + 1] as usize]
    }

    fn bowl(&self, i: u32) -> bool {
        self.k[i as usize].0 > FLAT
    }

    /// The connected areas hollow in every direction: per point its number (u32::MAX: none), and their points.
    fn areas(&self) -> (Vec<u32>, Vec<Vec<u32>>) {
        let mut of = vec![u32::MAX; self.p.len()];
        let mut out: Vec<Vec<u32>> = Vec::new();
        for i in 0..self.p.len() as u32 {
            if of[i as usize] != u32::MAX || !self.bowl(i) {
                continue;
            }
            let c = out.len() as u32;
            of[i as usize] = c;
            let mut all = vec![i];
            let mut k = 0;
            while k < all.len() {
                for &j in self.near(all[k]) {
                    if of[j as usize] == u32::MAX && self.bowl(j) {
                        of[j as usize] = c;
                        all.push(j);
                    }
                }
                k += 1;
            }
            out.push(all);
        }
        (of, out)
    }

    /// The water from point `b` on when `d` is up. A dam lower than `noise` before still lower ground holds nothing: it runs on.
    fn water(&self, b: u32, d: Vec3, noise: f64) -> Water {
        let o = self.p[b as usize];
        let h = |i: u32| (self.p[i as usize] - o).dot(d);
        let mut seen: HashSet<u32, Quick> = HashSet::default();
        seen.insert(b);
        let mut open = BinaryHeap::from([Reverse((Num(0.0), b))]);
        let mut got: Vec<(f64, u32)> = Vec::new();
        let (mut low, mut level, mut bottom, mut spill) = (0.0, 0.0f64, b, b);
        while let Some(Reverse((Num(x), i))) = open.pop() {
            if x < low {
                if level - low > noise {
                    break;
                }
                (low, level, bottom, spill) = (x, x, i, i);
            }
            if x > level {
                (level, spill) = (x, i);
            }
            if self.edge[i as usize] || got.len() > 400_000 || (got.len() > 20_000 && level - low <= noise) {
                break;
            }
            got.push((x, i));
            for &j in self.near(i) {
                if seen.insert(j) {
                    open.push(Reverse((Num(h(j)), j)));
                }
            }
        }
        let wet = got.into_iter().filter(|g| g.0 < level).map(|g| g.1).collect();
        Water { depth: level - low, bottom, spill, up: d, wet }
    }

    /// The deepest water over all attitudes, from the attitude and the place of `w` on; `turn`: the first change (radians).
    fn deepest(&self, mut w: Water, turn: f64, noise: f64, ours: &dyn Fn(&Water) -> bool) -> Water {
        let mut t = turn.clamp(1e-6, 0.3);
        let (mut left, least) = (60, t / 20.0);
        // (step by step only as long as no water stands)
        while w.depth <= noise && t > least && left > 0 {
            let x = w.up.cross(if w.up.x.abs() < 0.7 { Vec3::new(1.0, 0.0, 0.0) } else { Vec3::new(0.0, 1.0, 0.0) }).normalized(1e-300).unwrap_or(Vec3::ZERO);
            let y = w.up.cross(x);
            let mut best: Option<Water> = None;
            for a in 0..6 {
                let a = a as f64 * std::f64::consts::FRAC_PI_3 + t * 1e3;
                let Some(d) = (w.up + (x * a.cos() + y * a.sin()) * t).normalized(1e-300) else { continue };
                let c = self.water(w.bottom, d, noise);
                left -= 1;
                if c.depth > best.as_ref().map_or(w.depth, |b| b.depth) && ours(&c) {
                    best = Some(c);
                }
            }
            match best {
                Some(b) => {
                    let small = b.depth - w.depth < 1e-3 * b.depth;
                    w = b;
                    if small {
                        t *= 0.5;
                    }
                }
                None => t *= 0.4,
            }
        }
        // the last bit: between the ways out found so far the best attitude is known exactly (a small linear problem); it shows the next way out
        for _ in 0..5 {
            let was = w.depth;
            let mut ways: Vec<(Vec3, Vec3)> = Vec::new();
            let mut far = w.depth / w.wet.iter().fold(1e-3f64, |m, &i| m.max(self.p[i as usize].distance(self.p[w.bottom as usize])));
            let end = 1e-3 * far;
            for _ in 0..60 {
                if !(w.depth > noise && far > end) {
                    break;
                }
                let b = self.p[w.bottom as usize];
                if ways.is_empty() {
                    ways.push((self.p[w.spill as usize], w.up));
                }
                let x = w.up.cross(if w.up.x.abs() < 0.7 { Vec3::new(1.0, 0.0, 0.0) } else { Vec3::new(0.0, 1.0, 0.0) }).normalized(1e-300).unwrap_or(Vec3::ZERO);
                let y = w.up.cross(x);
                // (the lowest point moves on with the attitude, the water gets a little deeper by that)
                let k = self.k[w.bottom as usize];
                let more = if k.0 > FLAT { 0.25 / k.0 + 0.25 / k.1 } else { 0.0 };
                // (and a way out found in another attitude has moved up along the rim: about as much again)
                let c = 0.7 * more;
                let sides: Vec<[f64; 3]> = ways.iter().map(|&(s, d)| {
                    let (r, tx, ty) = (s - b, d.dot(x), d.dot(y));
                    [r.dot(x) - 2.0 * c * tx, r.dot(y) - 2.0 * c * ty, r.dot(w.up) + c * (tx * tx + ty * ty)]
                }).collect();
                let (tx, ty, z) = highest(&sides, more + c, far);
                if !(z > w.depth * 1.0003) {
                    far *= 0.4;
                    continue;
                }
                let Some(d) = (w.up + x * tx + y * ty).normalized(1e-300) else { break };
                let c = self.water(w.bottom, d, noise);
                // (turned so far that the water has run out: its way tells nothing about this rim)
                if c.depth > 0.3 * w.depth {
                    ways.push((self.p[c.spill as usize], d));
                }
                if c.depth > w.depth && ours(&c) {
                    w = c;
                } else {
                    far *= 0.5;
                }
                if ways.len() > 16 {
                    ways.remove(0);
                }
            }
            if !(w.depth > 1.002 * was) {
                break;
            }
        }
        w
    }

    fn size(&self, pts: &[u32]) -> f64 {
        let (mut lo, mut hi) = (self.p[pts[0] as usize], self.p[pts[0] as usize]);
        for &i in pts {
            let q = self.p[i as usize];
            lo = Vec3::new(lo.x.min(q.x), lo.y.min(q.y), lo.z.min(q.z));
            hi = Vec3::new(hi.x.max(q.x), hi.y.max(q.y), hi.z.max(q.z));
        }
        lo.distance(hi)
    }

    /// The deepest water in area `c` with the points `pts`.
    fn lake(&self, of: &[u32], c: u32, pts: &[u32], noise: f64) -> Option<Water> {
        let size = self.size(pts).max(1e-3);
        let bend = pts.iter().fold(0.0f64, |m, &i| m.max(self.k[i as usize].0));
        let mean = pts.iter().fold(Vec3::ZERO, |m, &i| m + self.n[i as usize]).normalized(1e-6);
        // the mean attitude, and those of a few places far from each other
        let mut from: Vec<(u32, Vec3)> = Vec::new();
        if let Some(d) = mean {
            let o = self.p[pts[0] as usize];
            let low = pts.iter().copied().min_by(|&a, &b| (self.p[a as usize] - o).dot(d).total_cmp(&(self.p[b as usize] - o).dot(d)))?;
            from.push((low, d));
        }
        let strong = pts.iter().copied().max_by(|&a, &b| self.k[a as usize].0.total_cmp(&self.k[b as usize].0))?;
        from.push((strong, self.n[strong as usize]));
        if pts.len() > 40 {
            let some: Vec<u32> = pts.iter().copied().step_by(pts.len().div_ceil(400)).collect();
            for _ in 0..4 {
                let far = some.iter().copied().map(|i| (from.iter().fold(f64::MAX, |m, f| m.min(self.p[f.0 as usize].distance(self.p[i as usize]))), i))
                    .max_by(|a, b| a.0.total_cmp(&b.0))?;
                from.push((far.1, self.n[far.1 as usize]));
            }
        }
        let ours = |w: &Water| of[w.bottom as usize] == c || w.wet.iter().any(|&i| of[i as usize] == c);
        let turn = (bend * size).clamp(1e-6, 0.2);
        let mut best: Option<Water> = None;
        for (b, d) in from {
            let w = self.water(b, d, noise);
            // (what bends so little over its size cannot hold anything worth it; nor needs an attitude be found)
            let w = if bend * size * size > 0.5 * noise { self.deepest(w, turn, noise, &ours) } else { w };
            if ours(&w) && w.depth > best.as_ref().map_or(0.0, |b| b.depth) {
                best = Some(w);
            }
        }
        best
    }
}

/// The turn (x, y), at most `far` each way, at which the lowest of the planes z = s[0] x + s[1] y + s[2] is highest
/// with `more` (x^2 + y^2) on top, and that height.
fn highest(sides: &[[f64; 3]], more: f64, far: f64) -> (f64, f64, f64) {
    let low = |x: f64, y: f64| sides.iter().fold(f64::MAX, |m, s| m.min(s[0] * x + s[1] * y + s[2])) + more * (x * x + y * y);
    let mut best = (0.0, 0.0, low(0.0, 0.0));
    let mut look = |x: f64, y: f64| {
        if x.abs() <= far * (1.0 + 1e-9) && y.abs() <= far * (1.0 + 1e-9) {
            let z = low(x, y);
            if z > best.2 {
                best = (x, y, z);
            }
        }
    };
    // (the best place is a corner: of three planes, of two and the limit, or of one and two limits)
    for (x, y) in [(far, far), (-far, far), (far, -far), (-far, -far)] {
        look(x, y);
    }
    for i in 0..sides.len() {
        for j in 0..i {
            let e = [sides[i][0] - sides[j][0], sides[i][1] - sides[j][1], sides[j][2] - sides[i][2]];
            for l in [far, -far] {
                if e[1] != 0.0 {
                    look(l, (e[2] - e[0] * l) / e[1]);
                }
                if e[0] != 0.0 {
                    look((e[2] - e[1] * l) / e[0], l);
                }
            }
            for k in 0..j {
                let f = [sides[i][0] - sides[k][0], sides[i][1] - sides[k][1], sides[k][2] - sides[i][2]];
                let det = e[0] * f[1] - e[1] * f[0];
                if det != 0.0 {
                    look((e[2] * f[1] - e[1] * f[2]) / det, (e[0] * f[2] - e[2] * f[0]) / det);
                }
            }
        }
    }
    best
}

struct Water {
    depth: f64,
    bottom: u32,
    spill: u32,
    up: Vec3,
    /// the points under water
    wet: Vec<u32>,
}

/// Hashing of point numbers: a multiplication is enough.
#[derive(Default, Clone, Copy)]
struct Mix(u64);
impl std::hash::Hasher for Mix {
    fn finish(&self) -> u64 {
        self.0 ^ (self.0 >> 32)
    }
    fn write(&mut self, b: &[u8]) {
        for &x in b {
            self.write_u32(x as u32);
        }
    }
    fn write_u32(&mut self, i: u32) {
        self.0 = (self.0 ^ i as u64).wrapping_mul(0x9E37_79B9_7F4A_7C15);
    }
}
type Quick = std::hash::BuildHasherDefault<Mix>;

#[derive(Clone, Copy, PartialEq)]
struct Num(f64);
impl Eq for Num {}
impl PartialOrd for Num {
    fn partial_cmp(&self, o: &Num) -> Option<std::cmp::Ordering> {
        Some(self.cmp(o))
    }
}
impl Ord for Num {
    fn cmp(&self, o: &Num) -> std::cmp::Ordering {
        self.0.total_cmp(&o.0)
    }
}

/// Lakes with one water taken together: (the deepest water, the areas it lies in).
fn gathered(of: &[u32], found: Vec<(u32, Water)>) -> Vec<(Water, Vec<u32>)> {
    let mut found = found;
    found.sort_by(|a, b| b.1.depth.total_cmp(&a.1.depth).then(a.0.cmp(&b.0)));
    let mut out: Vec<(Water, Vec<u32>)> = Vec::new();
    let mut taken: HashMap<u32, usize> = HashMap::new();
    let mut under: HashMap<u32, usize> = HashMap::new();
    for (c, w) in found {
        if let Some(&k) = taken.get(&c).or_else(|| under.get(&w.bottom)) {
            taken.insert(c, k);
            if !out[k].1.contains(&c) {
                out[k].1.push(c);
            }
            continue;
        }
        let k = out.len();
        let mut all = vec![c];
        for &i in &w.wet {
            under.entry(i).or_insert(k);
            let a = of[i as usize];
            if a != u32::MAX && taken.get(&a).is_none_or(|&t| t == k) && !all.contains(&a) {
                all.push(a);
            }
        }
        for &a in &all {
            taken.insert(a, k);
        }
        out.push((w, all));
    }
    out
}

/// The part of a triangle where the value at its corners is above 0: a polygon, and the side cut by the border of it.
fn above(p: [Vec3; 3], v: [f64; 3]) -> (Vec<Vec3>, Option<[(usize, usize, Vec3); 2]>) {
    let (mut poly, mut cut) = (Vec::with_capacity(4), Vec::with_capacity(2));
    for i in 0..3 {
        let j = (i + 1) % 3;
        if v[i] > 0.0 {
            poly.push(p[i]);
        }
        if (v[i] > 0.0) != (v[j] > 0.0) {
            // (from the same end whichever triangle asks, so that both get the same point)
            let q = p[i] + (p[j] - p[i]) * (v[i] / (v[i] - v[j]));
            poly.push(q);
            cut.push((i, j, q));
        }
    }
    let cut = if cut.len() == 2 { Some([cut[0], cut[1]]) } else { None };
    (poly, cut)
}

/// Sides of the smallest rectangle round the points, seen along `d`: (longer, shorter).
fn rectangle(pts: &[Vec3], d: Vec3) -> (f64, f64) {
    let x = d.cross(if d.x.abs() < 0.7 { Vec3::new(1.0, 0.0, 0.0) } else { Vec3::new(0.0, 1.0, 0.0) }).normalized(1e-300).unwrap_or(Vec3::ZERO);
    let y = d.cross(x);
    let flat: Vec<Uv> = pts.iter().map(|p| (p.dot(x), p.dot(y))).collect();
    let mut best = (f64::MAX, 0.0, 0.0);
    for k in 0..45 {
        let (s, c) = (k as f64 * 2.0f64).to_radians().sin_cos();
        let mut b = (f64::MAX, f64::MIN, f64::MAX, f64::MIN);
        for q in &flat {
            let (a, e) = (q.0 * c + q.1 * s, q.1 * c - q.0 * s);
            b = (b.0.min(a), b.1.max(a), b.2.min(e), b.3.max(e));
        }
        let (l, w) = (b.1 - b.0, b.3 - b.2);
        if l * w < best.0 {
            best = (l * w, l.max(w), l.min(w));
        }
    }
    (best.1, best.2)
}

/// Pieces (the ends told by keys) strung together.
fn strung(pieces: Vec<([(u32, u32); 2], [Vec3; 2])>) -> Vec<Vec<Vec3>> {
    let mut at: HashMap<(u32, u32), Vec<usize>> = HashMap::new();
    for (i, p) in pieces.iter().enumerate() {
        at.entry(p.0[0]).or_default().push(i);
        at.entry(p.0[1]).or_default().push(i);
    }
    let mut used = vec![false; pieces.len()];
    let mut out = Vec::new();
    for i in 0..pieces.len() {
        if used[i] {
            continue;
        }
        used[i] = true;
        let mut ways = [vec![], vec![]];
        for (e, way) in ways.iter_mut().enumerate() {
            let mut key = pieces[i].0[e];
            way.push(pieces[i].1[e]);
            while let Some(&j) = at[&key].iter().find(|&&j| !used[j]) {
                used[j] = true;
                let o = if pieces[j].0[0] == key { 1 } else { 0 };
                way.push(pieces[j].1[o]);
                key = pieces[j].0[o];
            }
        }
        let [mut a, b] = ways;
        a.reverse();
        a.extend(b);
        out.push(a);
    }
    out
}

fn told(skin: &Skin, of: &[u32], w: &Water, areas: &HashSet<u32>, near: &[u32]) -> Lake {
    let key = |a: u32, b: u32| (a.min(b), a.max(b));
    let mut lake = Lake { depth: w.depth, bottom: skin.p[w.bottom as usize], up: w.up, spill: skin.p[w.spill as usize], ..Lake::default() };
    let (mut pieces, mut around, mut free) = (Vec::new(), 0.0, 0.0);
    let mut faces: HashMap<u32, f64> = HashMap::new();
    let mut bend: Vec<f64> = Vec::new();
    for &t in near {
        let t = skin.tris[t as usize];
        if !t.iter().any(|&i| areas.contains(&of[i as usize])) {
            continue;
        }
        let v = t.map(|i| skin.k[i as usize].0 - FLAT);
        let (poly, cut) = above(t.map(|i| skin.p[i as usize]), v);
        for i in t {
            if skin.bowl(i) {
                bend.push(skin.k[i as usize].1);
            }
        }
        for j in 1..poly.len() - 1 {
            lake.fill.extend([poly[0], poly[j], poly[j + 1]]);
            *faces.entry(skin.face[t[0] as usize]).or_default() += 0.5 * (poly[j] - poly[0]).cross(poly[j + 1] - poly[0]).norm();
        }
        if let Some([a, b]) = cut {
            around += a.2.distance(b.2);
            pieces.push(([key(t[a.0], t[a.1]), key(t[b.0], t[b.1])], [a.2, b.2]));
        }
        for i in 0..3 {
            let (a, b) = (t[i], t[(i + 1) % 3]);
            if !(skin.edge[a as usize] && skin.edge[b as usize]) || (v[i] <= 0.0 && v[(i + 1) % 3] <= 0.0) || skin.free.binary_search(&(a, b)).is_err() {
                continue;
            }
            // along a border of the skin
            let (pa, pb, va, vb) = (skin.p[a as usize], skin.p[b as usize], v[i], v[(i + 1) % 3]);
            let c = pa + (pb - pa) * (va / (va - vb));
            let (x, y) = match (va > 0.0, vb > 0.0) {
                (true, true) => (((a, a), pa), ((b, b), pb)),
                (true, false) => (((a, a), pa), (key(a, b), c)),
                _ => ((key(a, b), c), ((b, b), pb)),
            };
            let l = x.1.distance(y.1);
            around += l;
            free += l;
            pieces.push(([x.0, y.0], [x.1, y.1]));
        }
    }
    lake.outline = strung(pieces);
    lake.open = if around > 0.0 { free / around } else { 0.0 };
    lake.area = faces.values().sum();
    bend.sort_unstable_by(|a, b| a.total_cmp(b));
    lake.radius = 1.0 / bend.get(bend.len() * 19 / 20).copied().unwrap_or(0.0).max(1e-12);
    (lake.length, lake.width) = if lake.fill.is_empty() { (0.0, 0.0) } else { rectangle(&lake.fill, w.up) };
    lake.faces = faces.into_iter().map(|(f, a)| (f as usize, a)).collect();
    lake.faces.sort_by(|a, b| b.1.total_cmp(&a.1).then(a.0.cmp(&b.0)));
    lake
}

/// The inversions of the skin(s) made of `parts`. `outside`: per surface 1 where its normal points outside, -1 where inside, 0: left out. `joints`: the shared edges
/// the skin goes on over, with their largest gap. `step`: distance of the points of the first search. `least`: shallower ones are not worth it.
pub fn hollows(parts: &[Part], outside: &[f64], runs: &[Run], joints: &[(usize, f64)], step: f64, least: f64) -> Hollows {
    let which: Vec<usize> = (0..parts.len()).filter(|&i| outside.get(i).is_some_and(|&o| o != 0.0)).collect();
    // (not more than one and a half million points)
    let step = step.max((par::map(&which, 16, |&i| area(&parts[i])).iter().sum::<f64>() / 1.5e6).sqrt());
    let joints: Vec<(usize, usize, Vec<Vec3>, f64)> = par::map(joints, 16, |&(r, gap)| (runs[r].a, runs[r].b, runs[r].line(parts, step), gap))
        .into_iter().filter(|j| j.2.len() > 1 && outside[j.0] != 0.0 && outside[j.1] != 0.0).collect();
    let skin = Skin::new(par::map(&which, 4, |&i| (i, mesh(&parts[i], outside[i], step, None))), &joints);
    let mut out = Hollows { bend: vec![0.0; parts.len()], ..Hollows::default() };
    for t in &skin.tris {
        let (p, k) = (t.map(|i| skin.p[i as usize]), t.map(|i| skin.k[i as usize]));
        let a = 0.5 * (p[1] - p[0]).cross(p[2] - p[0]).norm();
        out.area += a;
        out.bend[skin.face[t[0] as usize] as usize] += a * k.iter().map(|k| k.0 + k.1).sum::<f64>() / 6.0;
        if k.iter().all(|k| k.0 > FLAT) {
            out.hollow += a;
        }
        // (from a radius of 100 m on)
        if k.iter().any(|k| k.1 > 1e-5) {
            out.map.extend((0..3).map(|i| (p[i], if k[i].1 > 1e-5 { (k[i].0 / k[i].1).max(-1.0) } else { -2.0 })));
        }
    }
    let (of, areas) = skin.areas();
    let noise = 0.25 * least;
    let ids: Vec<u32> = (0..areas.len() as u32).collect();
    let found: Vec<(u32, Water)> = par::map(&ids, 4, |&c| skin.lake(&of, c, &areas[c as usize], noise).map(|w| (c, w))).into_iter().flatten().collect();
    let mut lakes = gathered(&of, found);
    lakes.retain(|l| l.0.depth > 0.7 * least);
    if lakes.is_empty() {
        return out;
    }
    // the triangles of each area
    let mut tris: Vec<Vec<u32>> = vec![Vec::new(); areas.len()];
    for (i, t) in skin.tris.iter().enumerate() {
        let mut c = t.map(|k| of[k as usize]);
        c.sort_unstable();
        for k in 0..3 {
            if c[k] != u32::MAX && (k == 0 || c[k] != c[k - 1]) {
                tris[c[k] as usize].push(i as u32);
            }
        }
    }
    let mut beside: HashMap<usize, Vec<usize>> = HashMap::new();
    for (i, j) in joints.iter().enumerate() {
        beside.entry(j.0).or_default().push(i);
        beside.entry(j.1).or_default().push(i);
    }
    out.lakes = par::map(&lakes, 1, |(w, all)| {
        let set: HashSet<u32> = all.iter().copied().collect();
        let near: Vec<u32> = all.iter().flat_map(|&a| tris[a as usize].iter().copied()).collect::<std::collections::BTreeSet<_>>().into_iter().collect();
        let first = told(&skin, &of, w, &set, &near);
        fine(parts, outside, &joints, &beside, &skin, &areas, w, all, &first, step, noise).unwrap_or(first)
    });
    out.lakes.retain(|l| l.depth >= least);
    walls(parts, outside, &mut out.lakes);
    out.lakes.sort_by(|a, b| b.depth.total_cmp(&a.depth));
    out
}

/// A lake once more with 100 points over it.
#[allow(clippy::too_many_arguments)]
fn fine(parts: &[Part], outside: &[f64], joints: &[(usize, usize, Vec<Vec3>, f64)], beside: &HashMap<usize, Vec<usize>>, skin: &Skin, areas: &[Vec<u32>], w: &Water,
        all: &[u32], first: &Lake, step: f64, noise: f64) -> Option<Lake> {
    let size = first.length.max(skin.size(&w.wet));
    if !(size > 0.0) || size / 100.0 > 0.9 * step {
        return None;
    }
    // per face the window in (u, v) with the water and the hollow area
    let mut win: HashMap<u32, (Uv, Uv)> = HashMap::new();
    for &i in all.iter().flat_map(|&a| &areas[a as usize]).chain(&w.wet).chain([&w.spill]) {
        for &j in skin.near(i).iter().chain([&i]) {
            let (f, q) = (skin.face[j as usize], skin.uv[j as usize]);
            let b = win.entry(f).or_insert((q, q));
            *b = ((b.0 .0.min(q.0), b.0 .1.min(q.1)), (b.1 .0.max(q.0), b.1 .1.max(q.1)));
        }
    }
    let mut use_: Vec<usize> = win.keys().map(|&f| f as usize).collect();
    for f in use_.clone() {
        for &j in beside.get(&f).into_iter().flatten() {
            use_.extend([joints[j].0, joints[j].1]);
        }
    }
    use_.sort_unstable();
    use_.dedup();
    let meshes: Vec<(usize, Mesh)> = use_.iter().map(|&f| {
        (f, mesh(&parts[f], outside[f], step, win.get(&(f as u32)).map(|&(a, b)| {
            let (x, y) = (0.15 * (b.0 - a.0), 0.15 * (b.1 - a.1));
            let s = &parts[f].surface;
            let across = s.point(a.0, a.1).distance(s.point(b.0, b.1)).max(s.point(a.0, b.1).distance(s.point(b.0, a.1)));
            ((a.0 - x, a.1 - y), (b.0 + x, b.1 + y), ((1.3 * across * 100.0 / size).ceil() as usize).clamp(8, 140))
        })))
    }).collect();
    let near: HashSet<usize> = use_.iter().copied().collect();
    let ours: Vec<(usize, usize, Vec<Vec3>, f64)> = use_.iter().flat_map(|f| beside.get(f).into_iter().flatten()).collect::<std::collections::BTreeSet<_>>().into_iter()
        .map(|&j| &joints[j]).filter(|j| near.contains(&j.0) && near.contains(&j.1)).cloned().collect();
    let s = Skin::new(meshes, &ours);
    let (of, areas) = s.areas();
    let b = (0..s.p.len() as u32).min_by(|&i, &j| s.p[i as usize].distance(first.bottom).total_cmp(&s.p[j as usize].distance(first.bottom)))?;
    let w = s.deepest(s.water(b, w.up, noise), (w.depth / size).max(1e-6), noise, &|_| true);
    if !(w.depth > 0.5 * first.depth && w.depth < 2.0 * first.depth) || s.p[w.bottom as usize].distance(first.bottom) > size {
        return None;
    }
    let mut set: HashSet<u32> = w.wet.iter().chain([&w.bottom]).map(|&i| of[i as usize]).filter(|&a| a != u32::MAX).collect();
    // (parts of the hollow area that hang on over a border by a hair, or lie beside the water)
    let old: Vec<Vec3> = first.outline.iter().flatten().copied().collect();
    for (a, pts) in areas.iter().enumerate() {
        if !set.contains(&(a as u32)) && s.size(pts) < 2.0 * step && pts.iter().any(|&i| old.iter().any(|q| q.distance(s.p[i as usize]) < 0.5 * step)) {
            set.insert(a as u32);
        }
    }
    let every: Vec<u32> = (0..s.tris.len() as u32).collect();
    let lake = told(&s, &of, &w, &set, &every);
    (lake.area > 0.0).then_some(lake)
}

/// How far behind each lake another surface lies back to back with it.
fn walls(parts: &[Part], outside: &[f64], lakes: &mut [Lake]) {
    let close: Vec<usize> = (0..parts.len()).filter(|&i| outside[i] != 0.0 && lakes.iter().any(|l| parts[i].reaches(l.bottom, 1.5 * WALL))).collect();
    let meshes = par::map(&close, 4, |&i| mesh(&parts[i], outside[i], 5.0, None));
    let (mut p, mut t, mut n, mut of) = (Vec::new(), Vec::new(), Vec::new(), Vec::new());
    for (m, &f) in meshes.iter().zip(&close) {
        let o = p.len() as u32;
        t.extend(m.tris.iter().map(|t| t.map(|i| i as u32 + o)));
        n.extend(m.tris.iter().map(|t| m.n[t[0]]));
        of.extend(std::iter::repeat_n(f, m.tris.len()));
        p.extend(m.p.iter().map(|p| p.to_array()));
    }
    let tree = MeshTree::new(p, t);
    for l in lakes {
        // (from a little behind the face itself)
        let from = l.bottom - l.up * 0.3;
        let (d, k) = tree.rays(&[(from.to_array(), (-l.up).to_array())], WALL)[0];
        if d < WALL && l.faces.first().is_none_or(|f| f.0 != of[k as usize]) && n[k as usize].dot(l.up) < -0.8 {
            l.wall = d + 0.3;
        }
    }
}
