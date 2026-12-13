// SPDX-License-Identifier: Apache-2.0
//! STEP (ISO 10303-21, AP203/AP214/AP242) import prototype: B-spline curves and surfaces
//! (also the rational complex-entity form), planes, cylinders and cones, and B-rep faces
//! (ADVANCED_FACE with edge loops). Analytic surfaces are turned into exact NURBS bounded
//! to the face; edge loops are sampled in model space and projected into the surface's
//! (u, v) space, so the result has the same shape as the IGES reader's.

use std::collections::HashMap;

use crate::curve::NurbsCurve;
use crate::iges_read::{project_uv, IgesModel, ImportedCurve, ImportedFace};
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
                let (mut ua, mut ub) = if closed { (d0, d1) } else { (c.closest_param(pa), c.closest_param(pb)) };
                if closed && !same_sense {
                    std::mem::swap(&mut ua, &mut ub);
                }
                (0..=n).map(|k| c.point(ua + (ub - ua) * k as f64 / n as f64)).collect()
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

fn rational_arc(theta0: f64, theta1: f64) -> (Vec<f64>, Vec<(f64, f64)>, Vec<f64>) {
    // unit-circle rational quadratic arc in (cos, sin) with knots; pieces <= 90 degrees
    let sweep = theta1 - theta0;
    let pieces = ((sweep.abs() / std::f64::consts::FRAC_PI_2).ceil() as usize).max(1);
    let d = sweep / pieces as f64;
    let wm = (d / 2.0).cos();
    let mut pts = Vec::new();
    let mut w = Vec::new();
    let mut knots = vec![0.0; 3];
    for k in 0..pieces {
        let a = theta0 + d * k as f64;
        let b = a + d;
        let m = (a + b) / 2.0;
        if k == 0 {
            pts.push((a.cos(), a.sin()));
            w.push(1.0);
        }
        pts.push((m.cos() / wm, m.sin() / wm));
        w.push(wm);
        pts.push((b.cos(), b.sin()));
        w.push(1.0);
        if k + 1 < pieces {
            let t = (k + 1) as f64 / pieces as f64;
            knots.push(t);
            knots.push(t);
        }
    }
    knots.extend([1.0, 1.0, 1.0]);
    (knots, pts, w)
}

/// Angle range covering the given angles (the complement of the largest gap).
fn angle_range(angles: &[f64]) -> (f64, f64) {
    let mut a: Vec<f64> = angles.iter().map(|x| x.rem_euclid(std::f64::consts::TAU)).collect();
    a.sort_by(|x, y| x.total_cmp(y));
    if a.is_empty() {
        return (0.0, std::f64::consts::TAU);
    }
    let mut gap = (a[0] + std::f64::consts::TAU - a[a.len() - 1], a[a.len() - 1]);
    for k in 1..a.len() {
        if a[k] - a[k - 1] > gap.0 {
            gap = (a[k] - a[k - 1], a[k - 1]);
        }
    }
    if gap.0 < 0.35 {
        return (0.0, std::f64::consts::TAU);
    }
    let start = gap.1 + gap.0;
    let span = std::f64::consts::TAU - gap.0;
    (start, start + span)
}

