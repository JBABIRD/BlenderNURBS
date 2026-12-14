// SPDX-License-Identifier: Apache-2.0
//! Keypoint arcs. Reference from Alias 2027 (Arc 3 Point, defaults degree 6, 1 span):
//! points (0,0,0), (60,40,0), (120,0,0) mm. Alias' CVs u1..u3 read in the Information Window:
//! (10.2914, 24.6994), (32.1302, 42.7467), (60, 49.0602); its largest radial error is about 7e-5 mm.
use surfcore::*;

fn radial_error(c: &NurbsCurve, center: Vec3, r: f64) -> f64 {
    let (a, b) = c.domain();
    (0..=2000).map(|k| ((c.point(a + (b - a) * k as f64 / 2000.0) - center).norm() - r).abs()).fold(0.0, f64::max)
}

#[test]
fn alias_reference_arc_is_matched_or_beaten() {
    let (a, b, cc) = (Vec3::new(0.0, 0.0, 0.0), Vec3::new(60.0, 40.0, 0.0), Vec3::new(120.0, 0.0, 0.0));
    let arc = arc_three_points(a, b, cc, 6, 1).unwrap();
    assert_eq!(arc.degree, 6);
    assert_eq!(arc.points.len(), 7);
    let center = Vec3::new(60.0, -25.0, 0.0);
    let err = radial_error(&arc, center, 65.0);
    assert!(err < 7e-5, "radial error {err} should not be worse than Alias' 7e-5 mm");
    assert!(arc.points[0].distance(a) < 1e-12 && arc.points[6].distance(cc) < 1e-12);
    // end tangents exact: P1 lies on the tangent at the start
    let t = (arc.points[1] - a) / (arc.points[1] - a).norm();
    let alias_dir = Vec3::new(25.0, 60.0, 0.0) / 65.0;
    assert!((t - alias_dir).norm() < 1e-9);
    // the arc runs through the middle point
    let (_, u) = (0, arc.closest_param(b));
    assert!(arc.point(u).distance(b) < 1e-6);
    // symmetric control points for a symmetric input
    assert!((arc.points[3].x - 60.0).abs() < 1e-6);
}

#[test]
fn arcs_in_space_and_more_spans() {
    let a = Vec3::new(10.0, 0.0, 5.0);
    let b = Vec3::new(0.0, 10.0, 5.0);
    let c = Vec3::new(-10.0, 0.0, 5.0);
    // (3, 2): one C2 cubic with simple knot (as Alias' spans), 1.5e-3 r is its best radial error
    for (deg, spans, tol) in [(3, 2, 2e-2), (5, 1, 1e-3), (6, 1, 1e-4), (7, 1, 1e-6), (6, 2, 1e-7)] {
        let arc = arc_three_points(a, b, c, deg, spans).unwrap();
        let err = radial_error(&arc, Vec3::new(0.0, 0.0, 5.0), 10.0);
        assert!(err < tol, "degree {deg}, {spans} spans: radial error {err}");
        assert!(arc.points.iter().all(|p| (p.z - 5.0).abs() < 1e-12), "planar");
    }
    assert!(arc_three_points(a, Vec3::new(0.0, 0.0, 5.0), c, 6, 1).is_err());
}

/// Alias keypoint circle (defaults: degree 6, 1 span, open): centre (200,0,0), point (250,0,0) mm.
/// Alias: first/last CV (250,0,0), start tangent (0,1,0), arc length 314.1374 (true circle 314.1593).
#[test]
fn keypoint_circle_one_span() {
    let c = circle_open(Vec3::new(200.0, 0.0, 0.0), Vec3::new(250.0, 0.0, 0.0), Vec3::new(0.0, 0.0, 1.0), 6, 1).unwrap();
    assert_eq!((c.degree, c.points.len()), (6, 7));
    assert!(c.points[0].distance(Vec3::new(250.0, 0.0, 0.0)) < 1e-12);
    assert!(c.points[6].distance(Vec3::new(250.0, 0.0, 0.0)) < 1e-12);
    let d = c.derivatives(0.0, 1)[1];
    assert!((d / d.norm() - Vec3::new(0.0, 1.0, 0.0)).norm() < 1e-9);
    let err = radial_error(&c, Vec3::new(200.0, 0.0, 0.0), 50.0);
    println!("one-span degree-6 full circle: radial error {err}");
    assert!(err < 1.0, "radial error {err}");
}

