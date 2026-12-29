// SPDX-License-Identifier: Apache-2.0
//! Alias' curve fitter (Fit Curve, Project > Curve Fit; rule in alias_check/FIT_CURVE_2027.md) as a whole: the starts, stages A
//! and B, the choice and the blocks of passes. The same arithmetic as `curvefit.py` in the add-on (its present rule, "ALIAS2027"),
//! which stays as the reference; the results differ by rounding only. Everything is reckoned from the first sample, so that a curve
//! far from the origin loses no digits.
//!
//! A slow fit makes 250 000 passes of 25 samples; `passes` therefore works on four samples at a time in plain arrays the
//! compiler turns into vector instructions.

const SAMPLES: usize = 25;
const PASSES: usize = 10;
const BLOCK: usize = 501;
const GAIN: f64 = 5e-5;
const TURN: f64 = 0.1;
const MIN_TURN: f64 = 1.0;
/// The highest degree the passes are built for.
pub const MAX_DEGREE: usize = 9;

type P3 = [f64; 3];

fn dist2(a: P3, b: P3) -> f64 {
    (a[0] - b[0]) * (a[0] - b[0]) + (a[1] - b[1]) * (a[1] - b[1]) + (a[2] - b[2]) * (a[2] - b[2])
}

fn dot(a: P3, b: P3) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

fn sub(a: P3, b: P3) -> P3 {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}

fn unit(a: P3) -> P3 {
    let n = dot(a, a).sqrt().max(1e-300);
    [a[0] / n, a[1] / n, a[2] / n]
}

/// The curve to fit as polynomials per span over the parameter 0 .. 1: `coef[(span * powers + p) * 4 ..]` = x, y, z, w of power `p`
/// of (t - starts[span]). `rational`: x, y, z are multiplied by w; else w is not looked at.
pub struct Source {
    starts: Vec<f64>,
    coef: Vec<[f64; 4]>,
    powers: usize,
    rational: bool,
}

impl Source {
    pub fn new(starts: Vec<f64>, coef: Vec<[f64; 4]>, powers: usize, rational: bool) -> Option<Self> {
        let ok = !starts.is_empty() && powers > 0 && coef.len() == starts.len() * powers && starts.iter().all(|x| x.is_finite())
            && starts.windows(2).all(|w| w[0] <= w[1]) && coef.iter().flatten().all(|x| x.is_finite());
        ok.then_some(Source { starts, coef, powers, rational })
    }

    /// Point, first and half the second derivative.
    #[inline]
    fn at(&self, t: f64) -> (P3, P3, P3) {
        let s = if self.starts.len() == 1 { 0 } else { self.starts.partition_point(|a| *a <= t).max(1) - 1 };
        let x = t - self.starts[s];
        let c = &self.coef[s * self.powers..(s + 1) * self.powers];
        let (mut c0, mut c1, mut c2) = (c[self.powers - 1], [0.0; 4], [0.0; 4]);
        for k in c[..self.powers - 1].iter().rev() {
            for i in 0..4 {
                c2[i] = c2[i] * x + c1[i];
                c1[i] = c1[i] * x + c0[i];
                c0[i] = c0[i] * x + k[i];
            }
        }
        if !self.rational {
            return ([c0[0], c0[1], c0[2]], [c1[0], c1[1], c1[2]], [c2[0], c2[1], c2[2]]);
        }
        let (mut a, mut b, mut c) = ([0.0; 3], [0.0; 3], [0.0; 3]);
        for i in 0..3 {
            a[i] = c0[i] / c0[3];
            b[i] = (c1[i] - c1[3] * a[i]) / c0[3];
            c[i] = (c2[i] - c1[3] * b[i] - c2[3] * a[i]) / c0[3];
        }
        (a, b, c)
    }

    fn move_by(&mut self, o: P3) {
        if self.rational {
            for c in &mut self.coef {
                for i in 0..3 {
                    c[i] -= o[i] * c[3];
                }
            }
        } else {
            for c in self.coef.iter_mut().step_by(self.powers) {
                for i in 0..3 {
                    c[i] -= o[i];
                }
            }
        }
    }
}

/// The fit's B-spline basis (uniform spans, 0 .. 1) as polynomials per span.
struct Basis {
    d: usize,
    n: usize,
    spans: usize,
    knots: Vec<f64>,
    starts: Vec<f64>,
    /// `[(span * (d + 1) + j) * (d + 1) + power]` of basis function `span + j`
    coef: Vec<f64>,
}

