// SPDX-License-Identifier: Apache-2.0
//! Align's rule and options against Alias 2027.1 (alias_check/ALIGN_OPTIONS_2027.md), lengths in mm.
use surfcore::align_alias::{align_surface_alias, AliasAlign};
use surfcore::continuity::Level;
use surfcore::surface::{Edge, NurbsSurface};
use surfcore::Vec3;

type Row = [(f64, f64, f64); 4];

fn v(p: (f64, f64, f64)) -> Vec3 {
    Vec3::new(p.0, p.1, p.2)
}

fn net(nu: usize, f: impl Fn(usize, usize) -> (f64, f64, f64)) -> NurbsSurface {
    let mut pts = Vec::new();
    for i in 0..nu {
        for j in 0..4 {
            pts.push(v(f(i, j)));
        }
    }
    NurbsSurface::bezier(nu, 4, pts).unwrap()
}

fn master() -> NurbsSurface {
    let z = [5.0, -5.0 / 3.0, -5.0 / 3.0, 5.0];
    let tw = [0.0, 2.0, 1.0, 4.0];
    net(4, |i, j| (100.0 * i as f64 / 3.0, 100.0 * j as f64 / 3.0, z[i] + tw[j] * i as f64 / 3.0))
}

fn even() -> NurbsSurface {
    net(6, |i, j| (108.0 + 20.0 * i as f64, 5.0 + 30.0 * j as f64, 12.0 + 3.0 * i as f64 + j as f64))
}

const YS: [f64; 4] = [5.0, 15.0, 55.0, 95.0];

fn uneven() -> NurbsSurface {
    let legs = [14.0, 20.0, 24.0, 30.0];
    net(6, |i, j| {
        let x = if i < 3 { legs[j] * i as f64 } else { 2.0 * legs[j] + 20.0 * (i as f64 - 2.0) };
        (108.0 + x, YS[j], 12.0 + 3.0 * i as f64 + (YS[j] - 5.0) / 30.0)
    })
}

fn wild() -> NurbsSurface {
    let dx = [[0., 14., 30., 50., 71., 92.], [0., 20., 38., 57., 78., 100.], [0., 24., 47., 70., 90., 110.], [0., 30., 62., 85., 100., 120.]];
    let dy = [[0., 3., 4., 2., 0., -2.], [0., 4., 7., 6., 5., 3.], [0., -2., 1., 4., 6., 8.], [0., -5., -6., -4., 0., 3.]];
    let dz = [[0., 3., 8., 11., 12., 14.], [0., 4., 6., 9., 14., 15.], [0., 2., 7., 12., 13., 18.], [0., 5., 8., 10., 15., 17.]];
    net(6, |i, j| (108.0 + dx[j][i], YS[j] + dy[j][i], 12.0 + dz[j][i] + (YS[j] - 5.0) / 30.0))
}

fn run(s: &NurbsSurface, o: AliasAlign) -> NurbsSurface {
    align_surface_alias(&master(), Edge::U1, s, Edge::U0, &o).unwrap().result
}

fn g2() -> AliasAlign {
    AliasAlign { continuity: Level::G2, planes: true, cubic: true, ..Default::default() }
}

/// Largest distance of the rows from Alias' CVs.
fn off(s: &NurbsSurface, first: usize, rows: &[Row], what: &str) -> f64 {
    let mut worst = 0.0f64;
    for (i, r) in rows.iter().enumerate() {
        let d = (0..4).map(|j| s.cp(first + i, j).distance(v(r[j]))).fold(0.0, f64::max);
        println!("{what} row {}: {d:.4}", first + i);
        worst = worst.max(d);
    }
    worst
}

