// SPDX-License-Identifier: Apache-2.0
//! STEP: units, curves of every kind as exact NURBS, free curves, points and bounded surfaces (geometric sets), layers
//! and blanked items.

use super::*;
use crate::analytic::{patch, Analytic};
use crate::iges_read::{crop_curve, crop_surface, join_exact};
use std::collections::BTreeMap;

const MAX_PARTS: usize = 200_000;

/// The units of a representation context: mm per length unit, radians per plane angle unit.
#[derive(Clone, Copy, Debug, PartialEq)]
pub(super) struct Units {
    pub mm: f64,
    pub rad: f64,
}

impl Units {
    pub const DEFAULT: Units = Units { mm: 1.0, rad: 1.0 };
}

fn bad(id: usize, why: &str) -> Error {
    Error::Invalid(format!("#{id}: {why}"))
}

fn text(v: &Val) -> &str {
    if let Val::Str(s) = v { s.trim() } else { "" }
}

/// A STEP string's characters: '' is read as ' by the parser; here \X2\..\X0\ (UTF-16), \X4\..\X0\, \X\hh (Latin 1), \S\c and \\.
pub(super) fn decode(s: &str) -> String {
    if !s.contains('\\') {
        return s.to_string();
    }
    let mut out = String::with_capacity(s.len());
    let mut rest = s;
    while let Some(k) = rest.find('\\') {
        out.push_str(&rest[..k]);
        rest = &rest[k..];
        let hex = |t: &str| t.get(..2).and_then(|h| u8::from_str_radix(h, 16).ok());
        if let Some(t) = rest.strip_prefix("\\X2\\") {
            let end = t.find("\\X0\\").unwrap_or(t.len());
            let u: Vec<u16> = t.as_bytes()[..end].chunks(4).filter_map(|c| std::str::from_utf8(c).ok()).filter_map(|c| u16::from_str_radix(c, 16).ok()).collect();
            out.push_str(&String::from_utf16_lossy(&u));
            rest = t[end..].strip_prefix("\\X0\\").unwrap_or("");
        } else if let Some(t) = rest.strip_prefix("\\X4\\") {
            let end = t.find("\\X0\\").unwrap_or(t.len());
            out.extend(t.as_bytes()[..end].chunks(8).filter_map(|c| std::str::from_utf8(c).ok()).filter_map(|c| u32::from_str_radix(c, 16).ok()).filter_map(char::from_u32));
            rest = t[end..].strip_prefix("\\X0\\").unwrap_or("");
        } else if let Some(t) = rest.strip_prefix("\\\\") {
            out.push('\\');
            rest = t;
        } else if let Some(b) = rest.strip_prefix("\\X\\").and_then(hex) {
            out.push(b as char);
            rest = &rest[5..];
        } else if let Some(c) = rest.strip_prefix("\\S\\").and_then(|t| t.chars().next()).filter(|c| c.is_ascii()) {
            out.push((c as u8 | 0x80) as char);
            rest = &rest[4..];
        } else {
            out.push('\\');
            rest = &rest[1..];
        }
    }
    out.push_str(rest);
    out
}

impl Model {
    /// What an entity is: its type, for a complex one the B-spline curve / surface it holds, else its first part.
    pub(super) fn kind(&self, id: usize) -> &str {
        let Some(r) = self.get(id) else { return if self.points.get(id).is_some() { "CARTESIAN_POINT" } else { "" } };
        if r.len() > 1 {
            for k in ["B_SPLINE_CURVE", "B_SPLINE_SURFACE"] {
                if r.iter().any(|(n, _)| n == k) {
                    return k;
                }
            }
        }
        r.first().map_or("", |f| f.0.as_str())
    }

    pub(super) fn is_bspline_curve(&self, id: usize) -> bool {
        let k = self.kind(id);
        k.starts_with("B_SPLINE_CURVE") || matches!(k, "BEZIER_CURVE" | "UNIFORM_CURVE" | "QUASI_UNIFORM_CURVE")
    }

    pub(super) fn is_bspline_surface(&self, id: usize) -> bool {
        let k = self.kind(id);
        k.starts_with("B_SPLINE_SURFACE") || matches!(k, "BEZIER_SURFACE" | "UNIFORM_SURFACE" | "QUASI_UNIFORM_SURFACE")
    }

