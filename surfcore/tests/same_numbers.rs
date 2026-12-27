// SPDX-License-Identifier: Apache-2.0
//! Shortcuts that must give the same numbers to the last digit (2026-12-27: fillets on narrow rings 4 to 6 times as fast).
use surfcore::iges_read::project_uv;
use surfcore::ops::{fit_curve, fit_curve_knots, fit_lines, fit_lines_knots};
use surfcore::NurbsSurface;
use surfcore::Vec3;

fn wavy(k: usize, l: usize) -> Vec3 {
    let (x, y) = (k as f64, l as f64);
    Vec3::new(10.0 * x + (1.3 * x + y).sin(), 7.0 * y + (0.7 * x * y).cos(), 5.0 * (0.4 * x - 0.9 * y).sin())
}

/// Lines fitted together have the CVs each has alone.
#[test]
fn lines_fitted_at_once() {
    let n = 61;
    let t: Vec<f64> = (0..n).map(|k| (k as f64 / (n - 1) as f64).powf(1.2)).collect();
    let lines: Vec<Vec<Vec3>> = (0..9).map(|l| (0..n).map(|k| wavy(k, l)).collect()).collect();
    for (p, spans) in [(1, 1), (1, 7), (3, 1), (5, 12), (7, 40)] {
        let all = fit_lines(&lines, p, spans, &t).unwrap();
        for (l, cvs) in lines.iter().zip(&all) {
            assert_eq!(cvs, &fit_curve(l, p, spans, Some(&t)).unwrap().points, "degree {p}, {spans} spans");
        }
    }
    let knots = vec![0.0, 0.0, 0.0, 0.0, 0.2, 0.2, 0.9, 1.0, 1.0, 1.0, 1.0];
    let all = fit_lines_knots(&lines, 3, &knots, &t).unwrap();
    assert_eq!(all[4], fit_curve_knots(&lines[4], 3, knots, &t).unwrap().points);
    assert!(fit_lines(&lines, 5, 80, &t).is_err());
}

/// The places kept for the first guess are those of the surface asked about: also after a CV moved, and with many surfaces in turn.
#[test]
fn a_changed_surface_has_places_of_its_own() {
    let kn = vec![0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0];
    let plate = |lift: f64| {
        let pts = (0..16).map(|i| Vec3::new(30.0 * (i / 4) as f64, 30.0 * (i % 4) as f64, if i == 5 { lift } else { 0.0 })).collect();
        NurbsSurface::new(3, 3, kn.clone(), kn.clone(), 4, 4, pts, None).unwrap()
    };
    let mut s = plate(0.0);
    for round in 0..3 {
        for k in 0..12 {
            let lift = 9.0 * k as f64 + round as f64;
            s.points[5].z = lift;
            for (u, v) in [(0.3, 0.4), (0.8, 0.1), (0.52, 0.97)] {
                let (a, b) = project_uv(&s, s.point(u, v), None);
                assert!((a - u).abs() < 1e-9 && (b - v).abs() < 1e-9, "lift {lift}: {a} {b} for {u} {v}");
                assert_eq!((a, b), project_uv(&plate(lift), s.point(u, v), None));
            }
        }
    }
}
