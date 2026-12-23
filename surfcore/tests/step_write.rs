// SPDX-License-Identifier: Apache-2.0
//! What the STEP writer writes, read back with the reader.

use surfcore::iges_read::IgesModel;
use surfcore::step_read::read_step;
use surfcore::step_write::{write_step, Document, Item, Report, Schema, Shape, Shell, ShellEdge, ShellFace};
use surfcore::{NurbsCurve, NurbsSurface, Vec3};

const R: f64 = std::f64::consts::FRAC_1_SQRT_2;

fn v(x: f64, y: f64, z: f64) -> Vec3 {
    Vec3::new(x, y, z)
}

fn plane(o: Vec3, a: Vec3, b: Vec3) -> NurbsSurface {
    NurbsSurface::new(1, 1, vec![0.0, 0.0, 1.0, 1.0], vec![0.0, 0.0, 1.0, 1.0], 2, 2, vec![o, o + b, o + a, o + a + b], None).unwrap()
}

/// A bent bicubic patch, 100 x 60, two spans in u.
fn bent() -> NurbsSurface {
    let mut p = Vec::new();
    for i in 0..5 {
        for j in 0..4 {
            p.push(v(25.0 * i as f64, 20.0 * j as f64, 6.0 * ((i * 2 + j) as f64).sin() + 1.5 * (i * j) as f64));
        }
    }
    NurbsSurface::new(3, 3, vec![0.0, 0.0, 0.0, 0.0, 0.4, 1.0, 1.0, 1.0, 1.0], vec![0.0, 0.0, 0.0, 0.0, 2.0, 2.0, 2.0, 2.0], 5, 4, p, None).unwrap()
}

/// Full circle of radius r in the plane z as 9 CVs.
fn ring(r: f64, z: f64) -> (Vec<Vec3>, Vec<f64>, Vec<f64>) {
    let c = [(1.0, 0.0), (1.0, 1.0), (0.0, 1.0), (-1.0, 1.0), (-1.0, 0.0), (-1.0, -1.0), (0.0, -1.0), (1.0, -1.0), (1.0, 0.0)];
    let w = (0..9).map(|k| if k % 2 == 0 { 1.0 } else { R }).collect();
    (c.iter().map(|q| v(r * q.0, r * q.1, z)).collect(), w, vec![0.0, 0.0, 0.0, 0.25, 0.25, 0.5, 0.5, 0.75, 0.75, 1.0, 1.0, 1.0])
}

fn cylinder(r: f64, h: f64) -> NurbsSurface {
    let ((a, w, k), (b, ..)) = (ring(r, 0.0), ring(r, h));
    let pts = a.iter().zip(&b).flat_map(|(p, q)| [*p, *q]).collect();
    NurbsSurface::new(2, 1, k, vec![0.0, 0.0, 1.0, 1.0], 9, 2, pts, Some(w.iter().flat_map(|w| [*w, *w]).collect())).unwrap()
}

fn sphere(r: f64) -> NurbsSurface {
    let (c, w, k) = ring(1.0, 0.0);
    // half a circle from the south to the north pole
    let m = [(0.0, -1.0, 1.0), (1.0, -1.0, R), (1.0, 0.0, 1.0), (1.0, 1.0, R), (0.0, 1.0, 1.0)];
    let (mut p, mut ws) = (Vec::new(), Vec::new());
    for (q, wq) in c.iter().zip(&w) {
        for (x, z, wz) in m {
            p.push(v(r * x * q.x, r * x * q.y, r * z));
            ws.push(wq * wz);
        }
    }
    NurbsSurface::new(2, 2, k, vec![0.0, 0.0, 0.0, 0.5, 0.5, 1.0, 1.0, 1.0], 9, 5, p, Some(ws)).unwrap()
}

fn circle_uv(c: (f64, f64), r: (f64, f64), n: usize) -> Vec<(f64, f64)> {
    (0..n).map(|k| k as f64 / n as f64 * std::f64::consts::TAU).map(|a| (c.0 + r.0 * a.cos(), c.1 + r.1 * a.sin())).collect()
}

fn face(name: &str, surface: NurbsSurface, loops: Vec<Vec<(f64, f64)>>) -> Item {
    Item { name: name.into(), shape: Shape::Face { surface, loops }, layer: None, colour: None, node: 0, hidden: false }
}

