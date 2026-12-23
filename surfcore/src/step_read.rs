// SPDX-License-Identifier: Apache-2.0
//! STEP (ISO 10303-21, AP203/AP214/AP242) import prototype: B-spline curves and surfaces
//! (also the rational complex-entity form), planes, cylinders and cones, and B-rep faces
//! (ADVANCED_FACE with edge loops). Analytic surfaces are turned into exact NURBS bounded
//! to the face; edge loops are sampled in model space and projected into the surface's
//! (u, v) space, so the result has the same shape as the IGES reader's.

use std::collections::HashMap;

mod more;

use crate::curve::NurbsCurve;
use crate::iges_read::{IgesModel, ImportedCurve, ImportedFace, ImportedPoint};
use crate::surface::NurbsSurface;
use crate::vec3::Vec3;
use crate::Error;

#[derive(Clone, Debug)]
#[allow(dead_code)]
enum Val {
    Ref(usize),
    Num(f64),
    Str(String),
    Enum(String),
    List(Vec<Val>),
    Typed(String, Vec<Val>),
    Null,
}

impl Val {
    fn num(&self) -> f64 {
        match self {
            Val::Num(x) => *x,
            Val::Typed(_, a) if !a.is_empty() => a[0].num(),
            _ => 0.0,
        }
    }
    fn r(&self) -> Option<usize> {
        if let Val::Ref(r) = self {
            Some(*r)
        } else {
            None
        }
    }
    fn list(&self) -> &[Val] {
        if let Val::List(l) = self {
            l
        } else {
            &[]
        }
    }
    fn flag(&self) -> bool {
        matches!(self, Val::Enum(e) if e == "T")
    }
}

static NULLV: Val = Val::Null;
const MAX_NEST: usize = 128;
const MAX_REF_DEPTH: usize = 16;
const MAX_KNOTS: usize = 1_000_000;

fn at(a: &[Val], i: usize) -> &Val {
    a.get(i).unwrap_or(&NULLV)
}

/// One record: simple (one part) or complex (several typed parts).
type Record = Vec<(String, Vec<Val>)>;

struct Parser<'a> {
    s: &'a [u8],
    i: usize,
    depth: usize,
    too_deep: bool,
}

impl<'a> Parser<'a> {
    fn ws(&mut self) {
        while self.i < self.s.len() && (self.s[self.i] as char).is_whitespace() {
            self.i += 1;
        }
    }
    fn peek(&mut self) -> u8 {
        self.ws();
        if self.i < self.s.len() {
            self.s[self.i]
        } else {
            0
        }
    }
    fn ident(&mut self) -> String {
        self.ws();
        let st = self.i;
        while self.i < self.s.len() && ((self.s[self.i] as char).is_ascii_alphanumeric() || self.s[self.i] == b'_') {
            self.i += 1;
        }
        String::from_utf8_lossy(&self.s[st..self.i]).to_uppercase()
    }
    /// `CARTESIAN_POINT('', (x, y, z));` without a name, read whole; None (and nothing read) for anything else.
    fn plain_point(&mut self) -> Option<[f64; 3]> {
        let st = self.i;
        let q = self.point_values();
        if q.is_none() {
            self.i = st;
        }
        q
    }
    fn point_values(&mut self) -> Option<[f64; 3]> {
        const NAME: &[u8] = b"CARTESIAN_POINT";
        self.ws();
        if !self.s[self.i..].starts_with(NAME) {
            return None;
        }
        self.i += NAME.len();
        for c in *b"(''," {
            if self.peek() != c {
                return None;
            }
            self.i += 1;
        }
        if self.peek() != b'(' {
            return None;
        }
        self.i += 1;
        let mut q = [0.0; 3];
        for k in 0..3 {
            let c = self.peek();
            if !(c == b'-' || c == b'+' || c.is_ascii_digit()) {
                return None;
            }
            q[k] = self.value().num();
            match self.peek() {
                b',' if k < 2 => self.i += 1,
                b')' => break,
                _ => return None,
            }
        }
        for c in *b"));" {
            if self.peek() != c {
                return None;
            }
            self.i += 1;
        }
        Some(q)
    }
    fn args(&mut self) -> Vec<Val> {
        // expects '('
        let mut out = Vec::new();
        if self.peek() != b'(' {
            return out;
        }
        if self.depth >= MAX_NEST {
            // too deeply nested: stop parsing altogether (the caller reports an error)
            self.too_deep = true;
            self.i = self.s.len();
            return out;
        }
        self.depth += 1;
        self.i += 1;
        loop {
            match self.peek() {
                b')' => {
                    self.i += 1;
                    break;
                }
                b',' => {
                    self.i += 1;
                }
                0 => break,
                _ => out.push(self.value()),
            }
        }
        self.depth -= 1;
        out
    }
    fn value(&mut self) -> Val {
        let c = self.peek();
        match c {
            b'#' => {
                self.i += 1;
                let st = self.i;
                while self.i < self.s.len() && self.s[self.i].is_ascii_digit() {
                    self.i += 1;
                }
                Val::Ref(std::str::from_utf8(&self.s[st..self.i]).unwrap_or("0").parse().unwrap_or(0))
            }
            b'\'' => {
                self.i += 1;
                let mut t = Vec::new();
                while self.i < self.s.len() {
                    if self.s[self.i] == b'\'' {
                        if self.i + 1 < self.s.len() && self.s[self.i + 1] == b'\'' {
                            t.push(b'\'');
                            self.i += 2;
                            continue;
                        }
                        self.i += 1;
                        break;
                    }
                    t.push(self.s[self.i]);
                    self.i += 1;
                }
                Val::Str(more::decode(&String::from_utf8_lossy(&t)))
            }
            b'.' => {
                self.i += 1;
                let st = self.i;
                while self.i < self.s.len() && self.s[self.i] != b'.' {
                    self.i += 1;
                }
                let e = String::from_utf8_lossy(&self.s[st..self.i]).into_owned();
                self.i += 1;
                Val::Enum(e)
            }
            b'(' => Val::List(self.args()),
            b'$' | b'*' => {
                self.i += 1;
                Val::Null
            }
            b'"' => {
                self.i += 1;
                while self.i < self.s.len() && self.s[self.i] != b'"' {
                    self.i += 1;
                }
                self.i += 1;
                Val::Null
            }
            c if c == b'-' || c == b'+' || c.is_ascii_digit() => {
                let st = self.i;
                while self.i < self.s.len() && (self.s[self.i].is_ascii_digit() || b"+-.eE".contains(&self.s[self.i])) {
                    self.i += 1;
                }
                Val::Num(std::str::from_utf8(&self.s[st..self.i]).unwrap_or("0").parse().unwrap_or(0.0))
            }
            _ => {
                let name = self.ident();
                if name.is_empty() {
                    self.i += 1;
                    return Val::Null;
                }
                let a = self.args();
                Val::Typed(name, a)
            }
        }
    }
}

/// The points of a file without a name (nearly all of a large file's records): sorted by number, three numbers each.
#[derive(Default)]
struct Points(Vec<(usize, [f64; 3])>);

impl Points {
    fn get(&self, id: usize) -> Option<Vec3> {
        let k = self.0.binary_search_by_key(&id, |p| p.0).ok()?;
        Some(Vec3::from_array(self.0[k].1))
    }
}

/// A file's records by their number, its plain points apart.
#[derive(Default)]
struct Data {
    rec: HashMap<usize, Record>,
    points: Points,
}

/// What one stretch of the data section holds.
#[derive(Default)]
struct Part {
    rec: Vec<(usize, Record)>,
    points: Vec<(usize, [f64; 3])>,
    /// END-ISO was met: what comes after it does not count
    ended: bool,
    too_deep: bool,
}

/// Bytes of the data section that one thread reads at a time.
const STRETCH: usize = 4 << 20;

fn parse(text: &str) -> Result<Data, Error> {
    parse_by(text, STRETCH)
}

fn parse_by(text: &str, stretch: usize) -> Result<Data, Error> {
    // strip comments (not inside strings)
    let mut clean = String::new();
    let mut rest = text;
    while let Some(k) = rest.find("/*") {
        // an odd number of quotes since the last cut: the sign is part of a string
        if rest[..k].bytes().filter(|&c| c == b'\'').count() % 2 == 1 {
            let e = rest[k..].find('\'').map_or(rest.len(), |e| k + e + 1);
            clean.push_str(&rest[..e]);
            rest = &rest[e..];
            continue;
        }
        clean.push_str(&rest[..k]);
        rest = match rest[k..].find("*/") {
            Some(e) => &rest[k + e + 2..],
            None => "",
        };
    }
    // (AP242 files may hold several data sections, each `DATA;` or `DATA(...);`)
    let start = |t: &str| {
        let k = t.find("DATA;");
        t[..k.unwrap_or(t.len())].find("DATA(").or(k)
    };
    // comments only in the header, as usual: the data section is read where it is, else from a copy without them
    let data = if start(&clean).is_none() && start(rest).is_some() {
        rest
    } else {
        clean.push_str(rest);
        &clean[..]
    };
    let data = &data.as_bytes()[start(data).map_or(0, |k| k + 4)..];
    // each stretch begins after a `;` that is not part of a string (an even number of quotes before it)
    let blocks: Vec<&[u8]> = data.chunks(stretch.max(1)).collect();
    let quotes = crate::par::map(&blocks, 1, |b| b.iter().filter(|&&c| c == b'\'').count());
    let (mut cuts, mut odd) = (vec![0], false);
    for (k, n) in quotes.iter().enumerate() {
        if k > 0 {
            let mut inside = odd;
            let from = k * stretch.max(1);
            let end = data[from..].iter().position(|&c| {
                inside ^= c == b'\'';
                c == b';' && !inside
            });
            let Some(end) = end else { break };         // (a quote never closed: nothing more to cut)
            if from + end + 1 > *cuts.last().unwrap() {
                cuts.push(from + end + 1);
            }
        }
        odd ^= n % 2 == 1;
    }
    if *cuts.last().unwrap() < data.len() || cuts.len() == 1 {
        cuts.push(data.len());
    }
    let parts: Vec<&[u8]> = cuts.windows(2).map(|w| &data[w[0]..w[1]]).collect();
    let mut out = Data::default();
    for p in crate::par::map(&parts, 1, |b| parse_part(b)) {
        if p.too_deep {
            return Err(Error::Invalid("STEP data nested too deeply".into()));
        }
        out.rec.extend(p.rec);
        out.points.0.extend(p.points);
        if p.ended {
            break;
        }
    }
    // in the order of their numbers; of two with the same number the last one counts
    let pts = &mut out.points.0;
    pts.sort_by_key(|p| p.0);
    pts.dedup_by(|later, kept| {
        let same = later.0 == kept.0;
        if same {
            kept.1 = later.1;
        }
        same
    });
    pts.shrink_to_fit();
    Ok(out)
}

