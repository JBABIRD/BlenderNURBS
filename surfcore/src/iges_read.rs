// SPDX-License-Identifier: Apache-2.0
//! IGES import: rational B-spline surfaces (128) and curves (126), trimmed surfaces (144)
//! with their curves on surface (142), composite curves (102), lines (110), circular arcs
//! (100) and transformation matrices (124). This is what engineering models from
//! CATIA, NX, Creo and Alias are made of when they are written as IGES.
//!
//! Each trimmed surface comes back as its underlying NURBS surface plus the trim loops
//! as polylines in the surface's (u, v) parameter space: one outer loop (the natural
//! boundary when the file says so) and any number of holes. When a trim curve is only
//! given in model space, it is projected onto the surface.
//!
//! B-rep shells: faces (510) with their loops (508: edge uses of edge lists 504, with
//! parameter-space curves) come back as trimmed faces too; shells (514, also inside a manifold
//! solid 186) are reported as lists of their faces.

use std::collections::HashMap;

use crate::curve::NurbsCurve;
use crate::surface::NurbsSurface;
use crate::vec3::Vec3;
use crate::Error;

/// Where an imported entity sits in the file's structure (IGES; STEP leaves the defaults).
#[derive(Clone, Debug, Default)]
pub struct EntityMeta {
    /// Directory entry number of the entity (the 144 for a trimmed surface).
    pub de: usize,
    /// IGES level (0 = none); Alias makes a layer of every other level.
    pub level: i64,
    /// Blanked in the file (status digits 1-2 = 01); Alias makes the object invisible.
    pub hidden: bool,
    /// Entity colour (314 definition or standard colour 1-8).
    pub color: Option<[f64; 3]>,
}

/// One imported face.
pub struct ImportedFace {
    pub label: String,
    pub surface: NurbsSurface,
    /// Outer loop first, then holes; each a closed polyline of (u, v).
    pub loops: Vec<Vec<(f64, f64)>>,
    /// True when the outer loop is the natural boundary of the surface (no real trim).
    pub natural: bool,
    pub color: Option<[f64; 3]>,
    pub meta: EntityMeta,
}

/// Free-standing curves (126, 110, 100, 102 not used as trims).
pub struct ImportedCurve {
    pub label: String,
    pub curve: NurbsCurve,
    pub meta: EntityMeta,
}

pub struct IgesModel {
    pub faces: Vec<ImportedFace>,
    pub curves: Vec<ImportedCurve>,
    /// Model units in mm per file unit (1.0 for mm, 25.4 for inch, 1000 for m ...).
    pub unit_mm: f64,
    pub warnings: Vec<String>,
    /// Groups (402 forms 1, 7, 14, 15) as Alias reads them: name and member DE numbers (faces and
    /// curves); nested groups are flattened into the outermost one.
    pub groups: Vec<(String, Vec<usize>)>,
    /// Level names (406 form 3 on that level).
    pub level_names: Vec<(i64, String)>,
    /// B-rep shells (514, named by the 186 solid around them or by themselves): name and the DE
    /// numbers of their faces (510).
    pub shells: Vec<(String, Vec<usize>)>,
}

#[allow(dead_code)]
struct Dir {
    etype: i64,
    pdata: usize,
    transform: usize,
    level: i64,
    status: String,
    form: i64,
    label: String,
    color: i64,
}

fn field(line: &str, k: usize) -> &str {
    let b = k * 8;
    if line.len() >= b + 8 {
        line[b..b + 8].trim()
    } else if line.len() > b {
        line[b..].trim()
    } else {
        ""
    }
}

fn parse_params(text: &str, pdelim: char, rdelim: char) -> Vec<String> {
    // split respecting Hollerith strings nH...
    let mut out = Vec::new();
    let chars: Vec<char> = text.chars().collect();
    let mut i = 0;
    let mut cur = String::new();
    while i < chars.len() {
        let c = chars[i];
        if c == pdelim || c == rdelim {
            out.push(cur.trim().to_string());
            cur.clear();
            if c == rdelim {
                break;
            }
            i += 1;
            continue;
        }
        if c == 'H' && !cur.trim().is_empty() && cur.trim().chars().all(|d| d.is_ascii_digit()) {
            let n: usize = cur.trim().parse().unwrap_or(0);
            let end = i.saturating_add(1).saturating_add(n).min(chars.len());
            let s: String = chars[i + 1..end].iter().collect();
            cur = format!("\u{0}{s}");
            i = end;
            continue;
        }
        cur.push(c);
        i += 1;
    }
    out
}

/// Millimetres per model unit from the global section's units flag (field 14) and units name
/// (field 15, used when the flag is 3), as in IGES 5.3. Unknown units read as millimetres.
pub fn iges_unit_mm(flag: i64, name: &str) -> f64 {
    let by_flag = |f: i64| match f {
        1 => Some(25.4),            // inch
        2 => Some(1.0),             // millimetre
        4 => Some(304.8),           // foot
        5 => Some(1_609_344.0),     // mile
        6 => Some(1000.0),          // metre
        7 => Some(1_000_000.0),     // kilometre
        8 => Some(0.0254),          // mil
        9 => Some(0.001),           // micron
        10 => Some(10.0),           // centimetre
        11 => Some(0.0000254),      // microinch
        _ => None,
    };
    if flag != 3 {
        if let Some(v) = by_flag(flag) {
            return v;
        }
    }
    let n = name.trim_matches(|c: char| c == '\u{0}' || c.is_whitespace()).to_ascii_uppercase();
    let f = match n.as_str() {
        "IN" | "INCH" => 1,
        "MM" => 2,
        "FT" => 4,
        "MI" => 5,
        "M" => 6,
        "KM" => 7,
        "MIL" => 8,
        "UM" | "MICRON" => 9,
        "CM" => 10,
        "UIN" => 11,
        _ => 2,
    };
    by_flag(f).unwrap_or(1.0)
}

