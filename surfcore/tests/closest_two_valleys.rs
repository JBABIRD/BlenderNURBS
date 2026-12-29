// SPDX-License-Identifier: Apache-2.0
//! Closest points where two places of the curve or surface are at nearly the same distance: the search went on from the nearest sample
//! only, which need not lie at the nearer place (a Deviation of 17.70 mm instead of 17.20, 2026-12-29). Compared with a dense search.
use surfcore::diagnose::{curve_closest_many, curve_curve_closest, face_closest_many, inside_loops, Face, Loops};
use surfcore::ops::surface_closest;
use surfcore::{NurbsCurve, NurbsSurface, Vec3};

const FAR: f64 = 60.0;
const FIT: [(f64, f64); 5] = [(620.0, 420.0), (458.364272011, 457.098227978), (1039.049094538, 517.212861198), (795.589669527, 383.5375433), (900.0, 480.0)];

fn bezier(p: &[(f64, f64)]) -> NurbsCurve {
    let k = (0..2 * p.len()).map(|i| if i < p.len() { 0.0 } else { 1.0 }).collect();
    NurbsCurve::new(p.len() - 1, k, p.iter().map(|p| Vec3::new(p.0, p.1, 0.0)).collect(), None).unwrap()
}

/// A wave, and its fit of degree 4 that turns back beside its start.
fn wave() -> (NurbsCurve, NurbsCurve) {
    let p = [(620.0, 420.0), (680.0, 500.0), (740.0, 420.0), (800.0, 500.0), (860.0, 420.0), (900.0, 480.0)];
    let k = vec![0.0, 0.0, 0.0, 0.0, 1.0, 2.0, 3.0, 3.0, 3.0, 3.0];
    let w = NurbsCurve::new(3, k, p.iter().map(|p| Vec3::new(p.0, p.1, 0.0)).collect(), None).unwrap();
    (w, bezier(&FIT))
}

/// The curve drawn along z, 0 .. FAR.
fn strip(c: &NurbsCurve) -> NurbsSurface {
    let p = c.points.iter().flat_map(|p| [*p, *p + Vec3::new(0.0, 0.0, FAR)]).collect();
    NurbsSurface::new(c.degree, 1, c.knots.clone(), vec![0.0, 0.0, 1.0, 1.0], c.points.len(), 2, p, None).unwrap()
}

/// Points of the wave's first part and their true distances from the fit.
fn queries() -> (NurbsCurve, Vec<Vec3>, Vec<f64>) {
    let (w, f) = wave();
    let fine: Vec<Vec3> = (0..=40000).map(|i| f.point(i as f64 / 40000.0)).collect();
    let q: Vec<Vec3> = (0..=300).map(|i| w.point(0.18 * i as f64 / 300.0)).collect();
    let d = q.iter().map(|q| fine.iter().map(|p| p.distance(*q)).fold(f64::MAX, f64::min)).collect();
    (f, q, d)
}

/// Too far by more than 0.01 um (nearer than the dense search is right: the places found lie on the shape).
fn check(name: &str, got: Vec<f64>, want: &[f64]) {
    let bad: Vec<(usize, f64)> = got.iter().zip(want).map(|(a, b)| a - b).enumerate().filter(|x| x.1 > 1e-5).collect();
    assert!(got.len() == want.len() && bad.is_empty(), "{name}: {} of {} wrong {bad:?}", bad.len(), want.len());
}

#[test]
fn curve() {
    let (f, q, want) = queries();
    check("one by one", q.iter().map(|q| f.point(f.closest_param(*q)).distance(*q)).collect(), &want);
    check("many", curve_closest_many(&f, &q).iter().zip(&q).map(|(a, q)| a.1.distance(*q)).collect(), &want);
}

#[test]
fn two_curves() {
    let (f, q, want) = queries();
    let up = |q: &Vec3| NurbsCurve::new(1, vec![0.0, 0.0, 1.0, 1.0], vec![*q - Vec3::new(0.0, 0.0, 30.0), *q + Vec3::new(0.0, 0.0, 20.0)], None).unwrap();
    check("curve to line", q.iter().map(|q| curve_curve_closest(&f, &up(q)).2).collect(), &want);
}

