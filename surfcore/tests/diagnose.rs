// SPDX-License-Identifier: Apache-2.0
//! Diagnostics: trimmed closest points, matching across edges, section curvature, curve pairs.
use surfcore::diagnose::*;
use surfcore::surfaces::*;
use surfcore::*;

fn line(a: Vec3, b: Vec3) -> NurbsCurve {
    NurbsCurve::new(1, vec![0.0, 0.0, 1.0, 1.0], vec![a, b], None).unwrap()
}

fn plane(size: f64) -> NurbsSurface {
    extrude(&line(Vec3::new(0.0, 0.0, 0.0), Vec3::new(size, 0.0, 0.0)), Vec3::new(0.0, size, 0.0)).unwrap()
}

/// Quarter cylinder about the Y axis, radius r, from (r, 0, 0) up to (0, 0, r), length 50 along y.
fn cylinder_piece(r: f64, from_deg: f64, to_deg: f64) -> NurbsSurface {
    let a = |d: f64| Vec3::new(r * d.to_radians().cos(), 0.0, r * d.to_radians().sin());
    let arc = arc_three_points(a(from_deg), a(0.5 * (from_deg + to_deg)), a(to_deg), 5, 1).unwrap();
    extrude(&arc, Vec3::new(0.0, 50.0, 0.0)).unwrap()
}

#[test]
fn inside_loops_even_odd() {
    let outer = vec![(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)];
    let hole = vec![(0.4, 0.4), (0.6, 0.4), (0.6, 0.6), (0.4, 0.6)];
    let l: Loops = vec![outer, hole];
    assert!(inside_loops(&l, (0.2, 0.2)));
    assert!(!inside_loops(&l, (0.5, 0.5)));
    assert!(!inside_loops(&l, (1.5, 0.5)));
    assert!(inside_loops(&Vec::new(), (5.0, 5.0)));
}

#[test]
fn closest_point_respects_the_trim() {
    // plane 100 x 100 trimmed to its middle square 25..75; a point above (10, 50, 5) is
    // closest to the trim edge at x = 25: distance sqrt(15^2 + 5^2)
    let s = plane(100.0);
    let l: Loops = vec![vec![(0.25, 0.25), (0.75, 0.25), (0.75, 0.75), (0.25, 0.75)]];
    let f = Face::new(&s, &l);
    let c = f.closest(Vec3::new(10.0, 50.0, 5.0), None);
    assert!(c.on_trim);
    assert!((c.dist - (15.0f64 * 15.0 + 25.0).sqrt()).abs() < 1e-6, "{}", c.dist);
    assert!((c.point.x - 25.0).abs() < 1e-6 && (c.point.y - 50.0).abs() < 1e-6);
    // inside the trim: straight down
    let c = f.closest(Vec3::new(40.0, 60.0, -3.0), None);
    assert!(!c.on_trim && (c.dist - 3.0).abs() < 1e-9);
    assert!((c.normal.z.abs() - 1.0).abs() < 1e-12);
    // nearest boundary sample is the loop's first point: the closing segment counts too (v0.104.0)
    let l2: Loops = vec![vec![(0.5, 0.0), (1.0, 0.0), (1.0, 1.0), (0.5, 1.0)]];
    let f2 = Face::new(&s, &l2);
    let (x, y) = (f2.surface.point(0.0, 0.1034).x, f2.surface.point(0.0, 0.1034).y);
    let c = f2.closest(Vec3::new(x, y, 5.0), None);
    let want = ((50.0 - x).powi(2) + 25.0).sqrt();
    assert!(c.on_trim && (c.dist - want).abs() < 1e-6, "{} {}", c.dist, want);
}

#[test]
fn edge_match_of_two_cylinder_pieces_is_g2() {
    let r = 20.0;
    let a = cylinder_piece(r, 0.0, 45.0);
    let b = cylinder_piece(r, 45.0, 90.0);
    let none: Loops = Vec::new();
    let fb = Face::new(&b, &none);
    // a's edge at u = 1 (the 45 degree line)
    let uvs: Vec<(f64, f64)> = (0..=10).map(|i| (1.0, i as f64 / 10.0)).collect();
    let m = edge_match(&a, &uvs, &fb);
    for s in &m {
        assert!(s.gap < 1e-9, "gap {}", s.gap);
        assert!(s.angle_deg < 1e-4, "angle {}", s.angle_deg); // degree 5 arcs approximate the circle
        assert!((s.ka.abs() - 1.0 / r).abs() < 1e-3 && s.d2 < 1e-3, "ka {} kb {} d2 {}", s.ka, s.kb, s.d2);
    }
}