    /// Knots a B-spline's kind implies (BEZIER_, QUASI_UNIFORM_, UNIFORM_ curves and surfaces list none).
    pub(super) fn implied_knots(&self, id: usize, degree: usize, count: usize) -> Result<Vec<f64>, Error> {
        let r = self.get(id).ok_or_else(|| bad(id, "missing"))?;
        let has = |k: &str| r.iter().any(|(n, _)| n == k || n.strip_suffix("_CURVE").or(n.strip_suffix("_SURFACE")) == Some(k));
        let p = degree;
        if p == 0 || count <= p || count > MAX_KNOTS {
            return Err(bad(id, "bad number of control points"));
        }
        if has("BEZIER") {
            if (count - 1) % p != 0 {
                return Err(bad(id, "Bezier control points do not fit the degree"));
            }
            let n = (count - 1) / p;
            let mut k = vec![0.0; p + 1];
            (1..n).for_each(|i| k.extend(vec![i as f64; p]));
            k.extend(vec![n as f64; p + 1]);
            Ok(k)
        } else if has("QUASI_UNIFORM") {
            let n = count - p;
            let mut k = vec![0.0; p + 1];
            k.extend((1..n).map(|i| i as f64));
            k.extend(vec![n as f64; p + 1]);
            Ok(k)
        } else if has("UNIFORM") {
            Ok((0..=count + p).map(|i| i as f64 - p as f64).collect())
        } else {
            Err(bad(id, "B-spline without knots"))
        }
    }

    /// Length and angle units of every representation context that names them.
    pub(super) fn contexts(&self, ids: &[usize]) -> HashMap<usize, Units> {
        let mut out = HashMap::new();
        for &id in ids {
            let Some(a) = self.part(id, "GLOBAL_UNIT_ASSIGNED_CONTEXT") else { continue };
            let (mut mm, mut rad) = (None, None);
            for u in at(a, 0).list().iter().filter_map(|v| v.r()) {
                if self.part(u, "LENGTH_UNIT").is_some() {
                    mm = mm.or(self.unit_factor(u, 0).map(|m| m * 1000.0));
                } else if self.part(u, "PLANE_ANGLE_UNIT").is_some() {
                    rad = rad.or(self.unit_factor(u, 0));
                }
            }
            let ok = |x: Option<f64>, d: f64| x.filter(|v| v.is_finite() && *v > 1e-12 && *v < 1e12).unwrap_or(d);
            if mm.is_some() || rad.is_some() {
                out.insert(id, Units { mm: ok(mm, 1.0), rad: ok(rad, 1.0) });
            }
        }
        out
    }

    /// A unit in SI (metres, radians): an SI_UNIT with its prefix, or a CONVERSION_BASED_UNIT's measure (by its name
    /// where the measure is missing).
    pub(super) fn unit_factor(&self, id: usize, depth: usize) -> Option<f64> {
        if depth > 8 {
            return None;
        }
        if let Some(a) = self.part(id, "SI_UNIT") {
            let p = match at(a, 0) {
                Val::Enum(p) => match p.as_str() {
                    "EXA" => 1e18, "PETA" => 1e15, "TERA" => 1e12, "GIGA" => 1e9, "MEGA" => 1e6, "KILO" => 1e3, "HECTO" => 1e2,
                    "DECA" => 1e1, "DECI" => 1e-1, "CENTI" => 1e-2, "MILLI" => 1e-3, "MICRO" => 1e-6, "NANO" => 1e-9, "PICO" => 1e-12,
                    _ => return None,
                },
                _ => 1.0,
            };
            return Some(p);
        }
        let a = self.part(id, "CONVERSION_BASED_UNIT")?;
        if let Some(m) = at(a, 1).r().and_then(|m| self.get(m)) {
            // LENGTH_MEASURE_WITH_UNIT(LENGTH_MEASURE(25.4), #millimetre), also as a complex entity
            if let Some((_, w)) = m.iter().find(|(n, _)| n.ends_with("MEASURE_WITH_UNIT")) {
                let v = at(w, 0).num();
                if v > 0.0 {
                    if let Some(f) = at(w, 1).r().and_then(|u| self.unit_factor(u, depth + 1)) {
                        return Some(v * f);
                    }
                }
            }
        }
        let n = text(at(a, 0)).to_uppercase();
        [("INCH", 0.0254), ("FOOT", 0.3048), ("FEET", 0.3048), ("YARD", 0.9144), ("MILE", 1609.344), ("DEGREE", std::f64::consts::PI / 180.0)]
            .iter()
            .find(|(k, _)| n.contains(k))
            .map(|x| x.1)
    }

