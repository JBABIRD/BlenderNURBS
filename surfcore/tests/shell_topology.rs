// SPDX-License-Identifier: Apache-2.0
//! Shared edges where the faces do not meet corner to corner: a long edge beside short ones, closed bands with their seams apart.
use surfcore::shell_topology::{build, build_tight, Topology};
use surfcore::{NurbsSurface, Vec3};

const SQUARE: [(f64, f64); 4] = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)];

/// A bilinear face on z = bend * x^2, cubic in u.
fn face(x0: f64, x1: f64, y0: f64, y1: f64, bend: f64) -> NurbsSurface {
    let k = vec![0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0];
    let d = x1 - x0;
    // the CVs of x -> bend x^2 over x0 .. x1
    let z = [x0 * x0, x0 * x0 + 2.0 * x0 * d / 3.0, x0 * x0 + 4.0 * x0 * d / 3.0 + d * d / 3.0, x1 * x1];
    let p = (0..4).flat_map(|i| [y0, y1].map(|y| Vec3::new(x0 + d * i as f64 / 3.0, y, bend * z[i]))).collect();
    NurbsSurface::new(3, 1, k, vec![0.0, 0.0, 1.0, 1.0], 4, 2, p, None).unwrap()
}

/// A tube of radius 30 round z whose seam lies at the angle `at`.
fn band(at: f64, z0: f64, z1: f64) -> NurbsSurface {
    let (w, r) = (0.5f64.sqrt(), 30.0);
    let mut p = Vec::new();
    let mut ws = Vec::new();
    for i in 0..9 {
        let a = at + std::f64::consts::FRAC_PI_4 * i as f64;
        let c = if i % 2 == 1 { r / w } else { r };
        for z in [z0, z1] {
            p.push(Vec3::new(c * a.cos(), c * a.sin(), z));
            ws.push(if i % 2 == 1 { w } else { 1.0 });
        }
    }
    let k = vec![0.0, 0.0, 0.0, 0.25, 0.25, 0.5, 0.5, 0.75, 0.75, 1.0, 1.0, 1.0];
    NurbsSurface::new(2, 1, k, vec![0.0, 0.0, 1.0, 1.0], 9, 2, p, Some(ws)).unwrap()
}

fn shared(t: &Topology) -> usize {
    t.edges.len() - t.free
}

#[test]
fn a_short_edge_ends_exactly_beside_a_long_one() {
    let s = [face(0.0, 100.0, 0.0, 50.0, 0.004), face(0.0, 37.123, 50.0, 90.0, 0.004), face(37.123, 100.0, 50.0, 90.0, 0.004)];
    let f: Vec<_> = s.iter().map(|s| (s, vec![SQUARE.to_vec()])).collect();
    let want = Vec3::new(37.123, 50.0, 0.004 * 37.123 * 37.123);
    for tol in [0.01, 0.1, 0.2] {
        for t in [build(&f, tol), build_tight(&f, tol).0] {
            assert_eq!(shared(&t), 3, "tolerance {tol}");
            let d = t.vertices.iter().map(|v| v.distance(want)).fold(f64::INFINITY, f64::min);
            assert!(d < 1e-9, "tolerance {tol}: the vertex is {d} off");
        }
    }
}

#[test]
fn closed_bands_with_their_seams_apart_share_their_ring() {
    for turn in [0.0, 0.1, 1.234, 3.0] {
        let s = [band(0.3, 0.0, 20.0), band(0.3 + turn, 20.0, 45.0), band(2.0, 45.0, 60.0)];
        let f: Vec<_> = s.iter().map(|s| (s, vec![SQUARE.to_vec()])).collect();
        let t = build(&f, 0.1);
        assert_eq!(t.free, 2, "turned by {turn}: only the outer rings are open");
    }
}