#[test]
fn edge_match_cylinder_to_tangent_plane_is_g1_not_g2() {
    // quarter cylinder 0..90 degrees ends at (0, y, 20) with a horizontal tangent plane z = 20
    let r = 20.0;
    let a = cylinder_piece(r, 0.0, 90.0);
    let p = extrude(&line(Vec3::new(0.0, 0.0, r), Vec3::new(-40.0, 0.0, r)), Vec3::new(0.0, 50.0, 0.0)).unwrap();
    let none: Loops = Vec::new();
    let fb = Face::new(&p, &none);
    let uvs: Vec<(f64, f64)> = (0..=8).map(|i| (1.0, i as f64 / 8.0)).collect();
    for s in edge_match(&a, &uvs, &fb) {
        assert!(s.gap < 1e-9 && s.angle_deg < 1e-6);
        assert!((s.ka.abs() - 1.0 / r).abs() < 1e-3 && s.kb.abs() < 1e-12);
        assert!((s.d2 - 1.0).abs() < 1e-9);
    }
    // tilt the plane by 3 degrees about its edge line: G1 angle 3
    let t = 3f64.to_radians();
    let q = extrude(&line(Vec3::new(0.0, 0.0, r), Vec3::new(-40.0 * t.cos(), 0.0, r + 40.0 * t.sin())),
        Vec3::new(0.0, 50.0, 0.0)).unwrap();
    let fq = Face::new(&q, &none);
    for s in edge_match(&a, &uvs, &fq) {
        assert!((s.angle_deg - 3.0).abs() < 1e-6, "{}", s.angle_deg);
    }
}

#[test]
fn section_curvature_is_exact_on_a_cylinder_and_a_slanted_plane() {
    let r = 20.0;
    let a = cylinder_piece(r, 0.0, 90.0);
    // plane y = const: the section is the circle, curvature 1/r pointing to the axis
    let (p, k) = section_curvature(&a, (0.3, 0.5), Vec3::new(0.0, 1.0, 0.0));
    assert!((k.norm() - 1.0 / r).abs() < 1e-3, "{}", k.norm());
    let to_axis = Vec3::new(-p.x, 0.0, -p.z).normalized(1e-12).unwrap();
    assert!(k.normalized(1e-12).unwrap().dot(to_axis) > 0.999999);
    // plane slanted 30 degrees from the axis' normal: an ellipse section; at the vertex on the
    // minor axis (where the plane crosses x = 0 line... use the top line u = 1, i.e. (0, y, r))
    // the curvature is cos^2(30) / r
    let n = Vec3::new(0.0, 30f64.to_radians().cos(), 30f64.to_radians().sin());
    let (_p, k) = section_curvature(&a, (1.0, 0.5), Vec3::new(n.z, n.y, 0.0));
    let c2 = 30f64.to_radians().cos().powi(2);
    assert!((k.norm() - c2 / r).abs() < 2e-3, "{} vs {}", k.norm(), c2 / r);
}

#[test]
fn curve_pair_closest_points() {
    let a = line(Vec3::new(0.0, 0.0, 0.0), Vec3::new(10.0, 0.0, 0.0));
    let b = line(Vec3::new(5.0, -5.0, 3.0), Vec3::new(5.0, 5.0, 3.0));
    let (ua, ub, d) = curve_curve_closest(&a, &b);
    assert!((d - 3.0).abs() < 1e-9 && (ua - 0.5).abs() < 1e-9 && (ub - 0.5).abs() < 1e-9);
}

#[test]
fn curve_samples_per_span_and_range() {
    let c = arc_three_points(Vec3::new(0.0, 0.0, 0.0), Vec3::new(10.0, 5.0, 0.0), Vec3::new(20.0, 0.0, 0.0), 3, 4).unwrap();
    let s = curve_samples(&c, 20, 0.0, 1.0, false);
    assert_eq!(s.len(), 81);
    let half = curve_samples(&c, 20, 0.25, 0.75, false);
    let (lo, hi) = c.domain();
    assert!((half[0].0 - (lo + 0.25 * (hi - lo))).abs() < 1e-12);
    assert!((half.last().unwrap().0 - (lo + 0.75 * (hi - lo))).abs() < 1e-12);
    let even = curve_samples(&c, 20, 0.0, 1.0, true);
    let d: Vec<f64> = even.windows(2).map(|w| w[0].1.distance(w[1].1)).collect();
    let (mn, mx) = d.iter().fold((f64::MAX, 0.0f64), |(a, b), &x| (a.min(x), b.max(x)));
    assert!(mx / mn < 1.01, "{mn} {mx}");
}

