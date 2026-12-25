// SPDX-License-Identifier: Apache-2.0
//! Stitch caps (Trim Stitches / Trim Seams) on plain geometry, many closest points at once, and rays that go round in rounding.

use surfcore::basis::{bezier_knots, clamped_uniform_knots};
use surfcore::diagnose::{face_closest_many, surface_closest_runs, Face};
use surfcore::ops::{ray_surface, ray_surface_each, surface_closest};
use surfcore::stitch_caps::{caps, Stitch};
use surfcore::surface::NurbsSurface;
use surfcore::Vec3;

fn grid(du: usize, dv: usize, nu: usize, nv: usize, f: impl Fn(f64, f64) -> Vec3) -> NurbsSurface {
    let pts = (0..nu).flat_map(|i| (0..nv).map(move |j| (i as f64 / (nu - 1) as f64, j as f64 / (nv - 1) as f64))).map(|(a, b)| f(a, b)).collect();
    NurbsSurface::new(du, dv, clamped_uniform_knots(du, nu), clamped_uniform_knots(dv, nv), nu, nv, pts, None).unwrap()
}

fn rays(n: usize) -> Vec<(f64, f64)> {
    (0..n).map(|i| (std::f64::consts::TAU * i as f64 / n as f64).sin_cos()).map(|(s, c)| (c, s)).collect()
}

/// A bump z = lift + 2 a (1 - a) + 2 b (1 - b) over the unit square from x0 on, as a biquadratic patch.
fn bump(x0: f64, lift: f64) -> NurbsSurface {
    let hump = |i: usize| [0.0, 1.0, 0.0][i];
    let pts = (0..3).flat_map(|i| (0..3).map(move |j| Vec3::new(x0 + i as f64 / 2.0, j as f64 / 2.0, lift + hump(i) + hump(j)))).collect();
    NurbsSurface::new(2, 2, bezier_knots(2), bezier_knots(2), 3, 3, pts, None).unwrap()
}

#[test]
fn the_cap_runs_where_the_stitch_meets_the_seam() {
    // at lift -0.75 the bump meets z = 0 on the circle of radius sqrt(1/8) about the middle
    let up = Vec3::new(0.0, 0.0, 1.0);
    let seam = grid(3, 3, 6, 4, |a, b| Vec3::new(-1.0 + 30.0 * a, -1.0 + 3.0 * b, 0.0));
    let ts: Vec<Stitch> = [(0.0, -0.75), (3.0, -0.75), (6.0, 0.5), (9.0, -2.0)]
        .iter()
        .map(|&(x, z)| Stitch { surface: bump(x, z), seams: vec![0], up })
        .collect();
    let got = caps(std::slice::from_ref(&seam), &ts, &rays(96), false);
    assert!(got[2].is_none() && got[3].is_none(), "wholly above, wholly below");
    for (t, cap) in ts.iter().zip(&got).take(2) {
        let cap = cap.as_ref().unwrap();
        let on = cap.on_seam[0].as_ref().unwrap();
        assert_eq!((cap.rim.len(), on.len()), (96, 96));
        for (&(a, b), &(u, v)) in cap.rim.iter().zip(on) {
            let r = (a - 0.5).hypot(b - 0.5);
            assert!((r - 0.125f64.sqrt()).abs() < 2e-6, "{r}");
            assert!(t.surface.point(a, b).distance(seam.point(u, v)) < 4e-6);
        }
    }
}

#[test]
fn past_the_seams_edge_the_boundary_leaves_it() {
    // the seam ends at x = 0.6, under the stitch: with `over` the boundary runs along that edge, without it goes on
    let up = Vec3::new(0.0, 0.0, 1.0);
    let seam = grid(1, 1, 2, 2, |a, b| Vec3::new(-1.0 + 1.6 * a, -1.0 + 3.0 * b, 0.0));
    let ts = [Stitch { surface: bump(0.0, -0.75), seams: vec![0], up }];
    let over = caps(std::slice::from_ref(&seam), &ts, &rays(96), true).remove(0).unwrap();
    let far = over.rim.iter().map(|p| p.0).fold(0.0, f64::max);
    assert!((far - 0.6).abs() < 5e-6, "{far}");
    assert!(over.rim.iter().filter(|p| (p.0 - 0.6).abs() < 5e-6).count() > 10);
    let free = caps(std::slice::from_ref(&seam), &ts, &rays(96), false).remove(0).unwrap();
    assert!(free.on_seam[0].is_none(), "part of the boundary lies beside the seam");
}

