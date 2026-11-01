// SPDX-License-Identifier: MIT
use nurbs_kernel::{Curve, Status};
#[test]
fn scaled_local_arithmetic_preserves_tiny_rational_endpoint() {
    let c = Curve::new(
        1,
        vec![[1e-300, 0.0, 0.0], [2e-300, 0.0, 0.0]],
        vec![1.0, 1e-100],
        vec![0.0, 0.0, 1.0, 1.0],
        false,
    )
    .unwrap();
    assert_eq!(
        c.evaluate(1.0, 0, None).unwrap().position_mm,
        [2e-300, 0.0, 0.0]
    );
}
#[test]
fn unrepresentable_world_position_budget_is_explicitly_unsupported() {
    let c = Curve::new(
        2,
        vec![
            [99999999999000.0, 0.0, 0.0],
            [1e14, 1500.0, 200.0],
            [100000000001000.0, 0.0, 0.0],
        ],
        vec![1.0, 0.7, 1.0],
        vec![0.0, 0.0, 0.0, 1.0, 1.0, 1.0],
        false,
    )
    .unwrap();
    assert_eq!(
        c.evaluate(0.37, 2, None).unwrap_err().status,
        Status::Unsupported
    );
}