/// Two bicubic patches meeting at a G0 edge with a 0.009 mm gap at one end (Alias 2027.1's Surface
/// Continuity, values read with AlContinuityCheckerSurface, 2026-12-13): the curvature across the edge is
/// taken normal to the exact edge tangent, also at the corners (Alias' kappa in 1/cm here in 1/mm).
#[test]
fn edge_match_curvature_across_as_alias() {
    let kv = vec![0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0];
    let ys = [-440.0, -427.0, -413.0, -400.0];
    let c = [0.0, 2.0, 1.0, 0.0];
    let z1 = [20.0, 25.0, 28.5, 30.0];
    let mut p1 = Vec::new();
    let mut p2 = Vec::new();
    for i in 0..4 {
        for j in 0..4 {
            let jf = j as f64;
            p1.push(Vec3::new(480.0 + 20.0 * i as f64, ys[j], z1[i] + c[j]));
            let z2 = [30.0 + 0.003 * jf, 32.0 + 0.3 * jf, 31.0 - 0.6 * jf, 27.0][i];
            p2.push(Vec3::new(540.0 + 20.0 * i as f64, ys[j], z2 + c[j]));
        }
    }
    let a = NurbsSurface::new(3, 3, kv.clone(), kv.clone(), 4, 4, p1, None).unwrap();
    let b = NurbsSurface::new(3, 3, kv.clone(), kv, 4, 4, p2, None).unwrap();
    let none: Loops = Vec::new();
    let fb = Face::new(&b, &none);
    let uvs: Vec<(f64, f64)> = (0..=6).map(|i| (1.0, i as f64 / 6.0)).collect();
    let m = edge_match(&a, &uvs, &fb);
    // (index, Alias kappa0, kappa1 in 1/cm, gap in cm, angle in rad, g2_dev)
    let alias = [
        (0, -0.03269156468581416, -0.04906391280254442, 0.0, 0.024522287604271966, 0.2002599534576943),
        (1, -0.032949930962533985, -0.058959768742972825, 0.00014950046118224075, 0.03204873064966312,
            0.2829933931214928),
        (6, -0.03295841212495123, -0.10595831243613502, 0.0009000000000001229, 0.06850127631303339,
            0.525493964400833),
    ];
    for &(i, k0, k1, gap, ang, g2) in &alias {
        let s = &m[i];
        assert!((s.ka - k0 / 10.0).abs() < 2e-8 && (s.kb - k1 / 10.0).abs() < 2e-7, "{i}: ka {} kb {}", s.ka, s.kb);
        assert!((s.gap - gap * 10.0).abs() < 1e-7, "{i}: gap {}", s.gap);
        assert!((s.angle_deg.to_radians() - ang).abs() < 1e-7, "{i}: angle {}", s.angle_deg);
        assert!((s.d2 - g2).abs() < 2e-5, "{i}: d2 {}", s.d2);
    }
}

#[test]
fn many_points_side_by_side_as_one_after_the_other() {
    // points round a three-quarter cylinder, also near its axis, where the point before decides which place is taken
    let s = cylinder_piece(20.0, 0.0, 170.0);
    let l: Loops = vec![vec![(0.1, 0.1), (0.9, 0.1), (0.9, 0.8), (0.1, 0.8)]];
    for l in [Vec::new(), l] {
        let f = Face::new(&s, &l);
        let pts: Vec<Vec3> = (0..500)
            .map(|i| {
                let (a, r) = (i as f64 * 0.13, 0.05 * (i % 60) as f64 * (i % 7) as f64);
                Vec3::new(r * a.cos(), i as f64 * 0.1, r * a.sin())
            })
            .collect();
        let mut prev: Option<(f64, f64)> = None;
        for (p, got) in pts.iter().zip(face_closest_many(&f, &pts)) {
            let mut c = f.closest(*p, None);
            if let Some(g) = prev {
                let w = f.closest(*p, Some(g));
                if w.dist < c.dist - 1e-12 {
                    c = w;
                }
            }
            prev = Some((c.u, c.v));
            assert_eq!((c.u, c.v, c.dist), (got.u, got.v, got.dist));
        }
    }
}

#[test]
fn closest_many_is_the_single_search() {
    // many queries share the search grid: the same answers, bit by bit, as one search each (and the start from the one before)
    let s = cylinder_piece(20.0, 0.0, 160.0);
    let l: Loops = vec![vec![(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], vec![(0.3, 0.3), (0.6, 0.3), (0.6, 0.7), (0.3, 0.7)]];
    let f = Face::new(&s, &l);
    let pts: Vec<Vec3> = (0..700).map(|i| {
        let t = i as f64;
        Vec3::new(30.0 * (0.7 * t).sin(), 25.0 + 35.0 * (0.31 * t).cos(), 30.0 * (0.13 * t).sin())
    }).collect();
    let many = face_closest_many(&f, &pts);
    let mut prev = None;
    for (p, m) in pts.iter().zip(&many) {
        let mut c = f.closest(*p, None);
        if let Some(g) = prev {
            let w = f.closest(*p, Some(g));
            if w.dist < c.dist - 1e-12 {
                c = w;
            }
        }
        prev = Some((c.u, c.v));
        assert_eq!((c.u, c.v, c.dist, c.on_trim), (m.u, m.v, m.dist, m.on_trim));
    }
}
