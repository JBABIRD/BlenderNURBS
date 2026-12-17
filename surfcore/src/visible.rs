// SPDX-License-Identifier: Apache-2.0
//! Which meshes are seen in a screen box: for every pixel of a grid the first triangle its ray meets (Pick Visible). One ray
//! at a time through Blender looks at every object of the scene.

use crate::par;

pub struct Mesh<'a> {
    /// points (x, y, z) in the object's space, triangles of point numbers
    pub points: &'a [[f32; 3]],
    pub tris: &'a [[u32; 3]],
    /// object space -> clip space, row by row
    pub m: [[f64; 4]; 4],
}

/// The pixels (x0 + i step, y0 + j step), i < nx, j < ny, of a region of the given size.
#[derive(Clone, Copy)]
pub struct Grid {
    pub x0: f64,
    pub y0: f64,
    pub step: f64,
    pub nx: usize,
    pub ny: usize,
    pub width: f64,
    pub height: f64,
}

/// The numbers of the meshes that some pixel's ray meets first, ascending. Nothing behind the viewer counts.
pub fn visible(meshes: &[Mesh], g: &Grid) -> Vec<usize> {
    if g.nx == 0 || g.ny == 0 || !(g.step > 0.0) || g.nx.saturating_mul(g.ny) > 4_000_000 {
        return Vec::new();
    }
    let chunk = meshes.len().div_ceil(16).max(1);
    let jobs: Vec<usize> = (0..meshes.len()).step_by(chunk).collect();
    let parts = par::map(&jobs, 1, |&a| {
        let mut z = vec![(f64::MAX, usize::MAX); g.nx * g.ny];
        for (k, m) in meshes[a..(a + chunk).min(meshes.len())].iter().enumerate() {
            draw(m, a + k, g, &mut z);
        }
        z
    });
    let mut hit = vec![false; meshes.len()];
    for p in 0..g.nx * g.ny {
        // (equal depths: the first mesh)
        let best = parts.iter().map(|z| z[p]).fold((f64::MAX, usize::MAX), |b, c| if c.0 < b.0 { c } else { b });
        if best.1 != usize::MAX {
            hit[best.1] = true;
        }
    }
    (0..meshes.len()).filter(|&k| hit[k]).collect()
}

fn draw(m: &Mesh, id: usize, g: &Grid, z: &mut [(f64, usize)]) {
    // clip space -> (grid column, grid row, depth), each times w
    let h: Vec<[f64; 4]> = m.points.iter().map(|p| {
        let p = [p[0] as f64, p[1] as f64, p[2] as f64];
        let c: [f64; 4] = std::array::from_fn(|r| m.m[r][0] * p[0] + m.m[r][1] * p[1] + m.m[r][2] * p[2] + m.m[r][3]);
        [((c[0] + c[3]) * 0.5 * g.width - g.x0 * c[3]) / g.step, ((c[1] + c[3]) * 0.5 * g.height - g.y0 * c[3]) / g.step, c[2], c[3]]
    }).collect();
    let near = 1e-9 * h.iter().fold(0.0f64, |a, p| a.max(p[3].abs())).max(1e-300);
    let flat = |p: [f64; 4]| [p[0] / p[3], p[1] / p[3], p[2] / p[3]];
    for t in m.tris {
        let Some(q) = (|| Some([*h.get(t[0] as usize)?, *h.get(t[1] as usize)?, *h.get(t[2] as usize)?]))() else { continue };
        let front = q.iter().filter(|p| p[3] > near).count();
        if front == 3 {
            fill([flat(q[0]), flat(q[1]), flat(q[2])], id, g, z);
        } else if front > 0 {
            // the part in front of the viewer: three or four corners
            let mut part = Vec::with_capacity(4);
            for k in 0..3 {
                let (a, b) = (q[k], q[(k + 1) % 3]);
                if a[3] > near {
                    part.push(flat(a));
                }
                if (a[3] > near) != (b[3] > near) {
                    let s = (near - a[3]) / (b[3] - a[3]);
                    let mut c: [f64; 4] = std::array::from_fn(|i| a[i] + (b[i] - a[i]) * s);
                    c[3] = near;
                    part.push(flat(c));
                }
            }
            for k in 2..part.len() {
                fill([part[0], part[k - 1], part[k]], id, g, z);
            }
        }
    }
}