/// The records of a stretch of the data section.
fn parse_part(b: &[u8]) -> Part {
    let mut out = Part::default();
    let mut p = Parser { s: b, i: 0, depth: 0, too_deep: false };
    loop {
        // find next '#'
        while p.i < b.len() && b[p.i] != b'#' {
            if b[p.i] == b'E' && b[p.i..].starts_with(b"END-ISO") {
                out.ended = true;
                return out;
            }
            p.i += 1;
        }
        if p.i >= b.len() {
            break;
        }
        p.i += 1;
        let st = p.i;
        while p.i < b.len() && b[p.i].is_ascii_digit() {
            p.i += 1;
        }
        let id: usize = std::str::from_utf8(&b[st..p.i]).unwrap_or("0").parse().unwrap_or(0);
        if p.peek() != b'=' {
            continue;
        }
        p.i += 1;
        if let Some(q) = p.plain_point() {
            out.points.push((id, q));
            continue;
        }
        let mut rec: Record = Vec::new();
        if p.peek() == b'(' {
            p.i += 1;
            while p.peek() != b')' && p.peek() != 0 {
                let name = p.ident();
                if name.is_empty() {
                    p.i += 1;
                    continue;
                }
                let a = p.args();
                rec.push((name, a));
            }
            p.i += 1;
        } else {
            let name = p.ident();
            let a = p.args();
            rec.push((name, a));
        }
        // to ';'
        while p.i < b.len() && b[p.i] != b';' {
            p.i += 1;
        }
        if p.too_deep {
            out.too_deep = true;
            return out;
        }
        out.rec.push((id, rec));
    }
    out
}

struct Model {
    /// the records; plain points are in `points`, not here
    rec: HashMap<usize, Record>,
    points: Points,
    /// the file's main units, and how far an edge's points may cut a corner (model units)
    units: more::Units,
    chord: f64,
}

impl Model {
    fn get(&self, id: usize) -> Option<&Record> {
        self.rec.get(&id)
    }
    fn simple(&self, id: usize) -> Option<(&str, &[Val])> {
        let r = self.get(id)?;
        let f = r.first()?;
        Some((f.0.as_str(), f.1.as_slice()))
    }
    fn part(&self, id: usize, name: &str) -> Option<&[Val]> {
        self.get(id)?.iter().find(|(n, _)| n == name).map(|(_, a)| a.as_slice())
    }
    fn point(&self, id: usize) -> Vec3 {
        self.point_d(id, 0)
    }
    fn point_d(&self, id: usize, depth: usize) -> Vec3 {
        if depth > MAX_REF_DEPTH {
            return Vec3::ZERO;
        }
        if let Some(p) = self.points.get(id) {
            return p;
        }
        match self.simple(id) {
            Some(("CARTESIAN_POINT", a)) => {
                let c = a.get(1).map(|v| v.list()).unwrap_or(&[]);
                Vec3::new(c.first().map_or(0.0, |v| v.num()), c.get(1).map_or(0.0, |v| v.num()), c.get(2).map_or(0.0, |v| v.num()))
            }
            Some(("VERTEX_POINT", a)) => a.get(1).and_then(|v| v.r()).map_or(Vec3::ZERO, |r| self.point_d(r, depth + 1)),
            _ => Vec3::ZERO,
        }
    }
    fn direction(&self, id: usize) -> Vec3 {
        self.direction_d(id, 0)
    }
    fn direction_d(&self, id: usize, depth: usize) -> Vec3 {
        if depth > MAX_REF_DEPTH {
            return Vec3::new(0.0, 0.0, 1.0);
        }
        match self.simple(id) {
            Some(("DIRECTION", a)) => {
                let c = a.get(1).map(|v| v.list()).unwrap_or(&[]);
                Vec3::new(c.first().map_or(0.0, |v| v.num()), c.get(1).map_or(0.0, |v| v.num()), c.get(2).map_or(0.0, |v| v.num()))
            }
            Some(("VECTOR", a)) => {
                let d = a.get(1).and_then(|v| v.r()).map_or(Vec3::ZERO, |r| self.direction_d(r, depth + 1));
                d.normalized(1e-300).unwrap_or(d) * a.get(2).map_or(1.0, |v| v.num())
            }
            _ => Vec3::new(0.0, 0.0, 1.0),
        }
    }
    /// (origin, x, y, z) of an AXIS2_PLACEMENT_3D.
    fn frame(&self, id: usize) -> (Vec3, Vec3, Vec3, Vec3) {
        let a = self.simple(id).map(|x| x.1).unwrap_or(&[]);
        let o = a.get(1).and_then(|v| v.r()).map_or(Vec3::ZERO, |r| self.point(r));
        let z = a.get(2).and_then(|v| v.r()).map_or(Vec3::new(0.0, 0.0, 1.0), |r| self.direction(r)).normalized(1e-300).unwrap_or(Vec3::new(0.0, 0.0, 1.0));
        let xr = a.get(3).and_then(|v| v.r()).map(|r| self.direction(r)).unwrap_or_else(|| if z.x.abs() < 0.9 { Vec3::new(1.0, 0.0, 0.0) } else { Vec3::new(0.0, 1.0, 0.0) });
        let x = (xr - z * xr.dot(z)).normalized(1e-300).unwrap_or(Vec3::new(1.0, 0.0, 0.0));
        (o, x, z.cross(x), z)
    }

    fn knots(mults: &[Val], ks: &[Val]) -> Result<Vec<f64>, Error> {
        let mut out = Vec::new();
        for (m, k) in mults.iter().zip(ks) {
            let mm = m.num();
            if !mm.is_finite() || mm < 0.0 || mm > MAX_KNOTS as f64 || out.len() + mm as usize > MAX_KNOTS {
                return Err(Error::Invalid("invalid knot multiplicity".into()));
            }
            for _ in 0..(mm as usize) {
                out.push(k.num());
            }
        }
        Ok(out)
    }
    fn degree(v: &Val) -> Result<usize, Error> {
        let d = v.num();
        if !d.is_finite() || !(0.0..=1000.0).contains(&d) {
            return Err(Error::Invalid("invalid B-spline degree".into()));
        }
        Ok(d as usize)
    }

    /// A knot inside that stands there more often than the degree, with its control points on one place (Surfcore wrote such edges
    /// before v0.461.0 for two trim points almost on each other): one time less for every double point.
    fn without_doubles(deg: usize, mut k: Vec<f64>, mut p: Vec<Vec3>, mut w: Option<Vec<f64>>) -> (Vec<f64>, Vec<Vec3>, Option<Vec<f64>>) {
        if k.len() != p.len() + deg + 1 || w.as_ref().is_some_and(|w| w.len() != p.len()) || !k.windows(2).all(|x| x[0] <= x[1]) {
            return (k, p, w);
        }
        let size = p.iter().fold(0.0f64, |m, q| m.max(q.distance(p[0])));
        let mut i = deg + 1;
        while i + deg < k.len() && i < p.len() {
            // knots i ..= i + deg are one: control points i - 1 and i are the curve's two ends there
            if k[i] == k[i + deg] && i + deg < p.len() && k[i] > k[deg] && p[i].distance(p[i - 1]) <= 1e-8 * size {
                k.remove(i);
                p.remove(i);
                if let Some(w) = w.as_mut() {
                    w.remove(i);
                }
            } else {
                i += 1;
            }
        }
        (k, p, w)
    }

    fn bspline_curve(&self, id: usize) -> Result<NurbsCurve, Error> {
        let r = self.get(id).ok_or_else(|| Error::Invalid(format!("#{id} missing")))?;
        // (the complex form's parts leave out the name)
        let (b, k, w, o) = if r.len() == 1 {
            let a = r[0].1.as_slice();
            (a, (r[0].0 == "B_SPLINE_CURVE_WITH_KNOTS").then(|| a.get(6..8)).flatten(), None, 1)
        } else {
            let b = self.part(id, "B_SPLINE_CURVE").ok_or_else(|| Error::Invalid("bad complex curve".into()))?;
            let w = self.part(id, "RATIONAL_B_SPLINE_CURVE").map(|a| at(a, 0).list().iter().map(|v| v.num()).collect::<Vec<f64>>());
            (b, self.part(id, "B_SPLINE_CURVE_WITH_KNOTS").and_then(|k| k.get(0..2)), w, 0)
        };
        let deg = Self::degree(at(b, o))?;
        let pts: Vec<Vec3> = at(b, o + 1).list().iter().filter_map(|v| v.r()).map(|r| self.point(r)).collect();
        let knots = match k {
            Some(k) => Self::knots(k[0].list(), k[1].list())?,
            None => self.implied_knots(id, deg, pts.len())?,
        };
        let (knots, pts, w) = Self::without_doubles(deg, knots, pts, w);
        NurbsCurve::new(deg, knots, pts, w)
    }

