// SPDX-License-Identifier: Apache-2.0
//! STEP writer (AP242 or AP214): trimmed faces, shells and solids, curves and points with their names, colours and layers, in
//! groups inside groups.
//!
//! The nesting is written as an assembly: every group is a product placed (unmoved) in the one around it. That is what
//! Alias 2027.1 turns into group nodes inside group nodes (alias_check/STEP_STRUCTURE_2027.md; STEP's own GROUP entities it
//! reads flat) and what nearly every other CAD program understands. Layers have no nesting in STEP: the folder path is in the
//! layer's name. A layer is given to a face's surface model: Alias ignores one that is given to the face.
//!
//! Edges: a trim that runs along the surface's own lines is written as that line (exact), any other smooth stretch as a cubic
//! through the trim's points, cut at its corners; what is too coarse to be called smooth stays a polyline.

use crate::basis::{basis_derivatives, find_span};
use crate::{NurbsCurve, NurbsSurface, Vec3};
use std::fmt::Write as _;

type Uv = (f64, f64);

/// Distance (mm) below which points are the same point.
const WELD: f64 = 1e-4;
/// Largest distance (mm) of a fitted edge from the trim's points; a trim of few points gets the larger ones.
const FIT: f64 = 5e-4;
const FITS: [f64; 3] = [FIT, 3e-3, 1e-2];
/// Largest distance (mm) of a fitted edge from the middle of the trim's straight pieces: beyond it they are meant as drawn.
const SAG: f64 = 0.05;
/// A turn of the trim by more than this (degrees) is a corner.
const CORNER: f64 = 30.0;

#[derive(Clone)]
pub enum Shape {
    /// A surface with its trim loops in (u, v), the outer one first; no loops: the whole surface.
    Face { surface: NurbsSurface, loops: Vec<Vec<Uv>> },
    Curve(NurbsCurve),
    Point(Vec3),
}

#[derive(Clone)]
pub struct Item {
    pub name: String,
    pub shape: Shape,
    /// Index into the document's layers / colours / nodes.
    pub layer: Option<usize>,
    pub colour: Option<usize>,
    pub node: usize,
    pub hidden: bool,
}

/// An edge of a shell: where it runs on one of its faces, and its end vertices.
pub struct ShellEdge {
    /// Index into the shell's faces.
    pub face: usize,
    pub uv: Vec<Uv>,
    pub from: usize,
    pub to: usize,
}

pub struct ShellFace {
    /// The face looks against its surface's normal.
    pub flip: bool,
    /// Loops (counter-clockwise round the surface's normal, holes clockwise) of (edge, forward).
    pub loops: Vec<Vec<(usize, bool)>>,
}

/// Faces joined along shared edges: a solid when closed.
pub struct Shell {
    pub name: String,
    /// Items (faces) of the document.
    pub faces: Vec<usize>,
    pub vertices: Vec<Vec3>,
    pub edges: Vec<ShellEdge>,
    /// Per face; None: left out.
    pub topology: Vec<Option<ShellFace>>,
    pub closed: bool,
}

impl Shell {
    /// The shells of the items listed, their shared edges found within `tol` (mm) at most. Those without a shared edge, or
    /// with a face without an outline, are left out (their faces stand alone).
    pub fn join_all(shells: &[(String, Vec<usize>)], items: &[Item], tol: f64) -> Vec<Shell> {
        // (the large ones first, so that no core is left with one at the end)
        let mut order: Vec<usize> = (0..shells.len()).collect();
        order.sort_by_key(|&i| std::cmp::Reverse(shells[i].1.len()));
        let mut got = crate::par::map(&order, 1, |&i| (i, Shell::join(&shells[i].0, &shells[i].1, items, tol)));
        got.sort_by_key(|g| g.0);
        got.into_iter().filter_map(|g| g.1).collect()
    }

    fn join(name: &str, faces: &[usize], items: &[Item], tol: f64) -> Option<Shell> {
        let mut parts = Vec::new();
        for &i in faces {
            let Shape::Face { surface, loops } = &items.get(i)?.shape else { return None };
            let d = Domain::of(surface);
            let whole = || vec![vec![(d.u.0, d.v.0), (d.u.1, d.v.0), (d.u.1, d.v.1), (d.u.0, d.v.1)]];
            parts.push((surface, if loops.is_empty() { whole() } else { loops.clone() }));
        }
        let (t, used) = crate::shell_topology::build_tight(&parts, tol);
        if t.edges.len() == t.free {
            return None;
        }
        // an edge shorter than the tolerance, its two ends one vertex: nothing is left of it (but a seam is needed)
        let mut seam = vec![false; t.edges.len()];
        for f in t.faces.iter().flatten() {
            let mut here: Vec<usize> = f.loops.iter().flatten().filter(|u| !u.vertex).map(|u| u.index).collect();
            here.sort_unstable();
            here.windows(2).filter(|w| w[0] == w[1]).for_each(|w| seam[w[0]] = true);
        }
        let specks: Vec<bool> = t.edges.iter().zip(seam).map(|(e, seam)| {
            !seam && e.1 == e.2 && e.0.windows(2).map(|w| w[0].distance(w[1])).sum::<f64>() <= 2.0 * used
        }).collect();
        let speck = |e: usize| specks[e];
        let mut on: Vec<Option<(usize, Vec<(f64, f64)>)>> = vec![None; t.edges.len()];
        let mut topology = Vec::new();
        for (k, f) in t.faces.into_iter().enumerate() {
            let f = f?;
            let mut loops = Vec::new();
            for l in f.loops {
                let l: Vec<(usize, bool)> = l.into_iter().filter(|u| !u.vertex && !speck(u.index)).map(|u| {
                    on[u.index].get_or_insert((k, u.uv));
                    (u.index, u.forward)
                }).collect();
                if !l.is_empty() {
                    loops.push(l);
                }
            }
            if loops.is_empty() {
                return None;
            }
            topology.push(Some(ShellFace { flip: f.flip, loops }));
        }
        // (numbered again without the specks)
        let mut number = vec![0; t.edges.len()];
        let mut edges = Vec::new();
        for (i, (e, on)) in t.edges.iter().zip(on).enumerate().filter(|x| !specks[x.0]) {
            let (face, uv) = on?;
            number[i] = edges.len();
            edges.push(ShellEdge { face, uv, from: e.1, to: e.2 });
        }
        topology.iter_mut().flatten().flat_map(|f: &mut ShellFace| f.loops.iter_mut().flatten()).for_each(|u| u.0 = number[u.0]);
        Some(Shell { name: name.into(), faces: faces.to_vec(), vertices: t.vertices, edges, topology, closed: t.closed })
    }
}

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Schema {
    Ap242,
    Ap214,
}

pub struct Document {
    pub name: String,
    pub system: String,
    /// "2026-12-18T10:00:00"
    pub time: String,
    pub schema: Schema,
    /// The groups: name and the group around each (parents first). The first one is the file's root.
    pub nodes: Vec<(String, Option<usize>)>,
    pub layers: Vec<String>,
    pub colours: Vec<([f64; 3], String)>,
    pub items: Vec<Item>,
    pub shells: Vec<Shell>,
}

#[derive(Default, Debug)]
pub struct Report {
    pub faces: usize,
    pub curves: usize,
    pub points: usize,
    pub shells: usize,
    /// Items that could not be written, and why.
    pub skipped: Vec<(usize, String)>,
    /// Edges written as polylines.
    pub polylines: usize,
    pub edges: usize,
}

