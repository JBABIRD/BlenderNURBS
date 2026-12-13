// SPDX-License-Identifier: Apache-2.0
//! Align a surface edge to a trimmed edge and, projected, onto the interior of an untrimmed surface.
use surfcore::align::AlignOptions;
use surfcore::align_face::{align_surface_to_face, FaceTarget};
use surfcore::continuity::Level;
use surfcore::surface::{Edge, NurbsSurface};
use surfcore::vec3::Vec3;

fn v(x: f64, y: f64, z: f64) -> Vec3 {
    Vec3::new(x, y, z)
}

/// Bicubic Bezier patch interpolating z = f(x, y) over x 0..200, y 0..100 (f a polynomial of degree <= 3
/// in each variable is exact): u along x, v along y.
fn master(f: &dyn Fn(f64, f64) -> f64) -> NurbsSurface {
    // sample 4 x 4 and invert the Bernstein interpolation per direction (exact for cubic f)
    let t = [0.0, 1.0 / 3.0, 2.0 / 3.0, 1.0];
    let b = |s: f64| [(1.0 - s).powi(3), 3.0 * s * (1.0 - s).powi(2), 3.0 * s * s * (1.0 - s), s.powi(3)];
    // matrix B[i][k] = b_k(t_i); invert numerically
    let mut m = [[0.0f64; 4]; 4];
    for i in 0..4 {
        m[i] = b(t[i]);
    }
    let inv = invert4(m);
    let vals: Vec<Vec<f64>> = (0..4).map(|i| (0..4).map(|j| f(200.0 * t[i], 100.0 * t[j])).collect()).collect();
    let mut pts = Vec::new();
    for k in 0..4 {
        for l in 0..4 {
            let mut z = 0.0;
            for i in 0..4 {
                for j in 0..4 {
                    z += inv[k][i] * inv[l][j] * vals[i][j];
                }
            }
            pts.push(v(200.0 * t[k], 100.0 * t[l], z));
        }
    }
    NurbsSurface::bezier(4, 4, pts).unwrap()
}

fn invert4(a: [[f64; 4]; 4]) -> [[f64; 4]; 4] {
    let mut m = [[0.0; 8]; 4];
    for i in 0..4 {
        for j in 0..4 {
            m[i][j] = a[i][j];
        }
        m[i][4 + i] = 1.0;
    }
    for c in 0..4 {
        let p = (c..4).max_by(|&x, &y| m[x][c].abs().partial_cmp(&m[y][c].abs()).unwrap()).unwrap();
        m.swap(c, p);
        let d = m[c][c];
        for j in 0..8 {
            m[c][j] /= d;
        }
        for r in 0..4 {
            if r != c {
                let f = m[r][c];
                for j in 0..8 {
                    m[r][j] -= f * m[c][j];
                }
            }
        }
    }
    let mut out = [[0.0; 4]; 4];
    for i in 0..4 {
        for j in 0..4 {
            out[i][j] = m[i][4 + j];
        }
    }
    out
}

/// A plate x 125..200, y 0..100 at height z0, degree 3 x 3, 1 span each way (u along x, v along y).
fn plate(z0: f64) -> NurbsSurface {
    let mut pts = Vec::new();
    for i in 0..4 {
        for j in 0..4 {
            pts.push(v(125.0 + 25.0 * i as f64, 100.0 * j as f64 / 3.0, z0 + 2.0 * i as f64));
        }
    }
    NurbsSurface::bezier(4, 4, pts).unwrap()
}

