// SPDX-License-Identifier: Apache-2.0
//! Surface Fillet's Flow Control and Modify Range: the numbers recorded in Alias 2027.1 (alias_check/FILLET_FLOW_2027.md).
//! Floor z = 0 (x 0..100), wall x = 60 (z -20..60), G1 Circular, radius 10 mm: contacts at x 50 and z 10.
use surfcore::build::fillet_flow;
use surfcore::fillet_flow::{Flow, Flows};
use surfcore::fillet_sets::{fillet_sets, FilletOptions, FilletPiece};
use surfcore::surface::NurbsSurface;
use surfcore::vec3::Vec3;

fn v(x: f64, y: f64, z: f64) -> Vec3 {
    Vec3::new(x, y, z)
}

/// An end edge: its y at the contact line and its slope (floor: dy/dx, wall: dy/dz).
type Edge = (f64, f64);

/// The floor between two end edges.
fn floor(e0: Edge, e1: Edge) -> NurbsSurface {
    let y = |e: Edge, x: f64| e.0 + e.1 * (x - 50.0);
    NurbsSurface::bezier(2, 2, vec![v(0.0, y(e0, 0.0), 0.0), v(0.0, y(e1, 0.0), 0.0), v(100.0, y(e0, 100.0), 0.0), v(100.0, y(e1, 100.0), 0.0)]).unwrap()
}

/// The wall, leaning so that the corner has the angle `deg`; its contact lies `d` from the corner.
fn wall_at(e0: Edge, e1: Edge, deg: f64, d: f64) -> NurbsSurface {
    let (c, s) = (deg.to_radians().cos(), deg.to_radians().sin());
    let p = |e: Edge, h: f64| v(60.0 - c * h, e.0 + e.1 * (h - d), s * h);
    NurbsSurface::bezier(2, 2, vec![p(e0, -20.0), p(e1, -20.0), p(e0, 60.0), p(e1, 60.0)]).unwrap()
}

fn wall(e0: Edge, e1: Edge) -> NurbsSurface {
    wall_at(e0, e1, 90.0, 10.0)
}

fn flat(y: f64) -> Edge {
    (y, 0.0)
}

/// The corner x < 60, z > 0: the side of each surface its normal has to point to.
fn side(s: &NurbsSurface, to: Vec3) -> f64 {
    let (_, n) = s.point_normal(0.5, 0.5);
    n.dot(to).signum()
}

fn fillet_r(w: &NurbsSurface, f: &NurbsSurface, r: f64, fl: &Flows) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>), surfcore::Error> {
    let none = Vec::new();
    fillet_flow(w, f, r, side(w, v(-1.0, 0.0, 0.2)), side(f, v(0.0, 0.0, 1.0)), [&none, &none], fl)
}

fn fillet(w: &NurbsSurface, f: &NurbsSurface, fl: &Flows) -> NurbsSurface {
    fillet_r(w, f, 10.0, fl).unwrap().0
}

/// y of the end row's CVs from the wall's contact to the floor's: the end at the larger (`top`) or smaller y.
fn ys(s: &NurbsSurface, top: bool) -> Vec<f64> {
    assert!((s.point(0.0, 0.5).x - 60.0).abs() < 1e-6 || s.point(0.0, 0.5).z > 1.0, "the wall is first");
    let n = s.count_v;
    let last = (s.cp(0, n - 1).y > s.cp(0, 0).y) == top;
    (0..s.count_u).map(|i| s.cp(i, if last { n - 1 } else { 0 }).y).collect()
}

fn same(got: &[f64], want: &[f64], tol: f64, what: &str) {
    assert_eq!(got.len(), want.len(), "{what}");
    for (g, w) in got.iter().zip(want) {
        assert!((g - w).abs() < tol, "{what}: {got:.4?} against Alias' {want:?}");
    }
}

const TOL: f64 = 0.0035;