// --------------------------------------------------------------------------- text

/// A number as STEP writes it: the shortest that reads back the same, with a decimal point.
fn real(out: &mut String, x: f64) {
    if x == 0.0 || !x.is_finite() {
        out.push_str("0.");
        return;
    }
    let at = out.len();
    let _ = write!(out, "{x:?}");
    if let Some(e) = out[at..].find('e').map(|k| k + at) {
        let dot = if out[at..e].contains('.') { "E" } else { ".E" };
        out.replace_range(e..e + 1, dot);
    } else if out.ends_with(".0") {
        out.pop();
    }
}

/// A STEP string with its quotes.
fn quoted(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 2);
    out.push('\'');
    for c in s.chars() {
        match c {
            '\'' => out.push_str("''"),
            '\\' => out.push_str("\\\\"),
            ' '..='~' => out.push(c),
            c if (c as u32) < 0x20 || c as u32 == 0x7f => out.push(' '),
            c if (c as u32) < 0x10000 => {
                let _ = write!(out, "\\X2\\{:04X}\\X0\\", c as u32);
            }
            c => {
                let _ = write!(out, "\\X4\\{:08X}\\X0\\", c as u32);
            }
        }
    }
    out.push('\'');
    out.replace("\\X0\\\\X2\\", "")
}

/// Entities numbered from `next` on.
struct Block {
    text: String,
    next: usize,
}

impl Block {
    fn add(&mut self, body: std::fmt::Arguments) -> usize {
        let id = self.next;
        self.next += 1;
        let _ = writeln!(self.text, "#{id}={body};");
        id
    }

    fn point(&mut self, name: &str, p: Vec3) -> usize {
        let mut t = String::with_capacity(64);
        for (k, x) in p.to_array().into_iter().enumerate() {
            if k > 0 {
                t.push(',');
            }
            real(&mut t, x);
        }
        self.add(format_args!("CARTESIAN_POINT({name},({t}))"))
    }

    fn refs(ids: impl IntoIterator<Item = usize>) -> String {
        let mut s = String::new();
        for id in ids {
            if !s.is_empty() {
                s.push(',');
            }
            let _ = write!(s, "#{id}");
        }
        s
    }

    fn curve(&mut self, name: &str, c: &NurbsCurve) -> usize {
        let first = self.next;
        for p in &c.points {
            self.point("''", *p);
        }
        let pts = Self::refs(first..self.next);
        let (mult, knots) = multiplicities(&c.knots, c.degree);
        let closed = flag(c.points[0].distance(c.points[c.points.len() - 1]) <= 1e-9);
        let deg = c.degree;
        if c.is_rational() {
            let w = reals(c.weights.as_deref().unwrap_or(&[]));
            self.add(format_args!(
                "(BOUNDED_CURVE()B_SPLINE_CURVE({deg},({pts}),.UNSPECIFIED.,{closed},.F.)B_SPLINE_CURVE_WITH_KNOTS(({mult}),({knots}),.UNSPECIFIED.)CURVE()GEOMETRIC_REPRESENTATION_ITEM()RATIONAL_B_SPLINE_CURVE(({w}))REPRESENTATION_ITEM({name}))"
            ))
        } else {
            self.add(format_args!("B_SPLINE_CURVE_WITH_KNOTS({name},{deg},({pts}),.UNSPECIFIED.,{closed},.F.,({mult}),({knots}),.UNSPECIFIED.)"))
        }
    }

    fn surface(&mut self, name: &str, s: &NurbsSurface) -> usize {
        let first = self.next;
        for p in &s.points {
            self.point("''", *p);
        }
        let (nu, nv) = (s.count_u, s.count_v);
        let rows: Vec<String> = (0..nu).map(|i| format!("({})", Self::refs(first + i * nv..first + (i + 1) * nv))).collect();
        let rows = rows.join(",");
        let ((mu, ku), (mv, kv)) = (multiplicities(&s.knots_u, s.degree_u), multiplicities(&s.knots_v, s.degree_v));
        let cu = flag((0..nv).all(|j| s.cp(0, j).distance(s.cp(nu - 1, j)) <= 1e-9));
        let cv = flag((0..nu).all(|i| s.cp(i, 0).distance(s.cp(i, nv - 1)) <= 1e-9));
        let (du, dv) = (s.degree_u, s.degree_v);
        if s.is_rational() {
            let w = s.weights.as_deref().unwrap_or(&[]);
            let w: Vec<String> = w.chunks(nv).map(|r| format!("({})", reals(r))).collect();
            let w = w.join(",");
            self.add(format_args!(
                "(BOUNDED_SURFACE()B_SPLINE_SURFACE({du},{dv},({rows}),.UNSPECIFIED.,{cu},{cv},.F.)B_SPLINE_SURFACE_WITH_KNOTS(({mu}),({mv}),({ku}),({kv}),.UNSPECIFIED.)GEOMETRIC_REPRESENTATION_ITEM()RATIONAL_B_SPLINE_SURFACE(({w}))REPRESENTATION_ITEM({name})SURFACE())"
            ))
        } else {
            self.add(format_args!("B_SPLINE_SURFACE_WITH_KNOTS({name},{du},{dv},({rows}),.UNSPECIFIED.,{cu},{cv},.F.,({mu}),({mv}),({ku}),({kv}),.UNSPECIFIED.)"))
        }
    }

    /// Vertices and edges; returns the edges' numbers.
    fn edges(&mut self, t: &Topology) -> Vec<usize> {
        let vs: Vec<usize> = t.vertices.iter().map(|p| {
            let q = self.point("''", *p);
            self.add(format_args!("VERTEX_POINT('',#{q})"))
        }).collect();
        t.edges.iter().map(|e| {
            let c = self.curve("''", &e.curve);
            self.add(format_args!("EDGE_CURVE('',#{},#{},#{c},.T.)", vs[e.from], vs[e.to]))
        }).collect()
    }

    /// The face on `surface` bounded by `loops` of (edge number, forward) round the surface's normal.
    fn face(&mut self, name: &str, surface: &NurbsSurface, loops: &[Vec<(usize, bool)>], flip: bool) -> usize {
        let s = self.surface(name, surface);
        let mut bounds = Vec::new();
        for (k, lp) in loops.iter().enumerate() {
            // (round the face's own normal: the other way when it looks against the surface's)
            let uses: Vec<(usize, bool)> = if flip { lp.iter().rev().map(|&(e, f)| (e, !f)).collect() } else { lp.clone() };
            let oe: Vec<usize> = uses.iter().map(|&(e, f)| self.add(format_args!("ORIENTED_EDGE('',*,*,#{e},{})", flag(f)))).collect();
            let l = self.add(format_args!("EDGE_LOOP('',({}))", Self::refs(oe)));
            bounds.push(self.add(format_args!("{}('',#{l},.T.)", if k == 0 { "FACE_OUTER_BOUND" } else { "FACE_BOUND" })));
        }
        self.add(format_args!("ADVANCED_FACE({name},({}),#{s},{})", Self::refs(bounds), flag(!flip)))
    }
}

fn flag(b: bool) -> &'static str {
    if b { ".T." } else { ".F." }
}

fn reals(v: &[f64]) -> String {
    let mut s = String::with_capacity(v.len() * 8);
    for (k, &x) in v.iter().enumerate() {
        if k > 0 {
            s.push(',');
        }
        real(&mut s, x);
    }
    s
}