fn num(v: &str) -> f64 {
    let t = v.trim().replace(['D', 'd'], "E");
    t.parse::<f64>().unwrap_or(0.0)
}

fn pget(p: &[String], i: usize) -> &str {
    p.get(i).map_or("", |s| s.as_str())
}

/// A non-negative count from a parameter (negative / invalid reads as 0, huge saturates).
fn cnt(v: &str) -> usize {
    int(v).max(0) as usize
}

fn bad_params() -> Error {
    Error::Invalid("parameter list is inconsistent with its counts".into())
}

fn int(v: &str) -> i64 {
    let t = v.trim();
    t.parse::<i64>().or_else(|_| t.parse::<f64>().map(|f| f as i64)).unwrap_or(0)
}

struct Reader {
    dirs: HashMap<usize, Dir>,
    params: HashMap<usize, Vec<String>>,
    warnings: Vec<String>,
}

#[derive(Clone, Copy)]
struct Xf {
    r: [[f64; 3]; 3],
    t: [f64; 3],
}

impl Xf {
    fn ident() -> Xf {
        Xf { r: [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]], t: [0.0; 3] }
    }
    fn apply(&self, p: Vec3) -> Vec3 {
        let a = [p.x, p.y, p.z];
        let mut o = [0.0; 3];
        for i in 0..3 {
            o[i] = self.r[i][0] * a[0] + self.r[i][1] * a[1] + self.r[i][2] * a[2] + self.t[i];
        }
        Vec3::new(o[0], o[1], o[2])
    }
    fn then(&self, outer: &Xf) -> Xf {
        // outer(self(p))
        let mut r = [[0.0; 3]; 3];
        let mut t = [0.0; 3];
        for i in 0..3 {
            for j in 0..3 {
                r[i][j] = (0..3).map(|k| outer.r[i][k] * self.r[k][j]).sum();
            }
            t[i] = (0..3).map(|k| outer.r[i][k] * self.t[k]).sum::<f64>() + outer.t[i];
        }
        Xf { r, t }
    }
}

fn str_param(v: &str) -> String {
    v.trim_start_matches('\u{0}').trim().to_string()
}

/// IGES standard colour numbers 1-8 (black, red, green, blue, yellow, magenta, cyan, white).
fn standard_color(c: i64) -> Option<[f64; 3]> {
    Some(match c {
        1 => [0.0, 0.0, 0.0],
        2 => [1.0, 0.0, 0.0],
        3 => [0.0, 1.0, 0.0],
        4 => [0.0, 0.0, 1.0],
        5 => [1.0, 1.0, 0.0],
        6 => [1.0, 0.0, 1.0],
        7 => [0.0, 1.0, 1.0],
        8 => [1.0, 1.0, 1.0],
        _ => return None,
    })
}

impl Reader {
    fn p(&self, de: usize) -> Option<&Vec<String>> {
        self.params.get(&de)
    }

    /// Number of the entity's own parameters (with the type number), for the entity types whose
    /// property pointers we read; None for other types.
    fn own_len(&self, de: usize) -> Option<usize> {
        let p = self.p(de)?;
        let n = |i: usize| cnt(pget(p, i)).min(p.len());
        let len = match self.etype(de) {
            128 => {
                let (k1, k2, m1, m2) = (n(1), n(2), n(3), n(4));
                let cvs = (k1 + 1).checked_mul(k2 + 1)?;
                (10 + k1 + m1 + 2 + k2 + m2 + 2).checked_add(cvs.checked_mul(4)?)?.checked_add(4)?
            }
            126 => {
                let (k, m) = (n(1), n(2));
                12 + k + m + 2 + (k + 1) * 4
            }
            144 => 5 + n(3),
            510 => 4 + n(2),
            514 => 2 + n(1).checked_mul(2)?,
            186 => 4 + n(3).checked_mul(2)?,
            402 | 102 => 2 + n(1),
            110 => 7,
            100 => 8,
            _ => return None,
        };
        (len <= p.len()).then_some(len)
    }

    /// Property pointers after the entity's own parameters (NA back pointers, then NP properties).
    fn props(&self, de: usize) -> Vec<usize> {
        let (Some(len), Some(p)) = (self.own_len(de), self.p(de)) else { return vec![] };
        let na = cnt(pget(p, len)).min(p.len());
        let at = len + 1 + na;
        let np = cnt(pget(p, at)).min(p.len());
        (0..np).map(|k| cnt(pget(p, at + 1 + k))).filter(|&d| d > 0).collect()
    }

    /// Name property (406 form 15) of an entity.
    fn name_prop(&self, de: usize) -> Option<String> {
        self.props(de).into_iter().find_map(|q| {
            let d = self.dirs.get(&q)?;
            if d.etype != 406 || d.form != 15 {
                return None;
            }
            let t = str_param(pget(self.p(q)?, 2));
            (!t.is_empty()).then_some(t)
        })
    }

    /// Alias' object name: the 406 form 15 name, else the DE label.
    fn name(&self, de: usize) -> Option<String> {
        self.name_prop(de).or_else(|| self.dirs.get(&de).map(|d| d.label.clone()).filter(|l| !l.is_empty()))
    }

    fn color(&self, de: usize) -> Option<[f64; 3]> {
        let c = self.dirs.get(&de)?.color;
        if c < 0 {
            let p = self.p(c.unsigned_abs() as usize)?;
            Some([num(pget(p, 1)) / 100.0, num(pget(p, 2)) / 100.0, num(pget(p, 3)) / 100.0])
        } else {
            standard_color(c)
        }
    }