/// Continuity along the slave's U0 edge against the master `f`: (max gap to the master, max normal
/// angle in degrees, max curvature difference across the edge (1/mm)).
fn measure(s: &NurbsSurface, m: &NurbsSurface) -> (f64, f64, f64) {
    let (mut gap, mut ang, mut dk): (f64, f64, f64) = (0.0, 0.0, 0.0);
    for k in 0..=10 {
        let vv = k as f64 / 10.0;
        let d = s.derivatives(0.0, vv, 2);
        let p = d[0][0];
        let (mu, mv) = surfcore::iges_read::project_uv(m, p, None);
        let q = m.point(mu, mv);
        gap = gap.max(p.distance(q));
        let dm = m.derivatives(mu, mv, 2);
        let nm = dm[1][0].cross(dm[0][1]).normalized(1e-300).unwrap();
        let ns = d[1][0].cross(d[0][1]).normalized(1e-300).unwrap();
        // atan2 of |cross| and |dot|: acos of a dot product near 1 cannot resolve less than ~1e-6 degrees
        ang = ang.max(ns.cross(nm).norm().atan2(ns.dot(nm).abs()).to_degrees());
        // normal curvature in the slave's cross direction, on both
        let t = d[1][0];
        let ks = d[2][0].dot(ns) / t.norm2();
        // the master's normal curvature in the same 3D direction
        let (g11, g12, g22) = (dm[1][0].dot(dm[1][0]), dm[1][0].dot(dm[0][1]), dm[0][1].dot(dm[0][1]));
        let (r1, r2) = (dm[1][0].dot(t), dm[0][1].dot(t));
        let det = g11 * g22 - g12 * g12;
        let (a, b) = ((g22 * r1 - g12 * r2) / det, (g11 * r2 - g12 * r1) / det);
        let tt = dm[1][0] * a + dm[0][1] * b;
        let km = (dm[2][0] * (a * a) + dm[1][1] * (2.0 * a * b) + dm[0][2] * (b * b)).dot(nm) / tt.norm2();
        dk = dk.max((ks * ns.dot(nm).signum() - km).abs());
    }
    (gap, ang, dk)
}

fn f(x: f64, y: f64) -> f64 {
    0.002 * (x - 100.0).powi(2) + 0.001 * y * y
}

#[test]
fn align_to_a_trimmed_edge_g2() {
    // master trimmed at x = 120 (u 0.6): kept part x 0..120; the slave beside it (x 125..200) goes to the
    // trim edge and continues the master across it
    let m = master(&f);
    let loop_uv = vec![(0.0, 0.0), (0.6, 0.0), (0.6, 1.0), (0.0, 1.0), (0.0, 0.0)];
    let trim_edge: Vec<(f64, f64)> = (0..=40).map(|k| (0.6, k as f64 / 40.0)).collect();
    let opts = AlignOptions { continuity: Level::G2, ..Default::default() };
    let r = align_surface_to_face(&m, &FaceTarget::Trim(trim_edge), &[loop_uv], &plate(5.0), Edge::U0, &opts, None).unwrap();
    let s = r.align.result;
    let (gap, ang, dk) = measure(&s, &m);
    assert!(gap < 1e-6 && ang < 1e-6 && dk < 1e-7, "gap {gap} angle {ang} dk {dk}");
    // the edge lies on x = 120
    for k in 0..=4 {
        let p = s.point(0.0, k as f64 / 4.0);
        assert!((p.x - 120.0).abs() < 1e-6, "{p:?}");
    }
    // it continues the master outward (x grows into the slave)
    assert!(s.point(0.1, 0.5).x > 120.0);
}

#[test]
fn align_projected_onto_an_untrimmed_surface() {
    // the slave above the master (z 30 ..), projected along -Z: its edge goes to the master at x = 125
    let m = master(&f);
    for (lvl, tol_dk) in [(Level::G0, f64::MAX), (Level::G1, f64::MAX), (Level::G2, 1e-7), (Level::G3, 1e-7)] {
        let opts = AlignOptions { continuity: lvl, ..Default::default() };
        let r = align_surface_to_face(&m, &FaceTarget::Project(v(0.0, 0.0, -1.0)), &[], &plate(30.0), Edge::U0, &opts, None).unwrap();
        let s = r.align.result;
        let (gap, ang, dk) = measure(&s, &m);
        assert!(gap < 1e-6, "{lvl:?}: gap {gap}");
        if lvl != Level::G0 {
            assert!(ang < 1e-5, "{lvl:?}: angle {ang}");
        }
        assert!(dk < tol_dk, "{lvl:?}: dk {dk}");
        for k in 0..=4 {
            let p = s.point(0.0, k as f64 / 4.0);
            assert!((p.x - 125.0).abs() < 1e-6 && (p.y - 25.0 * k as f64).abs() < 1e-6, "{lvl:?}: {p:?}");
        }
        assert_eq!(r.contact.len() > 10, true);
    }
}