    fn bspline_surface(&self, id: usize) -> Result<NurbsSurface, Error> {
        let r = self.get(id).ok_or_else(|| Error::Invalid(format!("#{id} missing")))?;
        let (b, k, w, o) = if r.len() == 1 {
            let a = r[0].1.as_slice();
            (a, (r[0].0 == "B_SPLINE_SURFACE_WITH_KNOTS").then(|| a.get(8..12)).flatten(), None, 1)
        } else {
            let b = self.part(id, "B_SPLINE_SURFACE").ok_or_else(|| Error::Invalid("bad complex surface".into()))?;
            let w = self.part(id, "RATIONAL_B_SPLINE_SURFACE").map(|a| at(a, 0).list().iter().flat_map(|row| row.list().iter().map(|v| v.num())).collect::<Vec<f64>>());
            (b, self.part(id, "B_SPLINE_SURFACE_WITH_KNOTS").and_then(|k| k.get(0..4)), w, 0)
        };
        let (du, dv) = (Self::degree(at(b, o))?, Self::degree(at(b, o + 1))?);
        let rows = at(b, o + 2).list();
        let nu = rows.len();
        let nv = rows.first().map_or(0, |r| r.list().len());
        let pts: Vec<Vec3> = rows.iter().flat_map(|row| row.list().iter().filter_map(|v| v.r()).map(|r| self.point(r))).collect();
        let (ku, kv) = match k {
            Some(k) => (Self::knots(k[0].list(), k[2].list())?, Self::knots(k[1].list(), k[3].list())?),
            None => (self.implied_knots(id, du, nu)?, self.implied_knots(id, dv, nv)?),
        };
        NurbsSurface::new(du, dv, ku, kv, nu, nv, pts, w)
    }

    /// 3D geometry id behind an edge's curve (SURFACE_CURVE / SEAM_CURVE unwrap).
    fn curve3d(&self, id: usize) -> usize {
        self.curve3d_d(id, 0)
    }
    fn curve3d_d(&self, id: usize, depth: usize) -> usize {
        if depth > MAX_REF_DEPTH {
            return id;
        }
        match self.simple(id) {
            Some(("SURFACE_CURVE", a)) | Some(("SEAM_CURVE", a)) | Some(("INTERSECTION_CURVE", a)) => a.get(1).and_then(|v| v.r()).map_or(id, |r| self.curve3d_d(r, depth + 1)),
            _ => id,
        }
    }

    /// Points along an edge curve from vertex a to vertex b (in that order).
    fn sample_edge(&self, geom: usize, pa: Vec3, pb: Vec3, same_sense: bool, n: usize, warnings: &mut Vec<String>) -> Vec<Vec3> {
        let (mut g, mut same_sense) = (self.curve3d(geom), same_sense);
        for _ in 0..8 {
            // a trimmed line or conic: between its vertices on the curve itself, in the trimmed curve's direction
            match self.simple(g) {
                Some(("TRIMMED_CURVE", a)) => {
                    let b = self.curve3d(at(a, 1).r().unwrap_or(0));
                    if !matches!(self.kind(b), "LINE" | "CIRCLE" | "ELLIPSE" | "TRIMMED_CURVE") {
                        break;
                    }
                    same_sense ^= !a.get(4).map_or(true, |v| v.flag());
                    g = b;
                }
                _ => break,
            }
        }
        let kind = self.kind(g).to_string();
        let closed = pa.distance(pb) < 1e-9;
        match kind.as_str() {
            "LINE" => (0..=n).map(|k| pa + (pb - pa) * (k as f64 / n as f64)).collect(),
            "CIRCLE" | "ELLIPSE" => {
                let a = self.simple(g).map_or(&[][..], |x| x.1);
                let (o, x, y, _) = self.frame(at(a, 1).r().unwrap_or(0));
                let r1 = at(a, 2).num();
                let r2 = if kind == "ELLIPSE" { at(a, 3).num() } else { r1 };
                let ang = |p: Vec3| -> f64 { ((p - o).dot(y) / r2).atan2((p - o).dot(x) / r1) };
                let (t0, mut t1) = (ang(pa), ang(pb));
                // the circle runs counter-clockwise about its axis; same_sense false = clockwise
                if same_sense {
                    while t1 <= t0 + 1e-12 {
                        t1 += std::f64::consts::TAU;
                    }
                } else {
                    while t1 >= t0 - 1e-12 {
                        t1 -= std::f64::consts::TAU;
                    }
                }
                if closed {
                    t1 = t0 + if same_sense { std::f64::consts::TAU } else { -std::f64::consts::TAU };
                }
                more::along(&|t| o + x * (r1 * t.cos()) + y * (r2 * t.sin()), t0, t1, n, self.chord, &[])
            }
            _ => {
                let built = match kind.as_str() {
                    "PARABOLA" | "HYPERBOLA" => match (self.param_at(g, pa, 0), self.param_at(g, pb, 0)) {
                        // run from the first vertex to the second whatever the sense says: it has one way only
                        (Some(a), Some(b)) => self.curve_between(g, a, b, 0).map(|c| {
                            same_sense = true;
                            c
                        }),
                        _ => Err(Error::Invalid("vertices not on the curve".into())),
                    },
                    _ => self.whole_curve(g, 0),
                };
                let c = match built {
                    Ok(c) => c,
                    Err(e) => {
                        warnings.push(format!("edge curve #{g}: taken as a straight line, {e}"));
                        return vec![pa, pb];
                    }
                };
                let (d0, d1) = c.domain();
                // a closed curve (a ring split into edges at vertices off its seam): the edge runs from its start in
                // the curve's direction (against it when same_sense is false), through the seam where needed
                let ring = c.point(d0).distance(c.point(d1)) <= 1e-6 * (1.0 + c.point(d0).norm());
                // a vertex on an end of the curve (the usual case) takes that end's parameter: the closest-point search
                // over a long curve was most of a big file's edge time (58 of 152 s on a 38476-face file)
                let (e0, e1) = (c.point(d0), c.point(d1));
                let tol = 1e-7 * (1.0 + e0.norm().max(e1.norm()));
                let param = |p: Vec3| if p.distance(e0) <= tol { d0 } else if p.distance(e1) <= tol { d1 } else { c.closest_param(p) };
                let ua = param(pa);
                let ub = if closed { ua } else { param(pb) };
                let period = d1 - d0;
                // one vertex, but the curve's ends are a little apart (faces sewn within a tolerance): the whole curve
                // Likewise a ring whose vertices both lie at its own start (the gap between them is another edge)
                let near = 1e-5 * (1.0 + e0.norm());
                let at_start = ring && !closed && pa.distance(e0) <= near && pb.distance(e0) <= near && {
                    let d = (ub - ua).abs();
                    d.min(period - d) <= 1e-3 * period
                };
                let (ua, mut ub) = if (closed && !ring) || at_start { if same_sense { (d0, d1) } else { (d1, d0) } } else { (ua, ub) };
                if ring && period > 0.0 {
                    if same_sense && ub <= ua + 1e-12 * period.max(1.0) {
                        ub += period;
                    } else if !same_sense && ub >= ua - 1e-12 * period.max(1.0) {
                        ub -= period;
                    }
                }
                // through the seam only on a ring (elsewhere a rounding step past an end stays at that end); the last
                // sample exactly at the end parameter
                let wrap = |u: f64| if !ring { u.clamp(d0, d1) } else if u > d1 { u - period } else if u < d0 { u + period } else { u };
                // its sharp knots (a polyline's corners) are points of the edge
                let p = c.degree;
                let mut corners: Vec<f64> = Vec::new();
                if p == 1 || c.knots.len() < 4096 {
                    let k = &c.knots[p + 1..c.points.len()];
                    corners.extend((0..k.len()).filter(|&i| k[i..].iter().take_while(|x| **x == k[i]).count() >= p).map(|i| k[i]));
                }
                if ring {
                    let m = corners.len();
                    (0..m).for_each(|i| corners.extend([corners[i] + period, corners[i] - period]));
                }
                more::along(&|u| c.point(wrap(u)), ua, ub, n.max(c.span_count().min(24)), self.chord, &corners)
            }
        }
    }

    /// Model-space loop: points of all oriented edges in order.
    fn loop_points(&self, loop_id: usize, warnings: &mut Vec<String>) -> Vec<Vec3> {
        let mut pts: Vec<Vec3> = Vec::new();
        let a = match self.simple(loop_id) {
            Some(("EDGE_LOOP", a)) => a,
            Some(("POLY_LOOP", a)) => {
                return a.get(1).map(|l| l.list().iter().filter_map(|v| v.r()).map(|r| self.point(r)).collect()).unwrap_or_default();
            }
            Some(("VERTEX_LOOP", a)) => return vec![a.get(1).and_then(|v| v.r()).map_or(Vec3::ZERO, |r| self.point(r))],
            _ => return pts,
        };
        for oe in a.get(1).map(|v| v.list()).unwrap_or(&[]) {
            let Some(oe) = oe.r() else { continue };
            let Some(("ORIENTED_EDGE", oa)) = self.simple(oe) else { continue };
            let forward = oa.get(4).map_or(true, |v| v.flag());
            let Some(ec) = oa.get(3).and_then(|v| v.r()) else { continue };
            let Some(("EDGE_CURVE", ea)) = self.simple(ec) else { continue };
            let va = ea.get(1).and_then(|v| v.r()).map_or(Vec3::ZERO, |r| self.point(r));
            let vb = ea.get(2).and_then(|v| v.r()).map_or(Vec3::ZERO, |r| self.point(r));
            let geom = ea.get(3).and_then(|v| v.r()).unwrap_or(0);
            let same = ea.get(4).map_or(true, |v| v.flag());
            let mut e = self.sample_edge(geom, va, vb, same, 8, warnings);
            if !forward {
                e.reverse();
            }
            if !pts.is_empty() {
                e.remove(0);
            }
            pts.extend(e);
        }
        pts
    }
}

