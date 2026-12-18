// SPDX-License-Identifier: Apache-2.0
//! Constrained Delaunay triangulation for the displays of trimmed faces, so that a file's faces can be made on all cores
//! (Blender's own runs one at a time). The points are put on an integer grid (about a billionth of their extent) and every
//! decision is exact there, so it always ends with a valid triangulation; what it does not do is add points: edges that
//! cross each other give None, and the caller leaves such a face to Blender's.

const NONE: u32 = u32::MAX;

/// Corners counter-clockwise; n[i], fixed[i]: the neighbour across the edge opposite corner i, and whether that edge is given.
#[derive(Clone, Copy)]
struct Tri {
    v: [u32; 3],
    n: [u32; 3],
    fixed: [bool; 3],
}

struct Mesh {
    p: Vec<(i64, i64)>,
    t: Vec<Tri>,
    /// a triangle at each point
    at: Vec<u32>,
}

/// Twice the area of a, b, c: positive when counter-clockwise (differences below 2^30: no overflow).
fn orient(a: (i64, i64), b: (i64, i64), c: (i64, i64)) -> i64 {
    (b.0 - a.0) * (c.1 - a.1) - (b.1 - a.1) * (c.0 - a.0)
}

/// Is d inside the circle through a, b, c (counter-clockwise)?
fn in_circle(a: (i64, i64), b: (i64, i64), c: (i64, i64), d: (i64, i64)) -> bool {
    let r = |q: (i64, i64)| (q.0 - d.0, q.1 - d.1);
    let (a, b, c) = (r(a), r(b), r(c));
    let l = |q: (i64, i64)| (q.0 * q.0 + q.1 * q.1) as i128;
    let x = |p: (i64, i64), q: (i64, i64)| (p.0 * q.1 - p.1 * q.0) as i128;
    l(a) * x(b, c) + l(b) * x(c, a) + l(c) * x(a, b) > 0
}

impl Mesh {
    fn pt(&self, v: u32) -> (i64, i64) {
        self.p[v as usize]
    }

    /// Triangle t's neighbour across its edge to `old` is now `new`.
    fn relink(&mut self, t: u32, old: u32, new: u32) {
        if t != NONE {
            for k in 0..3 {
                if self.t[t as usize].n[k] == old {
                    self.t[t as usize].n[k] = new;
                    return;
                }
            }
        }
    }

    /// The corner of triangle u that lies across from its neighbour t.
    fn across(&self, u: u32, t: u32) -> usize {
        (0..3).find(|&k| self.t[u as usize].n[k] == t).unwrap_or(0)
    }

    /// The edge opposite corner i of t, shared with u: the other diagonal of the two. Afterwards t = (p, a, q), u = (p, q, b).
    fn flip(&mut self, t: u32, i: usize) -> u32 {
        let o = self.t[t as usize];
        let u = o.n[i];
        let j = self.across(u, t);
        let w = self.t[u as usize];
        let (i1, i2, j1, j2) = ((i + 1) % 3, (i + 2) % 3, (j + 1) % 3, (j + 2) % 3);
        let (p, a, b, q) = (o.v[i], o.v[i1], o.v[i2], w.v[j]);
        self.t[t as usize] = Tri { v: [p, a, q], n: [w.n[j1], u, o.n[i2]], fixed: [w.fixed[j1], false, o.fixed[i2]] };
        self.t[u as usize] = Tri { v: [p, q, b], n: [w.n[j2], o.n[i1], t], fixed: [w.fixed[j2], o.fixed[i1], false] };
        self.relink(w.n[j1], u, t);
        self.relink(o.n[i1], t, u);
        for (v, x) in [(p, t), (a, t), (q, t), (b, u)] {
            self.at[v as usize] = x;
        }
        u
    }

    /// Flip until the triangles round the new point (corner 0 of each on the stack) are Delaunay.
    fn legalize(&mut self, stack: &mut Vec<u32>) {
        while let Some(t) = stack.pop() {
            let o = self.t[t as usize];
            let u = o.n[0];
            if u == NONE || o.fixed[0] {
                continue;
            }
            let q = self.t[u as usize].v[self.across(u, t)];
            if in_circle(self.pt(o.v[0]), self.pt(o.v[1]), self.pt(o.v[2]), self.pt(q)) {
                let u = self.flip(t, 0);
                stack.push(t);
                stack.push(u);
            }
        }
    }

