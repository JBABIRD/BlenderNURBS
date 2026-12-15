// SPDX-License-Identifier: Apache-2.0
//! IGES 118 (ruled surface) and 108 (plane) read as exact NURBS (data_ruled.igs, written by dev/make_iges_ruled.py).

use surfcore::iges_read::read_iges;
use surfcore::vec3::Vec3;

fn load() -> surfcore::iges_read::IgesModel {
    let p = format!("{}/tests/data_ruled.igs", env!("CARGO_MANIFEST_DIR"));
    read_iges(&std::fs::read_to_string(p).unwrap()).unwrap()
}

fn lerp(a: Vec3, b: Vec3, t: f64) -> Vec3 {
    a * (1.0 - t) + b * t
}

#[test]
fn ruled_and_planes() {
    let m = load();
    assert!(m.warnings.is_empty(), "{:?}", m.warnings);
    let names: Vec<&str> = m.faces.iter().map(|f| f.label.as_str()).collect();
    assert_eq!(names, ["PLANET", "RULED1", "RULED2", "RULEDARC", "PLANEB"]);
    assert!(m.curves.is_empty(), "the rails and boundaries are dependent: {:?}", m.curves.len());
    let face = |n: &str| m.faces.iter().find(|f| f.label == n).unwrap();
    // RULED1: (1 - v) L1(u) + v L2(u), u, v in 0..1 (the file's parameters)
    let (p0, p1) = (Vec3::new(0.0, 0.0, 0.0), Vec3::new(100.0, 0.0, 0.0));
    let (q0, q1) = (Vec3::new(0.0, 50.0, 20.0), Vec3::new(100.0, 50.0, 0.0));
    let s = &face("RULED1").surface;
    assert_eq!((s.domain_u(), s.domain_v()), ((0.0, 1.0), (0.0, 1.0)));
    for &(u, v) in &[(0.0, 0.0), (0.3, 0.7), (1.0, 1.0), (0.5, 0.25)] {
        let want = lerp(lerp(p0, p1, u), lerp(q0, q1, u), v);
        assert!(s.point(u, v).distance(want) < 1e-12, "RULED1 at {u} {v}");
    }
    // RULED2: DIRFLG 1, L1's start joined to L3's end
    let (r0, r1) = (Vec3::new(100.0, -50.0, 0.0), Vec3::new(0.0, -50.0, 10.0));
    let s = &face("RULED2").surface;
    for &(u, v) in &[(0.0, 1.0), (0.4, 0.6), (1.0, 1.0)] {
        let want = lerp(lerp(p0, p1, u), lerp(r1, r0, u), v);
        assert!(s.point(u, v).distance(want) < 1e-12, "RULED2 at {u} {v}");
    }
    // RULEDARC: a quarter cylinder r 30, z 0..40, exact (no arc length warning: the arcs match)
    let s = &face("RULEDARC").surface;
    for k in 0..=20 {
        for j in 0..=4 {
            let p = s.point(k as f64 / 20.0, j as f64 / 4.0);
            assert!(((p.x * p.x + p.y * p.y).sqrt() - 30.0).abs() < 1e-9 && p.x > -1e-9 && p.y > -1e-9);
            assert!((p.z - 40.0 * j as f64 / 4.0).abs() < 1e-9);
        }
    }
    // PLANEB: z = 5, trimmed to the circle r 10 about (200, 0)
    let f = face("PLANEB");
    assert_eq!(f.loops.len(), 1);
    for &(u, v) in &f.loops[0] {
        let p = f.surface.point(u, v);
        assert!((p.z - 5.0).abs() < 1e-9 && (((p.x - 200.0).powi(2) + p.y * p.y).sqrt() - 10.0).abs() < 1e-6, "{p:?}");
    }
    assert!(f.loops[0].len() > 20);
    // PLANET: x = 300, trimmed to the 20 mm square of four lines (a 102 as the 142's model curve)
    let f = face("PLANET");
    assert!(!f.natural);
    let corners = [(0.0, 0.0), (20.0, 0.0), (20.0, 20.0), (0.0, 20.0)];
    let pts: Vec<Vec3> = f.loops[0].iter().map(|&(u, v)| f.surface.point(u, v)).collect();
    assert!(pts.iter().all(|p| (p.x - 300.0).abs() < 1e-9 && p.y > -1e-9 && p.y < 20.0 + 1e-9 && p.z > -1e-9 && p.z < 20.0 + 1e-9));
    for (y, z) in corners {
        assert!(pts.iter().any(|p| (p.y - y).abs() < 1e-9 && (p.z - z).abs() < 1e-9), "corner {y} {z}");
    }
}