    /// A conic (PARABOLA, HYPERBOLA) from parameter t0 to t1 as one exact piece, its parameter 0..1.
    fn open_conic(&self, id: usize, t0: f64, t1: f64) -> Result<NurbsCurve, Error> {
        let (kind, a) = self.simple(id).ok_or_else(|| bad(id, "missing"))?;
        let (o, x, y, _) = self.frame(at(a, 1).r().unwrap_or(0));
        let (p, w) = if kind == "PARABOLA" {
            let f = at(a, 2).num(); // f (t^2 x + 2 t y)
            let q = |s: f64, t: f64| o + x * (f * s) + y * (2.0 * f * t);
            (vec![q(t0 * t0, t0), q(t0 * t1, (t0 + t1) / 2.0), q(t1 * t1, t1)], None)
        } else {
            let (r1, r2) = (at(a, 2).num(), at(a, 3).num()); // r1 cosh t x + r2 sinh t y
            let (m, h) = ((t0 + t1) / 2.0, (t1 - t0) / 2.0);
            let q = |c: f64, s: f64| o + x * (r1 * c) + y * (r2 * s);
            let wm = h.cosh();
            (vec![q(t0.cosh(), t0.sinh()), q(m.cosh() / wm, m.sinh() / wm), q(t1.cosh(), t1.sinh())], Some(vec![1.0, wm, 1.0]))
        };
        if !(t0 - t1).is_normal() {
            return Err(bad(id, "conic without length"));
        }
        NurbsCurve::new(2, vec![0.0, 0.0, 0.0, 1.0, 1.0, 1.0], p, w)
    }

    /// The parameter of a point on a basis curve.
    pub(super) fn param_at(&self, id: usize, p: Vec3, depth: usize) -> Option<f64> {
        let (kind, a) = (self.kind(id), self.simple(id).map_or(&[][..], |x| x.1));
        let conic = || self.frame(at(a, 1).r().unwrap_or(0));
        Some(match kind {
            "LINE" => {
                let v = self.direction(at(a, 2).r()?);
                (p - self.point(at(a, 1).r()?)).dot(v) / v.norm2()
            }
            "CIRCLE" | "ELLIPSE" => {
                let (o, x, y, _) = conic();
                let (r1, r2) = (at(a, 2).num(), if kind == "ELLIPSE" { at(a, 3).num() } else { at(a, 2).num() });
                ((p - o).dot(y) / r2).atan2((p - o).dot(x) / r1)
            }
            "PARABOLA" => {
                let (o, _, y, _) = conic();
                (p - o).dot(y) / (2.0 * at(a, 2).num())
            }
            "HYPERBOLA" => {
                let (o, _, y, _) = conic();
                ((p - o).dot(y) / at(a, 3).num()).asinh()
            }
            _ => self.whole_curve(id, depth + 1).ok()?.closest_param(p),
        })
        .filter(|t| t.is_finite())
    }

