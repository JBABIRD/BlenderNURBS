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