fn analytic(m: &Model, sid: usize, pts: &[Vec3], warnings: &mut Vec<String>) -> Option<NurbsSurface> {
    let (kind, a) = m.simple(sid)?;
    let (o, x, y, z) = m.frame(a.get(1)?.r()?);
    let margin = |lo: f64, hi: f64| { let d = (hi - lo).max(1e-6) * 0.02; (lo - d, hi + d) };
    match kind {
        "PLANE" => {
            let xs: Vec<f64> = pts.iter().map(|p| (*p - o).dot(x)).collect();
            let ys: Vec<f64> = pts.iter().map(|p| (*p - o).dot(y)).collect();
            let (x0, x1) = margin(xs.iter().cloned().fold(f64::MAX, f64::min), xs.iter().cloned().fold(f64::MIN, f64::max));
            let (y0, y1) = margin(ys.iter().cloned().fold(f64::MAX, f64::min), ys.iter().cloned().fold(f64::MIN, f64::max));
            let c = |u: f64, v: f64| o + x * u + y * v;
            NurbsSurface::bezier(2, 2, vec![c(x0, y0), c(x0, y1), c(x1, y0), c(x1, y1)]).ok()
        }
        "CYLINDRICAL_SURFACE" | "CONICAL_SURFACE" => {
            let r = a.get(2)?.num();
            let semi = if kind == "CONICAL_SURFACE" { a.get(3).map_or(0.0, |v| v.num()) } else { 0.0 };
            // semi angle may be in degrees in files with degree plane-angle units
            let semi = if semi.abs() > std::f64::consts::FRAC_PI_2 { semi.to_radians() } else { semi };
            let angles: Vec<f64> = pts.iter().map(|p| ((*p - o).dot(y)).atan2((*p - o).dot(x))).collect();
            let hs: Vec<f64> = pts.iter().map(|p| (*p - o).dot(z)).collect();
            let (t0, t1) = angle_range(&angles);
            let (h0, h1) = margin(hs.iter().cloned().fold(f64::MAX, f64::min), hs.iter().cloned().fold(f64::MIN, f64::max));
            let (ku, cs, w) = rational_arc(t0, t1);
            let mut net = Vec::new();
            let mut ww = Vec::new();
            for (k, &(c, s)) in cs.iter().enumerate() {
                for h in [h0, h1] {
                    let rr = r + h * semi.tan();
                    net.push(o + x * (rr * c) + y * (rr * s) + z * h);
                    ww.push(w[k]);
                }
            }
            NurbsSurface::new(2, 1, ku, vec![0.0, 0.0, 1.0, 1.0], cs.len(), 2, net, Some(ww)).ok()
        }
        other => {
            warnings.push(format!("surface type {other} (#{sid}) not supported yet"));
            None
        }
    }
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
    let mut faces = Vec::new();
    let mut used_curves = std::collections::HashSet::new();
    for &id in &ids {
        let Some(("ADVANCED_FACE", a)) = m.simple(id) else { continue };
        let label = match a.first() {
            Some(Val::Str(s)) if !s.is_empty() => s.clone(),
            _ => format!("face{id}"),
        };
        let Some(sid) = a.get(2).and_then(|v| v.r()) else { continue };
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
                                        used_curves.insert(m.curve3d(g));
                                    }
                                }
                            }
                        }
                    }
                }
            }
            let pts = m.loop_points(lp, &mut warnings);
            if pts.len() >= 3 {
                loops3.push((bk == "FACE_OUTER_BOUND", pts));
            }
        }
        let all: Vec<Vec3> = loops3.iter().flat_map(|l| l.1.iter().copied()).collect();
        let is_bspline = m.get(sid).map_or(false, |r| r.iter().any(|(n, _)| n.starts_with("B_SPLINE_SURFACE")));
        let surface = if is_bspline {
            match m.bspline_surface(sid) {
                Ok(s) => s,
                Err(e) => {
                    warnings.push(format!("face #{id}: {e}"));
                    continue;
                }
            }
        } else {
            match analytic(&m, sid, &all, &mut warnings) {
                Some(s) => s,
                None => continue,
            }
        };
        let mut loops: Vec<(bool, Vec<(f64, f64)>)> = Vec::new();
        for (outer, l) in loops3 {
            let mut uv = Vec::with_capacity(l.len());
            let mut g = None;
            for p in &l {
                let q = project_uv(&surface, *p, g);
                g = Some(q);
                uv.push(q);
            }
            if uv.len() > 1 && uv[0] == *uv.last().unwrap() {
                uv.pop();
            }
            loops.push((outer, uv));
        }
        if loops.is_empty() {
            faces.push(ImportedFace { label, loops: vec![crate::iges_read::natural_loop(&surface)], surface, natural: true, color: None, meta: Default::default() });
            continue;
        }
        // outer loop first (flagged, else largest)
        let k = loops.iter().position(|l| l.0).unwrap_or_else(|| {
            (0..loops.len()).max_by(|&a, &b| polygon_area(&loops[a].1).abs().partial_cmp(&polygon_area(&loops[b].1).abs()).unwrap_or(std::cmp::Ordering::Equal)).unwrap()
        });
        let outer = loops.remove(k).1;
        let mut ordered = vec![outer];
        ordered.extend(loops.into_iter().map(|l| l.1));
        faces.push(ImportedFace { label, surface, loops: ordered, natural: false, color: None, meta: Default::default() });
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
    let mut m = IgesModel { faces, curves, unit_mm, warnings, groups: Vec::new(), group_parents: Vec::new(), level_names: Vec::new(), shells: Vec::new() };
    crate::iges_read::sanitize(&mut m);
    Ok(m)
}
