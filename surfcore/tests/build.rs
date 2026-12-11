// SPDX-License-Identifier: Apache-2.0
use surfcore::arc::circle_open;
use surfcore::build::*;
use surfcore::curve::NurbsCurve;
use surfcore::surface::NurbsSurface;
use surfcore::vec3::Vec3;
fn v(x: f64, y: f64, z: f64) -> Vec3 { Vec3::new(x, y, z) }

#[test]
fn rail_along_line_is_extrusion() {
    let prof = NurbsCurve::bezier(vec![v(0.0, 0.0, 0.0), v(1.0, 1.0, 0.0), v(2.0, 0.0, 0.0)]).unwrap();
    let rail = NurbsCurve::bezier(vec![v(0.0, 0.0, 0.0), v(0.0, 0.0, 5.0)]).unwrap();
    let s = rail1(&prof, &rail, 1.0).unwrap();
    let p = s.point(0.5, 1.0);
    assert!((p - (prof.point(0.5) + v(0.0, 0.0, 5.0))).norm() < 1e-9, "{p:?}");
}

#[test]
fn rail1_matches_alias_2027() {
    // Recorded in Alias 2027 (Rail Surface, 1 gen / 1 rail, defaults): degree 3 x 3, spans 1 x 1,
    // CV bounding box (0, 0, -50) .. (600, 300, 141.9975).
    let gen = NurbsCurve::bezier(vec![v(0.0, 0.0, 0.0), v(0.0, 100.0, 100.0), v(0.0, 200.0, 100.0), v(0.0, 300.0, 0.0)]).unwrap();
    let rail = NurbsCurve::bezier(vec![v(0.0, 0.0, 0.0), v(200.0, 0.0, 50.0), v(400.0, 0.0, -50.0), v(600.0, 0.0, 0.0)]).unwrap();
    let s = rail1_alias(&gen, &rail, 1.0).unwrap();
    assert_eq!((s.degree_u, s.degree_v), (3, 3));
    assert_eq!((s.count_u, s.count_v), (4, 4));
    let (mut lo, mut hi) = (v(1e9, 1e9, 1e9), v(-1e9, -1e9, -1e9));
    for p in &s.points {
        lo = v(lo.x.min(p.x), lo.y.min(p.y), lo.z.min(p.z));
        hi = v(hi.x.max(p.x), hi.y.max(p.y), hi.z.max(p.z));
    }
    for (got, want) in [(lo.x, 0.0), (lo.y, 0.0), (lo.z, -50.0), (hi.x, 600.0), (hi.y, 300.0), (hi.z, 141.9975)] {
        assert!((got - want).abs() < 1e-3, "bbox {lo:?} {hi:?}");
    }
    // the surface passes through the rail and starts on the generation curve
    assert!(s.point(0.0, 0.5).distance(rail.point(0.5)) < 1e-9);
    assert!(s.point(0.3, 0.0).distance(gen.point(0.3)) < 1e-9);
}

#[test]
fn rail2_structure_matches_alias_2027() {
    // Alias 2027, Rail Surface defaults (1 gen, 2 rails): degree 3 x 3, spans 1 x 1,
    // CV box (0, 0, -50) .. (600, 350, 145.8595). Structure and box x/y match; z top not yet (147.6).
    let gen = NurbsCurve::bezier(vec![v(0.0, 0.0, 0.0), v(0.0, 100.0, 100.0), v(0.0, 200.0, 100.0), v(0.0, 300.0, 0.0)]).unwrap();
    let ra = NurbsCurve::bezier(vec![v(0.0, 0.0, 0.0), v(200.0, 0.0, 50.0), v(400.0, 0.0, -50.0), v(600.0, 0.0, 0.0)]).unwrap();
    let rb = NurbsCurve::bezier(vec![v(0.0, 300.0, 0.0), v(200.0, 350.0, 0.0), v(400.0, 250.0, 0.0), v(600.0, 300.0, 0.0)]).unwrap();
    let s = rail2_alias(&[gen.clone()], &ra, &rb).unwrap();
    assert_eq!((s.degree_u, s.degree_v, s.count_u, s.count_v), (3, 3, 4, 4));
    // the edges run exactly along both rails and the start along the generation curve
    for &t in &[0.0, 0.25, 0.6, 1.0] {
        assert!(s.point(0.0, t).distance(ra.point(t)) < 1e-9);
        assert!(s.point(1.0, t).distance(rb.point(t)) < 1e-9);
    }
    assert!(s.point(0.4, 0.0).distance(gen.point(0.4)) < 1e-9);
    // and the CV box top as Alias (blended frames)
    let zmax = s.points.iter().map(|p| p.z).fold(f64::MIN, f64::max);
    assert!((zmax - 145.8595).abs() < 1e-3, "z max {zmax}");
}

#[test]
fn tube_radius() {
    let path = NurbsCurve::bezier(vec![v(0.0, 0.0, 0.0), v(5.0, 0.0, 2.0), v(10.0, 3.0, 0.0)]).unwrap();
    let s = tube(&path, 0.5).unwrap();
    for &(u, w) in &[(0.2, 0.3), (0.7, 0.6), (0.5, 0.95)] {
        let p = s.point(u, w);
        let d = path.point(path.closest_param(p)).distance(p);
        assert!((d - 0.5).abs() < 2e-3, "{d}");
    }
}

#[test]
fn birail_between_lines() {
    let ra = NurbsCurve::bezier(vec![v(0.0, 0.0, 0.0), v(10.0, 0.0, 0.0)]).unwrap();
    let rb = NurbsCurve::bezier(vec![v(0.0, 2.0, 0.0), v(10.0, 4.0, 0.0)]).unwrap();
    let prof = NurbsCurve::bezier(vec![v(0.0, 0.0, 0.0), v(0.0, 1.0, 1.0), v(0.0, 2.0, 0.0)]).unwrap();
    let s = rail2(&[prof], &ra, &rb).unwrap();
    let e = s.point(1.0, 1.0);
    assert!(e.distance(v(10.0, 4.0, 0.0)) < 1e-6 || s.point(1.0, 0.0).distance(v(10.0, 4.0, 0.0)) < 1e-6 || s.point(0.0, 1.0).distance(v(10.0, 4.0, 0.0)) < 1e-6, "{e:?}");
}