impl Basis {
    fn new(d: usize, spans: usize) -> Self {
        let mut k = vec![0.0; d + 1];
        k.extend((1..spans).map(|i| i as f64 / spans as f64));
        k.extend(vec![1.0; d + 1]);
        let w = d + 1;
        let mut coef = vec![0.0; spans * w * w];
        for s in 0..spans {
            let i = s + d;
            let mut cur = vec![vec![0.0; w]; w];                    // [function i - p + j][power]
            cur[0][0] = 1.0;
            for p in 1..=d {
                let mut next = vec![vec![0.0; w]; w];
                for (j, q) in next.iter_mut().enumerate().take(p + 1) {
                    let g = i - p + j;                              // functions g (from degree p - 1: g at j - 1, g + 1 at j)
                    if j > 0 && k[g + p] > k[g] {
                        for e in 0..p {
                            let c = cur[j - 1][e] / (k[g + p] - k[g]);
                            q[e] += c * (k[i] - k[g]);
                            q[e + 1] += c;
                        }
                    }
                    if j < p && k[g + p + 1] > k[g + 1] {
                        for e in 0..p {
                            let c = cur[j][e] / (k[g + p + 1] - k[g + 1]);
                            q[e] += c * (k[g + p + 1] - k[i]);
                            q[e + 1] -= c;
                        }
                    }
                }
                cur = next;
            }
            for (j, q) in cur.iter().enumerate() {
                coef[(s * w + j) * w..(s * w + j + 1) * w].copy_from_slice(q);
            }
        }
        let starts = (0..spans).map(|s| k[s + d]).collect();
        Basis { d, n: spans + d, spans, knots: k, starts, coef }
    }

    #[inline]
    fn span(&self, u: f64) -> usize {
        if self.spans == 1 { 0 } else { self.starts.partition_point(|a| *a <= u).max(1) - 1 }
    }

    /// The d + 1 functions that are not zero at u, from function `span` on.
    fn row(&self, u: f64, out: &mut [f64]) -> usize {
        let (s, w) = (self.span(u), self.d + 1);
        let x = u - self.starts[s];
        for (j, o) in out.iter_mut().enumerate().take(w) {
            *o = self.coef[(s * w + j) * w..(s * w + j + 1) * w].iter().rev().fold(0.0, |v, c| v * x + c);
        }
        s
    }

    /// The fit's own polynomials per span.
    fn poly(&self, f: &[P3], out: &mut Vec<P3>) {
        let w = self.d + 1;
        out.clear();
        out.resize(self.spans * w, [0.0; 3]);
        for s in 0..self.spans {
            for j in 0..w {
                let c = &self.coef[(s * w + j) * w..(s * w + j + 1) * w];
                for (o, c) in out[s * w..].iter_mut().zip(c) {
                    for i in 0..3 {
                        o[i] += c * f[s + j][i];
                    }
                }
            }
        }
    }

    /// Point, first and half the second derivative of the polynomials.
    #[inline]
    fn at(&self, poly: &[P3], u: f64) -> (P3, P3, P3) {
        let (s, w) = (self.span(u), self.d + 1);
        let x = u - self.starts[s];
        let c = &poly[s * w..(s + 1) * w];
        let (mut c0, mut c1, mut c2) = (c[w - 1], [0.0; 3], [0.0; 3]);
        for k in c[..w - 1].iter().rev() {
            for i in 0..3 {
                c2[i] = c2[i] * x + c1[i];
                c1[i] = c1[i] * x + c0[i];
                c0[i] = c0[i] * x + k[i];
            }
        }
        (c0, c1, c2)
    }
}

/// Newton steps from u toward the point closest to q. Returns the parameter and the point there.
#[inline]
fn nearest(at: impl Fn(f64) -> (P3, P3, P3), q: P3, mut u: f64, steps: usize) -> (f64, P3) {
    for _ in 0..steps {
        let (c0, c1, c2) = at(u);
        let r = sub(c0, q);
        let h = dot(c1, c1);
        let mut e = h + 2.0 * dot(r, c2);
        if !(e > 1e-9 * h) {
            e = h + 1e-300;
        }
        let v = (u - (dot(r, c1) / e).clamp(-0.2, 0.2)).clamp(0.0, 1.0);
        let still = (v - u).abs() < 1e-15;
        u = v;
        if still {
            break;
        }
    }
    (u, at(u).0)
}

/// Points along a curve with the length of their chords, to find the one nearest to a point without looking at all of them.
struct Chain {
    p: Vec<P3>,
    s: Vec<f64>,
}

impl Chain {
    fn new(p: Vec<P3>) -> Self {
        let mut c = Chain { p, s: Vec::new() };
        c.measure();
        c
    }

    fn measure(&mut self) {
        self.s.clear();
        self.s.push(0.0);
        let mut l = 0.0;
        for w in self.p.windows(2) {
            l += dist2(w[0], w[1]).sqrt();
            self.s.push(l);
        }
    }