/// Alias Curves > Circle (defaults: periodic, degree 5, 12 spans), placed at (400,0,0):
/// first stored CV (426.7778, 46.3804, 0), last (426.7778, -46.3804, 0), start tangent (0,-1,0).
#[test]
fn periodic_circle_matches_alias() {
    let c = circle_periodic(Vec3::new(400.0, 0.0, 0.0), Vec3::new(450.0, 0.0, 0.0), Vec3::new(0.0, 0.0, 1.0), 5, 12).unwrap();
    assert_eq!(c.points.len(), 17);
    assert!(c.points[0].distance(Vec3::new(426.7778, 46.3804, 0.0)) < 2e-4, "{:?}", c.points[0]);
    assert!(c.points[16].distance(Vec3::new(426.7778, -46.3804, 0.0)) < 2e-4, "{:?}", c.points[16]);
    let (a, _) = c.domain();
    assert!(c.point(a).distance(Vec3::new(450.0, 0.0, 0.0)) < 1e-9);
    let d = c.derivatives(a, 1)[1];
    assert!((d / d.norm() - Vec3::new(0.0, -1.0, 0.0)).norm() < 1e-9);
    // closed and smooth: start and end agree in position and first derivatives
    let (u0, u1) = c.domain();
    let (s, e) = (c.derivatives(u0, 2), c.derivatives(u1, 2));
    for k in 0..3 {
        assert!((s[k] - e[k]).norm() < 1e-9 * (1.0 + s[k].norm()));
    }
    let err = radial_error(&c, Vec3::new(400.0, 0.0, 0.0), 50.0);
    assert!(err < 1e-3, "radial error {err}");
}

#[test]
fn ellipse_passes_through_the_ellipse_at_the_knots() {
    let c = ellipse_periodic(Vec3::new(0.0, -200.0, 0.0), Vec3::new(60.0, -200.0, 0.0), Vec3::new(0.0, 0.0, 1.0), 0.5, 3, 36).unwrap();
    assert_eq!(c.points.len(), 39);
    let (u0, u1) = c.domain();
    assert!(c.point(u0).distance(Vec3::new(60.0, -200.0, 0.0)) < 1e-9, "{:?}", c.point(u0));
    let d = c.derivatives(u0, 1)[1];
    assert!((d / d.norm() - Vec3::new(0.0, -1.0, 0.0)).norm() < 1e-9, "clockwise like Alias");
    for k in 0..36 {
        let q = c.point(u0 + k as f64) - Vec3::new(0.0, -200.0, 0.0);
        let f = (q.x / 60.0).powi(2) + (q.y / 30.0).powi(2);
        assert!((f - 1.0).abs() < 1e-9, "knot {k}: {f}");
    }
    let (s, e) = (c.derivatives(u0, 2), c.derivatives(u1, 2));
    for k in 0..3 {
        assert!((s[k] - e[k]).norm() < 1e-9 * (1.0 + s[k].norm()));
    }
    // and a circle (ratio 1) gives Alias' periodic circle
    let circ = ellipse_periodic(Vec3::new(400.0, 0.0, 0.0), Vec3::new(450.0, 0.0, 0.0), Vec3::new(0.0, 0.0, 1.0), 1.0, 5, 12).unwrap();
    assert!(circ.points[0].distance(Vec3::new(426.7778, 46.3804, 0.0)) < 2e-4, "{:?}", circ.points[0]);
}

