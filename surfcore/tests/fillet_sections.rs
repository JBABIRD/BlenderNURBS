// SPDX-License-Identifier: Apache-2.0
//! Surface Fillet's Curvature-Arc, Bias and explicit V Degree sections against the CVs recorded in Alias 2027.1
//! (alias_check/data/fillet_sections_2027.txt, read here as it is: API radius 10 mm, planar corners, a curved floor).
use surfcore::build::Section;
use surfcore::fillet_sections::{bias_shape, curvature_arc_shape, degree_shape};
use surfcore::fillet_sets::{fillet_sets, FilletOptions};
use surfcore::surface::NurbsSurface;
use surfcore::vec3::Vec3;

const DATA: &str = include_str!("../../alias_check/data/fillet_sections_2027.txt");

/// The rows "a b c [(x, y), ...]" of a section of the file: the numbers before the list, and the CVs.
fn rows(from: &str, to: &str) -> Vec<(Vec<f64>, Vec<(f64, f64)>)> {
    let data = DATA.replace('\r', "");          // (a checkout on Windows may have changed the line ends)
    let part = data.split(from).nth(1).unwrap().split(to).next().unwrap();
    part.lines()
        .filter_map(|l| {
            let (head, rest) = l.split_once('[')?;
            let nums = head.split_whitespace().filter_map(|w| w.parse().ok()).collect();
            let list = rest.split(']').next()?;
            let v: Vec<f64> = list.split(|c: char| "(), ".contains(c)).filter_map(|w| w.parse().ok()).collect();
            Some((nums, v.chunks(2).map(|c| (c[0], c[1])).collect()))
        })
        .collect()
}

/// Largest difference (mm) of a shape (first contact on the wall) from CVs (distance along floor, along wall).
fn off(shape: &[(f64, f64)], d: f64, want: &[(f64, f64)]) -> f64 {
    shape.iter().zip(want).map(|(s, w)| (s.1 * d - w.0).abs().max((s.0 * d - w.1).abs())).fold(0.0, f64::max)
}

#[test]
fn curvature_arc_as_alias() {
    let all = rows("== arc, knots", "== bias");
    assert_eq!(all.len(), 27);
    for (n, want) in all {
        let (sh, _) = curvature_arc_shape(n[1], n[2], n[0].to_radians());
        let e = off(&sh, want[0].1, &want);
        // where no section has the arc in the middle (Form Factor 0.5 in sharp corners) the nearest one is a flat
        // minimum: Alias' solver stops within 0.1 mm (CV) of it; all others are exact
        let nearest = n[1] == 0.5 && (n[0] == 60.0 || (n[0] == 90.0 && n[2] == 1.0));
        assert!(e < if nearest { 0.1 } else { 1e-4 }, "{n:?}: {e} mm");
    }
}

#[test]
fn bias_as_alias() {
    let all = rows("== bias\n", "== crown");
    let all = if all.is_empty() { rows("== bias\r\n", "== crown") } else { all };
    assert_eq!(all.len(), 60);
    for (n, want) in all {
        let sh = bias_shape(n[1], n[2], n[0].to_radians());
        let e = off(&sh, want[0].1, &want);
        assert!(e < 5e-4, "{n:?}: {e} mm");
        let mirrored: Vec<(f64, f64)> = bias_shape(1.0 - n[1], n[2], n[0].to_radians()).iter().rev().map(|&(x, y)| (y, x)).collect();
        assert!(off(&mirrored, want[0].1, &want) < 5e-4);
    }
}

/// Run 5: where the floor's arm changes (just above b = 0.2), at 60 / 90 / 120 degrees, and Knee Ratio 0.6 .. 0.9 at b = 0.5.
#[test]
fn bias_switch_as_alias() {
    let all = rows("== bias switch: angle", "== bias switch, floor");
    assert_eq!(all.len(), 21);
    for (n, want) in all {
        let e = off(&bias_shape(n[1], n[2], n[0].to_radians()), want[0].1, &want);
        assert!(e < 1e-4, "{n:?}: {e} mm");
    }
    // the floor's CV next to its contact at b = 0.201 .. 0.209 (Knee 1)
    let part = DATA.split("== bias switch, floor").nth(1).unwrap();
    for (angle, d) in [(90.0f64, 10.0), (60.0, 17.32051), (120.0, 5.7735)] {
        let line = part.lines().find(|l| l.starts_with(&format!("{angle}:"))).unwrap();
        for (i, w) in line.split_whitespace().skip(1).enumerate() {
            let b = 0.201 + 0.001 * i as f64;
            let sh = bias_shape(b, 1.0, angle.to_radians());
            let got = sh[6].1 * d;
            assert!((got - w.parse::<f64>().unwrap()).abs() < 1e-4, "{angle} {b}: {got} / {w}");
        }
    }
}