#[test]
fn analytic_brep_faces() {
    // data_analytic.igs (dev/make_iges_analytic.py): B-rep faces on 196, 192, 194, 198, 190
    let p = format!("{}/tests/data_analytic.igs", env!("CARGO_MANIFEST_DIR"));
    let m = read_iges(&std::fs::read_to_string(p).unwrap()).unwrap();
    assert!(m.warnings.is_empty(), "{:?}", m.warnings);
    assert_eq!(m.faces.len(), 5);
    assert_eq!(m.shells.len(), 1);
    assert!(m.curves.is_empty());
    let eqs: [(&str, fn(Vec3) -> f64); 5] = [
        ("SPHERE", |p| (p.norm2().sqrt() - 10.0).abs()),
        ("CYL", |p| (((p.x - 50.0).powi(2) + p.y * p.y).sqrt() - 10.0).abs()),
        ("CONE", |p| (((p.x - 150.0).powi(2) + p.y * p.y).sqrt() - (10.0 + p.z * 20f64.to_radians().tan())).abs()),
        ("TORUS", |p| ((((p.x - 100.0).powi(2) + p.y * p.y).sqrt() - 20.0).hypot(p.z) - 5.0).abs()),
        ("PLANE", |p| p.z.abs()),
    ];
    for (f, (name, eq)) in m.faces.iter().zip(eqs) {
        assert!(!f.natural, "{name}");
        let s = &f.surface;
        let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
        for i in 0..=12 {
            for j in 0..=12 {
                let q = s.point(u0 + (u1 - u0) * i as f64 / 12.0, v0 + (v1 - v0) * j as f64 / 12.0);
                assert!(eq(q) < 1e-9, "{name} off its surface: {q:?}");
            }
        }
        // the loop runs on the edges: the loop's points lie on the surface where the edges are
        for &(u, v) in &f.loops[0] {
            assert!(u >= u0 - 1e-9 && u <= u1 + 1e-9 && v >= v0 - 1e-9 && v <= v1 + 1e-9, "{name} loop outside");
        }
        assert!(f.loops[0].len() >= 8, "{name}: {}", f.loops[0].len());
    }
    let face = |n: &str| m.faces.iter().find(|f| f.label == n).unwrap();
    // the sphere face is the north cap: up to the pole, down to (about) latitude 45
    let s = &face("SPHERE").surface;
    let (v0, v1) = s.domain_v();
    let (u0, u1) = s.domain_u();
    let top = s.point((u0 + u1) / 2.0, v1);
    let bot = s.point((u0 + u1) / 2.0, v0);
    assert!((top.z - 10.0).abs() < 1e-9, "{top:?}");
    assert!(bot.z > 6.5 && bot.z < 7.08, "{bot:?}");
    // the loop: the circle at latitude 45 across the patch, closed along the pole edge (counter-clockwise)
    cap_loop(s, &face("SPHERE").loops[0], 50f64.sqrt(), true);
    // the half cylinder's patch spans about 180 degrees, not the full turn
    let c = &face("CYL").surface;
    let (a, b) = (c.point(c.domain_u().0, 0.0), c.point(c.domain_u().1, 0.0));
    assert!(a.y < 0.0 && b.y < 0.0 && a.y > -1.5 && b.y > -1.5, "{a:?} {b:?}");
}