    fn meta(&self, de: usize) -> EntityMeta {
        let d = &self.dirs[&de];
        EntityMeta { de, level: d.level, hidden: d.status.starts_with("01"), color: self.color(de) }
    }

    /// Members of a 402 group, nested groups flattened (depth-limited, as Alias flattens them).
    fn group_members(&self, de: usize, depth: usize, out: &mut Vec<usize>) {
        let Some(p) = self.p(de) else { return };
        if depth > 16 {
            return;
        }
        let n = cnt(pget(p, 1)).min(p.len());
        for k in 0..n {
            let m = cnt(pget(p, 2 + k));
            if self.etype(m) == 402 {
                self.group_members(m, depth + 1, out);
            } else if m > 0 && !out.contains(&m) {
                out.push(m);
            }
        }
    }
    fn etype(&self, de: usize) -> i64 {
        self.dirs.get(&de).map(|d| d.etype).unwrap_or(0)
    }

    fn transform(&self, de: usize, depth: usize) -> Xf {
        let Some(d) = self.dirs.get(&de) else { return Xf::ident() };
        if d.transform == 0 || depth > 8 {
            return Xf::ident();
        }
        let Some(p) = self.p(d.transform) else { return Xf::ident() };
        if p.len() < 13 {
            return Xf::ident();
        }
        let v: Vec<f64> = p[1..13].iter().map(|s| num(s)).collect();
        let me = Xf {
            r: [[v[0], v[1], v[2]], [v[4], v[5], v[6]], [v[8], v[9], v[10]]],
            t: [v[3], v[7], v[11]],
        };
        me.then(&self.transform(d.transform, depth + 1))
    }

    fn surface(&self, de: usize) -> Result<NurbsSurface, Error> {
        let p = self.p(de).ok_or_else(|| Error::Invalid(format!("entity {de} missing")))?;
        if self.etype(de) != 128 {
            return Err(Error::Invalid(format!("surface type {} is not supported (only 128)", self.etype(de))));
        }
        let (k1, k2, m1, m2) = (cnt(pget(p, 1)), cnt(pget(p, 2)), cnt(pget(p, 3)), cnt(pget(p, 4)));
        let nu = k1.checked_add(1).ok_or_else(bad_params)?;
        let nv = k2.checked_add(1).ok_or_else(bad_params)?;
        let nku = nu.checked_add(m1).and_then(|x| x.checked_add(1)).ok_or_else(bad_params)?;
        let nkv = nv.checked_add(m2).and_then(|x| x.checked_add(1)).ok_or_else(bad_params)?;
        let np = nu.checked_mul(nv).ok_or_else(bad_params)?;
        // every value the loops below read must exist, checked before anything is allocated
        let total = np
            .checked_mul(4)
            .and_then(|x| x.checked_add(nku))
            .and_then(|x| x.checked_add(nkv))
            .and_then(|x| x.checked_add(10))
            .ok_or_else(bad_params)?;
        if total > p.len() {
            return Err(bad_params());
        }
        let mut i = 10;
        let ku: Vec<f64> = (0..nku).map(|k| num(&p[i + k])).collect();
        i += nku;
        let kv: Vec<f64> = (0..nkv).map(|k| num(&p[i + k])).collect();
        i += nkv;
        let wts: Vec<f64> = (0..np).map(|k| num(&p[i + k])).collect();
        i += np;
        let xf = self.transform(de, 0);
        let mut pts = vec![Vec3::ZERO; nu * nv];
        let mut ww = vec![1.0; nu * nv];
        for j in 0..nv {
            for ii in 0..nu {
                let k = j * nu + ii; // file order: u fastest
                let q = Vec3::new(num(&p[i + 3 * k]), num(&p[i + 3 * k + 1]), num(&p[i + 3 * k + 2]));
                pts[ii * nv + j] = xf.apply(q);
                ww[ii * nv + j] = wts[k];
            }
        }
        let rational = ww.iter().any(|w| (w - ww[0]).abs() > 1e-12 * ww[0].abs());
        NurbsSurface::new(m1, m2, ku, kv, nu, nv, pts, if rational { Some(ww) } else { None })
    }

