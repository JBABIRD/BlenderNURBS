// SPDX-License-Identifier: Apache-2.0
//! IGES import of a test engineering part (tools/make_tray_iges.py): trimmed surfaces with
//! holes, rational fillets, trimmed planar caps.
use surfcore::iges_read::read_iges;

#[test]
fn reads_the_tray() {
    let text = std::fs::read_to_string(concat!(env!("CARGO_MANIFEST_DIR"), "/tests/data_tray.igs")).unwrap();
    let m = read_iges(&text).unwrap();
    assert!(m.warnings.is_empty(), "{:?}", m.warnings);
    let names: Vec<&str> = m.faces.iter().map(|f| f.label.as_str()).collect();
    assert_eq!(m.faces.len(), 14, "{names:?}");
    let floor = m.faces.iter().find(|f| f.label == "B_floor").unwrap();
    assert_eq!(floor.loops.len(), 2, "outer + hole");
    assert!(!floor.natural);
    let fil = m.faces.iter().find(|f| f.label == "B_filR").unwrap();
    assert!(fil.surface.weights.is_some(), "rational fillet");
    // fillet runs from the floor edge (50,y,0) to the wall edge (60,y,10)
    let p = fil.surface.point(0.0, 0.5);
    assert!((p.x - 50.0).abs() < 1e-9 && p.z.abs() < 1e-9, "{p:?}");
    let q = fil.surface.point(1.0, 0.5);
    assert!((q.x - 60.0).abs() < 1e-9 && (q.z - 10.0).abs() < 1e-9, "{q:?}");
    let mid = fil.surface.point(0.5, 0.5);
    let r = ((mid.x - 50.0).powi(2) + (mid.z - 10.0).powi(2)).sqrt();
    assert!((r - 10.0).abs() < 1e-9, "exact circle: {r}");
    let cap = m.faces.iter().find(|f| f.label == "cap0").unwrap();
    assert_eq!(cap.loops.len(), 1);
    assert!(cap.loops[0].len() > 50);
    assert_eq!(m.unit_mm, 1.0);
}

#[test]
fn pick_chain_finds_the_b_side() {
    use surfcore::adjacency::{chain, face_contacts, FaceBoundary};
    let text = std::fs::read_to_string(concat!(env!("CARGO_MANIFEST_DIR"), "/tests/data_tray.igs")).unwrap();
    let m = read_iges(&text).unwrap();
    let fb: Vec<FaceBoundary> = m.faces.iter().map(|f| FaceBoundary { surface: &f.surface, loops: &f.loops }).collect();
    let contacts = face_contacts(&fb, 0.1);
    let name = |i: usize| m.faces[i].label.clone();
    for c in &contacts {
        println!("{:8} {:8} gap {:.2e} angle {:7.3} shared {:.1}", name(c.a), name(c.b), c.max_gap, c.max_angle_deg, c.shared_length);
    }
    let idx = |n: &str| m.faces.iter().position(|f| f.label == n).unwrap();
    let mut b: Vec<String> = chain(&contacts, idx("B_floor"), 0.01, Some(1.0)).into_iter().map(name).collect();
    b.sort();
    assert_eq!(b, vec!["B_filL", "B_filR", "B_floor", "B_wallL", "B_wallR"]);
    let mut a: Vec<String> = chain(&contacts, idx("A_wallL"), 0.01, Some(1.0)).into_iter().map(name).collect();
    a.sort();
    assert_eq!(a, vec!["A_filL", "A_filR", "A_floor", "A_wallL", "A_wallR"]);
    // G0 only: everything that touches is one shell
    assert_eq!(chain(&contacts, idx("B_floor"), 0.01, None).len(), 14);
}

#[test]
fn iges_units_flag_and_name() {
    use surfcore::iges_read::iges_unit_mm;
    assert_eq!(iges_unit_mm(2, "\u{0}MM"), 1.0);
    assert_eq!(iges_unit_mm(1, "\u{0}IN"), 25.4);
    assert_eq!(iges_unit_mm(6, "\u{0}M"), 1000.0);
    assert_eq!(iges_unit_mm(10, ""), 10.0);
    assert!((iges_unit_mm(11, "") - 0.0000254).abs() < 1e-15);
    // flag 3: the unit comes from the name
    assert_eq!(iges_unit_mm(3, "\u{0}INCH"), 25.4);
    assert_eq!(iges_unit_mm(3, "\u{0}cm"), 10.0);
    assert_eq!(iges_unit_mm(3, "\u{0}???"), 1.0);
}

// ---- malformed input must give Err (or at least no panic / abort / huge allocation) ----

fn iges_line(body: &str, sec: char, n: usize) -> String {
    format!("{:<72}{}{:>7}\n", body, sec, n)
}

