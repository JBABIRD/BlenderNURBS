// SPDX-License-Identifier: Apache-2.0
//! Structured IGES import as Alias 2027 reads it (alias_check/STRUCTURED_IGES_2027.md): names
//! (406/15 before the DE label), levels and level names (406/3), colours, blanked entities and
//! groups (402, nested groups flattened).
use surfcore::iges_read::read_iges;
use surfcore::vec3::Vec3;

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

#[test]
fn subfigure_instances_are_placed_and_grouped_as_alias() {
    // data_subfig.igs: a free plane; definition PART (a 10 x 10 plane) placed at scale 2, translation
    // (100, 0, 0) by an instance labelled PART-1; definition ASSY holding PART through instance PIN (translation
    // (5, 0, 0), then a 124 matrix: 90 degrees about z, translation (0, 50, 0)); ASSY placed twice, at z = 30
    // (no label: the definition's name) and z = 60 (labelled ASSY: numbered).
    let m = load("data_subfig.igs");
    assert!(m.warnings.is_empty(), "{:?}", m.warnings);
    assert_eq!(m.faces.len(), 4, "the free face and three copies; the definition's own face is not drawn");
    let names: Vec<&str> = m.groups.iter().map(|g| g.0.as_str()).collect();
    assert_eq!(names, ["PART_1", "ASSY", "PIN", "ASSY#2", "PIN#2"]);
    assert_eq!(m.group_parents, [None, None, Some(1), None, Some(3)]);
    let corner = |de: usize| {
        let f = m.faces.iter().find(|f| f.meta.de == de).expect("member face");
        let p = f.surface.points[3];
        [p.x, p.y, p.z]
    };
    let close = |a: [f64; 3], b: [f64; 3]| a.iter().zip(b).all(|(x, y)| (x - y).abs() < 1e-9);
    assert!(close(corner(m.groups[0].1[0]), [120.0, 20.0, 0.0]));
    assert!(close(corner(m.groups[2].1[0]), [-10.0, 65.0, 30.0]));
    assert!(close(corner(m.groups[4].1[0]), [-10.0, 65.0, 60.0]));
    assert!(m.groups[1].1.is_empty() && m.groups[3].1.is_empty());
}

#[test]
fn bounded_surface_takes_the_widest_boundary_as_outer() {
    // data_bounded.igs: a 143 on a 10 x 10 plane; its first boundary (141) is a hole with model-space curves
    // only (projected), the second the outer boundary with parameter-space curves, its right edge used reversed.
    let m = load("data_bounded.igs");
    assert!(m.warnings.is_empty(), "{:?}", m.warnings);
    assert_eq!(m.faces.len(), 1);
    assert!(m.curves.is_empty(), "boundary curves are not free curves");
    let f = &m.faces[0];
    assert!(!f.natural);
    assert_eq!(f.loops.len(), 2);
    let outer = &f.loops[0];
    assert_eq!(outer[..4], [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]);
    let hole = &f.loops[1];
    assert!(hole.iter().all(|&(u, v)| (0.3 - 1e-6..=0.7 + 1e-6).contains(&u) && (0.3 - 1e-6..=0.7 + 1e-6).contains(&v)));
    assert!(hole.iter().any(|&(u, v)| (u - 0.7).abs() < 1e-6 && (v - 0.7).abs() < 1e-6));
}

#[test]
fn conic_arcs_are_exact_and_match_alias() {
    // data_conic.igs (IGES 104 parameters A, B, C, D, E, F, ZT, X1, Y1, X2, Y2): a half ellipse placed at z = 5,
    // a hyperbola, a parabola, a full ellipse, a circular arc (100), and a plane trimmed to an ellipse that has
    // only its model-space curve. Alias 2027.1 builds the same ellipses and the same one-piece hyperbola.
    let m = load("data_conic.igs");
    assert!(m.warnings.is_empty(), "{:?}", m.warnings);
    let names: Vec<&str> = m.curves.iter().map(|c| c.label.as_str()).collect();
    assert_eq!(names, ["ELLIPSE", "HYPERBOL", "PARABOLA", "ELLFULL", "ARC"]);
    let eqs: [fn(Vec3) -> f64; 5] = [
        |p| (p.x * p.x / 25.0 + p.y * p.y / 4.0 - 1.0).abs() + (p.z - 5.0).abs(),
        |p| (p.x * p.x / 4.0 - p.y * p.y / 9.0 - 1.0).abs() + p.z.abs(),
        |p| (p.y - 0.5 * p.x * p.x).abs() + p.z.abs(),
        |p| (p.x * p.x / 9.0 + p.y * p.y - 1.0).abs() + (p.z + 2.0).abs(),
        |p| (((p.x - 10.0).powi(2) + p.y * p.y).sqrt() - 3.0).abs() + (p.z - 1.0).abs(),
    ];
    for (c, eq) in m.curves.iter().zip(eqs) {
        let (a, b) = c.curve.domain();
        for k in 0..=100 {
            let p = c.curve.point(a + (b - a) * k as f64 / 100.0);
            assert!(eq(p) < 1e-12, "{} off at {k}: {p:?}", c.label);
        }
        assert_eq!(c.curve.degree, 2);
    }
    let cvs = |i: usize| m.curves[i].curve.points.len();
    assert_eq!([cvs(0), cvs(1), cvs(2), cvs(3), cvs(4)], [5, 3, 3, 9, 3]);
    let h = &m.curves[1].curve;
    assert!((h.weights.as_ref().unwrap()[1] - 1.888424).abs() < 1e-6, "Alias' hyperbola weight");
    assert!((h.points[1].x - 1.0924).abs() < 1e-4 && (h.points[1].y - 0.4013).abs() < 1e-4);
    assert_eq!(m.faces.len(), 1);
    let lp = &m.faces[0].loops[0];
    assert!(lp.iter().all(|&(u, v)| (((u - 0.5) / 0.4).powi(2) + ((v - 0.5) / 0.2).powi(2) - 1.0).abs() < 1e-9));
}
