// SPDX-License-Identifier: Apache-2.0
use surfcore::curve::NurbsCurve;
use surfcore::curve_alias_fit::{alias_fit, Source};
use surfcore::Vec3;

/// The curve's polynomials over 0 .. 1, from its derivatives at the start of every span.
fn pieces(c: &NurbsCurve, w: f64) -> Source {
    let (lo, hi) = c.domain();
    let mut starts = c.knots[c.degree..c.points.len()].to_vec();
    starts.dedup();
    let mut coef = Vec::new();
    for a in &starts {
        let mut k = 1.0;
        for (i, d) in c.derivatives(*a, c.degree).iter().enumerate() {
            k *= if i > 0 { (hi - lo) / i as f64 } else { 1.0 };
            coef.push([d.x * k * w, d.y * k * w, d.z * k * w, if i == 0 { w } else { 0.0 }]);
        }
    }
    let starts = starts.iter().map(|a| (a - lo) / (hi - lo)).collect();
    Source::new(starts, coef, c.degree + 1, w != 1.0).unwrap()
}

fn curve(degree: usize, knots: &[f64], pts: &[(f64, f64)]) -> NurbsCurve {
    NurbsCurve::new(degree, knots.to_vec(), pts.iter().map(|p| Vec3::new(p.0, p.1, 0.0)).collect(), None).unwrap()
}

const THREE: [f64; 10] = [0.0, 0.0, 0.0, 0.0, 1.0, 2.0, 3.0, 3.0, 3.0, 3.0];

fn worst(got: &[[f64; 3]], want: &[(f64, f64)]) -> f64 {
    assert_eq!(got.len(), want.len());
    got.iter().zip(want).map(|(a, b)| (a[0] - b.0).abs().max((a[1] - b.1).abs()).max(a[2].abs())).fold(0.0, f64::max)
}

// Recorded in Alias 2027.1 (alias_check/FIT_CURVE_2027.md): a wave fitted roughly, and a gentle curve that takes
// thousands of passes and stops when they gain nothing more.
#[test]
fn recorded_fits() {
    let wave = curve(3, &THREE, &[(620.0, 420.0), (680.0, 500.0), (740.0, 420.0), (800.0, 500.0), (860.0, 420.0), (900.0, 480.0)]);
    let (f, _) = alias_fit(pieces(&wave, 1.0), 3, 1, 0.01, 500, false).unwrap();
    assert!(worst(&f, &[(620.0, 420.0), (634.286076, 517.133725), (921.838177, 409.641342), (900.0, 480.0)]) < 0.001, "{f:?}");
    let gentle = curve(3, &THREE, &[(0.0, 0.014), (53.038, 0.896), (127.381, 0.576), (255.156, 1.42), (349.276, 0.579), (364.955, 0.134)]);
    let (f, far) = alias_fit(pieces(&gentle, 1.0), 3, 1, 0.01, 500, false).unwrap();
    assert!(worst(&f, &[(0.0, 0.014), (33.5782792, 0.8858561), (325.0345784, 1.7026253), (364.955, 0.134)]) < 0.006, "{f:?}");
    assert!((far - 0.092535).abs() < 1e-4, "{far}");
}

// Several spans, a rational source (all weights 2: the same curve), a place far from the origin, points above the plane.
#[test]
fn the_same_curve_given_in_other_ways() {
    let c = curve(3, &THREE, &[(0.0, 0.0), (60.0, 30.0), (120.0, -30.0), (180.0, 60.0), (240.0, 0.0), (300.0, 40.0)]);
    for (d, s) in [(3, 1), (3, 3), (5, 2), (2, 4), (1, 3)] {
        let (f, far) = alias_fit(pieces(&c, 1.0), d, s, 0.01, 20, false).unwrap();
        assert_eq!(f.len(), d + s);
        let (g, _) = alias_fit(pieces(&c, 2.0), d, s, 0.01, 20, false).unwrap();
        let moved = NurbsCurve { points: c.points.iter().map(|p| *p + Vec3::new(5000.0, -3000.0, 800.0)).collect(), ..c.clone() };
        let (h, far2) = alias_fit(pieces(&moved, 1.0), d, s, 0.01, 20, false).unwrap();
        for i in 0..f.len() {
            for (e, o) in [5000.0, -3000.0, 800.0].iter().enumerate() {
                assert!((f[i][e] - g[i][e]).abs() < 1e-6 && (f[i][e] + o - h[i][e]).abs() < 1e-6, "{d}/{s} {f:?} {g:?} {h:?}");
            }
        }
        assert!((far - far2).abs() < 1e-7);
    }
    // three cubic spans at the source's own knots: the source itself
    assert!(alias_fit(pieces(&c, 1.0), 3, 3, 1e-6, 50, false).unwrap().1 < 1e-3);
}

#[test]
fn bad_input_is_refused() {
    let c = curve(3, &THREE, &[(0.0, 0.0), (60.0, 30.0), (120.0, -30.0), (180.0, 60.0), (240.0, 0.0), (300.0, 40.0)]);
    for (d, s, tol) in [(0, 3, 0.1), (10, 1, 0.1), (1, 1, 0.1), (3, 0, 0.1), (3, 1, f64::NAN)] {
        assert!(alias_fit(pieces(&c, 1.0), d, s, tol, 5, false).is_none());
    }
    let point = curve(3, &THREE, &[(5.0, 5.0); 6]);
    assert!(alias_fit(pieces(&point, 1.0), 3, 1, 0.1, 5, false).is_none());
    assert!(Source::new(vec![0.0], vec![[f64::NAN; 4]; 4], 4, false).is_none());
    assert!(Source::new(vec![0.0, 0.5], vec![[0.0; 4]; 4], 4, false).is_none());
    assert!(Source::new(vec![], vec![], 4, false).is_none());
}
