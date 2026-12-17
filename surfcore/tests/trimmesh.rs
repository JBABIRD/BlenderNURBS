// SPDX-License-Identifier: Apache-2.0
//! The trimmed display's preparation and finish (trimmesh.rs, the port of the add-on's Python trimmed_mesh).

use surfcore::surface::NurbsSurface;
use surfcore::trimmesh::{densify, finish, prepare, simplify, thin, Inside, DISPLAY_LOOP_TOL};
use surfcore::vec3::Vec3;

fn square(x0: f64, y0: f64, x1: f64, y1: f64, per_side: usize) -> Vec<(f64, f64)> {
    let mut out = Vec::new();
    let corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)];
    for k in 0..4 {
        let (a, b) = (corners[k], corners[(k + 1) % 4]);
        for j in 0..per_side {
            let f = j as f64 / per_side as f64;
            out.push((a.0 + (b.0 - a.0) * f, a.1 + (b.1 - a.1) * f));
        }
    }
    out
}

#[test]
fn simplify_keeps_corners_and_stays_within_tolerance() {
    let lp = square(0.0, 0.0, 1.0, 1.0, 100);
    let s = simplify(&lp, DISPLAY_LOOP_TOL);
    assert!(s.len() <= 12, "{} points left", s.len());
    for c in [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)] {
        assert!(s.contains(&c), "corner {c:?} dropped");
    }
    // a gently curved loop keeps every point it needs: none of the originals is further than tol from the result
    let circle: Vec<(f64, f64)> = (0..2000).map(|k| {
        let a = k as f64 / 2000.0 * std::f64::consts::TAU;
        (0.5 + 0.4 * a.cos(), 0.5 + 0.4 * a.sin())
    }).collect();
    let c = simplify(&circle, DISPLAY_LOOP_TOL);
    assert!(c.len() <= circle.len() / 2, "{} points left", c.len());
    let dist = |p: (f64, f64)| {
        (0..c.len()).map(|i| {
            let (a, b) = (c[i], c[(i + 1) % c.len()]);
            let d = (b.0 - a.0, b.1 - a.1);
            let l = d.0 * d.0 + d.1 * d.1;
            let t = (((p.0 - a.0) * d.0 + (p.1 - a.1) * d.1) / l).clamp(0.0, 1.0);
            (p.0 - a.0 - t * d.0).hypot(p.1 - a.1 - t * d.1)
        }).fold(f64::MAX, f64::min)
    };
    let worst = circle.iter().map(|&p| dist(p)).fold(0.0, f64::max);
    assert!(worst <= DISPLAY_LOOP_TOL, "worst {worst}");
}

#[test]
fn thin_and_densify() {
    let lp: Vec<(f64, f64)> = (0..10000).map(|k| (k as f64, 0.0)).collect();
    let t = thin(&lp, 4000);
    assert_eq!(t.len(), 4000);
    assert_eq!(t[0], lp[0]);
    assert_eq!(t[3999], lp[9999]);
    let d = densify(&[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0)], 0.25);
    // edges of 1, 1 and sqrt(2): 4 + 4 + 6 points
    assert_eq!(d.len(), 14);
    for i in 0..d.len() {
        let (a, b) = (d[i], d[(i + 1) % d.len()]);
        assert!((b.0 - a.0).hypot(b.1 - a.1) <= 0.25 + 1e-12);
    }
}

#[test]
fn inside_test_with_a_hole() {
    let loops = vec![square(0.0, 0.0, 1.0, 1.0, 50), square(0.4, 0.4, 0.6, 0.6, 3)];
    let ins = Inside::new(&loops);
    assert!(ins.test(0.2, 0.2));
    assert!(ins.test(0.9, 0.5));
    assert!(!ins.test(0.5, 0.5), "in the hole");
    assert!(!ins.test(1.2, 0.5));
    assert!(!ins.test(0.5, -0.1));
    assert!(!ins.test(0.5, 1.1));
}

