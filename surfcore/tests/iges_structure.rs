// SPDX-License-Identifier: Apache-2.0
//! Structured IGES import as Alias 2027 reads it (alias_check/STRUCTURED_IGES_2027.md): names
//! (406/15 before the DE label), levels and level names (406/3), colours, blanked entities and
//! groups (402, nested groups flattened).
use surfcore::iges_read::read_iges;

fn load(name: &str) -> surfcore::iges_read::IgesModel {
    let p = format!("{}/tests/{name}", env!("CARGO_MANIFEST_DIR"));
    read_iges(&std::fs::read_to_string(p).unwrap()).unwrap()
}

#[test]
fn names_levels_colours_hidden_groups() {
    let m = load("data_struct90.igs");
    assert!(m.warnings.is_empty(), "{:?}", m.warnings);
    let names: Vec<&str> = m.faces.iter().map(|f| f.label.as_str()).collect();
    assert_eq!(names, ["front_floor_long_name", "SRFB", "SRFC", "SRFD"]);
    assert_eq!(m.curves.len(), 1);
    assert_eq!(m.curves[0].label, "CRVE");
    let lv: Vec<i64> = m.faces.iter().map(|f| f.meta.level).collect();
    assert_eq!(lv, [10, 10, 20, 0]);
    assert_eq!(m.curves[0].meta.level, 20);
    assert_eq!(m.faces[0].color, Some([1.0, 0.5, 0.0]));
    assert_eq!(m.faces[2].color, Some([1.0, 0.0, 0.0]), "standard colour 2 = red");
    assert_eq!(m.faces[1].color, None);
    let hidden: Vec<bool> = m.faces.iter().map(|f| f.meta.hidden).collect();
    assert_eq!(hidden, [false, false, false, true]);
    assert_eq!(m.level_names, [(10, "body".to_string()), (20, "trims".to_string())]);
    assert_eq!(m.groups.len(), 1);
    assert_eq!(m.groups[0].0, "grp_AB");
    assert_eq!(m.groups[0].1, [m.faces[0].meta.de, m.faces[1].meta.de]);
}

#[test]
fn nested_groups_are_flattened_and_unnamed_levels_have_no_name() {
    let m = load("data_struct91.igs");
    assert!(m.warnings.is_empty(), "{:?}", m.warnings);
    assert_eq!(m.level_names, [(30, "plain".to_string())]);
    assert_eq!(m.groups.len(), 1, "GINNER is inside GOUTER: {:?}", m.groups);
    assert_eq!(m.groups[0].0, "GOUTER");
    let de = |n: &str| m.faces.iter().find(|f| f.label == n).unwrap().meta.de;
    let mut got = m.groups[0].1.clone();
    got.sort();
    let mut want = vec![de("PLAIN1"), de("INNER")];
    want.sort();
    assert_eq!(got, want);
    assert_eq!(m.faces.iter().find(|f| f.label == "COLGRN").unwrap().color, Some([0.0, 1.0, 0.0]));
    assert_eq!(m.faces.iter().find(|f| f.label == "NONAME").unwrap().meta.level, 40);
}