/// One 128 or 126 entity with the given parameter text (no transform).
fn iges_with(etype: i64, params: &str) -> String {
    let mut t = String::new();
    t.push_str(&iges_line("S", 'S', 1));
    t.push_str(&iges_line("1H,,1H;,4Hx.ig,4Hx.ig,1H,1H,1H,1H,1H,1H,1H,1H,1H,1H,2,2HMM,1,0.1;", 'G', 1));
    let d1 = format!("{:>8}{:>8}{:>8}{:>8}{:>8}{:>8}{:>8}{:>8}", etype, 1, 0, 0, 0, 0, 0, "00000000");
    let d2 = format!("{:>8}{:>8}{:>8}{:>8}{:>8}{:>8}{:>8}{:>8}", etype, 0, 0, 1, 0, "", "", "");
    t.push_str(&iges_line(&d1, 'D', 1));
    t.push_str(&iges_line(&d2, 'D', 2));
    let mut body = params.to_string();
    body.push(';');
    for (k, chunk) in body.as_bytes().chunks(64).enumerate() {
        let c = std::str::from_utf8(chunk).unwrap();
        t.push_str(&format!("{:<64}{:>8}P{:>7}\n", c, 1, k + 1));
    }
    t
}

#[test]
fn rejects_huge_and_negative_counts() {
    for params in ["128,1000000000000,1000000000000,3,3,0,0,0,0,0", "128,-5,-5,-1,-1,0,0,0,0,0", "128,9223372036854775807,1,3,3,0,0,0,0,0", "126,9223372036854775807,3,0,0,0,0"] {
        let t = iges_with(if params.starts_with("128") { 128 } else { 126 }, params);
        // must return (the entity is skipped with a warning or the file is rejected), never panic
        let r = read_iges(&t);
        if let Ok(m) = r {
            assert!(m.faces.is_empty() && m.curves.is_empty(), "{params}");
        }
    }
}

#[test]
fn short_parameter_list_is_no_panic() {
    for t in [iges_with(128, "128,3,3,3,3"), iges_with(126, "126,3"), iges_with(144, "144"), iges_with(100, "100,1"), iges_with(102, "102,9999")] {
        let _ = read_iges(&t);
    }
}

#[test]
fn multibyte_char_at_column_72_is_no_panic() {
    let mut t = String::new();
    t.push_str(&format!("{}\u{FFFD}{:>7}\n", "A".repeat(70), 1));
    t.push_str(&format!("{}\u{FFFD}D{:>7}\n", "B".repeat(68), 1));
    t.push_str(&format!("{}\u{FFFD}P{:>7}\n", "C".repeat(63), 1));
    t.push_str(&format!("{}\u{00e4}\u{00e4}G{:>7}\n", "D".repeat(70), 1));
    assert!(read_iges(&t).is_err());
}

#[test]
fn huge_hollerith_count_is_no_panic() {
    let t = iges_with(110, "110,99999999999999999999H");
    let _ = read_iges(&t);
    let t = iges_with(110, "110,18446744073709551615H");
    let _ = read_iges(&t);
}

/// B-rep shells written by Surfcore's exporter (dev/make_brep_testfile.py): a cube with two faces whose
/// surfaces face inwards (orientation flag 0 in the shell) and a can (cylinder with its seam, round caps).
#[test]
fn reads_brep_shells() {
    use surfcore::vec3::Vec3;
    let text = std::fs::read_to_string(concat!(env!("CARGO_MANIFEST_DIR"), "/tests/data_brep.igs")).unwrap();
    let m = read_iges(&text).unwrap();
    assert!(m.warnings.is_empty(), "{:?}", m.warnings);
    assert_eq!(m.faces.len(), 9);
    assert!(m.curves.is_empty(), "edge curves are not free curves: {}", m.curves.len());
    let shells: Vec<(&str, usize)> = m.shells.iter().map(|(n, f)| (n.as_str(), f.len())).collect();
    assert_eq!(shells, vec![("cube", 6), ("can", 3)]);
    let face = |name: &str| m.faces.iter().find(|f| f.label == name).unwrap_or_else(|| panic!("{name}"));
    let outward = |name: &str, centre: Vec3| {
        let f = face(name);
        let (u0, u1) = f.surface.domain_u();
        let (v0, v1) = f.surface.domain_v();
        let d = f.surface.derivatives((u0 + u1) / 2.0, (v0 + v1) / 2.0, 1);
        d[1][0].cross(d[0][1]).dot(d[0][0] - centre)
    };
    for k in 0..6 {
        let name = format!("cube_{k}");
        assert!(outward(&name, Vec3::new(5.0, 5.0, 5.0)) > 0.0, "{name} faces inwards");
        let f = face(&name);
        assert_eq!(f.loops.len(), 1);
        let lp = &f.loops[0];
        let area: f64 = (0..lp.len()).map(|i| {
            let (a, b) = (lp[i], lp[(i + 1) % lp.len()]);
            a.0 * b.1 - b.0 * a.1
        }).sum::<f64>() / 2.0;
        assert!((area.abs() - 1.0).abs() < 1e-9, "{name}: loop area {area}");
    }
    for name in ["can_side", "can_bottom", "can_top"] {
        assert!(outward(name, Vec3::new(30.0, 0.0, 10.0)) > 0.0, "{name} faces inwards");
    }
    for name in ["can_bottom", "can_top"] {
        let f = face(name);
        assert!(!f.natural && f.loops.len() == 1 && f.loops[0].len() >= 48, "{name}: {}", f.loops[0].len());
    }
}