fn doc(items: Vec<Item>) -> Document {
    Document {
        name: "t.stp".into(), system: "test".into(), time: "2026-12-18T10:00:00".into(), schema: Schema::Ap242, nodes: vec![("root".into(), None)],
        layers: vec![], colours: vec![], items, shells: vec![],
    }
}

fn turn(d: &Document) -> (IgesModel, Report, String) {
    let mut t = Vec::new();
    let r = write_step(d, &mut t).unwrap();
    let t = String::from_utf8(t).unwrap();
    // every number once, every reference to one that exists
    let mut ids = std::collections::HashSet::new();
    for l in t.lines().filter(|l| l.starts_with('#')) {
        assert!(ids.insert(l[1..l.find('=').unwrap()].parse::<usize>().unwrap()), "{l}");
    }
    for l in t.lines().filter(|l| l.starts_with('#')) {
        for x in l[l.find('=').unwrap()..].split('#').skip(1) {
            let n: String = x.chars().take_while(|c| c.is_ascii_digit()).collect();
            assert!(n.is_empty() || ids.contains(&n.parse::<usize>().unwrap()), "{l}");
        }
    }
    let m = read_step(&t).unwrap();
    assert!(m.warnings.is_empty(), "{:?}", m.warnings);
    (m, r, t)
}

fn same_surface(a: &NurbsSurface, b: &NurbsSurface) {
    assert_eq!((a.degree_u, a.degree_v, a.count_u, a.count_v), (b.degree_u, b.degree_v, b.count_u, b.count_v));
    assert!(a.points.iter().zip(&b.points).all(|(p, q)| p.distance(*q) == 0.0));
    assert!(a.knots_u == b.knots_u && a.knots_v == b.knots_v);
    assert!((0..a.count_u * a.count_v).all(|k| (a.weight(k / a.count_v, k % a.count_v) - b.weight(k / a.count_v, k % a.count_v)).abs() < 1e-15));
}

fn area(l: &[(f64, f64)]) -> f64 {
    (0..l.len()).map(|k| (l[k], l[(k + 1) % l.len()])).map(|(p, q)| p.0 * q.1 - q.0 * p.1).sum::<f64>() / 2.0
}

#[test]
fn whole_surfaces_stay_untrimmed() {
    let all = [("plane", plane(v(0.0, 0.0, 0.0), v(10.0, 0.0, 0.0), v(0.0, 7.0, 1.0))), ("bent", bent())];
    let (m, r, t) = turn(&doc(all.iter().map(|(n, s)| face(n, s.clone(), vec![])).collect()));
    assert_eq!((r.faces, r.edges, r.polylines, r.skipped.len()), (2, 8, 0, 0));
    for (f, (n, s)) in m.faces.iter().zip(&all) {
        assert!(f.label == *n && f.natural);
        same_surface(&f.surface, s);
    }
    // the bent patch's edges are its own border rows: cubics of 5 and 4 CVs
    assert_eq!(t.matches("B_SPLINE_CURVE_WITH_KNOTS('',3,").count(), 4);
}

#[test]
fn closed_surfaces_have_seams_and_poles() {
    let (m, r, t) = turn(&doc(vec![face("tube", cylinder(20.0, 50.0), vec![]), face("ball", sphere(30.0), vec![])]));
    assert!(r.skipped.is_empty());
    // tube: two circles and the seam (used twice); ball: the seam alone
    assert_eq!((t.matches("=EDGE_CURVE(").count(), t.matches("=ORIENTED_EDGE(").count()), (4, 6));
    assert_eq!(t.matches("=VERTEX_POINT(").count(), 4);
    for (f, s) in m.faces.iter().zip([cylinder(20.0, 50.0), sphere(30.0)]) {
        same_surface(&f.surface, &s);
        let full = area(&surfcore::iges_read::natural_loop(&s));
        assert!((area(&f.loops[0]).abs() - full).abs() < 1e-4 * full, "{}: {} of {full}, {:?}", f.label, area(&f.loops[0]), &f.loops[0][..f.loops[0].len().min(12)]);
        assert_eq!(f.loops.len(), 1);
    }
}

