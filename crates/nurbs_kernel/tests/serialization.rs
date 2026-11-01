// SPDX-License-Identifier: MIT
use nurbs_kernel::{wire, Curve, Status};
#[test]
fn exact_bits_round_trip_and_corruption() {
    let curve = Curve::new(
        2,
        vec![
            [-0.0, 0.1, 5000.123456789],
            [1000.0000000000002, 40.0, 5e-324],
            [2000.0, 1000.0, 0.0],
        ],
        vec![1.0, 0.5_f64.sqrt(), 2.0],
        vec![0.0, 0.0, 0.0, 1.0, 1.0, 1.0],
        false,
    )
    .unwrap();
    let bytes = curve.to_bytes().unwrap();
    let copy = Curve::from_bytes(&bytes).unwrap();
    assert_eq!(bytes, copy.to_bytes().unwrap());
    assert_eq!(copy.points_mm()[0][0].to_bits(), (-0.0_f64).to_bits());
    assert_eq!(wire::crc32(b"123456789"), 0xcbf43926);
    for i in 0..bytes.len() {
        assert!(Curve::from_bytes(&bytes[..i]).is_err());
    }
    let mut damaged = bytes.clone();
    damaged[32] ^= 1;
    assert_eq!(
        Curve::from_bytes(&damaged).unwrap_err().status,
        Status::Invalid
    );
    let mut unknown = bytes[..bytes.len() - 4].to_vec();
    unknown[8] = 1;
    assert_eq!(
        Curve::from_bytes(&wire::seal(unknown)).unwrap_err().status,
        Status::Unsupported
    );
    let mut wrong_units = bytes[..bytes.len() - 4].to_vec();
    wrong_units[12] = b'm';
    wrong_units[13] = 0;
    assert_eq!(
        Curve::from_bytes(&wire::seal(wrong_units))
            .unwrap_err()
            .status,
        Status::Unsupported
    );
}