/// Edges nearly along the fillet (recorded 2026-12-27): up to 80 degrees off square Edge Align takes their direction, beyond that it leaves the
/// surface toward the end of the other one.
#[test]
fn steep_edges_as_alias() {
    let lo = flat(-700.0);
    let fl = Flows { steep: true, held: true, ..Flows::all(Flow::EdgeAlign) };
    for (ew, ef, want) in [
        (flat(100.0), (100.0, 5.6), [100.0, 100.0, 109.027, 118.055, 118.055, 100.0]),
        (flat(100.0), (100.0, 5.8), [100.0; 6]),
        (flat(100.0), (140.0, 5.5), [100.0, 100.0, 120.8816, 145.7169, 157.7323, 140.0]),
        (flat(100.0), (140.0, 8.0), [100.0, 100.0, 105.5673, 115.0883, 127.1038, 140.0]),
        (flat(100.0), (60.0, 8.0), [100.0, 100.0, 94.4327, 84.9117, 72.8963, 60.0]),
        (flat(100.0), (140.0, -8.0), [100.0, 100.0, 105.5673, 115.0883, 127.1038, 140.0]),
        ((100.0, 1.0), (100.0, 7.0), [100.0, 96.7759, 96.7759, 98.388, 100.0, 100.0]),
        ((100.0, 7.0), (100.0, 1.0), [100.0, 100.0, 101.612, 103.2241, 103.2241, 100.0]),
    ] {
        same(&ys(&fillet(&wall(lo, ew), &floor(lo, ef), &fl), true), &want, 0.001, "steep edge");
    }
    // corners of 60 and 120 degrees
    for (deg, want) in [(60.0f64, [100.0, 100.0, 101.9165, 107.6847, 119.7341, 140.0]), (120.0, [100.0, 100.0, 107.1105, 118.2119, 130.2149, 140.0])] {
        let d = 10.0 / (0.5 * deg.to_radians()).tan();
        let y = |x: f64| 140.0 + 8.0 * (x - (60.0 - d));
        let f = NurbsSurface::bezier(2, 2, vec![v(0.0, -700.0, 0.0), v(0.0, y(0.0), 0.0), v(100.0, -700.0, 0.0), v(100.0, y(100.0), 0.0)]).unwrap();
        same(&ys(&fillet(&wall_at(lo, flat(100.0), deg, d), &f, &fl), true), &want, 0.05, "steep edge, other corner");
    }
}

/// An edge that runs on by 9 per length: the contact's end is on the wall's edge (until v0.484.0 up to 3.5 mm beyond it: the nearest place on the
/// wall was looked for along its sides one after the other and stopped at a corner).
#[test]
fn steep_edges_end_on_the_edge() {
    let fl = Flows { steep: true, held: true, ..Flows::all(Flow::EdgeAlign) };
    for deg in [60.0f64, 90.0, 120.0, 150.0] {
        for (slope, r) in [(9.0, 10.0), (9.0, 3.0), (-9.0, 10.0), (-9.0, 3.0)] {
            let d = r / (0.5 * deg.to_radians()).tan();
            let f = NurbsSurface::bezier(2, 2, vec![v(0.0, -700.0, 0.0), v(0.0, 140.0, 0.0), v(100.0, -700.0, 0.0), v(100.0, 140.0, 0.0)]).unwrap();
            let g = fillet_r(&wall_at(flat(-700.0), (100.0, slope), deg, d), &f, r, &fl).unwrap().0;
            let got = [0.0, 1.0].map(|u| g.point(u, 0.0).y.max(g.point(u, 1.0).y));
            assert!((got[0] - 100.0).abs() < 1e-4 && (got[1] - 140.0).abs() < 1e-4, "corner {deg}, slope {slope}, radius {r}: {got:.4?}");
        }
    }
}

/// The nearest place on a flat surface whose sides meet at 4 to 90 degrees, from places inside and around it.
#[test]
fn nearest_place_on_sheared_surfaces() {
    for slope in [0.0, 3.0, 9.0, -9.0, 15.0] {
        for (h, l) in [(100.0, 1000.0), (10.0, 800.0), (10.0, 160.0)] {
            let s = NurbsSurface::bezier(2, 2, vec![v(0.0, 0.0, 0.0), v(0.0, l, 0.0), v(h, 0.0, 0.0), v(h, l + slope * h, 0.0)]).unwrap();
            let sides = [(s.cp(0, 0), s.cp(1, 0)), (s.cp(1, 0), s.cp(1, 1)), (s.cp(1, 1), s.cp(0, 1)), (s.cp(0, 1), s.cp(0, 0))];
            for i in 0..30 {
                for j in 0..40 {
                    let q = v(h * (i as f64 / 24.0 - 0.1), l * (j as f64 / 28.0 - 0.1), 0.0);
                    let inside = q.x >= 0.0 && q.x <= h && q.y >= 0.0 && q.y <= l + slope * q.x;
                    let want = if inside { 0.0 } else {
                        sides.iter().map(|&(a, b)| (a + (b - a) * ((q - a).dot(b - a) / (b - a).dot(b - a)).clamp(0.0, 1.0)).distance(q)).fold(f64::MAX, f64::min)
                    };
                    let (x, y) = surfcore::iges_read::project_uv(&s, q, None);
                    assert!((s.point(x, y).distance(q) - want).abs() < 1e-6, "slope {slope}, {h} x {l}, {q:?}: {} instead of {want}", s.point(x, y).distance(q));
                }
            }
        }
    }
}