#[test]
fn trims_keep_their_shape() {
    // a slanted outline with corners and a round hole; a strip along the border; a hole given as a coarse polygon
    let outer = vec![(0.1, 0.2), (0.9, 0.3), (0.8, 1.8), (0.2, 1.6)];
    let hole = circle_uv((0.5, 1.0), (0.12, 0.3), 90);
    let strip = vec![(0.0, 0.0), (1.0, 0.0), (1.0, 0.5), (0.0, 0.5)];
    let hexagon = circle_uv((0.5, 0.5), (0.2, 0.2), 6);
    let s = bent();
    let flat = plane(v(0.0, 0.0, 0.0), v(100.0, 0.0, 0.0), v(0.0, 100.0, 0.0));
    let want = [vec![outer, hole], vec![strip], vec![vec![(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], hexagon]];
    let (m, r, t) = turn(&doc(vec![face("a", s.clone(), want[0].clone()), face("b", s.clone(), want[1].clone()), face("c", flat, want[2].clone())]));
    assert_eq!((r.faces, r.polylines, r.skipped.len()), (3, 0, 0));
    assert_eq!(r.edges, 4 + 2 + 4 + 4 + 6);
    assert_eq!(t.matches("=FACE_OUTER_BOUND(").count(), 3);
    for (f, w) in m.faces.iter().zip(&want) {
        assert!(!f.natural && f.loops.len() == w.len());
        for (a, b) in f.loops.iter().zip(w) {
            let full = area(b).abs();
            assert!((area(a).abs() - full).abs() < 2e-3 * full, "{}: {} {full}", f.label, area(a));
        }
        // the hole's points lie on the trim as it was given (in mm)
        if f.label == "a" {
            for p in &f.loops[1] {
                let q = s.point(p.0, p.1);
                let d = circle_uv((0.5, 1.0), (0.12, 0.3), 3000).iter().map(|c| s.point(c.0, c.1).distance(q)).fold(f64::MAX, f64::min);
                assert!(d < 0.05, "{d}");
            }
        }
    }
    // loops given the wrong way round come out the right way
    let mut back = want[0].clone();
    back.iter_mut().for_each(|l| l.reverse());
    let (m2, ..) = turn(&doc(vec![face("a", bent(), back)]));
    assert!(area(&m2.faces[0].loops[0]) > 0.0 && area(&m2.faces[0].loops[1]) < 0.0);
}

#[test]
fn groups_layers_colours_and_names() {
    let mut items = Vec::new();
    for (k, (name, node, layer, colour, hidden)) in [("Haube", 1, Some(0), Some(0), false), ("T\u{fc}r links", 2, Some(1), Some(1), false), ("it's \\ right", 2, Some(1), None, true), ("loose", 0, None, None, false)].into_iter().enumerate() {
        let shape = Shape::Face { surface: plane(v(20.0 * k as f64, 0.0, 0.0), v(10.0, 0.0, 0.0), v(0.0, 10.0, 0.0)), loops: vec![] };
        items.push(Item { name: name.into(), shape, layer, colour, node, hidden });
    }
    let (c, w, k) = ring(5.0, 3.0);
    let circle = NurbsCurve::new(2, k, c, Some(w)).unwrap();
    items.push(Item { name: "round".into(), shape: Shape::Curve(circle.clone()), layer: Some(2), colour: Some(1), node: 2, hidden: false });
    items.push(Item { name: "line".into(), shape: Shape::Curve(NurbsCurve::bezier(vec![v(0.0, 0.0, 0.0), v(1.0, 2.0, 3.0)]).unwrap()), layer: None, colour: None, node: 3, hidden: true });
    items.push(Item { name: "mark".into(), shape: Shape::Point(v(1.5, -2.0, 1e-7)), layer: Some(0), colour: None, node: 0, hidden: false });
    for schema in [Schema::Ap242, Schema::Ap214] {
        let mut d = doc(std::mem::take(&mut items));
        d.schema = schema;
        d.nodes = vec![("car".into(), None), ("Body".into(), Some(0)), ("Doors".into(), Some(1)), ("Doors".into(), Some(0))];
        d.layers = vec!["Body/Hood".into(), "Body/T\u{fc}ren/LR".into(), "Curves".into(), "unused".into()];
        d.colours = vec![([0.8, 0.1, 0.05], "Candy \u{20ac}".into()), ([0.0, 0.25, 1.0], "".into())];
        let (m, r, _) = turn(&d);
        assert_eq!((r.faces, r.curves, r.points), (4, 2, 1));
        assert_eq!(m.faces.iter().map(|f| f.label.as_str()).collect::<Vec<_>>(), ["Haube", "T\u{fc}r links", "it's \\ right", "loose"]);
        assert_eq!(m.curves.iter().map(|f| f.label.as_str()).collect::<Vec<_>>(), ["round", "line"]);
        let layer = |l: i64| m.level_names.iter().find(|n| n.0 == l).map_or("", |n| n.1.as_str());
        assert_eq!(m.faces.iter().map(|f| layer(f.meta.level)).collect::<Vec<_>>(), ["Body/Hood", "Body/T\u{fc}ren/LR", "Body/T\u{fc}ren/LR", ""]);
        assert_eq!(m.curves.iter().map(|f| layer(f.meta.level)).collect::<Vec<_>>(), ["Curves", ""]);
        assert_eq!(m.level_names.len(), 3);
        assert_eq!(m.faces[0].meta.color, Some([0.8, 0.1, 0.05]));
        assert_eq!(m.faces[0].meta.color_name, "Candy \u{20ac}");
        assert_eq!(m.curves[0].meta.color, Some([0.0, 0.25, 1.0]));
        assert_eq!(m.faces.iter().map(|f| f.meta.hidden).chain(m.curves.iter().map(|c| c.meta.hidden)).collect::<Vec<_>>(), [false, false, true, false, false, true]);
        assert!(m.curves[0].curve.points.iter().zip(&circle.points).all(|(a, b)| a == b) && m.curves[0].curve.weights == circle.weights);
        assert_eq!((m.points[0].label.as_str(), m.points[0].point), ("mark", v(1.5, -2.0, 1e-7)));
        // who is in which group, from the outermost down
        let inside = |de: usize| {
            let mut g = m.groups.iter().position(|g| g.1.contains(&de));
            let mut c = Vec::new();
            while let Some(k) = g {
                c.insert(0, m.groups[k].0.clone());
                g = m.group_parents[k];
            }
            c.join(">")
        };
        assert_eq!(m.faces.iter().map(|f| inside(f.meta.de)).collect::<Vec<_>>(), ["Body", "Body>Doors", "Body>Doors", ""]);
        assert_eq!(m.curves.iter().map(|f| inside(f.meta.de)).collect::<Vec<_>>(), ["Body>Doors", "Doors#2"]);
        items = d.items;
    }
}

#[test]
fn a_closed_shell_is_a_solid() {
    // a box 10 x 20 x 30: corners numbered x + 2 y + 4 z
    let at = |k: usize| v(10.0 * (k & 1) as f64, 20.0 * (k >> 1 & 1) as f64, 30.0 * (k >> 2 & 1) as f64);
    let quads = [[0, 1, 3, 2], [4, 5, 7, 6], [0, 1, 5, 4], [2, 3, 7, 6], [0, 2, 6, 4], [1, 3, 7, 5]]; // (u along the first side)
    let uv = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)];
    let (mut edges, mut topology, mut known): (Vec<ShellEdge>, Vec<Option<ShellFace>>, Vec<(usize, usize)>) = (vec![], vec![], vec![]);
    let mut items = Vec::new();
    for (f, q) in quads.iter().enumerate() {
        let s = plane(at(q[0]), at(q[1]) - at(q[0]), at(q[3]) - at(q[0]));
        let (p, n) = s.point_normal(0.5, 0.5);
        let mut l = Vec::new();
        for k in 0..4 {
            let (a, b) = (q[k], q[(k + 1) % 4]);
            let e = known.iter().position(|&e| e == (a, b) || e == (b, a)).unwrap_or_else(|| {
                known.push((a, b));
                edges.push(ShellEdge { face: f, uv: vec![uv[k], uv[(k + 1) % 4]], from: a, to: b });
                known.len() - 1
            });
            l.push((e, known[e] == (a, b)));
        }
        topology.push(Some(ShellFace { flip: n.dot(p - v(5.0, 10.0, 15.0)) < 0.0, loops: vec![l] }));
        items.push(face(&format!("side{f}"), s, vec![]));
    }
    let shell = |closed| Shell { name: "box".into(), faces: (0..6).collect(), vertices: (0..8).map(at).collect(), edges: vec![], topology: vec![], closed };
    let mut d = doc(items);
    d.shells = vec![Shell { edges, topology, ..shell(true) }];
    let (m, r, t) = turn(&d);
    assert_eq!((r.shells, r.faces, r.edges), (1, 6, 12));
    assert_eq!((t.matches("=MANIFOLD_SOLID_BREP('box'").count(), t.matches("=VERTEX_POINT(").count(), t.matches("=ORIENTED_EDGE(").count()), (1, 8, 24));
    assert_eq!(m.shells.len(), 1);
    assert_eq!((m.shells[0].0.as_str(), m.shells[0].1.len()), ("box", 6));
    assert!(m.faces.iter().all(|f| f.natural));
    // each edge is used once each way: the faces agree on their outside
    let mut uses: std::collections::HashMap<&str, Vec<&str>> = std::collections::HashMap::new();
    let sense: std::collections::HashMap<&str, &str> = t.lines().filter(|l| l.contains("=ORIENTED_EDGE(")).map(|l| (&l[..l.find('=').unwrap()], l)).collect();
    for l in sense.values() {
        let p: Vec<&str> = l.trim_end_matches(");").split(',').collect();
        uses.entry(p[3]).or_default().push(p[4]);
    }
    assert!(uses.values().all(|u| u.len() == 2 && u[0] != u[1]), "{uses:?}");
    // numbers that do not fit together are refused
    d.shells[0].edges[0].from = 99;
    assert!(write_step(&d, &mut Vec::new()).is_err());
}

