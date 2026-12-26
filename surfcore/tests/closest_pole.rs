// SPDX-License-Identifier: Apache-2.0
//! The closest point of a surface with one side closed to a point (a dome), also far from the origin: rounding leaves the
//! closed side a direction of its own, and the search ran off along it (up to 0.84 mm too far at 5 mm, 2026-12-26).
use surfcore::diagnose::surface_closest_runs;
use surfcore::iges_read::project_uv;
use surfcore::ops::surface_closest;
use surfcore::{NurbsSurface, Vec3};

fn dome(at: Vec3, flat: bool, deg: usize, weights: bool) -> NurbsSurface {
    let n = deg + 1;
    let h = std::f64::consts::FRAC_PI_2;
    let (mut p, mut w) = (Vec::new(), Vec::new());
    for i in 0..n {
        for j in 0..n {
            let (t, f) = (h * i as f64 / deg as f64, h * j as f64 / deg as f64);
            let z = if flat && i == 1 { 0.06 } else { 0.06 * t.cos() };
            p.push(at + if i == 0 { Vec3::new(0.0, 0.0, 0.06) } else { Vec3::new(0.1 * t.sin() * f.cos(), 0.1 * t.sin() * f.sin(), z) });
            w.push(if (i + 2 * j) % 3 == 0 { 1.4 } else { 0.8 });
        }
    }
    let k: Vec<f64> = (0..2 * n).map(|i| if i < n { 0.0 } else { 1.0 }).collect();
    NurbsSurface::new(deg, deg, k.clone(), k, n, n, p, if weights { Some(w) } else { None }).unwrap()
}

#[test]
fn closest_point_near_a_closed_side() {
    let mut bad = Vec::new();
    for at in [Vec3::new(0.0, 0.0, 0.0), Vec3::new(20.0, -15.0, 3.0), Vec3::new(-400.0, 90.0, 30.0)] {
        for deg in [2usize, 3, 5] {
            for (flat, weights) in [(false, false), (true, false), (false, true), (true, true)] {
                let s = dome(at, flat, deg, weights);
                let fine: Vec<Vec3> = (0..=120).flat_map(|i| (0..=60).map(move |j| (i, j))).map(|(i, j)| s.point((i as f64 / 120.0).powi(2), j as f64 / 60.0)).collect();
                for i in 0..=12 {
                    for j in 0..=8 {
                        let (u, v) = (0.12 * i as f64 / 12.0 + 1e-3, j as f64 / 8.0);
                        let d = s.derivatives(u, v, 1);
                        let m = d[1][0].cross(d[0][1]).normalized(1e-300).unwrap();
                        for off in [0.0, 0.005, -0.005] {
                            let q = s.point(u, v) + m * off;
                            let r = surface_closest(&s, q).2;
                            let f = fine.iter().map(|p| p.distance(q)).fold(f64::MAX, f64::min).min(off.abs());
                            if r > f + 1e-9 + 1e-12 * at.norm() {
                                bad.push((at.x, deg, flat, weights, u, v, off, (r - f) * 1000.0));
                            }
                        }
                    }
                }
            }
        }
    }
    assert!(bad.is_empty(), "{} points missed, the worst by {:.4} mm: {:?}", bad.len(), bad.iter().map(|b| b.7).fold(0.0, f64::max), &bad[..bad.len().min(4)]);
}

/// The same for many points at once (deviation), and for points on the surface itself (trims of imported files).
#[test]
fn runs_and_points_on_the_surface() {
    let (mut runs_bad, mut on_bad) = (Vec::new(), Vec::new());
    for at in [Vec3::new(0.0, 0.0, 0.0), Vec3::new(20.0, -15.0, 3.0), Vec3::new(-400.0, 90.0, 30.0)] {
        for deg in [2usize, 3, 5] {
            for (flat, weights) in [(false, false), (true, false), (false, true), (true, true)] {
                let s = dome(at, flat, deg, weights);
                for j in 0..=8 {
                    let v = j as f64 / 8.0;
                    let (mut q, mut want) = (Vec::new(), Vec::new());
                    for i in 0..=12 {
                        let u = 0.12 * i as f64 / 12.0 + 1e-3;
                        let d = s.derivatives(u, v, 1);
                        let m = d[1][0].cross(d[0][1]).normalized(1e-300).unwrap();
                        for off in [0.0, 0.005, -0.005] {
                            q.push(s.point(u, v) + m * off);
                            want.push(surface_closest(&s, q[q.len() - 1]).2);
                        }
                        let w = project_uv(&s, s.point(u, v), None);
                        let e = s.point(w.0, w.1).distance(s.point(u, v));
                        if e > 1e-9 + 1e-12 * at.norm() {
                            on_bad.push(e * 1000.0);
                        }
                    }
                    for (c, f) in surface_closest_runs(&s, &[&q])[0].iter().zip(&want) {
                        if c.dist > f + 1e-9 + 1e-12 * at.norm() {
                            runs_bad.push((c.dist - f) * 1000.0);
                        }
                    }
                }
            }
        }
    }
    let worst = |b: &[f64]| b.iter().copied().fold(0.0, f64::max);
    assert!(runs_bad.is_empty() && on_bad.is_empty(), "runs: {} points missed, up to {:.4} mm; on the surface: {}, up to {:.4} mm",
            runs_bad.len(), worst(&runs_bad), on_bad.len(), worst(&on_bad));
}