#[test]
fn ends_as_alias() {
    let (w, f) = (wall(flat(10.0), flat(90.0)), floor(flat(0.0), flat(100.0)));
    for (flow, lo, hi) in [(Flow::Default, 10.0, 90.0), (Flow::Extend, 0.0, 100.0)] {
        let s = fillet(&w, &f, &Flows::all(flow));
        same(&ys(&s, true), &[hi; 6], 1e-6, "square end");
        same(&ys(&s, false), &[lo; 6], 1e-6, "square end");
    }
    let s = fillet(&w, &f, &Flows::all(Flow::Connect));
    same(&ys(&s, true), &[90.0, 91.612, 93.81, 96.19, 98.388, 100.0], TOL, "Connect Ends");
    for flow in [Flow::EdgeAlign, Flow::Auto] {
        let s = fillet(&w, &f, &Flows::all(flow));
        assert_eq!((s.degree_u, s.degree_v, s.count_u, s.count_v), (5, 5, 6, 6), "one span");
        same(&ys(&s, true), &[90.0, 90.0, 93.004, 96.996, 100.0, 100.0], TOL, "Edge Align");
        // the section stays the quintic circle
        for (i, x) in [(1, (60.0, 6.776)), (2, (58.701, 3.685)), (3, (56.315, 1.299)), (4, (53.224, 0.0))] {
            let p = s.cp(i, 2);
            assert!((p.x - x.0).abs() < 2e-3 && (p.z - x.1).abs() < 2e-3, "{p:?}");
        }
    }
    let cases: [(Edge, Edge, [f64; 6]); 3] = [
        (flat(-10.0), (15.0, 0.3), [-10.0, -10.0, -2.007, 8.458, 15.967, 15.0]),
        ((21.25, 0.375), flat(-10.0), [21.25, 20.041, 10.654, -1.217, -10.0, -10.0]),
        ((15.0, 0.5), (15.0, 0.3), [15.0, 13.388, 13.872, 15.161, 15.967, 15.0]),
    ];
    for (ew, ef, want) in cases {
        for (w, f, top) in [(wall(ew, flat(100.0)), floor(ef, flat(100.0)), false), (wall(flat(-100.0), ew), floor(flat(-100.0), ef), true)] {
            let s = fillet(&w, &f, &Flows::all(Flow::EdgeAlign));
            same(&ys(&s, top), &want, TOL, "Edge Align, oblique edges");
        }
    }
}

#[test]
fn auto_stops_as_alias_where_one_surface_runs_on_far() {
    // Alias 2027.1 (2026-12-27): beyond three chords of the section the fillet ends as Default does, square where the first surface ends
    for (deg, r) in [(90.0, 3.0), (90.0, 6.0), (90.0, 12.0), (60.0, 6.0), (120.0, 6.0)] {
        let d = r / (0.5 * f64::to_radians(deg)).tan();
        let chord = 2.0 * r * (0.5 * f64::to_radians(180.0 - deg)).sin();
        for (beyond, far) in [(2.98, true), (3.02, false), (8.0, false)] {
            // the wall runs on by so many chords, then the floor
            for wall_longer in [true, false] {
                let (w, f) = if wall_longer { (beyond * chord, 0.0) } else { (0.0, beyond * chord) };
                for (flow, reaches) in [(Flow::AutoNear, far), (Flow::Auto, true), (Flow::Extend, true), (Flow::Default, false)] {
                    let s = fillet_r(&wall_at(flat(-200.0), flat(w), deg, d), &floor(flat(-200.0), flat(f)), r, &Flows::all(flow)).unwrap().0;
                    let want = if reaches { beyond * chord } else { 0.0 };
                    for y in ys(&s, true) {
                        assert!((y - want).abs() < 1e-4, "{flow:?}, corner {deg}, radius {r}, {beyond} chords, wall longer {wall_longer}: {y}, not {want}");
                    }
                }
            }
        }
    }
}