#[test]
fn step_spheres_and_tori() {
    // data_sphere.stp: a north cap, a south cap (its loop turned round) and a torus quarter patch
    let m = surfcore::step_read::read_step(include_str!("data_sphere.stp")).unwrap();
    assert!(m.warnings.is_empty(), "{:?}", m.warnings);
    assert_eq!(m.faces.len(), 5);
    let face = |n: &str| m.faces.iter().find(|f| f.label == n).unwrap_or_else(|| panic!("{n} missing"));
    let check = |n: &str, eq: &dyn Fn(Vec3) -> f64| {
        let s = &face(n).surface;
        let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
        for i in 0..=12 {
            for j in 0..=12 {
                let q = s.point(u0 + (u1 - u0) * i as f64 / 12.0, v0 + (v1 - v0) * j as f64 / 12.0);
                assert!(eq(q) < 1e-9, "{n} off: {q:?}");
            }
        }
    };
    check("NORTH", &|p| (p.norm2().sqrt() - 10.0).abs());
    check("SOUTH", &|p| ((p - Vec3::new(30.0, 0.0, 0.0)).norm2().sqrt() - 10.0).abs());
    check("TORUS", &|p| ((((p.x - 100.0).powi(2) + p.y * p.y).sqrt() - 20.0).hypot(p.z) - 5.0).abs());
    let zs = |n: &str| {
        let s = &face(n).surface;
        let (u0, u1) = s.domain_u();
        let (v0, v1) = s.domain_v();
        (s.point((u0 + u1) / 2.0, v0).z, s.point((u0 + u1) / 2.0, v1).z)
    };
    let (a, b) = zs("NORTH");
    assert!(a > 6.5 && a < 7.08 && (b - 10.0).abs() < 1e-9, "north cap {a} {b}");
    let (a, b) = zs("SOUTH");
    assert!((a + 10.0).abs() < 1e-9 && b < -6.5 && b > -7.08, "south cap {a} {b}");
    // the cap loops: latitude +-45 degrees across the patch, closed along the pole edge
    cap_loop(&face("NORTH").surface, &face("NORTH").loops[0], 50f64.sqrt(), true);
    cap_loop(&face("SOUTH").surface, &face("SOUTH").loops[0], -(50f64.sqrt()), false);
    // full cylinders: one loop round the whole patch between z 0 and 20 (the band's two circles joined along the
    // seam, the seam edge's sides on either end), counter-clockwise
    for (n, cx) in [("BAND", 60.0), ("SEAMCYL", 90.0)] {
        let f = face(n);
        assert_eq!(f.loops.len(), 1, "{n}");
        let s = &f.surface;
        let ((u0, u1), _) = (s.domain_u(), s.domain_v());
        let mut a = 0.0;
        let l = &f.loops[0];
        for k in 0..l.len() {
            let (p, q) = (l[k], l[(k + 1) % l.len()]);
            a += p.0 * q.1 - q.0 * p.1;
            let m = s.point(p.0, p.1);
            assert!(((m.x - cx).hypot(m.y) - 10.0).abs() < 1e-9 && m.z > -1e-6 && m.z < 20.0 + 1e-6);
        }
        a /= 2.0;
        // v of z 0 and z 20 on the patch
        let (z0, z1) = (s.point(u0, s.domain_v().0).z, s.point(u0, s.domain_v().1).z);
        let (va, vb) = ((0.0 - z0) / (z1 - z0), (20.0 - z0) / (z1 - z0));
        let band = (u1 - u0) * (vb - va) * (s.domain_v().1 - s.domain_v().0);
        assert!((a - band).abs() < 1e-3 * band, "{n}: loop area {a}, band {band}");
    }
    // the torus patch: about a quarter in both angles
    let t = face("TORUS");
    for &(u, v) in &t.loops[0] {
        let p = t.surface.point(u, v);
        assert!(p.x > 99.9 && p.y > -0.1 && p.z > -0.1, "{p:?}");
    }
}