/// The knots as STEP wants them: each once, and how often it stands there; inside never more often than the degree (knots that only
/// nearly agree are written apart then).
fn multiplicities(knots: &[f64], degree: usize) -> (String, String) {
    let eps = 1e-12 * (knots[knots.len() - 1] - knots[0]).abs();
    let (mut m, mut k): (Vec<usize>, Vec<f64>) = (vec![1], vec![knots[0]]);
    for &x in &knots[1..] {
        let last = k[k.len() - 1];
        if x == last || x - last <= eps && (*m.last().unwrap() < degree || k.len() == 1 || knots[knots.len() - 1] - last <= eps) {
            *m.last_mut().unwrap() += 1;
        } else {
            k.push(x);
            m.push(1);
        }
    }
    (m.iter().map(|x| x.to_string()).collect::<Vec<_>>().join(","), reals(&k))
}

// --------------------------------------------------------------------------- edges

struct Edge {
    curve: NurbsCurve,
    from: usize,
    to: usize,
}

struct Topology {
    vertices: Vec<Vec3>,
    edges: Vec<Edge>,
    loops: Vec<Vec<(usize, bool)>>,
}

/// A stretch of a trim that becomes one edge.
struct Piece {
    uv: (Uv, Uv),
    /// The border of the surface it lies on: 1 u start, 2 u end, 3 v start, 4 v end, else 0.
    border: u8,
    curve: NurbsCurve,
}

struct Domain {
    u: (f64, f64),
    v: (f64, f64),
}

impl Domain {
    fn of(s: &NurbsSurface) -> Domain {
        Domain { u: s.domain_u(), v: s.domain_v() }
    }
    fn size(&self) -> (f64, f64) {
        (self.u.1 - self.u.0, self.v.1 - self.v.0)
    }
    /// A point next to the surface's border on it.
    fn snap(&self, p: Uv) -> Uv {
        let one = |x: f64, (a, b): (f64, f64)| {
            let e = 1e-7 * (b - a);
            if (x - a).abs() <= e { a } else if (x - b).abs() <= e { b } else { x }
        };
        (one(p.0, self.u), one(p.1, self.v))
    }
    fn border(&self, p: Uv, q: Uv) -> u8 {
        if p.0 == q.0 && p.0 == self.u.0 {
            1
        } else if p.0 == q.0 && p.0 == self.u.1 {
            2
        } else if p.1 == q.1 && p.1 == self.v.0 {
            3
        } else if p.1 == q.1 && p.1 == self.v.1 {
            4
        } else {
            0
        }
    }
}

/// A trim's points without those that lie on the one before: closer than 1e-6 mm, or 1e-9 of the loop's length. Only where (u, v)
/// agrees too: along a collapsed edge the points are one in space.
fn apart(s: &NurbsSurface, d: &Domain, p: Vec<Uv>, closed: bool) -> Vec<Uv> {
    let (su, sv) = d.size();
    let q: Vec<Vec3> = p.iter().map(|p| s.point(p.0, p.1)).collect();
    let near = (1e-9 * q.windows(2).map(|w| w[0].distance(w[1])).sum::<f64>()).max(1e-6);
    let on = |p: Uv| p.0 == d.u.0 || p.0 == d.u.1 || p.1 == d.v.0 || p.1 == d.v.1;
    let same = |a: usize, b: usize| (p[a].0 - p[b].0).abs() <= 1e-6 * su && (p[a].1 - p[b].1).abs() <= 1e-6 * sv && q[a].distance(q[b]) <= near;
    let mut keep: Vec<usize> = Vec::with_capacity(p.len());
    for k in 0..p.len() {
        match keep.last() {
            Some(&l) if same(l, k) => {
                // the surface's border, and an open trim's own end, are kept
                if on(p[k]) && !on(p[l]) || !closed && k + 1 == p.len() && keep.len() > 1 {
                    *keep.last_mut().unwrap() = k;
                }
            }
            _ => keep.push(k),
        }
    }
    while closed && keep.len() > 1 && same(keep[0], keep[keep.len() - 1]) {
        let l = keep.pop().unwrap();
        if on(p[l]) && !on(p[keep[0]]) {
            keep[0] = l;
        }
    }
    keep.into_iter().map(|k| p[k]).collect()
}

/// The trim's points on the border where they are next to it, each once, without those in the middle of a straight stretch.
fn clean(s: &NurbsSurface, d: &Domain, uv: &[Uv], closed: bool) -> Vec<Uv> {
    let (su, sv) = d.size();
    let mut p: Vec<Uv> = Vec::with_capacity(uv.len());
    for &q in uv {
        let q = d.snap(q);
        if p.last().is_none_or(|l| (l.0 - q.0).abs() > 1e-12 * su || (l.1 - q.1).abs() > 1e-12 * sv) {
            p.push(q);
        }
    }
    if closed {
        while p.len() > 1 && (p[0].0 - p[p.len() - 1].0).abs() <= 1e-12 * su && (p[0].1 - p[p.len() - 1].1).abs() <= 1e-12 * sv {
            p.pop();
        }
    }
    let p = apart(s, d, p, closed);
    let straight = |a: Uv, b: Uv, c: Uv| {
        let (x, y) = (((b.0 - a.0) / su, (b.1 - a.1) / sv), ((c.0 - b.0) / su, (c.1 - b.1) / sv));
        let (cross, dot) = (x.0 * y.1 - x.1 * y.0, x.0 * y.0 + x.1 * y.1);
        dot > 0.0 && cross.abs() <= 1e-9 * dot
    };
    let n = p.len();
    if n < 3 {
        return p;
    }
    let mut out: Vec<Uv> = Vec::with_capacity(n);
    for k in 0..n {
        let inner = closed || (k > 0 && k + 1 < n);
        let before = out.last().copied().unwrap_or(p[(k + n - 1) % n]);
        if inner && straight(before, p[k], p[(k + 1) % n]) {
            continue;
        }
        out.push(p[k]);
    }
    out
}

fn direction(s: &NurbsSurface, at: Uv, a: Uv, b: Uv) -> Vec3 {
    let d = s.derivs2(at.0, at.1, 1);
    d[1][0] * (b.0 - a.0) + d[0][1] * (b.1 - a.1)
}

/// Is there a corner at `b` on the way a - b - c.
fn is_corner(s: &NurbsSurface, d: &Domain, a: Uv, b: Uv, c: Uv) -> bool {
    if d.border(a, b) != d.border(b, c) {
        return true;
    }
    let (x, y) = (direction(s, b, a, b), direction(s, b, b, c));
    let (nx, ny) = (x.norm(), y.norm());
    !(nx > 1e-12 && ny > 1e-12) || x.dot(y) < CORNER.to_radians().cos() * nx * ny
}

/// The stretches of a closed trim loop, from a corner on. A smooth loop is cut in two halves.
fn loop_runs(s: &NurbsSurface, d: &Domain, uv: &[Uv]) -> Vec<Vec<Uv>> {
    let n = uv.len();
    if n < 2 {
        return Vec::new();
    }
    let mut cuts: Vec<usize> = (0..n).filter(|&k| is_corner(s, d, uv[(k + n - 1) % n], uv[k], uv[(k + 1) % n])).collect();
    if cuts.is_empty() {
        cuts = vec![0, n / 2];
    } else if cuts.len() == 1 && n > 3 {
        cuts.push((cuts[0] + n / 2) % n);
        cuts.sort_unstable();
    }
    (0..cuts.len()).map(|k| {
        let (a, b) = (cuts[k], cuts[(k + 1) % cuts.len()]);
        let m = if b > a { b - a } else { b + n - a };
        (0..=m).map(|i| uv[(a + i) % n]).collect()
    }).collect()
}