    /// A curve as one or more NURBS pieces (composites are split), with the entity's transform.
    fn curve_pieces(&self, de: usize, model_space: bool, depth: usize) -> Result<Vec<NurbsCurve>, Error> {
        if depth > 16 {
            return Err(Error::Invalid("curve nesting too deep".into()));
        }
        let p = self.p(de).ok_or_else(|| Error::Invalid(format!("entity {de} missing")))?;
        let xf = if model_space { self.transform(de, 0) } else { Xf::ident() };
        match self.etype(de) {
            126 => {
                let k = cnt(pget(p, 1));
                let m = cnt(pget(p, 2));
                let n = k.checked_add(1).ok_or_else(bad_params)?;
                let total = n.checked_mul(5).and_then(|x| x.checked_add(m)).and_then(|x| x.checked_add(10)).ok_or_else(bad_params)?;
                if total > p.len() {
                    return Err(bad_params());
                }
                let mut i = 7;
                let knots: Vec<f64> = (0..n + m + 1).map(|j| num(&p[i + j])).collect();
                i += n + m + 1;
                let w: Vec<f64> = (0..n).map(|j| num(&p[i + j])).collect();
                i += n;
                let pts: Vec<Vec3> =
                    (0..n).map(|j| xf.apply(Vec3::new(num(&p[i + 3 * j]), num(&p[i + 3 * j + 1]), num(&p[i + 3 * j + 2])))).collect();
                i += 3 * n;
                let (v0, v1) = (num(&p[i]), num(&p[i + 1]));
                let rational = w.iter().any(|x| (x - w[0]).abs() > 1e-12 * w[0].abs());
                let c = NurbsCurve::new(m, knots, pts, if rational { Some(w) } else { None })?;
                Ok(vec![trim_curve_domain(&c, v0, v1)])
            }
            110 => {
                let a = xf.apply(Vec3::new(num(pget(p, 1)), num(pget(p, 2)), num(pget(p, 3))));
                let b = xf.apply(Vec3::new(num(pget(p, 4)), num(pget(p, 5)), num(pget(p, 6))));
                Ok(vec![NurbsCurve::new(1, vec![0.0, 0.0, 1.0, 1.0], vec![a, b], None)?])
            }
            100 => {
                // arc in a plane z = ZT: centre (x1,y1), start (x2,y2), end (x3,y3), counter-clockwise
                let zt = num(pget(p, 1));
                let (cx, cy) = (num(pget(p, 2)), num(pget(p, 3)));
                let (sx, sy) = (num(pget(p, 4)), num(pget(p, 5)));
                let (ex, ey) = (num(pget(p, 6)), num(pget(p, 7)));
                let r = ((sx - cx).powi(2) + (sy - cy).powi(2)).sqrt();
                let a0 = (sy - cy).atan2(sx - cx);
                let mut a1 = (ey - cy).atan2(ex - cx);
                if a1 <= a0 + 1e-12 {
                    a1 += 2.0 * std::f64::consts::PI;
                }
                let n = 64;
                let pts: Vec<Vec3> = (0..=n)
                    .map(|k| {
                        let a = a0 + (a1 - a0) * k as f64 / n as f64;
                        xf.apply(Vec3::new(cx + r * a.cos(), cy + r * a.sin(), zt))
                    })
                    .collect();
                let mut knots = vec![0.0; 2];
                knots.extend((1..n).map(|k| k as f64));
                knots.extend([n as f64, n as f64]);
                Ok(vec![NurbsCurve::new(1, knots, pts, None)?])
            }
            102 => {
                let n = cnt(pget(p, 1));
                if n > p.len() {
                    return Err(bad_params());
                }
                let mut out = Vec::new();
                for k in 0..n {
                    let sub = cnt(pget(p, 2 + k));
                    out.extend(self.curve_pieces(sub, model_space, depth + 1)?);
                }
                Ok(out)
            }
            t => Err(Error::Invalid(format!("curve type {t} is not supported"))),
        }
    }

    /// Trim loop in (u, v) from a 142 curve on surface.
    fn loop_uv(&self, de142: usize, surf: &NurbsSurface) -> Result<Vec<(f64, f64)>, Error> {
        let p = self.p(de142).ok_or_else(|| Error::Invalid("trim curve missing".into()))?;
        if self.etype(de142) != 142 {
            return Err(Error::Invalid("trim boundary is not a curve on surface (142)".into()));
        }
        let bptr = cnt(pget(p, 3));
        let cptr = cnt(pget(p, 4));
        let mut uv: Vec<(f64, f64)> = Vec::new();
        if bptr != 0 && self.dirs.contains_key(&bptr) {
            for c in self.curve_pieces(bptr, false, 0)? {
                for q in c.polyline(uv_samples(&c)) {
                    push_unique(&mut uv, (q.x, q.y));
                }
            }
        } else if cptr != 0 {
            let mut guess = None;
            for c in self.curve_pieces(cptr, true, 0)? {
                for q in c.polyline(24) {
                    let (u, v) = project_uv(surf, q, guess);
                    guess = Some((u, v));
                    push_unique(&mut uv, (u, v));
                }
            }
        } else {
            return Err(Error::Invalid("trim curve without geometry".into()));
        }
        Ok(uv)
    }
}

impl Reader {
    /// Model-space curve of edge `ndx` (1-based) of an edge list (504).
    fn edge_curve(&self, list: usize, ndx: usize) -> Result<usize, Error> {
        let p = self.p(list).ok_or_else(|| Error::Invalid("edge list missing".into()))?;
        if self.etype(list) != 504 {
            return Err(Error::Invalid("loop edge is not an edge list (504)".into()));
        }
        let n = cnt(pget(p, 1));
        if ndx == 0 || ndx > n {
            return Err(bad_params());
        }
        Ok(cnt(pget(p, 2 + 5 * (ndx - 1))))
    }