    /// The nearest point's number (the same as when all are compared): a point at distance d cannot be followed by a nearer one than
    /// the best before the chords have added up to d - best.
    fn nearest(&self, q: P3, hint: usize) -> usize {
        let n = self.p.len();
        let mut k = hint.min(n - 1);
        let mut best = dist2(self.p[k], q).sqrt();
        let mut i = 0;
        while i < n {
            let d = dist2(self.p[i], q).sqrt();
            if d < best || (d == best && i < k) {
                best = d;
                k = i;
            }
            let to = self.s[i] + (d - best);
            // (steps that double, then halve)
            let (mut lo, mut step) = (i + 1, 1);
            while lo + step < n && self.s[lo + step] < to {
                lo += step;
                step *= 2;
            }
            while step > 0 {
                if lo + step < n && self.s[lo + step] < to {
                    lo += step;
                }
                step /= 2;
            }
            i = if lo < n && self.s[lo] < to { lo + 1 } else { lo };
        }
        k
    }
}

/// numpy's interp.
fn interp(x: f64, xp: &[f64], fp: &[f64]) -> f64 {
    let n = xp.len();
    if x >= xp[n - 1] {
        return fp[n - 1];
    }
    if x < xp[0] {
        return fp[0];
    }
    let j = xp.partition_point(|a| *a <= x) - 1;
    if xp[j] == x {
        return fp[j];
    }
    (fp[j + 1] - fp[j]) / (xp[j + 1] - xp[j]) * (x - xp[j]) + fp[j]
}

/// Four numbers at once.
#[derive(Clone, Copy)]
struct L([f64; 4]);

macro_rules! lanes {
    ($op:ident, $f:ident, $s:tt) => {
        impl std::ops::$op for L {
            type Output = L;
            #[inline(always)]
            fn $f(self, o: L) -> L {
                L([self.0[0] $s o.0[0], self.0[1] $s o.0[1], self.0[2] $s o.0[2], self.0[3] $s o.0[3]])
            }
        }
    };
}
lanes!(Add, add, +);
lanes!(Sub, sub, -);
lanes!(Mul, mul, *);
lanes!(Div, div, /);

impl L {
    #[inline(always)]
    fn all(x: f64) -> L {
        L([x; 4])
    }
    #[inline(always)]
    fn sum(self) -> f64 {
        (self.0[0] + self.0[1]) + (self.0[2] + self.0[3])
    }
    #[inline(always)]
    fn map(self, f: impl Fn(f64) -> f64) -> L {
        L([f(self.0[0]), f(self.0[1]), f(self.0[2]), f(self.0[3])])
    }
}

/// Up to four samples in one span (the rest of the four: weight 0).
#[derive(Clone, Copy)]
struct Batch {
    s: usize,
    x: L,
    w: L,
    q: [L; 3],
    i: [usize; 4],
}

fn batches(b: &Basis, q: &[P3], u: &[f64], out: &mut Vec<Batch>) {
    out.clear();
    for s in 0..b.spans {
        let mut n = 4;
        for (i, (&u, q)) in u.iter().zip(q).enumerate() {
            if b.span(u) != s {
                continue;
            }
            if n == 4 {
                out.push(Batch { s, x: L::all(0.0), w: L::all(0.0), q: [L::all(0.0); 3], i: [usize::MAX; 4] });
                n = 0;
            }
            let t = out.last_mut().unwrap();
            (t.x.0[n], t.w.0[n], t.i[n]) = (u - b.starts[s], 1.0, i);
            for k in 0..3 {
                t.q[k].0[n] = q[k];
            }
            n += 1;
        }
    }
}