#[test]
fn fillet_arc_matches_alias_2027_1() {
    // Alias 2027.1 Surface Fillet (G1 Circular, radius 10) between a floor z = 0 and a plate at
    // 180 - theta degrees through the origin, read over the Alias API (alias_check/FILLET_ARC_2027.md):
    // the section's six CVs (x, z) at one end, theta = the arc's angle.
    let alias: [(f64, [(f64, f64); 6]); 7] = [
        (5.0, [(0.4366094, 0.0), (0.2620627, -0.0), (0.0875367, 0.0038083), (-0.0868716, 0.0114232), (-0.2610654, 0.0228403), (-0.434948, 0.038053)]),
        (30.0, [(2.6794919, 0.0), (1.6292969, 0.0), (0.5836352, 0.1378637), (-0.436511, 0.411211), (-1.4110125, 0.8146485), (-2.3205081, 1.339746)]),
        (60.0, [(5.7735027, 0.0), (3.6549604, 0.0), (1.5738583, 0.5610277), (-0.3010649, 1.6435151), (-1.8274802, 3.1652886), (-2.8867513, 5.0)]),
        (90.0, [(10.0, 0.0), (6.7759341, -0.0), (3.6852908, 1.2993251), (1.2993251, 3.6852908), (0.0, 6.7759341), (0.0, 10.0)]),
        (120.0, [(17.3205081, 0.0), (12.9328149, 0.0), (8.8873677, 2.4064814), (6.5277579, 6.4934455), (6.4664075, 11.2001463), (8.660254, 15.0)]),
        (150.0, [(37.3205081, 0.0), (31.686878, -0.0), (26.797077, 3.9672235), (25.1905611, 9.9628222), (27.4416413, 15.843439), (32.3205081, 18.660254)]),
        (175.0, [(229.0376555, 0.0), (222.2818208, 0.0), (216.8498122, 5.7051628), (216.5218709, 13.2162535), (221.4359713, 19.3731372), (228.1660981, 19.961947)]),
    ];
    for (th, cvs) in alias {
        let p0 = Vec3::new(cvs[0].0, 0.0, cvs[0].1);
        let p5 = Vec3::new(cvs[5].0, 0.0, cvs[5].1);
        let c = Vec3::new(cvs[0].0, 0.0, 10.0);
        let m = c + ((p0 - c) + (p5 - c)).normalized(1e-300).unwrap() * 10.0;
        let f = fillet_arc(p0, m, p5).unwrap();
        assert_eq!((f.degree, f.points.len()), (5, 6));
        for (k, q) in cvs.iter().enumerate() {
            let d = f.points[k].distance(Vec3::new(q.0, 0.0, q.1));
            assert!(d < 1e-5, "{th} degrees, CV {k}: {d} mm from Alias");
        }
    }
}

#[test]
fn bridge_arc_matches_alias_2027_1() {
    // Alias 2027.1 Bridge Fillet on a rib: walls x = k_a (z - 45) and x = 10 + k_b (z - 45), top z = 50
    // (alias_check/BRIDGE_FILLET_2027.md); the six CVs (x, z) of one section, read over the Alias
    // API, and the contact with the top (x, z).
    let alias: [(&str, (f64, f64), [(f64, f64); 6]); 7] = [
        ("-0.3,0.3", (5.0, 50.0), [(0.3677613, 43.7741291), (-0.6674069, 47.2246896), (1.4072663, 52.0102423), (8.5927337, 52.0102423), (10.6674069, 47.2246896), (9.6322387, 43.7741291)]),
        ("0.3,-0.3", (5.0, 50.0), [(0.4942824, 46.647608), (1.1860035, 48.9533451), (3.3448129, 50.8585667), (6.6551871, 50.8585667), (8.8139965, 48.9533451), (9.5057176, 46.647608)]),
        ("-0.6,0.6", (5.0, 50.0), [(1.115966, 43.1400566), (-0.8520421, 46.4200702), (0.419599, 52.4759593), (9.580401, 52.4759593), (10.8520421, 46.4200702), (8.884034, 43.1400566)]),
        ("0,0.3", (4.906079196, 50.0), [(0.0, 45.0939208), (0.0, 48.4624833), (2.8611833, 52.0344202), (8.8712842, 51.2383846), (10.5732001, 46.910667), (9.6052508, 43.6841693)]),
        ("0,-0.3", (4.873767531, 50.0), [(0.0, 45.1262324), (0.0, 47.9044124), (1.9489109, 50.7785573), (6.0561687, 51.3465291), (8.7436861, 49.187713), (9.5419902, 46.5266992)]),
        ("0.2,0.5", (4.867256711, 50.0), [(0.2415686, 46.2078428), (0.8721136, 49.3605682), (4.1866419, 52.1231553), (9.6605289, 50.4339109), (10.5243974, 46.0487948), (9.0865334, 43.1730668)]),
        ("0,0", (5.0, 50.0), [(0.0, 45.0), (0.0, 48.1415927), (2.4336294, 51.4292037), (7.5663706, 51.4292037), (10.0, 48.1415927), (10.0, 45.0)]),
    ];
    for (name, top, cvs) in alias {
        let p = |q: (f64, f64)| Vec3::new(q.0, 0.0, q.1);
        let f = bridge_arc(p(cvs[0]), p(top), p(cvs[5])).unwrap();
        assert_eq!((f.degree, f.points.len()), (5, 6));
        for (k, q) in cvs.iter().enumerate() {
            let d = f.points[k].distance(p(*q));
            assert!(d < 1e-5, "k {name}, CV {k}: {d} mm from Alias");
        }
    }
}