#[test]
fn draft_and_flange() {
    let c = circle_open(v(0.0, 0.0, 0.0), v(3.0, 0.0, 0.0), v(0.0, 0.0, 1.0), 6, 1).unwrap();
    let d = draft(&c, v(0.0, 0.0, 1.0), 10.0, 2.0, 1.0).unwrap();
    let top = d.point(0.3, 1.0);
    assert!((top.z - 2.0 * 10f64.to_radians().cos()).abs() < 1e-3, "{top:?}");
    let plane = NurbsSurface::bezier(2, 2, vec![v(-5.0, -5.0, 0.0), v(-5.0, 5.0, 0.0), v(5.0, -5.0, 0.0), v(5.0, 5.0, 0.0)]).unwrap();
    let f = flange(&c, &plane, 90.0, 1.0, 1.0).unwrap();
    assert!((f.point(0.4, 1.0).z.abs() - 1.0).abs() < 1e-3);
}

#[test]
fn fillet_structure_matches_alias_2027() {
    // Alias 2027 Surface Fillet, Section Type G1 Circular, radius 10, between the skinned floor
    // and wall below (alias_check/FILLET_2027.md): degree 5 x 5, spans 1 across x 2 along,
    // CV box x 190..200.
    let curve = |pts: [(f64, f64, f64); 4]| NurbsCurve::bezier(pts.iter().map(|p| v(p.0, p.1, p.2)).collect()).unwrap();
    let floor = surfcore::surfaces::skin(&[
        curve([(0.0, 0.0, 0.0), (0.0, 100.0, 30.0), (0.0, 200.0, 30.0), (0.0, 300.0, 0.0)]),
        curve([(300.0, 0.0, 0.0), (300.0, 100.0, 30.0), (300.0, 200.0, 30.0), (300.0, 300.0, 0.0)]),
    ]).unwrap();
    let wall = surfcore::surfaces::skin(&[
        curve([(200.0, 0.0, 100.0), (200.0, 100.0, 100.0), (200.0, 200.0, 100.0), (200.0, 300.0, 100.0)]),
        curve([(200.0, 0.0, -50.0), (200.0, 100.0, -50.0), (200.0, 200.0, -50.0), (200.0, 300.0, -50.0)]),
    ]).unwrap();
    let mut found = false;
    for sa in [1.0, -1.0] { for sb in [1.0, -1.0] {
        let Ok((f, _, _)) = fillet(&wall, &floor, 10.0, sa, sb) else { continue };
        let m = f.point(0.5, 0.5);
        if !(m.x < 200.0 && m.z > floor.point(0.5, 0.5).z - 1.0) { continue; }
        found = true;
        let spans_v = f.knots_v.len() - 2 * f.degree_v - 1;
        assert_eq!((f.degree_u, f.degree_v), (5, 5));
        assert!(spans_v <= 2, "spans along {spans_v}");
        let xmin = f.points.iter().map(|p| p.x).fold(f64::MAX, f64::min);
        assert!((xmin - 190.0).abs() < 0.05, "x min {xmin}");
        // as Alias, the fillet runs out to the surface edges: y 0..300, z from 0 (floor edge)
        let (ymin, ymax) = f.points.iter().fold((f64::MAX, f64::MIN), |m, p| (m.0.min(p.y), m.1.max(p.y)));
        let zmin = f.points.iter().map(|p| p.z).fold(f64::MAX, f64::min);
        assert!(ymin.abs() < 0.01 && (ymax - 300.0).abs() < 0.01 && zmin.abs() < 0.01, "y {ymin}..{ymax}, z min {zmin}");
    }}
    assert!(found);
}