#[test]
fn auto_limits_as_alias() {
    // whether Auto ends square, at the farther of both ends
    let square = |ew: Edge, ef: Edge, deg: f64, r: f64| {
        let d = r / (0.5 * deg.to_radians()).tan();
        let ef = (ef.0 + ef.1 * (10.0 - d), ef.1);               // (its y at this contact)
        let s = fillet_r(&wall_at(flat(-200.0), ew, deg, d), &floor(flat(-200.0), ef), r, &Flows::all(Flow::Auto)).unwrap().0;
        let y = ys(&s, true);
        y.iter().all(|x| (x - y[0]).abs() < 1e-5)
    };
    // (slope of the floor, slope of the wall, corner, radius, the gap wall - floor at which Alias changes)
    for (sf, sw, deg, r, limit) in [
        (0.0, 0.0, 90.0, 10.0, 16.970), (0.0, 0.0, 90.0, 20.0, 33.94), (0.0, 0.0, 60.0, 10.0, 20.784), (0.0, 0.0, 120.0, 10.0, 12.0),
        (-0.6, 0.0, 90.0, 10.0, 14.145), (-0.45, 0.0, 90.0, 10.0, 14.145), (-0.3, 0.0, 90.0, 10.0, 14.145), (-0.15, 0.0, 90.0, 10.0, 15.473),
        (0.15, 0.0, 90.0, 10.0, 18.473), (0.45, 0.0, 90.0, 10.0, 21.473), (0.6, 0.0, 90.0, 10.0, 22.973), (0.3, 0.3, 90.0, 10.0, 22.971),
        (0.3, -0.3, 90.0, 10.0, 16.969)] {
        let d: f64 = r / (0.5f64 * f64::to_radians(deg)).tan();
        for (gap, want) in [(limit - 0.02, false), (limit + 0.02, true)] {
            // the floor's edge through y 0 at its contact
            let ef = (sf * (d - 10.0), sf);
            assert_eq!(square((gap, sw), ef, deg, r), want, "slopes {sf} {sw}, corner {deg}, radius {r}, gap {gap}");
        }
    }
    // an edge more oblique than 35 degrees
    for (s, want) in [(0.6995, false), (0.7005, true), (-0.6995, false), (-0.7005, true)] {
        for deg in [90.0, 120.0] {
            let d = 10.0 / (0.5f64 * f64::to_radians(deg)).tan();
            assert_eq!(square(flat(0.0), (s * (d - 10.0), s), deg, 10.0), want, "floor slope {s}, corner {deg}");
            assert_eq!(square((0.0, s), flat(0.0), deg, 10.0), want, "wall slope {s}, corner {deg}");
        }
    }
}

#[test]
fn range_as_alias() {
    let (w, f) = (wall(flat(10.0), flat(90.0)), floor(flat(0.0), flat(100.0)));
    let s = fillet(&w, &f, &Flows { range: (0.2, 0.7), ..Flows::all(Flow::Default) });
    same(&ys(&s, true), &[74.0; 6], 1e-6, "start 0.2");
    same(&ys(&s, false), &[34.0; 6], 1e-6, "end 0.7");
    // only where that end's flow is Default
    let s = fillet(&w, &f, &Flows { range: (0.2, 0.7), end: Flow::Default, ..Flows::all(Flow::Extend) });
    same(&ys(&s, true), &[100.0; 6], 1e-6, "start Extend");
    same(&ys(&s, false), &[34.0; 6], 1e-6, "end 0.7");
    let a = fillet(&w, &f, &Flows { range: (0.2, 0.7), ..Flows::all(Flow::Auto) });
    let b = fillet(&w, &f, &Flows::all(Flow::Auto));
    assert!(a.points.iter().zip(&b.points).all(|(p, q)| p.distance(*q) < 1e-12));
}

/// The fillets of sets of walls and floors (each from its lower to its upper end edge), sorted by y.
fn sets(ws: &[(Edge, Edge)], fs: &[(Edge, Edge)], interior: Flow) -> Vec<FilletPiece> {
    let a: Vec<NurbsSurface> = ws.iter().map(|e| wall(e.0, e.1)).collect();
    let b: Vec<NurbsSurface> = fs.iter().map(|e| floor(e.0, e.1)).collect();
    let sa: Vec<f64> = a.iter().map(|s| side(s, v(-1.0, 0.0, 0.0))).collect();
    let sb: Vec<f64> = b.iter().map(|s| side(s, v(0.0, 0.0, 1.0))).collect();
    let o = FilletOptions { flows: Some(Flows { interior, ..Flows::all(Flow::Auto) }), ..FilletOptions::default() };
    let mut out = fillet_sets(&a, &b, &sa, &sb, &o).unwrap();
    out.sort_by(|p, q| p.surface.point(0.5, 0.5).y.total_cmp(&q.surface.point(0.5, 0.5).y));
    out
}