#[test]
fn plain_g2() {
    let rows = [
        [(100.0, 0.0, 5.0), (100.0, 33.3073, 6.999), (100.0, 66.7318, 6.0023), (100.0, 100.0, 9.0)],
        [(119.831, 0.0, 8.9662), (119.7518, 33.3073, 11.3443), (119.795, 66.7318, 10.1613), (119.6653, 100.0, 13.7197)],
        [(139.2839, 0.0, 14.8231), (139.0943, 33.3073, 17.5503), (139.1952, 66.7317, 16.1972), (138.8918, 100.0, 20.2677)],
    ];
    assert!(off(&run(&even(), g2()), 0, &rows, "even") < 0.001);
    // (by the fraction of arc length, as histories before 2026-12-27 have it)
    assert!(off(&run(&even(), AliasAlign { planes: false, ..g2() }), 0, &rows, "even, by arc") < 0.015);
    let rows = [
        [(100.0, 0.0, 5.0), (100.0, 11.0735, 6.4301), (100.0, 55.6161, 5.6339), (100.0, 100.0, 9.0)],
        [(114.0398, 0.0, 7.808), (119.7496, 11.069, 10.6595), (123.7176, 55.6227, 10.4247), (129.3171, 100.0, 16.0361)],
        [(127.89, 0.0, 11.5636), (139.1343, 11.0687, 16.6346), (146.8993, 55.6316, 17.807), (157.659, 100.0, 27.1356)],
    ];
    assert!(off(&run(&uneven(), g2()), 0, &rows, "uneven") < 0.03);
}

#[test]
fn position_influence() {
    let half = [
        [(100.0, 0.0, 5.0), (100.0, 22.2023, 6.767), (100.0, 61.1427, 5.7696), (100.0, 100.0, 9.0)],
        [(114.0398, 0.0, 7.808), (119.7378, 22.2001, 11.0492), (123.7079, 61.1475, 10.6039), (129.3171, 100.0, 16.0361)],
        [(127.89, 0.0, 11.5636), (139.0993, 22.2013, 17.0721), (146.8848, 61.1553, 18.0264), (157.659, 100.0, 27.1356)],
    ];
    let one = [
        [(100.0, 0.0, 5.0), (100.0, 33.3333, 7.0), (100.0, 66.6667, 6.0), (100.0, 100.0, 9.0)],
        [(114.0398, 0.0, 7.808), (119.7304, 33.334, 11.3131), (123.6938, 66.6691, 10.8993), (129.3171, 100.0, 16.0361)],
        [(127.89, 0.0, 11.5636), (139.0741, 33.3373, 17.3662), (146.8602, 66.6752, 18.379), (157.659, 100.0, 27.1356)],
    ];
    assert!(off(&run(&uneven(), AliasAlign { influence: 0.5, ..g2() }), 0, &half, "influence 0.5") < 0.03);
    assert!(off(&run(&uneven(), AliasAlign { influence: 1.0, ..g2() }), 0, &one, "influence 1") < 0.03);
}

#[test]
fn tangent_balance() {
    let rows = [
        [(114.0398, 0.0, 7.808), (114.0184, 11.0703, 9.4343), (114.0601, 55.6185, 8.5353), (114.0398, 100.0, 12.3695)],
        [(127.89, 0.0, 11.5636), (127.8481, 11.0672, 13.3805), (127.9299, 55.6208, 12.3859), (127.89, 100.0, 16.6792)],
    ];
    assert!(off(&run(&uneven(), AliasAlign { tangent_balance: true, ..g2() }), 1, &rows, "balance") < 0.05);
    let rows = [
        [(119.831, 0.0, 8.9662), (119.831, 33.3073, 11.3616), (119.8312, 66.7318, 10.1673), (119.831, 100.0, 13.7594)],
        [(139.2839, 0.0, 14.8231), (139.2838, 33.3073, 17.6074), (139.2842, 66.7318, 16.2192), (139.2839, 100.0, 20.3945)],
    ];
    assert!(off(&run(&even(), AliasAlign { tangent_balance: true, ..g2() }), 1, &rows, "balance even") < 0.001);
}

