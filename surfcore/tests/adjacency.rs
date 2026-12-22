// SPDX-License-Identifier: Apache-2.0
//! Pick Chain contacts on large models: the sampling must follow each face's size, not the model's.

use surfcore::adjacency::{chain, face_contacts, FaceBoundary};
use surfcore::surface::NurbsSurface;
use surfcore::vec3::Vec3;

/// A flat bilinear patch x0..x1 by y0..y1 at height z.
fn patch(x0: f64, y0: f64, x1: f64, y1: f64, z: f64) -> NurbsSurface {
    let pts = vec![Vec3::new(x0, y0, z), Vec3::new(x0, y1, z), Vec3::new(x1, y0, z), Vec3::new(x1, y1, z)];
    NurbsSurface::new(1, 1, vec![0.0, 0.0, 1.0, 1.0], vec![0.0, 0.0, 1.0, 1.0], 2, 2, pts, None).unwrap()
}

fn square_loop() -> Vec<(f64, f64)> {
    let n = 32;
    let mut lp = Vec::new();
    for k in 0..n {
        lp.push((k as f64 / n as f64, 0.0));
    }
    for k in 0..n {
        lp.push((1.0, k as f64 / n as f64));
    }
    for k in 0..n {
        lp.push((1.0 - k as f64 / n as f64, 1.0));
    }
    for k in 0..n {
        lp.push((0.0, 1.0 - k as f64 / n as f64));
    }
    lp
}

#[test]
fn grid_of_faces_with_a_far_part() {
    // 30 x 30 faces of 45 mm (in m), a 2 mm wide strip along the grid's top edge, and one 10 m face 50 m away
    let n = 30;
    let s = 0.045;
    let mut surfs = Vec::new();
    for i in 0..n {
        for j in 0..n {
            surfs.push(patch(i as f64 * s, j as f64 * s, (i + 1) as f64 * s, (j + 1) as f64 * s, 0.0));
        }
    }
    let top = n as f64 * s;
    surfs.push(patch(0.0, top, s, top + 0.002, 0.0)); // touches face (0, n-1) along 45 mm
    surfs.push(patch(50.0, 50.0, 60.0, 60.0, 0.0));
    let lp = vec![square_loop()];
    let fb: Vec<FaceBoundary> = surfs.iter().map(|x| FaceBoundary { surface: x, loops: &lp }).collect();
    let t0 = std::time::Instant::now();
    let c = face_contacts(&fb, 1e-4);
    let el = t0.elapsed().as_secs_f64();
    println!("{} contacts in {el:.2} s", c.len());
    assert_eq!(c.len(), 2 * n * (n - 1) + 1);
    assert!(c.iter().all(|x| x.max_gap < 1e-9 && x.max_angle_deg < 1e-6));
    let strip = n * n;
    let ch = chain(&c, strip, 1e-5, Some(1.0));
    assert_eq!(ch.len(), n * n + 1, "the whole grid and the strip, not the far face");
    assert!(el < 20.0, "took {el} s");
}

/// A closed rational cylinder of radius r around z, z0..z1 (circle in u: 4 quarter arcs, degree 2; v linear).
fn cylinder(r: f64, z0: f64, z1: f64) -> NurbsSurface {
    let h = std::f64::consts::FRAC_1_SQRT_2;
    let ring = [(1.0, 0.0, 1.0), (1.0, 1.0, h), (0.0, 1.0, 1.0), (-1.0, 1.0, h), (-1.0, 0.0, 1.0), (-1.0, -1.0, h), (0.0, -1.0, 1.0), (1.0, -1.0, h), (1.0, 0.0, 1.0)];
    let mut pts = Vec::new();
    let mut w = Vec::new();
    for &(x, y, wt) in &ring {
        for z in [z0, z1] {
            pts.push(Vec3::new(x * r, y * r, z));
            w.push(wt);
        }
    }
    let ku = vec![0.0, 0.0, 0.0, 0.25, 0.25, 0.5, 0.5, 0.75, 0.75, 1.0, 1.0, 1.0];
    NurbsSurface::new(2, 1, ku, vec![0.0, 0.0, 1.0, 1.0], 9, 2, pts, Some(w)).unwrap()
}

/// A single-span arc patch of a cylinder of radius r: angles a0..a1 (at most 90 degrees), z0..z1.
fn arc_patch(r: f64, a0: f64, a1: f64, z0: f64, z1: f64) -> NurbsSurface {
    let am = 0.5 * (a0 + a1);
    let half = 0.5 * (a1 - a0);
    let rm = r / half.cos();
    let ring = [(r * a0.cos(), r * a0.sin(), 1.0), (rm * am.cos(), rm * am.sin(), half.cos()), (r * a1.cos(), r * a1.sin(), 1.0)];
    let mut pts = Vec::new();
    let mut w = Vec::new();
    for &(x, y, wt) in &ring {
        for z in [z0, z1] {
            pts.push(Vec3::new(x, y, z));
            w.push(wt);
        }
    }
    NurbsSurface::new(2, 1, vec![0.0, 0.0, 0.0, 1.0, 1.0, 1.0], vec![0.0, 0.0, 1.0, 1.0], 3, 2, pts, Some(w)).unwrap()
}

