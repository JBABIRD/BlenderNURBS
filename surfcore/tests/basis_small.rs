// SPDX-License-Identifier: Apache-2.0
//! The allocation-free basis derivatives (Piegl & Tiller A2.3) against the general routine: clamped, repeated
//! (multiple) and unclamped knots, degrees 1 to 9, at knots and between them.
use surfcore::basis::{basis_derivatives, ders_basis_small, find_span, SMALL_DEGREE};

#[test]
fn small_basis_matches_general() {
    let mut worst: f64 = 0.0;
    for p in 1..=9usize {
        let n = p + 7; // control points
        let mut sets: Vec<Vec<f64>> = Vec::new();
        // clamped uniform
        let mut k = vec![0.0; p + 1];
        for i in 1..(n - p) {
            k.push(i as f64);
        }
        k.extend(vec![(n - p) as f64; p + 1]);
        sets.push(k.clone());
        // a knot of multiplicity p (C0) and an uneven one
        let mut m = vec![0.0; p + 1];
        let inner = n - p - 1;
        let mut vals: Vec<f64> = Vec::new();
        for i in 0..inner {
            vals.push(if i < p.min(inner) { 2.0 } else { 2.0 + (i as f64).powf(1.3) });
        }
        vals.sort_by(|a, b| a.partial_cmp(b).unwrap());
        m.extend(vals);
        let last = m[m.len() - 1] + 1.5;
        m.extend(vec![last; p + 1]);
        sets.push(m);
        // unclamped
        sets.push((0..n + p + 1).map(|i| i as f64 * 0.7 + (i as f64).sin() * 0.1).collect());
        for knots in sets {
            assert_eq!(knots.len(), n + p + 1);
            let (a, b) = (knots[p], knots[n]);
            for t in 0..=200 {
                let u = a + (b - a) * t as f64 / 200.0;
                let span = find_span(&knots, p, n, u);
                let g = basis_derivatives(&knots, p, span, u, 2);
                let mut s = [[0.0; SMALL_DEGREE + 1]; 3];
                ders_basis_small(&knots, p, span, u, 2, &mut s);
                for kk in 0..=2 {
                    for r in 0..=p {
                        let scale = 1.0 + g[kk][r].abs();
                        worst = worst.max((g[kk][r] - s[kk][r]).abs() / scale);
                    }
                }
            }
        }
    }
    assert!(worst < 1e-9, "largest difference {worst}");
}