/// A face's surface: B-splines whole; planes, cylinders, cones, spheres and tori as NURBS patches bounded by the face's
/// loops (crate::analytic), swept surfaces likewise; offsets fitted; a rectangular trimmed surface is its basis (the face's
/// loops bound it).
fn analytic(m: &Model, sid: usize, loops3: &[(bool, Vec<Vec3>)], depth: usize, warnings: &mut Vec<String>) -> Option<NurbsSurface> {
    use crate::analytic::bounded;
    if let Some(surf) = more::analytic_kind(m, sid) {
        // the outer loop first
        let mut loops: Vec<Vec<Vec3>> = loops3.iter().filter(|l| l.0).map(|l| l.1.clone()).collect();
        loops.extend(loops3.iter().filter(|l| !l.0).map(|l| l.1.clone()));
        return bounded(&surf, &loops).map_err(|e| warnings.push(format!("surface #{sid}: {e}"))).ok();
    }
    if depth > 4 {
        warnings.push(format!("surface #{sid}: nested too deep"));
        return None;
    }
    if m.is_bspline_surface(sid) {
        return m.bspline_surface(sid).map_err(|e| warnings.push(format!("surface #{sid}: {e}"))).ok();
    }
    let (kind, a) = m.simple(sid)?;
    match kind {
        "OFFSET_SURFACE" => {
            // the basis (bounded by the same loops; also an offset itself) moved along its normal, fitted to 0.01 mm
            let b = a.get(1)?.r()?;
            let d = a.get(2)?.num();
            let basis = analytic(m, b, loops3, depth + 1, warnings)?;
            if !d.is_finite() {
                warnings.push(format!("surface #{sid}: bad offset distance"));
                return None;
            }
            let tol = 0.01 / m.units.mm;
            match crate::ops::surface_offset_tol(&basis, d, tol) {
                Ok((s, dev)) => {
                    if dev > tol {
                        warnings.push(format!("offset surface #{sid}: fitted within {:.3} mm (more than 0.01)", dev * m.units.mm));
                    }
                    Some(s)
                }
                Err(e) => {
                    warnings.push(format!("surface #{sid}: {e}"));
                    None
                }
            }
        }
        "SURFACE_OF_REVOLUTION" | "SURFACE_OF_LINEAR_EXTRUSION" => swept(m, kind, a, loops3).map_err(|e| warnings.push(format!("surface #{sid}: {e}"))).ok(),
        "RECTANGULAR_TRIMMED_SURFACE" | "CURVE_BOUNDED_SURFACE" => analytic(m, a.get(1)?.r()?, loops3, depth + 1, warnings),
        other => {
            warnings.push(format!("surface type {other} (#{sid}) not supported yet"));
            None
        }
    }
}

/// A swept surface (SURFACE_OF_REVOLUTION, SURFACE_OF_LINEAR_EXTRUSION) bounded by the face's loops: revolution exact
/// over the loops' angles, extrusion over their heights; unbounded or closed profiles (lines, circles, ellipses) cut
/// to the loops too.
fn swept(m: &Model, kind: &str, a: &[Val], loops3: &[(bool, Vec<Vec3>)]) -> Result<NurbsSurface, Error> {
    use crate::analytic::{angle_range, frame, widen};
    let all: Vec<Vec3> = loops3.iter().flat_map(|l| l.1.iter().copied()).filter(|p| p.x.is_finite() && p.y.is_finite() && p.z.is_finite()).collect();
    if all.len() < 2 {
        return Err(Error::Invalid("swept face without edges".into()));
    }
    let cid = at(a, 1).r().ok_or_else(|| Error::Invalid("swept surface without a curve".into()))?;
    if kind == "SURFACE_OF_REVOLUTION" {
        let ax = at(a, 2).r().and_then(|r| m.simple(r)).ok_or_else(|| Error::Invalid("no axis".into()))?.1;
        let o = m.point(at(ax, 1).r().unwrap_or(0));
        let zd = m.direction(at(ax, 2).r().unwrap_or(0));
        let z = zd.normalized(1e-300).ok_or_else(|| Error::Invalid("no axis direction".into()))?;
        // the profile's half-plane: x through its reference point
        let cand = profile_ref(m, cid, 0).ok_or_else(|| Error::Invalid("profile curve not supported".into()))?;
        let radial = |p: Vec3| (p - o) - z * (p - o).dot(z);
        let rad = cand.into_iter().map(radial).max_by(|a, b| a.norm2().total_cmp(&b.norm2())).unwrap_or(Vec3::ZERO);
        let (x, y, z) = frame(z, if rad.norm2() > 1e-18 { Some(rad) } else { None }).ok_or_else(|| Error::Invalid("no frame".into()))?;
        // loop points turned into the profile's half-plane
        let flat: Vec<Vec3> = all
            .iter()
            .map(|p| {
                let d = *p - o;
                let h = d.dot(z);
                o + z * h + x * (d - z * h).norm2().sqrt()
            })
            .collect();
        let prof = profile_curve(m, cid, &flat, None, 0)?;
        let angles: Vec<f64> = all.iter().map(|p| ((*p - o).dot(y)).atan2((*p - o).dot(x))).collect();
        let (t0, t1) = widen(angle_range(&angles));
        crate::analytic::revolution(&prof, o, x, y, z, t0, t1)
    } else {
        let vr = at(a, 2).r().and_then(|r| m.simple(r)).ok_or_else(|| Error::Invalid("no extrusion vector".into()))?.1;
        let d = m.direction(at(vr, 1).r().unwrap_or(0)).normalized(1e-300).ok_or_else(|| Error::Invalid("no extrusion direction".into()))?;
        let prof = profile_curve(m, cid, &all, Some(d), 0)?;
        // heights: loop points against the profile's spread along d (its hull)
        let hp: Vec<f64> = all.iter().map(|p| p.dot(d)).collect();
        let hc: Vec<f64> = prof.points.iter().map(|p| p.dot(d)).collect();
        let mx = |v: &[f64]| v.iter().cloned().fold(f64::MIN, f64::max);
        let mn = |v: &[f64]| v.iter().cloned().fold(f64::MAX, f64::min);
        let (lo, hi) = (mn(&hp) - mx(&hc), mx(&hp) - mn(&hc));
        let pad = (hi - lo).max(1e-6) * 0.02;
        crate::analytic::extrusion(&prof, d, lo - pad, hi + pad)
    }
}

/// Points of a profile curve (to place a revolution's half-plane through the one farthest from the axis).
fn profile_ref(m: &Model, id: usize, depth: usize) -> Option<Vec<Vec3>> {
    if depth > MAX_REF_DEPTH {
        return None;
    }
    let id = m.curve3d(id);
    if m.is_bspline_curve(id) {
        return m.bspline_curve(id).ok().map(|c| c.points);
    }
    let (kind, a) = m.simple(id)?;
    match kind {
        "LINE" => {
            let p0 = m.point(at(a, 1).r()?);
            let v = m.simple(at(a, 2).r()?)?.1;
            Some(vec![p0, p0 + m.direction(at(v, 1).r()?)])
        }
        "CIRCLE" | "ELLIPSE" => {
            let (o, x, y, _) = m.frame(at(a, 1).r()?);
            let r = at(a, 2).num();
            Some(vec![o + x * r, o - x * r, o + y * r, o - y * r])
        }
        "TRIMMED_CURVE" => profile_ref(m, at(a, 1).r()?, depth + 1),
        "PARABOLA" | "HYPERBOLA" => m.curve_between(id, -1.0, 1.0, 0).ok().map(|c| c.points),
        _ => m.whole_curve(id, depth + 1).ok().map(|c| c.points),
    }
}

/// A profile curve as NURBS. Lines, circles and ellipses are cut to the given points (seen along `along`, the
/// extrusion direction, when given), with a 2 % margin; B-splines are kept whole.
fn profile_curve(m: &Model, id: usize, pts: &[Vec3], along: Option<Vec3>, depth: usize) -> Result<NurbsCurve, Error> {
    use crate::analytic::{angle_range, rational_arc, widen};
    if depth > MAX_REF_DEPTH {
        return Err(Error::Invalid("profile curve nested too deep".into()));
    }
    let id = m.curve3d(id);
    if m.is_bspline_curve(id) {
        return m.bspline_curve(id);
    }
    let flat = |v: Vec3| along.map_or(v, |d| v - d * v.dot(d));
    let (kind, a) = m.simple(id).ok_or_else(|| Error::Invalid(format!("profile curve #{id} not supported")))?;
    match kind {
        "LINE" => {
            let p0 = m.point(at(a, 1).r().unwrap_or(0));
            let v = at(a, 2).r().and_then(|r| m.simple(r)).map(|x| x.1).unwrap_or(&[]);
            let dir = m.direction(at(v, 1).r().unwrap_or(0));
            let df = flat(dir);
            let dd = df.norm2();
            if !(dd > 1e-24) {
                return Err(Error::Invalid("profile line along the extrusion".into()));
            }
            let ts: Vec<f64> = pts.iter().map(|p| flat(*p - p0).dot(df) / dd).collect();
            let (lo, hi) = (ts.iter().cloned().fold(f64::MAX, f64::min), ts.iter().cloned().fold(f64::MIN, f64::max));
            let pad = (hi - lo).max(1e-9) * 0.02;
            NurbsCurve::new(1, vec![0.0, 0.0, 1.0, 1.0], vec![p0 + dir * (lo - pad), p0 + dir * (hi + pad)], None)
        }
        "CIRCLE" | "ELLIPSE" => {
            let (o, x, y, _) = m.frame(at(a, 1).r().unwrap_or(0));
            let r1 = at(a, 2).num();
            let r2 = if kind == "ELLIPSE" { at(a, 3).num() } else { r1 };
            if !(r1.is_finite() && r2.is_finite() && r1 > 1e-12 && r2 > 1e-12) {
                return Err(Error::Invalid("profile circle with a bad radius".into()));
            }
            // angles of the points seen along `along`: least squares in the flattened axes
            let (fx, fy) = (flat(x) * r1, flat(y) * r2);
            let (a11, a12, a22) = (fx.dot(fx), fx.dot(fy), fy.dot(fy));
            let det = a11 * a22 - a12 * a12;
            if !(det.abs() > 1e-18 * (a11 * a22).max(1e-300)) {
                return Err(Error::Invalid("profile circle seen edge-on along the extrusion".into()));
            }
            let angles: Vec<f64> = pts
                .iter()
                .map(|p| {
                    let q = flat(*p - o);
                    let (b1, b2) = (q.dot(fx), q.dot(fy));
                    let (c, s) = ((a22 * b1 - a12 * b2) / det, (a11 * b2 - a12 * b1) / det);
                    s.atan2(c)
                })
                .collect();
            let (t0, t1) = widen(angle_range(&angles));
            let (kn, cs, w) = rational_arc(t0, t1);
            let cvs: Vec<Vec3> = cs.iter().map(|&(c, s)| o + x * (r1 * c) + y * (r2 * s)).collect();
            NurbsCurve::new(2, kn, cvs, Some(w))
        }
        "TRIMMED_CURVE" => profile_curve(m, at(a, 1).r().unwrap_or(0), pts, along, depth + 1),
        "PARABOLA" | "HYPERBOLA" if along.is_none() => {
            // over the points' own parameters, with a margin
            let ts: Vec<f64> = pts.iter().filter_map(|&p| m.param_at(id, p, 0)).collect();
            let (lo, hi) = (ts.iter().cloned().fold(f64::MAX, f64::min), ts.iter().cloned().fold(f64::MIN, f64::max));
            let pad = (hi - lo).max(1e-9) * 0.02;
            m.curve_between(id, lo - pad, hi + pad, 0)
        }
        _ => m.whole_curve(id, depth + 1),
    }
}

