// SPDX-License-Identifier: Apache-2.0
//! The rarer IGES entities (data_more.igs, written by dev/make_iges_more.py): every result against numbers that follow
//! from the file's own definition.
use surfcore::curve::NurbsCurve;
use surfcore::iges_read::{read_iges, IgesModel, ImportedFace};
use surfcore::surface::NurbsSurface;
use surfcore::vec3::Vec3;

fn model() -> IgesModel {
    let p = format!("{}/tests/data_more.igs", env!("CARGO_MANIFEST_DIR"));
    read_iges(&std::fs::read_to_string(p).unwrap()).unwrap()
}

fn face<'a>(m: &'a IgesModel, n: &str) -> &'a ImportedFace {
    m.faces.iter().find(|f| f.label == n).unwrap_or_else(|| panic!("{n} missing"))
}

fn curve<'a>(m: &'a IgesModel, n: &str) -> &'a NurbsCurve {
    &m.curves.iter().find(|c| c.label == n).unwrap_or_else(|| panic!("{n} missing")).curve
}

/// Points all over a surface with their parameters.
fn grid(s: &NurbsSurface) -> Vec<(f64, f64, Vec3)> {
    let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
    let mut out = Vec::new();
    for i in 0..=20 {
        for j in 0..=20 {
            let (u, v) = (u0 + (u1 - u0) * i as f64 / 20.0, v0 + (v1 - v0) * j as f64 / 20.0);
            out.push((u, v, s.point(u, v)));
        }
    }
    out
}

fn near(a: Vec3, b: (f64, f64, f64), tol: f64) -> bool {
    a.distance(Vec3::new(b.0, b.1, b.2)) <= tol
}

#[test]
fn nothing_is_left_out() {
    let m = model();
    assert!(m.warnings.is_empty(), "{:?}", m.warnings);
    assert_eq!((m.faces.len(), m.curves.len(), m.points.len()), (9, 11, 1));
}

#[test]
fn parametric_spline_surface_114() {
    let m = model();
    let f = |u: f64, v: f64, y0: f64| Vec3::new(10.0 * u, 10.0 * v + y0, 0.01 * u.powi(3) + 0.02 * u * v + 0.1 * v * v);
    let s = &face(&m, "SPL114").surface;
    assert_eq!((s.domain_u(), s.domain_v()), ((0.0, 5.0), (0.0, 4.0)));
    assert!(grid(s).iter().all(|&(u, v, p)| p.distance(f(u, v, 0.0)) < 1e-12));
    // trimmed in the file's own parameters
    let t = face(&m, "TRM114");
    assert!(grid(&t.surface).iter().all(|&(u, v, p)| p.distance(f(u, v, 100.0)) < 1e-12));
    assert_eq!(t.loops.len(), 1);
    assert_eq!(t.loops[0][..4], [(1.0, 1.0), (4.0, 1.0), (4.0, 3.0), (1.0, 3.0)]);
}

#[test]
fn offset_surfaces_140() {
    // on the side of the indicator for a positive distance, on the other for a negative one
    let m = model();
    for (n, x, r) in [("OFFCYL", 200.0, 25.0), ("OFFIN", 300.0, 15.0), ("OFFNEG", 400.0, 15.0)] {
        let s = &face(&m, n).surface;
        for (_, _, p) in grid(s) {
            let d = ((p.x - x).powi(2) + p.y.powi(2)).sqrt() - r;
            assert!(d.abs() < 0.01, "{n}: {d} off radius {r}");
            assert!(p.z > -1e-9 && p.z < 30.0 + 1e-9 && p.x > x);
        }
    }
}