    /// Put point v in, starting the search at triangle `from`.
    fn insert(&mut self, v: u32, from: u32, stack: &mut Vec<u32>) -> Option<()> {
        let x = self.pt(v);
        let mut t = from;
        let mut left = 4 * self.t.len() + 16;
        let on = 'walk: loop {
            left = left.checked_sub(1)?;
            let o = self.t[t as usize];
            let mut on = None;
            for k in 0..3 {
                // (begin at another corner each time: the walk cannot run in a circle)
                let k = (k + left) % 3;
                let s = orient(self.pt(o.v[(k + 1) % 3]), self.pt(o.v[(k + 2) % 3]), x);
                if s < 0 {
                    t = o.n[k];
                    if t == NONE {
                        return None;
                    }
                    continue 'walk;
                }
                if s == 0 {
                    on = Some(k);
                }
            }
            break on;
        };
        let o = self.t[t as usize];
        let n = self.t.len() as u32;
        match on {
            None => {
                let [a, b, c] = o.v;
                self.t[t as usize] = Tri { v: [v, b, c], n: [o.n[0], n, n + 1], fixed: [false; 3] };
                self.t.push(Tri { v: [v, c, a], n: [o.n[1], n + 1, t], fixed: [false; 3] });
                self.t.push(Tri { v: [v, a, b], n: [o.n[2], t, n], fixed: [false; 3] });
                self.relink(o.n[1], t, n);
                self.relink(o.n[2], t, n + 1);
                self.at[a as usize] = n;
                self.at[b as usize] = t;
                self.at[c as usize] = t;
                stack.extend([t, n, n + 1]);
            }
            Some(i) => {
                // on the edge b-c opposite a: t = (a, b, c), u = (d, c, b) become four
                let u = o.n[i];
                if u == NONE {
                    return None;
                }
                let j = self.across(u, t);
                let w = self.t[u as usize];
                let (i1, i2, j1, j2) = ((i + 1) % 3, (i + 2) % 3, (j + 1) % 3, (j + 2) % 3);
                let (a, b, c, d) = (o.v[i], o.v[i1], o.v[i2], w.v[j]);
                self.t[t as usize] = Tri { v: [v, a, b], n: [o.n[i2], u, n], fixed: [false; 3] };
                self.t.push(Tri { v: [v, c, a], n: [o.n[i1], t, n + 1], fixed: [false; 3] });
                self.t.push(Tri { v: [v, d, c], n: [w.n[j2], n, u], fixed: [false; 3] });
                self.t[u as usize] = Tri { v: [v, b, d], n: [w.n[j1], n + 1, t], fixed: [false; 3] };
                self.relink(o.n[i1], t, n);
                self.relink(w.n[j2], u, n + 1);
                for (q, x) in [(a, t), (b, t), (c, n), (d, u)] {
                    self.at[q as usize] = x;
                }
                stack.extend([t, n, n + 1, u]);
            }
        }
        self.at[v as usize] = t;
        self.legalize(stack);
        Some(())
    }

    /// The triangles round point a, each with a's corner.
    fn round(&self, a: u32, mut f: impl FnMut(u32, usize) -> bool) -> Option<()> {
        let first = self.at[a as usize];
        let mut t = first;
        for _ in 0..=self.t.len() {
            let i = (0..3).find(|&k| self.t[t as usize].v[k] == a)?;
            if f(t, i) {
                return Some(());
            }
            t = self.t[t as usize].n[(i + 1) % 3];
            if t == first {
                return Some(());
            }
            if t == NONE {
                break;
            }
        }
        if t != NONE {
            return None;
        }
        // a corner of the box: the triangles on the other side of the first one
        t = first;
        for _ in 0..=self.t.len() {
            let i = (0..3).find(|&k| self.t[t as usize].v[k] == a)?;
            if t != first && f(t, i) {
                return Some(());
            }
            t = self.t[t as usize].n[(i + 2) % 3];
            if t == NONE {
                return Some(());
            }
        }
        None
    }

    /// The edge a-b: (triangle, the corner opposite it).
    fn edge(&self, a: u32, b: u32) -> Option<(u32, usize)> {
        let mut found = None;
        self.round(a, |t, i| {
            let v = self.t[t as usize].v;
            if v[(i + 1) % 3] == b {
                found = Some((t, (i + 2) % 3));
            } else if v[(i + 2) % 3] == b {
                found = Some((t, (i + 1) % 3));
            }
            found.is_some()
        })?;
        found
    }

    fn fix(&mut self, (t, i): (u32, usize)) {
        self.t[t as usize].fixed[i] = true;
        let u = self.t[t as usize].n[i];
        if u != NONE {
            let j = self.across(u, t);
            self.t[u as usize].fixed[j] = true;
        }
    }

    /// Make a-b an edge (in pieces where points lie on it); None when it crosses a given edge.
    fn constrain(&mut self, mut a: u32, b: u32) -> Option<()> {
        while a != b {
            if let Some(e) = self.edge(a, b) {
                self.fix(e);
                return Some(());
            }
            let (pa, pb) = (self.pt(a), self.pt(b));
            // the triangle at a through which a-b leaves, or a point next to a that lies on a-b
            let (mut start, mut on) = (None, None);
            self.round(a, |t, i| {
                let v = self.t[t as usize].v;
                let (r, l) = (v[(i + 1) % 3], v[(i + 2) % 3]);
                let (sr, sl) = (orient(pa, pb, self.pt(r)), orient(pa, pb, self.pt(l)));
                for (q, s) in [(r, sr), (l, sl)] {
                    let x = self.pt(q);
                    if s == 0 && (x.0 - pa.0) * (pb.0 - pa.0) + (x.1 - pa.1) * (pb.1 - pa.1) > 0 {
                        on = Some(q);
                    }
                }
                if on.is_none() && sr < 0 && sl > 0 {
                    start = Some((t, i, r, l));
                }
                on.is_some() || start.is_some()
            })?;
            if let Some(q) = on {
                self.fix(self.edge(a, q)?);
                a = q;
                continue;
            }
            let (mut t, mut i, mut r, mut l) = start?;
            let mut crossed = std::collections::VecDeque::new();
            let to = loop {
                if self.t[t as usize].fixed[i] {
                    return None;
                }
                crossed.push_back((r, l));
                let u = self.t[t as usize].n[i];
                if u == NONE || crossed.len() > self.t.len() {
                    return None;
                }
                let j = self.across(u, t);
                let q = self.t[u as usize].v[j];
                let s = orient(pa, pb, self.pt(q));
                if q == b || s == 0 {
                    break q;
                }
                // on through the edge between q and the point on the other side
                let gone = if s > 0 { std::mem::replace(&mut l, q) } else { std::mem::replace(&mut r, q) };
                i = (0..3).find(|&k| self.t[u as usize].v[k] == gone)?;
                t = u;
            };
            // flip the crossed edges away (Sloan), then make the new ones Delaunay again
            let pt = self.pt(to);
            let mut fresh = Vec::new();
            let mut left = 64 + 8 * crossed.len() * crossed.len();
            while let Some((x, y)) = crossed.pop_front() {
                left = left.checked_sub(1)?;
                let (t, i) = self.edge(x, y)?;
                let o = self.t[t as usize];
                let u = o.n[i];
                let (p, q) = (o.v[i], self.t[u as usize].v[self.across(u, t)]);
                let (c, d) = (self.pt(o.v[(i + 1) % 3]), self.pt(o.v[(i + 2) % 3]));
                let (pp, pq) = (self.pt(p), self.pt(q));
                if orient(pp, c, pq) <= 0 || orient(pp, pq, d) <= 0 {
                    crossed.push_back((x, y)); // not convex: later
                    continue;
                }
                self.flip(t, i);
                let (sp, sq) = (orient(pa, pt, pp), orient(pa, pt, pq));
                if p != a && q != a && p != to && q != to && (sp > 0) != (sq > 0) {
                    crossed.push_back((p, q));
                } else {
                    fresh.push((p, q));
                }
            }
            self.fix(self.edge(a, to)?);
            let mut left = 64 + 64 * (fresh.len() + 1) * (fresh.len() + 1);
            while let Some((x, y)) = fresh.pop() {
                left = left.checked_sub(1)?;
                let Some((t, i)) = self.edge(x, y) else { continue };
                let o = self.t[t as usize];
                let u = o.n[i];
                if o.fixed[i] || u == NONE {
                    continue;
                }
                let q = self.t[u as usize].v[self.across(u, t)];
                if in_circle(self.pt(o.v[0]), self.pt(o.v[1]), self.pt(o.v[2]), self.pt(q)) {
                    self.flip(t, i);
                    let (p, c, d) = (o.v[i], o.v[(i + 1) % 3], o.v[(i + 2) % 3]);
                    fresh.extend([(p, c), (c, q), (q, d), (d, p)]);
                }
            }
            a = to;
        }
        Some(())
    }
}