/// The stretches of an open piece of trim (a shell's edge).
fn open_runs(s: &NurbsSurface, d: &Domain, uv: &[Uv]) -> Vec<Vec<Uv>> {
    let mut out = Vec::new();
    let mut from = 0;
    for k in 1..uv.len() {
        if k + 1 == uv.len() || is_corner(s, d, uv[k - 1], uv[k], uv[k + 1]) {
            out.push(uv[from..=k].to_vec());
            from = k;
        }
    }
    out
}

/// The part a .. b of a curve.
fn part(c: &NurbsCurve, a: f64, b: f64) -> Option<NurbsCurve> {
    let p = c.degree;
    let eps = 1e-10 * (c.knots[c.knots.len() - 1] - c.knots[0]);
    let mut c = c.clone();
    for t in [a, b] {
        let near: Vec<f64> = c.knots.iter().copied().filter(|k| (k - t).abs() <= eps).collect();
        if near.len() < p {
            c = c.insert_knot(near.first().copied().unwrap_or(t), p - near.len()).ok()?;
        }
    }
    let first = c.knots.iter().rposition(|k| (k - a).abs() <= eps)?.checked_sub(p)?;
    let last = c.knots.iter().position(|k| (k - b).abs() <= eps)?.checked_sub(1)?;
    if last <= first || last >= c.points.len() {
        return None;
    }
    let mut k = vec![a; p + 1];
    k.extend(c.knots.iter().copied().filter(|&x| x > a + eps && x < b - eps));
    k.extend(std::iter::repeat_n(b, p + 1));
    NurbsCurve::new(p, k, c.points[first..=last].to_vec(), c.weights.as_ref().map(|w| w[first..=last].to_vec())).ok()
}

/// The surface's line at a fixed u (or v, `along_u`) from parameter a to b.
fn iso(s: &NurbsSurface, along_u: bool, fixed: f64, a: f64, b: f64) -> Option<NurbsCurve> {
    let (deg, knots, n, n_other) = if along_u { (s.degree_u, &s.knots_u, s.count_u, s.count_v) } else { (s.degree_v, &s.knots_v, s.count_v, s.count_u) };
    let (od, ok) = if along_u { (s.degree_v, &s.knots_v) } else { (s.degree_u, &s.knots_u) };
    let span = find_span(ok, od, n_other, fixed);
    let nb = basis_derivatives(ok, od, span, fixed, 0);
    let (mut pts, mut ws) = (Vec::with_capacity(n), Vec::with_capacity(n));
    for k in 0..n {
        let (mut p, mut w) = (Vec3::ZERO, 0.0);
        for (r, b) in nb[0].iter().enumerate().take(od + 1) {
            let j = span - od + r;
            let (i, j) = if along_u { (k, j) } else { (j, k) };
            let x = s.weight(i, j) * b;
            p += s.cp(i, j) * x;
            w += x;
        }
        pts.push(p / w);
        ws.push(w);
    }
    let c = NurbsCurve::new(deg, knots.clone(), pts, s.weights.as_ref().map(|_| ws)).ok()?;
    let (lo, hi) = (a.min(b), a.max(b));
    let c = part(&c, lo, hi)?;
    // (only if it is the surface's line)
    for k in 0..=4 {
        let t = lo + (hi - lo) * k as f64 / 4.0;
        let q = if along_u { s.point(t, fixed) } else { s.point(fixed, t) };
        if c.point(t).distance(q) > 1e-6 {
            return None;
        }
    }
    Some(if a <= b { c } else { c.reversed() })
}

/// Least-squares cubic through the points (ends kept) with more spans where it is off, or None.
fn fit(q: &[Vec3], tol: f64) -> Option<NurbsCurve> {
    let n = q.len();
    let (a, b) = (q[0], q[n - 1]);
    if let Some(d) = (b - a).normalized(1e-12) {
        let mut at = 0.0;
        // (on the line and never backwards)
        if q.iter().all(|p| {
            let x = (*p - a).dot(d);
            let on = (*p - a - d * x).norm() <= 0.1 * tol && x >= at - 1e-9;
            at = x;
            on
        }) {
            return NurbsCurve::bezier(vec![a, b]).ok();
        }
    }
    if n < 4 {
        return None;
    }
    let t = crate::ops::chord_params(q);
    let mut breaks = vec![0.0, 1.0];
    for _ in 0..40 {
        let spans = breaks.len() - 1;
        if spans + 3 > n {
            return None;
        }
        let mut knots = vec![0.0; 4];
        knots.extend_from_slice(&breaks[1..spans]);
        knots.extend([1.0; 4]);
        let c = banded(q, &t, knots)?;
        let mut bad = vec![false; spans];
        for k in 1..n - 1 {
            let d = c.derivatives(t[k], 1);
            let e = q[k] - d[0];
            let e = match d[1].normalized(1e-12) {
                Some(x) => e - x * e.dot(x),
                None => e,
            };
            if e.norm() > tol {
                bad[breaks.partition_point(|&b| b <= t[k]).clamp(1, spans) - 1] = true;
            }
        }
        if !bad.contains(&true) {
            return Some(c);
        }
        let mut next = vec![0.0];
        for k in 0..spans {
            if bad[k] {
                let (i, j) = (t.partition_point(|&x| x <= breaks[k]), t.partition_point(|&x| x < breaks[k + 1]));
                if j < i + 4 {
                    return None; // (too few points for another span)
                }
                next.push(t[(i + j) / 2]);
            }
            next.push(breaks[k + 1]);
        }
        breaks = next;
    }
    None
}

/// The least-squares cubic on given knots, its ends on the first and last point (normal equations of band width 3).
fn banded(q: &[Vec3], t: &[f64], knots: Vec<f64>) -> Option<NurbsCurve> {
    let n = knots.len() - 4;
    let (p0, pn) = (q[0], q[q.len() - 1]);
    let m = n - 2;
    if m == 0 {
        return None;
    }
    let mut a = vec![[0.0f64; 4]; m]; // a[i][k]: row i, column i + k
    let mut r = vec![Vec3::ZERO; m];
    for (p, &u) in q.iter().zip(t) {
        let span = find_span(&knots, 3, n, u);
        let b = &basis_derivatives(&knots, 3, span, u, 0)[0];
        let mut e = *p;
        for (k, w) in b.iter().enumerate().take(4) {
            let i = span - 3 + k;
            if i == 0 {
                e = e - p0 * *w;
            } else if i == n - 1 {
                e = e - pn * *w;
            }
        }
        for k in 0..4 {
            let i = span - 3 + k;
            if i == 0 || i == n - 1 {
                continue;
            }
            r[i - 1] += e * b[k];
            for l in k..4 {
                let j = span - 3 + l;
                if j < n - 1 {
                    a[i - 1][l - k] += b[k] * b[l];
                }
            }
        }
    }
    let big = a.iter().fold(0.0f64, |x, r| x.max(r[0]));
    // Cholesky, U stored in place
    for i in 0..m {
        a[i][0] += 1e-13 * big;
        for k in 1..=3.min(i) {
            let x = a[i - k][k];
            a[i][0] -= x * x;
        }
        if a[i][0] <= 1e-14 * big {
            return None;
        }
        let d = a[i][0].sqrt();
        a[i][0] = d;
        for k in 1..4 {
            if i + k >= m {
                a[i][k] = 0.0;
                continue;
            }
            for l in 1..=(3 - k).min(i) {
                let x = a[i - l][l] * a[i - l][l + k];
                a[i][k] -= x;
            }
            a[i][k] /= d;
        }
    }
    for i in 0..m {
        for k in 1..=3.min(i) {
            let x = r[i - k] * a[i - k][k];
            r[i] = r[i] - x;
        }
        r[i] = r[i] / a[i][0];
    }
    for i in (0..m).rev() {
        for k in 1..4 {
            if i + k < m {
                let x = r[i + k] * a[i][k];
                r[i] = r[i] - x;
            }
        }
        r[i] = r[i] / a[i][0];
    }
    let mut pts = vec![p0];
    pts.extend(r);
    pts.push(pn);
    NurbsCurve::new(3, knots, pts, None).ok()
}