#[test]
fn partial_lock_blending_vector() {
    let rows = [
        [(100.0, 5.1797, 5.2876), (100.0, 35.1608, 6.824), (100.0, 65.2185, 6.2273), (100.0, 95.1698, 8.5925)],
        [(119.82, 5.1797, 9.3086), (119.7588, 35.1608, 11.1363), (119.7849, 65.2185, 10.4282), (119.6834, 95.1698, 13.2363)],
        [(139.2572, 5.1797, 15.2161), (139.1111, 35.1608, 17.3118), (139.1717, 65.2184, 16.5022), (138.9338, 95.1698, 19.7151)],
    ];
    assert!(off(&run(&even(), AliasAlign { partial: true, ..g2() }), 0, &rows, "partial") < 0.001);
    let rows = [
        [(108.0, 5.0, 12.0), (108.0, 35.0, 13.0), (108.0, 65.0, 14.0), (108.0, 95.0, 15.0)],
        [(127.831, 5.0, 15.9662), (127.7518, 35.0, 17.3453), (127.795, 65.0, 18.1591), (127.6653, 95.0, 19.7197)],
        [(147.2839, 5.0, 21.8231), (147.0943, 35.0, 23.5513), (147.1952, 64.9999, 24.195), (146.8918, 95.0, 26.2677)],
    ];
    assert!(off(&run(&even(), AliasAlign { lock_position: true, ..g2() }), 0, &rows, "lock") < 0.015);
    let one = [
        [(163.6419, 2.5, 19.4116), (163.5472, 34.1536, 21.2752), (163.5976, 65.8659, 21.0986), (163.4459, 97.5, 23.6338)],
        [(188.0, 5.0, 24.0), (188.0, 35.0, 25.0), (188.0, 65.0, 26.0), (188.0, 95.0, 27.0)],
    ];
    assert!(off(&run(&even(), AliasAlign { blend_rows: 1, ..g2() }), 3, &one, "1 row") < 0.001);
    let two = [
        [(162.1893, 1.6667, 18.8821), (162.0629, 33.8715, 21.0335), (162.1301, 66.1545, 20.4648), (161.9279, 98.3333, 23.5118)],
        [(185.0946, 3.3333, 22.941), (185.0314, 34.4358, 24.5168), (185.0651, 65.5772, 24.7324), (184.9639, 96.6667, 26.7559)],
    ];
    assert!(off(&run(&even(), AliasAlign { blend_rows: 2, ..g2() }), 3, &two, "2 rows") < 0.001);
    let half = [
        [(160.8833, 0.9175, 18.4061), (160.7285, 33.6179, 20.8163), (160.8109, 66.4139, 19.895), (160.5632, 99.0825, 23.4021)],
        [(182.9678, 2.1132, 22.1658), (182.8583, 34.0227, 24.163), (182.9166, 65.9998, 23.8045), (182.7414, 97.8868, 26.5772)],
    ];
    assert!(off(&run(&even(), AliasAlign { blend_rows: 2, blend_factor: 0.5, ..g2() }), 3, &half, "factor 0.5") < 0.015);
    let z = [
        [(100.0, 0.0, 5.0), (100.0, 33.3073, 6.9986), (100.0, 66.7318, 6.0028), (100.0, 100.0, 9.0)],
        [(128.0, 5.0, 10.9), (128.0, 35.0, 12.9597), (128.0, 65.0, 12.1306), (128.0, 95.0, 15.27)],
        [(148.0, 5.0, 18.9738), (148.0, 35.0, 21.2027), (148.0, 65.0, 20.3558), (148.0, 95.0, 23.75)],
    ];
    assert!(off(&run(&even(), AliasAlign { vector: Some(Vec3::new(0.0, 0.0, 1.0)), ..g2() }), 0, &z, "vector z") < 0.03);
}

