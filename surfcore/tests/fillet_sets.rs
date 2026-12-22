// SPDX-License-Identifier: Apache-2.0
//! Surface Fillet between surface sets: sections G1 / G2 / G3, explicit control, surface types.
use surfcore::build::{curvature_shape, Section};
use surfcore::curve::NurbsCurve;
use surfcore::fillet_sets::{fillet_sets, FilletOptions, FilletPiece, FilletSurfaceType};
use surfcore::surface::NurbsSurface;
use surfcore::vec3::Vec3;

fn v(x: f64, y: f64, z: f64) -> Vec3 {
    Vec3::new(x, y, z)
}

fn line(a: Vec3, b: Vec3) -> NurbsCurve {
    NurbsCurve::bezier(vec![a, b]).unwrap()
}

/// Floor z = 0 between x 500 and 800, y from y0 to y1.
fn floor(y0: f64, y1: f64) -> NurbsSurface {
    surfcore::surfaces::skin(&[line(v(500.0, y0, 0.0), v(500.0, y1, 0.0)), line(v(800.0, y0, 0.0), v(800.0, y1, 0.0))]).unwrap()
}

/// Wall x = 700 between z -50 and 100, y from y0 to y1.
fn wall(y0: f64, y1: f64) -> NurbsSurface {
    surfcore::surfaces::skin(&[line(v(700.0, y0, 100.0), v(700.0, y1, 100.0)), line(v(700.0, y0, -50.0), v(700.0, y1, -50.0))]).unwrap()
}

/// A valley floor z = h ((x - 650) / 150)^2, y from 0 to 300 (curvature 2 h / 150^2 at x = 650).
fn valley(h: f64) -> NurbsSurface {
    let mut pts = Vec::new();
    for (x, z) in [(500.0, h), (650.0, -h), (800.0, h)] {
        for y in [0.0, 300.0] {
            pts.push(v(x, y, z));
        }
    }
    NurbsSurface::bezier(3, 2, pts).unwrap()
}

fn all_points(ps: &[FilletPiece]) -> Vec<Vec3> {
    ps.iter().flat_map(|p| p.surface.points.clone()).collect()
}

/// The fillet in the corner x < 700 above the floor, whatever the input normals.
fn corner(a: &[NurbsSurface], b: &[NurbsSurface], o: &FilletOptions) -> Vec<FilletPiece> {
    for sa in [1.0, -1.0] {
        for sb in [1.0, -1.0] {
            let Ok(ps) = fillet_sets(a, b, &vec![sa; a.len()], &vec![sb; b.len()], o) else { continue };
            let pts = all_points(&ps);
            if pts.iter().all(|p| p.x <= 700.0 + 1e-3 && p.z >= -1e-3) && pts.iter().any(|p| p.z > 1.0) {
                return ps;
            }
        }
    }
    panic!("no fillet in the corner");
}

fn bbox(pts: &[Vec3]) -> (Vec3, Vec3) {
    let lo = pts.iter().fold(v(f64::MAX, f64::MAX, f64::MAX), |a, p| v(a.x.min(p.x), a.y.min(p.y), a.z.min(p.z)));
    let hi = pts.iter().fold(v(f64::MIN, f64::MIN, f64::MIN), |a, p| v(a.x.max(p.x), a.y.max(p.y), a.z.max(p.z)));
    (lo, hi)
}

#[test]
fn one_pair_g1_tangent_as_alias() {
    // Alias 2027 default Surface Fillet (G1 Tangent, center radius 5, form 0.5) on the 90 degree
    // corner: contacts 7.4359 from the corner (alias_check/FILLET_2027.md)
    let o = FilletOptions { section: Section::G1Tangent { form: 0.5 }, radius: 5.0, center: true, ..Default::default() };
    let ps = corner(&[floor(0.0, 300.0)], &[wall(0.0, 300.0)], &o);
    assert_eq!(ps.len(), 1);
    let (lo, hi) = bbox(&ps[0].surface.points);
    assert!((lo.x - 692.5641).abs() < 2e-3 && (hi.z - 7.4359).abs() < 2e-3, "{lo:?} {hi:?}");
    assert!(lo.y.abs() < 1e-6 && (hi.y - 300.0).abs() < 1e-6, "ends at the surface edges: {lo:?} {hi:?}");
    assert_eq!((ps[0].surface.degree_u, ps[0].surface.degree_v), (5, 5));
}