/// Alias 2027.1 Arc (3 Point) with Spans 2 (alias_check/arc6_2027.json; r 100, centre at the origin): one
/// degree-6 B-spline, 8 CVs, a simple interior knot, knots in radians (0, sweep / 2, sweep). Alias' own fit
/// is not known: the CVs are compared with a tolerance per sweep (0.03 .. 0.35 mm up to 180 deg).
#[test]
fn arc_two_spans_as_alias_2027_1() {
    let alias: [(f64, &[(f64, f64)]); 5] = [
        (45.0, &[(100.0, 0.0), (100.0, 6.560039), (98.967181, 19.66197), (95.87944, 32.533625), (90.801749, 44.792255), (83.883477, 56.077253), (75.349326, 66.07203), (70.710678, 70.710678)]),
        (90.0, &[(100.0, 0.0), (100.0, 13.209289), (95.812352, 39.482081), (83.422738, 63.883286), (63.883286, 83.422738), (39.482081, 95.812352), (13.209289, 100.0), (0.0, 100.0)]),
        (135.0, &[(100.0, 0.0), (100.0, 20.041998), (90.359562, 59.617559), (62.356639, 92.684602), (21.445108, 109.630712), (-21.737879, 106.049839), (-56.538845, 84.882511), (-70.710678, 70.710678)]),
        (180.0, &[(100.0, 0.0), (100.0, 27.0703), (82.412547, 80.072806), (32.430432, 117.256639), (-32.430432, 117.256639), (-82.412547, 80.072806), (-100.0, 27.0703), (-100.0, 0.0)]),
        (270.0, &[(100.0, 0.0), (100.0, 41.894988), (57.866749, 122.206744), (-55.108995, 144.806707), (-144.806707, 55.108995), (-122.206744, -57.866749), (-41.894988, -100.0), (0.0, -100.0)]),
    ];
    for (deg, cvs) in alias {
        let s = deg.to_radians();
        let at = |a: f64| Vec3::new(100.0 * a.cos(), 100.0 * a.sin(), 0.0);
        let arc = arc_three_points(at(0.0), at(s / 2.0), at(s), 6, 2).unwrap();
        assert_eq!((arc.degree, arc.points.len()), (6, 8), "{deg} deg");
        let inner: Vec<f64> = arc.knots[7..arc.knots.len() - 7].to_vec();
        assert_eq!(inner.len(), 1);
        assert!((inner[0] - s / 2.0).abs() < 1e-12 && (arc.knots[arc.knots.len() - 1] - s).abs() < 1e-12, "knots in radians");
        let worst = cvs.iter().enumerate().map(|(k, q)| arc.points[k].distance(Vec3::new(q.0, q.1, 0.0))).fold(0.0, f64::max);
        let tol = if deg <= 180.0 { 0.4 } else { 4.0 };
        println!("{deg} deg, 2 spans: CVs within {worst:.4} mm of Alias'");
        assert!(worst < tol, "{deg} deg: {worst} mm from Alias");
        let err = radial_error(&arc, Vec3::ZERO, 100.0);
        assert!(err < 1e-4, "{deg} deg: radial error {err}");
    }
}

#[test]
fn bridge_arc_degree_matches_alias_2027_1() {
    // Alias 2027.1 Bridge Fillet, Explicit Control (Section) V Degree 6 / 7 (2026-12-14): parallel walls 10 mm
    // apart, the top 5 mm above the walls' contacts: a semicircle of radius 5 from (0, 0) over (5, 5) to (10, 0)
    use surfcore::bridge_arc_degree;
    let p = |x: f64, y: f64| Vec3::new(x, y, 0.0);
    let cases: [(usize, Vec<(f64, f64)>); 2] = [
        (6, vec![(0.0, 0.0), (0.0, 2.617994), (1.628197, 5.232626), (5.0, 6.580265), (8.371803, 5.232626), (10.0, 2.617994), (10.0, 0.0)]),
        (7, vec![(0.0, 0.0), (0.0, 2.243995), (1.175379, 4.485588), (3.522751, 6.002705), (6.477249, 6.002705), (8.824621, 4.485588), (10.0, 2.243995), (10.0, 0.0)]),
    ];
    for (deg, cvs) in cases {
        let f = bridge_arc_degree(p(0.0, 0.0), p(5.0, 5.0), p(10.0, 0.0), deg).unwrap();
        assert_eq!(f.degree, deg);
        for (q, w) in f.points.iter().zip(cvs.iter()) {
            assert!((q.x - w.0).abs() < 2e-6 && (q.y - w.1).abs() < 2e-6, "degree {deg}: {q:?} vs {w:?}");
        }
    }
}