/// A colour and its name in the file (empty when it has none).
type Colour = ([f64; 3], String);

/// What an entity is made of: solids of shells, surface models of shells, shells of faces, geometric sets of curves,
/// points and surfaces.
fn parts_of(m: &Model, id: usize) -> Vec<usize> {
    let Some((kind, a)) = m.simple(id) else { return Vec::new() };
    let list = |v: &Val| -> Vec<usize> { v.list().iter().filter_map(|x| x.r()).collect() };
    match kind {
        "CLOSED_SHELL" | "OPEN_SHELL" | "CONNECTED_FACE_SET" | "SHELL_BASED_SURFACE_MODEL" | "FACE_BASED_SURFACE_MODEL" | "GEOMETRIC_SET"
        | "GEOMETRIC_CURVE_SET" => list(at(a, 1)),
        "MANIFOLD_SOLID_BREP" | "FACETED_BREP" => at(a, 1).r().into_iter().collect(),
        "BREP_WITH_VOIDS" => at(a, 1).r().into_iter().chain(list(at(a, 2))).collect(),
        "ORIENTED_CLOSED_SHELL" | "ORIENTED_OPEN_SHELL" => at(a, 2).r().into_iter().collect(),
        _ => Vec::new(),
    }
}

/// Colours from STYLED_ITEM / OVER_RIDING_STYLED_ITEM (COLOUR_RGB or a pre-defined colour) by the item they are given
/// to: faces, shells, solids (surface styles) and curves (curve styles).
fn styled_colours(m: &Model, ids: &[usize]) -> HashMap<usize, Colour> {
    fn find(m: &Model, v: &Val, curves: bool, depth: usize, seen: &mut usize) -> Option<Colour> {
        *seen += 1;
        if depth > MAX_REF_DEPTH || *seen > 4096 {
            return None;
        }
        match v {
            Val::Ref(r) => {
                for (name, args) in m.get(*r)?.iter() {
                    let label = if let Some(Val::Str(s)) = args.first() { s.trim() } else { "" };
                    match name.as_str() {
                        "COLOUR_RGB" => {
                            let c = [at(args, 1).num(), at(args, 2).num(), at(args, 3).num()];
                            return c.iter().all(|x| x.is_finite()).then(|| (c.map(|x| x.clamp(0.0, 1.0)), label.to_string()));
                        }
                        "DRAUGHTING_PRE_DEFINED_COLOUR" | "PRE_DEFINED_COLOUR" => {
                            return match label.to_lowercase().as_str() {
                                "red" => Some([1.0, 0.0, 0.0]),
                                "green" => Some([0.0, 1.0, 0.0]),
                                "blue" => Some([0.0, 0.0, 1.0]),
                                "yellow" => Some([1.0, 1.0, 0.0]),
                                "magenta" => Some([1.0, 0.0, 1.0]),
                                "cyan" => Some([0.0, 1.0, 1.0]),
                                "black" => Some([0.0, 0.0, 0.0]),
                                "white" => Some([1.0, 1.0, 1.0]),
                                _ => None,
                            }
                            .map(|c| (c, label.to_string()));
                        }
                        "CURVE_STYLE" if !curves => return None,
                        "POINT_STYLE" | "TEXT_STYLE" => return None,
                        _ => {}
                    }
                    for a in args.iter() {
                        if let Some(c) = find(m, a, curves, depth + 1, seen) {
                            return Some(c);
                        }
                    }
                }
                None
            }
            Val::List(l) | Val::Typed(_, l) => l.iter().find_map(|x| find(m, x, curves, depth + 1, seen)),
            _ => None,
        }
    }
    let mut item_col: HashMap<usize, Colour> = HashMap::new();
    for &id in ids {
        let Some(rec) = m.get(id) else { continue };
        for (name, a) in rec.iter() {
            if name == "STYLED_ITEM" || name == "OVER_RIDING_STYLED_ITEM" {
                let (Some(styles), Some(item)) = (a.get(1), a.get(2).and_then(|v| v.r())) else { continue };
                let curves = m.is_free_curve(item) || m.kind(item).starts_with("GEOMETRIC_");
                let mut seen = 0;
                if let Some(c) = find(m, styles, curves, 0, &mut seen) {
                    if name == "OVER_RIDING_STYLED_ITEM" || !item_col.contains_key(&item) {
                        item_col.insert(item, c);
                    }
                }
            }
        }
    }
    item_col
}

/// A rigid placement: p -> o + x p.x + y p.y + z p.z.
#[derive(Clone, Copy, Debug)]
struct Place {
    o: Vec3,
    x: Vec3,
    y: Vec3,
    z: Vec3,
}

impl Place {
    const IDENT: Place = Place { o: Vec3::ZERO, x: Vec3 { x: 1.0, y: 0.0, z: 0.0 }, y: Vec3 { x: 0.0, y: 1.0, z: 0.0 }, z: Vec3 { x: 0.0, y: 0.0, z: 1.0 } };
    fn apply(&self, p: Vec3) -> Vec3 {
        self.o + self.x * p.x + self.y * p.y + self.z * p.z
    }
    fn dir(&self, d: Vec3) -> Vec3 {
        self.x * d.x + self.y * d.y + self.z * d.z
    }
    /// The inverse of an orthonormal placement.
    fn inverse(&self) -> Place {
        let t = |v: Vec3| Vec3::new(self.x.dot(v), self.y.dot(v), self.z.dot(v));
        let (x, y, z) = (Vec3::new(self.x.x, self.y.x, self.z.x), Vec3::new(self.x.y, self.y.y, self.z.y), Vec3::new(self.x.z, self.y.z, self.z.z));
        let o = t(self.o) * -1.0;
        Place { o, x, y, z }
    }
    /// self after other: p -> self(other(p)).
    fn after(&self, other: &Place) -> Place {
        Place { o: self.apply(other.o), x: self.dir(other.x), y: self.dir(other.y), z: self.dir(other.z) }
    }
    fn is_ident(&self) -> bool {
        let i = Place::IDENT;
        self.o.norm2() < 1e-18 && self.x.distance(i.x) < 1e-12 && self.y.distance(i.y) < 1e-12 && self.z.distance(i.z) < 1e-12
    }
}

/// What the file's items become.
#[derive(Clone)]
enum Geo {
    Face(ImportedFace),
    Curve(ImportedCurve),
    Point(ImportedPoint),
}

impl Geo {
    fn points_mut(&mut self) -> &mut [Vec3] {
        match self {
            Geo::Face(f) => &mut f.surface.points,
            Geo::Curve(c) => &mut c.curve.points,
            Geo::Point(p) => std::slice::from_mut(&mut p.point),
        }
    }
    fn meta_mut(&mut self) -> &mut crate::iges_read::EntityMeta {
        match self {
            Geo::Face(f) => &mut f.meta,
            Geo::Curve(c) => &mut c.meta,
            Geo::Point(p) => &mut p.meta,
        }
    }
}

/// The assembly's groups and the B-rep shells of the placed faces.
type Placed = (Vec<Geo>, Vec<(String, Vec<usize>)>, Vec<Option<usize>>, Vec<(String, Vec<usize>)>);