#[test]
fn g2_section_as_alias_on_a_planar_corner() {
    // Alias' G2 Curvature section (Symmetric Fillet, alias_check/SYMMETRIC_FILLET_2027.md): 90 degree
    // corner, contacts 7 from the corner, form 0.5: the inner CVs 3.6723 and 1.1765 from the corner
    let sh = curvature_shape(0.5, 2, std::f64::consts::FRAC_PI_2);
    assert!((sh[1].0 * 7.0 - 3.6723).abs() < 2e-4 && (sh[2].0 * 7.0 - 1.1765).abs() < 2e-4, "{sh:?}");
    let o = FilletOptions { section: Section::Curvature { form: 0.5, m: 2, match_a: true, match_b: true }, radius: 7.0, ..Default::default() };
    let ps = corner(&[floor(0.0, 300.0)], &[wall(0.0, 300.0)], &o);
    let s = &ps[0].surface;
    assert_eq!((s.degree_u, s.degree_v, s.count_u), (5, 5, 6));
    // the section in the middle: CVs (across) on the floor's and the wall's tangent lines
    let j = s.count_v / 2;
    let col: Vec<Vec3> = (0..s.count_u).map(|i| s.cp(i, j)).collect();
    let floor_side = if col[0].z.abs() < 1e-6 { col.clone() } else { col.iter().rev().copied().collect() };
    assert!((floor_side[0].x - 693.0).abs() < 1e-3 && floor_side[1].z.abs() < 1e-3 && floor_side[2].z.abs() < 1e-3, "{floor_side:?}");
    assert!((floor_side[1].x - (700.0 - 3.6723)).abs() < 2e-3 && (floor_side[2].x - (700.0 - 1.1765)).abs() < 2e-3, "{floor_side:?}");
}

/// Curvature of the section (across, u) at its floor end, and of the floor's section in the same
/// plane, in the middle of the fillet.
fn curvatures(s: &NurbsSurface, h: f64) -> (f64, f64, f64) {
    let vm = 0.5;
    let p0 = s.point(0.0, vm);
    let (end, other) = if (p0.x - 700.0).abs() > 1e-3 { (0.0, 1.0) } else { (1.0, 0.0) };
    let _ = other;
    let d = s.derivatives(end, vm, 3);
    let (c1, c2) = (d[1][0], d[2][0]);
    let k_sec = c1.cross(c2).norm() / c1.norm().powi(3);
    // the floor z = h ((x - 650) / 150)^2 in the xz plane
    let x = s.point(end, vm).x;
    let a = h / (150.0 * 150.0);
    let zp = 2.0 * a * (x - 650.0);
    let k_floor = 2.0 * a / (1.0 + zp * zp).powf(1.5);
    // curvature derivative of the section by arc length, by finite differences
    let k_at = |u: f64| {
        let d = s.derivatives(u, vm, 2);
        d[1][0].cross(d[2][0]).norm() / d[1][0].norm().powi(3)
    };
    // forward differences by arc length, Richardson-extrapolated (error O(h^2))
    let du = 1e-3 * if end == 0.0 { 1.0 } else { -1.0 };
    let fd = |h: f64| {
        let ds = (1..=8).map(|m| s.point(end + h * m as f64 / 8.0, vm).distance(s.point(end + h * (m - 1) as f64 / 8.0, vm))).sum::<f64>();
        (k_at(end + h) - k_sec) / ds
    };
    let dk = 2.0 * fd(du) - fd(2.0 * du);
    (k_sec, k_floor, dk)
}