/// The points joined by lines; without points that lie on the one before (their knots would be one: 1e-9 of the length), both ends kept.
fn polyline(pts: Vec<Vec3>) -> Option<NurbsCurve> {
    let near = (1e-9 * pts.windows(2).map(|w| w[0].distance(w[1])).sum::<f64>()).max(1e-9);
    let end = pts.last().copied();
    let mut q: Vec<Vec3> = Vec::with_capacity(pts.len());
    for p in pts {
        if q.last().is_none_or(|l| l.distance(p) > near) {
            q.push(p);
        }
    }
    if let (true, Some(l), Some(e)) = (q.len() > 1, q.last_mut(), end) {
        *l = if l.distance(e) <= near { e } else { *l };
    }
    if q.len() < 2 {
        return None;
    }
    let t = crate::ops::chord_params(&q);
    let mut k = vec![0.0];
    k.extend(&t);
    k.push(1.0);
    NurbsCurve::new(1, k, q, None).ok()
}

/// The edges of a stretch of trim without corners.
fn pieces(s: &NurbsSurface, d: &Domain, run: &[Uv], out: &mut Vec<Piece>) {
    let (a, b) = (run[0], run[run.len() - 1]);
    let (su, sv) = d.size();
    let border = if run.windows(2).all(|w| d.border(w[0], w[1]) != 0) { d.border(a, b) } else { 0 };
    let one_way = |f: fn(&Uv) -> f64| run.windows(2).all(|w| f(&w[1]) > f(&w[0])) || run.windows(2).all(|w| f(&w[1]) < f(&w[0]));
    let exact = if run.iter().all(|p| (p.0 - a.0).abs() <= 1e-10 * su) && one_way(|p| p.1) {
        iso(s, false, a.0, a.1, b.1)
    } else if run.iter().all(|p| (p.1 - a.1).abs() <= 1e-10 * sv) && one_way(|p| p.0) {
        iso(s, true, a.1, a.0, b.0)
    } else {
        None
    };
    if let Some(curve) = exact {
        out.push(Piece { uv: (a, b), border, curve });
        return;
    }
    let at = |p: &Uv| s.point(p.0, p.1);
    if run.len() == 2 {
        // a straight line in (u, v): its picture on the surface
        let line = crate::iges_params::dense_loop(s, run, 1e-3, 12);
        let n = line.len().clamp(16, 400);
        let q: Vec<Vec3> = (0..=n).map(|k| k as f64 / n as f64).map(|t| s.point(a.0 + (b.0 - a.0) * t, a.1 + (b.1 - a.1) * t)).collect();
        let curve = FITS.iter().find_map(|&e| fit(&q, e)).or_else(|| polyline(line.iter().map(at).collect()));
        out.extend(curve.map(|curve| Piece { uv: (a, b), border, curve }));
        return;
    }
    if run.len() >= 4 {
        let q: Vec<Vec3> = run.iter().map(at).collect();
        if let Some(c) = FITS.iter().find_map(|&e| fit(&q, e)) {
            let t = crate::ops::chord_params(&q);
            let (t0, t1) = c.domain();
            let near = run.windows(2).zip(t.windows(2)).all(|(w, t)| {
                let m = s.point(0.5 * (w[0].0 + w[1].0), 0.5 * (w[0].1 + w[1].1));
                let x = c.derivatives(t0 + (t1 - t0) * 0.5 * (t[0] + t[1]), 1);
                let e = m - x[0];
                let e = x[1].normalized(1e-12).map_or(e, |g| e - g * e.dot(g));
                e.norm() <= SAG
            });
            if near {
                out.push(Piece { uv: (a, b), border, curve: c });
                return;
            }
        }
    }
    if run.len() <= 8 {
        run.windows(2).for_each(|w| pieces(s, d, w, out));
        return;
    }
    let line = crate::iges_params::dense_loop(s, run, 1e-3, 12);
    out.extend(polyline(line.iter().map(at).collect()).map(|curve| Piece { uv: (a, b), border, curve }));
}

fn is_point(c: &NurbsCurve) -> bool {
    c.points.iter().all(|p| p.distance(c.points[0]) <= WELD)
}

fn ends(c: &NurbsCurve) -> (Vec3, Vec3) {
    (c.points[0], c.points[c.points.len() - 1])
}

fn area(l: &[Uv]) -> f64 {
    (0..l.len()).map(|k| (l[k], l[(k + 1) % l.len()])).map(|(p, q)| p.0 * q.1 - q.0 * p.1).sum::<f64>() / 2.0
}

/// A single face's vertices, edges and loops: seams of closed surfaces are one edge used twice, poles have none.
fn face_topology(s: &NurbsSurface, loops: &[Vec<Uv>]) -> Result<Topology, String> {
    let d = Domain::of(s);
    let whole = [vec![(d.u.0, d.v.0), (d.u.1, d.v.0), (d.u.1, d.v.1), (d.u.0, d.v.1)]];
    let loops = if loops.is_empty() { &whole[..] } else { loops };
    let (cu, cv) = crate::ops::closed_directions(s);
    let mut t = Topology { vertices: Vec::new(), edges: Vec::new(), loops: Vec::new() };
    let vertex = |t: &mut Topology, p: Vec3| match t.vertices.iter().position(|q| q.distance(p) <= WELD) {
        Some(k) => k,
        None => {
            t.vertices.push(p);
            t.vertices.len() - 1
        }
    };
    let mut borders: Vec<(u8, f64, f64, usize)> = Vec::new(); // border, from, to, edge
    for (k, l) in loops.iter().enumerate() {
        let mut l = clean(s, &d, l, true);
        if l.len() < 2 {
            continue;
        }
        if (area(&l) < 0.0) == (k == 0) {
            l.reverse();
        }
        let mut ps = Vec::new();
        loop_runs(s, &d, &l).iter().for_each(|r| pieces(s, &d, r, &mut ps));
        let mut uses = Vec::new();
        for p in ps {
            if is_point(&p.curve) {
                continue;
            }
            let (x, y, size) = if p.border == 1 || p.border == 2 { (p.uv.0 .1, p.uv.1 .1, d.size().1) } else { (p.uv.0 .0, p.uv.1 .0, d.size().0) };
            let twin = match p.border {
                1 if cu => 2,
                2 if cu => 1,
                3 if cv => 4,
                4 if cv => 3,
                _ => 0,
            };
            let same = |a: f64, b: f64| (a - b).abs() <= 1e-6 * size;
            if let Some(b) = borders.iter().find(|b| b.0 == twin && ((same(b.1, x) && same(b.2, y)) || (same(b.1, y) && same(b.2, x)))) {
                uses.push((b.3, same(b.1, x) && same(b.2, y)));
                continue;
            }
            let (a, b) = ends(&p.curve);
            let (from, to) = (vertex(&mut t, a), vertex(&mut t, b));
            t.edges.push(Edge { curve: p.curve, from, to });
            let e = t.edges.len() - 1;
            if p.border != 0 {
                borders.push((p.border, x, y, e));
            }
            uses.push((e, true));
        }
        if uses.is_empty() {
            if t.loops.is_empty() {
                return Err("its outer trim loop has no length".into());
            }
            continue;
        }
        t.loops.push(uses);
    }
    if t.loops.is_empty() {
        return Err("no usable trim loop".into());
    }
    Ok(t)
}