/// `count` least-squares fits with the inner CVs free, before each but the first one Gauss-Newton step of every parameter. The first
/// sample is the origin. P: degree + 1, DIM: 2 when all lies in z = 0, ONE: a single span. None: a singular system.
fn passes<const P: usize, const DIM: usize, const ONE: bool>(b: &Basis, q: &[P3], p: &[f64], count: usize) -> Option<Vec<P3>> {
    let (n, m) = (b.n, b.n - 2);
    let end = q[q.len() - 1];
    let mut u = p.to_vec();
    let mut bt = Vec::new();
    batches(b, q, &u, &mut bt);
    let coef: Vec<[[f64; P]; P]> = (0..b.spans).map(|s| std::array::from_fn(|j| std::array::from_fn(|k| b.coef[(s * P + j) * P + k]))).collect();
    let mut poly = vec![[[0.0; P]; DIM]; b.spans];
    let mut f = vec![[0.0; DIM]; n];
    f[n - 1] = std::array::from_fn(|i| end[i]);
    // band matrix: a[i][k] = row i, column i - k
    let mut a = vec![[0.0; P]; m];
    let mut r = vec![[0.0; DIM]; m];
    let high = 1.0 / b.spans as f64;
    let mut binom = [1.0; P];
    for i in 1..P {
        binom[i] = binom[i - 1] * (P - i) as f64 / i as f64;
    }
    for pass in 0..count {
        if pass > 0 {
            let mut left = false;
            for t in bt.iter_mut() {
                let (c, x) = (&poly[t.s], t.x);
                let (mut g, mut h) = (L::all(0.0), L::all(0.0));
                for k in 0..DIM {
                    let c = &c[k];
                    let (mut c0, mut c1) = (L::all(c[P - 1]), L::all(0.0));
                    for e in (0..P - 1).rev() {
                        c1 = c1 * x + c0;
                        c0 = c0 * x + L::all(c[e]);
                    }
                    g = g + (c0 - t.q[k]) * c1;
                    h = h + c1 * c1;
                }
                let x = x - g * t.w / h.map(|h| if h > 0.0 { h } else { 1e300 });     // (the empty places of a four stay where they are)
                if ONE {
                    t.x = x.map(|x| if x < 0.0 { 0.0 } else { x }).map(|x| if x > 1.0 { 1.0 } else { x });
                } else {
                    let a = b.starts[t.s];
                    t.x = x.map(|x| if a + x < 0.0 { 0.0 } else { x }).map(|x| if a + x > 1.0 { 1.0 - a } else { x });
                    let high = if t.s + 1 == b.spans { f64::MAX } else { high };
                    let out = |x: f64| (x < 0.0) | (x >= high);
                    left |= out(t.x.0[0]) | out(t.x.0[1]) | out(t.x.0[2]) | out(t.x.0[3]);
                }
            }
            if left {
                for t in &bt {
                    for l in 0..4 {
                        if t.i[l] != usize::MAX {
                            u[t.i[l]] = (b.starts[t.s] + t.x.0[l]).clamp(0.0, 1.0);
                        }
                    }
                }
                batches(b, q, &u, &mut bt);
            }
        }
        a.fill([0.0; P]);
        r.fill([0.0; DIM]);
        // One span: the functions are binom[i] x^i (1 - x)^(d - i), so that the product of two needs only their sum i + j
        if ONE {
            let mut sums = [L::all(0.0); 2 * MAX_DEGREE + 1];
            let mut rr = [[L::all(0.0); DIM]; P];
            for t in &bt {
                let (x, y) = (t.x, L::all(1.0) - t.x);
                let mut v = [t.w; P];
                let (mut xx, mut yy) = (x, y);
                for i in 1..P {
                    v[i] = v[i] * xx;
                    v[P - 1 - i] = v[P - 1 - i] * yy;
                    (xx, yy) = (xx * x, yy * y);
                }
                for i in 1..P {
                    sums[i + 1] = sums[i + 1] + v[1] * v[i];
                    if i > 1 {
                        sums[P - 1 + i] = sums[P - 1 + i] + v[P - 1] * v[i];
                    }
                }
                for i in 1..P - 1 {
                    for e in 0..DIM {
                        rr[i][e] = rr[i][e] + v[i] * t.q[e];
                    }
                }
            }
            for i in 1..P - 1 {
                for j in 1..=i {
                    a[i - 1][i - j] = binom[i] * binom[j] * sums[i + j].sum();
                }
                let last = sums[i + P - 1].sum();
                for e in 0..DIM {
                    r[i - 1][e] = binom[i] * (rr[i][e].sum() - last * f[n - 1][e]);
                }
            }
        }
        let mut k = if ONE { bt.len() } else { 0 };
        while k < bt.len() {
            let s = bt[k].s;
            let c = &coef[s];
            let mut aa = [[L::all(0.0); P]; P];
            let mut rr = [[L::all(0.0); DIM]; P];
            while k < bt.len() && bt[k].s == s {
                let t = &bt[k];
                let mut v = [L::all(0.0); P];
                for j in 0..P {
                    let c = &c[j];
                    let mut y = L::all(c[P - 1]);
                    for e in (0..P - 1).rev() {
                        y = y * t.x + L::all(c[e]);
                    }
                    v[j] = y * t.w;
                }
                for i in 0..P {
                    for j in 0..=i {
                        aa[i][j] = aa[i][j] + v[i] * v[j];
                    }
                    for e in 0..DIM {
                        rr[i][e] = rr[i][e] + v[i] * t.q[e];
                    }
                }
                k += 1;
            }
            for i in 0..P {
                let g = s + i;                                      // function g is CV g, row g - 1
                if g == 0 {
                    continue;
                }
                if g == n - 1 {
                    for j in (0..i).filter(|j| s + j > 0) {
                        let y = aa[i][j].sum();
                        for e in 0..DIM {
                            r[s + j - 1][e] -= y * f[n - 1][e];
                        }
                    }
                    continue;
                }
                for e in 0..DIM {
                    r[g - 1][e] += rr[i][e].sum();
                }
                for j in 0..=i {
                    if s + j > 0 {
                        a[g - 1][i - j] += aa[i][j].sum();
                    }
                }
            }
        }
        // L D L^T within the band
        for i in 0..m {
            let reach = i.min(P - 1);
            for k in (1..=reach).rev() {
                let j = i - k;                                      // a[i][k] = L(i, j) D(j) first
                let mut y = a[i][k];
                for e in k + 1..=reach {
                    if e - k < P {
                        y -= a[i][e] * a[j][e - k];                 // (a[j] already holds L)
                    }
                }
                a[i][k] = y;
            }
            let whole = a[i][0];
            let mut y = whole;
            for k in 1..=reach {
                let v = a[i][k];
                let l = v / a[i - k][0];
                y -= v * l;
                a[i][k] = l;
                for e in 0..DIM {
                    r[i][e] -= l * r[i - k][e];
                }
            }
            if !(y > 1e-13 * whole) || !y.is_finite() {
                return None;
            }
            a[i][0] = y;
        }
        for i in (0..m).rev() {
            for e in 0..DIM {
                r[i][e] /= a[i][0];
            }
            for k in 1..P.min(m - i) {
                for e in 0..DIM {
                    r[i][e] -= a[i + k][k] * r[i + k][e];
                }
            }
        }
        f[1..n - 1].copy_from_slice(&r);
        for (s, poly) in poly.iter_mut().enumerate() {
            let c = &coef[s];
            for e in 0..DIM {
                let mut y = [0.0; P];
                for j in lo_of(ONE)..P {
                    for k in 0..P {
                        y[k] += c[j][k] * f[s + j][e];
                    }
                }
                poly[e] = y;
            }
        }
    }
    let out: Vec<P3> = f.iter().map(|c| std::array::from_fn(|i| if i < DIM { c[i] } else { 0.0 })).collect();
    out.iter().flatten().all(|x| x.is_finite()).then_some(out)
}