#[test]
fn many_paths_at_once_give_each_path_s_own_points() {
    let s = grid(3, 3, 7, 6, |a, b| Vec3::new(20.0 * a, 8.0 * b, (5.0 * a).sin() + (4.0 * b).cos()));
    let paths: Vec<Vec<Vec3>> = (0..40)
        .map(|r| (0..15).map(|i| Vec3::new(0.5 * r as f64 + 0.1 * i as f64, 0.2 * r as f64, 1.0 + 0.05 * i as f64)).collect())
        .collect();
    let runs: Vec<&[Vec3]> = paths.iter().map(|p| &p[..]).collect();
    let none = Vec::new();
    let face = Face::new(&s, &none);
    for (many, one) in surface_closest_runs(&s, &runs).iter().zip(&paths) {
        for (a, b) in many.iter().zip(face_closest_many(&face, one)) {
            assert_eq!((a.u, a.v, a.point.to_array(), a.normal.to_array()), (b.u, b.v, b.point.to_array(), b.normal.to_array()));
        }
    }
}

/// The ray search as it was before it knew that it goes round: every one of its 40 steps taken.
fn all_steps(s: &NurbsSurface, p: Vec3, d: Vec3, guess: (f64, f64)) -> (f64, f64) {
    let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
    let (mut u, mut v) = guess;
    for _ in 0..40 {
        let dd = s.derivatives(u, v, 1);
        let q = dd[0][0] - p;
        let r = q - d * q.dot(d);
        let su = dd[1][0] - d * dd[1][0].dot(d);
        let sv = dd[0][1] - d * dd[0][1].dot(d);
        let (a, b, c, f, g) = (su.dot(su), su.dot(sv), sv.dot(sv), r.dot(su), r.dot(sv));
        let det = a * c - b * b;
        if det.abs() < 1e-300 {
            break;
        }
        let (du, dv) = ((c * f - b * g) / det, (a * g - b * f) / det);
        (u, v) = ((u - du).clamp(u0, u1), (v - dv).clamp(v0, v1));
        if du.abs() + dv.abs() < 1e-14 {
            break;
        }
    }
    (u, v)
}

#[test]
fn a_ray_that_goes_round_ends_where_all_its_steps_end() {
    // 20 m long and 24 mm wide, in metres: rounding keeps the steps above the search's limit
    let s = grid(5, 5, 6, 20, |a, b| Vec3::new(10.0 + 0.012 * a, 20.0 * b, 1e-3 * (3.0 * a).sin()));
    let d = Vec3::new(0.01, -0.02, 1.0).normalized(0.0).unwrap();
    let mut pts = Vec::new();
    for i in 0..60 {
        for j in 0..60 {
            pts.push(Vec3::new(10.0 + 0.0002 * i as f64, 0.1234 + 0.33 * j as f64, 0.002));
        }
    }
    let guesses: Vec<(f64, f64)> = pts.iter().map(|p| (0.5, p.y / 20.0 + 1e-3)).collect();
    let many = ray_surface_each(&s, &pts, &[d], Some(&guesses));
    let d1 = d.normalized(1e-300).unwrap(); // (the search makes it a unit vector once more)
    for ((p, g), hit) in pts.iter().zip(&guesses).zip(&many) {
        let (u, v, q) = hit.unwrap();
        assert_eq!((u, v), all_steps(&s, *p, d1, *g));
        assert_eq!(q.to_array(), ray_surface(&s, *p, d, Some(*g)).unwrap().2.to_array());
    }
    let c = surface_closest(&s, pts[0]);
    assert!(c.2 < 0.01);
}