    /// A B-rep loop (508) as a closed (u, v) polyline: the edge uses in order, each from its
    /// parameter-space curves (they run along the edge's model curve, reversed when the use's
    /// orientation flag is 0), else from the model curve projected onto the surface.
    fn brep_loop(&self, de: usize, surf: &NurbsSurface) -> Result<Vec<(f64, f64)>, Error> {
        let p = self.p(de).ok_or_else(|| Error::Invalid("loop missing".into()))?;
        if self.etype(de) != 508 {
            return Err(Error::Invalid("face boundary is not a loop (508)".into()));
        }
        let n = cnt(pget(p, 1)).min(p.len());
        let mut idx = 2;
        let mut out: Vec<(f64, f64)> = Vec::new();
        for _ in 0..n {
            if idx + 5 > p.len() {
                return Err(bad_params());
            }
            let typ = int(pget(p, idx));
            let edge = cnt(pget(p, idx + 1));
            let ndx = cnt(pget(p, idx + 2));
            let forward = int(pget(p, idx + 3)) != 0;
            let k = cnt(pget(p, idx + 4)).min(p.len());
            idx += 5;
            let psc: Vec<usize> = (0..k).map(|j| cnt(pget(p, idx + 2 * j + 1))).collect();
            idx += 2 * k;
            if typ != 0 && psc.is_empty() {
                continue; // a vertex use (a pole) adds no boundary unless it has a (u, v) curve
            }
            let mut pts: Vec<(f64, f64)> = Vec::new();
            if !psc.is_empty() {
                for c in psc {
                    for piece in self.curve_pieces(c, false, 0)? {
                        pts.extend(piece.polyline(uv_samples(&piece)).into_iter().map(|q| (q.x, q.y)));
                    }
                }
            } else {
                let curv = self.edge_curve(edge, ndx)?;
                let mut guess = None;
                for piece in self.curve_pieces(curv, true, 0)? {
                    for q in piece.polyline(24) {
                        let uv = project_uv(surf, q, guess);
                        guess = Some(uv);
                        pts.push(uv);
                    }
                }
            }
            if !forward {
                pts.reverse();
            }
            for q in pts {
                push_unique(&mut out, q);
            }
        }
        Ok(out)
    }

    /// A B-rep face (510): its surface's DE, the surface and its loops (outer first; the natural
    /// boundary when the file names no outer loop), and whether that outer loop is the natural boundary.
    #[allow(clippy::type_complexity)]
    fn brep_face(&self, de: usize) -> Result<(usize, NurbsSurface, Vec<Vec<(f64, f64)>>, bool), Error> {
        let p = self.p(de).ok_or_else(|| Error::Invalid("face missing".into()))?;
        let sptr = cnt(pget(p, 1));
        let n = cnt(pget(p, 2)).min(p.len());
        let has_outer = int(pget(p, 3)) != 0;
        let surf = self.surface(sptr)?;
        let mut loops = Vec::new();
        if !has_outer {
            loops.push(natural_loop(&surf));
        }
        for k in 0..n {
            let l = self.brep_loop(cnt(pget(p, 4 + k)), &surf)?;
            if l.len() >= 3 {
                loops.push(l);
            }
        }
        if loops.is_empty() {
            loops.push(natural_loop(&surf));
        }
        let natural = !has_outer && loops.len() == 1;
        Ok((sptr, surf, loops, natural))
    }
}

fn push_unique(v: &mut Vec<(f64, f64)>, p: (f64, f64)) {
    if let Some(l) = v.last() {
        if (l.0 - p.0).abs() < 1e-14 && (l.1 - p.1).abs() < 1e-14 {
            return;
        }
    }
    v.push(p);
}

fn trim_curve_domain(c: &NurbsCurve, v0: f64, v1: f64) -> NurbsCurve {
    let (a, b) = c.domain();
    if v1 > v0 && (v0 > a + 1e-12 || v1 < b - 1e-12) {
        // resample the used part as a dense polyline-like NURBS of the same degree is overkill:
        // keep the curve and let sampling use the full domain only when it equals [v0, v1]
        let n = 32 * c.span_count().max(1);
        let pts: Vec<Vec3> = (0..=n).map(|k| c.point(v0 + (v1 - v0) * k as f64 / n as f64)).collect();
        let mut knots = vec![0.0; 2];
        knots.extend((1..n).map(|k| k as f64));
        knots.extend([n as f64, n as f64]);
        if let Ok(l) = NurbsCurve::new(1, knots, pts, None) {
            return l;
        }
    }
    c.clone()
}

/// (u, v) of the point on the surface closest to q (Newton, from a grid or the previous guess).
pub fn project_uv(s: &NurbsSurface, q: Vec3, guess: Option<(f64, f64)>) -> (f64, f64) {
    let (u0, u1) = s.domain_u();
    let (v0, v1) = s.domain_v();
    let (mut u, mut v) = match guess {
        Some(g) => g,
        None => {
            let mut best = (u0, v0, f64::MAX);
            for i in 0..=24 {
                for j in 0..=24 {
                    let uu = u0 + (u1 - u0) * i as f64 / 24.0;
                    let vv = v0 + (v1 - v0) * j as f64 / 24.0;
                    let d = s.point(uu, vv).distance(q);
                    if d < best.2 {
                        best = (uu, vv, d);
                    }
                }
            }
            (best.0, best.1)
        }
    };
    for _ in 0..30 {
        let d = s.derivatives(u, v, 2);
        let r = d[0][0] - q;
        let (su, sv) = (d[1][0], d[0][1]);
        let (suu, suv, svv) = (d[2][0], d[1][1], d[0][2]);
        let f = r.dot(su);
        let g = r.dot(sv);
        let a = su.dot(su) + r.dot(suu);
        let b = su.dot(sv) + r.dot(suv);
        let c = sv.dot(sv) + r.dot(svv);
        let det = a * c - b * b;
        if det.abs() < 1e-300 {
            break;
        }
        let du = (c * f - b * g) / det;
        let dv = (a * g - b * f) / det;
        u = (u - du).clamp(u0, u1);
        v = (v - dv).clamp(v0, v1);
        if du.abs() < 1e-14 * (u1 - u0) && dv.abs() < 1e-14 * (v1 - v0) {
            break;
        }
    }
    (u, v)
}

