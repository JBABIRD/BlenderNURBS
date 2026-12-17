// SPDX-License-Identifier: Apache-2.0
//! The rarer STEP geometry (data_more.stp, data_units.stp, written by dev/make_step_more.py): every result against numbers
//! that follow from the file's own definition.
use surfcore::iges_read::{IgesModel, ImportedFace};
use surfcore::step_read::read_step;
use surfcore::vec3::Vec3;

fn model(n: &str) -> IgesModel {
    let p = format!("{}/tests/{n}", env!("CARGO_MANIFEST_DIR"));
    read_step(&std::fs::read_to_string(p).unwrap()).unwrap()
}

fn face<'a>(m: &'a IgesModel, n: &str) -> &'a ImportedFace {
    m.faces.iter().find(|f| f.label == n).unwrap_or_else(|| panic!("{n} missing"))
}

fn near(a: Vec3, b: (f64, f64, f64), tol: f64) -> bool {
    a.distance(Vec3::new(b.0, b.1, b.2)) <= tol
}

/// Area of a plane face (z constant) from its outer loop.
fn plane_area(f: &ImportedFace) -> f64 {
    let p: Vec<Vec3> = f.loops[0].iter().map(|&(u, v)| f.surface.point(u, v)).collect();
    (0..p.len()).map(|i| (p[i], p[(i + 1) % p.len()])).map(|(a, b)| a.x * b.y - a.y * b.x).sum::<f64>().abs() / 2.0
}

fn ends(m: &IgesModel, n: &str) -> Vec<(Vec3, Vec3)> {
    m.curves.iter().filter(|c| c.label == n).map(|c| { let (a, b) = c.curve.domain(); (c.curve.point(a), c.curve.point(b)) }).collect()
}

#[test]
fn nothing_is_left_out() {
    let m = model("data_more.stp");
    assert!(m.warnings.is_empty(), "{:?}", m.warnings);
    assert_eq!((m.faces.len(), m.curves.len(), m.points.len(), m.unit_mm), (9, 4, 1, 1.0));
    assert!(near(m.points[0].point, (220.0, 1.0, 2.0), 1e-12) && m.points[0].label == "PNT");
}

#[test]
fn cone_angle_in_degrees() {
    // 2 degrees, not 2 radians: the radius grows from 10 by 20 tan 2 deg
    let m = model("data_more.stp");
    let s = &face(&m, "CONE2").surface;
    let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
    let (mut lo, mut hi) = (f64::MAX, f64::MIN);
    for i in 0..=12 {
        for v in [v0, v1] {
            let p = s.point(u0 + (u1 - u0) * i as f64 / 12.0, v);
            let r = ((p.x - 300.0).powi(2) + p.y.powi(2)).sqrt();
            assert!((r - 10.0 - p.z * 2f64.to_radians().tan()).abs() < 1e-9);
            (lo, hi) = (lo.min(p.z), hi.max(p.z));
        }
    }
    assert!(lo <= 1e-6 && hi >= 20.0 - 1e-6);
}

#[test]
fn edges_of_every_kind() {
    // polyline, composite and trimmed curves, parabola and hyperbola as edges: the areas they bound
    let m = model("data_more.stp");
    let pi = std::f64::consts::PI;
    // 10 x 10, below a triangle 10 x 2, right a triangle 10 x 2, above a half circle of radius 5
    for (n, a) in [("EDGES", 120.0 + 12.5 * pi), ("PARAB", 64.0 / 3.0), ("HYPER", 6.0 * 2f64.sqrt() - 6.0 * 1f64.asinh())] {
        let got = plane_area(face(&m, n));
        // (the edges are drawn with points: 0.01 mm off the curve at most, on lengths up to 36 mm)
        assert!((got - a).abs() < 0.3, "{n}: area {got}, not {a}");
    }
}

#[test]
fn bezier_surface() {
    let m = model("data_more.stp");
    let s = &face(&m, "BEZ").surface;
    for i in 0..=10 {
        for j in 0..=10 {
            let p = s.point(i as f64 / 10.0, j as f64 / 10.0);
            assert!(near(p, (80.0 + i as f64, j as f64, 0.02 * p.y * (10.0 - p.y)), 1e-12));
        }
    }
}