/// Assembly placements: the faces, curves and points of each part representation placed into the root's coordinates, one copy per
/// instance. Representations joined by a SHAPE_REPRESENTATION_RELATIONSHIP without a transformation share their
/// coordinates; one with REPRESENTATION_RELATIONSHIP_WITH_TRANSFORMATION (ITEM_DEFINED_TRANSFORMATION) places rep_1
/// (the component) in rep_2: the component's placement item onto the assembly's (which item is in which
/// representation is looked up; CATIA writes the assembly's first). A MAPPED_ITEM places its representation map's
/// representation (origin onto target) in the representation that lists it. Every face gets a number of its own
/// (meta.de); each instance becomes a group (nested as the assembly), named by its NEXT_ASSEMBLY_USAGE_OCCURRENCE (id,
/// else name) or its representation, as the IGES reader names subfigure instances; closed shells list their faces'
/// numbers.
#[allow(clippy::too_many_arguments)]
fn place_instances(m: &Model, ids: &[usize], items: Vec<(Geo, usize)>, owner: &HashMap<usize, usize>, contexts: &HashMap<usize, more::Units>, composites: &HashMap<usize, String>, file_groups: &HashMap<usize, Vec<(usize, String)>>, warnings: &mut Vec<String>) -> Placed {
    // representations and their items
    let mut rep_items: HashMap<usize, Vec<usize>> = HashMap::new();
    let mut rep_mm: HashMap<usize, f64> = HashMap::new(); // mm per unit of a representation
    for &id in ids {
        let Some(rec) = m.get(id) else { continue };
        for (name, a) in rec.iter() {
            if name.ends_with("SHAPE_REPRESENTATION") || name == "REPRESENTATION" {
                let items: Vec<usize> = a.get(1).map(|v| v.list()).unwrap_or(&[]).iter().filter_map(|v| v.r()).collect();
                rep_items.entry(id).or_default().extend(items);
                if let Some(u) = a.get(2).and_then(|v| v.r()).and_then(|c| contexts.get(&c)) {
                    rep_mm.insert(id, u.mm);
                }
            }
        }
    }
    // a part given in other units than what it is placed in
    let scale = |child: usize, parent: Option<usize>| -> Place {
        let mm = |r: Option<usize>| r.and_then(|r| rep_mm.get(&r).copied()).unwrap_or(m.units.mm);
        let s = mm(Some(child)) / mm(parent);
        let i = Place::IDENT;
        if (s - 1.0).abs() < 1e-12 { i } else { Place { o: i.o, x: i.x * s, y: i.y * s, z: i.z * s } }
    };
    let str_arg = |id: usize, part: &str, k: usize| -> Option<String> {
        let a = m.part(id, part)?;
        match a.get(k) {
            Some(Val::Str(t)) if !t.trim().is_empty() => Some(t.trim().to_string()),
            _ => None,
        }
    };
    // clusters of representations sharing coordinates (union-find)
    let mut parent: HashMap<usize, usize> = rep_items.keys().map(|&r| (r, r)).collect();
    fn root(p: &mut HashMap<usize, usize>, mut r: usize) -> usize {
        let mut path = Vec::new();
        while let Some(&q) = p.get(&r) {
            if q == r {
                break;
            }
            path.push(r);
            r = q;
        }
        for x in path {
            p.insert(x, r);
        }
        r
    }
    let frame = |id: usize| -> Option<Place> {
        let (kind, _) = m.simple(id)?;
        if kind != "AXIS2_PLACEMENT_3D" {
            return None;
        }
        let (o, x, y, z) = m.frame(id);
        Some(Place { o, x, y, z })
    };
    // the instance names of relationships: CONTEXT_DEPENDENT_SHAPE_REPRESENTATION -> PRODUCT_DEFINITION_SHAPE -> NAUO
    let mut rel_name: HashMap<usize, String> = HashMap::new();
    for &id in ids {
        if let Some(("CONTEXT_DEPENDENT_SHAPE_REPRESENTATION", a)) = m.simple(id) {
            let (Some(rr), Some(pds)) = (at(a, 0).r(), at(a, 1).r()) else { continue };
            let Some(("PRODUCT_DEFINITION_SHAPE", pa)) = m.simple(pds) else { continue };
            let Some(nauo) = at(pa, 2).r() else { continue };
            if let Some(n) = str_arg(nauo, "NEXT_ASSEMBLY_USAGE_OCCURRENCE", 0).or_else(|| str_arg(nauo, "NEXT_ASSEMBLY_USAGE_OCCURRENCE", 1)) {
                rel_name.insert(rr, n);
            }
        }
    }
    let rep_name = |r: usize| -> Option<String> {
        m.get(r)?.iter().find_map(|(n, a)| {
            if n.ends_with("SHAPE_REPRESENTATION") || n == "REPRESENTATION" {
                match a.first() {
                    Some(Val::Str(t)) if !t.trim().is_empty() => Some(t.trim().to_string()),
                    _ => None,
                }
            } else {
                None
            }
        })
    };
    // (child rep, parent rep, placement of child coordinates in the parent's, instance name)
    let mut links: Vec<(usize, usize, Place, String)> = Vec::new();
    for &id in ids {
        let Some(rec) = m.get(id) else { continue };
        let rr = rec.iter().find(|(n, _)| n == "REPRESENTATION_RELATIONSHIP" || n == "SHAPE_REPRESENTATION_RELATIONSHIP").map(|x| &x.1);
        let rrwt = rec.iter().find(|(n, _)| n == "REPRESENTATION_RELATIONSHIP_WITH_TRANSFORMATION").map(|x| &x.1);
        if let Some(a) = rr {
            let (Some(r1), Some(r2)) = (at(a, 2).r(), at(a, 3).r()) else { continue };
            if !rep_items.contains_key(&r1) || !rep_items.contains_key(&r2) {
                continue;
            }
            match rrwt.and_then(|t| at(t, 0).r()).and_then(|t| m.simple(t)) {
                Some(("ITEM_DEFINED_TRANSFORMATION", t)) => {
                    let (Some(i1), Some(i2)) = (at(t, 2).r(), at(t, 3).r()) else { continue };
                    let (Some(f1), Some(f2)) = (frame(i1), frame(i2)) else { continue };
                    // the component's item is the one listed in rep_1; else CATIA's order (item 2)
                    let child_has_1 = rep_items[&r1].contains(&i1) && !rep_items[&r1].contains(&i2);
                    let (fc, fp) = if child_has_1 { (f1, f2) } else { (f2, f1) };
                    let name = rel_name.get(&id).cloned().or_else(|| rep_name(r1)).unwrap_or_else(|| format!("part{r1}"));
                    links.push((r1, r2, fp.after(&scale(r1, Some(r2))).after(&fc.inverse()), name));
                }
                Some(_) => warnings.push(format!("assembly placement #{id}: transformation not supported")),
                None => {
                    let (a1, a2) = (root(&mut parent, r1), root(&mut parent, r2));
                    if a1 != a2 {
                        parent.insert(a1, a2);
                    }
                }
            }
        }
    }
    // mapped items
    let mut reps: Vec<usize> = rep_items.keys().copied().collect();
    reps.sort();
    for &rep in &reps {
        for &it in &rep_items[&rep] {
            if let Some(("MAPPED_ITEM", a)) = m.simple(it) {
                let Some(("REPRESENTATION_MAP", rm)) = at(a, 1).r().and_then(|r| m.simple(r)) else { continue };
                let (Some(org), Some(mrep), Some(tgt)) = (at(rm, 0).r(), at(rm, 1).r(), at(a, 2).r()) else { continue };
                // (the target: a placement, or an operator that may scale or mirror)
                let (Some(fo), Some(ft)) = (frame(org), frame(tgt).or_else(|| more::operator_3d(m, tgt))) else {
                    warnings.push(format!("mapped item #{it}: placement not supported"));
                    continue;
                };
                if rep_items.contains_key(&mrep) {
                    let name = str_arg(it, "MAPPED_ITEM", 0).or_else(|| rep_name(mrep)).unwrap_or_else(|| format!("part{mrep}"));
                    links.push((mrep, rep, ft.after(&scale(mrep, Some(rep))).after(&fo.inverse()), name));
                }
            }
        }
    }
    // links between clusters
    let mut up: HashMap<usize, Vec<(usize, usize)>> = HashMap::new();
    for (k, (c, p, _, _)) in links.iter().enumerate() {
        let (c, p) = (root(&mut parent, *c), root(&mut parent, *p));
        if c != p {
            up.entry(c).or_default().push((p, k));
        }
    }
    // each cluster's placements into the root(s): every path up (its links, from the part up), composed
    type Paths = Vec<(Place, Vec<usize>)>;
    fn paths(c: usize, up: &HashMap<usize, Vec<(usize, usize)>>, links: &[(usize, usize, Place, String)], memo: &mut HashMap<usize, Paths>, depth: usize) -> Paths {
        if let Some(v) = memo.get(&c) {
            return v.clone();
        }
        let out = match up.get(&c) {
            None => vec![(Place::IDENT, Vec::new())],
            Some(_) if depth > 32 => vec![(Place::IDENT, Vec::new())],
            Some(ps) => {
                let mut v = Vec::new();
                for &(p, k) in ps {
                    for (q, chain) in paths(p, up, links, memo, depth + 1) {
                        if v.len() < 10_000 {
                            let mut ch = vec![k];
                            ch.extend(chain);
                            v.push((q.after(&links[k].2), ch));
                        }
                    }
                }
                v
            }
        };
        memo.insert(c, out.clone());
        out
    }
    let mut memo: HashMap<usize, Paths> = HashMap::new();
    // faces -> shells -> solids / surface models -> representations (`owner`)
    let mut item_rep: HashMap<usize, usize> = HashMap::new();
    for &rep in &reps {
        for &it in &rep_items[&rep] {
            item_rep.entry(it).or_insert(rep);
        }
    }
    let rep_of = |mut f: usize| -> Option<usize> {
        for _ in 0..8 {
            if let Some(&r) = item_rep.get(&f) {
                return Some(r);
            }
            f = *owner.get(&f)?;
        }
        None
    };
    let shell_name = |sh: usize| -> String {
        let own = m.simple(sh).and_then(|(_, a)| match a.first() {
            Some(Val::Str(t)) if !t.trim().is_empty() => Some(t.trim().to_string()),
            _ => None,
        });
        own.or_else(|| owner.get(&sh).and_then(|&o| m.simple(o)).and_then(|(_, a)| match a.first() {
            Some(Val::Str(t)) if !t.trim().is_empty() => Some(t.trim().to_string()),
            _ => None,
        }))
        .unwrap_or_else(|| format!("shell{sh}"))
    };
    let mut out = Vec::with_capacity(items.len());
    let mut groups: Vec<(String, Vec<usize>)> = Vec::new();
    let mut gparents: Vec<Option<usize>> = Vec::new();
    let mut group_of: HashMap<Vec<usize>, usize> = HashMap::new();
    let mut name_count: HashMap<String, usize> = HashMap::new();
    let mut taken: std::collections::HashSet<String> = Default::default();
    let mut shell_of: HashMap<(usize, Vec<usize>), usize> = HashMap::new();
    let mut shells: Vec<(String, Vec<usize>)> = Vec::new();
    let mut budget = 50_000_000usize;
    let mut de = 1usize;
    for (mut f, fid) in items {
        let rep = rep_of(fid);
        let places = match rep {
            Some(r) if !links.is_empty() => {
                let c = root(&mut parent, r);
                paths(c, &up, &links, &mut memo, 0)
            }
            _ => vec![(Place::IDENT, Vec::new())],
        };
        // groups of the file inside the assembly's: its GROUPs, and a composite curve's parts (a group of their own), keyed by
        // a mark and their numbers
        let mut inner: Vec<(usize, &str)> = Vec::new();
        if !file_groups.is_empty() {
            let mut x = Some(fid);
            for _ in 0..8 {
                let Some(i) = x else { break };
                if let Some(g) = file_groups.get(&i) {
                    inner.extend(g.iter().map(|(id, n)| (*id, n.as_str())));
                    break;
                }
                x = owner.get(&i).copied();
            }
        }
        inner.extend(composites.get(&fid).map(|n| (fid, n.as_str())));
        // closed shells, and open ones of several faces, as Alias 2027.1 (one face in an open shell is a surface)
        let shell = owner.get(&fid).copied().filter(|&s| match m.simple(s) {
            Some(("CLOSED_SHELL", _)) => true,
            Some(("OPEN_SHELL", a)) => a.get(1).is_some_and(|l| l.list().len() > 1),
            _ => false,
        });
        for (t, chain) in places {
            if budget == 0 {
                break;
            }
            budget = budget.saturating_sub(f.points_mut().len());
            // a representation in other units than the file's main ones: the topmost's scale comes last
            let top = chain.last().map(|&k| links[k].1).or(rep);
            let t = match top.map(|r| scale(r, None)) {
                Some(s) if !s.is_ident() => s.after(&t),
                _ => t,
            };
            let mut g = f.clone();
            if !t.is_ident() {
                g.points_mut().iter_mut().for_each(|p| *p = t.apply(*p));
            }
            g.meta_mut().de = de;
            // the groups from the root down to this instance
            let top_down: Vec<usize> = chain.iter().rev().copied().collect();
            let mut up_group = None;
            for d in 1..=top_down.len() + inner.len() {
                let key = if d <= top_down.len() {
                    top_down[..d].to_vec()
                } else {
                    let mut k = top_down.clone();
                    k.push(usize::MAX);
                    k.extend(inner[..d - top_down.len()].iter().map(|g| g.0));
                    k
                };
                let gi = match group_of.get(&key) {
                    Some(&gi) => gi,
                    None => {
                        let raw = if d <= top_down.len() { links[top_down[d - 1]].3.as_str() } else { inner[d - 1 - top_down.len()].1 };
                        // as the file has it (Alias keeps umlauts, # and the like too), numbered when it is taken
                        let base = raw.trim().to_string();
                        let mut name = base.clone();
                        while !taken.insert(name.clone()) {
                            let n = name_count.entry(base.clone()).or_insert(1);
                            *n += 1;
                            name = format!("{base}#{n}");
                        }
                        groups.push((name, Vec::new()));
                        gparents.push(up_group);
                        group_of.insert(key, groups.len() - 1);
                        groups.len() - 1
                    }
                };
                up_group = Some(gi);
            }
            if let Some(gi) = up_group {
                groups[gi].1.push(de);
            }
            if let Some(sh) = shell {
                let si = *shell_of.entry((sh, chain.clone())).or_insert_with(|| {
                    shells.push((shell_name(sh), Vec::new()));
                    shells.len() - 1
                });
                shells[si].1.push(de);
            }
            out.push(g);
            de += 2;
        }
    }
    if budget == 0 {
        warnings.push("assembly: too many copies, the rest left out".into());
    }
    (out, groups, gparents, shells)
}