fn fill(t: [[f64; 3]; 3], id: usize, g: &Grid, z: &mut [(f64, usize)]) {
    let range = |c: usize, n: usize| {
        let (lo, hi) = (t[0][c].min(t[1][c]).min(t[2][c]), t[0][c].max(t[1][c]).max(t[2][c]));
        let (a, b) = (lo.ceil().max(0.0), hi.floor().min(n as f64 - 1.0));
        (a <= b).then_some((a as usize, b as usize))
    };
    let (Some((i0, i1)), Some((j0, j1))) = (range(0, g.nx), range(1, g.ny)) else { return };
    let area = (t[1][0] - t[0][0]) * (t[2][1] - t[0][1]) - (t[2][0] - t[0][0]) * (t[1][1] - t[0][1]);
    if !(area.abs() > 0.0) || !area.is_finite() {
        return;
    }
    for j in j0..=j1 {
        let y = j as f64;
        for i in i0..=i1 {
            let x = i as f64;
            let e = |a: usize, b: usize| ((t[b][0] - t[a][0]) * (y - t[a][1]) - (t[b][1] - t[a][1]) * (x - t[a][0])) / area;
            let (w0, w1, w2) = (e(1, 2), e(2, 0), e(0, 1));
            if w0 >= 0.0 && w1 >= 0.0 && w2 >= 0.0 {
                // (depth over w is linear on the screen, in perspective as in orthographic views)
                let d = w0 * t[0][2] + w1 * t[1][2] + w2 * t[2][2];
                let p = &mut z[j * g.nx + i];
                if d < p.0 {
                    *p = (d, id);
                }
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const ID: [[f64; 4]; 4] = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]];

    const T: [[u32; 3]; 2] = [[0, 1, 2], [0, 2, 3]];
    const G: Grid = Grid { x0: 0.0, y0: 0.0, step: 1.0, nx: 101, ny: 101, width: 100.0, height: 100.0 };

    fn square(s: f32, x: f32, z: f32) -> [[f32; 3]; 4] {
        [[x - s, -s, z], [x + s, -s, z], [x + s, s, z], [x - s, s, z]]
    }

    #[test]
    fn nearer_squares_hide_farther_ones() {
        // orthographic, depth = z: a big near square hides a small far one, not one beside it
        let (a, b, c) = (square(0.5, 0.0, 0.1), square(0.3, 0.0, 0.5), square(0.2, 0.75, 0.5));
        let of = |p| Mesh { points: p, tris: &T, m: ID };
        assert_eq!(visible(&[of(&a), of(&b), of(&c)], &G), vec![0, 2]);
        assert_eq!(visible(&[of(&b), of(&a)], &G), vec![1]);
    }

    #[test]
    fn perspective_and_a_floor_under_the_viewer() {
        // the viewer at the origin looking along -z: w = -z, depth -1 at z -1 .. 1 far away
        let m = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, -1.0, -2.0], [0.0, 0.0, -1.0, 0.0]];
        let of = |p| Mesh { points: p, tris: &T, m };
        // a wall of half size 1 at z -4 covers the angle 1/4; one of 1.9 at z -8 (less than 1/4) lies behind it, 2.5 looks out
        let (near, far, wide) = (square(1.0, 0.0, -4.0), square(1.9, 0.0, -8.0), square(2.5, 0.0, -8.0));
        assert_eq!(visible(&[of(&far), of(&near)], &G), vec![1]);
        assert_eq!(visible(&[of(&wide), of(&near)], &G), vec![0, 1]);
        // a floor from behind the viewer to far in front (y -1): seen below the middle, and it hides what is under it
        let floor = [[-50.0, -1.0, 10.0], [50.0, -1.0, 10.0], [50.0, -1.0, -50.0], [-50.0, -1.0, -50.0]];
        let under = [[-0.2, -1.6, -4.0], [0.2, -1.6, -4.0], [0.2, -1.2, -4.0], [-0.2, -1.2, -4.0]];
        assert_eq!(visible(&[of(&floor), of(&under), of(&near)], &G), vec![0, 2]);
        assert_eq!(visible(&[of(&under)], &G), vec![0]);
        // behind the viewer: nothing
        assert!(visible(&[of(&square(1.0, 0.0, 4.0))], &G).is_empty());
    }
}