#[test]
fn skew_and_g3() {
    let ee = [
        [(114.34466, 0.0, 7.86893), (120.03612, 11.06288, 10.72719), (123.30389, 55.63527, 10.32293), (129.97099, 100.0, 16.19304)],
        [(130.36833, 0.0, 12.10251), (137.87003, 11.06069, 16.49854), (145.46893, 55.64616, 17.30997), (159.86923, 100.0, 27.85992)],
        [(148.85048, -0.0594, 18.33477), (154.70206, 11.09567, 23.3433), (168.25912, 55.67648, 26.41154), (179.60905, 100.00311, 41.53674)],
    ];
    let se = [
        [(114.00385, 3.00115, 7.98084), (119.75851, 13.74163, 10.69327), (123.15598, 56.96317, 10.33699), (129.97099, 100.0, 16.19304)],
        [(130.14347, 4.04233, 12.29455), (137.68572, 15.71227, 16.50669), (145.38281, 61.45745, 17.43723), (159.86923, 100.0, 27.85992)],
    ];
    let ss = [
        [(114.00385, 3.00115, 7.98084), (119.74334, 13.17363, 10.54569), (122.86561, 54.07341, 10.49201), (129.65077, 94.84441, 15.65218)],
        [(130.14346, 4.04236, 12.29455), (137.71853, 14.95749, 16.26678), (145.1795, 57.55363, 17.72311), (159.87946, 93.09963, 26.88167)],
    ];
    let r = run(&wild(), AliasAlign { continuity: Level::G3, ..Default::default() });
    assert!(off(&r, 1, &ee[..2], "wild") < 0.05);
    assert!(off(&r, 3, &ee[2..], "wild g3") < 1.7); // (the inner CVs of the G3 row slide along the tangent)
    assert!(off(&run(&wild(), AliasAlign { skew: (true, false), ..g2() }), 1, &se, "skew start") < 1.0);
    let r = run(&wild(), AliasAlign { skew: (true, true), ..g2() });
    assert!(off(&r, 1, &ss, "skew both") < 1.0);
    for j in [0, 3] {
        // the ends agree
        let d = (r.cp(1, j).distance(v(ss[0][j])), r.cp(2, j).distance(v(ss[1][j])));
        println!("skew end {j}: {d:?}");
        assert!(d.0 < 1e-3 && d.1 < 0.05);
    }
}

/// Strongly curved edges (alias_check/align_pole_2027.json): where a place of the slave's edge goes on the master's edge.
#[test]
fn curved_edges_by_plane() {
    let flat = |x: f64, y: f64, dy: f64, z: [f64; 4], dz: f64| net(4, move |i, j| (x + 30.0 * i as f64, y + dy * j as f64 / 3.0, z[i] + dz * j as f64 / 3.0));
    let dome = |x: f64, y: f64| {
        let r = [(0.0, 0.0), (50.0, 28.867513), (86.60254, 50.0), (100.0, 57.735027)];
        let z = [60.0, 60.0, 30.0, 0.0];
        // (every row a quarter circle of one cubic: 1, cos 30, sin 30 ...)
        let e = [(1.0, 0.0), (0.8660254, 0.5), (0.5, 0.8660254), (0.0, 1.0)];
        net(4, move |i, j| (x + r[i].0 * e[j].0, y + r[i].0 * e[j].1, z[i]))
    };
    let zero = [0.0; 4];
    // master, slave, its edge, Alias' edge row
    let cases: [(&str, NurbsSurface, NurbsSurface, Edge, Row); 4] = [
        ("a dome's rim to a straight edge", flat(45.0, 40.0, -80.0, zero, 0.0), dome(40.0, 50.0), Edge::U1,
         [(135.0, 40.0, 0.0), (96.928036, 40.0, 0.0), (83.071964, 40.0, 0.0), (45.0, 40.0, 0.0)]),
        ("a dome's side to a straight edge", flat(205.0, 40.0, -80.0, zero, 0.0), dome(200.0, 50.0), Edge::V0,
         [(205.0, 40.0, 0.0), (246.780548, 40.0, 0.0), (263.389338, 40.0, 0.0), (295.0, 40.0, 0.0)]),
        ("a straight edge to a bent one", flat(365.0, 40.0, -80.0, [45.0, 45.0, 30.0, 0.0], -6.0), flat(365.0, 50.0, 80.0, zero, 0.0), Edge::V0,
         [(365.0, 40.0, 45.0), (402.149145, 40.0, 44.296603), (429.799852, 40.0, 24.600264), (455.0, 40.0, 0.0)]),
        ("a straight edge to a dome's side", dome(520.0, 40.0), flat(525.0, 30.0, -80.0, zero, 0.0), Edge::V0,
         [(520.0, 40.0, 60.0), (564.518331, 40.0, 58.584834), (598.809949, 40.0, 40.259104), (620.0, 40.0, 0.0)]),
    ];
    for (what, m, s, e, row) in cases {
        let worst = |planes: bool| {
            let r = align_surface_alias(&m, Edge::V0, &s, e, &AliasAlign { planes, ..Default::default() }).unwrap().result.with_edge_at_v0(e);
            let d = |back: bool| (0..4).map(|i| r.cp(if back { 3 - i } else { i }, 0).distance(v(row[i]))).fold(0.0, f64::max);
            d(false).min(d(true))
        };
        let (now, arc) = (worst(true), worst(false));
        println!("{what}: {now:.4}, by arc length {arc:.2}");
        assert!(now < 0.05 && arc > 1.0);
    }
    // a slave whose edge bulges so far that the planes' cuts change their order: by arc length, not folded as in Alias
    let bulge = flat(525.0, 50.0, 80.0, [0.0, 80.0, 80.0, 0.0], 0.0);
    let r = align_surface_alias(&flat(525.0, 40.0, -80.0, zero, 0.0), Edge::V0, &bulge, Edge::V0, &AliasAlign { planes: true, ..Default::default() }).unwrap().result;
    assert!(r.point(2.0 / 3.0, 0.0).x > r.point(1.0 / 3.0, 0.0).x + 1.0);
}