#[inline(always)]
const fn lo_of(one: bool) -> usize {
    if one { 1 } else { 0 }
}

struct Fitter {
    src: Source,
    b: Basis,
    grid: Vec<f64>,
    d: Chain,                       // the source's points at `grid`
    arc: Vec<f64>,
    by_arc: bool,
    t: Vec<f64>,
    l: Vec<f64>,
    q: Vec<P3>,
    flat: bool,
    ends: (P3, P3),
    fine: Vec<(usize, f64, f64)>,   // the fit's points to start a search from: span, u - its start, u
    pulls: Vec<(usize, Vec<f64>, f64)>,
}

/// A fit with its samples' closest points on it.
#[derive(Clone)]
struct Fit {
    f: Vec<P3>,
    u: Vec<f64>,
    far: f64,
}

fn line(a: f64, b: f64, n: usize) -> impl Iterator<Item = f64> {
    let h = (b - a) / (n - 1) as f64;
    (0..n).map(move |i| if i + 1 == n { b } else { a + h * i as f64 })
}

impl Fitter {
    fn new(src: Source, degree: usize, spans: usize, by_arc: bool) -> Option<Self> {
        let mut src = src;
        let b = Basis::new(degree, spans);
        let n = b.n;
        let grid: Vec<f64> = line(0.0, 1.0, 2001).collect();
        src.move_by(src.at(0.0).0);
        let d = Chain::new(grid.iter().map(|t| src.at(*t).0).collect());
        let length = d.s[2000];
        if !(length > 0.0) || !length.is_finite() {
            return None;
        }
        let arc: Vec<f64> = d.s.iter().map(|s| s / length).collect();
        let t: Vec<f64> = line(0.0, 1.0, SAMPLES.max(4 * (n - 2) + 1)).collect();
        let at: Vec<f64> = t.iter().map(|t| if by_arc { interp(*t, &arc, &grid) } else { *t }).collect();
        let q: Vec<P3> = at.iter().map(|t| src.at(*t).0).collect();
        let l = at.iter().map(|t| interp(*t, &grid, &arc)).collect();
        let ends = (unit(src.at(0.0).1), unit(src.at(1.0).1));
        let flat = q.iter().all(|q| q[2] == 0.0) && d.p.iter().all(|q| q[2] == 0.0);
        let fine = line(0.0, 1.0, 100 * spans * degree.max(2) + 1).map(|u| { let s = b.span(u); (s, u - b.starts[s], u) }).collect();
        // stage B's parameters: the peaks of the inner basis functions, rounded to 0.01 span (two of Alias' are 0.01 off)
        let w = degree + 1;
        let (mut top, mut row) = (vec![(f64::MIN, 0.0); n], vec![0.0; w]);
        for g in line(0.0, spans as f64, 2000 * spans + 1) {
            let s = b.row(g / spans as f64, &mut row);
            for (j, r) in row.iter().enumerate() {
                if *r > top[s + j].0 {
                    top[s + j] = (*r, g);
                }
            }
        }
        let mut u: Vec<f64> = top[1..n - 1].iter().map(|p| ((p.1 + 1e-9) * 100.0).round_ties_even() / 100.0).collect();
        for i in 1..=(n - 2) / 2 {
            let v = match (degree, i) {
                (3, 1) if spans > 1 => 0.46,
                (5, 1) if spans > 1 => 0.28,
                (5, 2) if spans > 1 => 0.62,
                _ => u[i - 1],
            };
            u[i - 1] = v;
            u[n - 2 - i] = spans as f64 - v;
        }
        let pulls = u.iter().enumerate().map(|(i, u)| {
            let s = b.row(u / spans as f64, &mut row);
            let mine = (i + 1).checked_sub(s).and_then(|j| row.get(j)).copied().unwrap_or(0.0);
            (s, row.clone(), 0.5 / mine)
        }).collect::<Vec<_>>();
        pulls.iter().all(|p| p.2.is_finite()).then_some(Fitter { src, b, grid, d, arc, by_arc, t, l, q, flat, ends, fine, pulls })
    }

