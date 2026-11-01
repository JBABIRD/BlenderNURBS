// SPDX-License-Identifier: MIT
use nurbs_domain::Document;
use nurbs_kernel::Curve;
fn line(length: f64) -> Curve {
    Curve::new(
        1,
        vec![[0.0; 3], [length, 0.0, 0.0]],
        vec![1.0; 2],
        vec![0.0, 0.0, 1.0, 1.0],
        false,
    )
    .unwrap()
}
#[test]
fn atomic_commit_rollback_and_stale_rejection() {
    let empty = Document::new("doc_1".into()).unwrap();
    let original = empty.to_bytes().unwrap();
    let mut tx = empty.begin();
    tx.put("curve_1".into(), line(5000.0)).unwrap();
    let doc = tx.commit(&empty).unwrap();
    assert_eq!(empty.to_bytes().unwrap(), original);
    assert_eq!(doc.revision(), 1);
    assert_eq!(doc.get("curve_1").unwrap().revision(), 0);
    let mut aborted = doc.begin();
    aborted.put("curve_1".into(), line(9999.0)).unwrap();
    assert_eq!(
        aborted.rollback().unwrap().to_bytes().unwrap(),
        doc.to_bytes().unwrap()
    );
    assert!(aborted.commit(&doc).is_err());
    let mut next = doc.begin();
    next.put("curve_1".into(), line(6000.0)).unwrap();
    let mut stale = doc.begin();
    stale.put("curve_1".into(), line(7000.0)).unwrap();
    let changed = next.commit(&doc).unwrap();
    assert_eq!(changed.get("curve_1").unwrap().revision(), 1);
    assert!(stale.commit(&changed).is_err());
    assert_eq!(
        changed.get("curve_1").unwrap().curve().points_mm()[1][0],
        6000.0
    );
    let bytes = changed.to_bytes().unwrap();
    assert_eq!(
        Document::from_bytes(&bytes).unwrap().to_bytes().unwrap(),
        bytes
    );
}
#[test]
fn late_invalid_update_cannot_partially_commit() {
    let doc = Document::new("doc".into()).unwrap();
    let mut tx = doc.begin();
    tx.put("valid".into(), line(5000.0)).unwrap();
    assert!(tx.put("invalid id".into(), line(3000.0)).is_err());
    assert!(tx.commit(&doc).is_err());
    assert_eq!(doc.entities().count(), 0);
    assert_eq!(tx.rollback().unwrap().entities().count(), 0);
}
