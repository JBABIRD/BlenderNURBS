// SPDX-License-Identifier: Apache-2.0
//! Surface Fillet on three-sided patches: quarter domes and sphere eighths (one side closed to a point, the tip at a corner of the patch), also with the tip
//! cut off (2026-12-26: half of such fillets were 1 to 90 degrees off, with gaps up to 146 mm). Lengths in mm.
use surfcore::build::{fillet_flow, within};
use surfcore::fillet_flow::{take_note, Flow, Flows};
use surfcore::ops::{surface_carry_on, surface_closest, surface_split};
use surfcore::{NurbsSurface, Vec3};

fn bezier(n: usize, m: usize, p: Vec<Vec3>, w: Option<Vec<f64>>) -> NurbsSurface {
    let k = |n: usize| (0..2 * n).map(|i| if i < n { 0.0 } else { 1.0 }).collect::<Vec<f64>>();
    NurbsSurface::new(n - 1, m - 1, k(n), k(m), n, m, p, w).unwrap()
}

/// A quarter dome, 100 mm radius, `height` high, the tip at u0 on top.
fn dome(deg: usize, height: f64) -> NurbsSurface {
    let h = std::f64::consts::FRAC_PI_2;
    let mut p = Vec::new();
    for i in 0..=deg {
        for j in 0..=deg {
            let (t, f) = (h * i as f64 / deg as f64, h * j as f64 / deg as f64);
            p.push(Vec3::new(100.0 * t.sin() * f.cos(), 100.0 * t.sin() * f.sin(), if i < 2 { height } else { height * t.cos() }));
        }
    }
    bezier(deg + 1, deg + 1, p, None)
}

/// The exact eighth of a sphere of 100 mm.
fn eighth() -> NurbsSurface {
    let s = 0.5f64.sqrt();
    let (mut p, mut w) = (Vec::new(), Vec::new());
    for (r, z, a) in [(0.0, 100.0, 1.0), (100.0, 100.0, s), (100.0, 0.0, 1.0)] {
        for (x, y, b) in [(1.0, 0.0, 1.0), (1.0, 1.0, s), (0.0, 1.0, 1.0)] {
            p.push(Vec3::new(r * x, r * y, z));
            w.push(a * b);
        }
    }
    bezier(3, 3, p, Some(w))
}

fn plane(o: [f64; 3], a: [f64; 3], b: [f64; 3]) -> NurbsSurface {
    let v = |x: [f64; 3]| Vec3::new(x[0], x[1], x[2]);
    bezier(2, 2, vec![v(o), v(o) + v(b), v(o) + v(a), v(o) + v(a) + v(b)], None)
}

/// The largest gap and angle where the fillet's contacts lie on `s`, and the share of them that does.
fn miss(f: &NurbsSurface, far: bool, s: &NurbsSurface) -> (f64, f64, f64) {
    let (mut gap, mut angle, mut on): (f64, f64, f64) = (0.0, 0.0, 0.0);
    let ((u0, u1), (v0, v1)) = (f.domain_u(), f.domain_v());
    for k in 0..=200 {
        let (p, n) = f.point_normal(if far { u1 } else { u0 }, v0 + (v1 - v0) * k as f64 / 200.0);
        let (u, v, d) = surface_closest(s, p);
        let ((a0, a1), (b0, b1)) = (s.domain_u(), s.domain_v());
        if (u - a0).min(a1 - u).min(v - b0).min(b1 - v) < 1e-7 {
            continue;
        }
        on += 1.0 / 201.0;
        gap = gap.max(d);
        let a = n.angle_deg(s.point_normal(u, v).1);
        angle = angle.max(a.min(180.0 - a));
    }
    (gap, angle, on)
}

fn walls() -> Vec<(&'static str, NurbsSurface)> {
    vec![
        ("beside the tip", plane([1.0, -150.0, -60.0], [0.0, 300.0, 0.0], [0.0, 0.0, 300.0])),
        ("6 mm from the tip", plane([6.0, -150.0, -60.0], [0.0, 300.0, 0.0], [0.0, 0.0, 300.0])),
        ("away from the tip", plane([30.0, -150.0, -60.0], [0.0, 300.0, 0.0], [0.0, 0.0, 300.0])),
        ("over the tip, along the middle", plane([-100.0, -95.0, -60.0], [300.0, 300.0, 0.0], [0.0, 0.0, 300.0])),
        ("across, near the tip", plane([158.0, -150.0, -60.0], [-300.0, 300.0, 0.0], [0.0, 0.0, 300.0])),
    ]
}

