// SPDX-License-Identifier: MIT
use nurbs_kernel::{
    diagnostic::{endpoints, Endpoint, Policy},
    Curve,
};
fn line(start: [f64; 3], end: [f64; 3]) -> Curve {
    Curve::new(
        1,
        vec![start, end],
        vec![1.0; 2],
        vec![2.0, 2.0, 7.0, 7.0],
        false,
    )
    .unwrap()
}
#[test]
fn automotive_gaps_orientation_and_thresholds() {
    let policy = Policy {
        speed_floor_mm: 1e-9,
        gap_mm: Some(0.01),
        angle_rad: Some(0.001),
    };
    for size in [0.1, 1000.0, 6000.0, 20000.0] {
        let a = line([0.0; 3], [size, 0.0, 0.0]);
        let b = line([size, 0.005, 0.0], [2.0 * size, 0.005, 0.0]);
        let d = endpoints(&a, Endpoint::End, 1, &b, Endpoint::Start, 1, policy).unwrap();
        assert_eq!(d.gap_mm, 0.005);
        assert_eq!(d.angle_rad, Some(0.0));
        assert_eq!(d.gap_pass, Some(true));
        assert_eq!(d.tangent_pass, Some(true));
        let reverse = endpoints(&a, Endpoint::End, 1, &b, Endpoint::Start, -1, policy).unwrap();
        assert_eq!(reverse.angle_rad, Some(std::f64::consts::PI));
        assert_eq!(reverse.tangent_pass, Some(false));
    }
}
#[test]
fn zero_and_near_zero_derivatives_are_singular() {
    let a = line([0.0; 3], [0.0; 3]);
    let b = line([0.0; 3], [1000.0, 0.0, 0.0]);
    let p = Policy {
        speed_floor_mm: 1e-8,
        gap_mm: None,
        angle_rad: Some(0.01),
    };
    let d = endpoints(&a, Endpoint::End, 1, &b, Endpoint::Start, 1, p).unwrap();
    assert!(d.singular);
    assert_eq!(d.angle_rad, None);
    assert_eq!(d.tangent_pass, None);
    assert_eq!(d.gap_pass, None);
    let tiny = line([0.0; 3], [1e-10, 0.0, 0.0]);
    assert!(
        endpoints(&tiny, Endpoint::Start, 1, &b, Endpoint::Start, 1, p)
            .unwrap()
            .singular
    );
    assert!(endpoints(&b, Endpoint::Start, 0, &b, Endpoint::Start, 1, p).is_err());
}