#[test]
fn trimmed_surfaces() {
    let m = model("data_more.stp");
    let s = &face(&m, "RTSCYL").surface;
    let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
    let at = |d: f64, z: f64| (100.0 + 7.0 * d.to_radians().cos(), 7.0 * d.to_radians().sin(), z);
    assert!(near(s.point(u0, v0), at(30.0, 5.0), 1e-9) && near(s.point(u1, v0), at(120.0, 5.0), 1e-9));
    assert!(near(s.point(u0, v1), at(30.0, 15.0), 1e-9) && near(s.point((u0 + u1) / 2.0, v1), at(75.0, 15.0), 1e-9));
    let s = &face(&m, "RTSBSP").surface;
    let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
    assert!(near(s.point(u0, v0), (25.0, 200.0, 0.0), 1e-9) && near(s.point(u1, v1), (75.0, 250.0, 0.0), 1e-9));
    let d = face(&m, "DISC");
    assert!((plane_area(d) - 9.0 * std::f64::consts::PI).abs() < 0.06);
    assert!(d.loops[0].iter().all(|&(u, v)| near(d.surface.point(u, v), {
        let p = d.surface.point(u, v);
        let r = ((p.x - 120.0).powi(2) + p.y.powi(2)).sqrt();
        (120.0 + (p.x - 120.0) * 3.0 / r, p.y * 3.0 / r, 3.0)
    }, 1e-6)));
}

#[test]
fn free_curves() {
    let m = model("data_more.stp");
    // an ellipse from angle 0 to the point (140, 3); a circle against its sense from 90 to 0 degrees
    let e = ends(&m, "ELL");
    assert!(near(e[0].0, (146.0, 0.0, 0.0), 1e-9) && near(e[0].1, (140.0, 3.0, 0.0), 1e-9));
    let c = &m.curves.iter().find(|c| c.label == "ELL").unwrap().curve;
    let (a, b) = c.domain();
    for i in 0..=20 {
        let p = c.point(a + (b - a) * i as f64 / 20.0);
        assert!((((p.x - 140.0) / 6.0).powi(2) + (p.y / 3.0).powi(2) - 1.0).abs() < 1e-12 && p.x > 140.0 - 1e-9 && p.y > -1e-9);
    }
    let b = ends(&m, "BACK");
    assert!(near(b[0].0, (160.0, 4.0, 0.0), 1e-9) && near(b[0].1, (164.0, 0.0, 0.0), 1e-9));
    // a composite curve with a corner: one curve, degree 1, 2 spans, 3 CVs, as Alias 2027.1; its second part runs backwards in the file
    let c: Vec<_> = m.curves.iter().filter(|c| c.label == "COMP").collect();
    assert_eq!((c.len(), c[0].curve.degree, c[0].curve.points.len()), (1, 1, 3));
    for (p, q) in c[0].curve.points.iter().zip([(180.0, 0.0, 0.0), (190.0, 0.0, 0.0), (190.0, 10.0, 0.0)]) {
        assert!(near(*p, q, 1e-9));
    }
    assert!(!m.groups.iter().any(|g| g.0 == "COMP"));
    let q = &m.curves.iter().find(|c| c.label == "QUN").unwrap().curve;
    assert_eq!(q.knots, vec![0.0, 0.0, 0.0, 1.0, 2.0, 2.0, 2.0]);
}

#[test]
fn colours_layers_blanked() {
    let m = model("data_more.stp");
    let d = face(&m, "DISC");
    assert_eq!((d.color, d.meta.color_name.as_str()), (Some([1.0, 0.0, 0.0]), "Signal red"));
    assert_eq!(m.curves.iter().find(|c| c.label == "ELL").unwrap().meta.color, Some([1.0, 0.0, 0.0]));
    assert_eq!(m.level_names, vec![(1, "it's /* no comment */ here".to_string())]); // the description, as Alias
    let of = |n: &str| { let f = face(&m, n); (f.meta.level, f.meta.hidden) };
    assert_eq!((of("RTSCYL"), of("RTSBSP"), of("DISC")), ((1, false), (1, true), (0, false)));
}

#[test]
fn mapped_copy_scaled_and_mirrored() {
    // a 10 x 10 square, twice the size, y turned round, at x 500
    let m = model("data_more.stp");
    let f = face(&m, "SQ");
    assert!((plane_area(f) - 400.0).abs() < 1e-6);
    for &(u, v) in &f.loops[0] {
        let p = f.surface.point(u, v);
        assert!(p.x > 500.0 - 1e-9 && p.x < 520.0 + 1e-9 && p.y < 1e-9 && p.y > -20.0 - 1e-9);
    }
}

#[test]
fn inch_assembly_with_a_millimetre_part() {
    // the file names the millimetre first (the base of its inch); lengths come back in the file's main unit
    for _ in 0..8 {
        let m = model("data_units.stp");
        assert_eq!(m.unit_mm, 25.4);
        for (n, a, x) in [("IN", 25.4, 0.0), ("MM", 10.0, 50.8)] {
            let f = face(&m, n);
            let p: Vec<f64> = f.loops[0].iter().map(|&(u, v)| f.surface.point(u, v).x * 25.4).collect();
            let (lo, hi) = (p.iter().cloned().fold(f64::MAX, f64::min), p.iter().cloned().fold(f64::MIN, f64::max));
            assert!((lo - x).abs() < 1e-6 && (hi - x - a).abs() < 1e-6, "{n}: {lo}..{hi}");
        }
    }
}