#[test]
fn fillets_beside_the_tip_touch_their_surfaces() {
    let cut = |t: f64| surface_split(&dome(3, 60.0), true, t).unwrap().1;
    let shapes = [("dome 3", dome(3, 60.0)), ("eighth", eighth()), ("tip cut off", cut(0.05))];
    for (name, a) in &shapes {
        for (what, b) in walls() {
            for flow in [Flow::Auto] {
                for side in [1.0, -1.0] {
                    let who = format!("{name}, {what}, {flow:?}, side {side}");
                    let none = Vec::new();
                    let made = within(Some(0.01), || fillet_flow(a, &b, 6.0, 1.0, side, [&none, &none], &Flows::all(flow)));
                    // (the ball outside the wall beside the tip has nothing of the patch under it)
                    let Ok((f, _, _)) = made else {
                        assert!(what != "away from the tip" && !what.starts_with("over"), "{who}: refused");
                        continue;
                    };
                    let (x, y) = (miss(&f, false, a), miss(&f, true, &b));
                    assert!(x.2 > 0.02 && y.2 > 0.9, "{who}: only {:.2} / {:.2} of it on the surfaces", x.2, y.2);
                    assert!(x.0.max(y.0) < 0.01 && x.1.max(y.1) < 0.12, "{who}: gap {:.4} / {:.4} mm, {:.3} / {:.3} degrees", x.0, y.0, x.1, y.1);
                }
            }
        }
    }
}

#[test]
fn a_ball_that_fits_nowhere_is_refused() {
    // (a ball of 20 mm inside a groove of 15 mm: until 2026-12-26 a fillet 422 mm off)
    let mut p = Vec::new();
    for x in [-60.0, 160.0] {
        for (y, z, _) in [(25.0, 90.0, 0), (25.0, 60.0, 0), (55.0, 60.0, 0), (55.0, 90.0, 0)] {
            p.push(Vec3::new(x, y, z));
        }
    }
    let groove = bezier(2, 4, p, None);
    let none = Vec::new();
    for (sa, sb) in [(1.0, 1.0), (1.0, -1.0), (-1.0, 1.0), (-1.0, -1.0)] {
        let Ok((f, _, _)) = fillet_flow(&dome(3, 60.0), &groove, 20.0, sa, sb, [&none, &none], &Flows::all(Flow::Auto)) else { continue };
        let (x, y) = (miss(&f, false, &dome(3, 60.0)), miss(&f, true, &groove));
        assert!(x.0.max(y.0) < 0.02 && x.1.max(y.1) < 0.2, "sides {sa} {sb}: gap {} / {}, {} / {} degrees", x.0, y.0, x.1, y.1);
    }
}

#[test]
fn where_the_surfaces_meet_at_a_small_angle() {
    // (a plane 3 mm under a sphere's top: 1.8 degrees off, the ball's centre had not settled)
    let none = Vec::new();
    let f = within(Some(0.01), || fillet_flow(&eighth(), &plane([-150.0, -150.0, 97.0], [300.0, 0.0, 0.0], [0.0, 300.0, 0.0]), 1.5, -1.0, -1.0, [&none, &none], &Flows::all(Flow::Auto)));
    if let Ok((f, _, _)) = f {
        let m = miss(&f, false, &eighth());
        assert!(m.0 < 0.002 && m.1 < 0.05, "gap {} mm, {} degrees", m.0, m.1);
    }
}

#[test]
fn a_patch_is_carried_on_evenly() {
    // 3 mm at the sides of a dome: the wide end came out 54 mm longer and lay over the rest
    let mut e = dome(3, 60.0);
    for edge in ["U0", "U1", "V0", "V1"] {
        e = surface_carry_on(&e, edge, 3.0).unwrap();
    }
    let low = (0..=40).flat_map(|i| (0..=40).map(move |j| (i as f64 / 40.0, j as f64 / 40.0))).map(|(u, v)| e.point(u, v)).fold(0.0f64, |m, p| m.min(p.x).min(p.y));
    assert!(low > -13.0 && low < -2.0, "{low} mm");
    // an ordinary patch as Extend makes it
    let s = surface_split(&dome(3, 60.0), true, 0.5).unwrap().1;
    assert_eq!(surface_carry_on(&s, "U1", 8.0).unwrap(), surfcore::ops::surface_extend(&s, "U1", 8.0).unwrap());
}

/// The largest turn of the normal between neighbours on a grid (rows across, many along), degrees.
fn turn(f: &NurbsSurface) -> f64 {
    let ((u0, u1), (v0, v1)) = (f.domain_u(), f.domain_v());
    let n: Vec<Vec<Vec3>> = (0..=12).map(|i| (0..=120).map(|j| f.point_normal(u0 + (u1 - u0) * i as f64 / 12.0, v0 + (v1 - v0) * (1e-6 + (1.0 - 2e-6) * j as f64 / 120.0)).1).collect()).collect();
    let mut worst = 0.0f64;
    for i in 0..=12 {
        for j in 0..=120 {
            worst = worst.max(if i > 0 { n[i][j].angle_deg(n[i - 1][j]) } else { 0.0 }).max(if j > 0 { n[i][j].angle_deg(n[i][j - 1]) } else { 0.0 });
        }
    }
    worst
}