/// Read an IGES file's text.
pub fn read_iges(text: &str) -> Result<IgesModel, Error> {
    let mut s_lines = Vec::new();
    let mut g = String::new();
    let mut d_lines: Vec<String> = Vec::new();
    let mut p_lines: Vec<(usize, String)> = Vec::new();
    for raw in text.lines() {
        let line = raw.trim_end_matches(['\r', '\n']);
        // IGES is ASCII; one '?' per non-ASCII char keeps the columns and the byte slicing below on boundaries
        let ascii: String;
        let line = if line.is_ascii() {
            line
        } else {
            ascii = line.chars().map(|c| if c.is_ascii() { c } else { '?' }).collect();
            ascii.as_str()
        };
        if line.len() < 73 {
            continue;
        }
        let sec = line.as_bytes()[72] as char;
        match sec {
            'S' => s_lines.push(line[..72].to_string()),
            'G' => g.push_str(&line[..72]),
            'D' => d_lines.push(line[..72].to_string()),
            'P' => {
                let de: usize = line[64..72].trim().parse().unwrap_or(0);
                p_lines.push((de, line[..64].to_string()));
            }
            _ => {}
        }
    }
    if d_lines.is_empty() {
        return Err(Error::Invalid("not an IGES file (no directory section)".into()));
    }
    // global section: delimiters
    let gt = g.trim_start();
    let (pdelim, rdelim) = {
        let mut pd = ',';
        let mut rd = ';';
        if gt.starts_with("1H") && gt.len() >= 3 {
            pd = gt.as_bytes()[2] as char;
            let rest = &gt[3..];
            let rest = rest.trim_start_matches(pd).trim_start();
            if rest.starts_with("1H") && rest.len() >= 3 {
                rd = rest.as_bytes()[2] as char;
            }
        }
        (pd, rd)
    };
    let gp = parse_params(&g, pdelim, rdelim);
    let unit_flag = gp.get(13).map(|s| int(s)).unwrap_or(2);
    let unit_mm = iges_unit_mm(unit_flag, gp.get(14).map(|s| s.as_str()).unwrap_or(""));
    let mut dirs = HashMap::new();
    for k in (0..d_lines.len().saturating_sub(1)).step_by(2) {
        let (a, b) = (&d_lines[k], &d_lines[k + 1]);
        let de = k + 1;
        dirs.insert(
            de,
            Dir {
                etype: int(field(a, 0)),
                pdata: int(field(a, 1)) as usize,
                transform: int(field(a, 6)).max(0) as usize,
                level: int(field(a, 4)).max(0),
                status: {
                    let raw = if a.len() >= 72 { &a[64..72] } else { "" };
                    format!("{:0>8}", raw.trim()).replace(' ', "0")
                },
                form: int(field(b, 4)),
                label: field(b, 7).to_string(),
                color: int(field(b, 2)),
            },
        );
    }
    let mut ptext: HashMap<usize, String> = HashMap::new();
    for (de, t) in p_lines {
        ptext.entry(de).or_default().push_str(&t);
    }
    let mut params = HashMap::new();
    for (de, t) in &ptext {
        params.insert(*de, parse_params(t, pdelim, rdelim));
    }
    let _ = &s_lines;
    let mut rd = Reader { dirs, params, warnings: Vec::new() };
    let mut used: std::collections::HashSet<usize> = std::collections::HashSet::new();
    let mut faces = Vec::new();
    let mut base_of: HashMap<usize, usize> = HashMap::new(); // 128 under a 144 -> the 144
    let mut keys: Vec<usize> = rd.dirs.keys().copied().collect();
    keys.sort();
    for &de in &keys {
        let d = &rd.dirs[&de];
        if d.etype == 144 {
            let p = rd.p(de).cloned().unwrap_or_default();
            let pts = cnt(pget(&p, 1));
            let n1 = int(pget(&p, 2));
            let n2 = cnt(pget(&p, 3)).min(p.len());
            let pto = cnt(pget(&p, 4));
            used.insert(pts);
            let surf = match rd.surface(pts) {
                Ok(s) => s,
                Err(e) => {
                    rd.warnings.push(format!("trimmed surface {de}: {e}"));
                    continue;
                }
            };
            let mut loops = Vec::new();
            let natural = n1 == 0;
            if natural {
                loops.push(natural_loop(&surf));
            } else {
                match rd.loop_uv(pto, &surf) {
                    Ok(l) => loops.push(l),
                    Err(e) => {
                        rd.warnings.push(format!("trimmed surface {de}: {e}; using the natural boundary"));
                        loops.push(natural_loop(&surf));
                    }
                }
                used.insert(pto);
            }
            for k in 0..n2 {
                let pti = cnt(pget(&p, 5 + k));
                used.insert(pti);
                match rd.loop_uv(pti, &surf) {
                    Ok(l) => loops.push(l),
                    Err(e) => rd.warnings.push(format!("trimmed surface {de}, hole {k}: {e}")),
                }
            }
            let label = rd
                .name_prop(de)
                .or_else(|| rd.name_prop(pts))
                .or_else(|| rd.name(de))
                .or_else(|| rd.name(pts))
                .unwrap_or_else(|| format!("face{de}"));
            let mut meta = rd.meta(de);
            if meta.level == 0 {
                meta.level = rd.dirs.get(&pts).map_or(0, |b| b.level);
            }
            meta.color = meta.color.or_else(|| rd.color(pts));
            base_of.insert(pts, de);
            faces.push(ImportedFace { label, surface: surf, loops, natural, color: meta.color, meta });
        }
    }
    // B-rep: faces turned round by their shell (514 orientation flag 0) come back turned round
    let mut turned: std::collections::HashSet<usize> = std::collections::HashSet::new();
    for &de in &keys {
        if rd.etype(de) == 514 {
            let p = rd.p(de).cloned().unwrap_or_default();
            let n = cnt(pget(&p, 1)).min(p.len());
            for k in 0..n {
                if int(pget(&p, 3 + 2 * k)) == 0 {
                    turned.insert(cnt(pget(&p, 2 + 2 * k)));
                }
            }
        }
    }
    let mut brep_faces: std::collections::HashSet<usize> = std::collections::HashSet::new();
    for &de in &keys {
        match rd.etype(de) {
            504 => {
                // the edges' model curves belong to the B-rep, not to the free curves
                let p = rd.p(de).cloned().unwrap_or_default();
                let n = cnt(pget(&p, 1)).min(p.len());
                for k in 0..n {
                    used.insert(cnt(pget(&p, 2 + 5 * k)));
                }
            }
            508 => {
                let p = rd.p(de).cloned().unwrap_or_default();
                let n = cnt(pget(&p, 1)).min(p.len());
                let mut idx = 2;
                for _ in 0..n {
                    let k = cnt(pget(&p, idx + 4)).min(p.len());
                    for j in 0..k {
                        used.insert(cnt(pget(&p, idx + 5 + 2 * j + 1)));
                    }
                    idx += 5 + 2 * k;
                    if idx > p.len() {
                        break;
                    }
                }
            }
            _ => {}
        }
    }
    for &de in &keys {
        if rd.etype(de) != 510 {
            continue;
        }
        match rd.brep_face(de) {
            Ok((sptr, mut surf, mut loops, natural)) => {
                used.insert(sptr);
                if turned.contains(&de) {
                    // reversed_u mirrors u over the whole knot range
                    let (u0, u1) = (surf.knots_u[0], surf.knots_u[surf.knots_u.len() - 1]);
                    surf = surf.reversed_u();
                    for l in loops.iter_mut() {
                        for q in l.iter_mut() {
                            q.0 = u0 + u1 - q.0;
                        }
                    }
                }
                let label = rd
                    .name_prop(de)
                    .or_else(|| rd.name_prop(sptr))
                    .or_else(|| rd.name(de))
                    .or_else(|| rd.name(sptr))
                    .unwrap_or_else(|| format!("face{de}"));
                let mut meta = rd.meta(de);
                if meta.level == 0 {
                    meta.level = rd.dirs.get(&sptr).map_or(0, |b| b.level);
                }
                meta.color = meta.color.or_else(|| rd.color(sptr));
                base_of.insert(sptr, de);
                brep_faces.insert(de);
                faces.push(ImportedFace { label, surface: surf, loops, natural, color: meta.color, meta });
            }
            Err(e) => rd.warnings.push(format!("B-rep face {de}: {e}")),
        }
    }
    // shells: named by the solid (186) around them, else by themselves
    let mut solid_of: HashMap<usize, usize> = HashMap::new();
    for &de in &keys {
        if rd.etype(de) == 186 {
            let p = rd.p(de).cloned().unwrap_or_default();
            solid_of.insert(cnt(pget(&p, 1)), de);
            let nv = cnt(pget(&p, 3)).min(p.len());
            for k in 0..nv {
                solid_of.entry(cnt(pget(&p, 4 + 2 * k))).or_insert(de);
            }
        }
    }
    let mut shells = Vec::new();
    let mut shell_of: HashMap<usize, Vec<usize>> = HashMap::new(); // 514 / 186 DE -> its faces
    for &de in &keys {
        if rd.etype(de) != 514 {
            continue;
        }
        let p = rd.p(de).cloned().unwrap_or_default();
        let n = cnt(pget(&p, 1)).min(p.len());
        let members: Vec<usize> = (0..n).map(|k| cnt(pget(&p, 2 + 2 * k))).filter(|f| brep_faces.contains(f)).collect();
        if members.is_empty() {
            continue;
        }
        let solid = solid_of.get(&de).copied();
        let name = solid
            .and_then(|s| rd.name_prop(s))
            .or_else(|| rd.name_prop(de))
            .or_else(|| solid.and_then(|s| rd.name(s)))
            .or_else(|| rd.name(de))
            .unwrap_or_else(|| format!("shell{de}"));
        shell_of.insert(de, members.clone());
        if let Some(s) = solid {
            shell_of.entry(s).or_default().extend(members.iter().copied());
        }
        shells.push((name, members));
    }
    // untrimmed surfaces not used by a 144, and independent (status: not subordinate)
    let mut curves = Vec::new();
    for &de in &keys {
        let d = &rd.dirs[&de];
        let dependent = d.status.len() == 8 && &d.status[2..4] != "00";
        if used.contains(&de) || dependent {
            continue;
        }
        if d.etype == 128 {
            match rd.surface(de) {
                Ok(s) => {
                    let label = rd.name(de).unwrap_or_else(|| format!("srf{de}"));
                    let lp = natural_loop(&s);
                    let meta = rd.meta(de);
                    faces.push(ImportedFace { label, surface: s, loops: vec![lp], natural: true, color: meta.color, meta });
                }
                Err(e) => rd.warnings.push(format!("surface {de}: {e}")),
            }
        } else if d.etype == 126 || d.etype == 110 {
            if let Ok(mut pcs) = rd.curve_pieces(de, true, 0) {
                if let Some(c) = pcs.pop() {
                    let label = rd.name(de).unwrap_or_else(|| format!("crv{de}"));
                    curves.push(ImportedCurve { label, curve: c, meta: rd.meta(de) });
                }
            }
        }
    }
    // structure: groups (outermost only, nested ones flattened, as Alias) and level names
    let mut nested = std::collections::HashSet::new();
    for &de in &keys {
        if rd.etype(de) == 402 {
            let p = rd.p(de).cloned().unwrap_or_default();
            let n = cnt(pget(&p, 1)).min(p.len());
            nested.extend((0..n).map(|k| cnt(pget(&p, 2 + k))).filter(|&m| m != de && rd.etype(m) == 402));
        }
    }
    let mut groups = Vec::new();
    for &de in &keys {
        let d = &rd.dirs[&de];
        if d.etype != 402 || !matches!(d.form, 1 | 7 | 14 | 15) || nested.contains(&de) {
            continue;
        }
        let mut members = Vec::new();
        rd.group_members(de, 0, &mut members);
        let members: Vec<usize> = members
            .into_iter()
            .flat_map(|m| shell_of.get(&m).cloned().unwrap_or_else(|| vec![base_of.get(&m).copied().unwrap_or(m)]))
            .collect();
        groups.push((rd.name(de).unwrap_or_else(|| format!("group{de}")), members));
    }
    let mut level_names: Vec<(i64, String)> = Vec::new();
    for &de in &keys {
        let d = &rd.dirs[&de];
        if d.etype == 406 && d.form == 3 && d.level > 0 && !level_names.iter().any(|(l, _)| *l == d.level) {
            let p = rd.p(de).cloned().unwrap_or_default();
            let name = p.iter().skip(2).find(|v| v.starts_with('\u{0}')).map(|v| str_param(v)).filter(|t| !t.is_empty());
            if let Some(t) = name {
                level_names.push((d.level, t));
            }
        }
    }
    let mut m = IgesModel { faces, curves, unit_mm, warnings: rd.warnings, groups, level_names, shells };
    sanitize(&mut m);
    Ok(m)
}

