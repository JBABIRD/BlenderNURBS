// SPDX-License-Identifier: Apache-2.0
//! Stitch And Seam's Trim Stitches / Trim Seams: the part of a stitch above its seam surface, for thousands of stitches at once.
//! The steps and the order of the arithmetic are those of the Python code this replaces (stitchseam.visible_cap up to v0.466.0:
//! numpy's), so the numbers are the same to the last bit.

use crate::ops::{closed_directions, cv_size, ray_one, surface_closest};
use crate::surface::NurbsSurface;
use crate::Vec3;

const NU: usize = 41; // the grid of heights over the stitch
const NV: usize = 29;

/// One stitch's part above its seam surfaces.
pub struct Cap {
    /// its boundary in the stitch's (u, v), a point per ray
    pub rim: Vec<(f64, f64)>,
    /// per seam surface: the same boundary in its (u, v); None where the boundary leaves it
    pub on_seam: Vec<Option<Vec<(f64, f64)>>>,
}

/// A stitch, the numbers of the seam surfaces under it, and its up direction (a unit vector).
pub struct Stitch {
    pub surface: NurbsSurface,
    pub seams: Vec<usize>,
    pub up: Vec3,
}

struct Seam<'a> {
    s: &'a NurbsSurface,
    closed: (bool, bool),
    size: f64,
}

/// The caps of `stitches` over `seams`, on all cores. `rays`: the unit vectors in the stitch's normalised (u, v) along which the
/// boundary is looked for. None for a stitch wholly above or wholly below. `over`: only the part over the seam surfaces counts (a
/// point whose ray misses them is outside; the boundary then also runs where the stitch passes over a seam's edge).
pub fn caps(seams: &[NurbsSurface], stitches: &[Stitch], rays: &[(f64, f64)], over: bool) -> Vec<Option<Cap>> {
    let seams: Vec<Seam> = seams.iter().map(|s| Seam { s, closed: closed_directions(s), size: cv_size(s) }).collect();
    crate::par::map(stitches, 2, |t| {
        let under: Vec<&Seam> = t.seams.iter().map(|&i| &seams[i]).collect();
        Work::new(t, under, over).cap(rays)
    })
}

struct Work<'a> {
    t: &'a NurbsSurface,
    up: Vec3,
    /// the up direction as the rays take it (made a unit vector once more)
    dir: Option<Vec3>,
    seams: Vec<&'a Seam<'a>>,
    /// every ray starts from the seam's point under the stitch's middle
    seeds: Vec<(f64, f64)>,
    over: bool,
    dom: ((f64, f64), (f64, f64)),
}

fn place(s: &NurbsSurface, u: f64, v: f64) -> Vec3 {
    s.point(u, v)
}

impl<'a> Work<'a> {
    fn new(t: &'a Stitch, seams: Vec<&'a Seam<'a>>, over: bool) -> Self {
        let dom = (t.surface.domain_u(), t.surface.domain_v());
        let mid = place(&t.surface, 0.5 * (dom.0 .0 + dom.0 .1), 0.5 * (dom.1 .0 + dom.1 .1));
        let dir = t.up.normalized(1e-300);
        let seeds = seams
            .iter()
            .map(|m| match dir.and_then(|d| ray_one(m.s, mid, d, None, m.closed, m.size)) {
                Some(g) => (g.0, g.1),
                None => {
                    let c = surface_closest(m.s, mid);
                    (c.0, c.1)
                }
            })
            .collect();
        Work { t: &t.surface, up: t.up, dir, seams, seeds, over, dom }
    }

    fn uv(&self, a: f64, b: f64) -> (f64, f64) {
        let ((u0, u1), (v0, v1)) = self.dom;
        (u0 + (u1 - u0) * a, v0 + (v1 - v0) * b.clamp(0.0, 1.0))
    }

    /// The height above the seam surfaces (the least one) at the normalised (a, b), and where it was measured: (seam, its (u, v)).
    fn height(&self, a: f64, b: f64) -> (f64, Option<(usize, f64, f64)>) {
        let (u, v) = self.uv(a, b);
        let p = place(self.t, u, v);
        let (mut h, mut hit) = (f64::INFINITY, None);
        for (k, m) in self.seams.iter().enumerate() {
            let Some((su, sv, q)) = self.dir.and_then(|d| ray_one(m.s, p, d, Some(self.seeds[k]), m.closed, m.size)) else { continue };
            let hh = (p - q).dot(self.up);
            if hh < h {
                (h, hit) = (hh, Some((k, su, sv)));
            }
        }
        if self.over && !h.is_finite() {
            h = f64::NEG_INFINITY;
        }
        (h, hit)
    }