#[test]
fn explicit_control_off_adds_spans_until_the_edge_follows() {
    // along y the master is quartic: the slave's single cubic span cannot follow it exactly
    let g = |x: f64, y: f64| 0.002 * (x - 100.0).powi(2) + 2e-7 * y.powi(4) - 3e-5 * y.powi(3);
    let m = master(&|x, y| g(x, y));
    // (the master itself is a bicubic fit; take its own shape as the reference)
    let opts = AlignOptions { continuity: Level::G1, ..Default::default() };
    let wavy = {
        // a master with a 2-span quartic-like ridge along y: refine a copy and lift its middle CVs
        let mut s = surfcore::ops::surface_insert_knot(&m, false, 0.5).unwrap();
        let mid = s.count_v / 2;
        for i in 0..s.count_u {
            let k = s.idx(i, mid);
            s.points[k].z += 8.0;
        }
        s
    };
    let keep = align_surface_to_face(&wavy, &FaceTarget::Project(v(0.0, 0.0, -1.0)), &[], &plate(30.0), Edge::U0, &opts, None).unwrap();
    assert!(keep.gap > 0.05, "one cubic span should not follow the ridge exactly: {}", keep.gap);
    assert_eq!(keep.align.result.count_v, 4, "Explicit Control on keeps the slave's spans");
    let fine = align_surface_to_face(&wavy, &FaceTarget::Project(v(0.0, 0.0, -1.0)), &[], &plate(30.0), Edge::U0, &opts, Some(0.001)).unwrap();
    assert!(fine.gap < 0.001 && fine.align.result.count_v > 4, "gap {} cvs {}", fine.gap, fine.align.result.count_v);
}

#[test]
fn align_to_a_side_of_a_closed_trim_loop() {
    // the whole trim loop of the master (a rectangle x 0..120 in uv, closed): the slave's edge finds the
    // side x = 120 between the closest points of its ends, G1
    let m = master(&f);
    let loop_uv = vec![(0.0, 0.0), (0.6, 0.0), (0.6, 1.0), (0.0, 1.0), (0.0, 0.0)];
    let dense: Vec<(f64, f64)> = loop_uv.windows(2)
        .flat_map(|w| (0..20).map(move |k| { let t = k as f64 / 20.0; (w[0].0 + (w[1].0 - w[0].0) * t, w[0].1 + (w[1].1 - w[0].1) * t) }))
        .chain(std::iter::once((0.0, 0.0)))
        .collect();
    let opts = AlignOptions { continuity: Level::G1, ..Default::default() };
    let r = align_surface_to_face(&m, &FaceTarget::Trim(dense), &[loop_uv], &plate(5.0), Edge::U0, &opts, None).unwrap();
    let s = r.align.result;
    let (gap, ang, _) = measure(&s, &m);
    assert!(gap < 1e-6 && ang < 1e-5, "gap {gap} angle {ang}");
    for k in 0..=4 {
        let p = s.point(0.0, k as f64 / 4.0);
        assert!((p.x - 120.0).abs() < 1e-6, "{p:?}");
    }
    // Alias (alias_check/ALIGN_FACE_2027.md): Partial off, the slave's edge runs over the trim edge's full
    // extent, corner to corner (y 0 .. 100), not to the closest points of its ends
    let (p0, p1) = (s.point(0.0, 0.0), s.point(0.0, 1.0));
    assert!(p0.y.abs() < 1e-9 && (p1.y - 100.0).abs() < 1e-9, "{p0:?} {p1:?}");
}