/// Largest coordinate (in file units) taken from a file: 1e9 (1000 km in mm) is far beyond any part, and
/// keeps every evaluation finite (sums of a few hundred terms of this size cannot overflow).
const MAX_COORD: f64 = 1e9;

fn surface_ok(s: &NurbsSurface) -> bool {
    let knots_ok = |k: &[f64]| k.iter().all(|x| x.is_finite() && x.abs() <= MAX_COORD) && k.windows(2).all(|w| w[0] <= w[1]);
    s.degree_u >= 1
        && s.degree_v >= 1
        && s.knots_u.len() == s.count_u + s.degree_u + 1
        && s.knots_v.len() == s.count_v + s.degree_v + 1
        && s.points.len() == s.count_u * s.count_v
        && knots_ok(&s.knots_u)
        && knots_ok(&s.knots_v)
        && s.knots_u[s.degree_u] < s.knots_u[s.count_u]
        && s.knots_v[s.degree_v] < s.knots_v[s.count_v]
        && s.points.iter().all(|p| [p.x, p.y, p.z].iter().all(|c| c.is_finite() && c.abs() <= MAX_COORD))
        && s.weights.as_ref().map_or(true, |w| {
            w.len() == s.points.len() && w.iter().all(|x| x.is_finite() && *x > 1e-9 && *x < 1e9)
        })
}