/// A sphere cap's trim loop: points on the circle at height z (relative to the centre) or on the pole edge of the
/// patch, counter-clockwise in (u, v), enclosing the whole band between the circle and the pole.
fn cap_loop(s: &surfcore::surface::NurbsSurface, l: &[(f64, f64)], z: f64, north: bool) {
    let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
    let pole = if north { v1 } else { v0 };
    let c = s.point((u0 + u1) / 2.0, pole) - Vec3::new(0.0, 0.0, if north { 10.0 } else { -10.0 });
    let mut on_circle = 0;
    for &(u, v) in l {
        let p = s.point(u, v);
        if (v - pole).abs() > 1e-12 {
            assert!((p.z - c.z - z).abs() < 1e-6, "{p:?}");
            on_circle += 1;
        }
    }
    assert!(on_circle >= 8);
    let mut a = 0.0;
    for k in 0..l.len() {
        let (p, q) = (l[k], l[(k + 1) % l.len()]);
        a += p.0 * q.1 - q.0 * p.1;
    }
    a /= 2.0;
    let vc = l.iter().map(|p| p.1).filter(|v| (v - pole).abs() > 1e-12).sum::<f64>() / on_circle as f64;
    let band = (u1 - u0) * (pole - vc).abs();
    assert!((a - band).abs() < 1e-3 * band, "loop area {a}, band {band}");
}

#[test]
fn step_swept_and_colours() {
    // data_swept.stp: a line turned about z (quarter cylinder), a B-spline line turned a full turn (a frustum band),
    // a circle moved along z (half cylinder); colours on a face and through a surface model's shell
    let m = surfcore::step_read::read_step(include_str!("data_swept.stp")).unwrap();
    assert!(m.warnings.is_empty(), "{:?}", m.warnings);
    assert_eq!(m.faces.len(), 5);
    let face = |n: &str| m.faces.iter().find(|f| f.label == n).unwrap_or_else(|| panic!("{n} missing"));
    let near = |n: &str, eq: &dyn Fn(Vec3) -> f64, tol: f64| {
        let s = &face(n).surface;
        let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
        let mut worst = 0.0f64;
        for i in 0..=40 {
            for j in 0..=40 {
                worst = worst.max(eq(s.point(u0 + (u1 - u0) * i as f64 / 40.0, v0 + (v1 - v0) * j as f64 / 40.0)));
            }
        }
        assert!(worst < tol, "{n}: {worst}");
        for &(u, v) in &face(n).loops[0] {
            assert!(eq(s.point(u, v)) < tol);
        }
    };
    // offset surfaces: fitted within 0.01
    near("OFFCYL", &|p| (p.x.hypot(p.y - 100.0) - 12.0).abs(), 0.01);
    near("OFFBS", &|p| (p.z - 5.0).abs(), 1e-9);
    let on = |n: &str, eq: &dyn Fn(Vec3) -> f64| {
        let f = face(n);
        let s = &f.surface;
        let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
        for i in 0..=12 {
            for j in 0..=12 {
                let q = s.point(u0 + (u1 - u0) * i as f64 / 12.0, v0 + (v1 - v0) * j as f64 / 12.0);
                assert!(eq(q) < 1e-9, "{n} off: {q:?}");
            }
        }
        // the loop's area in the model: the displayed face (fan of the loop over the surface is not needed: the
        // loop's points lie on the surface's edges)
        assert!(f.loops[0].len() >= 8, "{n}");
    };
    on("REVLINE", &|p| (p.x.hypot(p.y) - 10.0).abs());
    on("FRUSTUM", &|p| ((p.x - 40.0).hypot(p.y) - (10.0 + p.z)).abs());
    on("EXTCIRC", &|p| (p.x.hypot(p.y - 50.0) - 5.0).abs());
    // the quarter cylinder is a quarter, not the full turn
    let s = &face("REVLINE").surface;
    let a = s.point(s.domain_u().0, s.domain_v().0);
    let b = s.point(s.domain_u().1, s.domain_v().0);
    assert!(a.y < 0.0 && a.y > -1.0 && b.x < 0.0 && b.x > -1.0, "{a:?} {b:?}");
    // the frustum band: one loop round the whole patch between its two circles (z 0 and 10)
    let f = face("FRUSTUM");
    assert_eq!(f.loops.len(), 1);
    let zs: Vec<f64> = f.loops[0].iter().map(|&(u, v)| f.surface.point(u, v).z).collect();
    assert!(zs.iter().all(|z| *z > -1e-6 && *z < 10.0 + 1e-6));
    assert!(zs.iter().filter(|z| z.abs() < 1e-6).count() >= 8 && zs.iter().filter(|z| (*z - 10.0).abs() < 1e-6).count() >= 8);
    let l = &f.loops[0];
    let mut area = 0.0;
    for k in 0..l.len() {
        let (p, q) = (l[k], l[(k + 1) % l.len()]);
        area += p.0 * q.1 - q.0 * p.1;
    }
    assert!(area > 0.0, "counter-clockwise");
    assert_eq!(face("REVLINE").color, Some([1.0, 0.0, 0.0]));
    assert_eq!(face("FRUSTUM").color, Some([0.0, 0.0, 1.0]));
    assert_eq!(face("EXTCIRC").color, Some([0.0, 0.0, 1.0]));
}

