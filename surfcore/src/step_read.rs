// SPDX-License-Identifier: Apache-2.0
//! STEP (ISO 10303-21, AP203/AP214/AP242) import prototype: B-spline curves and surfaces
//! (also the rational complex-entity form), planes, cylinders and cones, and B-rep faces
//! (ADVANCED_FACE with edge loops). Analytic surfaces are turned into exact NURBS bounded
//! to the face; edge loops are sampled in model space and projected into the surface's
//! (u, v) space, so the result has the same shape as the IGES reader's.

use std::collections::HashMap;

use crate::curve::NurbsCurve;
use crate::iges_read::{IgesModel, ImportedCurve, ImportedFace};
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
                Val::Str(String::from_utf8_lossy(&t).into_owned())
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

fn parse(text: &str) -> Result<HashMap<usize, Record>, Error> {
    // strip comments
    let mut clean = String::with_capacity(text.len());
    let mut rest = text;
    while let Some(k) = rest.find("/*") {
        clean.push_str(&rest[..k]);
        rest = match rest[k..].find("*/") {
            Some(e) => &rest[k + e + 2..],
            None => "",
        };
    }
    clean.push_str(rest);
    let data = match clean.find("DATA;") {
        Some(k) => &clean[k + 5..],
        None => &clean[..],
    };
    let mut map = HashMap::new();
    let b = data.as_bytes();
    let mut p = Parser { s: b, i: 0, depth: 0, too_deep: false };
    loop {
        // find next '#'
        while p.i < b.len() && b[p.i] != b'#' {
            if b[p.i..].starts_with(b"ENDSEC") {
                return Ok(map);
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
        let id: usize = data[st..p.i].parse().unwrap_or(0);
        if p.peek() != b'=' {
            continue;
        }
        p.i += 1;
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
            return Err(Error::Invalid("STEP data nested too deeply".into()));
        }
        map.insert(id, rec);
    }
    Ok(map)
}

struct Model {
    rec: HashMap<usize, Record>,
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

    fn bspline_curve(&self, id: usize) -> Result<NurbsCurve, Error> {
        let r = self.get(id).ok_or_else(|| Error::Invalid(format!("#{id} missing")))?;
        let (deg, pts, mults, ks, w) = if r.len() == 1 {
            let a = &r[0].1;
            (Self::degree(at(a, 1))?, at(a, 2).list().to_vec(), at(a, 6).list().to_vec(), at(a, 7).list().to_vec(), None)
        } else {
            let b = self.part(id, "B_SPLINE_CURVE").ok_or_else(|| Error::Invalid("bad complex curve".into()))?;
            let k = self.part(id, "B_SPLINE_CURVE_WITH_KNOTS").ok_or_else(|| Error::Invalid("curve without knots".into()))?;
            let w = self.part(id, "RATIONAL_B_SPLINE_CURVE").map(|a| at(a, 0).list().iter().map(|v| v.num()).collect::<Vec<f64>>());
            (Self::degree(at(b, 0))?, at(b, 1).list().to_vec(), at(k, 0).list().to_vec(), at(k, 1).list().to_vec(), w)
        };
        let pts: Vec<Vec3> = pts.iter().filter_map(|v| v.r()).map(|r| self.point(r)).collect();
        NurbsCurve::new(deg, Self::knots(&mults, &ks)?, pts, w)
    }

    fn bspline_surface(&self, id: usize) -> Result<NurbsSurface, Error> {
        let r = self.get(id).ok_or_else(|| Error::Invalid(format!("#{id} missing")))?;
        let (du, dv, rows, k, w) = if r.len() == 1 {
            let a = &r[0].1;
            if a.len() < 12 {
                return Err(Error::Invalid("short B-spline surface record".into()));
            }
            (Self::degree(at(a, 1))?, Self::degree(at(a, 2))?, at(a, 3).list().to_vec(), a[8..12].to_vec(), None)
        } else {
            let b = self.part(id, "B_SPLINE_SURFACE").ok_or_else(|| Error::Invalid("bad complex surface".into()))?;
            let k = self.part(id, "B_SPLINE_SURFACE_WITH_KNOTS").ok_or_else(|| Error::Invalid("surface without knots".into()))?;
            let w = self.part(id, "RATIONAL_B_SPLINE_SURFACE").map(|a| at(a, 0).list().iter().flat_map(|row| row.list().iter().map(|v| v.num()).collect::<Vec<_>>()).collect::<Vec<f64>>());
            if k.len() < 4 {
                return Err(Error::Invalid("short B-spline surface knots".into()));
            }
            (Self::degree(at(b, 0))?, Self::degree(at(b, 1))?, at(b, 2).list().to_vec(), k[0..4].to_vec(), w)
        };
        let nu = rows.len();
        let nv = rows.first().map_or(0, |r| r.list().len());
        let pts: Vec<Vec3> = rows.iter().flat_map(|row| row.list().iter().filter_map(|v| v.r()).map(|r| self.point(r)).collect::<Vec<_>>()).collect();
        let ku = Self::knots(k[0].list(), k[2].list())?;
        let kv = Self::knots(k[1].list(), k[3].list())?;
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
        let g = self.curve3d(geom);
        let kind = self.simple(g).map(|r| r.0.to_string()).unwrap_or_default();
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
                (0..=n).map(|k| { let t = t0 + (t1 - t0) * k as f64 / n as f64; o + x * (r1 * t.cos()) + y * (r2 * t.sin()) }).collect()
            }
            _ => {
                let c = if kind.starts_with("B_SPLINE") || self.part(g, "B_SPLINE_CURVE").is_some() {
                    match self.bspline_curve(g) {
                        Ok(c) => c,
                        Err(e) => {
                            warnings.push(format!("edge #{g}: {e}"));
                            return vec![pa, pb];
                        }
                    }
                } else {
                    warnings.push(format!("edge curve {kind} (#{g}) taken as a straight line"));
                    return vec![pa, pb];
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
                let mut ub = if closed { ua } else { param(pb) };
                let period = d1 - d0;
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
                (0..=n).map(|k| c.point(wrap(if k == n { ub } else { ua + (ub - ua) * k as f64 / n as f64 }))).collect()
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
            let mut e = self.sample_edge(geom, va, vb, same, 24, warnings);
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

/// Plane, cylinder, cone, sphere and torus faces as NURBS patches bounded by their loops (crate::analytic).
fn analytic(m: &Model, sid: usize, loops3: &[(bool, Vec<Vec3>)], warnings: &mut Vec<String>) -> Option<NurbsSurface> {
    use crate::analytic::{bounded, Analytic};
    let (kind, a) = m.simple(sid)?;
    let (o, x, y, z) = if kind.starts_with("SURFACE_OF_") || kind == "OFFSET_SURFACE" { (Vec3::ZERO, Vec3::ZERO, Vec3::ZERO, Vec3::ZERO) } else { m.frame(a.get(1)?.r()?) };
    // semi-angles may be in degrees in files with degree plane-angle units
    let rad = |v: f64| if v.abs() > std::f64::consts::FRAC_PI_2 { v.to_radians() } else { v };
    let surf = match kind {
        "PLANE" => Analytic::Plane { o, x, y, z },
        "CYLINDRICAL_SURFACE" => Analytic::Cone { o, x, y, z, r: a.get(2)?.num(), semi: 0.0 },
        "CONICAL_SURFACE" => Analytic::Cone { o, x, y, z, r: a.get(2)?.num(), semi: rad(a.get(3).map_or(0.0, |v| v.num())) },
        "SPHERICAL_SURFACE" => Analytic::Sphere { o, x, y, z, r: a.get(2)?.num() },
        "TOROIDAL_SURFACE" => Analytic::Torus { o, x, y, z, major: a.get(2)?.num(), minor: a.get(3)?.num() },
        "OFFSET_SURFACE" => {
            // the basis (B-spline or analytic, bounded by the same loops) offset along its normal, fitted to 0.01 mm
            let b = a.get(1)?.r()?;
            let d = a.get(2)?.num();
            let is_bs = m.get(b).map_or(false, |r| r.iter().any(|(n, _)| n.starts_with("B_SPLINE_SURFACE")));
            let basis = if is_bs {
                match m.bspline_surface(b) {
                    Ok(s) => s,
                    Err(e) => {
                        warnings.push(format!("surface #{sid}: {e}"));
                        return None;
                    }
                }
            } else if matches!(m.simple(b), Some(("OFFSET_SURFACE", _))) {
                warnings.push(format!("surface #{sid}: offset of an offset surface not supported"));
                return None;
            } else {
                analytic(m, b, loops3, warnings)?
            };
            if !d.is_finite() {
                warnings.push(format!("surface #{sid}: bad offset distance"));
                return None;
            }
            return match crate::ops::surface_offset_tol(&basis, d, 0.01) {
                Ok((s, dev)) => {
                    if dev > 0.01 {
                        warnings.push(format!("offset surface #{sid}: fitted within {dev:.3} (more than 0.01)"));
                    }
                    Some(s)
                }
                Err(e) => {
                    warnings.push(format!("surface #{sid}: {e}"));
                    None
                }
            };
        }
        "SURFACE_OF_REVOLUTION" | "SURFACE_OF_LINEAR_EXTRUSION" => {
            return match swept(m, kind, a, loops3) {
                Ok(s) => Some(s),
                Err(e) => {
                    warnings.push(format!("surface #{sid}: {e}"));
                    None
                }
            };
        }
        other => {
            warnings.push(format!("surface type {other} (#{sid}) not supported yet"));
            return None;
        }
    };
    // the outer loop first
    let mut loops: Vec<Vec<Vec3>> = loops3.iter().filter(|l| l.0).map(|l| l.1.clone()).collect();
    loops.extend(loops3.iter().filter(|l| !l.0).map(|l| l.1.clone()));
    match bounded(&surf, &loops) {
        Ok(s) => Some(s),
        Err(e) => {
            warnings.push(format!("surface #{sid}: {e}"));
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
    if m.part(id, "B_SPLINE_CURVE").is_some() || m.simple(id).map_or(false, |r| r.0.starts_with("B_SPLINE_CURVE")) {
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
        _ => None,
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
    if m.part(id, "B_SPLINE_CURVE").is_some() || m.simple(id).map_or(false, |r| r.0.starts_with("B_SPLINE_CURVE")) {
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
        other => Err(Error::Invalid(format!("profile curve {other} not supported"))),
    }
}

/// Face colours from STYLED_ITEM / OVER_RIDING_STYLED_ITEM (surface styles: COLOUR_RGB or a pre-defined colour),
/// given to faces directly or through their shell or solid (a face's own colour wins).
fn styled_colours(m: &Model, ids: &[usize]) -> HashMap<usize, [f64; 3]> {
    fn find(m: &Model, v: &Val, depth: usize, seen: &mut usize) -> Option<[f64; 3]> {
        *seen += 1;
        if depth > MAX_REF_DEPTH || *seen > 4096 {
            return None;
        }
        match v {
            Val::Ref(r) => {
                for (name, args) in m.get(*r)?.iter() {
                    match name.as_str() {
                        "COLOUR_RGB" => {
                            let c = [at(args, 1).num(), at(args, 2).num(), at(args, 3).num()];
                            return c.iter().all(|x| x.is_finite()).then(|| c.map(|x| x.clamp(0.0, 1.0)));
                        }
                        "DRAUGHTING_PRE_DEFINED_COLOUR" => {
                            let n = if let Some(Val::Str(s)) = args.first() { s.to_lowercase() } else { String::new() };
                            return match n.as_str() {
                                "red" => Some([1.0, 0.0, 0.0]),
                                "green" => Some([0.0, 1.0, 0.0]),
                                "blue" => Some([0.0, 0.0, 1.0]),
                                "yellow" => Some([1.0, 1.0, 0.0]),
                                "magenta" => Some([1.0, 0.0, 1.0]),
                                "cyan" => Some([0.0, 1.0, 1.0]),
                                "black" => Some([0.0, 0.0, 0.0]),
                                "white" => Some([1.0, 1.0, 1.0]),
                                _ => None,
                            };
                        }
                        "CURVE_STYLE" | "POINT_STYLE" | "TEXT_STYLE" => return None,
                        _ => {}
                    }
                    for a in args.iter() {
                        if let Some(c) = find(m, a, depth + 1, seen) {
                            return Some(c);
                        }
                    }
                }
                None
            }
            Val::List(l) | Val::Typed(_, l) => l.iter().find_map(|x| find(m, x, depth + 1, seen)),
            _ => None,
        }
    }
    let mut item_col: HashMap<usize, [f64; 3]> = HashMap::new();
    for &id in ids {
        let Some(rec) = m.get(id) else { continue };
        for (name, a) in rec.iter() {
            if name == "STYLED_ITEM" || name == "OVER_RIDING_STYLED_ITEM" {
                let (Some(styles), Some(item)) = (a.get(1), a.get(2).and_then(|v| v.r())) else { continue };
                let mut seen = 0;
                if let Some(c) = find(m, styles, 0, &mut seen) {
                    if name == "OVER_RIDING_STYLED_ITEM" || !item_col.contains_key(&item) {
                        item_col.insert(item, c);
                    }
                }
            }
        }
    }
    if item_col.is_empty() {
        return item_col;
    }
    // solids -> shells -> faces
    let mut out: HashMap<usize, [f64; 3]> = HashMap::new();
    let mut shell_col: HashMap<usize, [f64; 3]> = HashMap::new();
    for &id in ids {
        let Some((kind, a)) = m.simple(id) else { continue };
        let shells: Vec<usize> = match kind {
            "MANIFOLD_SOLID_BREP" => a.get(1).and_then(|v| v.r()).into_iter().collect(),
            "BREP_WITH_VOIDS" => a.get(1).and_then(|v| v.r()).into_iter().chain(a.get(2).map(|v| v.list()).unwrap_or(&[]).iter().filter_map(|v| v.r())).collect(),
            "SHELL_BASED_SURFACE_MODEL" => a.get(1).map(|v| v.list()).unwrap_or(&[]).iter().filter_map(|v| v.r()).collect(),
            _ => continue,
        };
        if let Some(&c) = item_col.get(&id) {
            for s in shells {
                shell_col.entry(s).or_insert(c);
            }
        }
    }
    for &id in ids {
        let Some((kind, a)) = m.simple(id) else { continue };
        if kind == "CLOSED_SHELL" || kind == "OPEN_SHELL" {
            let c = item_col.get(&id).or_else(|| shell_col.get(&id)).copied();
            if let Some(c) = c {
                for f in a.get(1).map(|v| v.list()).unwrap_or(&[]).iter().filter_map(|v| v.r()) {
                    out.insert(f, c);
                }
            }
        }
    }
    for (&item, &c) in &item_col {
        if matches!(m.simple(item), Some(("ADVANCED_FACE", _))) {
            out.insert(item, c);
        }
    }
    out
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

/// The assembly's groups and the B-rep shells of the placed faces.
type Placed = (Vec<ImportedFace>, Vec<(String, Vec<usize>)>, Vec<Option<usize>>, Vec<(String, Vec<usize>)>);

/// Assembly placements: the faces of each part representation placed into the root's coordinates, one copy per
/// instance. Representations joined by a SHAPE_REPRESENTATION_RELATIONSHIP without a transformation share their
/// coordinates; one with REPRESENTATION_RELATIONSHIP_WITH_TRANSFORMATION (ITEM_DEFINED_TRANSFORMATION) places rep_1
/// (the component) in rep_2: the component's placement item onto the assembly's (which item is in which
/// representation is looked up; CATIA writes the assembly's first). A MAPPED_ITEM places its representation map's
/// representation (origin onto target) in the representation that lists it. Every face gets a number of its own
/// (meta.de); each instance becomes a group (nested as the assembly), named by its NEXT_ASSEMBLY_USAGE_OCCURRENCE (id,
/// else name) or its representation, as the IGES reader names subfigure instances; closed shells list their faces'
/// numbers.
fn place_instances(m: &Model, ids: &[usize], faces: Vec<ImportedFace>, face_ids: &[usize], warnings: &mut Vec<String>) -> Placed {
    // representations and their items
    let mut rep_items: HashMap<usize, Vec<usize>> = HashMap::new();
    for &id in ids {
        let Some(rec) = m.get(id) else { continue };
        for (name, a) in rec.iter() {
            if name.ends_with("SHAPE_REPRESENTATION") || name == "REPRESENTATION" {
                let items: Vec<usize> = a.get(1).map(|v| v.list()).unwrap_or(&[]).iter().filter_map(|v| v.r()).collect();
                rep_items.entry(id).or_default().extend(items);
            }
        }
    }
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
                    links.push((r1, r2, fp.after(&fc.inverse()), name));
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
                let (Some(fo), Some(ft)) = (frame(org), frame(tgt)) else { continue };
                if rep_items.contains_key(&mrep) {
                    let name = str_arg(it, "MAPPED_ITEM", 0).or_else(|| rep_name(mrep)).unwrap_or_else(|| format!("part{mrep}"));
                    links.push((mrep, rep, ft.after(&fo.inverse()), name));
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
    // faces -> shells -> solids / surface models -> representations
    let mut owner: HashMap<usize, usize> = HashMap::new();
    for &id in ids {
        let Some((kind, a)) = m.simple(id) else { continue };
        let subs: Vec<usize> = match kind {
            "CLOSED_SHELL" | "OPEN_SHELL" | "SHELL_BASED_SURFACE_MODEL" => a.get(1).map(|v| v.list()).unwrap_or(&[]).iter().filter_map(|v| v.r()).collect(),
            "MANIFOLD_SOLID_BREP" => a.get(1).and_then(|v| v.r()).into_iter().collect(),
            "BREP_WITH_VOIDS" => a.get(1).and_then(|v| v.r()).into_iter().chain(a.get(2).map(|v| v.list()).unwrap_or(&[]).iter().filter_map(|v| v.r())).collect(),
            _ => continue,
        };
        for s in subs {
            owner.entry(s).or_insert(id);
        }
    }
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
    let mut out = Vec::with_capacity(faces.len());
    let mut groups: Vec<(String, Vec<usize>)> = Vec::new();
    let mut gparents: Vec<Option<usize>> = Vec::new();
    let mut group_of: HashMap<Vec<usize>, usize> = HashMap::new();
    let mut name_count: HashMap<String, usize> = HashMap::new();
    let mut shell_of: HashMap<(usize, Vec<usize>), usize> = HashMap::new();
    let mut shells: Vec<(String, Vec<usize>)> = Vec::new();
    let mut budget = 50_000_000usize;
    let mut de = 1usize;
    for (f, &fid) in faces.into_iter().zip(face_ids) {
        let places = match rep_of(fid) {
            Some(r) if !links.is_empty() => {
                let c = root(&mut parent, r);
                paths(c, &up, &links, &mut memo, 0)
            }
            _ => vec![(Place::IDENT, Vec::new())],
        };
        // closed shells (solids) only: CATIA writes every surface body as an open shell of a surface model
        let shell = owner.get(&fid).copied().filter(|&s| matches!(m.simple(s), Some(("CLOSED_SHELL", _))));
        for (t, chain) in places {
            if budget == 0 {
                break;
            }
            budget = budget.saturating_sub(f.surface.points.len());
            let mut g = f.clone();
            if !t.is_ident() {
                g.surface.points.iter_mut().for_each(|p| *p = t.apply(*p));
            }
            g.meta.de = de;
            g.meta.color = g.color;
            // the groups from the root down to this instance
            let top_down: Vec<usize> = chain.iter().rev().copied().collect();
            let mut up_group = None;
            for d in 1..=top_down.len() {
                let key = top_down[..d].to_vec();
                let gi = match group_of.get(&key) {
                    Some(&gi) => gi,
                    None => {
                        let raw = &links[top_down[d - 1]].3;
                        let base: String = raw.chars().map(|c| if c.is_ascii_alphanumeric() || c == '_' { c } else { '_' }).collect();
                        let n = name_count.entry(base.clone()).or_insert(0);
                        *n += 1;
                        let name = if *n == 1 { base } else { format!("{base}#{n}") };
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

/// Read a STEP file's faces and free curves.
/// One ADVANCED_FACE: its loops in model space, its surface (B-spline, analytic, swept or offset), the loops projected
/// onto it (None for faces that cannot be read; the reason in `warnings`). The 3D curves of its edges go to
/// `used_curves`. Run on several threads by read_step: it only reads the model.
fn step_face(m: &Model, id: usize, colours: &HashMap<usize, [f64; 3]>, warnings: &mut Vec<String>, used_curves: &mut Vec<usize>) -> Option<ImportedFace> {
    let Some(("ADVANCED_FACE", a)) = m.simple(id) else { return None };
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
        let mut pts = m.loop_points(lp, warnings);
        // in the surface's own sense: the bound's orientation and the face's sense
        if !ba.get(2).map_or(true, |v| v.flag()) ^ !a.get(3).map_or(true, |v| v.flag()) {
            pts.reverse();
        }
        if pts.len() >= 3 {
            loops3.push((bk == "FACE_OUTER_BOUND", pts));
        }
    }
    let is_bspline = m.get(sid).map_or(false, |r| r.iter().any(|(n, _)| n.starts_with("B_SPLINE_SURFACE")));
    let surface = if is_bspline {
        match m.bspline_surface(sid) {
            Ok(s) => s,
            Err(e) => {
                warnings.push(format!("face #{id}: {e}"));
                return None;
            }
        }
    } else {
        match analytic(m, sid, &loops3, warnings) {
            Some(s) => s,
            None => return None,
        }
    };
    let mut loops: Vec<(bool, Vec<(f64, f64)>)> = Vec::new();
    let proj = crate::iges_read::Projector::new(&surface);
    for (outer, l) in loops3 {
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
    if loops.is_empty() {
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
    let color = colours.get(&id).copied();
    Some(ImportedFace { label, surface, loops: ordered, natural: false, color, meta: Default::default() })
}

pub fn read_step(text: &str) -> Result<IgesModel, Error> {
    let rec = parse(text)?;
    if rec.is_empty() {
        return Err(Error::Invalid("no STEP data section".into()));
    }
    let m = Model { rec };
    let mut warnings = Vec::new();
    // units
    let mut unit_mm = 1.0;
    for r in m.rec.values() {
        for (name, a) in r {
            if name == "SI_UNIT" && a.len() >= 2 {
                if let Val::Enum(u) = &a[1] {
                    if u == "METRE" {
                        unit_mm = match &a[0] {
                            Val::Enum(p) if p == "MILLI" => 1.0,
                            Val::Enum(p) if p == "CENTI" => 10.0,
                            Val::Enum(p) if p == "MICRO" => 1e-3,
                            Val::Enum(p) if p == "DECI" => 100.0,
                            Val::Enum(p) if p == "KILO" => 1e6,
                            _ => 1000.0,
                        };
                    }
                }
            }
            if name == "CONVERSION_BASED_UNIT" {
                if let Some(Val::Str(s)) = a.first() {
                    let s = s.to_uppercase();
                    if s.contains("INCH") {
                        unit_mm = 25.4;
                    } else if s.contains("FOOT") || s.contains("FEET") {
                        unit_mm = 304.8;
                    }
                }
            }
        }
    }
    let mut ids: Vec<usize> = m.rec.keys().copied().collect();
    ids.sort();
    let colours = styled_colours(&m, &ids);
    let mut faces = Vec::new();
    let mut face_ids: Vec<usize> = Vec::new();
    let mut used_curves = std::collections::HashSet::new();
    // the faces are independent: read on all cores, in chunks handed out in turn, put back in the file's order
    let face_list: Vec<usize> = ids.iter().copied().filter(|&id| matches!(m.simple(id), Some(("ADVANCED_FACE", _)))).collect();
    const CHUNK: usize = 64;
    let n_chunks = face_list.len().div_ceil(CHUNK);
    let threads = std::thread::available_parallelism().map_or(1, |n| n.get()).clamp(1, 16).min(n_chunks.max(1));
    let next = std::sync::atomic::AtomicUsize::new(0);
    type Part = (usize, Vec<(usize, Option<ImportedFace>, Vec<String>, Vec<usize>)>);
    let mut parts: Vec<Part> = std::thread::scope(|sc| {
        let work = || {
            let mut got: Vec<Part> = Vec::new();
            loop {
                let k = next.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
                if k >= n_chunks {
                    break;
                }
                let ch = &face_list[k * CHUNK..((k + 1) * CHUNK).min(face_list.len())];
                got.push((k, ch.iter().map(|&id| {
                    let (mut w, mut u) = (Vec::new(), Vec::new());
                    let f = step_face(&m, id, &colours, &mut w, &mut u);
                    (id, f, w, u)
                }).collect()));
            }
            got
        };
        let hs: Vec<_> = (0..threads).map(|_| sc.spawn(work)).collect();
        hs.into_iter().flat_map(|h| h.join().unwrap_or_default()).collect()
    });
    parts.sort_by_key(|p| p.0);
    for (id, f, w, u) in parts.into_iter().flat_map(|p| p.1) {
        warnings.extend(w);
        used_curves.extend(u);
        if let Some(f) = f {
            face_ids.push(id);
            faces.push(f);
        }
    }
    // free curves: B-splines not used by any edge, and not part of surfaces' pcurves
    let mut curves = Vec::new();
    let mut pcurve_geoms = std::collections::HashSet::new();
    for &id in &ids {
        if let Some(("PCURVE", a)) = m.simple(id) {
            if let Some(dr) = a.get(2).and_then(|v| v.r()) {
                if let Some(("DEFINITIONAL_REPRESENTATION", d)) = m.simple(dr) {
                    for it in d.get(1).map(|v| v.list()).unwrap_or(&[]) {
                        if let Some(r) = it.r() {
                            pcurve_geoms.insert(r);
                        }
                    }
                }
            }
        }
    }
    if faces.is_empty() {
        for &id in &ids {
            if used_curves.contains(&id) || pcurve_geoms.contains(&id) {
                continue;
            }
            let r = m.get(id).unwrap();
            let is_curve = r.iter().any(|(n, _)| n == "B_SPLINE_CURVE_WITH_KNOTS");
            if is_curve {
                if let Ok(c) = m.bspline_curve(id) {
                    curves.push(ImportedCurve { label: format!("curve{id}"), curve: c, meta: Default::default() });
                }
            }
        }
    }
    let (faces, groups, group_parents, shells) = place_instances(&m, &ids, faces, &face_ids, &mut warnings);
    let mut m = IgesModel { faces, curves, unit_mm, warnings, groups, group_parents, level_names: Vec::new(), shells };
    crate::iges_read::sanitize(&mut m);
    Ok(m)
}