fn polygon_area(l: &[(f64, f64)]) -> f64 {
    let mut a = 0.0;
    for k in 0..l.len() {
        let (p, q) = (l[k], l[(k + 1) % l.len()]);
        a += p.0 * q.1 - q.0 * p.1;
    }
    a / 2.0
}

/// One ADVANCED_FACE (or FACE_SURFACE): its loops in model space, its surface (B-spline, analytic, swept or offset), the loops projected
/// onto it (None for faces that cannot be read; the reason in `warnings`). The 3D curves of its edges go to
/// `used_curves`. Run on several threads by read_step: it only reads the model.
fn step_face(m: &Model, id: usize, warnings: &mut Vec<String>, used_curves: &mut Vec<usize>) -> Option<ImportedFace> {
    let Some(("ADVANCED_FACE" | "FACE_SURFACE", a)) = m.simple(id) else { return None };
    let label = match a.first() {
        Some(Val::Str(s)) if !s.is_empty() => s.clone(),
        _ => format!("face{id}"),
    };
    let Some(sid) = a.get(2).and_then(|v| v.r()) else { return None };
    // loops in model space
    let mut loops3: Vec<(bool, Vec<Vec3>)> = Vec::new();
    for b in a.get(1).map(|v| v.list()).unwrap_or(&[]) {
        let Some(b) = b.r() else { continue };
        let Some((bk, ba)) = m.simple(b) else { continue };
        let Some(lp) = ba.get(1).and_then(|v| v.r()) else { continue };
        if let Some(("EDGE_LOOP", la)) = m.simple(lp) {
            for oe in la.get(1).map(|v| v.list()).unwrap_or(&[]) {
                if let Some(oe) = oe.r() {
                    if let Some(("ORIENTED_EDGE", oa)) = m.simple(oe) {
                        if let Some(ec) = oa.get(3).and_then(|v| v.r()) {
                            if let Some(("EDGE_CURVE", ea)) = m.simple(ec) {
                                if let Some(g) = ea.get(3).and_then(|v| v.r()) {
                                    used_curves.push(m.curve3d(g));
                                }
                            }
                        }
                    }
                }
            }
        }
        let seen = warnings.len();
        let mut pts = m.loop_points(lp, warnings);
        for w in &mut warnings[seen..] {
            *w = format!("surface '{label}', {w}");
        }
        // in the surface's own sense: the bound's orientation and the face's sense
        if !ba.get(2).map_or(true, |v| v.flag()) ^ !a.get(3).map_or(true, |v| v.flag()) {
            pts.reverse();
        }
        if pts.len() >= 3 {
            loops3.push((bk == "FACE_OUTER_BOUND", pts));
        }
    }
    face_on(m, label, sid, loops3, warnings)
}

/// Is the loop nothing but the seam of a closed surface, up and down again (a ball has no other edge): the whole surface.
fn only_seam(s: &NurbsSurface, proj: &crate::iges_read::Projector, l: &[Vec3]) -> bool {
    let (u0, v0) = (s.domain_u().0, s.domain_v().0);
    let size = s.points.iter().fold(0.0f64, |m, p| m.max(p.distance(s.points[0])));
    (0..2).filter(|&dir| crate::analytic::closed_in(s, dir)).any(|dir| {
        let mut at = None;
        l.iter().all(|&p| {
            let q = proj.project(p, at);
            at = Some(q);
            p.distance(if dir == 0 { s.point(u0, q.1) } else { s.point(q.0, v0) }) <= 1e-6 * size
        })
    })
}

/// Does the loop run along the surface's whole border.
fn is_border(s: &NurbsSurface, l: &[(f64, f64)]) -> bool {
    let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
    let (eu, ev) = (1e-6 * (u1 - u0), 1e-6 * (v1 - v0));
    let on = |x: f64, a: f64, b: f64, e: f64| (x - a).abs() <= e || (x - b).abs() <= e;
    l.iter().all(|p| on(p.0, u0, u1, eu) || on(p.1, v0, v1, ev)) && polygon_area(l).abs() >= (1.0 - 1e-5) * (u1 - u0) * (v1 - v0)
}

/// A face on surface `sid` bounded by loops in model space (the outer one marked, if the file says which).
fn face_on(m: &Model, label: String, sid: usize, loops3: Vec<(bool, Vec<Vec3>)>, warnings: &mut Vec<String>) -> Option<ImportedFace> {
    let surface = analytic(m, sid, &loops3, 0, warnings)?;
    let mut loops: Vec<(bool, Vec<(f64, f64)>)> = Vec::new();
    let proj = crate::iges_read::Projector::new(&surface);
    let seams: Vec<bool> = loops3.iter().map(|l| m.is_bspline_surface(sid) && only_seam(&surface, &proj, &l.1)).collect();
    let whole = loops3.len() == 1 && seams[0];
    for ((outer, l), seam) in loops3.into_iter().zip(seams) {
        if seam && !whole {
            // (a ball with holes: its own border, the holes in it)
            loops.push((outer, crate::iges_read::natural_loop(&surface)));
            continue;
        }
        let mut uv = Vec::with_capacity(l.len());
        let mut g = None;
        for p in &l {
            let q = proj.project(*p, g);
            g = Some(q);
            uv.push(q);
        }
        if uv.len() > 1 && uv[0] == *uv.last().unwrap() {
            uv.pop();
        }
        loops.push((outer, uv));
    }
    if loops.is_empty() || whole {
        return Some(ImportedFace { label, loops: vec![crate::iges_read::natural_loop(&surface)], surface, natural: true, color: None, meta: Default::default() });
    }
    // outer loop first (flagged, else largest)
    let k = loops.iter().position(|l| l.0).unwrap_or_else(|| {
        (0..loops.len()).max_by(|&a, &b| polygon_area(&loops[a].1).abs().partial_cmp(&polygon_area(&loops[b].1).abs()).unwrap_or(std::cmp::Ordering::Equal)).unwrap()
    });
    let outer = loops.remove(k).1;
    let mut ordered = vec![outer];
    ordered.extend(loops.into_iter().map(|l| l.1));
    // closed surfaces (B-spline tubes as well): loops unwrapped across the seam, full-turn loops paired into bands
    let ordered = crate::analytic::seam_loops(&surface, ordered);
    // bounded by the surface's own border: not trimmed (as Alias 2027.1)
    let natural = ordered.len() == 1 && m.is_bspline_surface(sid) && is_border(&surface, &ordered[0]);
    let loops = if natural { vec![crate::iges_read::natural_loop(&surface)] } else { ordered };
    Some(ImportedFace { label, surface, loops, natural, color: None, meta: Default::default() })
}

/// Read a STEP file: its faces (with their loops), free curves, points and surfaces, placed as its assembly says, with
/// colours, layers and units.
pub fn read_step(text: &str) -> Result<IgesModel, Error> {
    read_data(parse(text)?)
}

/// The same for a text that is not needed any more: its memory is free before the faces are made.
pub fn read_step_owned(text: String) -> Result<IgesModel, Error> {
    let data = parse(&text)?;
    drop(text);
    read_data(data)
}