    /// A curve from its parameter t0 to t1 (conics: radians), run from t0 to t1 (backwards when t1 < t0), exact.
    pub(super) fn curve_between(&self, id: usize, t0: f64, t1: f64, depth: usize) -> Result<NurbsCurve, Error> {
        let id = self.curve3d(id);
        let (kind, a) = (self.kind(id), self.simple(id).map_or(&[][..], |x| x.1));
        if !(t0.is_finite() && t1.is_finite()) || depth > MAX_REF_DEPTH {
            return Err(bad(id, "bad curve parameters"));
        }
        match kind {
            "LINE" => {
                let (p, v) = (self.point(at(a, 1).r().unwrap_or(0)), self.direction(at(a, 2).r().unwrap_or(0)));
                NurbsCurve::new(1, vec![0.0, 0.0, 1.0, 1.0], vec![p + v * t0, p + v * t1], None)
            }
            "CIRCLE" | "ELLIPSE" => {
                let (o, x, y, _) = self.frame(at(a, 1).r().unwrap_or(0));
                let (r1, r2) = (at(a, 2).num(), if kind == "ELLIPSE" { at(a, 3).num() } else { at(a, 2).num() });
                let (k, cs, w) = crate::analytic::rational_arc(t0, t1);
                NurbsCurve::new(2, k, cs.iter().map(|&(c, s)| o + x * (r1 * c) + y * (r2 * s)).collect(), Some(w))
            }
            "PARABOLA" | "HYPERBOLA" => self.open_conic(id, t0, t1),
            _ => {
                let c = self.whole_curve(id, depth + 1)?;
                let part = crop_curve(&c, t0.min(t1), t0.max(t1));
                Ok(if t1 < t0 { part.reversed() } else { part })
            }
        }
    }

    /// A bounded curve as one exact NURBS curve (a composite curve joined).
    pub(super) fn whole_curve(&self, id: usize, depth: usize) -> Result<NurbsCurve, Error> {
        let mut parts = self.curve_parts(id, depth)?;
        if parts.len() == 1 {
            return Ok(parts.remove(0));
        }
        let mut t = 0.0;
        for c in parts.iter_mut() {
            let (a, b) = c.domain();
            c.knots.iter_mut().for_each(|k| *k = *k - a + t);
            t += b - a;
        }
        join_exact(&parts)
    }

    /// A bounded curve as exact NURBS curves in order: a composite curve's parts (nested ones unfolded), else one.
    pub(super) fn curve_parts(&self, id: usize, depth: usize) -> Result<Vec<NurbsCurve>, Error> {
        let id = self.curve3d(id);
        if depth > MAX_REF_DEPTH {
            return Err(bad(id, "curve nested too deep"));
        }
        if self.is_bspline_curve(id) {
            return Ok(vec![self.bspline_curve(id)?]);
        }
        let (kind, a) = self.simple(id).ok_or_else(|| bad(id, "not a curve"))?;
        match kind {
            "CIRCLE" | "ELLIPSE" => Ok(vec![self.curve_between(id, 0.0, std::f64::consts::TAU, depth)?]),
            "POLYLINE" => {
                let p: Vec<Vec3> = at(a, 1).list().iter().filter_map(|v| v.r()).map(|r| self.point(r)).collect();
                if p.len() < 2 {
                    return Err(bad(id, "polyline without points"));
                }
                let n = p.len() - 1;
                let mut k = vec![0.0];
                k.extend((0..=n).map(|i| i as f64));
                k.push(n as f64);
                Ok(vec![NurbsCurve::new(1, k, p, None)?])
            }
            "TRIMMED_CURVE" => {
                let basis = self.curve3d(at(a, 1).r().ok_or_else(|| bad(id, "no basis curve"))?);
                let circle = matches!(self.kind(basis), "CIRCLE" | "ELLIPSE");
                let cut = |v: &Val| -> Option<f64> {
                    v.list().iter().find_map(|x| match x {
                        Val::Typed(n, p) if n == "PARAMETER_VALUE" => p.first().map(|q| if circle { q.num() * self.units.rad } else { q.num() }),
                        Val::Num(q) => Some(if circle { q * self.units.rad } else { *q }),
                        _ => None,
                    })
                    .or_else(|| v.list().iter().find_map(|x| x.r()).and_then(|r| self.param_at(basis, self.point(r), depth)))
                };
                let (Some(mut t0), Some(mut t1)) = (cut(at(a, 2)), cut(at(a, 3))) else { return Err(bad(id, "trim not read")) };
                let forward = a.get(4).map_or(true, |v| v.flag());
                let mut seam = None;
                if circle {
                    // on in its direction, at most once round (the same point twice: the whole circle)
                    let sg = if forward { 1.0 } else { -1.0 };
                    let d = ((t1 - t0) * sg).rem_euclid(std::f64::consts::TAU);
                    t1 = t0 + sg * if d < 1e-9 { std::f64::consts::TAU } else { d };
                } else if (t1 > t0) != forward {
                    // through the seam of a closed curve
                    let c = self.whole_curve(basis, depth + 1)?;
                    let (d0, d1) = c.domain();
                    if c.point(d0).distance(c.point(d1)) <= 1e-6 * (1.0 + c.point(d0).norm()) {
                        seam = Some(if forward { (d1, d0) } else { (d0, d1) });
                    } else {
                        std::mem::swap(&mut t0, &mut t1);
                    }
                }
                if let Some((e, s)) = seam {
                    let mut v = Vec::new();
                    for (p, q) in [(t0, e), (s, t1)] {
                        if (p - q).abs() > 1e-12 * (1.0 + p.abs()) {
                            v.push(self.curve_between(basis, p, q, depth + 1)?);
                        }
                    }
                    return if v.is_empty() { Err(bad(id, "trimmed to nothing")) } else { Ok(v) };
                }
                Ok(vec![self.curve_between(basis, t0, t1, depth + 1)?])
            }
            "COMPOSITE_CURVE" | "COMPOSITE_CURVE_ON_SURFACE" | "BOUNDARY_CURVE" | "OUTER_BOUNDARY_CURVE" => {
                let mut out = Vec::new();
                for s in at(a, 1).list().iter().filter_map(|v| v.r()) {
                    let Some(("COMPOSITE_CURVE_SEGMENT" | "REPARAMETRISED_COMPOSITE_CURVE_SEGMENT", sa)) = self.simple(s) else {
                        return Err(bad(s, "composite curve segment not read"));
                    };
                    let mut p = self.curve_parts(at(sa, 2).r().unwrap_or(0), depth + 1)?;
                    if !sa.get(1).map_or(true, |v| v.flag()) {
                        p.reverse();
                        p.iter_mut().for_each(|c| *c = c.reversed());
                    }
                    out.extend(p);
                    if out.len() > MAX_PARTS {
                        return Err(bad(id, "too many curve segments"));
                    }
                }
                if out.is_empty() { Err(bad(id, "empty composite curve")) } else { Ok(out) }
            }
            other => Err(bad(id, &format!("curve type {other} not supported"))),
        }
    }