#[test]
fn step_assembly_placements() {
    // data_assembly.stp: one part (a 10 x 10 square) placed by two ITEM_DEFINED_TRANSFORMATIONs (items in either
    // order) and a MAPPED_ITEM: x + 100; turned 90 degrees about z at (0, 200, 0); z + 50
    let m = surfcore::step_read::read_step(include_str!("data_assembly.stp")).unwrap();
    assert!(m.warnings.is_empty(), "{:?}", m.warnings);
    assert_eq!(m.faces.len(), 3);
    let mut boxes: Vec<[f64; 6]> = m
        .faces
        .iter()
        .map(|f| {
            let pts: Vec<Vec3> = f.loops[0].iter().map(|&(u, v)| f.surface.point(u, v)).collect();
            let r = |g: fn(&Vec3) -> f64, lo: bool| {
                let it = pts.iter().map(g);
                let v = if lo { it.fold(f64::MAX, f64::min) } else { it.fold(f64::MIN, f64::max) };
                (v * 1e6).round() / 1e6
            };
            [r(|p| p.x, true), r(|p| p.x, false), r(|p| p.y, true), r(|p| p.y, false), r(|p| p.z, true), r(|p| p.z, false)]
        })
        .collect();
    boxes.sort_by(|a, b| a.partial_cmp(b).unwrap());
    assert_eq!(
        boxes,
        vec![[-10.0, 0.0, 200.0, 210.0, 0.0, 0.0], [0.0, 10.0, 0.0, 10.0, 50.0, 50.0], [100.0, 110.0, 0.0, 10.0, 0.0, 0.0]]
    );
    // one group per instance: the usage's id ('Panel-1' as Panel_1), else the part representation's name
    let mut names: Vec<&str> = m.groups.iter().map(|g| g.0.as_str()).collect();
    names.sort();
    assert_eq!(names, ["Panel_1", "part", "part#2"]);
    assert!(m.groups.iter().all(|g| g.1.len() == 1) && m.group_parents.iter().all(|p| p.is_none()));
    let des: std::collections::HashSet<usize> = m.faces.iter().map(|f| f.meta.de).collect();
    assert_eq!(des.len(), 3);
    assert!(m.groups.iter().all(|g| des.contains(&g.1[0])));
    // an open shell (a surface model) is not a shell
    assert!(m.shells.is_empty());
}