/// The place of a grid cell along a Hilbert curve (neighbours in the plane are near each other in the order).
fn hilbert(mut x: u32, mut y: u32) -> u64 {
    let mut d = 0u64;
    let mut s = 1u32 << 15;
    while s > 0 {
        let (rx, ry) = (u32::from(x & s > 0), u32::from(y & s > 0));
        d += u64::from(s) * u64::from(s) * u64::from((3 * rx) ^ ry);
        if ry == 0 {
            if rx == 1 {
                x = 0xFFFF - (x & 0xFFFF);
                y = 0xFFFF - (y & 0xFFFF);
            }
            std::mem::swap(&mut x, &mut y);
        }
        s >>= 1;
    }
    d
}

/// The constrained Delaunay triangulation of `points` with the given edges (pairs of indices): triangles as indices,
/// counter-clockwise, over the whole convex hull or most of it. Points closer than about a billionth of the extent count as
/// one (the first of them is used). None: edges cross, or the numbers are no good.
pub fn triangulate(points: &[(f64, f64)], edges: &[(usize, usize)]) -> Option<Vec<[usize; 3]>> {
    let (mut lo, mut hi) = ((f64::MAX, f64::MAX), (f64::MIN, f64::MIN));
    for p in points {
        if !p.0.is_finite() || !p.1.is_finite() {
            return None;
        }
        lo = (lo.0.min(p.0), lo.1.min(p.1));
        hi = (hi.0.max(p.0), hi.1.max(p.1));
    }
    let size = (hi.0 - lo.0).max(hi.1 - lo.1);
    if points.len() < 3 || points.len() > (1 << 28) || !(size > 0.0) || !size.is_finite() {
        return None;
    }
    const GRID: i64 = 1 << 28;
    let scale = GRID as f64 / size;
    let on_grid: Vec<(i64, i64)> = points.iter().map(|p| (((p.0 - lo.0) * scale).round() as i64, ((p.1 - lo.1) * scale).round() as i64)).collect();
    // the same place: one point
    let mut first = std::collections::HashMap::with_capacity(points.len());
    let mut p = Vec::with_capacity(points.len() + 4);
    let mut source = Vec::with_capacity(points.len());
    let index: Vec<u32> = on_grid.iter().enumerate().map(|(k, q)| {
        *first.entry(*q).or_insert_with(|| {
            p.push(*q);
            source.push(k);
            p.len() as u32 - 1
        })
    }).collect();
    let n = p.len();
    // a box round them all, its corners the last four points
    let (a, b) = (-GRID, 2 * GRID);
    p.extend([(a, a), (b, a), (b, b), (a, b)]);
    let c = n as u32;
    let mut m = Mesh {
        at: vec![0; n + 4],
        t: Vec::with_capacity(2 * n + 8),
        p,
    };
    m.t.push(Tri { v: [c, c + 1, c + 2], n: [NONE, 1, NONE], fixed: [false; 3] });
    m.t.push(Tri { v: [c, c + 2, c + 3], n: [NONE, NONE, 0], fixed: [false; 3] });
    m.at[n + 3] = 1;
    let mut order: Vec<(u64, u32)> = (0..n as u32).map(|k| {
        let q = m.pt(k);
        (hilbert((q.0 >> 13) as u32 & 0xFFFF, (q.1 >> 13) as u32 & 0xFFFF), k)
    }).collect();
    order.sort_unstable();
    let (mut from, mut stack) = (0, Vec::new());
    for &(_, v) in &order {
        m.insert(v, from, &mut stack)?;
        from = m.at[v as usize];
    }
    for &(x, y) in edges {
        m.constrain(*index.get(x)?, *index.get(y)?)?;
    }
    Some(m.t.iter().filter(|t| t.v.iter().all(|&v| v < c)).map(|t| t.v.map(|v| source[v as usize])).collect())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn area(p: &[(f64, f64)], t: &[[usize; 3]]) -> f64 {
        t.iter().map(|t| {
            let (a, b, c) = (p[t[0]], p[t[1]], p[t[2]]);
            let x = (b.0 - a.0) * (c.1 - a.1) - (b.1 - a.1) * (c.0 - a.0);
            assert!(x > 0.0, "a triangle is turned over");
            x / 2.0
        }).sum()
    }

    struct Rng(u64);
    impl Rng {
        fn next(&mut self) -> f64 {
            self.0 = self.0.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
            (self.0 >> 33) as f64 / (1u64 << 31) as f64
        }
    }

    /// Every edge not given is Delaunay, every given one is there, and the triangles fill the outline.
    fn check(p: &[(f64, f64)], e: &[(usize, usize)], t: &[[usize; 3]]) {
        let mut sides = std::collections::HashMap::new();
        for q in t {
            for k in 0..3 {
                assert!(sides.insert((q[k], q[(k + 1) % 3]), q[(k + 2) % 3]).is_none(), "an edge used twice the same way");
            }
        }
        for &(a, b) in e {
            assert!(sides.contains_key(&(a, b)) || sides.contains_key(&(b, a)), "given edge {a}-{b} missing");
        }
        for (&(a, b), &c) in &sides {
            if let Some(&d) = sides.get(&(b, a)) {
                if !e.contains(&(a, b)) && !e.contains(&(b, a)) {
                    let r = |q: usize| (p[q].0 - p[d].0, p[q].1 - p[d].1);
                    let (x, y, z) = (r(a), r(b), r(c));
                    let l = |q: (f64, f64)| q.0 * q.0 + q.1 * q.1;
                    let det = l(x) * (y.0 * z.1 - y.1 * z.0) + l(y) * (z.0 * x.1 - z.1 * x.0) + l(z) * (x.0 * y.1 - x.1 * y.0);
                    assert!(det < 1e-7, "edge {a}-{b} is not Delaunay ({det})");
                }
            }
        }
    }

    #[test]
    fn random_points_and_rings() {
        let mut r = Rng(7);
        for round in 0..200 {
            // a star-shaped ring, a hole in it, points all over
            let n = 8 + (r.next() * 60.0) as usize; // (with fewer corners the ring cuts through the hole)
            let mut p: Vec<(f64, f64)> = Vec::new();
            let mut e = Vec::new();
            for (k, (lo, hi)) in [(0.3, 0.5), (0.05, 0.25)].into_iter().enumerate() {
                let base = p.len();
                for i in 0..n {
                    let w = std::f64::consts::TAU * i as f64 / n as f64;
                    let d = lo + (hi - lo) * r.next();
                    p.push((0.5 + d * w.cos(), 0.5 + d * w.sin()));
                }
                if k == 0 || round % 2 == 0 {
                    e.extend((0..n).map(|i| (base + i, base + (i + 1) % n)));
                }
            }
            for _ in 0..(r.next() * 300.0) as usize {
                p.push((r.next(), r.next()));
            }
            let b = p.len();
            p.extend([(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]);
            e.extend((0..4).map(|i| (b + i, b + (i + 1) % 4))); // (the rim: only given edges are sure to be there)
            let t = triangulate(&p, &e).expect("no crossing edges here");
            assert!((area(&p, &t) - 1.0).abs() < 1e-9);
            check(&p, &e, &t);
        }
    }

    #[test]
    fn grids_lines_and_bad_input() {
        // all on one lattice (every cell's corners on a circle), points on the given edges
        let n = 12;
        let p: Vec<(f64, f64)> = (0..n * n).map(|k| ((k / n) as f64 / 11.0, (k % n) as f64 / 11.0)).collect();
        let e = [(0, n - 1), (n - 1, n * n - 1), (n * n - 1, n * (n - 1)), (n * (n - 1), 0), (0, n * n - 1)];
        let t = triangulate(&p, &e).unwrap();
        assert_eq!(t.len(), 2 * 11 * 11);
        assert!((area(&p, &t) - 1.0).abs() < 1e-9);
        // edges that cross
        let q = [(0.0, 0.0), (1.0, 1.0), (0.0, 1.0), (1.0, 0.0)];
        assert!(triangulate(&q, &[(0, 1), (2, 3)]).is_none());
        // a point given twice, an edge given twice and of no length
        let q = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 0.0), (0.0, 1.0)];
        let t = triangulate(&q, &[(0, 1), (3, 1), (0, 3), (1, 2), (2, 4), (4, 3)]).unwrap();
        assert!((area(&q, &t) - 1.0).abs() < 1e-9);
        // nothing to make, no numbers, an edge to nowhere
        assert!(triangulate(&[(0.0, 0.0), (1.0, 0.0)], &[]).is_none());
        assert!(triangulate(&[(2.0, 2.0); 5], &[]).is_none());
        assert!(triangulate(&[(0.0, 0.0), (f64::NAN, 0.0), (1.0, 1.0)], &[]).is_none());
        assert!(triangulate(&q, &[(0, 9)]).is_none());
        assert_eq!(triangulate(&[(0.0, 0.0), (0.5, 0.0), (1.0, 0.0)], &[(0, 1), (1, 2), (2, 0)]).unwrap().len(), 0);
    }
}