#[test]
fn prepare_and_finish_on_a_plane() {
    // plane z = 0 over x 0..10, y 0..20; a trim of the lower left quarter of the parameter domain (u, v 0..2)
    let pts = vec![Vec3::new(0.0, 0.0, 0.0), Vec3::new(0.0, 20.0, 0.0), Vec3::new(10.0, 0.0, 0.0), Vec3::new(10.0, 20.0, 0.0)];
    let s = NurbsSurface::new(1, 1, vec![0.0, 0.0, 2.0, 2.0], vec![0.0, 0.0, 2.0, 2.0], 2, 2, pts, None).unwrap();
    let dom = (0.0, 2.0, 0.0, 2.0);
    let lp = vec![(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0), (0.0, 0.0)];
    let (verts, edges) = prepare(dom, &[lp.clone()], 8, (1.0, 1.0));
    // the loop in 0..0.5, densified to 1/8 (4 corners, 4 edges of 0.5: 16 points, the closing point dropped),
    // then the inner lattice points inside it
    assert_eq!(edges.len(), 16);
    assert!(verts.len() > 16);
    for &(x, y) in &verts[16..] {
        // points on the loop count as inside (even-odd rule, as the Python version); the triangulation merges them
        assert!((0.0..=0.5).contains(&x) && (0.0..=0.5).contains(&y), "lattice point {x} {y} outside the trim");
    }
    // a fan from the first loop point as a stand-in for the triangulation, plus one triangle outside the trim
    let mut tris: Vec<[usize; 3]> = (1..15).map(|k| [0, k, k + 1]).collect();
    let outer = verts.len();
    let mut v2 = verts.clone();
    v2.extend([(0.8, 0.8), (0.9, 0.8), (0.9, 0.9)]);
    tris.push([outer, outer + 1, outer + 2]);
    let (p, n, t, uv) = finish(&s, dom, &[lp], 8, (1.0, 1.0), &v2, &tris);
    assert!(!t.is_empty());
    assert!(t.len() < tris.len(), "the triangle outside the trim is dropped");
    assert_eq!(p.len(), uv.len());
    for (q, (u, v)) in p.iter().zip(&uv) {
        assert!((q.x - 5.0 * u).abs() < 1e-12 && (q.y - 10.0 * v).abs() < 1e-12 && q.z.abs() < 1e-12);
        assert!(*u <= 1.0 + 1e-12 && *v <= 1.0 + 1e-12);
    }
    for m in &n {
        assert!((m.z.abs() - 1.0).abs() < 1e-12);
    }
}