#[test]
fn g2_and_g3_are_curvature_continuous_on_a_curved_floor() {
    let h = 22.5; // floor curvature 0.002 at the valley bottom
    for (m, deg) in [(2usize, 5usize), (3, 7)] {
        let o = FilletOptions { section: Section::Curvature { form: 0.5, m, match_a: true, match_b: true }, radius: 10.0, ..Default::default() };
        let ps = corner(&[valley(h)], &[wall(0.0, 300.0)], &o);
        let s = &ps[0].surface;
        assert_eq!(s.degree_u, deg);
        let (k_sec, k_floor, dk) = curvatures(s, h);
        assert!((k_sec - k_floor).abs() < 0.02 * k_floor, "m {m}: section {k_sec}, floor {k_floor}");
        // curvature derivative of the floor along +x by arc length at the contact
        let x = s.point(if (s.point(0.0, 0.5).x - 700.0).abs() > 1e-3 { 0.0 } else { 1.0 }, 0.5).x;
        let a2 = h / (150.0 * 150.0);
        let kf = |x: f64| { let zp = 2.0 * a2 * (x - 650.0); 2.0 * a2 / (1.0 + zp * zp).powf(1.5) };
        let ds = |x: f64| { let zp = 2.0 * a2 * (x - 650.0); (1.0 + zp * zp).sqrt() };
        let dkf = (kf(x + 1e-3) - kf(x - 1e-3)) / (2e-3 * ds(x));
        eprintln!("m {m}: k {k_sec:.6e} / {k_floor:.6e}, dk/ds {dk:.4e} / floor {dkf:.4e}");
        if m == 3 {
            assert!((dk - dkf).abs() < 1e-5, "G3: section dk/ds {dk}, floor {dkf}");
        }
    }
    // the plain Alias rule (CVs on the tangent lines) is not curvature continuous here
    let o = FilletOptions { section: Section::Curvature { form: 0.5, m: 2, match_a: true, match_b: true }, radius: 10.0, ..Default::default() };
    let flat = corner(&[floor(0.0, 300.0)], &[wall(0.0, 300.0)], &o);
    let (k_flat, _, _) = curvatures(&flat[0].surface, 0.0);
    assert!(k_flat.abs() < 1e-6, "flat floor: section curvature {k_flat}");
}

#[test]
fn several_surfaces_per_side_one_fillet_per_pair_ending_at_the_edges() {
    let a = [floor(0.0, 120.0), floor(120.0, 300.0)];
    let b = [wall(0.0, 200.0), wall(200.0, 300.0)];
    let o = FilletOptions { section: Section::Circular, radius: 10.0, ..Default::default() };
    let ps = corner(&a, &b, &o);
    // pieces: y 0..120 (a0 b0), 120..200 (a1 b0), 200..300 (a1 b1)
    assert_eq!(ps.len(), 3, "{:?}", ps.iter().map(|p| bbox(&p.surface.points)).collect::<Vec<_>>());
    assert!(ps.iter().all(|p| p.chain == 0));
    let mut ys: Vec<(f64, f64)> = ps.iter().map(|p| { let (lo, hi) = bbox(&p.surface.points); (lo.y, hi.y) }).collect();
    ys.sort_by(|x, y| x.0.total_cmp(&y.0));
    for (k, (y0, y1)) in [(0.0, 120.0), (120.0, 200.0), (200.0, 300.0)].iter().enumerate() {
        assert!((ys[k].0 - y0).abs() < 1e-3 && (ys[k].1 - y1).abs() < 1e-3, "{ys:?}");
    }
    // neighbours share their boundary exactly (split from one surface)
    let (s0, s1) = (&ps[0].surface, &ps[1].surface);
    let (e0, e1) = (s0.domain_v().1, s1.domain_v().0);
    for k in 0..=10 {
        let u = k as f64 / 10.0;
        assert!(s0.point(u, e0).distance(s1.point(u, e1)) < 1e-9);
    }
    // contacts: every input is touched
    let mut touched: Vec<(bool, usize)> = ps.iter().flat_map(|p| p.contacts.iter().map(|c| (c.0, c.1))).collect();
    touched.sort();
    touched.dedup();
    assert_eq!(touched, vec![(false, 0), (false, 1), (true, 0), (true, 1)]);

    // Single: one surface from y 0 to 300
    let o1 = FilletOptions { surface_type: FilletSurfaceType::Single, ..o.clone() };
    let ps1 = corner(&a, &b, &o1);
    assert_eq!(ps1.len(), 1);
    let (lo, hi) = bbox(&ps1[0].surface.points);
    assert!(lo.y.abs() < 1e-3 && (hi.y - 300.0).abs() < 1e-3);
    assert!((lo.x - 690.0).abs() < 2e-3 && (hi.z - 10.0).abs() < 2e-3, "{lo:?} {hi:?}");
}

