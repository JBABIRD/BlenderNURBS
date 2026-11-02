// SPDX-License-Identifier: MIT
use nurbs_domain::Document;
use nurbs_editing::{parse_mm, CvRef, EditBase, Error};
use nurbs_kernel::Curve;
fn r(id: &str, index: usize) -> CvRef {
    CvRef {
        entity_id: id.into(),
        index,
    }
}
fn curve(points: Vec<[f64; 3]>) -> Curve {
    Curve::new(1, points, vec![1.0, 2.0], vec![0.0, 0.0, 1.0, 1.0], false).unwrap()
}
fn doc() -> Document {
    let d = Document::new_with_source("test".into(), "in".into(), 25.4).unwrap();
    let mut t = d.begin();
    t.put(
        "a".into(),
        curve(vec![[6000.0, -0.0, 3.0], [6001.0, 4.0, 5.0]]),
    )
    .unwrap();
    t.put("b".into(), curve(vec![[0.0, 0.0, 0.0], [1.0, 2.0, 3.0]]))
        .unwrap();
    t.commit(&d).unwrap()
}
#[test]
fn decimal_grammar_and_roundtrip() {
    for (text, value) in [
        ("6000.001", 6000.001),
        (" +.5e+2 ", 50.0),
        ("1.", 1.0),
        ("5e-324", f64::from_bits(1)),
        ("0e-999", 0.0),
    ] {
        assert_eq!(parse_mm(text).unwrap().to_bits(), value.to_bits());
    }
    assert_eq!(parse_mm("-0").unwrap().to_bits(), (-0.0f64).to_bits());
    for text in [
        "", ".", "+", "1e", "1e+", "1,2", "1 mm", "1+2", "NaN", "inf", "0x1", "\u{ff11}", "\u{a0}1",
    ] {
        assert!(matches!(parse_mm(text), Err(Error::Invalid(_))), "{text}");
    }
    for text in ["1e999", "1e-999", "-1e-999"] {
        assert!(matches!(parse_mm(text), Err(Error::Range(_))));
    }
    assert!(matches!(
        parse_mm(&"0".repeat(129)),
        Err(Error::Resource(_))
    ));
}
#[test]
fn selection_boundary() {
    let d = doc();
    for (refs, primary) in [
        (vec![], r("a", 0)),
        (vec![r("a", 0), r("a", 0)], r("a", 0)),
        (vec![r("a", 2)], r("a", 2)),
        (vec![r("missing", 0)], r("missing", 0)),
        (vec![r("a", 0)], r("b", 0)),
    ] {
        assert!(matches!(
            EditBase::new(&d, refs, primary),
            Err(Error::Invalid(_))
        ));
    }
    assert!(matches!(
        EditBase::new(&d, vec![r("a", 0); 2001], r("a", 0)),
        Err(Error::Resource(_))
    ));
}
#[test]
fn private_atomic_translation_preserves_bits() {
    let d = doc();
    let bytes = d.to_bytes().unwrap();
    let b = EditBase::new(&d, vec![r("a", 0), r("b", 1)], r("a", 0)).unwrap();
    let draft = b.translate([0.25, 0.0, -0.0], [true, false, true]).unwrap();
    assert_eq!(d.to_bytes().unwrap(), bytes);
    let next = draft.prepare(&d).unwrap();
    assert_eq!(next.get("a").unwrap().curve().points_mm()[0][0], 6000.25);
    assert_eq!(next.get("b").unwrap().curve().points_mm()[1][0], 1.25);
    for id in ["a", "b"] {
        let old = d.get(id).unwrap();
        let new = next.get(id).unwrap();
        assert_eq!(new.revision(), old.revision() + 1);
        assert_eq!(old.curve().weights(), new.curve().weights());
        assert_eq!(old.curve().knots(), new.curve().knots());
        for (op, np) in old.curve().points_mm().iter().zip(new.curve().points_mm()) {
            for a in 1..3 {
                assert_eq!(op[a].to_bits(), np[a].to_bits());
            }
        }
    }
    assert_eq!(
        next.get("a").unwrap().curve().points_mm()[1],
        d.get("a").unwrap().curve().points_mm()[1]
    );
    assert_eq!(next.revision(), d.revision() + 1);
    assert_eq!(next.source_unit(), "in");
    assert_eq!(next.source_to_mm(), 25.4);
    assert_eq!(
        Document::from_bytes(&next.to_bytes().unwrap())
            .unwrap()
            .to_bytes()
            .unwrap(),
        next.to_bytes().unwrap()
    );
}
#[test]
fn previews_do_not_accumulate() {
    let d = doc();
    let b = EditBase::new(&d, vec![r("a", 0)], r("a", 0)).unwrap();
    let _first = b.translate([1.0, 0.0, 0.0], [true, false, false]).unwrap();
    let next = b
        .translate([2.0, 0.0, 0.0], [true, false, false])
        .unwrap()
        .prepare(&d)
        .unwrap();
    assert_eq!(next.get("a").unwrap().curve().points_mm()[0][0], 6002.0);
    assert_eq!(
        next.get("b").unwrap().revision(),
        d.get("b").unwrap().revision()
    );
    assert_eq!(
        next.get("b").unwrap().curve().to_bytes().unwrap(),
        d.get("b").unwrap().curve().to_bytes().unwrap()
    );
}
#[test]
fn noop_preserves_signed_zero_and_revisions() {
    let d = doc();
    let b = EditBase::new(&d, vec![r("a", 0)], r("a", 0)).unwrap();
    for draft in [
        b.translate([-0.0, 0.0, 0.0], [true; 3]).unwrap(),
        b.text([None, Some(" ".into()), None], [true; 3], false)
            .unwrap(),
        b.text([Some("6000".into()), None, None], [true; 3], true)
            .unwrap(),
    ] {
        assert!(draft.is_no_change());
        assert_eq!(
            draft.prepare(&d).unwrap().to_bytes().unwrap(),
            d.to_bytes().unwrap()
        );
    }
}
#[test]
fn primary_target_avoids_cancellation() {
    let d = Document::new("large".into()).unwrap();
    let mut t = d.begin();
    t.put("a".into(), curve(vec![[1e16, 0.0, 0.0], [2e16, 0.0, 0.0]]))
        .unwrap();
    let d = t.commit(&d).unwrap();
    let b = EditBase::new(&d, vec![r("a", 0), r("a", 1)], r("a", 0)).unwrap();
    let next = b
        .text([Some("1".into()), None, None], [true, false, false], true)
        .unwrap()
        .prepare(&d)
        .unwrap();
    assert_eq!(next.get("a").unwrap().curve().points_mm()[0][0], 1.0);
    assert_eq!(next.get("a").unwrap().curve().points_mm()[1][0], 1e16);
}
#[test]
fn invalid_range_mask_resolution() {
    let d = doc();
    let b = EditBase::new(&d, vec![r("a", 0)], r("a", 0)).unwrap();
    assert!(matches!(
        b.translate([f64::NAN, 0.0, 0.0], [true; 3]),
        Err(Error::Range(_))
    ));
    assert!(matches!(
        b.translate([1.0, 0.0, 0.0], [false; 3]),
        Err(Error::Invalid(_))
    ));
    assert!(matches!(
        b.translate([1e-20, 0.0, 0.0], [true; 3]),
        Err(Error::Resolution(_))
    ));
    assert!(matches!(
        b.text([Some("0".into()), None, None], [false; 3], false),
        Err(Error::Invalid(_))
    ));
    assert_eq!(d.to_bytes().unwrap(), b.base_bytes());
}
#[test]
fn exact_base_rejects_same_revision_branch_even_noop() {
    let d = doc();
    let b = EditBase::new(&d, vec![r("a", 0)], r("a", 0)).unwrap();
    let mut tx = d.begin();
    tx.put("b".into(), curve(vec![[9.0, 0.0, 0.0], [10.0, 0.0, 0.0]]))
        .unwrap();
    let fork = tx.commit(&d).unwrap();
    let mut tx = d.begin();
    tx.put("a".into(), curve(vec![[7.0, 0.0, 0.0], [8.0, 0.0, 0.0]]))
        .unwrap();
    let other = tx.commit(&d).unwrap();
    assert_eq!(fork.revision(), other.revision());
    let b2 = EditBase::new(&fork, vec![r("a", 0)], r("a", 0)).unwrap();
    assert!(matches!(
        b2.translate([1.0, 0.0, 0.0], [true; 3])
            .unwrap()
            .prepare(&other),
        Err(Error::Stale)
    ));
    assert!(matches!(
        b.translate([0.0; 3], [true; 3]).unwrap().prepare(&fork),
        Err(Error::Stale)
    ));
}

#[test]
fn document_cap_includes_unselected_entities() {
    let d = Document::new("cap".into()).unwrap();
    let mut tx = d.begin();
    for i in 0..5001 {
        tx.put(format!("e{i}"), curve(vec![[0.0; 3], [1.0; 3]]))
            .unwrap();
    }
    let d = tx.commit(&d).unwrap();
    assert!(matches!(
        EditBase::new(&d, vec![r("e0", 0)], r("e0", 0)),
        Err(Error::Resource(_))
    ));
}
#[test]
fn coordinate_and_target_delta_overflow_are_explicit() {
    let d = Document::new("overflow".into()).unwrap();
    let mut tx = d.begin();
    tx.put(
        "a".into(),
        curve(vec![[1e308, 0.0, 0.0], [1e308, 1.0, 0.0]]),
    )
    .unwrap();
    let d = tx.commit(&d).unwrap();
    let b = EditBase::new(&d, vec![r("a", 0)], r("a", 0)).unwrap();
    assert!(matches!(
        b.translate([1e308, 0.0, 0.0], [true; 3]),
        Err(Error::Range(_))
    ));
    assert!(matches!(
        b.text([Some("-1e308".into()), None, None], [true; 3], true),
        Err(Error::Range(_))
    ));
}