#[test]
fn large_rational_cylinders_share_their_circle() {
    // R 4 m: the chord error of the sampled edges (about 0.1 mm) is far over the 0.01 mm tolerance; the true gap is 0
    for r in [0.04, 4.0, 40.0] {
        let lower = cylinder(r, 0.0, 0.08 * r / 0.04);
        let upper = cylinder(r, 0.08 * r / 0.04, 0.18 * r / 0.04);
        let apart = cylinder(r, 0.08 * r / 0.04 + 5e-5, 0.18 * r / 0.04); // 0.05 mm above the lower one's top
        let lp = vec![square_loop()];
        let fb = [FaceBoundary { surface: &lower, loops: &lp }, FaceBoundary { surface: &upper, loops: &lp }];
        let c = face_contacts(&fb, 1e-4);
        assert_eq!(c.len(), 1, "R {r}: {c:?}");
        assert!(c[0].max_gap < 1e-7, "R {r}: gap {}", c[0].max_gap);
        assert!(c[0].max_angle_deg < 1e-3, "R {r}: angle {}", c[0].max_angle_deg);
        assert_eq!(chain(&c, 0, 1e-5, Some(1.0)), vec![0, 1], "R {r}");
        let fb = [FaceBoundary { surface: &lower, loops: &lp }, FaceBoundary { surface: &apart, loops: &lp }];
        let c = face_contacts(&fb, 1e-4);
        assert!(c.iter().all(|x| (x.max_gap - 5e-5).abs() < 1e-6), "R {r}: {c:?}");
        assert_eq!(chain(&c, 0, 1e-5, Some(1.0)), vec![0], "R {r}: 0.05 mm apart");
    }
}

#[test]
fn trimmed_helix_edge_of_a_large_cylinder() {
    // one cylinder of R 4 m, 2 m high, trimmed below the helix v = 0.3 + 0.4 u; a 6 m high one trimmed above the same helix
    // (other parameters, so the two faces' samples do not fall on each other); the true gap is 0
    let r = 4.0;
    let low = cylinder(r, 0.0, 2.0);
    let high = cylinder(r, 0.0, 6.0);
    let helix = |u: f64, h: f64| (u, (0.3 + 0.4 * u) * 2.0 / h);
    let lp_low = vec![vec![(0.0, 0.0), (1.0, 0.0), helix(1.0, 2.0), helix(0.0, 2.0)]];
    let lp_high = vec![vec![helix(0.0, 6.0), helix(1.0, 6.0), (1.0, 1.0), (0.0, 1.0)]];
    for dz in [0.0, 5e-5] {
        let high = if dz == 0.0 { high.clone() } else { cylinder(r, dz, 6.0 + dz) };
        let fb = [FaceBoundary { surface: &low, loops: &lp_low }, FaceBoundary { surface: &high, loops: &lp_high }];
        let c = face_contacts(&fb, 1e-4);
        let ch = chain(&c, 0, 1e-5, Some(1.0));
        if dz == 0.0 {
            assert_eq!(c.len(), 1, "{c:?}");
            assert!(c[0].max_gap < 1e-7, "gap {}", c[0].max_gap);
            assert_eq!(ch, vec![0, 1]);
        } else {
            assert_eq!(ch, vec![0], "0.05 mm apart: {c:?}");
        }
    }
}

#[test]
fn many_curved_faces_timing() {
    // 24 x 120 arc patches of 15 degrees on a R 4 m cylinder, 50 and 500 mm high by turns (so the samples of two rows do
    // not fall on each other; the sampled edges' chord error about 0.001 mm: the gaps are measured on the true edges)
    let (na, nz, r) = (24, 120, 4.0);
    let step = std::f64::consts::TAU / na as f64;
    let mut surfs = Vec::new();
    for i in 0..na {
        for j in 0..nz {
            let z = |j: usize| (j / 2) as f64 * 0.55 + (j % 2) as f64 * 0.05;
            surfs.push(arc_patch(r, i as f64 * step, (i + 1) as f64 * step, z(j), z(j + 1)));
        }
    }
    let lp = vec![square_loop()];
    let fb: Vec<FaceBoundary> = surfs.iter().map(|x| FaceBoundary { surface: x, loops: &lp }).collect();
    let t0 = std::time::Instant::now();
    let c = face_contacts(&fb, 1e-4);
    let el = t0.elapsed().as_secs_f64();
    println!("{} curved faces: {} contacts in {el:.2} s", surfs.len(), c.len());
    assert_eq!(c.len(), na * nz + na * (nz - 1));
    assert!(c.iter().all(|x| x.max_gap < 1e-7), "{:?}", c.iter().map(|x| x.max_gap).fold(0.0, f64::max));
    assert_eq!(chain(&c, 0, 1e-5, Some(1.0)).len(), na * nz);
}