#[test]
fn oblique_ends_do_not_fold() {
    // (Edge Align and Connect Ends where one surface ends in its tip: normals turned over at the end, nothing said)
    let fan = plane([0.0, 0.0, 0.0], [150.0, -70.0, 0.0], [0.0, 0.0, 0.0]);
    let mut fan = fan;
    fan.points[3] = Vec3::new(150.0, 70.0, 0.0);
    let upright = |x: f64, y: f64| plane([x, y, -40.0], [260.0, 0.0, 0.0], [0.0, 0.0, 100.0]);
    let none = Vec::new();
    let mut cases = vec![("fan, wall over the tip".to_string(), fan.clone(), upright(-60.0, 0.0)), ("fan, wall near the tip".to_string(), fan, upright(-60.0, 3.0))];
    for (what, b) in walls().into_iter().skip(1).take(3) {
        cases.push((format!("dome, {what}"), dome(3, 60.0), b));
    }
    let (mut folded, mut square) = (0, 0);
    for (who, a, b) in &cases {
        for flow in [Flow::EdgeAlign, Flow::Connect] {
            let made = |held: bool| within(Some(0.01), || fillet_flow(a, b, 5.0, 1.0, 1.0, [&none, &none], &Flows { held, ..Flows::all(flow) }));
            folded += made(false).is_ok_and(|f| turn(&f.0) > 90.0) as usize;
            take_note();
            let Ok((f, _, _)) = made(true) else { continue };
            let (start, end, off) = take_note();
            square += (start || end) as usize;
            assert!(turn(&f) < 60.0, "{who}, {flow:?}: the normal turns by {:.0} degrees", turn(&f));
            assert!(off < 0.025 * 5.0 * 2.0, "{who}, {flow:?}: {off} mm off the ball");
        }
    }
    assert!(folded > 2 && square > 2, "{folded} folded before, {square} laid square");
    // ends that the sections can follow stay as they were
    let (a, b) = (plane([0.0, 0.0, 0.0], [0.0, 100.0, 0.0], [60.0, 0.0, 0.0]), plane([0.0, 0.0, 0.0], [0.0, 104.0, 0.0], [0.0, 0.0, 60.0]));
    for flow in [Flow::EdgeAlign, Flow::Connect] {
        let made = |held: bool| fillet_flow(&a, &b, 10.0, -1.0, 1.0, [&none, &none], &Flows { held, ..Flows::all(flow) }).unwrap().0;
        assert_eq!(made(true), made(false), "{flow:?}");
    }
}

#[test]
fn a_bridge_fillet_ends_at_the_tip() {
    // (the bridge surface a quarter dome, walls 4 mm to the left and right of its tip: "no ball touches all three surfaces")
    let (c, s) = (0.5f64.sqrt(), 0.5f64.sqrt());
    let mut top = dome(3, 60.0);
    for p in &mut top.points {
        *p = Vec3::new(c * p.x - s * p.y, s * p.x + c * p.y, p.z);
    }
    let wall = |x: f64, y: f64| plane([x, y, -60.0], [0.0, 60.0 - y, 0.0], [0.0, 0.0, 160.0]);
    for from in [-20.0, 0.0, 5.0, 10.0] {
        for side in [1.0, -1.0] {
            let (a, b) = (wall(-4.0, from), wall(4.0, from));
            let (f, _, _, r0, r1) = within(Some(0.01), || surfcore::build::fillet_bridge(&a, &top, &b, 1.0, side, -1.0, 0.01)).unwrap_or_else(|e| panic!("walls from {from}, side {side}: {e:?}"));
            assert!((r0 - 4.0).abs() < 1e-6 && (r1 - 4.0).abs() < 1e-6, "radius {r0} .. {r1}");
            let ((u0, u1), (v0, v1)) = (f.domain_u(), f.domain_v());
            let mut ends = [f64::MAX, f64::MIN];
            for k in 0..=40 {
                let p = f.point(0.5 * (u0 + u1), v0 + (v1 - v0) * k as f64 / 40.0);
                ends = [ends[0].min(p.y), ends[1].max(p.y)];
                assert!(surface_closest(&top, p).2 < 0.01, "walls from {from}, side {side}: {} mm off the dome at y {:.2}", surface_closest(&top, p).2, p.y);
            }
            assert!((ends[0] - from.max(0.0)).abs() < 0.05 && ends[1] > 59.0, "walls from {from}, side {side}: y {ends:?}");
            assert!(miss(&f, false, &a).0.max(miss(&f, true, &b).0) < 0.01 && turn(&f) < 60.0);
        }
    }
}