/// Two curved edges (alias_check/align_curved_2027.json, 2026-12-27): slave's edge, master's edge, Alias' edge row (x, z), what may be left. "Tb", "Tc" and
/// "Eu" (uneven slaves) were not used to find the rule.
#[test]
fn two_curved_edges() {
    type Line = &'static [(f64, f64)];
    let cases: [(&str, Line, Line, Line, f64); 12] = [
        ("P", &[(0.0, 0.0), (20.0, 40.0), (50.0, 30.0), (90.0, 10.0)], &[(0.0, 0.0), (30.0, 25.0), (60.0, 25.0), (90.0, 0.0)],
         &[(0.0, 0.0), (25.7889, 18.1724), (46.7806, 31.7333), (90.0, 0.0)], 0.03),
        ("Pback", &[(0.0, 0.0), (30.0, 25.0), (60.0, 25.0), (90.0, 0.0)], &[(0.0, 0.0), (20.0, 40.0), (50.0, 30.0), (90.0, 10.0)],
         &[(0.0, 0.0), (22.9604, 47.377), (63.3837, 21.7949), (90.0, 10.0)], 0.005),
        ("B1", &[(0.0, 0.0), (30.0, 20.0), (60.0, 20.0), (90.0, 0.0)], &[(0.0, 0.0), (30.0, -20.0), (60.0, -20.0), (90.0, 0.0)],
         &[(0.0, 0.0), (57.7668, -21.702), (32.2332, -21.702), (90.0, 0.0)], 0.03),
        ("B4", &[(0.0, 0.0), (30.0, 20.0), (60.0, 20.0), (90.0, 0.0)], &[(0.0, 0.0), (30.0, 40.0), (60.0, 40.0), (90.0, 0.0)],
         &[(0.0, 0.0), (17.9683, 37.9809), (72.0317, 37.9809), (90.0, 0.0)], 0.03),
        ("Ta0", &[(0.0, 0.0), (29.2837, 21.0348), (59.2655, 22.0818), (89.9452, 3.14095)], &[(0.0, 0.0), (30.0, 0.0), (60.0, 0.0), (90.0, 0.0)],
         &[(0.0, 0.0), (42.67, -0.0), (46.0022, 0.0), (90.0, 0.0)], 0.001),
        ("Th0", &[(0.0, 0.0), (26.9036, 24.004), (56.608, 28.2052), (89.1132, 12.6033)], &[(0.0, 0.0), (30.0, 0.0), (60.0, 0.0), (90.0, 0.0)],
         &[(0.0, 0.0), (40.6575, 0.0), (43.965, 0.0), (90.0, 0.0)], 0.001),
        ("Th1", &[(0.0, 0.0), (26.8617, 24.051), (56.5587, 28.3039), (89.091, 12.7589)], &[(0.0, 0.0), (30.0, 0.0), (60.0, 0.0), (90.0, 0.0)],
         &[(0.0, 0.0), (43.3331, -0.0), (46.6669, 0.0), (90.0, -0.0)], 0.001),
        ("Tb3", &[(0.0, 0.0), (14.0714, 11.2693), (37.2331, 33.3721), (89.6575, 7.84402)], &[(0.0, 0.0), (30.0, 0.0), (60.0, 0.0), (90.0, 0.0)],
         &[(0.0, 0.0), (28.6615, -0.0), (27.4329, 0.0), (90.0, -0.0)], 0.001),
        ("Tb6", &[(0.0, 0.0), (30.0, 20.0), (60.0, 20.0), (90.0, 0.0)], &[(0.0, 0.0), (30.7574, -7.34727), (60.6432, -4.7326), (89.6575, 7.84402)],
         &[(0.0, 0.0), (52.8417, -6.46457), (41.9531, -6.64759), (89.6575, 7.84402)], 0.005),
        ("Tc1", &[(0.0, 0.0), (16.2458, 7.81508), (43.7859, 24.1411), (89.1241, -12.5256)], &[(0.0, 0.0), (30.0, 0.0), (60.0, 0.0), (90.0, 0.0)],
         &[(0.0, 0.0), (36.241, 0.0), (29.7561, -0.0), (90.0, 0.0)], 0.001),
        ("Eu5", &[(0.0, 0.0), (9.0, 6.0), (21.0, 15.0), (37.5, 21.0), (60.0, 18.0), (90.0, 0.0)], &[(0.0, 0.0), (30.0, 0.0), (60.0, 0.0), (90.0, 0.0)],
         &[(0.0, 0.0), (18.9047, 0.0), (27.4286, -0.0), (35.5001, 0.0), (53.0477, -0.0), (90.0, 0.0)], 0.001),
        ("Tc3", &[(0.0, 0.0), (8.44282, 6.76157), (19.6128, 16.7732), (35.527, 24.1884), (58.2029, 23.1608), (89.6575, 7.84402)], &[(0.0, 0.0), (30.0, 0.0), (60.0, 0.0), (90.0, 0.0)],
         &[(0.0, 0.0), (17.1971, -0.0), (25.4269, 0.0), (34.0581, -0.0), (52.4595, 0.0), (90.0, -0.0)], 0.001),
    ];
    for (what, s, m, want, tol) in cases {
        let plate = |e: Line, y: f64, dy: f64| net(e.len(), |i, j| (e[i].0, y + dy * j as f64, e[i].1));
        let (s, m) = (plate(s, 50.0, 80.0 / 3.0), plate(m, 40.0, -80.0 / 3.0));
        let worst = |cubic: bool| {
            let r = align_surface_alias(&m, Edge::V0, &s, Edge::V0, &AliasAlign { planes: true, cubic, ..Default::default() }).unwrap().result;
            want.iter().enumerate().map(|(i, w)| r.cp(i, 0).distance(v((w.0, 40.0, w.1)))).fold(0.0, f64::max)
        };
        let (now, before) = (worst(true), worst(false));
        println!("{what}: {now:.4}, before {before:.4}");
        assert!(now < tol && now <= before + 1e-4);
    }
}

