// SPDX-License-Identifier: Apache-2.0
//! Curvature at and near a collapsed edge (the poles of a sphere): the value of the sphere, not the rounding.
use surfcore::surface::CurvatureKind;
use surfcore::*;

/// A rational sphere R 50 at x = 3000 (the poles at v = the ends of `kv`'s domain).
fn sphere(kv: [f64; 3]) -> NurbsSurface {
    let w = std::f64::consts::FRAC_1_SQRT_2;
    let ring = vec![0.0, 0.0, 0.0, 0.25, 0.25, 0.5, 0.5, 0.75, 0.75, 1.0, 1.0, 1.0];
    let rnd = [(1.0, 0.0), (1.0, 1.0), (0.0, 1.0), (-1.0, 1.0), (-1.0, 0.0), (-1.0, -1.0), (0.0, -1.0), (1.0, -1.0), (1.0, 0.0)];
    let rw = [1.0, w, 1.0, w, 1.0, w, 1.0, w, 1.0];
    let merid = [(0.0, -1.0), (1.0, -1.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)];
    let mw = [1.0, w, 1.0, w, 1.0];
    let (mut pts, mut ws) = (Vec::new(), Vec::new());
    for (i, &(x, y)) in rnd.iter().enumerate() {
        for (j, &(r, z)) in merid.iter().enumerate() {
            pts.push(Vec3::new(50.0 * r * x + 3000.0, 50.0 * r * y, 50.0 * z));
            ws.push(rw[i] * mw[j]);
        }
    }
    let [a, m, b] = kv;
    NurbsSurface::new(2, 2, ring, vec![a, a, a, m, m, b, b, b], 9, 5, pts, Some(ws)).unwrap()
}

const KINDS: [CurvatureKind; 7] = [
    CurvatureKind::Gaussian,
    CurvatureKind::Mean,
    CurvatureKind::PrincipalMax,
    CurvatureKind::PrincipalMin,
    CurvatureKind::Axis(0),
    CurvatureKind::Axis(1),
    CurvatureKind::Axis(2),
];

fn want(kind: CurvatureKind) -> f64 {
    if kind == CurvatureKind::Gaussian { 1.0 / 2500.0 } else { 1.0 / 50.0 }
}

#[test]
fn a_sphere_shows_one_over_fifty_at_and_beside_its_poles() {
    // the display's (u, v) are single precision: 0.1 comes as 0.10000000149, 1/3 as 0.3333333433 (before: Gaussian -6394 x the
    // true value, principal 3.4 x off at such points); and points closer to the pole than 1e-8 by themselves
    for kv in [[0.0, 0.5, 1.0], [0.1, 0.4, 0.7], [1.0 / 3.0, 0.6, 2.9]] {
        let s = sphere(kv);
        let (v0, v1) = s.domain_v();
        let mut uvs = Vec::new();
        for i in 0..=32 {
            let u = i as f64 / 32.0;
            for v in [v0, v1, v0 as f32 as f64, v1 as f32 as f64, v0 + 1e-9 * (v1 - v0), v1 - 3e-9 * (v1 - v0), v0 + 1e-7, 0.5 * (v0 + v1)] {
                uvs.push((u as f32 as f64, v));
            }
        }
        for kind in [CurvatureKind::Gaussian, CurvatureKind::Mean, CurvatureKind::PrincipalMax, CurvatureKind::PrincipalMin] {
            let got = NurbsSurface::curvatures(&[(s.clone(), uvs.clone())], kind).remove(0);
            for (k, &x) in got.iter().enumerate() {
                let tol = if (uvs[k].1 - v0).abs().min((uvs[k].1 - v1).abs()) > 1e-8 { 1e-3 } else { 1e-6 };
                // v0 + 1e-7 is a regular point 1e-7 off the pole: its own (good to 1e-3) value
                assert!((x.abs() - want(kind)).abs() <= tol * want(kind), "{kv:?} {kind:?} at {:?}: {x}", uvs[k]);
            }
        }
    }
}

#[test]
fn regular_points_keep_their_values_bit_for_bit() {
    let s = sphere([0.1, 0.4, 0.7]);
    let mut uvs = Vec::new();
    for i in 0..=20 {
        for j in 1..20 {
            uvs.push((i as f64 / 20.0, 0.1 + 0.6 * j as f64 / 20.0));
        }
    }
    // a bumpy bicubic too, its edges included (no collapsed edge: the plain frame everywhere)
    let mut pts = Vec::new();
    for i in 0..4 {
        for j in 0..4 {
            pts.push(Vec3::new(i as f64 * 30.0, j as f64 * 30.0, if (1..3).contains(&i) && (1..3).contains(&j) { 25.0 } else { (i * j) as f64 }));
        }
    }
    let b = NurbsSurface::bezier(4, 4, pts).unwrap();
    let edge: Vec<(f64, f64)> = (0..=10).flat_map(|i| {
        let t = i as f64 / 10.0;
        [(t, 0.0), (t, 1.0), (0.0, t), (1.0, t), (t, 1e-7), (t as f32 as f64, (1.0 - 1e-7) as f32 as f64)]
    }).collect();
    for kind in KINDS.into_iter().chain([CurvatureKind::U, CurvatureKind::V]) {
        for (srf, pts) in [(&s, &uvs), (&b, &edge)] {
            let got = srf.curvature_at(pts, kind);
            for (k, &(u, v)) in pts.iter().enumerate() {
                assert_eq!(got[k].to_bits(), srf.frame(u, v).curvature(kind).to_bits(), "{kind:?} at {u} {v}");
            }
        }
    }
}