fn curve_ok(c: &NurbsCurve) -> bool {
    c.degree >= 1
        && c.knots.len() == c.points.len() + c.degree + 1
        && c.knots.iter().all(|x| x.is_finite() && x.abs() <= MAX_COORD)
        && c.knots.windows(2).all(|w| w[0] <= w[1])
        && c.knots[c.degree] < c.knots[c.points.len()]
        && c.points.iter().all(|p| [p.x, p.y, p.z].iter().all(|v| v.is_finite() && v.abs() <= MAX_COORD))
        && c.weights.as_ref().map_or(true, |w| {
            w.len() == c.points.len() && w.iter().all(|x| x.is_finite() && *x > 1e-9 && *x < 1e9)
        })
}

/// The last gate of both readers (IGES and STEP): faces and curves that are malformed (wrong counts,
/// non-finite or absurd numbers, trim loops that are not finite) are dropped with a warning, so the
/// code after the import only ever sees well-formed geometry. Files come from other people: this is
/// the safety boundary.
pub(crate) fn sanitize(m: &mut IgesModel) {
    let before = (m.faces.len(), m.curves.len());
    m.faces.retain(|f| {
        surface_ok(&f.surface) && f.loops.iter().flatten().all(|&(u, v)| u.is_finite() && v.is_finite())
    });
    m.curves.retain(|c| curve_ok(&c.curve));
    let (df, dc) = (before.0 - m.faces.len(), before.1 - m.curves.len());
    if df + dc > 0 {
        m.warnings.push(format!("{df} face(s) and {dc} curve(s) skipped: malformed data in the file"));
    }
    if !(m.unit_mm.is_finite() && m.unit_mm > 0.0) {
        m.warnings.push("invalid unit in the file; millimetres assumed".into());
        m.unit_mm = 1.0;
    }
}

/// Natural boundary of a surface as a closed (u, v) polyline.
/// Samples per span of a parameter-space trim curve: a polyline (degree 1) is its corners (24 points per span
/// only added points along straight lines: a 96-point loop came in with 2300 and made importing slow).
fn uv_samples(c: &NurbsCurve) -> usize {
    if c.degree == 1 { 1 } else { 24 }
}

pub fn natural_loop(s: &NurbsSurface) -> Vec<(f64, f64)> {
    let (u0, u1) = s.domain_u();
    let (v0, v1) = s.domain_v();
    let n = 32;
    let mut l = Vec::new();
    for k in 0..n {
        l.push((u0 + (u1 - u0) * k as f64 / n as f64, v0));
    }
    for k in 0..n {
        l.push((u1, v0 + (v1 - v0) * k as f64 / n as f64));
    }
    for k in 0..n {
        l.push((u1 - (u1 - u0) * k as f64 / n as f64, v1));
    }
    for k in 0..n {
        l.push((u0, v1 - (v1 - v0) * k as f64 / n as f64));
    }
    l
}