    /// Whether an entity is a curve that can stand by itself.
    pub(super) fn is_free_curve(&self, id: usize) -> bool {
        let id = self.curve3d(id); // (two surface curves that name each other: one of them, not a curve)
        self.is_bspline_curve(id) || matches!(self.kind(id), "TRIMMED_CURVE" | "POLYLINE" | "CIRCLE" | "ELLIPSE" | "COMPOSITE_CURVE")
    }

    /// A surface patch by its own parameters: RECTANGULAR_TRIMMED_SURFACE (on a B-spline, an analytic or a swept
    /// surface) or a whole B-spline surface.
    pub(super) fn free_surface(&self, id: usize) -> Option<Result<NurbsSurface, Error>> {
        if self.is_bspline_surface(id) {
            return Some(self.bspline_surface(id));
        }
        let ("RECTANGULAR_TRIMMED_SURFACE", a) = self.simple(id)? else { return None };
        let build = || -> Result<NurbsSurface, Error> {
            let mut basis = at(a, 1).r().ok_or_else(|| bad(id, "no basis surface"))?;
            for _ in 0..8 {
                match self.simple(basis) {
                    Some(("RECTANGULAR_TRIMMED_SURFACE", b)) => basis = at(b, 1).r().unwrap_or(0),
                    _ => break,
                }
            }
            let t: Vec<f64> = (2..6).map(|k| at(a, k).num()).collect();
            let order = |a: f64, b: f64| (a.min(b), a.max(b));
            let (kind, b) = (self.kind(basis), self.simple(basis).map_or(&[][..], |x| x.1));
            let r = self.units.rad;
            if self.is_bspline_surface(basis) {
                let ((u0, u1), (v0, v1)) = (order(t[0], t[1]), order(t[2], t[3]));
                return Ok(crop_surface(&self.bspline_surface(basis)?, [u0, u1, v0, v1]));
            }
            let turn = |a: f64, b: f64| {
                // an angle range that runs through 0 (a closed direction)
                let (a, mut b) = (a * r, b * r);
                if b <= a {
                    b += std::f64::consts::TAU;
                }
                (a, b)
            };
            if let Some(s) = analytic_kind(self, basis) {
                let (u, v) = match s {
                    Analytic::Plane { .. } => (order(t[0], t[1]), order(t[2], t[3])),
                    Analytic::Cone { .. } => (turn(t[0], t[1]), order(t[2], t[3])),
                    Analytic::Sphere { .. } => (turn(t[0], t[1]), order(t[2] * r, t[3] * r)),
                    Analytic::Torus { .. } => (turn(t[0], t[1]), turn(t[2], t[3])),
                };
                return patch(&s, u, v);
            }
            match kind {
                "SURFACE_OF_LINEAR_EXTRUSION" => {
                    let c = at(b, 1).r().unwrap_or(0);
                    let k = if matches!(self.kind(self.curve3d(c)), "CIRCLE" | "ELLIPSE") { r } else { 1.0 };
                    let prof = self.curve_between(c, t[0] * k, t[1] * k, 0)?;
                    let d = self.direction(at(b, 2).r().unwrap_or(0));
                    crate::analytic::extrusion(&prof, d, t[2], t[3])
                }
                "SURFACE_OF_REVOLUTION" => {
                    let c = at(b, 1).r().unwrap_or(0);
                    let k = if matches!(self.kind(self.curve3d(c)), "CIRCLE" | "ELLIPSE") { r } else { 1.0 };
                    let prof = self.curve_between(c, t[2] * k, t[3] * k, 0)?;
                    let ax = at(b, 2).r().and_then(|r| self.simple(r)).ok_or_else(|| bad(basis, "no axis"))?.1;
                    let o = self.point(at(ax, 1).r().unwrap_or(0));
                    let (x, y, z) = crate::analytic::frame(self.direction(at(ax, 2).r().unwrap_or(0)), None).ok_or_else(|| bad(basis, "no axis"))?;
                    let (a0, a1) = turn(t[0], t[1]);
                    crate::analytic::revolution(&prof, o, x, y, z, a0, a1)
                }
                other => Err(bad(id, &format!("trimmed surface on {other} not supported"))),
            }
        };
        Some(build())
    }