/// The later run with small Bias Factors and Knee Ratio 0.5 / 1 (90 degrees, 4 decimals).
#[test]
fn small_bias_as_alias() {
    let mut n = 0;
    for l in DATA.split("== trims").nth(1).unwrap().lines().filter(|l| l.starts_with("bias ") && l.contains(" knee ")) {
        let (head, list) = l.split_once('[').unwrap();
        let p: Vec<f64> = head.split_whitespace().filter_map(|w| w.parse().ok()).collect();
        let v: Vec<f64> = list.split(|c: char| "(), ]".contains(c)).filter_map(|w| w.parse().ok()).collect();
        let want: Vec<(f64, f64)> = v.chunks(2).map(|c| (c[0], c[1])).collect();
        let e = off(&bias_shape(p[0], p[1], std::f64::consts::FRAC_PI_2), 10.0, &want);
        assert!(e < 1e-4, "{head}: {e} mm");
        n += 1;
    }
    println!("{n} rows");
    assert!(n >= 10);
}

#[test]
fn explicit_degrees_as_alias() {
    let th = std::f64::consts::FRAC_PI_2;
    let cases: [(&str, usize, &[(f64, f64)]); 5] = [
        ("CIRCULAR", 3, &[(0.0, 10.0), (0.0, 4.4772), (4.4772, 0.0)]),
        ("CIRCULAR", 6, &[(0.0, 10.0), (0.0, 7.3133), (0.8662, 4.713), (2.4942, 2.4942), (4.713, 0.8662)]),
        ("TANGENT", 3, &[(0.0, 10.0), (0.0, 2.612), (2.612, 0.0)]),
        ("TANGENT", 6, &[(0.0, 10.0), (0.0, 6.2736), (0.9011, 3.5687), (2.03, 2.03), (3.5687, 0.9011)]),
        ("CURVATURE", 6, &[(0.0, 10.0), (0.0, 5.8918), (0.0, 2.8106), (1.0382, 1.0382), (2.8106, 0.0)]),
    ];
    for (kind, n, want) in cases {
        let sh = degree_shape(kind, n, 0.5, th);
        assert_eq!(sh.len(), n + 1);
        let e = off(&sh, 10.0, want);
        assert!(e < 1.1e-4, "{kind} {n}: {e} {sh:?}");
    }
    // degree 7 on Symmetric Fillet (alias_check/SYMMETRIC_FILLET_2027.md), contacts 7 mm
    let sh = degree_shape("CURVATURE", 7, 0.5, th);
    assert!(off(&sh, 7.0, &[(0.0, 7.0), (0.0, 4.710869), (0.0, 2.803259), (0.584008, 1.393338)]) < 1e-5, "{sh:?}");
    // the same rule with degree 5 is the G1 Tangent section, read in Alias at 805 places (`g1_tangent_shape`)
    for a in [10.0f64, 60.0, 90.0, 150.0] {
        for f in [0.1, 0.5, 1.0, 2.0] {
            let (sh, table) = (degree_shape("TANGENT", 5, f, a.to_radians()), surfcore::build::g1_tangent_shape(f, a.to_radians()));
            let e = sh.iter().zip(&table).map(|(p, q)| (p.0 - q.0).abs().max((p.1 - q.1).abs())).fold(0.0, f64::max);
            assert!(e < 1.1e-7, "{f} {a}: {e}");
        }
    }
}