    /// The source points closest to c (`hint`: where the last search ended).
    fn on_source(&self, c: P3, hint: &mut usize) -> P3 {
        *hint = self.d.nearest(c, *hint);
        nearest(|t| self.src.at(t), c, self.grid[*hint], 6).1
    }

    /// The samples' closest points on a fit and the largest distance.
    fn measured(&self, f: Vec<P3>, poly: &mut Vec<P3>, chain: &mut Chain) -> Fit {
        let w = self.b.d + 1;
        self.b.poly(&f, poly);
        chain.p.clear();
        chain.p.extend(self.fine.iter().map(|(s, x, _)| {
            let c = &poly[s * w..(s + 1) * w];
            let mut y = c[w - 1];
            for k in c[..w - 1].iter().rev() {
                for i in 0..3 {
                    y[i] = y[i] * x + k[i];
                }
            }
            y
        }));
        chain.measure();
        let (mut far, mut hint) = (0.0f64, 0);
        let u = self.q.iter().map(|q| {
            hint = chain.nearest(*q, hint);
            let (u, c) = nearest(|u| self.b.at(poly, u), *q, self.fine[hint].2, 6);
            far = far.max(dist2(c, *q));
            u
        }).collect();
        Fit { f, u, far: far.sqrt() }
    }

    /// The largest distance of the fit from the source, also between the samples.
    fn far_true(&self, f: &[P3]) -> f64 {
        let mut poly = Vec::new();
        self.b.poly(f, &mut poly);
        let mut u: Vec<f64> = line(0.0, 1.0, 201).collect();
        let mut far = 0.0;
        for _ in 0..3 {
            let mut hint = 0;
            let (mut k, mut best) = (0, -1.0);
            for (i, u) in u.iter().enumerate() {
                let c = self.b.at(&poly, *u).0;
                let d = dist2(self.on_source(c, &mut hint), c);
                if d > best {
                    best = d;
                    k = i;
                }
            }
            far = f64::sqrt(best);
            u = line(u[k.max(1) - 1], u[(k + 1).min(u.len() - 1)], 21).collect();
        }
        far
    }

    /// The largest distance as Alias takes it to choose between the starts: two Newton steps from the samples' own even parameters.
    fn far_seen(&self, f: &[P3]) -> f64 {
        let mut poly = Vec::new();
        self.b.poly(f, &mut poly);
        self.q.iter().zip(&self.t).map(|(q, t)| dist2(nearest(|u| self.b.at(&poly, u), *q, *t, 2).1, *q)).fold(0.0, f64::max).sqrt()
    }

    fn free(&self, p: &[f64], count: usize) -> Option<Vec<P3>> {
        macro_rules! go {
            ($($d:literal)*) => {
                match (self.b.d, self.flat, self.b.spans == 1) {
                    $(($d, true, true) => passes::<{ $d + 1 }, 2, true>(&self.b, &self.q, p, count),
                      ($d, true, false) => passes::<{ $d + 1 }, 2, false>(&self.b, &self.q, p, count),
                      ($d, false, true) => passes::<{ $d + 1 }, 3, true>(&self.b, &self.q, p, count),
                      ($d, false, false) => passes::<{ $d + 1 }, 3, false>(&self.b, &self.q, p, count),)*
                    _ => None,
                }
            };
        }
        go!(1 2 3 4 5 6 7 8 9)
    }