    /// Layers (PRESENTATION_LAYER_ASSIGNMENT: Alias 2027.1 names the layer by the description, else the name) numbered from 1 in the file's order, and the blanked items
    /// (INVISIBILITY: items, whole layers, or through their style): item -> (layer, blanked).
    pub(super) fn layers(&self, ids: &[usize]) -> (Vec<(i64, String)>, HashMap<usize, (i64, bool)>) {
        let mut names: Vec<(i64, String)> = Vec::new();
        let mut by_name: HashMap<String, i64> = HashMap::new();
        let mut of: HashMap<usize, (i64, bool)> = HashMap::new();
        let mut members: HashMap<usize, Vec<usize>> = HashMap::new();
        // a styled item stands for what it styles
        let target = |r: usize| match self.simple(r) {
            Some(("STYLED_ITEM" | "OVER_RIDING_STYLED_ITEM", a)) => at(a, 2).r().unwrap_or(r),
            _ => r,
        };
        for &id in ids {
            if let Some(("PRESENTATION_LAYER_ASSIGNMENT", a)) = self.simple(id) {
                let n = text(at(a, 1)).to_string();
                let n = if n.trim().is_empty() { text(at(a, 0)).to_string() } else { n };
                let n = if n.is_empty() { format!("LAYER{id}") } else { n };
                let next = names.len() as i64 + 1;
                let l = *by_name.entry(n.clone()).or_insert_with(|| {
                    names.push((next, n));
                    next
                });
                let items: Vec<usize> = at(a, 2).list().iter().filter_map(|v| v.r()).map(target).collect();
                items.iter().for_each(|&i| of.entry(i).or_insert((0, false)).0 = l);
                members.insert(id, items);
            }
        }
        for &id in ids {
            let Some(a) = self.part(id, "INVISIBILITY") else { continue };
            for i in at(a, 0).list().iter().filter_map(|v| v.r()) {
                match members.get(&i) {
                    Some(m) => m.iter().for_each(|&k| of.entry(k).or_insert((0, false)).1 = true),
                    None => of.entry(target(i)).or_insert((0, false)).1 = true,
                }
            }
        }
        (names, of)
    }
}