/// More than four CVs on a curved master (`steps`): Alias' edge rows of P5 and Eb5, which were not used to find the rule.
#[test]
fn many_cvs_on_a_curved_edge() {
    let text = std::fs::read_to_string(concat!(env!("CARGO_MANIFEST_DIR"), "/../alias_check/align_curved_2027.json")).unwrap();
    let list = |name: &str, key: &str| -> Vec<(f64, f64)> {
        let pair = text.lines().find(|l| l.contains(&format!("\"{name}\": {{"))).unwrap();
        let from = &pair[pair.find(&format!("\"{key}\": [[")).unwrap() + key.len() + 6..];
        from[..from.find("]]").unwrap()].split("], [").map(|p| p.split_once(", ").map(|(a, b)| (a.parse().unwrap(), b.parse().unwrap())).unwrap()).collect()
    };
    for (name, tol) in [("P5", 0.02), ("Eb5", 0.02)] {
        let plate = |e: Vec<(f64, f64)>, y: f64, dy: f64| net(e.len(), |i, j| (e[i].0, y + dy * j as f64, e[i].1));
        let (s, m) = (plate(list(name, "slave_edge_xz"), 50.0, 80.0 / 3.0), plate(list(name, "master_edge_xz"), 40.0, -80.0 / 3.0));
        let worst = |steps: Option<f64>| {
            let r = align_surface_alias(&m, Edge::V0, &s, Edge::V0, &AliasAlign { planes: true, cubic: true, steps, ..Default::default() }).unwrap().result;
            list(name, "edge_row").iter().enumerate().map(|(i, w)| r.cp(i, 0).distance(v((w.0, 40.0, w.1)))).fold(0.0, f64::max)
        };
        let (now, before) = (worst(Some(0.0065)), worst(None));
        println!("{name}: {now:.4}, before {before:.4}");
        assert!(now < tol && before > 0.9);
    }
}