    /// Least squares with the CVs next to the ends on the source's end tangents (Householder).
    fn tangent(&self, p: &[f64]) -> Option<Vec<P3>> {
        let n = self.b.n;
        if n < 4 {
            return self.free(p, 1);
        }
        let end = self.q[self.q.len() - 1];
        let (rows, cols) = (3 * p.len(), 2 + 3 * (n - 4));
        let mut a = vec![0.0; rows * (cols + 1)];                   // by columns, the last one the right side
        let mut row = vec![0.0; self.b.d + 1];
        for (i, (u, q)) in p.iter().zip(&self.q).enumerate() {
            let s = self.b.row(*u, &mut row);
            for (j, v) in row.iter().enumerate() {
                let g = s + j;
                for e in 0..3 {
                    let r = 3 * i + e;
                    if g == 1 {
                        a[r] = v * self.ends.0[e];
                    } else if g == n - 2 {
                        a[rows + r] = -v * self.ends.1[e];
                    } else if g > 1 && g < n - 2 {
                        a[(2 + 3 * (g - 2) + e) * rows + r] = *v;
                    }
                    if g >= n - 2 {
                        a[cols * rows + r] -= v * end[e];
                    }
                }
            }
            for e in 0..3 {
                a[cols * rows + 3 * i + e] += q[e];
            }
        }
        let mut diag = vec![0.0; cols];
        for c in 0..cols {
            let (left, right) = a.split_at_mut((c + 1) * rows);
            let v = &mut left[c * rows..];
            let size = v.iter().map(|x| x * x).sum::<f64>();
            let rest = v[c..].iter().map(|x| x * x).sum::<f64>();
            if !(rest > 1e-26 * size) {
                return None;                                        // (columns that depend on each other)
            }
            let y = if v[c] > 0.0 { -rest.sqrt() } else { rest.sqrt() };
            diag[c] = y;
            v[c] -= y;
            let h = v[c..].iter().map(|x| x * x).sum::<f64>();
            for w in right.chunks_exact_mut(rows) {
                let k = 2.0 * v[c..].iter().zip(&w[c..]).map(|(a, b)| a * b).sum::<f64>() / h;
                for (w, v) in w[c..].iter_mut().zip(&v[c..]) {
                    *w -= k * v;
                }
            }
        }
        let mut x = vec![0.0; cols];
        for c in (0..cols).rev() {
            let y = (c + 1..cols).fold(a[cols * rows + c], |y, k| y - a[k * rows + c] * x[k]);
            x[c] = y / diag[c];
        }
        let mut f = vec![[0.0; 3]; n];
        for e in 0..3 {
            f[1][e] = x[0] * self.ends.0[e];
            f[n - 2][e] = end[e] - x[1] * self.ends.1[e];
            f[n - 1][e] = end[e];
        }
        for (i, c) in f[2..n - 2].iter_mut().enumerate() {
            c.copy_from_slice(&x[2 + 3 * i..5 + 3 * i]);
        }
        f.iter().flatten().all(|x| x.is_finite()).then_some(f)
    }

    fn stage_a(&self, p: &[f64]) -> Option<Vec<P3>> {
        let (mut p, mut poly) = (p.to_vec(), Vec::new());
        let mut f = self.tangent(&p)?;
        for _ in 0..PASSES {
            self.b.poly(&f, &mut poly);
            for (u, q) in p.iter_mut().zip(&self.q) {
                let (c0, c1, _) = self.b.at(&poly, *u);
                let h = dot(c1, c1);
                *u = (*u - dot(sub(c0, *q), c1) / if h > 0.0 { h } else { 1e300 }).clamp(0.0, 1.0);
            }
            f = self.tangent(&p)?;
        }
        Some(f)
    }

    fn stage_b(&self, f: &[P3], hints: &mut [usize]) -> Vec<P3> {
        let mut f = f.to_vec();
        let mut d = vec![[0.0; 3]; self.pulls.len()];
        for _ in 0..PASSES {
            for (((s, row, w), d), hint) in self.pulls.iter().zip(&mut d).zip(hints.iter_mut()) {
                let mut c = [0.0; 3];
                for (r, f) in row.iter().zip(&f[*s..]) {
                    for i in 0..3 {
                        c[i] += r * f[i];
                    }
                }
                let to = self.on_source(c, hint);
                *d = std::array::from_fn(|i| w * (to[i] - c[i]));
            }
            for (f, d) in f[1..].iter_mut().zip(&d) {
                for i in 0..3 {
                    f[i] += d[i];
                }
            }
        }
        f
    }

    fn turns(&self, at: impl Iterator<Item = f64>) -> Vec<f64> {
        let v: Vec<P3> = at.map(|t| unit(self.src.at(t).1)).collect();
        v.windows(2).map(|w| dot(w[0], w[1]).clamp(-1.0, 1.0).acos().to_degrees()).collect()
    }