#[test]
fn fillet_on_curved_inputs_matches_alias_2027_1() {
    // Alias 2027.1 Surface Fillet on the curved floor and the wall above (UI defaults G1 Tangent,
    // Center Radius 5; and G1 Circular radius 10), its CVs read over the Alias API
    // (alias_check/FILLET_2027.md): degree 5 x 5, 1 x 1 span; each end of the fillet lies in the
    // plane of the input edges (y = 0 / 300). Surfcore's fillet within 0.03 mm of Alias' everywhere.
    let curve = |pts: [(f64, f64, f64); 4]| NurbsCurve::bezier(pts.iter().map(|p| v(p.0, p.1, p.2)).collect()).unwrap();
    let floor = surfcore::surfaces::skin(&[
        curve([(0.0, 0.0, 0.0), (0.0, 100.0, 30.0), (0.0, 200.0, 30.0), (0.0, 300.0, 0.0)]),
        curve([(300.0, 0.0, 0.0), (300.0, 100.0, 30.0), (300.0, 200.0, 30.0), (300.0, 300.0, 0.0)]),
    ]).unwrap();
    let wall = surfcore::surfaces::skin(&[
        curve([(200.0, 0.0, 100.0), (200.0, 100.0, 100.0), (200.0, 200.0, 100.0), (200.0, 300.0, 100.0)]),
        curve([(200.0, 0.0, -50.0), (200.0, 100.0, -50.0), (200.0, 200.0, -50.0), (200.0, 300.0, -50.0)]),
    ]).unwrap();
    let tangent: [[(f64, f64, f64); 6]; 6] = [[(200.0, 300.0, 7.7588), (200.0, 300.0, 4.5149), (199.0601, 300.0264, 2.1742), (197.9094, 300.0465, 0.9673), (195.6737, 300.0, -0.0), (192.5641, 300.0, 0.0)], [(200.0, 241.6317, 25.0213), (200.0, 241.6157, 21.8859), (199.06, 241.6352, 19.6252), (197.9102, 241.66, 18.4569), (195.6742, 241.6465, 17.506), (192.5641, 241.6587, 17.5024)], [(200.0, 180.8878, 34.5846), (200.0, 180.8856, 31.5151), (199.0599, 180.9024, 29.3097), (197.9104, 180.9227, 28.1734), (195.6743, 180.9345, 27.2433), (192.5641, 180.955, 27.2447)], [(200.0, 119.1122, 34.5846), (200.0, 119.1144, 31.5151), (199.0599, 119.0976, 29.3097), (197.9104, 119.0773, 28.1734), (195.6743, 119.0655, 27.2433), (192.5641, 119.045, 27.2447)], [(200.0, 58.3683, 25.0213), (200.0, 58.3843, 21.8859), (199.06, 58.3648, 19.6252), (197.9102, 58.34, 18.4569), (195.6742, 58.3535, 17.506), (192.5641, 58.3413, 17.5024)], [(200.0, 0.0, 7.7588), (200.0, 0.0, 4.5149), (199.0601, -0.0264, 2.1742), (197.9094, -0.0465, 0.9673), (195.6737, 0.0, 0.0), (192.5641, 0.0, 0.0)]];
    let circular: [[(f64, f64, f64); 6]; 6] = [[(200.0, 300.0, 10.4321), (200.0, 300.0, 7.0698), (198.7007, 299.9762, 3.8526), (196.3147, 299.9745, 1.3636), (193.2241, 300.0, 0.0), (190.0, 300.0, 0.0)], [(200.0, 241.6211, 27.6126), (200.0, 241.6042, 24.3628), (198.7005, 241.5933, 21.2426), (196.3159, 241.6078, 18.8269), (193.2247, 241.6427, 17.5072), (190.0, 241.6549, 17.5035)], [(200.0, 180.868, 37.1064), (200.0, 180.8664, 33.9238), (198.7003, 180.8788, 30.8741), (196.3163, 180.9062, 28.52), (193.2249, 180.9415, 27.2425), (190.0, 180.9634, 27.2439)], [(200.0, 119.132, 37.1064), (200.0, 119.1336, 33.9238), (198.7003, 119.1211, 30.8741), (196.3163, 119.0938, 28.52), (193.2249, 119.0585, 27.2425), (190.0, 119.0366, 27.2439)], [(200.0, 58.3789, 27.6126), (200.0, 58.3958, 24.3628), (198.7005, 58.4067, 21.2426), (196.3159, 58.3922, 18.8269), (193.2247, 58.3573, 17.5072), (190.0, 58.3451, 17.5035)], [(200.0, 0.0, 10.4321), (200.0, -0.0, 7.0698), (198.7007, 0.0238, 3.8526), (196.3147, 0.0255, 1.3636), (193.2241, -0.0, -0.0), (190.0, 0.0, 0.0)]];
    for (name, alias) in [("G1 Tangent", tangent), ("G1 Circular", circular)] {
        let a = NurbsSurface::bezier(6, 6, alias.iter().flatten().map(|p| v(p.0, p.1, p.2)).collect()).unwrap();
        let mut got = None;
        for sa in [1.0, -1.0] { for sb in [1.0, -1.0] {
            let r = if name == "G1 Tangent" { fillet_g1_tangent(&wall, &floor, 5.0, 0.5, sa, sb) } else { fillet(&wall, &floor, 10.0, sa, sb) };
            let Ok((f, _, _)) = r else { continue };
            let m = f.point(0.5, 0.5);
            if m.x < 200.0 && m.z > floor.point(0.5, 0.5).z - 1.0 { got = Some(f); }
        }}
        let f = got.expect("no fillet in the corner");
        assert_eq!((f.degree_u, f.degree_v), (5, 5));
        let mut worst: f64 = 0.0;
        let mut guess = None;
        for i in 0..=20 { for j in 0..=20 {
            let p = a.point(i as f64 / 20.0, j as f64 / 20.0);
            let uv = surfcore::iges_read::project_uv(&f, p, guess);
            guess = Some(uv);
            worst = worst.max(f.point(uv.0, uv.1).distance(p));
        }}
        assert!(worst < 0.03, "{name}: Alias' fillet up to {worst} mm from Surfcore's");
    }
}

#[test]
fn draft_matches_alias_2027() {
    // Alias 2027 Multi-Surface Draft from c2, pull +Z, length 10 (alias_check/DRAFT_2027.md):
    // angle 0: degree 3 x 1, spans 1 x 1, CV box (300,0,0)..(300,300,40);
    // angle 10: same structure, CV box (298.2627,0,0)..(300,300,39.8481).
    let c2 = NurbsCurve::bezier(vec![v(300.0, 0.0, 0.0), v(300.0, 100.0, 30.0), v(300.0, 200.0, 30.0), v(300.0, 300.0, 0.0)]).unwrap();
    for (angle, xmin, zmax) in [(0.0, 300.0, 40.0), (10.0, 298.2627, 39.8481)] {
        let s = draft(&c2, v(0.0, 0.0, 1.0), angle, 10.0, 1.0).unwrap();
        assert_eq!((s.degree_u, s.degree_v, s.count_u, s.count_v), (3, 1, 4, 2));
        let lo = s.points.iter().map(|p| p.x).fold(f64::MAX, f64::min);
        let hi = s.points.iter().map(|p| p.z).fold(f64::MIN, f64::max);
        assert!((lo - xmin).abs() < 2e-3 && (hi - zmax).abs() < 1e-3, "angle {angle}: x min {lo}, z max {hi}");
        assert!(s.point(0.4, 0.0).distance(c2.point(0.4)) < 1e-9);
    }
}

