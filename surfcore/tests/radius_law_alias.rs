// SPDX-License-Identifier: Apache-2.0
//! Surface Fillet's Variable Fillets radius law against Alias 2027.1 (alias_check/fillet_variable_explicit64_2027.json: the
//! floor-contact edge of fillets built with Explicit Control, 64 spans; notes/m3_variable_law.md), and Tubular Offset's radius
//! points (alias_check/TUBULAR_OFFSET_2027.md), which follow the same law.
use surfcore::build::{radius_law, RadiusLaw};

#[test]
fn variable_fillet_laws_as_alias() {
    let xs = [0.1, 0.25, 0.4, 0.55, 0.85];
    let cases: [(&[(f64, f64)], [f64; 5]); 6] = [
        (&[(0.0, 5.0), (0.3, 12.0), (0.7, 8.0), (1.0, 15.0)], [8.478227, 11.776557, 11.351563, 9.283936, 10.048587]),
        (&[(0.0, 5.0), (0.3, 12.0), (0.7, 15.0), (1.0, 15.0)], [7.545812, 10.996705, 13.427303, 14.688202, 15.000000]),
        (&[(0.0, 5.0), (0.3, 12.0), (0.7, 15.0), (1.0, 20.0)], [7.630911, 11.057897, 13.038486, 14.025308, 17.261226]),
        (&[(0.0, 5.0), (0.2, 12.0), (0.7, 15.0), (1.0, 20.0)], [8.660146, 13.117472, 14.531309, 14.797216, 17.199041]),
        (&[(0.0, 15.0), (0.2, 12.0), (0.7, 15.0), (1.0, 20.0)], [12.824674, 12.058512, 12.577921, 13.418289, 17.355900]),
        (&[(0.0, 15.0), (0.45, 12.0), (0.7, 15.0), (1.0, 20.0)], [14.014299, 12.795613, 12.070733, 12.534009, 17.590438]),
    ];
    for (pts, want) in cases {
        let law = RadiusLaw::new(pts);
        for (x, w) in xs.iter().zip(want) {
            assert!((law.at(*x) - w).abs() < 2e-4, "{pts:?} at {x}: {} (Alias {w})", law.at(*x));
        }
        for p in pts {
            assert!((law.at(p.0) - p.1).abs() < 1e-9);
        }
    }
}

#[test]
fn tubular_offset_laws_as_alias() {
    // (cm, stations 0.05 .. 0.95 every 0.15; recorded to 1e-4, read off a surface with noise up to 9e-4)
    let cases: [(&[(f64, f64)], [f64; 7]); 3] = [
        (&[(0.0, 1.0), (0.5, 3.0), (1.0, 1.0)], [1.2947, 2.1175, 2.7197, 2.9998, 2.7197, 2.1175, 1.2947]),
        (&[(0.0, 1.0), (0.25, 2.0), (1.0, 1.0)], [1.3104, 1.9695, 1.9668, 1.8325, 1.6360, 1.3871, 1.0978]),
        (&[(0.0, 1.0), (0.3, 2.0), (0.6, 1.5), (1.0, 2.5)], [1.2513, 1.8516, 1.9598, 1.6187, 1.5290, 1.8222, 2.3147]),
    ];
    for (pts, want) in cases {
        for (k, w) in want.iter().enumerate() {
            let x = 0.05 + 0.15 * k as f64;
            assert!((radius_law(pts, x) - w).abs() < 1e-3, "{pts:?} at {x}: {} (Alias {w})", radius_law(pts, x));
        }
    }
}

#[test]
fn two_points_linear_and_constant_beyond() {
    assert!((radius_law(&[(0.0, 5.0), (1.0, 15.0)], 0.3) - 8.0).abs() < 1e-12);
    assert!((radius_law(&[(0.2, 5.0), (0.8, 11.0)], 0.5) - 8.0).abs() < 1e-12);
    let pts = [(0.1, 5.0), (0.5, 12.0), (0.9, 15.0)];
    assert_eq!(radius_law(&pts, 0.0), 5.0);
    assert_eq!(radius_law(&pts, 1.0), 15.0);
}
