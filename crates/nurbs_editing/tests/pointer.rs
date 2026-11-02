// SPDX-License-Identifier: MIT
use nurbs_domain::Document;
use nurbs_editing::{
    pointer::{Constraint as C, PointerView},
    CvRef, EditBase, Error,
};
use nurbs_kernel::Curve;
const ID: [[f64; 4]; 4] = [
    [1.0, 0.0, 0.0, 0.0],
    [0.0, 1.0, 0.0, 0.0],
    [0.0, 0.0, 1.0, 0.0],
    [0.0, 0.0, 0.0, 1.0],
];
fn close(a: f64, b: f64) {
    assert!((a - b).abs() < 1e-9, "{a} != {b}");
}
fn base() -> (Document, EditBase) {
    let d = Document::new("pointer".into()).unwrap();
    let mut tx = d.begin();
    tx.put(
        "a".into(),
        Curve::new(
            1,
            vec![[0.0, -0.0, 0.0], [100.0, 50.0, 0.0]],
            vec![1.0, 1.0],
            vec![0.0, 0.0, 1.0, 1.0],
            false,
        )
        .unwrap(),
    )
    .unwrap();
    let d = tx.commit(&d).unwrap();
    let r = CvRef {
        entity_id: "a".into(),
        index: 0,
    };
    let b = EditBase::new(&d, vec![r.clone()], r).unwrap();
    (d, b)
}
#[test]
fn orthographic_axis_plane_and_scale() {
    let view = PointerView::new(ID, [200.0, 200.0], 1000.0).unwrap();
    for (c, expected) in [
        (C::X, [500.0, 0.0, 0.0]),
        (C::Y, [0.0, 250.0, 0.0]),
        (C::XY, [500.0, 250.0, 0.0]),
        (C::View, [500.0, 250.0, 0.0]),
    ] {
        let actual = view
            .delta([0.0; 3], [100.0, 100.0], [150.0, 125.0], c)
            .unwrap();
        for i in 0..3 {
            close(actual[i], expected[i]);
        }
    }
    let v = PointerView::new(ID, [400.0, 400.0], 1.0).unwrap();
    assert_eq!(
        v.delta([0.0; 3], [200.0, 200.0], [300.0, 250.0], C::XY)
            .unwrap(),
        [0.5, 0.25, 0.0]
    );
}
#[test]
fn parallel_axis_planes_and_clipped_pivot_fail() {
    let v = PointerView::new(ID, [200.0; 2], 1000.0).unwrap();
    for c in [C::Z, C::XZ, C::YZ] {
        assert!(matches!(
            v.delta([0.0; 3], [100.0; 2], [120.0; 2], c),
            Err(Error::Singular(_))
        ));
    }
    assert!(matches!(
        v.delta([2000.0, 0.0, 0.0], [100.0; 2], [120.0; 2], C::X),
        Err(Error::Singular(_))
    ));
}
#[test]
fn perspective_known_plane_and_axis_motion() {
    let p = [
        [1.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
        [0.0, 0.0, -11.0 / 9.0, -20.0 / 9.0],
        [0.0, 0.0, -1.0, 0.0],
    ];
    let view = PointerView::new(p, [200.0; 2], 1000.0).unwrap();
    let d = view
        .delta([0.0, 0.0, -5000.0], [100.0; 2], [110.0, 120.0], C::View)
        .unwrap();
    close(d[0], 500.0);
    close(d[1], 1000.0);
    close(d[2], 0.0);
    let d = view
        .delta([0.0, 0.0, -5000.0], [100.0; 2], [110.0, 100.0], C::X)
        .unwrap();
    close(d[0], 500.0);
    assert!(view
        .delta([0.0, 0.0, 5000.0], [100.0; 2], [110.0; 2], C::View)
        .is_err());
}
#[test]
fn rotated_view_z_and_plane_constraints() {
    let p = [
        [1.0, 0.0, 0.0, 0.0],
        [0.0, 0.0, 1.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ];
    let v = PointerView::new(p, [200.0; 2], 1000.0).unwrap();
    assert_eq!(
        v.delta([0.0; 3], [100.0; 2], [125.0, 150.0], C::XZ)
            .unwrap(),
        [250.0, 0.0, 500.0]
    );
    assert_eq!(
        v.delta([0.0; 3], [100.0; 2], [125.0, 150.0], C::Z).unwrap(),
        [0.0, 0.0, 500.0]
    );
}
#[test]
fn one_thousand_events_equal_one_final_event_and_untouched_bits() {
    let (d, b) = base();
    let view = PointerView::new(ID, [200.0; 2], 1000.0).unwrap();
    for i in 0..1000 {
        let _ = b
            .pointer(&view, [100.0; 2], [100.0 + i as f64 / 100.0, 100.0], C::X)
            .unwrap();
    }
    let (draft, delta) = b.pointer(&view, [100.0; 2], [150.0, 100.0], C::X).unwrap();
    let result = draft.prepare(&d).unwrap();
    let expected = b
        .translate([500.0, 0.0, 0.0], [true, false, false])
        .unwrap()
        .prepare(&d)
        .unwrap();
    assert_eq!(delta, [500.0, 0.0, 0.0]);
    assert_eq!(result.to_bytes().unwrap(), expected.to_bytes().unwrap());
    assert_eq!(
        result.get("a").unwrap().curve().points_mm()[0][1].to_bits(),
        (-0.0f64).to_bits()
    );
    assert_eq!(
        result.get("a").unwrap().curve().points_mm()[1],
        d.get("a").unwrap().curve().points_mm()[1]
    );
}
#[test]
fn singular_nonfinite_and_resource_boundary_inputs() {
    assert!(matches!(
        PointerView::new([[0.0; 4]; 4], [200.0; 2], 1.0),
        Err(Error::Singular(_))
    ));
    for scale in [0.0, -1.0, f64::NAN, f64::INFINITY] {
        assert!(matches!(
            PointerView::new(ID, [200.0; 2], scale),
            Err(Error::Invalid(_))
        ));
    }
    let mut bad = ID;
    bad[0][0] = f64::NAN;
    assert!(PointerView::new(bad, [200.0; 2], 1.0).is_err());
    let v = PointerView::new(ID, [200.0; 2], 1.0).unwrap();
    assert!(matches!(
        v.delta([0.0; 3], [f64::NAN, 0.0], [1.0; 2], C::X),
        Err(Error::Invalid(_))
    ));
    assert!(C::parse("FAKE").is_err());
}