/// A shell's vertices and edges (cut at their corners) and its faces' loops of them.
fn shell_topology(sh: &Shell, items: &[Item]) -> (Topology, Vec<Vec<Vec<(usize, bool)>>>) {
    let mut t = Topology { vertices: sh.vertices.clone(), edges: Vec::new(), loops: Vec::new() };
    let mut cut: Vec<Vec<usize>> = Vec::new();
    for e in &sh.edges {
        let mut own = Vec::new();
        if let Shape::Face { surface, .. } = &items[sh.faces[e.face]].shape {
            let d = Domain::of(surface);
            let mut ps = Vec::new();
            let uv = clean(surface, &d, &e.uv, false);
            if uv.len() >= 2 {
                open_runs(surface, &d, &uv).iter().for_each(|r| pieces(surface, &d, r, &mut ps));
            }
            ps.retain(|p| !is_point(&p.curve));
            let n = ps.len();
            let mut at = e.from;
            for (k, p) in ps.into_iter().enumerate() {
                let to = if k + 1 == n {
                    e.to
                } else {
                    t.vertices.push(ends(&p.curve).1);
                    t.vertices.len() - 1
                };
                // (as it runs on the face: moved onto the shared vertices, faces narrower than the gaps fold up)
                t.edges.push(Edge { curve: p.curve, from: at, to });
                own.push(t.edges.len() - 1);
                at = to;
            }
        }
        cut.push(own);
    }
    let loops = sh.topology.iter().map(|f| f.as_ref().map_or(Vec::new(), |f| {
        f.loops.iter().map(|l| {
            l.iter().flat_map(|&(e, fwd)| {
                let c = &cut[e];
                (0..c.len()).map(move |k| if fwd { (c[k], true) } else { (c[c.len() - 1 - k], false) })
            }).collect::<Vec<_>>()
        }).filter(|l| !l.is_empty()).collect()
    })).collect();
    (t, loops)
}

// --------------------------------------------------------------------------- the file

/// What an item or shell became: the entity its node lists, and the one that carries its layer and colour.
struct Done {
    top: usize,
    items: Vec<(usize, usize)>, // (item, entity)
}

#[derive(Clone, Copy)]
enum Job {
    Item(usize),
    Shell(usize),
}

fn upper(c: &NurbsCurve) -> usize {
    c.points.len() + 1
}

/// At most this many entities.
fn size(t: &Topology, loops: usize, uses: usize) -> usize {
    2 * t.vertices.len() + t.edges.iter().map(|e| upper(&e.curve) + 1).sum::<usize>() + 2 * loops + uses
}