    /// Start parameters by the arc length through a function in the fit's basis (see curvefit.py). None: turns by less than a degree.
    fn weighted(&self) -> Option<Vec<f64>> {
        if self.turns(self.grid.iter().step_by(20).copied()).iter().sum::<f64>() < MIN_TURN {
            return None;
        }
        let t: Vec<f64> = line(0.0, 1.0, 10).collect();
        let at: Vec<f64> = t.iter().map(|t| if self.by_arc { interp(*t, &self.arc, &self.grid) } else { *t }).collect();
        let mut w = vec![0.0];
        for (i, a) in self.turns(at.iter().copied()).iter().enumerate() {
            w.push(w[i] + (t[i + 1] - t[i]) + TURN * a);
        }
        let all = w[9];
        w.iter_mut().for_each(|w| *w /= all);
        let l: Vec<f64> = at.iter().map(|t| interp(*t, &self.grid, &self.arc)).collect();
        let d = self.b.d;
        let cv: Vec<f64> = (0..self.b.n).map(|i| interp(self.b.knots[i + 1..=i + d].iter().sum::<f64>() / d as f64, &w, &l)).collect();
        let s: Vec<f64> = line(0.0, 1.0, 5001).collect();
        let (mut top, mut row) = (f64::MIN, vec![0.0; d + 1]);
        let m: Vec<f64> = s.iter().map(|u| {
            let i = self.b.row(*u, &mut row);
            top = top.max(row.iter().zip(&cv[i..]).map(|(a, b)| a * b).sum::<f64>());
            top
        }).collect();
        Some(self.l.iter().map(|l| interp(*l, &m, &s)).collect())
    }

    fn run(&self, tol: f64, blocks: usize) -> Option<Fit> {
        let one = self.b.n == 3;                                    // one inner CV: Alias makes no pulls (stage B)
        let mut starts = vec![self.t.clone()];
        if self.l.iter().zip(&self.t).any(|(a, b)| (a - b).abs() > 1e-6) {
            starts.push(self.l.clone());
        }
        starts.extend(self.weighted());
        let (mut poly, mut chain) = (Vec::new(), Chain { p: Vec::new(), s: Vec::new() });
        let mut hints: Vec<usize> = (0..self.b.n - 2).map(|i| (i + 1) * 2000 / (self.b.n - 1)).collect();
        let mut best: Option<Fit> = None;
        let mut pulled: Option<(Fit, f64)> = None;
        let mut last: Option<Fit> = None;
        let better = |a: &Fit, best: &Option<Fit>| best.as_ref().map_or(true, |b| a.far < b.far);
        for p in &starts {
            let mut f = self.measured(self.stage_a(p)?, &mut poly, &mut chain);
            if better(&f, &best) {
                best = Some(f.clone());
            }
            if !one {
                f = self.measured(self.stage_b(&f.f, &mut hints), &mut poly, &mut chain);
                if better(&f, &best) {
                    best = Some(f.clone());
                }
            }
            let x = if one { f.far } else { self.far_seen(&f.f) };
            last = Some(f.clone());
            if pulled.as_ref().map_or(true, |b| x < b.1) {
                pulled = Some((f, x));
            }
        }
        let best = best?;
        let last = last?;
        if blocks == 0 || (last.far <= tol && self.far_true(&last.f) / (1.0 + 2e-5) <= tol) {     // the last start's result, as Alias (not the best one)
            return Some(best);
        }
        let mut f = pulled?.0;
        for _ in 0..if self.b.n <= 9 { blocks } else { blocks.min(5) } {
            let x = self.measured(self.free(&f.u, BLOCK)?, &mut poly, &mut chain);
            if !(x.far < f.far * (1.0 - GAIN)) {
                break;
            }
            f = x;
            if f.far <= tol {
                break;
            }
            if one {
                continue;
            }
            let x = self.measured(self.stage_b(&f.f, &mut hints), &mut poly, &mut chain);
            if x.far < f.far * (1.0 - GAIN) {
                f = x;
                if f.far <= tol {
                    break;
                }
            }
        }
        Some(if f.far < best.far { f } else { best })
    }
}

/// Alias' fit of `src` with one curve of the given degree and uniform spans (knots 0 .. 1): its CVs and the largest distance of the
/// samples. tol: Alias' Curve Fit Distance; blocks: at most so many blocks of 500 passes; by_arc: samples at equal arc lengths
/// instead of equal parameters. None: not for this function (a source without length, a system that has no single solution, a degree above
/// [`MAX_DEGREE`], a single span of degree 1); the add-on then takes its own version.
pub fn alias_fit(src: Source, degree: usize, spans: usize, tol: f64, blocks: usize, by_arc: bool) -> Option<(Vec<P3>, f64)> {
    if degree < 1 || degree > MAX_DEGREE || spans < 1 || spans > 10_000 || degree + spans < 3 || !tol.is_finite() {
        return None;
    }
    let first = src.at(0.0).0;
    let fit = Fitter::new(src, degree, spans, by_arc)?.run(tol, blocks)?;
    Some((fit.f.iter().map(|c| std::array::from_fn(|i| c[i] + first[i])).collect(), fit.far))
}