/// Which directions need no display points of their own: exact on a cylinder, a plane, a cone and a twisted patch.
#[test]
fn straight_directions() {
    use surfcore::trimmesh::straightness;
    let w = std::f64::consts::FRAC_1_SQRT_2;
    let k2 = vec![0.0, 0.0, 0.0, 1.0, 1.0, 1.0];
    let k1 = vec![0.0, 0.0, 1.0, 1.0];
    // a quarter cylinder R 10 (u) of height 100 (v), its upper end scaled by f: f 1 the cylinder, else a cone
    let quarter = |f: f64| {
        let (mut p, mut ws) = (vec![], vec![]);
        for (x, y, c) in [(10.0, 0.0, 1.0), (10.0, 10.0, w), (0.0, 10.0, 1.0)] {
            p.extend([Vec3::new(x, y, 0.0), Vec3::new(f * x, f * y, 100.0)]);
            ws.extend([c, c]);
        }
        NurbsSurface::new(2, 1, k2.clone(), k1.clone(), 3, 2, p, Some(ws)).unwrap()
    };
    assert_eq!(straightness(&quarter(1.0)), (false, true));
    assert_eq!(straightness(&quarter(1.0).transposed()), (true, false));
    assert_eq!(straightness(&quarter(0.5)), (false, false));
    let bilinear = |last: Vec3| {
        let p = vec![Vec3::new(0.0, 0.0, 0.0), Vec3::new(0.0, 20.0, 0.0), Vec3::new(10.0, 0.0, 0.0), last];
        NurbsSurface::new(1, 1, k1.clone(), k1.clone(), 2, 2, p, None).unwrap()
    };
    assert_eq!(straightness(&bilinear(Vec3::new(10.0, 20.0, 0.0))), (true, true));
    assert_eq!(straightness(&bilinear(Vec3::new(10.0, 20.0, 1.0))), (false, false));
    assert_eq!(straightness(&bilinear(Vec3::new(14.0, 20.0, 0.0))), (false, false)); // a trapezoid: lines in (u, v) bend
    // a cubic plane with even CVs is one, with uneven ones not
    let cubic = |x1: f64| {
        let k = vec![0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0];
        let p = [0.0, x1, 20.0, 30.0].iter().flat_map(|&x| [Vec3::new(x, 0.0, 0.0), Vec3::new(x, 5.0, 0.0)]).collect();
        NurbsSurface::new(3, 1, k, k1.clone(), 4, 2, p, None).unwrap()
    };
    assert_eq!(straightness(&cubic(10.0)), (true, true));
    assert_eq!(straightness(&cubic(12.0)), (false, true));
    // the trim of a cylinder's display: points round it only, none along it and none inside
    let lp = square(0.1, 0.1, 0.9, 0.9, 1);
    let (v, _) = prepare((0.0, 1.0, 0.0, 1.0), &[lp.clone()], 32, (1.0, surfcore::trimmesh::STRAIGHT));
    assert_eq!(v.len(), 2 * 27); // 0.8 of the range in steps of 1/32: 26 steps on each side
    let (v, _) = prepare((0.0, 1.0, 0.0, 1.0), &[lp], 32, (surfcore::trimmesh::STRAIGHT, surfcore::trimmesh::STRAIGHT));
    assert_eq!(v.len(), 4);
}

/// A small face on a large curved surface gets more steps, so that its chords stay within FACE_SAG of its size; a face over
/// most of the surface, and one on a plane, keep theirs.
#[test]
fn face_steps_of_small_faces() {
    use surfcore::trimmesh::{face_steps, straightness, FACE_SAG, STRAIGHT};
    let w = 0.5f64.sqrt();
    let r = 1000.0;
    // a quarter cylinder, radius 1000 about y, 1000 long
    let mut p = Vec::new();
    for (x, z) in [(r, 0.0), (r, r), (0.0, r)] {
        for y in [0.0, r] {
            p.push(Vec3::new(x, y, z));
        }
    }
    let s = NurbsSurface::new(2, 1, vec![0., 0., 0., 1., 1., 1.], vec![0., 0., 1., 1.], 3, 2, p, Some(vec![1., 1., w, w, 1., 1.])).unwrap();
    assert_eq!(straightness(&s), (false, true));
    let d = (0.0, 1.0, 0.0, 1.0);
    let rect = |a: f64, b: f64| vec![vec![(a, 0.4), (b, 0.4), (b, 0.401), (a, 0.401)]];
    let n = face_steps(&s, d, &rect(0.48, 0.52), 32, (1.0, STRAIGHT));
    assert!(n > 32, "{n}");
    let size = s.point(0.48, 0.4).distance(s.point(0.52, 0.401));
    for i in 0..n {
        let (a, b) = (i as f64 / n as f64, (i + 1) as f64 / n as f64);
        if a >= 0.48 && b <= 0.52 {
            let m = (s.point(a, 0.4) + s.point(b, 0.4)) * 0.5;
            let off = r - (m.x * m.x + m.z * m.z).sqrt();
            assert!(off <= 1.05 * FACE_SAG * size, "{off} of {size}");
        }
    }
    assert!(face_steps(&s, d, &rect(0.49, 0.51), 32, (1.0, STRAIGHT)) > 50);            // (shorter than a step: two chords at least)
    assert_eq!(face_steps(&s, d, &[vec![(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]], 32, (1.0, STRAIGHT)), 32);
    assert_eq!(face_steps(&s, d, &rect(0.48, 0.52), 32, (STRAIGHT, STRAIGHT)), 32);
}