fn joints(ps: &[FilletPiece]) -> Vec<Vec<f64>> {
    ps.windows(2).map(|p| {
        let (a, b) = (ys(&p[0].surface, true), ys(&p[1].surface, false));
        same(&a, &b, 1e-6, "both sides of a joint");
        a
    }).collect()
}

#[test]
fn joints_as_alias() {
    let whole = [(flat(0.0), flat(100.0))];
    let split = |y: f64, s: f64| [(flat(0.0), (y, s)), ((y, s), flat(100.0))];
    // a joint on the floor, the wall whole
    let edge = [53.0, 53.0, 52.582, 51.868, 50.967, 50.0];
    for (flow, want) in [(Flow::Default, [50.0; 6]), (Flow::Extend, [50.0; 6]), (Flow::EdgeAlign, edge), (Flow::Auto, edge),
                         (Flow::Connect, [53.0, 52.516, 51.856, 51.142, 50.483, 50.0])] {
        let ps = sets(&whole, &split(50.0, 0.3), flow);
        assert_eq!(ps.len(), 2, "{flow:?}");
        same(&joints(&ps)[0], &want, TOL, "joint on the floor");
        for p in &ps {
            assert_eq!((p.surface.count_u, p.surface.count_v), (6, 6), "{flow:?}: one span");
            assert_eq!(p.contacts.len(), 2);
        }
    }
    // a joint on each side: each its own section (the floor's edge comes out at y 50 at the corner)
    let ps = sets(&split(40.0, 0.0), &split(47.178, 0.28215), Flow::EdgeAlign);
    let js = joints(&ps);
    assert_eq!(js.len(), 2);
    same(&js[0], &[40.0; 6], TOL, "the wall's joint");
    same(&js[1], &[49.999, 49.999, 49.607, 48.935, 48.088, 47.178], TOL, "the floor's joint");
    // Default: 6 mm apart, two sections; Auto: one; 25 mm apart two
    assert_eq!(joints(&sets(&split(56.0, 0.0), &split(50.0, 0.0), Flow::Default)).len(), 2);
    let ps = sets(&split(56.0, 0.0), &split(50.0, 0.0), Flow::Auto);
    assert_eq!(ps.len(), 2);
    same(&joints(&ps)[0], &[56.0, 56.0, 54.198, 51.803, 50.0, 50.0], TOL, "Auto, 6 mm");
    let js = joints(&sets(&split(75.0, 0.0), &split(50.0, 0.0), Flow::Auto));
    assert_eq!(js.len(), 2);
    same(&js[0], &[50.0; 6], TOL, "Auto, 25 mm");
    same(&js[1], &[75.0; 6], TOL, "Auto, 25 mm");
    // both at the same place
    let js = joints(&sets(&split(50.0, 0.0), &split(50.0, 0.3), Flow::Auto));
    assert_eq!(js.len(), 1);
    same(&js[0], &[50.0, 50.0, 50.483, 50.967, 50.967, 50.0], TOL, "Auto, both at 50");
}

#[test]
fn contacts_stay_on_the_surfaces() {
    let (w, f) = (wall(flat(10.0), flat(90.0)), floor(flat(0.0), flat(100.0)));
    for flow in [Flow::Auto, Flow::Default, Flow::Extend, Flow::Connect, Flow::EdgeAlign] {
        let (s, ua, ub) = fillet_r(&w, &f, 10.0, &Flows::all(flow)).unwrap();
        let (y0, y1) = if flow == Flow::Default { (10.0, 90.0) } else { (0.0, 100.0) };
        for (srf, line, lo, hi) in [(&w, &ua, 10.0, 90.0), (&f, &ub, y0, y1)] {
            let ps: Vec<Vec3> = line.iter().map(|q| srf.point(q.0, q.1)).collect();
            let (a, b) = (ps[0].y.min(ps[ps.len() - 1].y), ps[0].y.max(ps[ps.len() - 1].y));
            assert!((a - lo).abs() < 1e-6 && (b - hi).abs() < 1e-6, "{flow:?}: {a} {b}");
            for p in &ps {
                assert!((p.x - 60.0).abs() + (p.z - 10.0).abs() < 1e-5 || (p.x - 50.0).abs() + p.z.abs() < 1e-5);
            }
        }
        assert!(s.count_v == 6);
    }
}
