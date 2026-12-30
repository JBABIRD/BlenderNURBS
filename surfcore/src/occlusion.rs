// SPDX-License-Identifier: Apache-2.0
//! Ambient occlusion of points among triangles: the open share of the directions over each point's half sphere, every
//! direction counted the same (not weighted by its angle), without a distance limit, as Alias 2027.1 computes it
//! (alias_check/CLAY_2027.md).

use crate::meshops::{Bvh, P, T};

fn sub(a: P, b: P) -> P {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}
fn cross(a: P, b: P) -> P {
    [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
}
fn dot(a: P, b: P) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

/// Whether the ray from o along d meets the triangle (a, edges e1, e2).
pub(crate) fn hits(o: P, d: P, t: &[P; 3]) -> bool {
    let q = cross(d, t[2]);
    let det = dot(t[1], q);
    if det == 0.0 {
        return false;
    }
    let s = sub(o, t[0]);
    let u = dot(s, q) / det;
    if !(0.0..=1.0).contains(&u) {
        return false;
    }
    let r = cross(s, t[1]);
    let v = dot(d, r) / det;
    v >= 0.0 && u + v <= 1.0 && dot(t[2], r) / det > 0.0
}

/// For each (point, unit normal) the share of `n` evenly spread directions of the half sphere about the normal that meet no
/// triangle, 0 .. 1. The rays start `lift` above the point.
pub fn open_share(points: &[P], tris: &[T], at: &[(P, P)], n: usize, lift: f64) -> Vec<f64> {
    let n = n.max(1);
    let boxes: Vec<(P, P)> = tris
        .iter()
        .map(|t| {
            let q = t.map(|i| points[i as usize]);
            let f = |m: fn(f64, f64) -> f64| [0, 1, 2].map(|k| m(m(q[0][k], q[1][k]), q[2][k]));
            (f(f64::min), f(f64::max))
        })
        .collect();
    let edges: Vec<[P; 3]> = tris
        .iter()
        .map(|t| {
            let q = t.map(|i| points[i as usize]);
            [q[0], sub(q[1], q[0]), sub(q[2], q[0])]
        })
        .collect();
    let tree = Bvh::new(&boxes);
    let golden = std::f64::consts::PI * (3.0 - 5f64.sqrt());
    let dirs: Vec<P> = (0..n)
        .map(|i| {
            let z = (i as f64 + 0.5) / n as f64;
            let (r, a) = ((1.0 - z * z).sqrt(), golden * i as f64);
            [r * a.cos(), r * a.sin(), z]
        })
        .collect();
    crate::par::map(at, 64, |&(p, w)| {
        // axes across the normal
        let h = if w[2].abs() < 0.9 { [0.0, 0.0, 1.0] } else { [1.0, 0.0, 0.0] };
        let u = cross(h, w);
        let l = dot(u, u).sqrt().max(1e-300);
        let u = u.map(|x| x / l);
        let v = cross(w, u);
        let o: P = [0, 1, 2].map(|k| p[k] + lift * w[k]);
        let open = dirs
            .iter()
            .filter(|d| {
                let dir: P = [0, 1, 2].map(|k| d[0] * u[k] + d[1] * v[k] + d[2] * w[k]);
                !tree.ray_any(o, dir, |i| hits(o, dir, &edges[i as usize]))
            })
            .count();
        open as f64 / n as f64
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A grid of points (u, v) -> p as triangles.
    fn grid(nu: usize, nv: usize, f: impl Fn(f64, f64) -> P, points: &mut Vec<P>, tris: &mut Vec<T>) {
        let base = points.len() as u32;
        for i in 0..=nu {
            for j in 0..=nv {
                points.push(f(i as f64 / nu as f64, j as f64 / nv as f64));
            }
        }
        let w = nv as u32 + 1;
        for i in 0..nu as u32 {
            for j in 0..nv as u32 {
                let a = base + i * w + j;
                tris.push([a, a + w, a + w + 1]);
                tris.push([a, a + w + 1, a + 1]);
            }
        }
    }

    #[test]
    fn beside_a_long_wall() {
        // a wall of height h takes the directions up to atan(h / d): a lune, atan(h / d) / pi of the half sphere
        let (mut p, mut t) = (Vec::new(), Vec::new());
        grid(2, 2, |u, v| [2e5 * (u - 0.5), 0.0, 200.0 * v], &mut p, &mut t);
        let at: Vec<(P, P)> = [2.0, 40.0, 200.0, 1000.0].iter().map(|&d| ([0.0, -d, 0.0], [0.0, 0.0, 1.0])).collect();
        for (a, d) in open_share(&p, &t, &at, 4096, 0.0).iter().zip([2.0f64, 40.0, 200.0, 1000.0]) {
            let want = 1.0 - (200.0 / d).atan() / std::f64::consts::PI;
            assert!((a - want).abs() < 0.003, "{d}: {a} {want}");
        }
    }

    #[test]
    fn bottom_of_a_bowl_and_top_of_a_ball() {
        // half a sphere, open at the top: from its lowest point the opening takes the directions within 45 degrees
        let (mut p, mut t) = (Vec::new(), Vec::new());
        let pi = std::f64::consts::PI;
        grid(96, 48, |u, v| [(2.0 * pi * u).cos() * (pi / 2.0 * v).sin(), (2.0 * pi * u).sin() * (pi / 2.0 * v).sin(), -(pi / 2.0 * v).cos()], &mut p, &mut t);
        let a = open_share(&p, &t, &[([0.0, 0.0, -1.0], [0.0, 0.0, 1.0]), ([0.0, 0.0, -1.0], [0.0, 0.0, -1.0])], 4096, 1e-5);
        assert!((a[0] - (1.0 - 0.5f64.sqrt())).abs() < 0.003 && a[1] == 1.0, "{a:?}");
    }

    #[test]
    fn rays_along_the_axes() {
        // a ray in the plane of a box's side, up and beside a plate
        let (mut p, mut t) = (Vec::new(), Vec::new());
        grid(4, 4, |u, v| [u, v, 1.0], &mut p, &mut t);
        let boxes: Vec<(P, P)> = vec![([0.0, 0.0, 1.0], [1.0, 1.0, 1.0])];
        let tree = Bvh::new(&boxes);
        assert!(tree.ray_any([0.0, 0.5, 0.0], [0.0, 0.0, 1.0], |_| true));
        assert!(!tree.ray_any([-0.1, 0.5, 0.0], [0.0, 0.0, 1.0], |_| true));
        assert!(!tree.ray_any([0.5, 0.5, 2.0], [0.0, 0.0, 1.0], |_| true));
    }

    #[test]
    fn nothing_there() {
        assert_eq!(open_share(&[], &[], &[([0.0; 3], [0.0, 0.0, 1.0])], 16, 0.0), vec![1.0]);
    }
}