#[test]
fn explicit_control_and_bezier_surfaces() {
    let a = [floor(0.0, 300.0)];
    let b = [wall(0.0, 300.0)];
    let o = FilletOptions {
        section: Section::Curvature { form: 0.5, m: 2, match_a: true, match_b: true },
        radius: 10.0,
        degree_along: 3,
        degree_across: 6,
        spans_along: 4,
        surface_type: FilletSurfaceType::Bezier,
        ..Default::default()
    };
    let ps = corner(&a, &b, &o);
    assert_eq!(ps.len(), 4);
    for p in &ps {
        let s = &p.surface;
        assert_eq!((s.degree_u, s.degree_v, s.count_u, s.count_v), (6, 3, 7, 4));
    }
    // Multiple with the same options: one surface, degree 6 x 3, 4 spans along
    let ps = corner(&a, &b, &FilletOptions { surface_type: FilletSurfaceType::Multiple, ..o.clone() });
    assert_eq!(ps.len(), 1);
    assert_eq!((ps[0].surface.degree_u, ps[0].surface.degree_v, ps[0].surface.count_v), (6, 3, 7));
    // a degree across below the section's is raised to it (G3 needs 7)
    let ps = corner(&a, &b, &FilletOptions { section: Section::Curvature { form: 0.5, m: 3, match_a: true, match_b: true }, degree_across: 5, ..o });
    assert!(ps.iter().all(|p| p.surface.degree_u == 7));
}

/// The trim loop (uv) of `s` that keeps the part with world y between y0 and y1 (planar floor).
fn trim_y(s: &NurbsSurface, y0: f64, y1: f64) -> Vec<Vec<(f64, f64)>> {
    let corners = [v(500.0, y0, 0.0), v(800.0, y0, 0.0), v(800.0, y1, 0.0), v(500.0, y1, 0.0)];
    vec![corners.iter().map(|&p| surfcore::iges_read::project_uv(s, p, None)).collect()]
}

/// World y range of the contacts on side A (on_a) or B over all pieces.
fn contact_y(ps: &[FilletPiece], srfs: &[NurbsSurface], on_a: bool) -> (f64, f64) {
    let ys: Vec<f64> = ps
        .iter()
        .flat_map(|p| p.contacts.iter())
        .filter(|c| c.0 == on_a)
        .flat_map(|c| c.2.iter().map(move |&(u, v)| srfs[c.1].point(u, v).y))
        .collect();
    (ys.iter().cloned().fold(f64::MAX, f64::min), ys.iter().cloned().fold(f64::MIN, f64::max))
}

#[test]
fn trimmed_inputs_end_the_fillet_at_the_trim() {
    // Alias: a fillet on trimmed surfaces runs to the trimmed edges, not to the natural ones; as at
    // natural edges, each end runs from A's edge to B's edge
    let o = FilletOptions { section: Section::Circular, radius: 10.0, ..Default::default() };
    let a = [floor(0.0, 300.0)];
    let b = [wall(0.0, 300.0)];
    let ot = FilletOptions { trims_a: vec![trim_y(&a[0], 40.0, 260.0)], ..o.clone() };
    let ps = corner(&a, &b, &ot);
    assert_eq!(ps.len(), 1);
    let (y0, y1) = contact_y(&ps, &a, true);
    assert!((y0 - 40.0).abs() < 1e-3 && (y1 - 260.0).abs() < 1e-3, "A: {y0} {y1}");
    let (y0, y1) = contact_y(&ps, &b, false);
    assert!(y0.abs() < 1e-3 && (y1 - 300.0).abs() < 1e-3, "B: {y0} {y1}");
    let (lo, hi) = bbox(&ps[0].surface.points);
    assert!((lo.x - 690.0).abs() < 2e-3 && (hi.z - 10.0).abs() < 2e-3, "{lo:?} {hi:?}");

    // two surfaces on side A, the second one trimmed short: the chain ends at its trim
    let a2 = [floor(0.0, 120.0), floor(120.0, 300.0)];
    let ot2 = FilletOptions { trims_a: vec![Vec::new(), trim_y(&a2[1], 120.0, 230.0)], ..o.clone() };
    let ps = corner(&a2, &b, &ot2);
    assert_eq!(ps.len(), 2);
    let (y0, y1) = contact_y(&ps, &a2, true);
    assert!(y0.abs() < 1e-3 && (y1 - 230.0).abs() < 1e-3, "A: {y0} {y1}");

    // a trim that removes nothing changes nothing
    let ot3 = FilletOptions { trims_a: vec![trim_y(&a[0], 0.0, 300.0)], ..o.clone() };
    let (p0, p1) = (corner(&a, &b, &o), corner(&a, &b, &ot3));
    assert_eq!(p0.len(), p1.len());
    for (x, y) in p0[0].surface.points.iter().zip(&p1[0].surface.points) {
        assert!(x.distance(*y) < 1e-6);
    }
}