#[test]
fn g1_tangent_fillet_matches_alias_2027() {
    // Alias 2027 Surface Fillet defaults (G1 Tangent, center radius 5) on a 90 degree corner,
    // floor z = 0 (x 500..800) and wall x = 700: contacts 10.2699 / 7.4359 / 5.9259 from the
    // corner for form factor 0.25 / 0.5 / 0.75; degree 5 x 5, spans 1 x 1.
    let line = |a: (f64, f64, f64), b: (f64, f64, f64)| NurbsCurve::bezier(vec![v(a.0, a.1, a.2), v(b.0, b.1, b.2)]).unwrap();
    let floor = surfcore::surfaces::skin(&[line((500.0, 0.0, 0.0), (500.0, 300.0, 0.0)), line((800.0, 0.0, 0.0), (800.0, 300.0, 0.0))]).unwrap();
    let wall = surfcore::surfaces::skin(&[line((700.0, 0.0, 100.0), (700.0, 300.0, 100.0)), line((700.0, 0.0, -50.0), (700.0, 300.0, -50.0))]).unwrap();
    for (form, d) in [(0.25, 10.2699), (0.5, 7.4359), (0.75, 5.9259)] {
        let mut ok = false;
        for sa in [1.0, -1.0] { for sb in [1.0, -1.0] {
            let Ok((f, _, _)) = fillet_g1_tangent(&floor, &wall, 5.0, form, sa, sb) else { continue };
            let m = f.point(0.5, 0.5);
            if !(m.x < 700.0 && m.z > 0.0) { continue; }
            ok = true;
            let xmin = f.points.iter().map(|p| p.x).fold(f64::MAX, f64::min);
            let zmax = f.points.iter().map(|p| p.z).fold(f64::MIN, f64::max);
            assert!((700.0 - xmin - d).abs() < 2e-3 && (zmax - d).abs() < 2e-3, "form {form}: {} / {zmax}, Alias {d}", 700.0 - xmin);
            assert_eq!((f.degree_u, f.degree_v), (5, 5));
            assert_eq!(f.knots_v.len() - 2 * f.degree_v - 1, 1, "spans along");
            // radius of curvature 5 in the middle of the section
            let c = NurbsCurve::new(5, f.knots_u.clone(), (0..6).map(|i| f.points[i * f.count_v]).collect(), None).unwrap();
            let dd = c.derivatives(0.5, 2);
            let r = dd[1].norm().powi(3) / dd[1].cross(dd[2]).norm();
            assert!((r - 5.0).abs() < 0.02, "center radius {r}");
        }}
        assert!(ok, "form {form}: no fillet in the corner");
    }
}

#[test]
fn g1_tangent_fillet_oblique_corners_match_alias_2027() {
    // Alias 2027.1 G1 Tangent (Center Radius 5, Form Factor 0.5) on planar corners of other angles
    // (read over the Alias API, alias_check/FILLET_2027.md): floor z = 0 (x 500..800), wall through
    // x = 700 leaning so that the corner angle is theta; contact distance d and the section's
    // second CV p * d along the tangent line.
    let line = |a: (f64, f64, f64), b: (f64, f64, f64)| NurbsCurve::bezier(vec![v(a.0, a.1, a.2), v(b.0, b.1, b.2)]).unwrap();
    let floor = surfcore::surfaces::skin(&[line((500.0, 0.0, 0.0), (500.0, 300.0, 0.0)), line((800.0, 0.0, 0.0), (800.0, 300.0, 0.0))]).unwrap();
    for (theta, d, p) in [(45.0f64, 17.8230676, 0.7158), (60.0, 12.8452424, 0.6600664), (120.0, 4.2873398, 0.5341073), (150.0, 1.9858263, 0.5082192)] {
        let th = theta.to_radians();
        let (e1, e2) = (v(-1.0, 0.0, 0.0), v(-th.cos(), 0.0, th.sin()));
        let at = |s: f64, y: f64| (700.0 + s * e2.x, y, s * e2.z);
        let wall = surfcore::surfaces::skin(&[line(at(-60.0, 0.0), at(-60.0, 300.0)), line(at(150.0, 0.0), at(150.0, 300.0))]).unwrap();
        let n2 = (e1 - e2 * e1.dot(e2)).normalized(1e-12).unwrap();
        let mut ok = false;
        for sa in [1.0, -1.0] { for sb in [1.0, -1.0] {
            let Ok((f, _, _)) = fillet_g1_tangent(&floor, &wall, 5.0, 0.5, sa, sb) else { continue };
            let w = f.point(0.5, 0.5) - v(700.0, f.point(0.5, 0.5).y, 0.0);
            if !(w.z > 0.0 && w.dot(n2) > 0.0) { continue; }
            ok = true;
            // the section at the middle along: CVs i * count_v + j0
            let j0 = f.count_v / 2;
            let sec: Vec<Vec3> = (0..f.count_u).map(|i| f.points[i * f.count_v + j0]).collect();
            let corner = v(700.0, sec[0].y, 0.0);
            let (d0, d5) = (sec[0].distance(corner), sec[5].distance(corner));
            assert!((d0 - d).abs() < 0.01 && (d5 - d).abs() < 0.01, "theta {theta}: contacts {d0} / {d5}, Alias {d}");
            let p1 = sec[1].distance(corner).min(sec[4].distance(corner)) / d;
            assert!((p1 - p).abs() < 2e-3, "theta {theta}: second CV {p1}, Alias {p}");
        }}
        assert!(ok, "theta {theta}: no fillet in the corner");
    }
}

#[test]
fn fillet_between_planes() {
    let floor = NurbsSurface::bezier(2, 2, vec![v(0.0, 0.0, 0.0), v(0.0, 10.0, 0.0), v(10.0, 0.0, 0.0), v(10.0, 10.0, 0.0)]).unwrap();
    let wall = NurbsSurface::bezier(2, 2, vec![v(0.0, 0.0, 0.0), v(0.0, 10.0, 0.0), v(0.0, 0.0, 10.0), v(0.0, 10.0, 10.0)]).unwrap();
    // floor normal: (u x v) = x × y = +z ; wall normal: y × ... compute both sides
    let mut ok = false;
    for sa in [1.0, -1.0] { for sb in [1.0, -1.0] {
        if let Ok((f, ua, ub)) = fillet(&floor, &wall, 1.0, sa, sb) {
            let p = f.point(0.5, 0.5);
            let c = v(1.0, p.y, 1.0);
            if sa > 0.0 && (p.x > 0.0) && (p.z > 0.0) {
                assert!((p.distance(c) - 1.0).abs() < 1e-2, "{p:?}");
                assert!(!ua.is_empty() && !ub.is_empty());
                ok = true;
            }
        }
    }}
    assert!(ok);
}