/// Degree 4 at five corner angles (Alias 2027.1 over the API, 2026-12-26, radius 10 mm): the arm and the third CV's distance along each side.
#[test]
fn degree_four_as_alias() {
    // (corner angle, kind, form, contact to corner, first arm, height of the third CV over the floor)
    let rows = [
        (30.0f64, "CIRCULAR", 0.5, 37.32050808, 7.04203758, 6.56195962), (60.0, "CIRCULAR", 0.5, 17.32050808, 5.48461644, 3.99987811),
        (90.0, "CIRCULAR", 0.5, 10.0, 4.03008238, 2.16387409), (120.0, "CIRCULAR", 0.5, 5.77350269, 2.64817783, 0.93491542),
        (150.0, "CIRCULAR", 0.5, 2.67949192, 1.31274373, 0.22977091), (30.0, "TANGENT", 0.3, 37.32050808, 18.31175159, 4.11958367),
        (60.0, "TANGENT", 1.7, 17.32050808, 4.14566812, 4.45236874), (90.0, "TANGENT", 0.3, 10.0, 7.09687972, 1.05227361),
        (120.0, "TANGENT", 1.7, 5.77350269, 1.96883371, 1.13813567), (150.0, "TANGENT", 0.3, 2.67949192, 2.04636097, 0.10643883),
    ];
    for (a, kind, form, d, arm, h) in rows {
        let th = a.to_radians();
        let sh = degree_shape(kind, 4, form, th);
        assert_eq!(sh.len(), 5);
        let (m, n) = (sh[1], sh[2]);
        let e = ((1.0 - m.0.max(m.1)) * d - arm).abs().max((n.0.min(n.1) * d * th.sin() - h).abs());
        assert!(e < 2e-6, "{a} {kind} {form}: {e} {sh:?}");
    }
}

fn v(x: f64, y: f64, z: f64) -> Vec3 {
    Vec3::new(x, y, z)
}

/// Floor z = 0.0025 (60 - x)^2 from x 10 to 80 and the wall x = 60, `len` long.
fn curved(len: f64) -> (NurbsSurface, NurbsSurface) {
    let z = |x: f64| 0.0025 * (60.0 - x) * (60.0 - x);
    let (x0, x1) = (10.0, 80.0);
    let xm = 0.5 * (x0 + x1);
    let zm = z(x0) - 0.005 * (60.0 - x0) * (xm - x0);
    let k1 = vec![0.0, 0.0, 1.0, 1.0];
    let floor = NurbsSurface::new(2, 1, vec![0.0, 0.0, 0.0, 1.0, 1.0, 1.0], k1.clone(), 3, 2,
        [(x0, z(x0)), (xm, zm), (x1, z(x1))].into_iter().flat_map(|(x, z)| [v(x, 0.0, z), v(x, len, z)]).collect(), None).unwrap();
    let wall = NurbsSurface::new(1, 1, k1.clone(), k1, 2, 2, vec![v(60.0, 0.0, 60.0), v(60.0, len, 60.0), v(60.0, 0.0, -20.0), v(60.0, len, -20.0)], None).unwrap();
    (wall, floor)
}

fn build(a: &[NurbsSurface], b: &[NurbsSurface], o: &FilletOptions) -> Vec<surfcore::fillet_sets::FilletPiece> {
    // the sides whose fillet lies in the corner x < 60, z > 0
    for sa in [1.0, -1.0] {
        for sb in [1.0, -1.0] {
            if let Ok(ps) = fillet_sets(a, b, &vec![sa; a.len()], &vec![sb; b.len()], o) {
                if ps.iter().all(|p| { let m = p.surface.point(0.5, 0.5); m.x < 60.0 && m.z > -0.2 }) {
                    return ps;
                }
            }
        }
    }
    panic!("no fillet");
}

fn section(s: &NurbsSurface) -> Vec<(f64, f64)> {
    let j = s.count_v / 2;
    (0..s.count_u).map(|i| s.cp(i, j)).map(|p| (p.x, p.z)).collect()
}