#[test]
fn sections_with_center_radius_on_oblique_corners_as_alias() {
    // Alias 2027.1 Surface Fillet, Specify Center Radius 5, Form Factor 0.5, planar corners of the
    // angle theta between the floor (toward -x) and a wall through x = 700 (read over the Alias API,
    // alias_check/FILLET_2027.md): contact distances from the corner, G2 Curvature and G1 Tangent
    for (theta, g2, g1) in [(60.0f64, 25.45054, 12.8452424), (90.0, 12.70277, 7.4359421), (120.0, 6.61846, 4.2873398)] {
        let th = theta.to_radians();
        let e2 = v(-th.cos(), 0.0, th.sin());
        let at = |s: f64, y: f64| v(700.0, y, 0.0) + e2 * s;
        let w = surfcore::surfaces::skin(&[line(at(-60.0, 0.0), at(-60.0, 300.0)), line(at(150.0, 0.0), at(150.0, 300.0))]).unwrap();
        let n2 = (v(-1.0, 0.0, 0.0) - e2 * v(-1.0, 0.0, 0.0).dot(e2)).normalized(1e-12).unwrap();
        for (section, want) in [(Section::Curvature { form: 0.5, m: 2, match_a: true, match_b: true }, g2), (Section::G1Tangent { form: 0.5 }, g1)] {
            let o = FilletOptions { section: section.clone(), radius: 5.0, center: true, ..Default::default() };
            let mut got = None;
            for sa in [1.0, -1.0] { for sb in [1.0, -1.0] {
                let Ok(ps) = fillet_sets(&[floor(0.0, 300.0)], &[w.clone()], &[sa], &[sb], &o) else { continue };
                let s = &ps[0].surface;
                let m = s.point(0.5, 0.5) - v(700.0, s.point(0.5, 0.5).y, 0.0);
                if m.z > 0.0 && m.dot(n2) > 0.0 {
                    let j = s.count_v / 2;
                    let (a, b) = (s.cp(0, j), s.cp(s.count_u - 1, j));
                    let c = v(700.0, a.y, 0.0);
                    got = Some((a.distance(c), b.distance(c)));
                }
            }}
            let (da, db) = got.unwrap_or_else(|| panic!("theta {theta} {section:?}: no fillet in the corner"));
            assert!((da - want).abs() < 0.01 && (db - want).abs() < 0.01, "theta {theta} {section:?}: {da} / {db}, Alias {want}");
        }
    }
}

/// Alias 2027.1's G2 / G3 Curvature Surface Fillet sections with Form Factor above 1 (API, 2026-12-06,
/// alias_check/FILLET_2027.md): the CVs on the first tangent line (corner at 0, contact at 1).
#[test]
fn curvature_sections_above_form_one_as_alias() {
    let cases: [(usize, f64, f64, &[f64]); 8] = [
        (2, 90.0, 1.5, &[1.0, 0.697945, 0.320377]),
        (2, 90.0, 2.0, &[1.0, 0.744521, 0.361302]),
        (2, 120.0, 1.5, &[1.0, 0.679078, 0.277926]),
        (2, 120.0, 2.0, &[1.0, 0.72638, 0.315949]),
        (3, 90.0, 1.5, &[1.0, 0.780733, 0.524923, 0.232567]),
        (3, 90.0, 2.0, &[1.0, 0.815301, 0.569036, 0.261204]),
        (3, 120.0, 1.5, &[1.0, 0.770959, 0.503744, 0.198356]),
        (3, 120.0, 2.0, &[1.0, 0.806002, 0.547339, 0.224009]),
    ];
    for (m, th, form, alias) in cases {
        let sh = curvature_shape(form, m, th.to_radians());
        for (k, &x) in alias.iter().enumerate() {
            assert!((sh[k].0 - x).abs() < 2e-6 && sh[k].1.abs() < 1e-12, "G{m} {th} form {form}: CV {k} {:?} vs {x}", sh[k]);
        }
    }
}

