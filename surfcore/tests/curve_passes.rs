// SPDX-License-Identifier: Apache-2.0
use surfcore::curve_passes::{free_passes, PolyBasis};
use surfcore::Vec3;

// Cubic Bernstein polynomials, one span.
const COEF: [f64; 16] = [1.0, -3.0, 3.0, -1.0, 0.0, 3.0, -6.0, 3.0, 0.0, 0.0, 3.0, -3.0, 0.0, 0.0, 0.0, 1.0];

fn at(cv: &[Vec3; 4], u: f64) -> Vec3 {
    let v = 1.0 - u;
    cv[0] * (v * v * v) + cv[1] * (3.0 * u * v * v) + cv[2] * (3.0 * u * u * v) + cv[3] * (u * u * u)
}

#[test]
fn samples_of_a_cubic_give_the_cubic_back() {
    let cv = [Vec3::ZERO, Vec3::new(100.0, 60.0, 5.0), Vec3::new(200.0, -60.0, 10.0), Vec3::new(300.0, 0.0, 0.0)];
    let t: Vec<f64> = (0..25).map(|i| i as f64 / 24.0).collect();
    let q: Vec<Vec3> = t.iter().map(|u| at(&cv, *u)).collect();
    let basis = PolyBasis { degree: 3, n: 4, starts: &[0.0], coef: &COEF };
    let one = free_passes(&basis, &q, &t, 1, 2, false).unwrap().unwrap();
    assert!(one.iter().zip(&cv).all(|(a, b)| a.distance(*b) < 1e-10));
    // from wrong parameters the passes lead to the same curve
    let p: Vec<f64> = t.iter().map(|u| u + 0.05 * u * (1.0 - u)).collect();
    let many = free_passes(&basis, &q, &p, 20000, 2, false).unwrap().unwrap();
    let far = t.iter().map(|u| {
        let c = [many[0], many[1], many[2], many[3]];
        (0..=2000).map(|i| at(&c, i as f64 / 2000.0).distance(at(&cv, *u))).fold(f64::MAX, f64::min)
    });
    assert!(far.fold(0.0, f64::max) < 0.2);
}

#[test]
fn bad_input_is_refused() {
    let basis = PolyBasis { degree: 3, n: 4, starts: &[0.0], coef: &COEF };
    let q = [Vec3::ZERO, Vec3::new(1.0, 0.0, 0.0), Vec3::new(2.0, 0.0, 0.0)];
    assert!(free_passes(&basis, &q, &[0.0, 1.0], 5, 2, false).is_err());
    assert!(free_passes(&basis, &q, &[0.0, f64::NAN, 1.0], 5, 2, false).is_err());
    assert!(free_passes(&basis, &q, &[0.0, 0.5, 1.0], 0, 2, false).is_err());
    assert!(free_passes(&PolyBasis { degree: 3, n: 4, starts: &[0.0], coef: &COEF[1..] }, &q, &[0.0, 0.5, 1.0], 5, 2, false).is_err());
    // all samples at the ends: nothing holds the inner CVs
    assert!(free_passes(&basis, &q, &[0.0, 0.0, 1.0], 5, 2, false).unwrap().is_none());
}