#[test]
fn iges_conics_general_and_spline112() {
    // data_spline.igs (dev/make_iges_spline.py): conics turned and moved out of IGES' standard position, a 112
    let p = format!("{}/tests/data_spline.igs", env!("CARGO_MANIFEST_DIR"));
    let m = read_iges(&std::fs::read_to_string(p).unwrap()).unwrap();
    assert!(m.warnings.is_empty(), "{:?}", m.warnings);
    let mut names: Vec<&str> = m.curves.iter().map(|c| c.label.as_str()).collect();
    names.sort();
    assert_eq!(names, ["ELLROT", "HYPROT", "PARAROT", "SPL112"]);
    assert_eq!(m.curves.len(), 4);
    let curve = |n: &str| &m.curves.iter().find(|c| c.label == n).unwrap().curve;
    // in the conic's own frame: (x', y') = R(-th) (p - centre)
    let local = |p: Vec3, th: f64, cx: f64, cy: f64| {
        let (c, s) = (th.to_radians().cos(), th.to_radians().sin());
        let (x, y) = (p.x - cx, p.y - cy);
        (c * x + s * y, -s * x + c * y)
    };
    let check = |n: &str, f: &dyn Fn(Vec3) -> f64, a: Vec3, b: Vec3| {
        let c = curve(n);
        let (t0, t1) = c.domain();
        for k in 0..=100 {
            let q = c.point(t0 + (t1 - t0) * k as f64 / 100.0);
            assert!(f(q) < 1e-9, "{n} off at {k}: {q:?} {}", f(q));
        }
        assert!(c.point(t0).distance(a) < 1e-9 && c.point(t1).distance(b) < 1e-9, "{n} ends {:?} {:?}", c.point(t0), c.point(t1));
    };
    let fr = |xp: f64, yp: f64, th: f64, cx: f64, cy: f64, z: f64| {
        let (c, s) = (th.to_radians().cos(), th.to_radians().sin());
        Vec3::new(cx + c * xp - s * yp, cy + s * xp + c * yp, z)
    };
    check("ELLROT", &|q| { let (x, y) = local(q, 30.0, 3.0, 4.0); (x * x / 25.0 + y * y / 4.0 - 1.0).abs() * 5.0 + (q.z - 2.0).abs() },
          fr(5.0, 0.0, 30.0, 3.0, 4.0, 2.0), fr(0.0, 2.0, 30.0, 3.0, 4.0, 2.0));
    check("PARAROT", &|q| { let (x, y) = local(q, -40.0, 10.0, -5.0); (y - x * x / 4.0).abs() + q.z.abs() },
          fr(-2.0, 1.0, -40.0, 10.0, -5.0, 0.0), fr(3.0, 2.25, -40.0, 10.0, -5.0, 0.0));
    let hx = |y: f64| 2.0 * (1.0 + y * y / 9.0).sqrt();
    check("HYPROT", &|q| { let (x, y) = local(q, 15.0, -20.0, 0.0); (x * x / 4.0 - y * y / 9.0 - 1.0).abs() + q.z.abs() + if x > 0.0 { 0.0 } else { 1.0 } },
          fr(hx(-3.0), -3.0, 15.0, -20.0, 0.0, 0.0), fr(hx(6.0), 6.0, 15.0, -20.0, 0.0, 0.0));
    // the 112: its polynomials at the file's parameter
    let c = curve("SPL112");
    assert_eq!(c.domain(), (0.0, 5.0));
    let seg = |u: f64| {
        if u <= 2.0 {
            Vec3::new(1.0 + u, u * u, 0.5 * u * u * u)
        } else {
            let s = u - 2.0;
            Vec3::new(3.0 + s + 0.1 * s * s * s, 4.0 + 4.0 * s + s * s, 4.0 + 6.0 * s + 3.0 * s * s - 0.2 * s * s * s)
        }
    };
    for k in 0..=50 {
        let u = 5.0 * k as f64 / 50.0;
        assert!(c.point(u).distance(seg(u)) < 1e-12, "112 at {u}: {:?} {:?}", c.point(u), seg(u));
    }
}