#[test]
fn variable_fillet_radius_runs_from_start_to_end() {
    // 90 degree corner (floor z = 0, wall x = 700, both y 0..300): radius 5 at one end, 15 at the other
    let line = |a: (f64, f64, f64), b: (f64, f64, f64)| NurbsCurve::bezier(vec![v(a.0, a.1, a.2), v(b.0, b.1, b.2)]).unwrap();
    let floor = surfcore::surfaces::skin(&[line((500.0, 0.0, 0.0), (500.0, 300.0, 0.0)), line((800.0, 0.0, 0.0), (800.0, 300.0, 0.0))]).unwrap();
    let wall = surfcore::surfaces::skin(&[line((700.0, 0.0, 100.0), (700.0, 300.0, 100.0)), line((700.0, 0.0, -50.0), (700.0, 300.0, -50.0))]).unwrap();
    let mut ok = false;
    for sa in [1.0, -1.0] { for sb in [1.0, -1.0] {
        let Ok((f, ua, ub)) = fillet_variable(&floor, &wall, 5.0, 15.0, sa, sb) else { continue };
        let (u0, u1) = f.domain_u();
        let (v0, v1) = f.domain_v();
        let m = f.point(0.5 * (u0 + u1), 0.5 * (v0 + v1));
        if !(m.x < 700.0 && m.z > 0.0) { continue; }
        ok = true;
        assert!(!ua.is_empty() && !ub.is_empty());
        // the radius at stations along: contact on the floor at x = 700 - r, on the wall at z = r,
        // the middle of the section on the circle about (700 - r, y, r)
        let mut lo = f64::MAX;
        let mut hi = f64::MIN;
        for k in 0..=10 {
            let vv = v0 + (v1 - v0) * k as f64 / 10.0;
            let (pa, pb) = (f.point(u0, vv), f.point(u1, vv));
            let (fl, wa) = if pa.z.abs() < pb.z.abs() { (pa, pb) } else { (pb, pa) };
            let r = 700.0 - fl.x;
            assert!(fl.z.abs() < 0.05 && (wa.x - 700.0).abs() < 0.05, "contacts {fl:?} {wa:?}");
            assert!((wa.z - r).abs() < 0.05, "station {k}: floor r {r}, wall r {}", wa.z);
            let mid = f.point(0.5 * (u0 + u1), vv);
            let c = v(700.0 - r, mid.y, r);
            assert!((mid.distance(c) - r).abs() < 0.05, "station {k}: not circular ({} vs {r})", mid.distance(c));
            lo = lo.min(r);
            hi = hi.max(r);
        }
        assert!((lo - 5.0).abs() < 0.1 && (hi - 15.0).abs() < 0.1, "radius {lo}..{hi}");
        let (ymin, ymax) = f.points.iter().fold((f64::MAX, f64::MIN), |m, p| (m.0.min(p.y), m.1.max(p.y)));
        assert!(ymin.abs() < 0.05 && (ymax - 300.0).abs() < 0.05, "y {ymin}..{ymax}");
    }}
    assert!(ok, "no variable fillet in the corner");
}

#[test]
fn bridge_fillet_rounds_a_tapered_rib() {
    // rib walls x = 0 and x = 10 .. 14 (tapering along y), top z = 50: the full round touches all
    // three, so its radius is half the width (5 at y = 0, 7 at y = 100), centre 5 .. 7 below the top
    let quad = |p: [(f64, f64, f64); 4]| NurbsSurface::bezier(2, 2, p.iter().map(|q| v(q.0, q.1, q.2)).collect()).unwrap();
    let a = quad([(0.0, 0.0, 0.0), (0.0, 100.0, 0.0), (0.0, 0.0, 60.0), (0.0, 100.0, 60.0)]);
    let c = quad([(10.0, 0.0, 0.0), (14.0, 100.0, 0.0), (10.0, 0.0, 60.0), (14.0, 100.0, 60.0)]);
    let b = quad([(-10.0, 0.0, 50.0), (-10.0, 100.0, 50.0), (25.0, 0.0, 50.0), (25.0, 100.0, 50.0)]);
    let mut ok = false;
    for sa in [1.0, -1.0] { for sb in [1.0, -1.0] { for scc in [1.0, -1.0] {
        let Ok((f, ua, uc, rmin, rmax)) = fillet_bridge(&a, &b, &c, sa, sb, scc, 0.0) else { continue };
        let (u0, u1) = f.domain_u();
        let (v0, v1) = f.domain_v();
        let m = f.point(0.5 * (u0 + u1), 0.5 * (v0 + v1));
        // the round under the top (its contacts on the walls below z = 50, not the ball sitting on the top)
        let side = f.point(u0, 0.5 * (v0 + v1));
        if !(m.x > 0.0 && m.z < 50.0 + 1e-3 && m.x < 14.0 && side.z < 50.0) { continue; }
        ok = true;
        assert!(!ua.is_empty() && !uc.is_empty());
        assert!((rmin - 5.0).abs() < 0.05 && (rmax - 7.0).abs() < 0.05, "radius {rmin}..{rmax}");
        for k in 0..=10 {
            let vv = v0 + (v1 - v0) * k as f64 / 10.0;
            let (pa, pm, pc) = (f.point(u0, vv), f.point(0.5 * (u0 + u1), vv), f.point(u1, vv));
            let y = pm.y;
            let w = 10.0 + 4.0 * y / 100.0;
            // contacts on the walls, the middle on the top
            let (pa, pc) = if pa.x < pc.x { (pa, pc) } else { (pc, pa) };
            assert!(pa.x.abs() < 0.05, "station {k}: wall contact {pa:?}");
            assert!((pm.z - 50.0).abs() < 0.05, "station {k}: top contact {pm:?}");
            let r = 0.5 * w;
            assert!((pa.z - (50.0 - r)).abs() < 0.1 && (pc.z - (50.0 - r)).abs() < 0.2, "station {k}: contact heights {} {} for r {r}", pa.z, pc.z);
        }
        // as Alias, it runs out to the edges: its corners (the contacts on the walls) at y = 0 and 100
        let ys: Vec<f64> = [(u0, v0), (u1, v0), (u0, v1), (u1, v1)].iter().map(|&(u, w)| f.point(u, w).y).collect();
        let (ymin, ymax) = (ys.iter().cloned().fold(f64::MAX, f64::min), ys.iter().cloned().fold(f64::MIN, f64::max));
        assert!(ymin.abs() < 0.05 && (ymax - 100.0).abs() < 0.05, "corners y {ys:?}");
    }}}
    assert!(ok, "no bridge fillet on the rib");
}