#[test]
fn step_groups_are_read() {
    // two groups in the ways a file can nest them: tied by a relationship, listed as an item, holding the same items
    let mut items = Vec::new();
    for k in 0..4 {
        items.push(face(["hood", "left", "right", "loose"][k], plane(v(20.0 * k as f64, 0.0, 0.0), v(10.0, 0.0, 0.0), v(0.0, 10.0, 0.0)), vec![]));
    }
    let (_, _, t) = turn(&doc(items));
    let id = |n: &str| t.lines().find(|l| l.contains(&format!("=SHELL_BASED_SURFACE_MODEL('{n}'"))).map(|l| l[..l.find('=').unwrap()].to_string()).unwrap();
    let (h, l, r) = (id("hood"), id("left"), id("right"));
    for extra in [
        format!("#900002=APPLIED_GROUP_ASSIGNMENT(#900000,({h}));\n#900003=APPLIED_GROUP_ASSIGNMENT(#900001,({l},{r}));\n#900004=GROUP_RELATIONSHIP('','',#900000,#900001);\n"),
        format!("#900002=APPLIED_GROUP_ASSIGNMENT(#900000,({h},#900001));\n#900003=APPLIED_GROUP_ASSIGNMENT(#900001,({l},{r}));\n"),
        format!("#900002=APPLIED_GROUP_ASSIGNMENT(#900000,({h},{l},{r}));\n#900003=APPLIED_GROUP_ASSIGNMENT(#900001,({l},{r}));\n"),
    ] {
        let m = read_step(&t.replace("ENDSEC;\nEND-ISO", &format!("#900000=GROUP('Body',$);\n#900001=GROUP('Doors',$);\n{extra}ENDSEC;\nEND-ISO"))).unwrap();
        let at = |n: &str| m.groups.iter().position(|g| g.0 == n).unwrap_or_else(|| panic!("{:?}", m.groups));
        assert_eq!(m.groups.len(), 2);
        assert_eq!((m.group_parents[at("Body")], m.group_parents[at("Doors")]), (None, Some(at("Body"))));
        assert_eq!((m.groups[at("Body")].1.len(), m.groups[at("Doors")].1.len()), (1, 2));
    }
    // groups around each other do no harm
    let m = read_step(&t.replace("ENDSEC;\nEND-ISO", &format!("#900000=GROUP('A',$);\n#900001=GROUP('B',$);\n#900002=APPLIED_GROUP_ASSIGNMENT(#900000,({h},#900001));\n#900003=APPLIED_GROUP_ASSIGNMENT(#900001,({l},#900000));\nENDSEC;\nEND-ISO"))).unwrap();
    assert_eq!(m.faces.len(), 4);
}