#[test]
fn offset_curves_130() {
    let m = model();
    let c = curve(&m, "OFCLIN");
    assert!(near(c.point(0.0), (0.0, 203.0, 0.0), 1e-9) && near(c.point(1.0), (100.0, 203.0, 0.0), 1e-9) && near(c.point(0.5), (50.0, 203.0, 0.0), 1e-6));
    let c = curve(&m, "OFCTAP");
    for k in 0..=10 {
        let t = k as f64 / 10.0;
        assert!(near(c.point(t), (100.0 * t, 200.0 + 10.0 * t, 0.0), 1e-5), "{:?}", c.point(t));
    }
    let c = curve(&m, "OFCARC");
    let (a, b) = c.domain();
    assert!(c.points.len() <= 24, "{} CVs", c.points.len());
    for k in 0..=100 {
        let p = c.point(a + (b - a) * k as f64 / 100.0);
        assert!((p.distance(Vec3::new(200.0, 200.0, 0.0)) - 16.0).abs() < 0.01 && p.y > 200.0 - 1e-6, "{p:?}");
    }
    assert!(near(c.point(a), (216.0, 200.0, 0.0), 1e-5) && near(c.point(b), (184.0, 200.0, 0.0), 1e-5));
}

#[test]
fn copious_data_106_and_points_116() {
    let m = model();
    let pts = |n: &str| curve(&m, n).points.iter().map(|p| (p.x, p.y, p.z)).collect::<Vec<_>>();
    assert_eq!(pts("POLY12"), [(0.0, 300.0, 0.0), (10.0, 300.0, 5.0), (10.0, 310.0, 5.0)]);
    assert_eq!(pts("PLAN11"), [(0.0, 320.0, 7.0), (10.0, 320.0, 7.0), (10.0, 330.0, 7.0)]);
    assert_eq!(pts("AREA63").len(), 5);
    assert_eq!(pts("PNTS1"), [(30.0, 300.0, 1.0), (40.0, 305.0, 1.0), (50.0, 300.0, 1.0)]);
    assert_eq!(m.points[0].label, "PNT");
    assert!(near(m.points[0].point, (77.0, 88.0, 99.0), 0.0));
}

#[test]
fn composite_curves_102() {
    // without corners: one curve (Alias 2027.1 on this entity: degree 2, 7 CVs, knots 0 1 1 2.5708 2.5708 3.5708)
    let m = model();
    let c = curve(&m, "COMP");
    let h = 1.0 + std::f64::consts::FRAC_PI_2;
    let want = [0.0, 0.0, 0.0, 1.0, 1.0, h, h, h + 1.0, h + 1.0, h + 1.0];
    assert_eq!((c.degree, c.points.len()), (2, 7));
    assert!(c.knots.len() == 10 && c.knots.iter().zip(want).all(|(a, b)| (a - b).abs() < 1e-9), "{:?}", c.knots);
    // lifted by the composite's own matrix
    assert!(near(c.points[0], (100.0, 300.0, 2.0), 1e-9) && near(c.points[6], (130.0, 330.0, 2.0), 1e-9));
    for k in 0..=20 {
        let p = c.point(1.0 + (h - 1.0) * k as f64 / 20.0);
        assert!((p.distance(Vec3::new(120.0, 310.0, 2.0)) - 10.0).abs() < 1e-9);
    }
    // with a corner: its parts in a group
    let parts: Vec<_> = m.curves.iter().filter(|c| c.label == "CORNER").collect();
    assert_eq!(parts.len(), 2);
    let (g, members) = &m.groups[0];
    assert_eq!((g.as_str(), members), ("CORNER", &parts.iter().map(|c| c.meta.de).collect::<Vec<_>>()));
    assert!(near(parts[0].curve.points[0], (100.0, 350.0, 0.0), 1e-9) && near(parts[1].curve.points[1], (120.0, 370.0, 0.0), 1e-9));
}