#[test]
fn bridge_fillet_structure_matches_alias_2027() {
    // Alias 2027 Bridge Fillet on the same rib (alias_check/BRIDGE_FILLET_2027.md, primary = wall
    // x = 0, secondary = the tapered wall, bridge = the top): degree 5 x 5, spans 1 x 1, CV box
    // x 0 .. 13.9923, y 0 .. 100.1118, z 43.0028 .. 52.0004 (construction tolerance 0.01 mm)
    let quad = |p: [(f64, f64, f64); 4]| NurbsSurface::bezier(2, 2, p.iter().map(|q| v(q.0, q.1, q.2)).collect()).unwrap();
    let a = quad([(0.0, 0.0, 0.0), (0.0, 100.0, 0.0), (0.0, 0.0, 60.0), (0.0, 100.0, 60.0)]);
    let c = quad([(10.0, 0.0, 0.0), (14.0, 100.0, 0.0), (10.0, 0.0, 60.0), (14.0, 100.0, 60.0)]);
    let b = quad([(-10.0, 0.0, 50.0), (-10.0, 100.0, 50.0), (25.0, 0.0, 50.0), (25.0, 100.0, 50.0)]);
    let (f, _, _, _, _) = fillet_bridge(&a, &b, &c, -1.0, -1.0, 1.0, 0.01).unwrap();
    let spans = |k: &[f64], d: usize| k.len() - 2 * d - 1;
    assert_eq!((f.degree_u, f.degree_v), (5, 5));
    assert_eq!((spans(&f.knots_u, f.degree_u), spans(&f.knots_v, f.degree_v)), (1, 1));
    let lo = |g: fn(&Vec3) -> f64| f.points.iter().map(g).fold(f64::MAX, f64::min);
    let hi = |g: fn(&Vec3) -> f64| f.points.iter().map(g).fold(f64::MIN, f64::max);
    assert!(lo(|p| p.x).abs() < 0.01 && (hi(|p| p.x) - 13.9923).abs() < 0.02, "x {} .. {}", lo(|p| p.x), hi(|p| p.x));
    assert!((lo(|p| p.z) - 43.0028).abs() < 0.02, "z min {}", lo(|p| p.z));
    assert!((hi(|p| p.z) - 52.0004).abs() < 0.01, "z max {}", hi(|p| p.z));
}

#[test]
fn variable_fillet_through_three_radii() {
    // 90 degree corner, radii 5 at the start, 12 in the middle, 5 at the end
    let line = |a: (f64, f64, f64), b: (f64, f64, f64)| NurbsCurve::bezier(vec![v(a.0, a.1, a.2), v(b.0, b.1, b.2)]).unwrap();
    let floor = surfcore::surfaces::skin(&[line((500.0, 0.0, 0.0), (500.0, 300.0, 0.0)), line((800.0, 0.0, 0.0), (800.0, 300.0, 0.0))]).unwrap();
    let wall = surfcore::surfaces::skin(&[line((700.0, 0.0, 100.0), (700.0, 300.0, 100.0)), line((700.0, 0.0, -50.0), (700.0, 300.0, -50.0))]).unwrap();
    let mut ok = false;
    for sa in [1.0, -1.0] { for sb in [1.0, -1.0] {
        let Ok((f, _, _)) = fillet_variable_points(&floor, &wall, &[(0.0, 5.0), (0.5, 12.0), (1.0, 5.0)], sa, sb) else { continue };
        let (u0, u1) = f.domain_u();
        let (v0, v1) = f.domain_v();
        let m = f.point(0.5 * (u0 + u1), 0.5 * (v0 + v1));
        if !(m.x < 700.0 && m.z > 0.0) { continue; }
        ok = true;
        let r_at = |y: f64| -> f64 {
            // the floor contact (z = 0) nearest the station y
            let mut best = (f64::MAX, 0.0);
            for k in 0..=400 {
                let vv = v0 + (v1 - v0) * k as f64 / 400.0;
                for u in [u0, u1] {
                    let p = f.point(u, vv);
                    if p.z.abs() < 0.05 && (p.y - y).abs() < best.0 { best = ((p.y - y).abs(), 700.0 - p.x); }
                }
            }
            best.1
        };
        let (ra, rmid, rb) = (r_at(0.0), r_at(150.0), r_at(300.0));
        assert!((ra - 5.0).abs() < 0.1 && (rb - 5.0).abs() < 0.1 && (rmid - 12.0).abs() < 0.2, "radii {ra} {rmid} {rb}");
    }}
    assert!(ok);
}