fn read_data(Data { rec, points }: Data) -> Result<IgesModel, Error> {
    if rec.is_empty() && points.0.is_empty() {
        return Err(Error::Invalid("no STEP data section".into()));
    }
    let mut m = Model { rec, points, units: more::Units::DEFAULT, chord: 0.01 };
    let mut warnings = Vec::new();
    let mut ids: Vec<usize> = m.rec.keys().copied().collect();
    ids.sort();
    // units: the first context's are the file's (other contexts' parts are scaled when they are placed)
    let contexts = m.contexts(&ids);
    if let Some(u) = contexts.iter().min_by_key(|c| c.0).map(|c| *c.1) {
        m.units = u;
        m.chord = 0.01 / u.mm;
    } else if let Some(f) = ids.iter().find(|&&id| m.part(id, "LENGTH_UNIT").is_some()).and_then(|&id| m.unit_factor(id, 0)) {
        // no context names a unit: the file's first length unit
        m.units.mm = f * 1000.0;
        m.chord = 0.01 / m.units.mm;
    }
    let m = m;
    let unit_mm = m.units.mm;
    let colours = styled_colours(&m, &ids);
    let (level_names, layer_of) = m.layers(&ids);
    let mut owner: HashMap<usize, usize> = HashMap::new();
    for &id in &ids {
        for s in parts_of(&m, id) {
            owner.entry(s).or_insert(id);
        }
    }
    // what an item has itself, else its shell, solid or set
    let up = |id: usize| {
        let mut at = Some(id);
        (0..8).map_while(|_| {
            let x = at?;
            at = owner.get(&x).copied();
            Some(x)
        }).collect::<Vec<usize>>()
    };
    let meta_of = |id: usize| {
        let chain = up(id);
        let mut e = crate::iges_read::EntityMeta::default();
        if let Some((c, n)) = chain.iter().find_map(|x| colours.get(x)) {
            e.color = Some(*c);
            e.color_name = n.clone();
        }
        e.level = chain.iter().filter_map(|x| layer_of.get(x)).map(|l| l.0).find(|&l| l != 0).unwrap_or(0);
        e.hidden = chain.iter().filter_map(|x| layer_of.get(x)).any(|l| l.1);
        e
    };
    let mut items: Vec<(Geo, usize)> = Vec::new();
    let mut used_curves = std::collections::HashSet::new();
    // the faces are independent: read on all cores, put back in the file's order
    let face_list: Vec<usize> = ids.iter().copied().filter(|&id| matches!(m.simple(id), Some(("ADVANCED_FACE" | "FACE_SURFACE", _)))).collect();
    let read = crate::par::map(&face_list, 64, |&id| {
        let (mut w, mut u) = (Vec::new(), Vec::new());
        let f = step_face(&m, id, &mut w, &mut u);
        (f, w, u)
    });
    for (&id, (f, w, u)) in face_list.iter().zip(read) {
        warnings.extend(w);
        used_curves.extend(u);
        if let Some(mut f) = f {
            f.meta = meta_of(id);
            f.color = f.meta.color;
            items.push((Geo::Face(f), id));
        }
    }
    // what stands by itself: the curves, points and surfaces of geometric sets and of the shape representations
    let mut free: Vec<usize> = Vec::new();
    let mut seen = std::collections::HashSet::new();
    for &id in &ids {
        let Some(rec) = m.get(id) else { continue };
        for (name, a) in rec.iter() {
            if name.ends_with("SHAPE_REPRESENTATION") {
                free.extend(a.get(1).map(|v| v.list()).unwrap_or(&[]).iter().filter_map(|v| v.r()).filter(|&r| m.kind(r) != "CARTESIAN_POINT"));
            }
        }
        if m.kind(id).starts_with("GEOMETRIC_") {
            free.extend(parts_of(&m, id));
        }
    }
    let mut composites: HashMap<usize, String> = HashMap::new(); // composite curves of several parts: their names
    let label_of = |id: usize, what: &str| match m.simple(id).and_then(|r| r.1.first()).or_else(|| m.part(id, "REPRESENTATION_ITEM")?.first()) {
        Some(Val::Str(t)) if !t.trim().is_empty() => t.trim().to_string(),
        _ => format!("{what}{id}"),
    };
    for id in free {
        if !seen.insert(id) {
            continue;
        }
        if m.is_free_curve(id) {
            match m.curve_parts(id, 0) {
                Ok(mut parts) => {
                    // a composite curve is one curve, its corners kept (Alias 2027.1); in a group of its parts when they do not meet
                    let near = 0.01 / m.units.mm.max(1e-300);
                    if parts.len() > 1 && parts.windows(2).all(|w| w[0].point(w[0].domain().1).distance(w[1].point(w[1].domain().0)) <= near) {
                        if let Ok(c) = m.whole_curve(id, 0) {
                            parts = vec![c];
                        }
                    }
                    let label = label_of(id, "curve");
                    if parts.len() > 1 {
                        composites.insert(id, label.clone());
                    }
                    for curve in parts {
                        items.push((Geo::Curve(ImportedCurve { label: label.clone(), curve, meta: meta_of(id) }), id));
                    }
                }
                Err(e) => warnings.push(format!("curve {e}")),
            }
        } else if m.kind(id) == "CARTESIAN_POINT" {
            items.push((Geo::Point(ImportedPoint { label: label_of(id, "point"), point: m.point(id), meta: meta_of(id) }), id));
        } else if let Some(r) = m.free_surface(id) {
            match r {
                Ok(surface) => {
                    let meta = meta_of(id);
                    let f = ImportedFace { label: label_of(id, "surface"), loops: vec![crate::iges_read::natural_loop(&surface)], surface, natural: true, color: meta.color, meta };
                    items.push((Geo::Face(f), id));
                }
                Err(e) => warnings.push(format!("surface {e}")),
            }
        } else if let Some(("CURVE_BOUNDED_SURFACE", a)) = m.simple(id) {
            // (name, basis surface, boundary curves, whether the surface's own border is the outer boundary)
            let mut loops3 = Vec::new();
            for b in at(a, 2).list().iter().filter_map(|v| v.r()) {
                let outer = m.kind(b) == "OUTER_BOUNDARY_CURVE";
                match m.whole_curve(b, 0) {
                    Ok(c) => {
                        let (t0, t1) = c.domain();
                        let k = &c.knots[c.degree + 1..c.points.len()];
                        loops3.push((outer, more::along(&|t| c.point(t), t0, t1, (24 * c.span_count()).min(4096), m.chord, k)));
                    }
                    Err(e) => warnings.push(format!("surface #{id}: {e}")),
                }
            }
            let f = at(a, 1).r().and_then(|s| face_on(&m, label_of(id, "surface"), s, loops3, &mut warnings));
            if let Some(mut f) = f {
                if at(a, 3).flag() && !f.natural {
                    f.loops.insert(0, crate::iges_read::natural_loop(&f.surface)); // the curves are holes in it
                }
                f.meta = meta_of(id);
                f.color = f.meta.color;
                items.push((Geo::Face(f), id));
            }
        }
    }
    // a file without any of these: its B-spline curves that no edge and no parameter-space curve uses
    if items.is_empty() {
        let mut pcurve_geoms = std::collections::HashSet::new();
        for &id in &ids {
            if let Some(("DEFINITIONAL_REPRESENTATION", d)) = m.simple(id) {
                pcurve_geoms.extend(at(d, 1).list().iter().filter_map(|v| v.r()));
            }
        }
        for &id in &ids {
            if m.is_bspline_curve(id) && !used_curves.contains(&id) && !pcurve_geoms.contains(&id) {
                if let Ok(curve) = m.bspline_curve(id) {
                    items.push((Geo::Curve(ImportedCurve { label: format!("curve{id}"), curve, meta: meta_of(id) }), id));
                }
            }
        }
    }
    let tess = ids.iter().filter(|&&id| m.kind(id).contains("TRIANGULATED_") || m.kind(id) == "TESSELLATED_CURVE_SET").count();
    if tess > 0 {
        warnings.push(format!("tessellated geometry: {tess} not read"));
    }
    let (placed, groups, group_parents, shells) = place_instances(&m, &ids, items, &owner, &contexts, &composites, &more::groups(&m, &ids), &mut warnings);
    let (mut faces, mut curves, mut points) = (Vec::new(), Vec::new(), Vec::new());
    for g in placed {
        match g {
            Geo::Face(f) => faces.push(f),
            Geo::Curve(c) => curves.push(c),
            Geo::Point(p) => points.push(p),
        }
    }
    let mut m = IgesModel { faces, curves, points, unit_mm, warnings, groups, group_parents, level_names, shells };
    crate::iges_read::sanitize(&mut m);
    Ok(m)
}

#[cfg(test)]
mod tests {
    use super::{parse_by, read_step};

    fn digest(text: &str, stretch: usize) -> String {
        let d = parse_by(text, stretch).unwrap();
        let mut r: Vec<_> = d.rec.iter().collect();
        r.sort_by_key(|x| x.0);
        format!("{r:?} {:?}", d.points.0)
    }

    /// Read in stretches on several threads a file gives the same records as in one go.
    #[test]
    fn stretches_change_nothing() {
        let dir = concat!(env!("CARGO_MANIFEST_DIR"), "/tests");
        let mut files = 0;
        for f in std::fs::read_dir(dir).unwrap().flatten().filter(|f| f.path().extension().is_some_and(|e| e == "stp")) {
            let text = std::fs::read_to_string(f.path()).unwrap();
            let whole = digest(&text, usize::MAX);
            for n in [1, 13, 200, 3000] {
                assert!(digest(&text, n) == whole, "{:?} in stretches of {n}", f.path());
            }
            files += 1;
        }
        assert!(files >= 5);
        // strings with semicolons, quotes and comment signs; a point with a name, of two numbers, given twice; the end sign
        let t = "ISO-10303-21;/* a 'comment; */DATA;#1=CARTESIAN_POINT('',(1.,2.5E1,-3.));#2=CARTESIAN_POINT('a;''#9=b',(1.,2.,3.));\n\
                 #3 = CARTESIAN_POINT ( '' , ( 4. , 5. ) ) ;#4=X('/* ; ',#1);#1=CARTESIAN_POINT('',(7.,8.,9.));#5=CARTESIAN_POINT($,(1.,2.,3.));\n\
                 ENDSEC;END-ISO-10303-21;#6=CARTESIAN_POINT('',(1.,1.,1.));";
        let whole = parse_by(t, usize::MAX).unwrap();
        assert_eq!(whole.points.0, vec![(1, [7.0, 8.0, 9.0]), (3, [4.0, 5.0, 0.0])]);
        let mut ids: Vec<usize> = whole.rec.keys().copied().collect();
        ids.sort();
        assert_eq!(ids, vec![2, 4, 5]);
        for n in 1..80 {
            assert_eq!(digest(t, n), digest(t, usize::MAX));
        }
        // a quote never closed
        let open = "DATA;#1=X('a);#2=CARTESIAN_POINT('',(1.,2.,3.));#3=CARTESIAN_POINT('',(1.,2.,3.));";
        for n in 1..40 {
            assert_eq!(digest(open, n), digest(open, usize::MAX));
        }
        let _ = read_step(open);
    }
}