/// Write the document; the geometry is made and turned into text on all cores.
pub fn write_step(doc: &Document, out: &mut impl std::io::Write) -> std::io::Result<Report> {
    let mut report = Report::default();
    let nodes_ok = !doc.nodes.is_empty() && doc.nodes.iter().enumerate().all(|(k, n)| n.1.is_none_or(|p| p < k));
    let shells_ok = doc.shells.iter().all(|s| {
        s.faces.len() == s.topology.len() && s.faces.iter().all(|&i| matches!(doc.items.get(i), Some(Item { shape: Shape::Face { .. }, .. })))
            && s.edges.iter().all(|e| e.face < s.faces.len() && e.from < s.vertices.len() && e.to < s.vertices.len())
            && s.topology.iter().flatten().flat_map(|f| f.loops.iter().flatten()).all(|u| u.0 < s.edges.len())
    });
    let items_ok = doc.items.iter().all(|i| {
        i.node < doc.nodes.len() && i.layer.is_none_or(|l| l < doc.layers.len()) && i.colour.is_none_or(|c| c < doc.colours.len())
    });
    if !nodes_ok || !shells_ok || !items_ok {
        return Err(std::io::Error::new(std::io::ErrorKind::InvalidInput, "the document's numbers do not fit together"));
    }
    let name_schema = match doc.schema {
        Schema::Ap242 => "AP242_MANAGED_MODEL_BASED_3D_ENGINEERING_MIM_LF { 1 0 10303 442 1 1 4 }",
        Schema::Ap214 => "AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }",
    };
    write!(out, "ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION((''),'2;1');\nFILE_NAME({},{},(''),(''),{},{},'');\nFILE_SCHEMA(('{name_schema}'));\nENDSEC;\nDATA;\n",
           quoted(&doc.name), quoted(&doc.time), quoted(&doc.system), quoted(&doc.system))?;
    let mut b = Block { text: String::new(), next: 1 };
    // the frame and the units every representation shares
    let o = b.point("''", Vec3::ZERO);
    let z = b.add(format_args!("DIRECTION('',(0.,0.,1.))"));
    let x = b.add(format_args!("DIRECTION('',(1.,0.,0.))"));
    let axis = b.add(format_args!("AXIS2_PLACEMENT_3D('',#{o},#{z},#{x})"));
    let mm = b.add(format_args!("(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.))"));
    let rad = b.add(format_args!("(NAMED_UNIT(*)PLANE_ANGLE_UNIT()SI_UNIT($,.RADIAN.))"));
    let sr = b.add(format_args!("(NAMED_UNIT(*)SI_UNIT($,.STERADIAN.)SOLID_ANGLE_UNIT())"));
    let un = b.add(format_args!("UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-2),#{mm},'distance_accuracy_value','')"));
    let ctx = b.add(format_args!("(GEOMETRIC_REPRESENTATION_CONTEXT(3)GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT((#{un}))GLOBAL_UNIT_ASSIGNED_CONTEXT((#{mm},#{rad},#{sr}))REPRESENTATION_CONTEXT('',''))"));
    let (about, protocol, year) = match doc.schema {
        Schema::Ap242 => ("managed model based 3d engineering", "ap242_managed_model_based_3d_engineering", 2014),
        Schema::Ap214 => ("core data for automotive mechanical design processes", "automotive_design", 2000),
    };
    let ac = b.add(format_args!("APPLICATION_CONTEXT('{about}')"));
    b.add(format_args!("APPLICATION_PROTOCOL_DEFINITION('international standard','{protocol}',{year},#{ac})"));
    let pc = b.add(format_args!("PRODUCT_CONTEXT('',#{ac},'mechanical')"));
    let pdc = b.add(format_args!("PRODUCT_DEFINITION_CONTEXT('part definition',#{ac},'design')"));

    // the geometry, a stretch of items at a time: their edges, then (with their numbers known) their text
    let in_shell: std::collections::HashSet<usize> = doc.shells.iter().flat_map(|s| s.faces.iter().copied()).collect();
    let mut jobs: Vec<Job> = (0..doc.shells.len()).map(Job::Shell).collect();
    jobs.extend((0..doc.items.len()).filter(|i| !in_shell.contains(i)).map(Job::Item));
    let mut done: Vec<(Job, Done)> = Vec::new();
    for stretch in jobs.chunks(4096) {
        let made = crate::par::map(stretch, 8, |j| match *j {
            Job::Item(i) => match &doc.items[i].shape {
                Shape::Face { surface, loops } => face_topology(surface, loops).map(|mut t| {
                    let l = std::mem::take(&mut t.loops);
                    (t, vec![l])
                }),
                _ => Ok((Topology { vertices: Vec::new(), edges: Vec::new(), loops: Vec::new() }, Vec::new())),
            },
            Job::Shell(k) => {
                let (t, l) = shell_topology(&doc.shells[k], &doc.items);
                if l.iter().all(|x| x.is_empty()) { Err("a shell without faces".to_string()) } else { Ok((t, l)) }
            }
        });
        let mut work = Vec::new();
        for (j, m) in stretch.iter().zip(&made) {
            let first = b.next;
            match m {
                Err(e) => report.skipped.push((match *j { Job::Item(i) => i, Job::Shell(k) => doc.shells[k].faces.first().copied().unwrap_or(0) }, e.clone())),
                Ok((t, loops)) => {
                    let faces: Vec<usize> = match *j { Job::Item(i) => vec![i], Job::Shell(k) => doc.shells[k].faces.clone() };
                    let own: usize = faces.iter().map(|&i| match &doc.items[i].shape {
                        Shape::Face { surface, .. } => surface.points.len() + 2,
                        Shape::Curve(c) => upper(c),
                        Shape::Point(_) => 1,
                    }).sum();
                    b.next += own + 3 + size(t, loops.iter().map(Vec::len).sum(), loops.iter().flatten().map(Vec::len).sum());
                    report.edges += t.edges.len();
                    report.polylines += t.edges.iter().filter(|e| e.curve.degree == 1 && e.curve.points.len() > 2).count();
                    work.push((*j, t, loops, first, b.next));
                }
            }
        }
        let texts = crate::par::map(&work, 8, |(j, t, loops, first, end)| {
            let mut w = Block { text: String::new(), next: *first };
            let d = match *j {
                Job::Item(i) => {
                    let it = &doc.items[i];
                    let name = quoted(&it.name);
                    let top = match &it.shape {
                        Shape::Face { surface, .. } => {
                            let e = w.edges(t);
                            let l: Vec<Vec<(usize, bool)>> = loops[0].iter().map(|l| l.iter().map(|u| (e[u.0], u.1)).collect()).collect();
                            let f = w.face(&name, surface, &l, false);
                            let sh = w.add(format_args!("OPEN_SHELL({name},(#{f}))"));
                            w.add(format_args!("SHELL_BASED_SURFACE_MODEL({name},(#{sh}))"))
                        }
                        Shape::Curve(c) => w.curve(&name, c),
                        Shape::Point(p) => w.point(&name, *p),
                    };
                    Done { top, items: vec![(i, top)] }
                }
                Job::Shell(k) => {
                    let sh = &doc.shells[k];
                    let e = w.edges(t);
                    let mut faces = Vec::new();
                    for ((&i, f), l) in sh.faces.iter().zip(&sh.topology).zip(loops.iter()) {
                        let (Shape::Face { surface, .. }, Some(f), false) = (&doc.items[i].shape, f, l.is_empty()) else { continue };
                        let l: Vec<Vec<(usize, bool)>> = l.iter().map(|l| l.iter().map(|u| (e[u.0], u.1)).collect()).collect();
                        faces.push((i, w.face(&quoted(&doc.items[i].name), surface, &l, f.flip)));
                    }
                    let name = quoted(&sh.name);
                    let list = Block::refs(faces.iter().map(|f| f.1));
                    let top = if sh.closed {
                        let s = w.add(format_args!("CLOSED_SHELL({name},({list}))"));
                        w.add(format_args!("MANIFOLD_SOLID_BREP({name},#{s})"))
                    } else {
                        let s = w.add(format_args!("OPEN_SHELL({name},({list}))"));
                        w.add(format_args!("SHELL_BASED_SURFACE_MODEL({name},(#{s}))"))
                    };
                    Done { top, items: faces }
                }
            };
            assert!(w.next <= *end, "more entities than counted");
            (w.text, d)
        });
        out.write_all(b.text.as_bytes())?;
        b.text.clear();
        for ((j, ..), (text, d)) in work.iter().zip(texts) {
            out.write_all(text.as_bytes())?;
            done.push((*j, d));
        }
    }

    // what lies in each group
    let n = doc.nodes.len();
    let (mut solids, mut models, mut loose) = (vec![Vec::new(); n], vec![Vec::new(); n], vec![Vec::new(); n]);
    for (j, d) in &done {
        match *j {
            Job::Shell(k) => {
                let s = &doc.shells[k];
                let node = doc.items[s.faces[0]].node;
                if s.closed { solids[node].push(d.top) } else { models[node].push(d.top) }
                report.shells += 1;
                report.faces += d.items.len();
            }
            Job::Item(i) => {
                let node = doc.items[i].node;
                match doc.items[i].shape {
                    Shape::Face { .. } => {
                        models[node].push(d.top);
                        report.faces += 1;
                    }
                    Shape::Curve(_) => {
                        loose[node].push(d.top);
                        report.curves += 1;
                    }
                    Shape::Point(_) => {
                        loose[node].push(d.top);
                        report.points += 1;
                    }
                }
            }
        }
    }
    let mut products: Vec<(usize, usize)> = Vec::new(); // product definition, representation
    let mut used: std::collections::HashMap<&str, usize> = std::collections::HashMap::new();
    for (k, (name, _)) in doc.nodes.iter().enumerate() {
        let c = used.entry(name.as_str()).or_insert(0);
        *c += 1;
        let id = quoted(&if *c == 1 { name.clone() } else { format!("{name}#{c}") });
        let name = quoted(name);
        let pr = b.add(format_args!("PRODUCT({id},{name},'',(#{pc}))"));
        b.add(format_args!("PRODUCT_RELATED_PRODUCT_CATEGORY('part',$,(#{pr}))"));
        let fo = b.add(format_args!("PRODUCT_DEFINITION_FORMATION('','',#{pr})"));
        let pd = b.add(format_args!("PRODUCT_DEFINITION('design','',#{fo},#{pdc})"));
        let ds = b.add(format_args!("PRODUCT_DEFINITION_SHAPE('','',#{pd})"));
        let mut kinds: Vec<(&str, String)> = Vec::new();
        if !solids[k].is_empty() {
            kinds.push(("ADVANCED_BREP_SHAPE_REPRESENTATION", Block::refs(solids[k].iter().copied())));
        }
        if !models[k].is_empty() {
            kinds.push(("MANIFOLD_SURFACE_SHAPE_REPRESENTATION", Block::refs(models[k].iter().copied())));
        }
        if !loose[k].is_empty() {
            let s = b.add(format_args!("GEOMETRIC_CURVE_SET({},({}))", quoted("curves"), Block::refs(loose[k].iter().copied())));
            kinds.push(("GEOMETRICALLY_BOUNDED_WIREFRAME_SHAPE_REPRESENTATION", format!("#{s}")));
        }
        // one kind of geometry: the product's own representation; several: one each, tied to it
        let rep = if kinds.len() == 1 {
            b.add(format_args!("{}({name},({},#{axis}),#{ctx})", kinds[0].0, kinds[0].1))
        } else {
            let r = b.add(format_args!("SHAPE_REPRESENTATION({name},(#{axis}),#{ctx})"));
            for (kind, list) in &kinds {
                let g = b.add(format_args!("{kind}({name},({list},#{axis}),#{ctx})"));
                b.add(format_args!("SHAPE_REPRESENTATION_RELATIONSHIP('','',#{r},#{g})"));
            }
            r
        };
        b.add(format_args!("SHAPE_DEFINITION_REPRESENTATION(#{ds},#{rep})"));
        products.push((pd, rep));
    }
    for (k, (name, parent)) in doc.nodes.iter().enumerate() {
        let Some(p) = parent else { continue };
        let name = quoted(name);
        let nauo = b.add(format_args!("NEXT_ASSEMBLY_USAGE_OCCURRENCE({name},{name},'',#{},#{},$)", products[*p].0, products[k].0));
        let ds = b.add(format_args!("PRODUCT_DEFINITION_SHAPE('','',#{nauo})"));
        let t = b.add(format_args!("ITEM_DEFINED_TRANSFORMATION('','',#{axis},#{axis})"));
        let r = b.add(format_args!("(REPRESENTATION_RELATIONSHIP('','',#{},#{})REPRESENTATION_RELATIONSHIP_WITH_TRANSFORMATION(#{t})SHAPE_REPRESENTATION_RELATIONSHIP())", products[k].1, products[*p].1));
        b.add(format_args!("CONTEXT_DEPENDENT_SHAPE_REPRESENTATION(#{r},#{ds})"));
    }

    // colours, layers, what is hidden
    let mut styles: std::collections::HashMap<(usize, bool), usize> = std::collections::HashMap::new();
    let mut null_style = None;
    let (mut styled, mut hidden) = (Vec::new(), Vec::new());
    let mut on_layer: Vec<Vec<usize>> = vec![Vec::new(); doc.layers.len()];
    for (j, d) in &done {
        // a shell on one layer is on it as a whole
        let one = match j {
            Job::Shell(_) => {
                let l = doc.items[d.items[0].0].layer;
                d.items.iter().all(|x| doc.items[x.0].layer == l).then_some(l)
            }
            Job::Item(_) => None,
        };
        if let Some(Some(l)) = one {
            on_layer[l].push(d.top);
        }
        for &(i, e) in &d.items {
            let it = &doc.items[i];
            if let (Some(l), None) = (it.layer, one) {
                on_layer[l].push(e);
            }
            let is_curve = matches!(it.shape, Shape::Curve(_));
            if matches!(it.shape, Shape::Point(_)) {
                continue;
            }
            let st = match it.colour {
                Some(c) => *styles.entry((c, is_curve)).or_insert_with(|| {
                    let ([r, g, bl], name) = &doc.colours[c];
                    let (rgb, name) = (reals(&[*r, *g, *bl].map(|x| if x.is_finite() { x.clamp(0.0, 1.0) } else { 0.0 })), quoted(name));
                    let c = b.add(format_args!("COLOUR_RGB({name},{rgb})"));
                    let s = if is_curve {
                        let f = b.add(format_args!("DRAUGHTING_PRE_DEFINED_CURVE_FONT('continuous')"));
                        b.add(format_args!("CURVE_STYLE({name},#{f},POSITIVE_LENGTH_MEASURE(0.1),#{c})"))
                    } else {
                        let a = b.add(format_args!("FILL_AREA_STYLE_COLOUR({name},#{c})"));
                        let a = b.add(format_args!("FILL_AREA_STYLE({name},(#{a}))"));
                        let a = b.add(format_args!("SURFACE_STYLE_FILL_AREA(#{a})"));
                        let a = b.add(format_args!("SURFACE_SIDE_STYLE({name},(#{a}))"));
                        b.add(format_args!("SURFACE_STYLE_USAGE(.BOTH.,#{a})"))
                    };
                    b.add(format_args!("PRESENTATION_STYLE_ASSIGNMENT((#{s}))"))
                }),
                None if it.hidden => *null_style.get_or_insert_with(|| b.add(format_args!("PRESENTATION_STYLE_ASSIGNMENT((NULL_STYLE(.NULL.)))"))),
                None => continue,
            };
            let s = b.add(format_args!("STYLED_ITEM('',(#{st}),#{e})"));
            styled.push(s);
            if it.hidden {
                hidden.push(s);
            }
        }
    }
    if !styled.is_empty() {
        b.add(format_args!("MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION('',({}),#{ctx})", Block::refs(styled)));
    }
    if !hidden.is_empty() {
        b.add(format_args!("INVISIBILITY(({}))", Block::refs(hidden)));
    }
    for (name, items) in doc.layers.iter().zip(on_layer) {
        if !items.is_empty() {
            // (Alias takes the layer's name from the description)
            let name = quoted(name);
            b.add(format_args!("PRESENTATION_LAYER_ASSIGNMENT({name},{name},({}))", Block::refs(items)));
        }
    }
    out.write_all(b.text.as_bytes())?;
    out.write_all(b"ENDSEC;\nEND-ISO-10303-21;\n")?;
    Ok(report)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn numbers_and_strings() {
        for (x, want) in [(0.0, "0."), (-0.0, "0."), (1.0, "1."), (-12.5, "-12.5"), (1e-7, "1.E-7"), (-1.25e-9, "-1.25E-9"), (1e20, "1.E20"), (0.1, "0.1"), (f64::NAN, "0.")] {
            let mut s = String::new();
            real(&mut s, x);
            assert_eq!(s, want);
        }
        assert_eq!(quoted("it's a \\ T\u{fc}r\u{df}"), "'it''s a \\\\ T\\X2\\00FC\\X0\\r\\X2\\00DF\\X0\\'");
        assert_eq!(quoted("\u{4e00}\u{4e01}"), "'\\X2\\4E004E01\\X0\\'");
        let near = 0.5 + 4e-13;
        assert_eq!(multiplicities(&[0.0, 0.0, 0.5, near, 1.0, 1.0], 1).0, "2,1,1,2");
        assert_eq!(multiplicities(&[0.0, 0.0, 0.0, 0.5, near, 1.0 - 4e-13, 1.0, 1.0], 2).0, "3,2,3");
        assert_eq!(multiplicities(&[0.0, 0.0, 0.5, 1.0, 1.0], 1), ("2,1,2".to_string(), "0.,0.5,1.".to_string()));
    }

    #[test]
    fn a_circle_is_fitted_with_few_spans() {
        let q: Vec<Vec3> = (0..=200).map(|k| k as f64 / 200.0 * std::f64::consts::PI).map(|a| Vec3::new(50.0 * a.cos(), 50.0 * a.sin(), 3.0)).collect();
        let c = fit(&q, FIT).unwrap();
        assert!(c.degree == 3 && c.span_count() <= 16, "{} spans", c.span_count());
        for k in 0..=1000 {
            let p = c.point(k as f64 / 1000.0);
            assert!(((p.x * p.x + p.y * p.y).sqrt() - 50.0).abs() < 2.0 * FIT && (p.z - 3.0).abs() < 1e-9);
        }
        let l: Vec<Vec3> = (0..9).map(|k| Vec3::new(k as f64, 2.0 * k as f64, 0.0)).collect();
        assert_eq!(fit(&l, FIT).unwrap().points.len(), 2);
    }
}