/// The groups of the file (GROUP) that are given to geometry: item -> the groups around it, the outermost first, as (GROUP's
/// number, name). Nested ones are tied by a GROUP_RELATIONSHIP (the relating one is around the related), listed in another
/// group's assignment, or simply hold everything the inner one holds.
pub(super) fn groups(m: &Model, ids: &[usize]) -> HashMap<usize, Vec<(usize, String)>> {
    let mut members: BTreeMap<usize, Vec<usize>> = BTreeMap::new();
    let mut parent: HashMap<usize, usize> = HashMap::new();
    for &id in ids {
        match m.simple(id) {
            Some((k, a)) if k.ends_with("GROUP_ASSIGNMENT") => {
                let Some(g) = at(a, 0).r().filter(|&g| m.part(g, "GROUP").is_some()) else { continue };
                for i in at(a, 1).list().iter().filter_map(|v| v.r()) {
                    if m.part(i, "GROUP").is_some() {
                        parent.entry(i).or_insert(g);
                        members.entry(i).or_default();
                    } else {
                        members.entry(g).or_default().push(i);
                    }
                }
                members.entry(g).or_default();
            }
            Some(("GROUP_RELATIONSHIP", a)) => {
                if let (Some(p), Some(c)) = (at(a, 2).r(), at(a, 3).r()) {
                    parent.insert(c, p);
                }
            }
            _ => {}
        }
    }
    let mut of: HashMap<usize, Vec<usize>> = HashMap::new(); // item -> its groups
    for (&g, l) in members.iter_mut() {
        l.sort_unstable();
        l.dedup();
        l.iter().for_each(|&i| of.entry(i).or_default().push(g));
    }
    // a group inside the smallest one that holds all of its items (of two alike the first one is around the other)
    for (&g, l) in &members {
        if parent.contains_key(&g) || l.is_empty() {
            continue;
        }
        let mut shared: BTreeMap<usize, usize> = BTreeMap::new();
        l.iter().flat_map(|i| &of[i]).for_each(|&h| *shared.entry(h).or_insert(0) += 1);
        let around = shared.iter().filter(|&(&h, &n)| h != g && n == l.len() && (members[&h].len() > n || h < g)).map(|(&h, _)| (members[&h].len(), std::cmp::Reverse(h))).min();
        if let Some((_, h)) = around {
            parent.insert(g, h.0);
        }
    }
    let chain = |g: usize| {
        let mut c = vec![g];
        while let Some(&p) = parent.get(&c[c.len() - 1]).filter(|p| !c.contains(p) && c.len() < 64) {
            c.push(p);
        }
        c.reverse();
        c
    };
    of.into_iter().map(|(i, gs)| {
        let deepest = gs.into_iter().map(chain).max_by_key(|c| (c.len(), std::cmp::Reverse(c[c.len() - 1]))).unwrap_or_default();
        let named = |g: usize| {
            let n = m.part(g, "GROUP").map(|a| text(at(a, 0)).trim().to_string()).unwrap_or_default();
            (g, if n.is_empty() { format!("group{g}") } else { n })
        };
        (i, deepest.into_iter().map(named).collect())
    }).collect()
}