#[test]
fn step_rings_split_off_the_seam() {
    // data_ring.stp: closed B-spline rings split into two edges at a vertex off their parameter seam (as in a real
    // car file: the edges came out as the short way back, and the face's loop had no area); one face runs them with
    // the curve, one against it
    let m = surfcore::step_read::read_step(include_str!("data_ring.stp")).unwrap();
    assert!(m.warnings.is_empty(), "{:?}", m.warnings);
    // BAND: the rings as two full-turn loops, paired into one band loop
    assert_eq!(m.faces.len(), 4);
    assert_eq!(m.faces[2].loops.len(), 1);
    for f in &m.faces[..3] {
        let l = &f.loops[0];
        let mut a = 0.0;
        for k in 0..l.len() {
            let (p, q) = (l[k], l[(k + 1) % l.len()]);
            a += p.0 * q.1 - q.0 * p.1;
        }
        // the whole band: u 0..4, v 0..1
        assert!((a.abs() / 2.0 - 4.0).abs() < 1e-6, "{}: loop area {}", f.label, a / 2.0);
    }
    // FLAT: an open edge curve whose last sample rounds past its end parameter: it stays at the end (the whole patch)
    let f = &m.faces[3];
    assert_eq!(f.label, "FLAT");
    let l = &f.loops[0];
    let a: f64 = (0..l.len()).map(|k| { let (p, q) = (l[k], l[(k + 1) % l.len()]); p.0 * q.1 - q.0 * p.1 }).sum::<f64>() / 2.0;
    assert!((a - 1.0).abs() < 1e-9, "FLAT: loop area {a} {l:?}");
}

#[test]
fn iges_brep_on_a_closed_surface() {
    // data_seam.igs (dev/make_iges_seam.py): B-rep faces on a cylinder that closes on itself (v once round, the seam
    // at angle 0), loops from the model curves projected (no parameter-space curves, as Inventor's B-rep files)
    let p = format!("{}/tests/data_seam.igs", env!("CARGO_MANIFEST_DIR"));
    let m = read_iges(&std::fs::read_to_string(p).unwrap()).unwrap();
    assert!(m.warnings.is_empty(), "{:?}", m.warnings);
    let area = |l: &Vec<(f64, f64)>| (0..l.len()).map(|k| { let (p, q) = (l[k], l[(k + 1) % l.len()]); p.0 * q.1 - q.0 * p.1 }).sum::<f64>().abs() / 2.0;
    let face = |n: &str| m.faces.iter().find(|f| f.label == n).unwrap();
    let tau = std::f64::consts::TAU;
    // the v of angle 30 degrees on the surface (its first quarter)
    let s = &face("SEAMX").surface;
    let (mut a, mut b) = (0.0, tau / 4.0);
    for _ in 0..100 {
        let m = (a + b) / 2.0;
        let q = s.point(5.0, m);
        if q.y.atan2(q.x) < 30f64.to_radians() { a = m } else { b = m }
    }
    let v30 = (a + b) / 2.0;
    // across the seam: two parts, each in the domain, angles 0 .. 30 and -30 .. 0 (before: one loop clamped
    // round the other way, the 300 degrees the face does not cover)
    let f = face("SEAMX");
    assert_eq!(f.loops.len(), 2, "{:?}", f.loops.iter().map(area).collect::<Vec<_>>());
    for l in &f.loops {
        assert!(l.iter().all(|p| (0.0..=tau).contains(&p.1) && (2.0 - 1e-9..=8.0 + 1e-9).contains(&p.0)));
        assert!((area(l) - 6.0 * v30).abs() < 1e-3, "SEAMX part {} expected {}", area(l), 6.0 * v30);
    }
    // a band between two full circles with the seam line up and down
    let f = face("BAND");
    let tot: f64 = f.loops.iter().map(area).sum();
    assert!((tot - 4.0 * tau).abs() < 1e-6, "BAND {tot}");
    // a loop of the seam line up and down encloses nothing: the whole surface (before: no area)
    let f = face("WHOLE");
    assert_eq!(f.loops.len(), 1);
    assert!((area(&f.loops[0]) - 10.0 * tau).abs() < 1e-6, "WHOLE {}", area(&f.loops[0]));
}
