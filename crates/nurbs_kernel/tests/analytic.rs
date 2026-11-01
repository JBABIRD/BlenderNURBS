// SPDX-License-Identifier: MIT
use nurbs_kernel::{Curve, Side, Status};

#[test]
fn line_with_nonunit_parameter_domain() {
    let c = Curve::new(
        1,
        vec![[0.0; 3], [1000.0, 200.0, -50.0]],
        vec![1.0; 2],
        vec![2.0, 2.0, 6.0, 6.0],
        false,
    )
    .unwrap();
    for u in [2.0, 3.0, 4.0, 6.0] {
        let j = c.evaluate(u, 2, None).unwrap();
        assert_eq!(
            j.position_mm,
            [250.0 * (u - 2.0), 50.0 * (u - 2.0), -12.5 * (u - 2.0)]
        );
        assert_eq!(j.first.unwrap(), [250.0, 50.0, -12.5]);
        assert_eq!(j.second.unwrap(), [0.0; 3]);
    }
}

#[test]
fn rational_arc_endpoint_jet() {
    let r = 1000.0;
    let s = 0.5_f64.sqrt();
    let c = Curve::new(
        2,
        vec![[r, 0.0, 0.0], [r, r, 0.0], [0.0, r, 0.0]],
        vec![1.0, s, 1.0],
        vec![0.0, 0.0, 0.0, 1.0, 1.0, 1.0],
        false,
    )
    .unwrap();
    let j = c.evaluate(0.0, 2, None).unwrap();
    assert_eq!(j.position_mm, [r, 0.0, 0.0]);
    for (actual, expected) in j.first.unwrap().iter().zip([0.0, 2.0 * s * r, 0.0]) {
        assert!((*actual - expected).abs() <= 1e-9 * r);
    }
    for (actual, expected) in j
        .second
        .unwrap()
        .iter()
        .zip([-2.0 * r, (4.0 * s - 2.0) * r, 0.0])
    {
        assert!((*actual - expected).abs() <= 1e-7 * r);
    }
}

#[test]
fn discontinuity_has_exact_sides() {
    let c = Curve::new(
        1,
        vec![
            [0.0; 3],
            [100.0, 0.0, 0.0],
            [500.0, 0.0, 0.0],
            [700.0, 0.0, 0.0],
        ],
        vec![1.0; 4],
        vec![0.0, 0.0, 0.5, 0.5, 1.0, 1.0],
        false,
    )
    .unwrap();
    assert_eq!(
        c.evaluate(0.5, 0, None).unwrap_err().status,
        Status::Invalid
    );
    assert_eq!(
        c.evaluate(0.5, 2, Some(Side::Left)).unwrap().position_mm,
        [100.0, 0.0, 0.0]
    );
    assert_eq!(
        c.evaluate(0.5, 2, Some(Side::Right)).unwrap().position_mm,
        [500.0, 0.0, 0.0]
    );
    assert_eq!(
        c.evaluate(0.0, 0, Some(Side::Left)).unwrap_err().status,
        Status::Invalid
    );
}

#[test]
fn invalid_geometry_is_observable() {
    let points = vec![[0.0; 3]; 2];
    assert_eq!(
        Curve::new(
            1,
            points.clone(),
            vec![1.0, 0.0],
            vec![0.0, 0.0, 1.0, 1.0],
            false
        )
        .unwrap_err()
        .status,
        Status::Invalid
    );
    assert_eq!(
        Curve::new(1, points, vec![1.0; 2], vec![0.0, 0.0, 1.0, 1.0], true)
            .unwrap_err()
            .status,
        Status::Unsupported
    );
}