#[test]
fn revolution_of_a_composite_curve() {
    // generatrix: the line x 10 (from the axis), z 0..8 (its parameter 0..1), then the quarter circle of radius 4 about
    // (6, 8) (its parameter: the angle); trimmed to parameters 1.25 .. 1 + pi/4 (angles 0.25 .. pi/4) and angles 0.2 .. 1.2
    let m = model();
    let f = face(&m, "REVCOMP");
    let s = &f.surface;
    assert_eq!(f.loops.len(), 1);
    let (mut amin, mut amax, mut wmin, mut wmax) = (9.0f64, -9.0f64, 9.0f64, -9.0f64);
    for &(u, v) in &f.loops[0] {
        let p = s.point(u, v);
        let r = ((p.x - 500.0).powi(2) + p.y.powi(2)).sqrt();
        assert!(((r - 6.0).powi(2) + (p.z - 8.0).powi(2) - 16.0).abs() < 1e-9, "{p:?} not on the arc's torus");
        let (a, w) = ((p.z - 8.0).atan2(r - 6.0), p.y.atan2(p.x - 500.0));
        (amin, amax, wmin, wmax) = (amin.min(a), amax.max(a), wmin.min(w), wmax.max(w));
    }
    let pi = std::f64::consts::PI;
    for (a, b) in [(amin, 0.25), (amax, pi / 4.0), (wmin, 0.2), (wmax, 1.2)] {
        assert!((a - b).abs() < 1e-9, "{a} {b}");
    }
}

#[test]
fn parts_of_b_splines() {
    let m = model();
    let s = &face(&m, "PART128").surface;
    let p: Vec<Vec3> = grid(s).iter().map(|g| g.2).collect();
    let r = |f: fn(&Vec3) -> f64| (p.iter().map(f).fold(f64::MAX, f64::min), p.iter().map(f).fold(f64::MIN, f64::max));
    assert_eq!((r(|p| p.x), r(|p| p.y)), ((625.0, 675.0), (0.0, 50.0)));
    let c = curve(&m, "PART126");
    assert!(near(c.point(c.domain().0), (20.0, 400.0, 0.0), 1e-9) && near(c.point(c.domain().1), (70.0, 400.0, 0.0), 1e-9));
    assert_eq!(c.points.len(), 2); // exact, not sampled
}

#[test]
fn faces_bounded_by_model_curves() {
    // an analytic cylinder under a 144, and a B-rep face on a surface of revolution: the loops on their edges
    let m = model();
    let turn = std::f64::consts::FRAC_PI_2;
    for (n, x, r, z0, z1) in [("CYL192", 800.0, 8.0, 0.0, 10.0), ("BREP120", 900.0, 10.0, 2.0, 8.0)] {
        let f = face(&m, n);
        assert_eq!(f.loops.len(), 1, "{n}");
        let (mut a0, mut a1, mut h0, mut h1) = (9.0f64, -9.0f64, 99.0f64, -99.0f64);
        for &(u, v) in &f.loops[0] {
            let p = f.surface.point(u, v);
            assert!(((p.x - x).hypot(p.y) - r).abs() < 1e-9, "{n}: {p:?}");
            let a = p.y.atan2(p.x - x);
            (a0, a1, h0, h1) = (a0.min(a), a1.max(a), h0.min(p.z), h1.max(p.z));
        }
        for (a, b) in [(a0, 0.0), (a1, turn), (h0, z0), (h1, z1)] {
            assert!((a - b).abs() < 1e-6, "{n}: {a} {b}");
        }
    }
}

#[test]
fn broken_lists_are_refused() {
    // counts that do not fit their lists, references in circles: a warning, not a panic
    let p = format!("{}/tests/data_more.igs", env!("CARGO_MANIFEST_DIR"));
    let t = std::fs::read_to_string(p).unwrap();
    let put = |from: &str, to: &str| {
        assert!(t.contains(from), "{from}");
        let pad = from.len() as i64 - to.len() as i64;
        assert!(pad >= 0);
        read_iges(&t.replacen(from, &format!("{to}{}", " ".repeat(pad as usize)), 1)).unwrap()
    };
    let m = put("114,3,1,2,1,", "114,3,1,9,9,");
    assert!(m.warnings.iter().any(|w| w.contains("surface 1")), "{:?}", m.warnings);
    let m = put("140,1.0,0.0,0.0,5.0,15;", "140,1.0,0.0,0.0,5.0,17;"); // the offset of itself
    assert!(m.warnings.iter().any(|w| w.contains("nested too deep")), "{:?}", m.warnings);
    let m = put("106,2,3,", "106,2,9,");
    assert!(m.warnings.iter().any(|w| w.contains("curve 47")), "{:?}", m.warnings);
}