#[test]
fn surface() {
    // waves of many shapes
    let mut x = 88172645463325252u64;
    let mut any = || {
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        (x >> 11) as f64 / (1u64 << 53) as f64
    };
    let none = Loops::new();
    let (mut far, mut far_one, mut want) = (vec![], vec![], vec![]);
    for _ in 0..60 {
        let f = bezier(&(0..7).map(|i| (30.0 * i as f64, 300.0 * any() - 150.0)).collect::<Vec<_>>());
        let s = strip(&f);
        let fine: Vec<Vec3> = (0..=4000).map(|i| f.point(i as f64 / 4000.0)).collect();
        let q: Vec<Vec3> = (0..100).map(|_| Vec3::new(180.0 * any(), 120.0 * any() - 60.0, 0.4 * FAR)).collect();
        let flat = |q: &Vec3| Vec3::new(q.x, q.y, 0.0);
        want.extend(q.iter().map(|q| fine.iter().map(|p| p.distance(flat(q))).fold(f64::MAX, f64::min)));
        far.extend(face_closest_many(&Face::new(&s, &none), &q).iter().map(|c| c.dist));
        far_one.extend(q.iter().map(|q| surface_closest(&s, *q).2));
    }
    check("face_closest_many", far, &want);
    check("surface_closest", far_one, &want);
}

/// Two bumps, the nearer one trimmed away: the other one is nearer than the border of the trim.
#[test]
fn trimmed_surface() {
    let s = strip(&bezier(&[(0.0, 0.0), (40.0, 160.0), (100.0, -160.0), (160.0, 160.0), (200.0, 0.0)]));
    let loops: Loops = vec![vec![(0.45, 0.0), (1.0, 0.0), (1.0, 1.0), (0.45, 1.0)]];
    let face = Face::new(&s, &loops);
    let fine: Vec<Vec3> = (0..=4000).map(|i| (i as f64 / 4000.0, 0.5)).filter(|uv| inside_loops(&loops, *uv) || uv.0 == 0.45).map(|(u, v)| s.point(u, v)).collect();
    let q: Vec<Vec3> = (0..=80).map(|i| Vec3::new(60.0 + 0.5 * i as f64, 90.0, 0.5 * FAR)).collect();
    let want: Vec<f64> = q.iter().map(|q| fine.iter().map(|p| p.distance(*q)).fold(f64::MAX, f64::min)).collect();
    let got: Vec<f64> = q.iter().map(|q| face.closest(*q, None).dist).collect();
    let bad = got.iter().zip(&want).filter(|(a, b)| (*a - *b).abs() > 1e-3).count();
    assert!(bad == 0, "{bad} of {} wrong", q.len());
}

/// A sharp ridge inside (a knot repeated three times): the search stopped there.
#[test]
fn ridge() {
    let k = vec![0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 2.0, 2.0, 2.0, 2.0];
    let p = [(0.0, 0.0), (30.0, 30.0), (60.0, 55.0), (100.0, 70.0), (125.0, 20.0), (160.0, 5.0), (200.0, 0.0)];
    let f = NurbsCurve::new(3, k, p.iter().map(|p| Vec3::new(p.0, p.1, 0.0)).collect(), None).unwrap();
    let s = strip(&f);
    let fine: Vec<Vec3> = (0..=40000).map(|i| f.point(i as f64 / 20000.0)).collect();
    let q: Vec<Vec3> = (0..=400).map(|i| Vec3::new(60.0 + 0.2 * i as f64, if i % 2 == 0 { 30.0 } else { 80.0 }, 0.0)).collect();
    let want: Vec<f64> = q.iter().map(|q| fine.iter().map(|p| p.distance(*q)).fold(f64::MAX, f64::min)).collect();
    let q: Vec<Vec3> = q.iter().map(|q| *q + Vec3::new(0.0, 0.0, 0.3 * FAR)).collect();
    let none = Loops::new();
    check("ridge, one", q.iter().map(|q| Face::new(&s, &none).closest(*q, None).dist).collect(), &want);
    check("ridge, many", face_closest_many(&Face::new(&s, &none), &q).iter().map(|c| c.dist).collect(), &want);
    check("ridge, surface_closest", q.iter().map(|q| surface_closest(&s, *q).2).collect(), &want);
}

/// A place that every sample is equally far from, and a point on the curve.
#[test]
fn circle() {
    let k = 0.5f64.sqrt();
    let p = [(1., 0.), (1., 1.), (0., 1.), (-1., 1.), (-1., 0.), (-1., -1.), (0., -1.), (1., -1.), (1., 0.)].iter().map(|p| Vec3::new(100. * p.0, 100. * p.1, 0.)).collect();
    let c = NurbsCurve::new(2, vec![0., 0., 0., 1., 1., 2., 2., 3., 3., 4., 4., 4.], p, Some(vec![1., k, 1., k, 1., k, 1., k, 1.])).unwrap();
    for i in 0..50 {
        let q = Vec3::new(1e-7 * i as f64, 0.0, 0.0);
        assert!((c.point(c.closest_param(q)).distance(q) - (100.0 - 1e-7 * i as f64)).abs() < 1e-9);
        let on = c.point(0.08 * i as f64);
        assert!(c.point(c.closest_param(on)).distance(on) < 1e-9);
    }
}