#[test]
fn variable_fillet_stations_for_manipulators() {
    // the same corner: s runs 0 .. 1 from y 0 to y 300, the radius at each station follows the law,
    // each contact lies one radius from the ball centre
    let line = |a: (f64, f64, f64), b: (f64, f64, f64)| NurbsCurve::bezier(vec![v(a.0, a.1, a.2), v(b.0, b.1, b.2)]).unwrap();
    let floor = surfcore::surfaces::skin(&[line((500.0, 0.0, 0.0), (500.0, 300.0, 0.0)), line((800.0, 0.0, 0.0), (800.0, 300.0, 0.0))]).unwrap();
    let wall = surfcore::surfaces::skin(&[line((700.0, 0.0, 100.0), (700.0, 300.0, 100.0)), line((700.0, 0.0, -50.0), (700.0, 300.0, -50.0))]).unwrap();
    let pts = [(0.0, 5.0), (0.5, 12.0), (1.0, 5.0)];
    let mut ok = false;
    for sa in [1.0, -1.0] { for sb in [1.0, -1.0] {
        let Ok(st) = fillet_variable_stations(&floor, &wall, &pts, sa, sb) else { continue };
        let c = st[st.len() / 2].1;
        if !(c.x < 700.0 && c.z > 0.0) { continue; }
        ok = true;
        assert!(st.len() > 10);
        assert!(st.first().unwrap().0.abs() < 0.05 && (st.last().unwrap().0 - 1.0).abs() < 0.05);
        let y_end = if st.first().unwrap().1.y < st.last().unwrap().1.y { 0.0 } else { 300.0 };
        for &(s, c, fa, fb, r) in &st {
            assert!((r - radius_law(&pts, s)).abs() < 1e-9 * r.max(1.0) || r <= 0.05 * 5.0 + 1e-12);
            assert!(((fa - c).norm() - r).abs() < 1e-6 && ((fb - c).norm() - r).abs() < 1e-6, "contacts at {s}");
            assert!(((c.y - y_end).abs() / 300.0 - s).abs() < 0.02, "s {s} at y {}", c.y);
        }
    }}
    assert!(ok);
}

#[test]
fn birail_through_three_generation_curves() {
    // rails along x at y 0 and 100; arches (apex h) at x 0, 150 and 300 with h 10, 40, 10: the surface
    // runs through each, and between them follows the cubic Hermite blend (apex 28.75 at x 75)
    let ra = NurbsCurve::bezier(vec![v(0.0, 0.0, 0.0), v(300.0, 0.0, 0.0)]).unwrap();
    let rb = NurbsCurve::bezier(vec![v(0.0, 100.0, 0.0), v(300.0, 100.0, 0.0)]).unwrap();
    let arch = |x: f64, h: f64| NurbsCurve::bezier(vec![v(x, 0.0, 0.0), v(x, 50.0, 2.0 * h), v(x, 100.0, 0.0)]).unwrap();
    let profs = [arch(300.0, 10.0), arch(0.0, 10.0), arch(150.0, 40.0)]; // any pick order
    let s = rail2_alias(&profs, &ra, &rb).unwrap();
    let apex = |x: f64| -> f64 {
        let (u0, u1) = s.domain_u();
        let (w0, w1) = s.domain_v();
        let mut best = (f64::MAX, 0.0);
        for i in 0..=400 {
            for j in 0..=40 {
                let p = s.point(u0 + (u1 - u0) * i as f64 / 400.0, w0 + (w1 - w0) * j as f64 / 40.0);
                let d = (p.x - x).abs() + (p.y - 50.0).abs();
                if d < best.0 {
                    best = (d, p.z);
                }
            }
        }
        best.1
    };
    for (x, h) in [(0.0, 10.0), (150.0, 40.0), (300.0, 10.0), (75.0, 28.75), (225.0, 28.75)] {
        let z = apex(x);
        assert!((z - h).abs() < 0.3, "x {x}: apex {z}, want {h}");
    }
}

#[test]
fn width_fillets_keep_their_contact_lines() {
    // Alias' Construction Type Arc (Chord): the contacts are given, the radius follows. 90 degree corner,
    // floor z = 0 (x 500..800) and wall x = 700: Chord Length 10 gives r = 10 / sqrt 2 (contacts 7.0711
    // from the corner), Tangent Length 10 gives r = 10 (contacts 10 from the corner).
    let line = |a: (f64, f64, f64), b: (f64, f64, f64)| NurbsCurve::bezier(vec![v(a.0, a.1, a.2), v(b.0, b.1, b.2)]).unwrap();
    let floor = surfcore::surfaces::skin(&[line((500.0, 0.0, 0.0), (500.0, 300.0, 0.0)), line((800.0, 0.0, 0.0), (800.0, 300.0, 0.0))]).unwrap();
    let wall = surfcore::surfaces::skin(&[line((700.0, 0.0, 100.0), (700.0, 300.0, 100.0)), line((700.0, 0.0, -50.0), (700.0, 300.0, -50.0))]).unwrap();
    let corner = |w: FilletWidth, sec: &Section| {
        for sa in [1.0, -1.0] { for sb in [1.0, -1.0] {
            let Ok((f, _, _, r)) = fillet_width(&floor, &wall, w, sec, sa, sb, 0.0) else { continue };
            let m = f.point(0.5, 0.5);
            if m.x < 700.0 && m.z > 0.0 {
                return (f, r);
            }
        }}
        panic!("no fillet in the corner");
    };
    for (w, d, rr) in [(FilletWidth::Chord(10.0), 10.0 / 2f64.sqrt(), 10.0 / 2f64.sqrt()), (FilletWidth::Tangent(10.0), 10.0, 10.0)] {
        let (f, r) = corner(w, &Section::Circular);
        let xmin = f.points.iter().map(|p| p.x).fold(f64::MAX, f64::min);
        let zmax = f.points.iter().map(|p| p.z).fold(f64::MIN, f64::max);
        assert!((700.0 - xmin - d).abs() < 2e-3 && (zmax - d).abs() < 2e-3, "{w:?}: {} / {zmax}, want {d}", 700.0 - xmin);
        assert!((r.0 - rr).abs() < 1e-6 && (r.1 - rr).abs() < 1e-6, "{w:?}: radii {r:?}");
        // circular: the middle of the section is r from the ball centre (700 - r, z = r)
        let c = v(700.0 - rr, 150.0, rr);
        let p = f.point(0.5, 0.5);
        assert!((v(p.x, 150.0, p.z).distance(c) - rr).abs() < 2e-3, "{w:?}: mid {p:?}");
    }
    // the same contacts with a G2 section, and a chamfer (a straight section between them)
    let (g2, _) = corner(FilletWidth::Chord(10.0), &Section::Curvature { form: 0.5, m: 2, match_a: true, match_b: true });
    let d = 10.0 / 2f64.sqrt();
    let xmin = g2.points.iter().map(|p| p.x).fold(f64::MAX, f64::min);
    assert!((700.0 - xmin - d).abs() < 2e-3 && g2.degree_u == 5, "G2: {}", 700.0 - xmin);
    let (ch, _) = corner(FilletWidth::Chord(10.0), &Section::Fixed(vec![(1.0, 0.0), (0.0, 1.0)]));
    let p = ch.point(0.5, 0.5);
    assert!((p.x - (700.0 - 0.5 * d)).abs() < 2e-3 && (p.z - 0.5 * d).abs() < 2e-3 && ch.degree_u == 1, "chamfer {p:?}");
}