    fn cap(&self, rays: &[(f64, f64)]) -> Option<Cap> {
        let step = |i: usize, n: usize| if i == n - 1 { 1.0 } else { i as f64 * (1.0 / (n - 1) as f64) };
        let grid: Vec<(f64, f64)> = (0..NU).flat_map(|i| (0..NV).map(move |j| (step(i, NU), step(j, NV)))).collect();
        let mut h: Vec<f64> = grid.iter().map(|&(a, b)| self.height(a, b).0).collect();
        if !h.iter().any(|x| x.is_finite()) || h.iter().all(|&x| x > 0.0) || h.iter().all(|&x| x <= 0.0) {
            return None;
        }
        let big = 10.0 * h.iter().filter(|x| x.is_finite()).fold(0.0f64, |m, x| m.max(x.abs()));
        for x in h.iter_mut().filter(|x| !x.is_finite()) {
            *x = if self.over { -big } else { big };
        }
        // the middle of the part above
        let above: Vec<(f64, f64)> = grid.iter().zip(&h).filter(|(_, &x)| x > 0.0).map(|(&g, _)| g).collect();
        let n = above.len() as f64;
        let mut c = (pairwise(&above.iter().map(|g| g.0).collect::<Vec<_>>()) / n, pairwise(&above.iter().map(|g| g.1).collect::<Vec<_>>()) / n);
        if bilinear(&h, c.0, c.1) <= 0.0 {
            let top = (0..h.len()).fold(0, |m, i| if h[i] > h[m] { i } else { m });
            c = grid[top];
        }
        let rim: Vec<(f64, f64)> = rays
            .iter()
            .map(|&d| {
                let t = self.crossing(&h, c, d);
                (c.0 + t * d.0, c.1 + t * d.1)
            })
            .collect();
        let hits: Vec<Option<(usize, f64, f64)>> = rim.iter().map(|&(a, b)| self.height(a, b).1).collect();
        let on_seam = (0..self.seams.len())
            .map(|k| hits.iter().map(|x| x.filter(|x| x.0 == k).map(|x| (x.1, x.2))).collect::<Option<Vec<_>>>())
            .collect();
        Some(Cap { rim: rim.into_iter().map(|(a, b)| self.uv(a, b)).collect(), on_seam })
    }

    /// How far from c along d the boundary lies: found on the grid of heights, then refined on the surfaces themselves.
    fn crossing(&self, h: &[f64], c: (f64, f64), d: (f64, f64)) -> f64 {
        let reach = |c: f64, d: f64| if d > 0.0 { (1.0 - c) / d } else if d < 0.0 { -c / d } else { f64::INFINITY };
        let lim = reach(c.0, d.0).min(reach(c.1, d.1));
        let at = |t: f64| self.height(c.0 + t * d.0, c.1 + t * d.1).0;
        let march = |i: usize| (if i == 200 { 1.0 } else { i as f64 * (1.0 / 200.0) }) * lim;
        let Some(k) = (0..=200).find(|&i| bilinear(h, c.0 + march(i) * d.0, c.1 + march(i) * d.1) <= 0.0) else { return lim };
        let (lo, hi) = (march(k.saturating_sub(1)), march(k));
        if !self.over {
            let (mut lo, mut hi) = ((lo - 0.02 * lim).max(0.0), (hi + 0.02 * lim).min(lim));
            for _ in 0..16 {
                let m = 0.5 * (lo + hi);
                if at(m) > 0.0 { lo = m } else { hi = m }
            }
            return 0.5 * (lo + hi);
        }
        // a seam's edge lies anywhere within a grid cell (no height to interpolate): from the last point inside (checked) on, a
        // cell at a time
        let cell = 1.5 / (NU.min(NV) - 1) as f64;
        let mut lo = if at(lo) > 0.0 { lo } else { 0.0 };
        let mut hi = (hi.max(lo) + cell).min(lim);
        for round in 0..=(2.0 / cell).ceil() as usize {
            if round > 0 {
                (lo, hi) = (hi, (hi + cell).min(lim));
            }
            for _ in 0..30 {
                let m = 0.5 * (lo + hi);
                if at(m) > 0.0 { lo = m } else { hi = m }
            }
            if at(hi) <= 0.0 {
                return lo; // the last point inside, still over the seam
            }
            if hi >= lim {
                return lim;
            }
        }
        // (still inside after a way longer than the stitch: the bracket after the last one)
        hi
    }
}

/// The grid of heights interpolated at (a, b).
fn bilinear(h: &[f64], a: f64, b: f64) -> f64 {
    let (x, y) = (a.clamp(0.0, 1.0) * (NU - 1) as f64, b.clamp(0.0, 1.0) * (NV - 1) as f64);
    let (i, j) = ((x as usize).min(NU - 2), (y as usize).min(NV - 2));
    let (fx, fy) = (x - i as f64, y - j as f64);
    let at = |i: usize, j: usize| h[i * NV + j];
    at(i, j) * (1.0 - fx) * (1.0 - fy) + at(i + 1, j) * fx * (1.0 - fy) + at(i, j + 1) * (1.0 - fx) * fy + at(i + 1, j + 1) * fx * fy
}

/// The sum as numpy adds an array up (blocks of 128, eight sums side by side).
fn pairwise(x: &[f64]) -> f64 {
    let n = x.len();
    if n < 8 {
        return x.iter().fold(-0.0, |s, v| s + v);
    }
    if n <= 128 {
        let mut r: [f64; 8] = std::array::from_fn(|k| x[k]);
        let full = n - n % 8;
        for part in x[8..full].chunks_exact(8) {
            for k in 0..8 {
                r[k] += part[k];
            }
        }
        let s = ((r[0] + r[1]) + (r[2] + r[3])) + ((r[4] + r[5]) + (r[6] + r[7]));
        return x[full..].iter().fold(s, |s, v| s + v);
    }
    let half = n / 2 - (n / 2) % 8;
    pairwise(&x[..half]) + pairwise(&x[half..])
}