fn shoelace(l: &[(f64, f64)]) -> f64 {
    (0..l.len()).map(|k| (l[k], l[(k + 1) % l.len()])).map(|(a, b)| a.0 * b.1 - a.1 * b.0).sum::<f64>().abs() / 2.0
}

/// Two trim points 1.6e-9 mm apart on an edge metres long gave a degree 1 edge with a double knot inside, which no reader takes:
/// the surface came back empty.
#[test]
fn trim_points_almost_on_each_other() {
    let (a, b) = (3400.0, 900.0);
    // rough enough that no curve fits it: the edge is a polyline
    let ripple = |k: usize| 0.4 + 2e-4 * ((k * 7919 % 101) as f64 / 101.0 - 0.5);
    let mut rough: Vec<(f64, f64)> = vec![(0.1, 0.1), (0.9, 0.1)];
    rough.extend((0..=900).map(|k| (0.9 - 0.8 * k as f64 / 900.0, ripple(k))));
    for gap in [1.6e-9, 1e-10, 1e-7] {
        let mut l = rough.clone();
        for k in [650, 300, 2, l.len() - 1] {
            let p = l[k];
            l.insert(k + 1, (p.0 - gap / a, p.1));
        }
        let start = l[0];
        l.push((start.0 + gap / a, start.1));
        let (m, _, t) = turn(&doc(vec![face("door", plane(v(0.0, 0.0, 0.0), v(a, 0.0, 0.0), v(0.0, b, 0.0)), vec![l])]));
        assert!(m.warnings.is_empty(), "{gap}: {:?}", m.warnings);
        assert!(t.contains("B_SPLINE_CURVE_WITH_KNOTS('',1,("), "no polyline: this tests nothing");
        let got = shoelace(&m.faces[0].loops[0]);
        assert!((got / shoelace(&rough) - 1.0).abs() < 1e-5, "{gap}: {got}");
    }
}