#[test]
fn chord_fillet_keeps_its_width_where_the_corner_opens() {
    // floor z = 0; the wall leans from vertical (y = 0) to 30 degrees off vertical (y = 300): the corner
    // opens from 90 to 120 degrees, a constant Chord Length keeps the contacts 10 apart while the radius grows
    // (10 / sqrt 2 = 7.07 at 90 degrees, 10 at 120 degrees: chord = 2 r sin(60 / 2)).
    let line = |a: (f64, f64, f64), b: (f64, f64, f64)| NurbsCurve::bezier(vec![v(a.0, a.1, a.2), v(b.0, b.1, b.2)]).unwrap();
    let floor = surfcore::surfaces::skin(&[line((500.0, -20.0, 0.0), (500.0, 320.0, 0.0)), line((800.0, -20.0, 0.0), (800.0, 320.0, 0.0))]).unwrap();
    let lean = |y: f64| (y / 300.0 * 30.0f64).to_radians().tan();
    let top = |y: f64| (700.0 + 100.0 * lean(y), y, 100.0);
    let bot = |y: f64| (700.0 - 50.0 * lean(y), y, -50.0);
    let wall = surfcore::surfaces::skin(&[
        NurbsCurve::bezier(vec![v(top(0.0).0, 0.0, 100.0), v(top(150.0).0, 150.0, 100.0), v(top(300.0).0, 300.0, 100.0)]).unwrap(),
        NurbsCurve::bezier(vec![v(bot(0.0).0, 0.0, -50.0), v(bot(150.0).0, 150.0, -50.0), v(bot(300.0).0, 300.0, -50.0)]).unwrap(),
    ]).unwrap();
    let mut found = None;
    for sa in [1.0, -1.0] { for sb in [1.0, -1.0] {
        let Ok((f, _, _, r)) = fillet_width(&floor, &wall, FilletWidth::Chord(10.0), &Section::Circular, sa, sb, 0.0) else { continue };
        let m = f.point(0.5, 0.5);
        if m.x < 700.0 && m.z > 0.0 {
            found = Some((f, r));
        }
    }}
    let (f, r) = found.expect("no fillet in the corner");
    // each section's own chord: the contact on the wall edge to the nearest point of the floor edge (the
    // two edges are cut at different ends, so equal parameters are not the same section)
    let floor_edge: Vec<Vec3> = (0..=4000).map(|k| f.point(0.0, k as f64 / 4000.0)).collect();
    let mut worst: f64 = 0.0;
    for k in 1..20 {
        let b = f.point(1.0, k as f64 / 20.0);
        let chord = floor_edge.iter().map(|p| p.distance(b)).fold(f64::MAX, f64::min);
        worst = worst.max((chord - 10.0).abs());
    }
    assert!(worst < 0.01, "chord off by {worst}");
    assert!(r.0 < 7.2 && r.1 > 9.0, "radii {r:?}");
}

/// Alias 2027.1 (2026-12-11, alias_check/FILLET_THEO_2027.md): the G1 Tangent section under Arc (Chord), Tangent
/// Length 10, planar corners of 90, 60 and 120 degrees; inner CVs in the oblique frame of the tangent lines.
#[test]
fn arc_g1_shape_matches_alias() {
    let cases: [(f64, f64, [(f64, f64); 2]); 6] = [
        (90.0, 0.5, [(0.57348, 0.0), (0.28151, 0.13072)]),
        (90.0, 1.0, [(0.669797, 0.0), (0.36842, 0.134931)]),
        (90.0, 0.3, [(0.517141, 0.0), (0.230682, 0.128252)]),
        (60.0, 0.5, [(0.64843, 0.0), (0.34459, 0.16881)]),
        (120.0, 0.5, [(0.529878, 0.0), (0.244499, 0.108785)]),
        (120.0, 1.0, [(0.628978, 0.0), (0.328682, 0.114472)]),
    ];
    for (deg, form, want) in cases {
        let sh = surfcore::build::arc_g1_shape(form, deg.to_radians());
        assert_eq!(sh.len(), 6);
        for (k, w) in want.iter().enumerate() {
            let g = sh[k + 1];
            assert!((g.0 - w.0).abs() < 3e-5 && (g.1 - w.1).abs() < 3e-5, "{deg} {form} cv {}: {:?} vs {:?}", k + 1, g, w);
            let m = sh[4 - k];  // symmetric
            assert!((m.0 - g.1).abs() < 1e-9 && (m.1 - g.0).abs() < 1e-9);
        }
    }
}

/// Alias 2027.1 (alias_check/FILLET_THEO_2027.md): the G1 Circular section under Build Theoretical, 90 degrees.
#[test]
fn arc_circular_shape_matches_alias() {
    let sh = surfcore::build::arc_circular_shape(90f64.to_radians());
    for (g, w) in sh.iter().zip([(1.0, 0.0), (0.66863, 0.0), (0.36863, 0.13431), (0.13431, 0.36863), (0.0, 0.66863), (0.0, 1.0)]) {
        assert!((g.0 - w.0).abs() < 1e-5 && (g.1 - w.1).abs() < 1e-5, "{:?} vs {:?}", g, w);
    }
}