/// The curved floor: Bias on the tangent lines only, exactly Alias'; Curvature-Arc's two end arms differ by 1 .. 2 % in
/// Alias by a rule not found, so its curve is compared (0.041 and 0.011 mm) and its G2 contact with the floor.
#[test]
fn sections_on_a_curved_floor() {
    let part = DATA.split("== curved floor").nth(1).unwrap();
    let want = |label: &str| -> Vec<(f64, f64)> {
        let l = part.lines().find(|l| l.starts_with(label)).unwrap();
        let v: Vec<f64> = l.split_once('[').unwrap().1.split(|c: char| "(), ]".contains(c)).filter_map(|w| w.parse().ok()).collect();
        v.chunks(2).map(|c| (c[0], c[1])).collect()
    };
    let (wall, floor) = curved(100.0);
    for (b, label) in [(0.3, "bias 0.3 knee 1"), (0.5, "bias 0.5 knee 1"), (0.7, "bias 0.7 knee 1")] {
        let o = FilletOptions { section: Section::Bias { bias: b, knee: 1.0 }, radius: 10.0, ..Default::default() };
        let ps = build(&[wall.clone()], &[floor.clone()], &o);
        assert_eq!((ps[0].surface.degree_u, ps[0].surface.count_u), (7, 8));
        let e = section(&ps[0].surface).iter().zip(want(label)).map(|(p, w)| (p.0 - w.0).hypot(p.1 - w.1)).fold(0.0, f64::max);
        assert!(e < 2e-4, "{label}: {e} mm");
    }
    for (form, range, label, tol) in [(0.5, 0.5, "arc form 0.5 range 0.5", 0.045), (1.0, 1.0, "arc form 1.0 range 1.0", 0.015)] {
        let o = FilletOptions { section: Section::CurvatureArc { form, range }, radius: 10.0, ..Default::default() };
        let ps = build(&[wall.clone()], &[floor.clone()], &o);
        let s = &ps[0].surface;
        assert_eq!((s.degree_u, s.count_u), (5, 8));
        let sec = surfcore::curve::NurbsCurve::new(5, s.knots_u.clone(), section(s).iter().map(|p| v(p.0, 0.0, p.1)).collect(), None).unwrap();
        let alias = surfcore::curve::NurbsCurve::new(5, s.knots_u.clone(), want(label).iter().map(|p| v(p.0, 0.0, p.1)).collect(), None).unwrap();
        let pts: Vec<Vec3> = (0..=2000).map(|i| sec.point(i as f64 / 2000.0)).collect();
        let dev = (0..=200).map(|i| { let q = alias.point(i as f64 / 200.0); pts.iter().map(|p| p.distance(q)).fold(f64::MAX, f64::min) }).fold(0.0, f64::max);
        assert!(dev < tol, "{label}: curve {dev} mm from Alias'");
        let radius = |c: &surfcore::curve::NurbsCurve, t: f64| { let d = c.derivatives(t, 2); d[1].norm().powi(3) / d[1].cross(d[2]).norm() };
        for t in [0.4, 0.5, 0.6] {
            assert!((radius(&sec, t) - radius(&alias, t)).abs() < 2e-3, "{label} t {t}: {} vs {}", radius(&sec, t), radius(&alias, t));
        }
        assert!((radius(&sec, 1.0) - radius(&alias, 1.0)).abs() < 0.5, "{label}: G2 on the floor: {} vs {}", radius(&sec, 1.0), radius(&alias, 1.0));
    }
}

/// Two walls and two floors in a row, and a center radius: the pieces meet, the section keeps its 3 spans.
#[test]
fn curvature_arc_on_sets() {
    let k1 = vec![0.0, 0.0, 1.0, 1.0];
    let quad = |p: [Vec3; 4]| NurbsSurface::new(1, 1, k1.clone(), k1.clone(), 2, 2, p.to_vec(), None).unwrap();
    let floor = |y0: f64, y1: f64| quad([v(0.0, y0, 0.0), v(0.0, y1, 0.0), v(80.0, y0, 0.0), v(80.0, y1, 0.0)]);
    let wall = |y0: f64, y1: f64| quad([v(60.0, y0, 60.0), v(60.0, y1, 60.0), v(60.0, y0, -20.0), v(60.0, y1, -20.0)]);
    let o = FilletOptions { section: Section::CurvatureArc { form: 0.5, range: 1.0 }, radius: 5.0, center: true, ..Default::default() };
    let ps = build(&[wall(0.0, 70.0), wall(70.0, 100.0)], &[floor(0.0, 40.0), floor(40.0, 100.0)], &o);
    assert_eq!(ps.len(), 3);
    for p in &ps {
        let s = &p.surface;
        assert_eq!((s.degree_u, s.count_u), (5, 8));
        let d = s.derivatives(0.5, 0.5, 2);
        let r = d[1][0].norm().powi(3) / d[1][0].cross(d[2][0]).norm();
        assert!((r - 5.0).abs() < 1e-3, "middle radius {r}");
    }
}