/// Continuity of the result with the master, the slave's own structure and its far rows kept.
#[test]
fn continuity_holds() {
    use surfcore::align_face::face_edge_continuity;
    for s in [even(), uneven(), wild()] {
        for skew in [(false, false), (true, true)] {
            let r = run(&s, AliasAlign { skew, refine_tol: Some(1e-5), ..g2() });
            let (gap, ang, dk) = face_edge_continuity(&r, Edge::U0, &master(), 50);
            let c = run(&s, AliasAlign { skew, ..g2() });
            let k = face_edge_continuity(&c, Edge::U0, &master(), 50);
            println!("{skew:?} own spans {k:?}; {} spans gap {gap:.2e} angle {ang:.2e} curvature {dk:.2e}", r.count_v - r.degree_v);
            assert!(gap < 1e-5 && ang < 0.02 && dk < 0.01);
            assert_eq!((c.degree_u, c.degree_v, c.count_u, c.count_v), (5, 3, 6, 4));
            for j in 0..4 {
                assert!(c.cp(3, j).distance(s.cp(3, j)) < 1e-12);
            }
        }
    }
}

/// The master's edge running the other way, another edge of the slave: the same result.
#[test]
fn any_orientation() {
    for o in [g2(), AliasAlign { skew: (true, false), partial: true, tangent_balance: true, ..g2() }] {
        let a = run(&uneven(), o);
        let b = align_surface_alias(&master().reversed_v(), Edge::U1, &uneven().transposed(), Edge::V0, &o).unwrap().result.transposed();
        for (p, q) in a.points.iter().zip(&b.points) {
            assert!(p.distance(*q) < 1e-9);
        }
    }
}

/// Align to a trim edge (alias_check/ALIGN_FACE_2027.md): Alias' CVs.
#[test]
fn trimmed_edge() {
    use surfcore::align_face::{align_surface_to_trim, face_edge_continuity};
    let z = [20.0, -20.0 / 3.0, -20.0 / 3.0, 20.0];
    let w = [0.0, 0.0, 10.0 / 3.0, 10.0];
    let m = net(4, |i, j| (200.0 * i as f64 / 3.0, 100.0 * j as f64 / 3.0, z[i] + w[j]));
    let s = net(4, |i, j| (125.0 + 25.0 * i as f64, 100.0 * j as f64 / 3.0, 5.0 + 2.0 * i as f64));
    let edge = [(0.6, 0.0), (0.6, 1.0)];
    let lp = vec![(0.0, 0.0), (0.6, 0.0), (0.6, 1.0), (0.0, 1.0), (0.0, 0.0)];
    let o = AliasAlign { skew: (true, true), ..g2() };
    for path in [edge.to_vec(), lp.clone()] {
        let r = align_surface_to_trim(&m, &path, &[lp.clone()], &s, Edge::U0, &o).unwrap();
        let a = r.align.result;
        println!("{:?} {:?} {:?} {:?} gap {}", a.cp(0, 0), a.cp(0, 1), a.cp(1, 0), a.cp(2, 0), r.gap);
        for (i, j, q) in [(0, 0, (120.0, 0.0, 0.8)), (0, 3, (120.0, 100.0, 10.8)), (0, 1, (120.0, 33.6645, 0.8004)), (1, 0, (145.0, 0.0, 2.8)),
                          (2, 0, (169.7021, 0.0, 8.5262))] {
            let most = if (i, j) == (0, 1) { 0.003 } else { 1e-3 }; // (along the edge; on it within 0.002)
            assert!(a.cp(i, j).distance(v(q)) < most, "{i} {j} {:?}", a.cp(i, j));
        }
        let (gap, ang, dk) = face_edge_continuity(&a, Edge::U0, &m, 40);
        println!("gap {gap:.2e} angle {ang:.2e} curvature {dk:.2e}");
        assert!(gap < 1e-2 && ang < 0.1 && dk < 0.01);
    }
}