/// The analytic surface an entity is (STEP's parameters are the NURBS patches': see crate::analytic).
pub(super) fn analytic_kind(m: &Model, sid: usize) -> Option<Analytic> {
    let (kind, a) = m.simple(sid)?;
    if !matches!(kind, "PLANE" | "CYLINDRICAL_SURFACE" | "CONICAL_SURFACE" | "SPHERICAL_SURFACE" | "TOROIDAL_SURFACE" | "DEGENERATE_TOROIDAL_SURFACE") {
        return None;
    }
    let (o, x, y, z) = m.frame(a.get(1)?.r()?);
    Some(match kind {
        "PLANE" => Analytic::Plane { o, x, y, z },
        "CYLINDRICAL_SURFACE" => Analytic::Cone { o, x, y, z, r: a.get(2)?.num(), semi: 0.0 },
        "CONICAL_SURFACE" => {
            let s = at(a, 3).num();
            // (an angle past a right angle: degrees in a file that says radians)
            let r = s * m.units.rad;
            let semi = if r.abs() >= std::f64::consts::FRAC_PI_2 { s.to_radians() } else { r };
            Analytic::Cone { o, x, y, z, r: a.get(2)?.num(), semi }
        }
        "SPHERICAL_SURFACE" => Analytic::Sphere { o, x, y, z, r: a.get(2)?.num() },
        _ => Analytic::Torus { o, x, y, z, major: a.get(2)?.num(), minor: a.get(3)?.num() },
    })
}

/// A placement operator with a scale (CARTESIAN_TRANSFORMATION_OPERATOR_3D): axes 1, 2, origin, scale, axis 3, found from the
/// origin (the entity's inherited names come first).
pub(super) fn operator_3d(m: &Model, id: usize) -> Option<Place> {
    let (kind, a) = m.simple(id)?;
    if !kind.starts_with("CARTESIAN_TRANSFORMATION_OPERATOR") {
        return None;
    }
    let k = a.iter().position(|v| v.r().map_or(false, |r| m.kind(r) == "CARTESIAN_POINT")).filter(|&k| k >= 2)?;
    let dir = |i: usize| at(a, i).r().map(|r| m.direction(r)).and_then(|d| d.normalized(1e-300));
    let s = match at(a, k + 1) {
        Val::Num(s) if s.is_finite() && *s != 0.0 => *s,
        _ => 1.0,
    };
    let z0 = dir(k + 2).unwrap_or(Vec3::new(0.0, 0.0, 1.0));
    let (x, y, z) = crate::analytic::frame(z0, dir(k - 2))?;
    // axis 2 gives the hand: a mirror has it against z x x
    let y = if dir(k - 1).map_or(false, |d| d.dot(y) < 0.0) { y * -1.0 } else { y };
    Some(Place { o: m.point(at(a, k).r()?), x: x * s, y: y * s, z: z * s })
}

/// Points along a curve from parameter `t0` to `t1` (backwards when t1 < t0): the ends, its sharp knots between, and `n`
/// equal steps halved until the middles lie within `tol` of their chords (at most 32 n).
pub(super) fn along(f: &dyn Fn(f64) -> Vec3, t0: f64, t1: f64, n: usize, tol: f64, corners: &[f64]) -> Vec<Vec3> {
    let mut ts: Vec<f64> = (0..=n).map(|k| if k == n { t1 } else { t0 + (t1 - t0) * k as f64 / n as f64 }).collect();
    let (lo, hi) = (t0.min(t1), t0.max(t1));
    let e = 1e-9 * (hi - lo);
    if corners.iter().any(|&c| c > lo + e && c < hi - e) {
        ts.extend(corners.iter().copied().filter(|&c| c > lo + e && c < hi - e));
        ts.sort_by(|a, b| if t1 >= t0 { a.total_cmp(b) } else { b.total_cmp(a) });
        ts.dedup_by(|a, b| (*a - *b).abs() <= e);
    }
    let mut pts: Vec<Vec3> = ts.iter().map(|&t| f(t)).collect();
    for _ in 0..5 {
        let (mut nt, mut np, mut split) = (Vec::with_capacity(2 * ts.len()), Vec::with_capacity(2 * ts.len()), false);
        for k in 0..ts.len() {
            if k > 0 {
                let tm = (ts[k - 1] + ts[k]) / 2.0;
                let (a, b, m) = (pts[k - 1], pts[k], f(tm));
                let d = b - a;
                let l2 = d.norm2();
                let s = if l2 > 0.0 { ((m - a).dot(d) / l2).clamp(0.0, 1.0) } else { 0.0 };
                if (a + d * s).distance(m) > tol {
                    nt.push(tm);
                    np.push(m);
                    split = true;
                }
            }
            nt.push(ts[k]);
            np.push(pts[k]);
        }
        (ts, pts) = (nt, np);
        if !split {
            break;
        }
    }
    pts
}