/// Alias 2027.1's Lead section (API, 2026-12-06, alias_check/FILLET_2027.md): radius 10 mm, the inner
/// CVs' distance from the corner (mm) for Knee Ratio 0.5 / 1 / 2 / 5 at 90 and 120 degree corners.
#[test]
fn lead_sections_as_alias() {
    use surfcore::build::lead_shape;
    let cases: [(f64, f64, [f64; 4]); 2] = [(90.0, 10.0, [2.1592, 4.4575, 6.4237, 8.2363]), (120.0, 5.7735, [0.8452, 2.1986, 3.4044, 4.5699])];
    for (th, d, xs) in cases {
        for (knee, x) in [0.5, 1.0, 2.0, 5.0].into_iter().zip(xs) {
            let sh = lead_shape(knee, th.to_radians());
            assert_eq!(sh.len(), 4);
            assert!((sh[1].0 * d - x).abs() < 2e-4 && (sh[2].1 * d - x).abs() < 2e-4, "{th} knee {knee}: {} vs {x}", sh[1].0 * d);
        }
    }
}

/// Alias 2027.1's G2 Curvature Surface Fillet on a curved floor (z = 0.0025 (700 - x)^2, curvature radius
/// 200 mm at the wall) against a flat wall x = 700 (API, 2026-12-06, alias_check/FILLET_2027.md): both
/// sides matched and the floor unmatched (Alias' Curvature Side 1 / Side 2: the first / second set's
/// curvature only), with Tangent Offset (ball radius 10) and Center Radius 5. Section CVs (x, z) in mm.
#[test]
fn curvature_sides_on_a_curved_floor_as_alias() {
    let c = 0.0025;
    let z = |x: f64| c * (700.0 - x) * (700.0 - x);
    let floor = NurbsSurface::new(2, 1, vec![0.0, 0.0, 0.0, 1.0, 1.0, 1.0], vec![0.0, 0.0, 1.0, 1.0], 3, 2,
        vec![v(670.0, 0.0, z(670.0)), v(670.0, 300.0, z(670.0)), v(690.0, 0.0, z(670.0) - 2.0 * c * 30.0 * 20.0), v(690.0, 300.0, z(670.0) - 2.0 * c * 30.0 * 20.0), v(710.0, 0.0, z(710.0)), v(710.0, 300.0, z(710.0))], None).unwrap();
    let wall = NurbsSurface::new(1, 1, vec![0.0, 0.0, 1.0, 1.0], vec![0.0, 0.0, 1.0, 1.0], 2, 2,
        vec![v(700.0, 0.0, 100.0), v(700.0, 300.0, 100.0), v(700.0, 0.0, -50.0), v(700.0, 300.0, -50.0)], None).unwrap();
    let alias: [(&str, bool, bool, f64, [(f64, f64); 6]); 4] = [
        ("ball 10, both", false, true, 10.0, [(689.4744, 0.277), (694.4188, 0.0168), (698.1319, -0.0259), (700.0, 1.5986), (700.0, 5.312), (700.0, 10.2631)]),
        ("ball 10, floor unmatched", false, false, 10.0, [(689.4744, 0.277), (694.4552, 0.0148), (698.1908, -0.1818), (700.0, 1.5347), (700.0, 5.2755), (700.0, 10.2631)]),
        ("center 5, both", true, true, 5.0, [(686.6092, 0.4483), (692.8851, 0.0281), (697.5967, -0.0412), (700.0, 1.9705), (700.0, 6.6825), (700.0, 12.9725)]),
        ("center 5, floor unmatched", true, false, 5.0, [(686.2526, 0.4725), (692.7345, 0.0269), (697.6079, -0.3081), (700.0, 1.9252), (700.0, 6.8101), (700.0, 13.3074)]),
    ];
    for (label, center, match_floor, radius, want) in alias {
        let o = FilletOptions { section: Section::Curvature { form: 0.5, m: 2, match_a: match_floor, match_b: true }, radius, center, ..Default::default() };
        let ps = fillet_sets(&[floor.clone()], &[wall.clone()], &[1.0], &[-1.0], &o).unwrap();
        let s = &ps[0].surface;
        let (nu, nv) = (s.count_u, s.count_v);
        let row: Vec<Vec3> = if s.degree_u == 5 && nu == 6 { (0..nu).map(|i| s.points[i * nv + nv / 2]).collect() } else { (0..nv).map(|j| s.points[(nu / 2) * nv + j]).collect() };
        let row: Vec<Vec3> = if row[0].x < row[row.len() - 1].x { row } else { row.into_iter().rev().collect() };
        let diffs: Vec<f64> = row.iter().zip(want).map(|(q, w)| ((q.x - w.0).powi(2) + (q.z - w.1).powi(2)).sqrt()).collect();
        // Tangent Offset (ball radius): Alias' rule exactly; Center Radius: the smallest radius of curvature
        // is the Center Radius (matched: 0.025 mm; unmatched: Alias' arms run 1 : 0.7518 : 0.5037, not the
        // form's 1 : 0.75 : 0.5, so 0.06 mm)
        let tol = if !center { 1e-3 } else if match_floor { 0.03 } else { 0.07 };
        let worst = diffs.iter().cloned().fold(0.0, f64::max);
        assert!(worst < tol, "{label}: {worst} mm from Alias ({diffs:?})");
    }
}