/// A slave of degree 2 with two uneven spans keeps them; Explicit Control off gives degree 3 and halves the spans.
#[test]
fn other_structure() {
    let ys = [5.0, 20.0, 60.0, 95.0];
    let pts = (0..24).map(|q| (q / 4, q % 4)).map(|(i, j)| Vec3::new(108.0 + 20.0 * i as f64, ys[j], 12.0 + 3.0 * i as f64 + (ys[j] - 5.0) / 30.0)).collect();
    let mut ku = vec![0.0; 6];
    ku.extend([1.0; 6]);
    let s = NurbsSurface::new(5, 2, ku, vec![0.0, 0.0, 0.0, 0.4, 1.0, 1.0, 1.0], 6, 4, pts, None).unwrap();
    let rows = [
        [(100.0, 0.0, 5.0), (100.0, 16.60402, 5.99624), (100.0, 61.39058, 5.52515), (100.0, 100.0, 9.0)],
        [(119.83102, 0.0, 8.9662), (119.79324, 16.60404, 10.15139), (119.7827, 61.38901, 9.77684), (119.66532, 100.0, 13.71968)],
        [(139.28389, 0.0, 14.82312), (139.19254, 16.60405, 16.18266), (139.16723, 61.38754, 15.89994), (138.89184, 100.0, 20.26766)],
    ];
    let r = run(&s, g2());
    assert_eq!((r.degree_v, r.count_v), (2, 4));
    let d = off(&r, 0, &rows, "degree 2");
    assert!(d < 0.45); // (row 0 0.16, row 1 0.25, row 2 0.40 mm: open, the inner CVs lie elsewhere along the edge)
    for (c, slope) in [(1, 0.06), (2, 0.09)] {
        // the edge keeps the master's tangents at its ends, as Alias' does
        let (p, e) = (r.cp(0, c), r.cp(0, if c == 1 { 0 } else { 3 }));
        assert!(((p.z - e.z) - slope * (p.y - e.y)).abs() < 1e-6);
    }
    let f = run(&s, AliasAlign { refine_tol: Some(1e-2), ..g2() });
    println!("Explicit Control off: degree {} knots {:?}", f.degree_v, f.knots_v);
    assert!(f.degree_v == 3 && f.knots_v.contains(&0.2) && f.knots_v.contains(&0.7)); // (Alias: 0.2, 0.4, 0.7)
    // the same slave on the domain 0..5 (the knots are halved on lines normalised to 0..1): the same CVs, knots 1, 2, 3.5
    let mut s5 = s.clone();
    s5.knots_v = vec![0.0, 0.0, 0.0, 2.0, 5.0, 5.0, 5.0];
    let f5 = run(&s5, AliasAlign { refine_tol: Some(1e-2), ..g2() });
    assert!(f5.degree_v == 3 && f5.knots_v.contains(&1.0) && f5.knots_v.contains(&3.5) && f5.knots_v[f5.knots_v.len() - 1] == 5.0, "{:?}", f5.knots_v);
    let far = f.points.iter().zip(&f5.points).map(|(p, q)| p.distance(*q)).fold(0.0, f64::max);
    assert!(far < 1e-9, "{far}");
}