/// Such an edge of an older file is read all the same.
#[test]
fn old_edge_with_a_double_knot() {
    let rough: Vec<(f64, f64)> = [(0.1, 0.1), (0.9, 0.1)].into_iter().chain((0..=60).map(|k| (0.9 - 0.8 * k as f64 / 60.0, 0.5 + 0.0008 * ((k * 37 % 11) as f64 - 5.0)))).collect();
    let (_, _, t) = turn(&doc(vec![face("door", plane(v(0.0, 0.0, 0.0), v(3400.0, 0.0, 0.0), v(0.0, 900.0, 0.0)), vec![rough.clone()])]));
    let line = t.match_indices("B_SPLINE_CURVE_WITH_KNOTS('',1,(").map(|(at, _)| &t[at..at + t[at..].find(");").unwrap()]).find(|l| l.contains(",(2,1,1,")).expect("a polyline");
    // its third control point and knot twice
    let points: Vec<&str> = line[line.find("1,(").unwrap() + 3..line.find(')').unwrap()].split(',').collect();
    let mut two = points.clone();
    two.insert(3, points[2]);
    let mult = &line[line.find(",(2,1,1,").expect("knots") + 2..];
    let bad = line.replacen(&points.join(","), &two.join(","), 1).replacen(&format!("({}", &mult[..6]), "(2,1,2,", 1);
    let m = read_step(&t.replacen(line, &bad, 1)).unwrap();
    assert!(m.warnings.is_empty(), "{:?}", m.warnings);
    assert!((shoelace(&m.faces[0].loops[0]) / shoelace(&rough) - 1.0).abs() < 1e-5);
    // one that cannot be read names its surface
    let worse = line.replacen(&format!("({}", &mult[..6]), "(2,1,2,", 1);
    let m = read_step(&t.replacen(line, &worse, 1)).unwrap();
    assert!(m.warnings.iter().any(|w| w.starts_with("surface 'door', edge curve #") && w.contains("taken as a straight line")), "{:?}", m.warnings);
}