/// The strips the add-on's Single Span fits its patches to: one for each stretch between two joints, by itself, and closer to
/// the ball's sections along a wall that winds than the fillet itself is.
#[test]
fn strips_follow_their_sections() {
    let line = [(700.0, 0.0), (700.0, 60.0), (640.0, 120.0), (760.0, 180.0), (700.0, 240.0), (700.0, 300.0)];
    let pts = line.iter().flat_map(|&(x, y)| [v(x, y, 100.0), v(x, y, -50.0)]).collect();
    let wall = NurbsSurface::bezier(6, 2, pts).unwrap();
    let floors = [floor(0.0, 120.0), floor(120.0, 300.0)];
    let of = |surface_type, tol| {
        let o = FilletOptions { section: Section::Circular, radius: 8.0, surface_type, tol, max_spans: 100, ..Default::default() };
        let mut best = Vec::new();
        for (sa, sb) in [(1.0, 1.0), (1.0, -1.0), (-1.0, 1.0), (-1.0, -1.0)] {
            if let Ok(ps) = fillet_sets(&floors, &[wall.clone()], &[sa; 2], &[sb], &o) {
                if ps.iter().all(|p| p.surface.point(0.5, 0.5).z > 0.0 && p.surface.point(1.0, 0.5).x > p.surface.point(0.0, 0.5).x) {
                    best = ps;
                }
            }
        }
        best
    };
    // the wall's contact row off the wall, and the distance of the section's ends (the ball's sections: both on their surfaces)
    let off = |ps: &[FilletPiece]| {
        ps.iter().flat_map(|p| (0..=60).map(move |k| p.surface.point(1.0, k as f64 / 60.0))).map(|q| surfcore::ops::surface_closest(&wall, q).2).fold(0.0, f64::max)
    };
    let (plain, strips) = (of(FilletSurfaceType::Multiple, 0.0), of(FilletSurfaceType::Strips, 1e-5));
    assert_eq!((plain.len(), strips.len()), (2, 2));
    assert!(off(&strips) < 1e-4 && off(&strips) < off(&plain), "{} {}", off(&strips), off(&plain));
    let (a, b) = (&strips[0].surface, &strips[1].surface);
    let gap = [(1.0, 0.0), (0.0, 1.0), (0.0, 0.0), (1.0, 1.0)].iter().map(|&(x, y)| (0..=4).map(|i| a.point(i as f64 / 4.0, x).distance(b.point(i as f64 / 4.0, y))).fold(0.0, f64::max)).fold(f64::MAX, f64::min);
    assert!(gap < 1e-5, "{gap}");
    assert!(strips.iter().all(|p| p.contacts.len() == 2));
}
