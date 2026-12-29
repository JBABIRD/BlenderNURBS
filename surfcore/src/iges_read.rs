// SPDX-License-Identifier: Apache-2.0
//! IGES import: rational B-spline surfaces (128), surfaces of revolution (120) and tabulated
//! cylinders (122, both turned into exact NURBS), curves (126), trimmed surfaces (144), bounded surfaces (143, boundaries 141)
//! with their curves on surface (142), composite curves (102), lines (110), conic arcs (104), circular arcs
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

use std::collections::{BTreeMap, HashMap};

mod extra;
pub(crate) use extra::{crop_curve, crop_surface, join_exact};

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
    /// The colour's name: the 314 definition's name, or the standard colour's ("Red"); empty when the colour has
    /// none or comes from a B-rep face's surface.
    pub color_name: String,
}

/// One imported face.
#[derive(Clone)]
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
#[derive(Clone)]
pub struct ImportedCurve {
    pub label: String,
    pub curve: NurbsCurve,
    pub meta: EntityMeta,
}

/// A free-standing point (IGES 116 and copious data of points; STEP CARTESIAN_POINT in a geometric set).
#[derive(Clone)]
pub struct ImportedPoint {
    pub label: String,
    pub point: Vec3,
    pub meta: EntityMeta,
}

pub struct IgesModel {
    pub faces: Vec<ImportedFace>,
    pub curves: Vec<ImportedCurve>,
    pub points: Vec<ImportedPoint>,
    /// Model units in mm per file unit (1.0 for mm, 25.4 for inch, 1000 for m ...).
    pub unit_mm: f64,
    pub warnings: Vec<String>,
    /// Groups (402 forms 1, 7, 14, 15) as Alias reads them: name and member DE numbers (faces and
    /// curves); nested groups are flattened into the outermost one.
    pub groups: Vec<(String, Vec<usize>)>,
    /// Per group, the group it is in (subfigure instances nest; 402 groups are flattened: None).
    pub group_parents: Vec<Option<usize>>,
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
    unit_mm: f64,
    /// what was read with a reservation, by entity (found while reading on several threads)
    notes: std::sync::Mutex<BTreeMap<usize, String>>,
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
const STANDARD_COLOR_NAMES: [&str; 8] = ["Black", "Red", "Green", "Blue", "Yellow", "Magenta", "Cyan", "White"];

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
            143 => 4 + n(3),
            408 => 6,
            510 => 4 + n(2),
            514 => 2 + n(1).checked_mul(2)?,
            186 => 4 + n(3).checked_mul(2)?,
            402 | 102 => 2 + n(1),
            112 => n(4).checked_mul(13)?.checked_add(18)?,
            110 => 7,
            100 => 8,
            104 => 12,
            120 | 122 | 118 | 116 => 5,
            108 => 10,
            130 => 15,
            140 => 6,
            106 => match int(pget(p, 1)) {
                1 => n(2).checked_mul(2)?.checked_add(4)?,
                2 => n(2).checked_mul(3)?.checked_add(3)?,
                3 => n(2).checked_mul(6)?.checked_add(3)?,
                _ => return None,
            },
            114 => (n(3) + 1).checked_mul(n(4) + 1)?.checked_mul(48)?.checked_add(7 + n(3) + n(4))?,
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

    /// The name of an entity's own colour (see EntityMeta::color_name).
    fn color_name(&self, de: usize) -> String {
        let Some(d) = self.dirs.get(&de) else { return String::new() };
        if d.color < 0 {
            match self.p(d.color.unsigned_abs() as usize) {
                Some(p) => pget(p, 4).strip_prefix('\u{0}').unwrap_or("").to_string(),
                None => String::new(),
            }
        } else {
            STANDARD_COLOR_NAMES.get((d.color - 1).max(0) as usize).filter(|_| (1..=8).contains(&d.color)).unwrap_or(&"").to_string()
        }
    }

    fn meta(&self, de: usize) -> EntityMeta {
        let d = &self.dirs[&de];
        let color = self.color(de);
        let color_name = if color.is_some() { self.color_name(de) } else { String::new() };
        EntityMeta { de, level: d.level, hidden: d.status.starts_with("01"), color, color_name }
    }

    /// Subfigure definitions (308): their member DE numbers.
    fn subfigures(&self) -> HashMap<usize, Vec<usize>> {
        let mut out = HashMap::new();
        for (&de, d) in &self.dirs {
            if d.etype != 308 {
                continue;
            }
            let Some(p) = self.p(de) else { continue };
            let n = cnt(pget(p, 3)).min(p.len());
            out.insert(de, (0..n).map(|k| cnt(pget(p, 4 + k))).filter(|&m| m > 0 && m != de).collect());
        }
        out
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

    /// Something to tell the user about entity `de` (read, but not exactly).
    fn note(&self, de: usize, text: String) {
        if let Ok(mut n) = self.notes.lock() {
            n.insert(de, text);
        }
    }

    /// A free surface: its own part of its parameters (a 128 may use a part of its knots, a 120 or 122 a part of its
    /// curve's).
    fn surface(&self, de: usize) -> Result<NurbsSurface, Error> {
        let (s, map) = self.surface_mapped(de)?;
        Ok(match map.own {
            Some(r) => extra::crop_surface(&s, r),
            None => s,
        })
    }

    /// A surface as NURBS with the map from the file's parameters (those of its trim curves) to the NURBS'
    /// own: 128 as it is, 120 / 122 as exact NURBS.
    fn surface_mapped(&self, de: usize) -> Result<(NurbsSurface, UvMap), Error> {
        self.surface_window(de, None, 0)
    }

    /// `surface_mapped` with the angles to build a surface of revolution over (its trims' own range; also under an
    /// offset surface).
    fn surface_window(&self, de: usize, window: Option<(f64, f64)>, depth: usize) -> Result<(NurbsSurface, UvMap), Error> {
        match self.etype(de) {
            128 => {
                let s = self.surface128(de)?;
                let own = self.own_range128(de, &s);
                Ok((s, UvMap { own, ..Default::default() }))
            }
            120 => self.revolution(de, window),
            122 => self.tabulated(de),
            118 => Ok((self.ruled(de)?, UvMap::default())),
            114 => Ok((self.surface114(de)?, UvMap::default())),
            140 => self.offset140(de, window, depth),
            108 => Err(Error::Invalid("a plane (108) is bounded by its trim curves only".into())),
            t => Err(Error::Invalid(format!("surface type {t} is not supported (only 128, 120, 122, 118, 114, 140, 108)"))),
        }
    }

    /// The parameter range a 128 uses (U(0), U(1), V(0), V(1) after its CVs), where that is only a part of its knots.
    fn own_range128(&self, de: usize, s: &NurbsSurface) -> Option<[f64; 4]> {
        let p = self.p(de)?;
        let at = 10 + s.knots_u.len() + s.knots_v.len() + 4 * s.points.len();
        let r: Vec<f64> = (0..4).map(|k| num(pget(p, at + k))).collect();
        let part = |(d0, d1): (f64, f64), a: f64, b: f64| {
            let e = 1e-6 * (d1 - d0);
            b - a > e && a >= d0 - e && b <= d1 + e && (a > d0 + e || b < d1 - e)
        };
        let (pu, pv) = (part(s.domain_u(), r[0], r[1]), part(s.domain_v(), r[2], r[3]));
        if !pu && !pv {
            return None;
        }
        let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
        let (a, b) = if pu { (r[0], r[1]) } else { (u0, u1) };
        let (c, d) = if pv { (r[2], r[3]) } else { (v0, v1) };
        Some([a, b, c, d])
    }

    fn surface128(&self, de: usize) -> Result<NurbsSurface, Error> {
        let p = self.p(de).ok_or_else(|| Error::Invalid(format!("entity {de} missing")))?;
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
            112 => Ok(vec![spline112(p, &xf)?]),
            106 => Ok(vec![self.polyline106(de)?]),
            130 => Ok(vec![self.offset130(de, 0)?]),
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
            104 => Ok(vec![self.conic(de, xf)?.0]),
            102 => {
                let n = cnt(pget(p, 1));
                if n > p.len() {
                    return Err(bad_params());
                }
                let mut out = Vec::new();
                for k in 0..n {
                    let sub = cnt(pget(p, 2 + k));
                    if matches!(self.etype(sub), 116 | 132) {
                        continue; // a point between two curves
                    }
                    out.extend(self.curve_pieces(sub, model_space, depth + 1)?);
                    if out.len() > 1_000_000 {
                        return Err(bad_params());
                    }
                }
                if self.dirs.get(&de).map_or(false, |d| d.transform != 0) && model_space {
                    out.iter_mut().for_each(|c| c.points.iter_mut().for_each(|q| *q = xf.apply(*q)));
                }
                Ok(out)
            }
            t => Err(Error::Invalid(format!("curve type {t} is not supported"))),
        }
    }

    /// Trim loop in (u, v) from a 142 curve on surface.
    /// A trim loop in the file's parameter space (the 142's parameter-space curve), None when the 142 has
    /// only a model-space curve.
    fn loop_file(&self, de142: usize) -> Result<Option<Vec<(f64, f64)>>, Error> {
        if self.etype(de142) == 141 {
            return self.boundary_file(de142);
        }
        let p = self.p(de142).ok_or_else(|| Error::Invalid("trim curve missing".into()))?;
        if self.etype(de142) != 142 {
            return Err(Error::Invalid("trim boundary is not a curve on surface (142)".into()));
        }
        let bptr = cnt(pget(p, 3));
        if bptr == 0 || !self.dirs.contains_key(&bptr) {
            return Ok(None);
        }
        let mut raw: Vec<(f64, f64)> = Vec::new();
        for c in self.curve_pieces(bptr, false, 0)? {
            for q in c.polyline(uv_samples(&c)) {
                push_unique(&mut raw, (q.x, q.y));
            }
        }
        Ok(Some(raw))
    }

    /// A loop from `loop_file` (`raw`, file parameters) in the NURBS' parameters, or the 142's model-space
    /// curve projected onto the surface when it has no parameter-space curve.
    fn loop_uv(&self, de142: usize, raw: Option<Vec<(f64, f64)>>, surf: &NurbsSurface, map: &UvMap) -> Result<Vec<(f64, f64)>, Error> {
        if raw.is_none() && self.etype(de142) == 141 {
            return self.boundary_projected(de142, surf);
        }
        if let Some(raw) = raw {
            if map.is_identity() {
                return Ok(raw);
            }
            let mut uv = Vec::with_capacity(raw.len());
            for q in map.dense(&raw) {
                push_unique(&mut uv, map.apply(q));
            }
            return Ok(uv);
        }
        let p = self.p(de142).ok_or_else(|| Error::Invalid("trim curve missing".into()))?;
        let cptr = cnt(pget(p, 4));
        let mut uv: Vec<(f64, f64)> = Vec::new();
        if cptr != 0 {
            let proj = Projector::new(surf);
            let mut guess = None;
            for c in self.curve_pieces(cptr, true, 0)? {
                for q in c.polyline(24) {
                    let (u, v) = proj.project(q, guess);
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
    /// A curve that stands by itself, as one exact curve (a B-spline using a part of its knots: that part).
    fn free_curve(&self, de: usize) -> Result<NurbsCurve, Error> {
        match self.exact_curve(de) {
            Ok((c, map, r)) if self.etype(de) == 126 => Ok(extra::crop_curve(&c, map.apply(r.0), map.apply(r.1))),
            Ok((c, _, _)) => Ok(c),
            // (hyperbolas and parabolas have no angle to map)
            Err(_) if self.etype(de) == 104 => Ok(self.conic(de, self.transform(de, 0))?.0),
            Err(e) => Err(e),
        }
    }

    /// The curves of a boundary (141) in order: (model-space curve, reversed, parameter-space curves).
    /// Parameters: type, preferred representation, surface, N, then per curve: model curve, sense (2: reversed),
    /// K and K parameter-space curves.
    fn boundary_curves(&self, de: usize) -> Result<Vec<(usize, bool, Vec<usize>)>, Error> {
        let p = self.p(de).ok_or_else(|| Error::Invalid("boundary missing".into()))?;
        let n = cnt(pget(p, 4)).min(p.len());
        let mut out = Vec::with_capacity(n);
        let mut i = 5;
        for _ in 0..n {
            if i + 3 > p.len() + 1 {
                return Err(bad_params());
            }
            let crv = cnt(pget(p, i));
            let reversed = int(pget(p, i + 1)) == 2;
            let k = cnt(pget(p, i + 2)).min(p.len());
            let psc: Vec<usize> = (0..k).map(|j| cnt(pget(p, i + 3 + j))).filter(|&c| c != 0).collect();
            i += 3 + k;
            out.push((crv, reversed, psc));
        }
        if out.is_empty() {
            return Err(Error::Invalid("boundary without curves".into()));
        }
        Ok(out)
    }

    /// A boundary (141) in the file's parameter space when every curve has its parameter-space curve, else None
    /// (then projected, see boundary_projected).
    fn boundary_file(&self, de: usize) -> Result<Option<Vec<(f64, f64)>>, Error> {
        let mut raw: Vec<(f64, f64)> = Vec::new();
        for (_, reversed, psc) in self.boundary_curves(de)? {
            if psc.is_empty() || psc.iter().any(|c| !self.dirs.contains_key(c)) {
                return Ok(None);
            }
            let mut pts: Vec<(f64, f64)> = Vec::new();
            for c in psc {
                for piece in self.curve_pieces(c, false, 0)? {
                    pts.extend(piece.polyline(uv_samples(&piece)).into_iter().map(|q| (q.x, q.y)));
                }
            }
            if reversed {
                pts.reverse();
            }
            for q in pts {
                push_unique(&mut raw, q);
            }
        }
        Ok(Some(raw))
    }

    /// A boundary (141) from its model-space curves projected onto the surface, in order.
    fn boundary_projected(&self, de: usize, surf: &NurbsSurface) -> Result<Vec<(f64, f64)>, Error> {
        let proj = Projector::new(surf);
        let mut guess = None;
        let mut uv: Vec<(f64, f64)> = Vec::new();
        for (crv, reversed, _) in self.boundary_curves(de)? {
            if crv == 0 {
                return Err(Error::Invalid("boundary curve without geometry".into()));
            }
            let mut xyz: Vec<Vec3> = Vec::new();
            for piece in self.curve_pieces(crv, true, 0)? {
                xyz.extend(piece.polyline(24));
            }
            if reversed {
                xyz.reverse();
            }
            for q in xyz {
                let (u, v) = proj.project(q, guess);
                guess = Some((u, v));
                push_unique(&mut uv, (u, v));
            }
        }
        Ok(uv)
    }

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
    /// orientation flag is 0), else from the model curve projected onto the surface. Also whether every edge of
    /// the loop is used exactly twice in it (out and back: seams and slits, a loop that encloses nothing).
    fn brep_loop(&self, de: usize, surf: &NurbsSurface) -> Result<(Vec<(f64, f64)>, bool), Error> {
        let p = self.p(de).ok_or_else(|| Error::Invalid("loop missing".into()))?;
        if self.etype(de) != 508 {
            return Err(Error::Invalid("face boundary is not a loop (508)".into()));
        }
        let n = cnt(pget(p, 1)).min(p.len());
        let mut idx = 2;
        let mut out: Vec<(f64, f64)> = Vec::new();
        let proj = Projector::new(surf);
        let mut guess: Option<(f64, f64)> = None;
        // edges of this loop lying on a closed surface's seam, with the side (the seam's parameter) they were put on
        let mut seam_uses: Vec<((usize, usize), usize, f64)> = Vec::new();
        let mut keys: Vec<(usize, usize)> = Vec::new();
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
            if typ == 0 {
                keys.push((edge, ndx));
            }
            if typ != 0 && psc.is_empty() {
                continue; // a vertex use (a pole) adds no boundary unless it has a (u, v) curve
            }
            let mut pts: Vec<(f64, f64)> = Vec::new();
            let psc_used = !psc.is_empty();
            if psc_used {
                for c in psc {
                    for piece in self.curve_pieces(c, false, 0)? {
                        let line: Vec<(f64, f64)> = piece.polyline(uv_samples(&piece)).into_iter().map(|q| (q.x, q.y)).collect();
                        pts.extend(round_steps(&line, surf, proj.closed));
                    }
                }
            } else {
                // projected in the loop's order, each from the previous point (the loop runs on: one grid search
                // per face instead of one per edge use, which took most of a B-rep file's reading time)
                let curv = self.edge_curve(edge, ndx)?;
                let mut xyz: Vec<Vec3> = Vec::new();
                for piece in self.curve_pieces(curv, true, 0)? {
                    xyz.extend(piece.polyline(24));
                }
                if !forward {
                    xyz.reverse();
                }
                for q in xyz {
                    let uv = proj.project(q, guess);
                    guess = Some(uv);
                    pts.push(uv);
                }
                // an edge on the seam (both of its sides are the same points): a seam edge comes twice in its loop,
                // once each way, and the face lies between the two: the second use goes on the other side of the
                // seam (projected, both landed on one side and a sphere's face had no area)
                for dir in 0..2 {
                    if !proj.closed[dir] || pts.len() < 2 {
                        continue;
                    }
                    let (c0, c1) = if dir == 0 { surf.domain_u() } else { surf.domain_v() };
                    let e = 1e-7 * (c1 - c0);
                    // (points on a pole count: their seam parameter is arbitrary)
                    let on_c = |p: &(f64, f64)| {
                        let x = if dir == 0 { p.0 } else { p.1 };
                        (x - c0).abs() <= e || (x - c1).abs() <= e
                    };
                    let on_seam = pts.iter().all(|p| on_c(p) || proj.at_pole(dir, *p));
                    let Some(first) = pts.iter().find(|p| on_c(p) && !proj.at_pole(dir, **p)) else {
                        continue;
                    };
                    if !on_seam {
                        continue;
                    }
                    let first = if dir == 0 { first.0 } else { first.1 };
                    let mut side = if (first - c0).abs() <= e { c0 } else { c1 };
                    if let Some(&(_, _, s0)) = seam_uses.iter().find(|x| x.0 == (edge, ndx) && x.1 == dir) {
                        side = if s0 == c0 { c1 } else { c0 };
                    }
                    for p in pts.iter_mut() {
                        if dir == 0 {
                            p.0 = side;
                        } else {
                            p.1 = side;
                        }
                    }
                    seam_uses.push(((edge, ndx), dir, side));
                    guess = pts.last().copied();
                }
            }
            if !forward && psc_used {
                pts.reverse(); // the projected points are in the loop's order already
            }
            for q in pts {
                push_unique(&mut out, q);
            }
        }
        let paired = !keys.is_empty() && keys.iter().all(|k| keys.iter().filter(|x| *x == k).count() == 2);
        Ok((out, paired))
    }

    /// A B-rep face (510): its surface's DE, the surface and its loops (outer first; the natural
    /// boundary when the file names no outer loop), and whether that outer loop is the natural boundary.
    #[allow(clippy::type_complexity)]
    fn brep_face(&self, de: usize) -> Result<(usize, NurbsSurface, Vec<Vec<(f64, f64)>>, bool), Error> {
        let p = self.p(de).ok_or_else(|| Error::Invalid("face missing".into()))?;
        let sptr = cnt(pget(p, 1));
        let n = cnt(pget(p, 2)).min(p.len());
        let has_outer = int(pget(p, 3)) != 0;
        if (190..=198).contains(&self.etype(sptr)) {
            return self.analytic_face(p, sptr, n, has_outer);
        }
        if self.etype(sptr) == 108 {
            return self.brep_projected(p, sptr, n, has_outer).map(|(s, l, nat)| (sptr, s, l, nat));
        }
        let (surf, map) = self.surface_mapped(sptr)?;
        if !map.is_identity() {
            return self.brep_projected(p, sptr, n, has_outer).map(|(s, l, nat)| (sptr, s, l, nat));
        }
        let closed = crate::analytic::closed_in(&surf, 0) || crate::analytic::closed_in(&surf, 1);
        let mut loops = Vec::new();
        let mut whole = false;
        for k in 0..n {
            let (l, paired) = self.brep_loop(cnt(pget(p, 4 + k)), &surf)?;
            if closed && paired {
                // on a closed surface, a loop of edges each used out and back (seam pieces, slits) encloses
                // nothing: as the outer loop, the face is the whole surface (a ball); as a hole, it is no hole
                whole |= k == 0 && has_outer;
                continue;
            }
            if l.len() >= 3 {
                loops.push(l);
            }
        }
        // on a surface that closes on itself: loops across the seam cut into parts, loops going round paired
        // into bands (speedWay.igs, an Inventor B-rep: 38 faces showed nothing)
        let mut loops = crate::analytic::seam_loops(&surf, loops);
        if !has_outer || whole {
            loops.insert(0, natural_loop(&surf));
        }
        if loops.is_empty() {
            loops.push(natural_loop(&surf));
        }
        let natural = !has_outer && loops.len() == 1;
        Ok((sptr, surf, loops, natural))
    }
}

/// One direction's map from a file parameter to a NURBS parameter: first linear (a..b onto c..d), then, for
/// circles made of rational quadratic segments (knots at the segment angles a0 + k seg), from the angle to the
/// segment's parameter: tan((beta - seg / 2) / 2) / tan(seg / 4) = 2 s - 1 (equal end weights).
#[derive(Clone, Debug)]
struct PMap {
    lin: Option<(f64, f64, f64, f64)>,
    arc: Option<(f64, f64, usize)>,
    /// a composite curve's parts (after `lin`)
    segs: Vec<Seg>,
}

/// A part of a composite curve: up to the composite's parameter `t1`; its own parameter is the composite's + `shift`.
#[derive(Clone, Debug)]
struct Seg {
    t1: f64,
    shift: f64,
    arc: Option<(f64, f64, usize)>,
}

/// From an angle to the parameter of a circle of `n` rational quadratic segments (see PMap).
fn arc_param((a0, seg, n): (f64, f64, usize), t: f64) -> f64 {
    let end = a0 + seg * n as f64;
    let th = t.clamp(a0.min(end), a0.max(end));
    let k = (((th - a0) / seg).floor().max(0.0) as usize).min(n - 1);
    let start = a0 + seg * k as f64;
    let beta = th - start;
    let q = (seg / 4.0).tan();
    let s = if q.abs() < 1e-300 { beta / seg } else { (((beta - seg / 2.0) / 2.0).tan() / q + 1.0) / 2.0 };
    start + s.clamp(0.0, 1.0) * seg
}

impl PMap {
    fn ident() -> PMap {
        PMap { lin: None, arc: None, segs: Vec::new() }
    }
    fn is_identity(&self) -> bool {
        self.lin.is_none() && self.arc.is_none() && self.segs.iter().all(|s| s.arc.is_none())
    }
    fn apply(&self, x: f64) -> f64 {
        let mut t = x;
        if let Some((a, b, c, d)) = self.lin {
            if (b - a).abs() > 1e-300 {
                t = c + (t - a) / (b - a) * (d - c);
            }
        }
        if let Some(a) = self.arc {
            t = arc_param(a, t);
        }
        if let Some(s) = self.segs.iter().find(|s| t <= s.t1).or(self.segs.last()) {
            if let Some(a) = s.arc {
                t = arc_param(a, t + s.shift) - s.shift;
            }
        }
        t
    }
}

/// The map of both directions (identity for 128 surfaces).
#[derive(Clone, Debug)]
struct UvMap {
    u: PMap,
    v: PMap,
    /// file parameter ranges, to decide how finely a slanted trim segment is cut before mapping
    range: (f64, f64),
    /// the part of the NURBS' parameters the file's surface covers, where it is not all of them
    own: Option<[f64; 4]>,
}

impl Default for UvMap {
    fn default() -> Self {
        UvMap { u: PMap::ident(), v: PMap::ident(), range: (1.0, 1.0), own: None }
    }
}

/// The part a..b of the u range that a swept surface's curve uses (UvMap::own), None for all of it.
fn own_part(s: &NurbsSurface, a: f64, b: f64) -> Option<[f64; 4]> {
    let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
    let e = 1e-6 * (u1 - u0);
    (b - a > e && (a > u0 + e || b < u1 - e)).then_some([a.max(u0), b.min(u1), v0, v1])
}

impl UvMap {
    fn is_identity(&self) -> bool {
        self.u.is_identity() && self.v.is_identity()
    }
    fn apply(&self, q: (f64, f64)) -> (f64, f64) {
        (self.u.apply(q.0), self.v.apply(q.1))
    }
    /// Segments running across both directions cut into pieces (a straight trim line in the file's
    /// parameters is a curve in the NURBS' parameters); lines along one direction stay as they are.
    fn dense(&self, pts: &[(f64, f64)]) -> Vec<(f64, f64)> {
        let mut out = Vec::with_capacity(pts.len());
        for (k, &q) in pts.iter().enumerate() {
            if k > 0 {
                let p = pts[k - 1];
                let (du, dv) = ((q.0 - p.0).abs() / self.range.0.max(1e-300), (q.1 - p.1).abs() / self.range.1.max(1e-300));
                if du > 1e-9 && dv > 1e-9 {
                    let n = ((du.max(dv) * 48.0).ceil() as usize).clamp(1, 96);
                    for j in 1..n {
                        let f = j as f64 / n as f64;
                        out.push((p.0 + (q.0 - p.0) * f, p.1 + (q.1 - p.1) * f));
                    }
                }
            }
            out.push(q);
        }
        out
    }
}

/// Rational quadratic circle segments: angles a0..a1 in n segments of at most 90 degrees.
fn arc_segments(a0: f64, a1: f64) -> (usize, f64) {
    let sweep = a1 - a0;
    let n = ((sweep.abs() / std::f64::consts::FRAC_PI_2 - 1e-9).ceil() as usize).max(1);
    (n, sweep / n as f64)
}

/// Knots of n circle segments of seg each from a0 (degree 2, double inner knots at the segment angles).
fn arc_knots(a0: f64, seg: f64, n: usize) -> Vec<f64> {
    let mut k = vec![a0; 3];
    for i in 1..n {
        let a = a0 + seg * i as f64;
        k.push(a);
        k.push(a);
    }
    k.extend([a0 + seg * n as f64; 3]);
    k
}

/// Control points and weights of a circle (centre o, unit axes e1, e2, radius r) from angle a0 in n
/// segments of seg; CVs in Cartesian form.
fn arc_cvs(o: Vec3, e1: Vec3, e2: Vec3, r: f64, a0: f64, seg: f64, n: usize) -> (Vec<Vec3>, Vec<f64>) {
    let c = (seg / 2.0).cos();
    let mut pts = Vec::with_capacity(2 * n + 1);
    let mut w = Vec::with_capacity(2 * n + 1);
    for j in 0..=2 * n {
        let a = a0 + seg * j as f64 / 2.0;
        let (rr, ww) = if j % 2 == 1 { (r / c, c) } else { (r, 1.0) };
        pts.push(o + (e1 * a.cos() + e2 * a.sin()) * rr);
        w.push(ww);
    }
    (pts, w)
}

impl Reader {
    /// A conic arc (104) as an exact rational quadratic NURBS, with `xf` applied. IGES parameters A, B, C, D, E, F
    /// (A x^2 + B xy + C y^2 + D x + E y + F = 0), plane z = ZT, start (X1, Y1), end (X2, Y2); the conic in
    /// standard position (IGES: centred on the origin, axes along x and y; a parabola's vertex at the origin),
    /// placed by its transform. Ellipses run counter-clockwise from start to end (the same point: the whole
    /// ellipse) and are built like circles scaled by their semi-axes, so their NURBS parameter is the IGES angle t
    /// (x = a cos t, y = b sin t; returned as (a0, segment, count) like an arc's). Hyperbolas and parabolas are
    /// one piece from start to end: the middle CV is where the end tangents meet, its weight set by the curve
    /// point half way (where the tangent is parallel to the chord), which makes it exact. Checked in Alias
    /// 2027.1: the same ellipses (quarter pieces, knots at the angles) and hyperbola (one piece, same weight);
    /// Alias leaves parabolas out.
    fn conic(&self, de: usize, xf: Xf) -> Result<(NurbsCurve, Option<(f64, f64, usize)>), Error> {
        let p = self.p(de).ok_or_else(|| Error::Invalid(format!("entity {de} missing")))?;
        let [a, b, c, d, e, f, zt, x1, y1, x2, y2]: [f64; 11] = std::array::from_fn(|i| num(pget(p, i + 1)));
        if ![a, b, c, d, e, f, x1, y1, x2, y2, zt].iter().all(|v| v.is_finite()) {
            return Err(bad_params());
        }
        let scale = [a, b, c, d, e, f].iter().fold(0.0f64, |m, v| m.max(v.abs()));
        if scale == 0.0 {
            return Err(Error::Invalid(format!("conic {de}: no coefficients")));
        }
        let tiny = |v: f64| v.abs() <= 1e-12 * scale;
        if tiny(b) && (tiny(d) || tiny(a)) && (tiny(e) || tiny(c)) {
            return conic_std(de, [a, b, c, d, e, f], (x1, y1), (x2, y2), &|x: f64, y: f64| xf.apply(Vec3::new(x, y, zt)));
        }
        // not in standard position (IGES asks for it; some writers do not): turned by theta so that B is 0, then
        // moved so that D and E are 0 where A and C are not (a parabola keeps the one of its axis); the curve is
        // built there and placed back
        let th = 0.5 * b.atan2(a - c);
        let (cs, sn) = (th.cos(), th.sin());
        let a1 = a * cs * cs + b * cs * sn + c * sn * sn;
        let c1 = a * sn * sn - b * cs * sn + c * cs * cs;
        let d1 = d * cs + e * sn;
        let e1 = -d * sn + e * cs;
        let tiny1 = |v: f64| v.abs() <= 1e-12 * scale;
        let (mut tx, mut ty, mut f1) = (0.0, 0.0, f);
        if !tiny1(a1) {
            tx = -d1 / (2.0 * a1);
            f1 -= d1 * d1 / (4.0 * a1);
        }
        if !tiny1(c1) {
            ty = -e1 / (2.0 * c1);
            f1 -= e1 * e1 / (4.0 * c1);
        }
        let (mut d2, mut e2) = (if tiny1(a1) { d1 } else { 0.0 }, if tiny1(c1) { e1 } else { 0.0 });
        // a parabola: its vertex at the origin (the constant moved along the axis)
        if tiny1(a1) && !tiny1(d2) && !tiny1(f1) {
            tx = -f1 / d2;
            f1 = 0.0;
        } else if tiny1(c1) && !tiny1(e2) && !tiny1(f1) {
            ty = -f1 / e2;
            f1 = 0.0;
        }
        if tiny1(d2) {
            d2 = 0.0;
        }
        if tiny1(e2) {
            e2 = 0.0;
        }
        // file (x, y) -> standard (x'', y''): turned back by theta, then moved by -(tx, ty)
        let to_std = |x: f64, y: f64| (cs * x + sn * y - tx, -sn * x + cs * y - ty);
        let place = move |x: f64, y: f64| {
            let (u, v) = (x + tx, y + ty);
            xf.apply(Vec3::new(cs * u - sn * v, sn * u + cs * v, zt))
        };
        conic_std(de, [a1, 0.0, c1, d2, e2, f1], to_std(x1, y1), to_std(x2, y2), &place)
    }
}

/// A conic in IGES' standard position (see Reader::conic), placed by `place` (standard x, y -> model space).
fn conic_std(de: usize, coef: [f64; 6], s: (f64, f64), t: (f64, f64), place: &dyn Fn(f64, f64) -> Vec3) -> Result<(NurbsCurve, Option<(f64, f64, usize)>), Error> {
    let [a, b, c, d, e, f] = coef;
    let ((x1, y1), (x2, y2)) = (s, t);
    let bad = |why: &str| Error::Invalid(format!("conic {de}: {why}"));
    let scale = [a, b, c, d, e, f].iter().fold(0.0f64, |m, v| m.max(v.abs()));
    let tiny = |v: f64| v.abs() <= 1e-12 * scale;
    let disc = b * b - 4.0 * a * c;
    {
        if disc < 0.0 && tiny(d) && tiny(e) {
            // ellipse x^2/a^2 + y^2/b^2 = 1
            let (ra, rb) = ((-f / a).sqrt(), (-f / c).sqrt());
            if !(ra > 0.0 && rb > 0.0) {
                return Err(bad("an ellipse without real points"));
            }
            let t0 = (y1 / rb).atan2(x1 / ra);
            let mut t1 = (y2 / rb).atan2(x2 / ra);
            if t1 <= t0 + 1e-12 {
                t1 += 2.0 * std::f64::consts::PI;
            }
            let (n, seg) = arc_segments(t0, t1);
            let (pts, w) = arc_cvs(Vec3::new(0.0, 0.0, 0.0), Vec3::new(1.0, 0.0, 0.0), Vec3::new(0.0, 1.0, 0.0), 1.0, t0, seg, n);
            let pts = pts.into_iter().map(|q| place(q.x * ra, q.y * rb)).collect();
            return Ok((NurbsCurve::new(2, arc_knots(t0, seg, n), pts, Some(w))?, Some((t0, seg, n))));
        }
        // hyperbola or parabola: (point, tangent) at parameter t, and the parameters of start and end
        type Eval = Box<dyn Fn(f64) -> ((f64, f64), (f64, f64))>;
        let (curve, ta, tb): (Eval, f64, f64) = if disc > 0.0 && tiny(d) && tiny(e) && !tiny(f) {
            if -f / a > 0.0 {
                // x^2/ra^2 - y^2/rb^2 = 1: x = s ra cosh t, y = rb sinh t
                let (ra, rb, s) = ((-f / a).sqrt(), (f / c).sqrt(), x1.signum());
                (Box::new(move |t: f64| ((s * ra * t.cosh(), rb * t.sinh()), (s * ra * t.sinh(), rb * t.cosh()))), (y1 / rb).asinh(), (y2 / rb).asinh())
            } else {
                let (ra, rb, s) = ((f / a).sqrt(), (-f / c).sqrt(), y1.signum());
                (Box::new(move |t: f64| ((ra * t.sinh(), s * rb * t.cosh()), (ra * t.cosh(), s * rb * t.sinh()))), (x1 / ra).asinh(), (x2 / ra).asinh())
            }
        } else if tiny(disc) && tiny(f) && tiny(c) && !tiny(a) && !tiny(e) {
            // A x^2 + E y = 0: y = k x^2
            let k = -a / e;
            (Box::new(move |t: f64| ((t, k * t * t), (1.0, 2.0 * k * t))), x1, x2)
        } else if tiny(disc) && tiny(f) && tiny(a) && !tiny(c) && !tiny(d) {
            // C y^2 + D x = 0: x = k y^2
            let k = -c / d;
            (Box::new(move |t: f64| ((k * t * t, t), (2.0 * k * t, 1.0))), y1, y2)
        } else {
            return Err(bad("not an ellipse, hyperbola or parabola in standard position"));
        };
        if !(ta - tb).is_normal() {
            return Err(bad("start and end are the same point"));
        }
        // one piece, as Alias 2027.1 builds a hyperbola (any arc of a branch is one rational quadratic; a parabola's
        // is polynomial)
        let n = 1;
        let mut pts = vec![];
        let mut w = vec![];
        let mut knots = vec![0.0; 3];
        for i in 0..n {
            let (t0, t1) = (ta + (tb - ta) * i as f64 / n as f64, ta + (tb - ta) * (i + 1) as f64 / n as f64);
            let ((p0, d0), (p2, d2)) = (curve(t0), curve(t1));
            let (m, _) = curve((t0 + t1) / 2.0);
            // where the tangents meet: p0 + s d0 = p2 + r d2
            let det = d0.0 * (-d2.1) - d0.1 * (-d2.0);
            if det.abs() < 1e-300 {
                return Err(bad("degenerate piece"));
            }
            let (rx, ry) = (p2.0 - p0.0, p2.1 - p0.1);
            let sp = (rx * (-d2.1) - ry * (-d2.0)) / det;
            let p1 = (p0.0 + sp * d0.0, p0.1 + sp * d0.1);
            let q = ((p0.0 + p2.0) / 2.0, (p0.1 + p2.1) / 2.0);
            let wm = ((m.0 - q.0).hypot(m.1 - q.1)) / ((p1.0 - m.0).hypot(p1.1 - m.1));
            if !(wm.is_finite() && wm > 0.0) {
                return Err(bad("degenerate piece"));
            }
            if i == 0 {
                pts.push(place(p0.0, p0.1));
                w.push(1.0);
            }
            pts.push(place(p1.0, p1.1));
            w.push(wm);
            pts.push(place(p2.0, p2.1));
            w.push(1.0);
            let kv = (i + 1) as f64;
            knots.extend(if i + 1 == n { vec![kv; 3] } else { vec![kv; 2] });
        }
        let rational = w.iter().any(|x| (x - 1.0).abs() > 1e-12);
        Ok((NurbsCurve::new(2, knots, pts, if rational { Some(w) } else { None })?, None))
    }
}

impl Reader {

    /// A curve as one exact NURBS in its entity's model space, with the map from its IGES parameter to the
    /// NURBS parameter and its IGES parameter range: lines (110), circular arcs (100: the angle) and
    /// B-splines (126, the whole curve).
    fn exact_curve(&self, de: usize) -> Result<(NurbsCurve, PMap, (f64, f64)), Error> {
        self.exact_curve_at(de, 0)
    }

    fn exact_curve_at(&self, de: usize, depth: usize) -> Result<(NurbsCurve, PMap, (f64, f64)), Error> {
        let whole = |c: NurbsCurve| {
            let r = c.domain();
            (c, PMap::ident(), r)
        };
        let p = self.p(de).ok_or_else(|| Error::Invalid(format!("entity {de} missing")))?;
        let xf = self.transform(de, 0);
        match self.etype(de) {
            110 => {
                let a = xf.apply(Vec3::new(num(pget(p, 1)), num(pget(p, 2)), num(pget(p, 3))));
                let b = xf.apply(Vec3::new(num(pget(p, 4)), num(pget(p, 5)), num(pget(p, 6))));
                Ok((NurbsCurve::new(1, vec![0.0, 0.0, 1.0, 1.0], vec![a, b], None)?, PMap::ident(), (0.0, 1.0)))
            }
            100 => {
                let zt = num(pget(p, 1));
                let (cx, cy) = (num(pget(p, 2)), num(pget(p, 3)));
                let (sx, sy) = (num(pget(p, 4)), num(pget(p, 5)));
                let (ex, ey) = (num(pget(p, 6)), num(pget(p, 7)));
                let r = ((sx - cx).powi(2) + (sy - cy).powi(2)).sqrt();
                if !(r > 0.0) {
                    return Err(Error::Invalid(format!("arc {de} has no radius")));
                }
                let a0 = (sy - cy).atan2(sx - cx);
                let mut a1 = (ey - cy).atan2(ex - cx);
                if a1 <= a0 + 1e-12 {
                    a1 += 2.0 * std::f64::consts::PI;
                }
                let (n, seg) = arc_segments(a0, a1);
                let (pts, w) = arc_cvs(Vec3::new(cx, cy, zt), Vec3::new(1.0, 0.0, 0.0), Vec3::new(0.0, 1.0, 0.0), r, a0, seg, n);
                let pts = pts.into_iter().map(|q| xf.apply(q)).collect();
                let map = PMap { lin: None, arc: Some((a0, seg, n)), segs: Vec::new() };
                Ok((NurbsCurve::new(2, arc_knots(a0, seg, n), pts, Some(w))?, map, (a0, a1)))
            }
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
                let range = if v1 > v0 { (v0, v1) } else { c.domain() };
                Ok((c, PMap::ident(), range))
            }
            104 => {
                // an ellipse's NURBS parameter is the IGES angle (as an arc's); hyperbolas and parabolas have none
                let (c, map) = self.conic(de, xf)?;
                let map = map.ok_or_else(|| Error::Invalid(format!("conic {de}: only an ellipse can be used here")))?;
                let (a0, seg, n) = map;
                Ok((c, PMap { lin: None, arc: Some(map), segs: Vec::new() }, (a0, a0 + seg * n as f64)))
            }
            112 => Ok(whole(spline112(p, &xf)?)),
            106 => Ok(whole(self.polyline106(de)?)),
            130 => Ok(whole(self.offset130(de, depth)?)),
            102 => self.composite102(de, depth),
            t => Err(Error::Invalid(format!("curve type {t} is not supported here"))),
        }
    }

    /// Surface of revolution (120): the generatrix turned about the axis line from the start to the terminate
    /// angle (right-handed about the line's direction). IGES parameters (generatrix parameter, angle); the
    /// NURBS has the generatrix along u and rational quadratic circles along v with knots at their angles.
    /// `window`: the angles to build (the trims' own range, see `revolution_window`), else SA..TA.
    fn revolution(&self, de: usize, window: Option<(f64, f64)>) -> Result<(NurbsSurface, UvMap), Error> {
        let p = self.p(de).ok_or_else(|| Error::Invalid(format!("entity {de} missing")))?;
        let axis = cnt(pget(p, 1));
        if self.etype(axis) != 110 {
            return Err(Error::Invalid(format!("surface of revolution {de}: the axis is not a line")));
        }
        let (ax, _, _) = self.exact_curve(axis)?;
        let (a, b) = (ax.points[0], ax.points[1]);
        let dir = (b - a).normalized(1e-300).ok_or_else(|| Error::Invalid(format!("surface of revolution {de}: zero axis")))?;
        let (g, gmap, grange) = self.exact_curve(cnt(pget(p, 2)))?;
        let (sa, ta) = revolution_angles(num(pget(p, 3)), num(pget(p, 4)));
        if !(ta > sa) || !(ta - sa).is_finite() || ta - sa > 2.0 * std::f64::consts::PI + 1e-6 {
            return Err(Error::Invalid(format!("surface of revolution {de}: angles {sa} to {ta}")));
        }
        let (sa, ta) = window.unwrap_or((sa, ta));
        let (n, seg) = arc_segments(sa, ta);
        let nv = 2 * n + 1;
        let nu = g.points.len();
        let xf = self.transform(de, 0);
        let mut pts = Vec::with_capacity(nu * nv);
        let mut ww = Vec::with_capacity(nu * nv);
        for (i, &q) in g.points.iter().enumerate() {
            let gw = g.weights.as_ref().map_or(1.0, |w| w[i]);
            let o = a + dir * (q - a).dot(dir);
            let rv = q - o;
            let r = rv.norm();
            let (cv, cw) = match rv.normalized(1e-12 * (1.0 + q.norm())) {
                Some(e1) => arc_cvs(o, e1, dir.cross(e1), r, sa, seg, n),
                None => {
                    let (_, w) = arc_cvs(o, Vec3::new(1.0, 0.0, 0.0), Vec3::new(0.0, 1.0, 0.0), 0.0, sa, seg, n);
                    (vec![q; nv], w)
                }
            };
            for j in 0..nv {
                pts.push(xf.apply(cv[j]));
                ww.push(gw * cw[j]);
            }
        }
        let s = NurbsSurface::new(g.degree, 2, g.knots.clone(), arc_knots(sa, seg, n), nu, nv, pts, Some(ww))?;
        let own = own_part(&s, gmap.apply(grange.0), gmap.apply(grange.1));
        let map = UvMap { u: gmap, v: PMap { lin: None, arc: Some((sa, seg, n)), segs: Vec::new() }, range: (grange.1 - grange.0, ta - sa), own };
        Ok((s, map))
    }

    /// The surface of revolution (120) that `de` is, or is the offset (140) of.
    fn revolution_under(&self, de: usize) -> Option<usize> {
        let mut de = de;
        for _ in 0..8 {
            match self.etype(de) {
                120 => return Some(de),
                140 => de = cnt(pget(self.p(de)?, 5)),
                _ => return None,
            }
        }
        None
    }

    /// The angles to build a trimmed surface of revolution over: its trims may cross the seam of a full turn
    /// (angles -pi..pi on a 0..2pi surface, or a hole a turn further on) or overshoot SA / TA a little. A full
    /// turn is built from where its outer loop starts (other loops moved by whole turns into that window); a
    /// partial one over SA..TA widened to the trims, as long as that stays within a turn.
    fn revolution_window(&self, de: usize, raws: &mut [Result<Option<Vec<(f64, f64)>>, Error>], natural: bool) -> Option<(f64, f64)> {
        let p = self.p(de)?;
        let (sa, ta) = revolution_angles(num(pget(p, 3)), num(pget(p, 4)));
        let turn = 2.0 * std::f64::consts::PI;
        let range = |l: &Vec<(f64, f64)>| {
            l.iter().fold((f64::MAX, f64::MIN), |(a, b), q| (a.min(q.1), b.max(q.1)))
        };
        // all trims together: a trim winding round the axis more than once (a thread on a cylinder) needs the
        // surface built over its whole angle range (it then overlaps itself; the trimmed face does not)
        let (mut a_all, mut b_all) = (f64::MAX, f64::MIN);
        for r in raws.iter() {
            if let Ok(Some(l)) = r {
                let (x, y) = range(l);
                a_all = a_all.min(x);
                b_all = b_all.max(y);
            }
        }
        if b_all - a_all > turn + 1e-6 && b_all - a_all <= MAX_TURNS * turn {
            return Some((a_all, b_all));
        }
        if ta - sa >= turn - 1e-6 {
            let outer = if natural { None } else { raws.first().and_then(|r| r.as_ref().ok()).and_then(|r| r.as_ref()) };
            let w0 = match outer.map(range) {
                Some((a, b)) if (a < sa - 1e-9 || b > ta + 1e-9) && b - a <= turn + 1e-6 => a,
                _ => sa,
            };
            let w1 = w0 + turn;
            for r in raws.iter_mut() {
                if let Ok(Some(l)) = r {
                    let (a, b) = range(l);
                    if a < w0 - 1e-6 || b > w1 + 1e-6 {
                        let k = (((w0 + w1) / 2.0 - (a + b) / 2.0) / turn).round();
                        if k != 0.0 {
                            for q in l.iter_mut() {
                                q.1 += k * turn;
                            }
                        }
                    }
                }
            }
            Some((w0, w1))
        } else {
            let (mut a, mut b) = (sa, ta);
            for r in raws.iter() {
                if let Ok(Some(l)) = r {
                    let (x, y) = range(l);
                    a = a.min(x);
                    b = b.max(y);
                }
            }
            (b - a <= turn + 1e-6).then_some((a, b))
        }
    }

    /// Tabulated cylinder (122): the directrix swept along the line from its start point to the terminate
    /// point L. IGES parameters: u in 0..1 along the directrix's parameter range, v in 0..1 along the line.
    fn tabulated(&self, de: usize) -> Result<(NurbsSurface, UvMap), Error> {
        let p = self.p(de).ok_or_else(|| Error::Invalid(format!("entity {de} missing")))?;
        let (c, cmap, crange) = self.exact_curve(cnt(pget(p, 1)))?;
        let l = Vec3::new(num(pget(p, 2)), num(pget(p, 3)), num(pget(p, 4)));
        let start = c.point(cmap.apply(crange.0));
        let d = l - start;
        let xf = self.transform(de, 0);
        let nu = c.points.len();
        let mut pts = Vec::with_capacity(nu * 2);
        let mut ww = Vec::with_capacity(nu * 2);
        for (i, &q) in c.points.iter().enumerate() {
            let w = c.weights.as_ref().map_or(1.0, |w| w[i]);
            pts.push(xf.apply(q));
            pts.push(xf.apply(q + d));
            ww.extend([w, w]);
        }
        let rational = ww.iter().any(|w| (w - ww[0]).abs() > 1e-12 * ww[0].abs());
        let s = NurbsSurface::new(c.degree, 1, c.knots.clone(), vec![0.0, 0.0, 1.0, 1.0], nu, 2, pts, if rational { Some(ww) } else { None })?;
        let own = own_part(&s, cmap.apply(crange.0), cmap.apply(crange.1));
        let u = PMap { lin: Some((0.0, 1.0, crange.0, crange.1)), arc: cmap.arc, segs: cmap.segs };
        Ok((s, UvMap { u, v: PMap::ident(), range: (1.0, 1.0), own }))
    }

    /// A curve entity as one NURBS curve (composite pieces joined), in model space.
    fn joined_curve(&self, de: usize) -> Result<NurbsCurve, Error> {
        if matches!(self.etype(de), 100 | 102 | 104 | 106 | 110 | 112 | 130) {
            // exact (rational arcs and conics; curve_pieces samples them)
            if let Ok((c, _, _)) = self.exact_curve(de) {
                return Ok(c);
            }
            if self.etype(de) == 104 {
                if let Ok(r) = self.conic(de, self.transform(de, 0)) {
                    return Ok(r.0);
                }
            }
        }
        let mut pcs = self.curve_pieces(de, true, 0)?.into_iter();
        let mut c = pcs.next().ok_or_else(|| Error::Invalid(format!("curve {de} is empty")))?;
        for q in pcs {
            c = crate::ops::curve_join(&c, &q)?.0;
        }
        Ok(c)
    }

    /// Ruled surface (118): S(u, v) = (1 - v) C1(u) + v C2(u), u and v in 0..1 (the file's parameters); DIRFLG 1
    /// joins C1's start to C2's end. Both curves on 0..1, made compatible (degree, knots), and the CV rows ruled:
    /// exact for DEVFLG 1 (equal relative parameter). DEVFLG 0 (equal relative arc length) is read the same way,
    /// exact where the relative parameter follows the arc length (lines, matching arcs), else a warning.
    fn ruled(&self, de: usize) -> Result<NurbsSurface, Error> {
        let cs = self.ruled_rails(de)?;
        let (a, b) = (&cs[0], &cs[1]);
        let xf = self.transform(de, 0);
        let n = a.points.len();
        let mut pts = Vec::with_capacity(2 * n);
        let mut ww = Vec::with_capacity(2 * n);
        for i in 0..n {
            pts.push(xf.apply(a.points[i]));
            pts.push(xf.apply(b.points[i]));
            ww.push(a.weights.as_ref().map_or(1.0, |w| w[i]));
            ww.push(b.weights.as_ref().map_or(1.0, |w| w[i]));
        }
        let rational = ww.iter().any(|w| (w - 1.0).abs() > 1e-12);
        NurbsSurface::new(a.degree, 1, a.knots.clone(), vec![0.0, 0.0, 1.0, 1.0], n, 2, pts, if rational { Some(ww) } else { None })
    }

    /// The two curves of a ruled surface (118) on 0..1, compatible, the second turned round for DIRFLG 1.
    fn ruled_rails(&self, de: usize) -> Result<Vec<NurbsCurve>, Error> {
        let p = self.p(de).ok_or_else(|| Error::Invalid(format!("entity {de} missing")))?;
        let c1 = self.joined_curve(cnt(pget(p, 1)))?;
        let mut c2 = self.joined_curve(cnt(pget(p, 2)))?;
        if int(pget(p, 3)) == 1 {
            c2 = c2.reversed();
        }
        crate::surfaces::make_compatible(&[c1, c2], 1)
    }

    /// A ruled surface asking for equal arc length rulings (DEVFLG 0) whose curves' relative parameter does not
    /// follow their relative arc length (read as equal parameter rulings).
    fn ruled_arc_mismatch(&self, de: usize) -> bool {
        if self.p(de).map_or(true, |p| int(pget(p, 4)) != 0) {
            return false;
        }
        let Ok(cs) = self.ruled_rails(de) else { return false };
        let rel = |c: &NurbsCurve| -> Vec<f64> {
            let n = 64;
            let q: Vec<Vec3> = (0..=n).map(|k| c.point(k as f64 / n as f64)).collect();
            let mut l = vec![0.0];
            for k in 1..q.len() {
                l.push(l[k - 1] + q[k].distance(q[k - 1]));
            }
            let t = l[n].max(1e-300);
            l.into_iter().map(|x| x / t).collect()
        };
        rel(&cs[0]).iter().zip(rel(&cs[1])).any(|(x, y)| (x - y).abs() > 1e-3)
    }

    /// Plane (108) as a flat patch covering `pts` (model space; the trim curves that bound it) with a 2 % margin,
    /// its normal (A, B, C) after the entity's transform.
    fn plane108(&self, de: usize, pts: &[Vec3]) -> Result<NurbsSurface, Error> {
        let p = self.p(de).ok_or_else(|| Error::Invalid(format!("entity {de} missing")))?;
        let n = Vec3::new(num(pget(p, 1)), num(pget(p, 2)), num(pget(p, 3)));
        let nn = n.norm2();
        if !(nn > 1e-300) || pts.len() < 3 {
            return Err(Error::Invalid(format!("plane {de}: no normal or no bounding curve")));
        }
        let o = n * (num(pget(p, 4)) / nn);
        let xf = self.transform(de, 0);
        let om = xf.apply(o);
        let z = (xf.apply(o + n * (1.0 / nn.sqrt())) - om).normalized(1e-300).ok_or_else(bad_params)?;
        let seed = if z.x.abs() < 0.9 { Vec3::new(1.0, 0.0, 0.0) } else { Vec3::new(0.0, 1.0, 0.0) };
        let x = (seed - z * seed.dot(z)).normalized(1e-300).ok_or_else(bad_params)?;
        let y = z.cross(x);
        let xs: Vec<f64> = pts.iter().map(|q| (*q - om).dot(x)).collect();
        let ys: Vec<f64> = pts.iter().map(|q| (*q - om).dot(y)).collect();
        let span = |v: &[f64]| {
            let (lo, hi) = (v.iter().cloned().fold(f64::MAX, f64::min), v.iter().cloned().fold(f64::MIN, f64::max));
            let d = (hi - lo).max(1e-9) * 0.02;
            (lo - d, hi + d)
        };
        let ((x0, x1), (y0, y1)) = (span(&xs), span(&ys));
        let c = |u: f64, v: f64| om + x * u + y * v;
        NurbsSurface::bezier(2, 2, vec![c(x0, y0), c(x0, y1), c(x1, y0), c(x1, y1)])
    }

    /// A point (116) in model space.
    fn point116(&self, de: usize) -> Result<Vec3, Error> {
        let p = self.p(de).filter(|_| self.etype(de) == 116).ok_or_else(|| Error::Invalid(format!("point {de} missing")))?;
        Ok(self.transform(de, 0).apply(Vec3::new(num(pget(p, 1)), num(pget(p, 2)), num(pget(p, 3)))))
    }

    /// A direction (123) in model space (its transform's rotation only).
    fn direction123(&self, de: usize) -> Result<Vec3, Error> {
        let p = self.p(de).filter(|_| self.etype(de) == 123).ok_or_else(|| Error::Invalid(format!("direction {de} missing")))?;
        let xf = self.transform(de, 0);
        Ok(xf.apply(Vec3::new(num(pget(p, 1)), num(pget(p, 2)), num(pget(p, 3)))) - xf.apply(Vec3::ZERO))
    }

    /// The analytic surfaces of IGES 5.3 B-rep faces: 190 plane (location, normal, form 1: reference direction),
    /// 192 cylinder (location, axis, radius, ref.), 194 cone (location, axis, radius, semi-angle in degrees, ref.),
    /// 196 sphere (centre, radius, form 1: axis, ref.), 198 torus (centre, axis, major, minor radius, ref.).
    fn analytic_surface(&self, de: usize) -> Result<crate::analytic::Analytic, Error> {
        use crate::analytic::{frame, Analytic};
        let p = self.p(de).ok_or_else(|| Error::Invalid(format!("entity {de} missing")))?;
        let form = self.dirs.get(&de).map_or(0, |d| d.form);
        let xf = self.transform(de, 0);
        let pt = |k: usize| self.point116(cnt(pget(p, k))).map(|q| xf.apply(q));
        let dir = |k: usize| self.direction123(cnt(pget(p, k))).map(|d| xf.apply(d) - xf.apply(Vec3::ZERO));
        let opt_dir = |k: usize| if form == 1 { dir(k).ok() } else { None };
        let bad = || Error::Invalid(format!("surface {de}: no axis"));
        Ok(match self.etype(de) {
            190 => {
                let (x, y, z) = frame(dir(2)?, opt_dir(3)).ok_or_else(bad)?;
                Analytic::Plane { o: pt(1)?, x, y, z }
            }
            192 | 194 => {
                let ref_k = if self.etype(de) == 192 { 4 } else { 5 };
                let (x, y, z) = frame(dir(2)?, opt_dir(ref_k)).ok_or_else(bad)?;
                let semi = if self.etype(de) == 194 { num(pget(p, 4)).to_radians() } else { 0.0 };
                Analytic::Cone { o: pt(1)?, x, y, z, r: num(pget(p, 3)), semi }
            }
            196 => {
                let axis = if form == 1 { dir(3)? } else { Vec3::new(0.0, 0.0, 1.0) };
                let (x, y, z) = frame(axis, opt_dir(4)).ok_or_else(bad)?;
                Analytic::Sphere { o: pt(1)?, x, y, z, r: num(pget(p, 2)) }
            }
            198 => {
                let (x, y, z) = frame(dir(2)?, opt_dir(5)).ok_or_else(bad)?;
                Analytic::Torus { o: pt(1)?, x, y, z, major: num(pget(p, 3)), minor: num(pget(p, 4)) }
            }
            t => return Err(Error::Invalid(format!("surface type {t} is not supported"))),
        })
    }

    /// A B-rep loop (508) as model-space points along its edge uses, in order.
    fn brep_loop_points(&self, de: usize) -> Result<Vec<Vec3>, Error> {
        let p = self.p(de).ok_or_else(|| Error::Invalid("loop missing".into()))?;
        if self.etype(de) != 508 {
            return Err(Error::Invalid("face boundary is not a loop (508)".into()));
        }
        let n = cnt(pget(p, 1)).min(p.len());
        let mut idx = 2;
        let mut out: Vec<Vec3> = Vec::new();
        for _ in 0..n {
            if idx + 5 > p.len() {
                return Err(bad_params());
            }
            let typ = int(pget(p, idx));
            let edge = cnt(pget(p, idx + 1));
            let ndx = cnt(pget(p, idx + 2));
            let forward = int(pget(p, idx + 3)) != 0;
            let k = cnt(pget(p, idx + 4)).min(p.len());
            idx += 5 + 2 * k;
            if typ != 0 {
                continue; // a vertex use (a pole)
            }
            let curv = self.edge_curve(edge, ndx)?;
            let mut xyz = self.boundary_points(curv);
            if !forward {
                xyz.reverse();
            }
            for q in xyz {
                if out.last().map_or(true, |l| l.distance(q) > 1e-12) {
                    out.push(q);
                }
            }
        }
        Ok(out)
    }

    /// A B-rep face on an analytic surface (190 - 198): the surface bounded by the face's edges, the loops projected
    /// onto it (their parameter-space curves are in the file's own parametrization of the surface, not read).
    #[allow(clippy::type_complexity)]
    fn analytic_face(&self, p: &[String], sptr: usize, n: usize, has_outer: bool) -> Result<(usize, NurbsSurface, Vec<Vec<(f64, f64)>>, bool), Error> {
        let mut loops3 = Vec::new();
        for k in 0..n {
            let l = self.brep_loop_points(cnt(pget(p, 4 + k)))?;
            if l.len() >= 3 {
                loops3.push(l);
            }
        }
        let (surf, loops, natural) = self.analytic_bounded(sptr, &loops3, has_outer)?;
        Ok((sptr, surf, loops, natural))
    }

    /// Model-space points along a trim boundary (142's model curve, or 141's curves), for bounding a plane.
    fn boundary_points(&self, de: usize) -> Vec<Vec3> {
        let mut out = Vec::new();
        let crvs: Vec<usize> = match self.etype(de) {
            141 => self.boundary_curves(de).map(|v| v.into_iter().map(|c| c.0).collect()).unwrap_or_default(),
            142 => self.p(de).map(|p| vec![cnt(pget(p, 4))]).unwrap_or_default(),
            _ => vec![de],
        };
        for c in crvs {
            if c == 0 {
                continue;
            }
            if matches!(self.etype(c), 100 | 104) {
                if let Ok(e) = self.joined_curve(c) {
                    out.extend(e.polyline(96));
                    continue;
                }
            }
            for piece in self.curve_pieces(c, true, 0).unwrap_or_default() {
                out.extend(piece.polyline(24));
            }
        }
        out
    }
}

/// IGES 112 parametric spline curve: N cubic polynomial segments on breakpoints T(1) .. T(N+1); segment i is
/// X(u) = AX + BX s + CX s^2 + DX s^3 with s = u - T(i) (Y and Z alike; the 12 coefficients per segment in the order
/// AX BX CX DX AY .. DZ). Exact as a degree 3 NURBS of Bezier pieces (knots at the breakpoints, the file's
/// parameter kept).
fn spline112(p: &[String], xf: &Xf) -> Result<NurbsCurve, Error> {
    let n = cnt(pget(p, 4));
    if n == 0 || n > 1_000_000 || p.len() < 6 + n + 12 * n {
        return Err(bad_params());
    }
    let t: Vec<f64> = (0..=n).map(|j| num(pget(p, 5 + j))).collect();
    let base = 6 + n;
    let mut pts = Vec::with_capacity(3 * n + 1);
    let mut knots = vec![t[0]; 4];
    for i in 0..n {
        let h = t[i + 1] - t[i];
        if !(h > 0.0 && h.is_finite()) {
            return Err(Error::Invalid("parametric spline with breakpoints not increasing".into()));
        }
        let co = |k: usize| num(pget(p, base + 12 * i + k));
        // power basis in t = s / h on 0..1 to Bezier
        let bez = |o: usize| {
            let (a, b, c, d) = (co(o), co(o + 1) * h, co(o + 2) * h * h, co(o + 3) * h * h * h);
            [a, a + b / 3.0, a + 2.0 * b / 3.0 + c / 3.0, a + b + c + d]
        };
        let (bx, by, bz) = (bez(0), bez(4), bez(8));
        let q: Vec<Vec3> = (0..4).map(|k| xf.apply(Vec3::new(bx[k], by[k], bz[k]))).collect();
        if i == 0 {
            pts.push(q[0]);
        }
        pts.extend_from_slice(&q[1..]);
        knots.extend(if i + 1 == n { vec![t[n]; 4] } else { vec![t[i + 1]; 3] });
    }
    NurbsCurve::new(3, knots, pts, None)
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

/// Points projected onto one surface in a row: each from the previous one's (u, v), and from the nearest
/// point of a 25 x 25 grid (computed once) for the first one or when Newton ends away from the point.
pub(crate) struct Projector<'a> {
    s: &'a NurbsSurface,
    grid: std::cell::OnceCell<Vec<(f64, f64, Vec3)>>,
    tol: f64,
    /// The surface closes on itself in u / v (a full turn).
    pub(crate) closed: [bool; 2],
    poles: [[bool; 2]; 2],
}

impl<'a> Projector<'a> {
    pub(crate) fn new(s: &'a NurbsSurface) -> Self {
        let (lo, hi) = s.points.iter().fold((Vec3::new(f64::MAX, f64::MAX, f64::MAX), Vec3::new(f64::MIN, f64::MIN, f64::MIN)), |(a, b), p| {
            (Vec3::new(a.x.min(p.x), a.y.min(p.y), a.z.min(p.z)), Vec3::new(b.x.max(p.x), b.y.max(p.y), b.z.max(p.z)))
        });
        let diag = if s.points.is_empty() { 1.0 } else { (hi - lo).norm() };
        let closed = [crate::analytic::closed_in(s, 0), crate::analytic::closed_in(s, 1)];
        // poles: for a direction that closes, the ends of the other direction where the surface shrinks to a point
        let mut poles = [[false; 2]; 2];
        let size = diag.max(1e-9);
        for dir in 0..2 {
            if !closed[dir] {
                continue;
            }
            let (c0, c1) = if dir == 0 { s.domain_u() } else { s.domain_v() };
            let (o0, o1) = if dir == 0 { s.domain_v() } else { s.domain_u() };
            for (k, o) in [o0, o1].into_iter().enumerate() {
                let p = |c: f64| if dir == 0 { s.point(c, o) } else { s.point(o, c) };
                let a = p(c0);
                poles[dir][k] = (1..=8).all(|j| p(c0 + (c1 - c0) * j as f64 / 8.0).distance(a) < 1e-9 * size);
            }
        }
        Projector { s, grid: std::cell::OnceCell::new(), tol: 1e-4 * diag.max(1e-300), closed, poles }
    }
    /// Whether (u, v) lies on a pole of the surface, for the closed direction `dir` (its parameter `dir` is free there).
    pub(crate) fn at_pole(&self, dir: usize, p: (f64, f64)) -> bool {
        let (o0, o1) = if dir == 0 { self.s.domain_v() } else { self.s.domain_u() };
        let o = if dir == 0 { p.1 } else { p.0 };
        let e = 1e-7 * (o1 - o0);
        (self.poles[dir][0] && (o - o0).abs() <= e) || (self.poles[dir][1] && (o - o1).abs() <= e)
    }
    /// On a closed surface, a projection that ended on the seam may belong on its other side (Newton from the
    /// previous point stops on the seam when the edge crosses it): from there too, the nearer of the two.
    fn across_seam(&self, q: Vec3, uv: (f64, f64)) -> (f64, f64) {
        let mut best = uv;
        for dir in 0..2 {
            if !self.closed[dir] {
                continue;
            }
            let (c0, c1) = if dir == 0 { self.s.domain_u() } else { self.s.domain_v() };
            let c = if dir == 0 { best.0 } else { best.1 };
            let e = 1e-9 * (c1 - c0);
            let other = if (c - c0).abs() <= e {
                c1
            } else if (c - c1).abs() <= e {
                c0
            } else {
                continue;
            };
            let g = if dir == 0 { (other, best.1) } else { (best.0, other) };
            let uv2 = project_uv(self.s, q, Some(g));
            if self.s.point(uv2.0, uv2.1).distance(q) < self.s.point(best.0, best.1).distance(q) {
                best = uv2;
            }
        }
        best
    }
    fn nearest(&self, q: Vec3) -> (f64, f64) {
        let g = self.grid.get_or_init(|| {
            let (u0, u1) = self.s.domain_u();
            let (v0, v1) = self.s.domain_v();
            // at least 24 steps, and two per CV (long strips of many spans: a coarse grid let Newton end on an
            // edge, and a whole STEP face loop with it)
            let (nu, nv) = ((2 * self.s.count_u).clamp(24, 400), (2 * self.s.count_v).clamp(24, 400));
            let mut g = Vec::with_capacity((nu + 1) * (nv + 1));
            for i in 0..=nu {
                for j in 0..=nv {
                    let uu = u0 + (u1 - u0) * i as f64 / nu as f64;
                    let vv = v0 + (v1 - v0) * j as f64 / nv as f64;
                    g.push((uu, vv, self.s.point(uu, vv)));
                }
            }
            g
        });
        let mut best = (g[0].0, g[0].1, f64::MAX);
        for &(u, v, p) in g {
            let d = p.distance(q);
            if d < best.2 {
                best = (u, v, d);
            }
        }
        (best.0, best.1)
    }
    pub(crate) fn project(&self, q: Vec3, guess: Option<(f64, f64)>) -> (f64, f64) {
        if let Some(g) = guess {
            let uv = self.across_seam(q, project_uv(self.s, q, Some(g)));
            if self.s.point(uv.0, uv.1).distance(q) <= self.tol {
                return uv;
            }
            // a jump (or a closer part of the surface): from the grid as well, the nearer of the two
            let uv2 = self.across_seam(q, project_uv(self.s, q, Some(self.nearest(q))));
            return if self.s.point(uv2.0, uv2.1).distance(q) < self.s.point(uv.0, uv.1).distance(q) { uv2 } else { uv };
        }
        self.across_seam(q, project_uv(self.s, q, Some(self.nearest(q))))
    }
}

/// Whether the side at the start (`first`) or the end of u (`along_u`) or v is closed to a point (a dome's tip, up to rounding).
pub(crate) fn pole_side(s: &NurbsSurface, along_u: bool, first: bool) -> bool {
    let (n, m) = (s.count_u, s.count_v);
    let (rows, across) = if along_u { (n, m) } else { (m, n) };
    let cv = |row: usize, k: usize| if along_u { s.points[row * m + k] } else { s.points[k * m + row] };
    let (row, far) = if first { (0, rows - 1) } else { (rows - 1, 0) };
    let tip = cv(row, 0);
    let size = [0, across / 2, across - 1].into_iter().map(|k| cv(far, k).distance(tip)).fold(0.0, f64::max);
    size > 0.0 && (1..across).all(|k| cv(row, k).distance(tip) <= 1e-9 * size)
}

/// Places beside a side of the surface that is closed to a point (a dome's tip), when (u, v) lies on it: the row next to it.
pub(crate) fn beside_pole(s: &NurbsSurface, (u, v): (f64, f64)) -> Vec<(f64, f64)> {
    let mut out = Vec::new();
    for along_u in [true, false] {
        let (t, (lo, hi), (o0, o1)) = if along_u { (u, s.domain_u(), s.domain_v()) } else { (v, s.domain_v(), s.domain_u()) };
        let first = t - lo <= 1e-6 * (hi - lo);
        if !first && hi - t > 1e-6 * (hi - lo) {
            continue;
        }
        if pole_side(s, along_u, first) {
            let x = if first { lo + 0.02 * (hi - lo) } else { hi - 0.02 * (hi - lo) };
            out.extend((0..=6).map(|k| o0 + (o1 - o0) * k as f64 / 6.0).map(|y| if along_u { (x, y) } else { (y, x) }));
        }
    }
    out
}

/// (u, v) of the point on the surface closest to q (Newton, from a grid or the previous guess). A start on a side that is closed to a point
/// is tried from the places beside it as well: along such a side only rounding is left of the direction, and the search ran off with it (points
/// on a dome near its tip came out up to 3.4 mm away).
pub fn project_uv(s: &NurbsSurface, q: Vec3, guess: Option<(f64, f64)>) -> (f64, f64) {
    match guess {
        Some(g) => project_from_place(s, q, g),
        None => with_grid(s, |grid| grid.project(s, q)),
    }
}

fn project_from_place(s: &NurbsSurface, q: Vec3, place: (f64, f64)) -> (f64, f64) {
    let (start, mut best) = project_from(s, q, place);
    let mut beside = beside_pole(s, start);
    if beside.is_empty() {
        beside = beside_pole(s, best);              // (stopped at the tip on its way to the other side of the dome)
    }
    if !beside.is_empty() {
        let mut dist = s.point(best.0, best.1).distance(q);
        for b in beside {
            let w = project_down(s, q, b);
            let d = s.point(w.0, w.1).distance(q);
            if d < dist * (1.0 - 1e-9) {
                (best, dist) = (w, d);
            }
        }
    }
    best
}

/// The 25 x 25 points of a surface that a search without a guess starts from.
pub(crate) struct StartGrid {
    at: Vec<((f64, f64), Vec3)>,
    /// The way to the farthest of the points around each.
    way: Vec<f64>,
    /// The surface has ridges (inner knots repeated degree times), where a search stops.
    pub(crate) ridged: bool,
}

const GRID: usize = 25;

impl StartGrid {
    pub(crate) fn new(s: &NurbsSurface) -> Self {
        let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
        let at = |i: usize, lo: f64, hi: f64| lo + (hi - lo) * i as f64 / (GRID - 1) as f64;
        let ridge = |k: &[f64], d: usize| k[d + 1..k.len() - d - 1].windows(d).any(|w| w[0] == w[d - 1]);
        let at: Vec<_> = (0..GRID * GRID).map(|k| (at(k / GRID, u0, u1), at(k % GRID, v0, v1))).map(|(u, v)| ((u, v), s.point(u, v))).collect();
        StartGrid {
            way: (0..at.len()).map(|k| Self::around(k).map(|n| at[n].1.distance(at[k].1)).fold(0.0, f64::max)).collect(),
            at,
            ridged: ridge(&s.knots_u, s.degree_u) || ridge(&s.knots_v, s.degree_v),
        }
    }

    /// The numbers of the points beside point k, itself included.
    fn around(k: usize) -> impl Iterator<Item = usize> {
        let ends = |i: usize| i.max(1) - 1..=(i + 1).min(GRID - 1);
        let across = ends(k % GRID);
        ends(k / GRID).flat_map(move |a| across.clone().map(move |b| a * GRID + b))
    }

    fn distances(&self, q: Vec3) -> Vec<f64> {
        self.at.iter().map(|(_, p)| p.distance(q)).collect()
    }

    /// project_uv without a guess.
    pub(crate) fn project(&self, s: &NurbsSurface, q: Vec3) -> (f64, f64) {
        let dist = self.distances(q);
        let mut first = 0;
        for (k, d) in dist.iter().enumerate() {
            if *d < dist[first] {
                first = k;
            }
        }
        let best = project_from_place(s, q, self.at[first].0);
        self.valleys(s, q, &dist, s.point(best.0, best.1).distance(q), Some(best), |_| true).unwrap_or(best)
    }

    /// The nearest place that `take` accepts and that is nearer than `near`, for a search whose own result is not accepted.
    pub(crate) fn nearest_of(&self, s: &NurbsSurface, q: Vec3, near: f64, take: impl Fn((f64, f64)) -> bool) -> Option<(f64, f64)> {
        self.valleys(s, q, &self.distances(q), near, None, take)
    }

    /// The search from every point that is nearer than its neighbours, where the surface around it may come nearer than `near`: of two
    /// places at nearly the same distance the one with the nearer grid point need not be the nearer place. `known`: the place found already.
    fn valleys(&self, s: &NurbsSurface, q: Vec3, dist: &[f64], mut near: f64, known: Option<(f64, f64)>, take: impl Fn((f64, f64)) -> bool) -> Option<(f64, f64)> {
        let mut starts: Vec<(f64, usize)> = Vec::new();
        for (k, d) in dist.iter().enumerate() {
            // (the foot of q lies at most half way to the farthest neighbour; some more, and the height of an arc over it)
            let way = self.way[k];
            if *d >= near + 0.7 * way {
                continue;
            }
            let bound = (d * d - 0.36 * way * way).max(0.0).sqrt() - 0.1 * way;
            if bound >= near || Self::around(k).any(|n| dist[n] < *d) {
                continue;
            }
            let ends = |i: usize| (i.max(1) - 1, (i + 1).min(GRID - 1));
            let ((i0, i1), (j0, j1)) = (ends(k / GRID), ends(k % GRID));
            let ((a, c), (b, e)) = (self.at[i0 * GRID + j0].0, self.at[i1 * GRID + j1].0);
            if !known.is_some_and(|(u, v)| a <= u && u <= b && c <= v && v <= e) {
                starts.push((bound, k));
            }
        }
        if starts.is_empty() || near <= 1e-9 * s.points.iter().fold(0.0f64, |m, x| m.max(x.distance(s.points[0]))) {
            return None;
        }
        starts.sort_by(|a, b| a.0.total_cmp(&b.0));
        starts.truncate(6);                                         // (a sphere's middle: every place is as near as the others)
        let mut found = None;
        for (bound, k) in starts {
            if bound >= near {
                break;
            }
            let w = project_down(s, q, self.at[k].0);
            let d = s.point(w.0, w.1).distance(q);
            if d < near * (1.0 - 1e-9) && take(w) {
                near = d;
                found = Some(w);
            }
        }
        found
    }
}

thread_local! {
    /// The grids of the surfaces [`project_uv`] was asked about last, the latest first. They are kept: a fillet asks for hundreds of places on
    /// the same four surfaces, and working the points out was nearly all of the time.
    static STARTS: std::cell::RefCell<Vec<(NurbsSurface, StartGrid)>> = const { std::cell::RefCell::new(Vec::new()) };
}

pub(crate) fn with_grid<R>(s: &NurbsSurface, f: impl FnOnce(&StartGrid) -> R) -> R {
    STARTS.with_borrow_mut(|kept| {
        match kept.iter().position(|(k, _)| k == s) {
            Some(k) => kept[..=k].rotate_right(1),
            None => {
                kept.truncate(7);
                kept.insert(0, (s.clone(), StartGrid::new(s)));
            }
        }
        f(&kept[0].1)
    })
}

/// The start and the end of project_uv's search from one place.
fn project_from(s: &NurbsSurface, q: Vec3, start: (f64, f64)) -> ((f64, f64), (f64, f64)) {
    let (u0, u1) = s.domain_u();
    let (v0, v1) = s.domain_v();
    let (mut u, mut v) = start;
    let (mut first, mut last, mut converged) = (None, f64::MAX, false);
    // whether the search may stop here: no way nearer in the parameters that are free to go it
    let ended = |u: f64, v: f64, r: Vec3, su: Vec3, sv: Vec3| {
        let still = |x: f64, (lo, hi): (f64, f64), g: f64, len: f64| g.abs() <= len * (1e-6 * r.norm() + 1e-12 * (len * (hi - lo) + q.norm())) || (x <= lo && g > 0.0) || (x >= hi && g < 0.0);
        still(u, (u0, u1), r.dot(su), su.norm()) && still(v, (v0, v1), r.dot(sv), sv.norm())
    };
    let mut short = false;
    for _ in 0..30 {
        let d = s.derivs2(u, v, 2);
        let r = d[0][0] - q;
        last = r.norm();
        first.get_or_insert(last);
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
        let mut du = (c * f - b * g) / det;
        let mut dv = (a * g - b * f) / det;
        // a step that leaves the domain in one parameter only: that parameter stays on its bound and the other
        // takes the 1-D Newton step along the boundary (the coupled step's other half assumed the first would move
        // and stopped short of the edge's own closest point: a gap check's plate edge came out 5 mm too far)
        let u_out = u - du < u0 || u - du > u1;
        let v_out = v - dv < v0 || v - dv > v1;
        if u_out && !v_out && c > 1e-300 {
            dv = g / c;
        } else if v_out && !u_out && a > 1e-300 {
            du = f / a;
        }
        let (nu, nv) = ((u - du).clamp(u0, u1), (v - dv).clamp(v0, v1));
        // the step actually taken: on a boundary the clamped step stops moving while du does not shrink (it
        // ran all 30 iterations for every point of an edge on the boundary: 230 s for a 90 MB B-rep file)
        let done = (nu - u).abs() <= 1e-14 * (u1 - u0) && (nv - v).abs() <= 1e-14 * (v1 - v0);
        u = nu;
        v = nv;
        if done {
            converged = true;
            short = !ended(u, v, r, su, sv);
            break;
        }
    }
    // Newton can leave the valley it started in: when it ends farther away than it began, go down from the start in
    // steps that only get closer
    let first = first.unwrap_or(f64::MAX);
    let last = if converged { last } else { s.point(u, v).distance(q) };
    if last > first * (1.0 + 1e-12) {
        return (start, project_down(s, q, start));
    }
    if !converged {
        let d = s.derivs2(u, v, 1);
        short = !ended(u, v, d[0][0] - q, d[1][0], d[0][1]);
    }
    if short {
        // (both parameters held at a corner, or going to and fro between two bounds: on a surface whose sides meet at a few degrees the
        // nearest place is along the edge from there, a fillet's contact was taken for a place on the surface up to 7 mm beyond its edge)
        let w = project_down(s, q, (u, v));
        if s.point(w.0, w.1).distance(q) < last {
            return (start, w);
        }
    }
    (start, (u, v))
}

/// The local minimum of the distance below (u, v): Newton steps (Gauss-Newton where the distance is not convex),
/// halved until they get closer; a parameter that would leave the domain stays on its bound.
fn project_down(s: &NurbsSurface, q: Vec3, start: (f64, f64)) -> (f64, f64) {
    project_down_in(s, q, start, s.domain_u(), s.domain_v())
}

/// As project_down, on the part of the surface between the parameters given.
pub(crate) fn project_down_in(s: &NurbsSurface, q: Vec3, start: (f64, f64), (u0, u1): (f64, f64), (v0, v1): (f64, f64)) -> (f64, f64) {
    // (a grid's last point can lie one rounding below the end: it is on the bound)
    let onto = |x: f64, lo: f64, hi: f64| if x - lo <= 1e-14 * (hi - lo) { lo } else if hi - x <= 1e-14 * (hi - lo) { hi } else { x };
    let (mut u, mut v) = (onto(start.0, u0, u1), onto(start.1, v0, v1));
    for _ in 0..60 {
        let d = s.derivs2(u, v, 2);
        let r = d[0][0] - q;
        let (su, sv) = (d[1][0], d[0][1]);
        let (f, g) = (r.dot(su), r.dot(sv));
        let (ea, eb, ec) = (su.dot(su), su.dot(sv), sv.dot(sv));
        let (a, b, c) = (ea + r.dot(d[2][0]), eb + r.dot(d[1][1]), ec + r.dot(d[0][2]));
        let (whole_a, whole_c) = (a, c);
        let convex = a > 0.0 && c > 0.0 && a * c - b * b > 1e-6 * a * c;
        let (a, b, c) = if convex { (a, b, c) } else { (ea * (1.0 + 1e-6), eb, ec * (1.0 + 1e-6)) };
        // a parameter on its bound and pushed outwards is held there
        let hold_u = (u <= u0 && f > 0.0) || (u >= u1 && f < 0.0) || a <= 1e-300;
        let hold_v = (v <= v0 && g > 0.0) || (v >= v1 && g < 0.0) || c <= 1e-300;
        let (mut du, mut dv) = match (hold_u, hold_v) {
            (true, true) => break,
            // (along the bound only its own curvature counts)
            (true, false) => (0.0, g / if whole_c > 1e-3 * ec { whole_c } else { c }),
            (false, true) => (f / if whole_a > 1e-3 * ea { whole_a } else { a }, 0.0),
            _ => {
                let det = a * c - b * b;
                ((c * f - b * g) / det, (a * g - b * f) / det)
            }
        };
        if !du.is_finite() || !dv.is_finite() {
            break;
        }
        let mut moved = false;
        for _ in 0..40 {
            let (nu, nv) = ((u - du).clamp(u0, u1), (v - dv).clamp(v0, v1));
            if s.point(nu, nv).distance(q) < r.norm() {
                moved = (nu - u).abs() > 1e-14 * (u1 - u0) || (nv - v).abs() > 1e-14 * (v1 - v0);
                u = nu;
                v = nv;
                break;
            }
            du *= 0.5;
            dv *= 0.5;
        }
        if !moved {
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
    let ptext: Vec<(usize, String)> = ptext.into_iter().collect();
    let parsed = crate::par::map(&ptext, 256, |(de, t)| (*de, parse_params(t, pdelim, rdelim)));
    let params: HashMap<usize, Vec<String>> = parsed.into_iter().collect();
    let _ = &s_lines;
    let mut rd = Reader { dirs, params, warnings: Vec::new(), unit_mm, notes: Default::default() };
    let mut used: std::collections::HashSet<usize> = std::collections::HashSet::new();
    let mut faces = Vec::new();
    let mut base_of: HashMap<usize, usize> = HashMap::new(); // 128 under a 144 -> the 144
    let mut keys: Vec<usize> = rd.dirs.keys().copied().collect();
    keys.sort();
    for &de in &keys {
        if rd.etype(de) == 118 && rd.ruled_arc_mismatch(de) {
            rd.warnings.push(format!("ruled surface {de}: equal arc length rulings read as equal parameter rulings"));
        }
    }
    let trimmed: Vec<usize> = keys.iter().copied().filter(|&de| matches!(rd.etype(de), 144 | 143)).collect();
    let mut warns: Vec<String> = Vec::new();
    for (de, t) in trimmed.iter().zip(crate::par::map(&trimmed, 16, |&de| rd.trimmed_face(de))) {
        warns.extend(t.warnings);
        used.extend(t.used);
        if let Some(f) = t.face {
            base_of.insert(t.base, *de);
            faces.push(f);
        }
    }
    rd.warnings.extend(warns);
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
    let faces510: Vec<usize> = keys.iter().copied().filter(|&de| rd.etype(de) == 510).collect();
    for (&de, face) in faces510.iter().zip(crate::par::map(&faces510, 16, |&de| rd.brep_face(de))) {
        match face {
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
    let mut shell_ents: Vec<(usize, Option<usize>)> = Vec::new(); // per shell: its 514 and the 186 around it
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
        shell_ents.push((de, solid));
        shells.push((name, members));
    }
    // untrimmed surfaces not used by a 144, and independent (status: not subordinate) or in a subfigure
    let subfigs = rd.subfigures();
    let in_subfig: std::collections::HashSet<usize> = subfigs.values().flatten().copied().collect();
    let mut curves = Vec::new();
    let mut points = Vec::new();
    // what curves and surfaces are built on belongs to them; a free composite curve brings its parts itself
    for &de in &keys {
        match rd.etype(de) {
            102 => {
                let p = rd.p(de).cloned().unwrap_or_default();
                used.extend((0..cnt(pget(&p, 1)).min(p.len())).map(|k| cnt(pget(&p, 2 + k))));
            }
            130 => used.extend(rd.p(de).map(|p| [cnt(pget(p, 1)), cnt(pget(p, 3))]).into_iter().flatten().filter(|&c| c != de)),
            140 => used.extend(rd.p(de).map(|p| cnt(pget(p, 5))).filter(|&c| c != de)),
            _ => {}
        }
    }
    let mut composites: HashMap<usize, Vec<usize>> = HashMap::new(); // free 102 -> the entities of its curves
    let mut skipped: Vec<(i64, usize)> = Vec::new();
    for &de in &keys {
        let d = &rd.dirs[&de];
        // physically dependent (01, 03) on an entity that did not use it; definitions (02) and parameter-space curves (05)
        let (sub, usage) = (&d.status[2..4], &d.status[4..6]);
        let dependent = (matches!(sub, "01" | "03") || matches!(usage, "02" | "05")) && !in_subfig.contains(&de);
        if used.contains(&de) || dependent {
            continue;
        }
        if d.etype == 108 && d.form == 1 {
            // a bounded plane: trimmed by its closed curve
            let ptr = rd.p(de).map_or(0, |p| cnt(pget(p, 5)));
            let p3 = if ptr != 0 { rd.boundary_points(ptr) } else { Vec::new() };
            match rd.plane108(de, &p3) {
                Ok(s) => {
                    let proj = Projector::new(&s);
                    let mut lp: Vec<(f64, f64)> = Vec::new();
                    let mut guess = None;
                    for q in &p3 {
                        let uv = proj.project(*q, guess);
                        guess = Some(uv);
                        push_unique(&mut lp, uv);
                    }
                    let label = rd.name(de).unwrap_or_else(|| format!("srf{de}"));
                    let meta = rd.meta(de);
                    faces.push(ImportedFace { label, surface: s, loops: vec![lp], natural: false, color: meta.color, meta });
                }
                Err(e) => rd.warnings.push(format!("plane {de}: {e}")),
            }
        } else if matches!(d.etype, 128 | 120 | 122 | 118 | 114 | 140) {
            match rd.surface(de) {
                Ok(s) => {
                    let label = rd.name(de).unwrap_or_else(|| format!("srf{de}"));
                    let lp = natural_loop(&s);
                    let meta = rd.meta(de);
                    faces.push(ImportedFace { label, surface: s, loops: vec![lp], natural: true, color: meta.color, meta });
                }
                Err(e) => rd.warnings.push(format!("surface {de}: {e}")),
            }
        } else if matches!(d.etype, 100 | 102 | 104 | 106 | 110 | 112 | 126 | 130) {
            // exact curves (arcs and conics rational; Alias reads them as degree 2 curves); a composite curve as its
            // parts in a group (Alias' documentation: "B-spline curves (group)")
            if d.etype == 106 && !matches!(d.form, 0..=3 | 11..=13 | 63) {
                continue; // drafting (centre lines, sections, witness lines)
            }
            if d.etype == 102 {
                // without corners: one curve, as Alias 2027.1 makes it; else its parts in a group
                if let Some(curve) = rd.smooth102(de) {
                    let label = rd.name(de).unwrap_or_else(|| format!("crv{de}"));
                    curves.push(ImportedCurve { label, curve, meta: rd.meta(de) });
                    continue;
                }
            }
            let parts = if d.etype == 102 { rd.composite_parts(de) } else { Ok(vec![(de, Xf::ident())]) };
            let parts = match parts {
                Ok(p) => p,
                Err(e) => {
                    rd.warnings.push(format!("curve {de}: {e}"));
                    continue;
                }
            };
            let mut made = Vec::new();
            for (c, outer) in parts {
                if c != de && matches!(rd.etype(c), 116 | 132) {
                    continue;
                }
                match rd.free_curve(c) {
                    Ok(mut k) => {
                        if c != de {
                            k.points.iter_mut().for_each(|q| *q = outer.apply(*q));
                        }
                        let label = rd.name(c).or_else(|| rd.name(de)).unwrap_or_else(|| format!("crv{c}"));
                        let mut meta = rd.meta(c);
                        if c != de {
                            instance_meta(&mut meta, &rd.meta(de));
                        }
                        made.push(c);
                        curves.push(ImportedCurve { label, curve: k, meta });
                    }
                    Err(e) => rd.warnings.push(format!("curve {c}: {e}")),
                }
            }
            if d.etype == 102 {
                composites.insert(de, made);
            }
        } else if d.etype == 116 {
            if let Ok(point) = rd.point116(de) {
                let label = rd.name(de).unwrap_or_else(|| format!("pnt{de}"));
                points.push(ImportedPoint { label, point, meta: rd.meta(de) });
            }
        } else if d.etype == 184 {
            // a solid assembly: its solids are read where they are
            let p = rd.p(de).cloned().unwrap_or_default();
            let n = cnt(pget(&p, 1)).min(p.len());
            if (0..n).any(|k| cnt(pget(&p, 2 + n + k)) != 0) {
                rd.warnings.push(format!("solid assembly {de}: its solids are read without their placements"));
            }
        } else if extra::geometry_name(d.etype).is_some() {
            skipped.push((d.etype, de));
        }
    }
    let lines = rd.unread(&skipped);
    rd.warnings.extend(lines);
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
            .flat_map(|m| shell_of.get(&m).or(composites.get(&m)).cloned().unwrap_or_else(|| vec![base_of.get(&m).copied().unwrap_or(m)]))
            .collect();
        groups.push((rd.name(de).unwrap_or_else(|| format!("group{de}")), members));
    }
    // a composite curve in no group and no subfigure: a group of its own
    let grouped: std::collections::HashSet<usize> = groups.iter().flat_map(|g| g.1.iter().copied()).collect();
    for &de in &keys {
        if let Some(parts) = composites.get(&de).filter(|p| p.len() > 1 && !in_subfig.contains(&de) && !grouped.contains(&p[0])) {
            groups.push((rd.name(de).unwrap_or_else(|| format!("curves{de}")), parts.clone()));
        }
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
    let mut group_parents: Vec<Option<usize>> = Vec::new();
    if !subfigs.is_empty() {
        let inst = Instancer { rd: &rd, subfigs: &subfigs, shell_of: &shell_of, shell_ents: &shell_ents };
        let (f, c, pt, s, g, gp, w) = inst.expand(faces, curves, points, shells, &keys);
        faces = f;
        curves = c;
        points = pt;
        shells = s;
        let base = groups.len();
        group_parents.resize(base, None);
        group_parents.extend(gp.into_iter().map(|p| p.map(|i| i + base)));
        groups.extend(g);
        rd.warnings.extend(w);
    }
    group_parents.resize(groups.len(), None);
    let notes = std::mem::take(rd.notes.get_mut().unwrap_or_else(|e| e.into_inner()));
    rd.warnings.extend(notes.into_values());
    let mut m = IgesModel { faces, curves, points, unit_mm, warnings: rd.warnings, groups, group_parents, level_names, shells };
    sanitize(&mut m);
    Ok(m)
}

/// What reading one trimmed surface (144, 143) gives: the face, the entities it uses, its base surface.
#[derive(Default)]
struct Trimmed {
    face: Option<ImportedFace>,
    warnings: Vec<String>,
    used: Vec<usize>,
    base: usize,
}

impl Reader {
    /// One trimmed (144) or bounded (143) surface. Only reads, so that many can be built at once.
    fn trimmed_face(&self, de: usize) -> Trimmed {
        let bounded = self.etype(de) == 143;
        let mut out = Trimmed::default();
        let p = self.p(de).cloned().unwrap_or_default();
        let mut curves142: Vec<usize> = Vec::new();
        let (pts, natural);
        if bounded {
            // bounded surface (143): type, surface, N boundaries (141); none marked as the outer one
            pts = cnt(pget(&p, 2));
            let n = cnt(pget(&p, 3)).min(p.len());
            curves142.extend((0..n).map(|k| cnt(pget(&p, 4 + k))).filter(|&c| c != 0));
            natural = curves142.is_empty();
            for &b in &curves142 {
                out.used.push(b);
                for (crv, _, psc) in self.boundary_curves(b).unwrap_or_default() {
                    out.used.push(crv);
                    out.used.extend(psc);
                }
            }
        } else {
            pts = cnt(pget(&p, 1));
            let n1 = int(pget(&p, 2));
            let n2 = cnt(pget(&p, 3)).min(p.len());
            let pto = cnt(pget(&p, 4));
            natural = n1 == 0;
            // the trim curves in the file's parameters first (a surface of revolution is built over their angles)
            if !natural {
                curves142.push(pto);
                out.used.push(pto);
            }
            for k in 0..n2 {
                let pti = cnt(pget(&p, 5 + k));
                out.used.push(pti);
                curves142.push(pti);
            }
        }
        out.used.push(pts);
        let mut raws: Vec<Result<Option<Vec<(f64, f64)>>, Error>> = curves142.iter().map(|&c| self.loop_file(c)).collect();
        if bounded && raws.len() > 1 {
            // the widest boundary in the file's parameters is the outer one
            let size = |r: &Result<Option<Vec<(f64, f64)>>, Error>| match r {
                Ok(Some(l)) => uv_box_area(l),
                _ => -1.0,
            };
            let best = (0..raws.len()).max_by(|&a, &b| size(&raws[a]).total_cmp(&size(&raws[b]))).unwrap_or(0);
            raws.swap(0, best);
            curves142.swap(0, best);
        }
        let mut ready = None; // loops that are in the surface's parameters already
        let built = if self.etype(pts) == 108 {
            // a plane has no parameters of its own: bounded by its trim curves (model space), projected onto it
            let mut p3 = Vec::new();
            for &c in &curves142 {
                p3.extend(self.boundary_points(c));
            }
            for r in raws.iter_mut() {
                *r = Ok(None);
            }
            self.plane108(pts, &p3).map(|s| (s, UvMap::default()))
        } else if (190..=198).contains(&self.etype(pts)) {
            // an analytic surface: likewise, from its axis and radii
            let l3: Vec<Vec<Vec3>> = curves142.iter().map(|&c| self.boundary_points(c)).collect();
            match self.analytic_bounded(pts, &l3, !natural) {
                Ok((s, l, _)) => {
                    ready = Some(l);
                    Ok((s, UvMap::default()))
                }
                Err(e) => Err(e),
            }
        } else if let Some(rev) = self.revolution_under(pts) {
            let window = self.revolution_window(rev, &mut raws, natural);
            self.surface_window(pts, window, 0)
        } else {
            self.surface_mapped(pts)
        };
        let (mut surf, map) = match built {
            Ok(s) => s,
            Err(e) => {
                out.warnings.push(format!("trimmed surface {de}: {e}"));
                return out;
            }
        };
        let mut loops = Vec::new();
        if let Some(l) = ready {
            loops = l;
            raws.clear();
        } else if natural {
            if let Some(r) = map.own {
                // the part of its parameters the file's surface uses
                if curves142.is_empty() {
                    surf = extra::crop_surface(&surf, r);
                }
            }
            loops.push(match map.own {
                Some(r) if !curves142.is_empty() => rect_loop(r),
                _ => natural_loop(&surf),
            });
        }
        let what = if bounded { "bounded surface" } else { "trimmed surface" };
        for (k, (c, raw)) in curves142.iter().zip(raws).enumerate() {
            let outer = !natural && k == 0;
            match raw.and_then(|r| self.loop_uv(*c, r, &surf, &map)) {
                Ok(l) => loops.push(l),
                Err(e) if outer => {
                    out.warnings.push(format!("{what} {de}: {e}; using the natural boundary"));
                    loops.push(natural_loop(&surf));
                }
                Err(e) => out.warnings.push(format!("{what} {de}, hole {}: {e}", if natural { k } else { k - 1 })),
            }
        }
        if bounded && loops.len() > 1 {
            // projected boundaries: the widest in the surface's parameters is the outer one
            let best = (0..loops.len()).max_by(|&a, &b| uv_box_area(&loops[a]).total_cmp(&uv_box_area(&loops[b]))).unwrap_or(0);
            loops.swap(0, best);
        }
        let label = self
            .name_prop(de)
            .or_else(|| self.name_prop(pts))
            .or_else(|| self.name(de))
            .or_else(|| self.name(pts))
            .unwrap_or_else(|| format!("face{de}"));
        let mut meta = self.meta(de);
        if meta.level == 0 {
            meta.level = self.dirs.get(&pts).map_or(0, |b| b.level);
        }
        if meta.color.is_none() {
            meta.color = self.color(pts);
            meta.color_name = if meta.color.is_some() { self.color_name(pts) } else { String::new() };
        }
        out.base = pts;
        let natural = natural && loops.len() == 1; // (holes in an untrimmed surface are a trim)
        out.face = Some(ImportedFace { label, surface: surf, loops, natural, color: meta.color, meta });
        out
    }
}

/// Subfigure instances (408) of subfigure definitions (308), as CAD systems export assemblies: every part is a
/// definition in its own coordinates (its faces subordinate to it), placed once or more by instances (scale,
/// then translation, then the instance's matrix; instances inside definitions nest). The definitions' items are
/// replaced by one transformed copy per placement; each copy gets a DE number of its own (above the file's),
/// so its colour, layer and shell stay apart. Each top-level instance becomes a group named by its definition.
struct Instancer<'a> {
    rd: &'a Reader,
    subfigs: &'a HashMap<usize, Vec<usize>>,
    shell_of: &'a HashMap<usize, Vec<usize>>,
    shell_ents: &'a [(usize, Option<usize>)],
}

type Expanded = (Vec<ImportedFace>, Vec<ImportedCurve>, Vec<ImportedPoint>, Vec<(String, Vec<usize>)>, Vec<(String, Vec<usize>)>, Vec<Option<usize>>, Vec<String>);

impl Instancer<'_> {
    /// The faces, curves and shells a definition owns (directly, or through its solids, shells and groups),
    /// and the instances in it.
    fn owned(&self, def: usize, faces_of: &HashMap<usize, Vec<usize>>, curves_of: &HashMap<usize, Vec<usize>>)
        -> (Vec<usize>, Vec<usize>, Vec<usize>, Vec<usize>) {
        let (mut f, mut c, mut s, mut i) = (Vec::new(), Vec::new(), Vec::new(), Vec::new());
        // in the file's order (the stack takes the last first)
        let mut stack: Vec<usize> = self.subfigs.get(&def).cloned().unwrap_or_default();
        stack.reverse();
        let mut seen = std::collections::HashSet::new();
        while let Some(m) = stack.pop() {
            if !seen.insert(m) || seen.len() > 1_000_000 {
                continue;
            }
            match self.rd.etype(m) {
                408 => i.push(m),
                186 | 514 => {
                    for (k, (sh, solid)) in self.shell_ents.iter().enumerate() {
                        if *sh == m || *solid == Some(m) {
                            s.push(k);
                        }
                    }
                    for fd in self.shell_of.get(&m).into_iter().flatten() {
                        f.extend(faces_of.get(fd).into_iter().flatten().copied());
                    }
                }
                402 => {
                    let mut g = Vec::new();
                    self.rd.group_members(m, 0, &mut g);
                    stack.extend(g.into_iter().rev());
                }
                102 => stack.extend(self.rd.composite_parts(m).unwrap_or_default().into_iter().rev().map(|p| p.0)),
                _ => {
                    f.extend(faces_of.get(&m).into_iter().flatten().copied());
                    c.extend(curves_of.get(&m).into_iter().flatten().copied());
                }
            }
        }
        f.sort_unstable();
        f.dedup();
        s.sort_unstable();
        s.dedup();
        (f, c, s, i)
    }

    /// An instance's placement in its definition's parent coordinates.
    fn placement(&self, inst: usize) -> (usize, Xf) {
        let p = self.rd.p(inst).cloned().unwrap_or_default();
        let def = cnt(pget(&p, 1));
        let t = [num(pget(&p, 2)), num(pget(&p, 3)), num(pget(&p, 4))];
        let sv = pget(&p, 5).trim();
        let sc = if sv.is_empty() { 1.0 } else { num(sv) };
        let sc = if sc.is_finite() && sc != 0.0 { sc } else { 1.0 };
        let local = Xf { r: [[sc, 0.0, 0.0], [0.0, sc, 0.0], [0.0, 0.0, sc]], t };
        (def, local.then(&self.rd.transform(inst, 0)))
    }

    fn expand(&self, faces: Vec<ImportedFace>, curves: Vec<ImportedCurve>, points: Vec<ImportedPoint>, shells: Vec<(String, Vec<usize>)>, keys: &[usize]) -> Expanded {
        let mut warnings = Vec::new();
        let mut faces_of: HashMap<usize, Vec<usize>> = HashMap::new();
        for (k, f) in faces.iter().enumerate() {
            faces_of.entry(f.meta.de).or_default().push(k);
        }
        let mut curves_of: HashMap<usize, Vec<usize>> = HashMap::new();
        for (k, c) in curves.iter().enumerate() {
            curves_of.entry(c.meta.de).or_default().push(k);
        }
        // (points: looked up by the definitions' own lists)
        let point_at: HashMap<usize, usize> = points.iter().enumerate().map(|(k, p)| (p.meta.de, k)).collect();
        let points_in = |def: usize| -> Vec<usize> { self.subfigs.get(&def).into_iter().flatten().filter_map(|m| point_at.get(m).copied()).collect() };
        let owned: HashMap<usize, (Vec<usize>, Vec<usize>, Vec<usize>, Vec<usize>)> =
            self.subfigs.keys().map(|&d| (d, self.owned(d, &faces_of, &curves_of))).collect();
        let (mut in_def_f, mut in_def_c, mut in_def_s) = (vec![false; faces.len()], vec![false; curves.len()], vec![false; shells.len()]);
        let mut nested = std::collections::HashSet::new();
        for (f, c, s, i) in owned.values() {
            f.iter().for_each(|&k| in_def_f[k] = true);
            c.iter().for_each(|&k| in_def_c[k] = true);
            s.iter().for_each(|&k| in_def_s[k] = true);
            nested.extend(i.iter().copied());
        }
        let mut next_de = keys.last().copied().unwrap_or(0) + 1;
        let (mut of, mut oc, mut os, mut groups) = (Vec::new(), Vec::new(), Vec::new(), Vec::new());
        // what no definition owns stays as it is
        for (k, f) in faces.iter().enumerate() {
            if !in_def_f[k] {
                of.push(f.clone());
            }
        }
        for (k, c) in curves.iter().enumerate() {
            if !in_def_c[k] {
                oc.push(c.clone());
            }
        }
        let in_def_p: std::collections::HashSet<usize> = self.subfigs.keys().flat_map(|&d| points_in(d)).collect();
        let mut op: Vec<ImportedPoint> = points.iter().enumerate().filter(|(k, _)| !in_def_p.contains(k)).map(|(_, p)| p.clone()).collect();
        for (k, s) in shells.iter().enumerate() {
            if !in_def_s[k] {
                os.push(s.clone());
            }
        }
        let mut budget = 50_000_000usize; // copied CVs, against instance bombs in malformed files
        let mut name_count: HashMap<String, usize> = HashMap::new();
        // one group per instance, named by its definition, inside the group of the instance around it (as Alias
        // 2027.1, which shares a nested part's subtree between copies; here every copy gets its own groups)
        let mut parents: Vec<Option<usize>> = Vec::new();
        let tops: Vec<usize> = keys.iter().copied().filter(|&d| self.rd.etype(d) == 408 && !nested.contains(&d)).collect();
        let mut work: Vec<(usize, Xf, usize, Option<usize>, EntityMeta)> =
            tops.iter().rev().map(|&t| (t, Xf::ident(), 0usize, None, EntityMeta::default())).collect();
        while let Some((inst, outer, depth, parent, outer_meta)) = work.pop() {
            if budget == 0 {
                warnings.push("subfigure instances: too many copies, the rest left out".into());
                break;
            }
            let (def, local) = self.placement(inst);
            let Some((fs, cs, ss, is)) = owned.get(&def) else {
                warnings.push(format!("subfigure instance {inst}: no definition {def}"));
                continue;
            };
            if depth > 16 {
                warnings.push(format!("subfigure instance {inst}: nested too deep"));
                continue;
            }
            let mut inst_meta = self.rd.meta(inst);
            instance_meta(&mut inst_meta, &outer_meta);
            let m = local.then(&outer);
            let mut members = Vec::new();
            let mut renum: HashMap<usize, usize> = HashMap::new();
            for &k in fs {
                let src = &faces[k];
                budget = budget.saturating_sub(src.surface.points.len());
                if budget == 0 {
                    break;
                }
                let mut f = src.clone();
                f.surface.points.iter_mut().for_each(|p| *p = m.apply(*p));
                let de = *renum.entry(src.meta.de).or_insert_with(|| {
                    next_de += 2;
                    next_de
                });
                f.meta.de = de;
                instance_meta(&mut f.meta, &inst_meta);
                f.color = f.meta.color;
                members.push(de);
                of.push(f);
            }
            for &k in cs {
                let mut c = curves[k].clone();
                c.curve.points.iter_mut().for_each(|p| *p = m.apply(*p));
                next_de += 2;
                c.meta.de = next_de;
                instance_meta(&mut c.meta, &inst_meta);
                members.push(next_de);
                oc.push(c);
            }
            for k in points_in(def) {
                budget = budget.saturating_sub(1);
                let mut q = points[k].clone();
                q.point = m.apply(q.point);
                next_de += 2;
                q.meta.de = next_de;
                instance_meta(&mut q.meta, &inst_meta);
                members.push(next_de);
                op.push(q);
            }
            for &k in ss {
                let (name, fds) = &shells[k];
                os.push((name.clone(), fds.iter().filter_map(|d| renum.get(d).copied()).collect()));
            }
            // as Alias 2027.1 names them: the instance's own name (406 name property, else its entity label, e.g.
            // 'E19534-1'), else the definition's; characters other than letters, digits and _ become _, repeated
            // names are numbered Motor, Motor#2, Motor#3 in the file's order (checked on two files)
            let name = self.rd.name(inst).filter(|t| !t.trim().is_empty())
                .or_else(|| self.rd.p(def).and_then(|p| p.get(2).map(|v| str_param(v))).filter(|t| !t.is_empty()))
                .unwrap_or_else(|| format!("subfigure{def}"));
            let name = name.trim();
            let base: String = name.chars().map(|c| if c.is_ascii_alphanumeric() || c == '_' { c } else { '_' }).collect();
            let n = name_count.entry(base.clone()).or_insert(0usize);
            *n += 1;
            let name = if *n == 1 { base } else { format!("{base}#{n}") };
            let me = groups.len();
            groups.push((name, members));
            parents.push(parent);
            // nested instances next, in the file's order (the stack takes the last first)
            work.extend(is.iter().rev().map(|&i| (i, m, depth + 1, Some(me), inst_meta.clone())));
        }
        (of, oc, op, os, groups, parents, warnings)
    }
}

/// The area of a (u, v) polyline's bounding box.
fn uv_box_area(l: &[(f64, f64)]) -> f64 {
    let (mut a, mut b) = ((f64::MAX, f64::MAX), (f64::MIN, f64::MIN));
    for &(u, v) in l {
        a = (a.0.min(u), a.1.min(v));
        b = (b.0.max(u), b.1.max(v));
    }
    if l.is_empty() { 0.0 } else { (b.0 - a.0) * (b.1 - a.1) }
}

/// Most turns a surface of revolution is built over (trims winding round its axis; a guard against bad files).
const MAX_TURNS: f64 = 64.0;

/// A surface of revolution's start and terminate angles; more than a full turn (CAD exports write -0.0055 .. 2pi,
/// or several turns such as -6pi .. 9pi: the surface overlaps itself) is one full turn, unless its trims need more
/// (see revolution_window).
fn revolution_angles(sa: f64, ta: f64) -> (f64, f64) {
    let turn = 2.0 * std::f64::consts::PI;
    if ta - sa > turn && (ta - sa).is_finite() {
        (sa, sa + turn)
    } else {
        (sa, ta)
    }
}

/// A copy in an instance: the instance's level, colour and blanking where the item has none of its own.
fn instance_meta(m: &mut EntityMeta, inst: &EntityMeta) {
    if m.level == 0 {
        m.level = inst.level;
    }
    if m.color.is_none() {
        m.color = inst.color;
        m.color_name = inst.color_name.clone();
    }
    m.hidden |= inst.hidden;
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
    m.points.retain(|p| [p.point.x, p.point.y, p.point.z].iter().all(|c| c.is_finite() && c.abs() <= MAX_COORD));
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

/// A parameter-space line with its steps that go more than a quarter round a closed surface divided: `seam_loops` takes a
/// step of more than half the way for a jump across the seam, but a straight edge all the way round (a cylinder's rim from
/// u = 0 to 1 in one step) is a real one (the side of a can came in without area).
fn round_steps(l: &[(f64, f64)], s: &NurbsSurface, closed: [bool; 2]) -> Vec<(f64, f64)> {
    let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
    let mut out: Vec<(f64, f64)> = l.first().copied().into_iter().collect();
    for q in l.windows(2) {
        let (a, b) = (q[0], q[1]);
        let part = |on: bool, d: f64, w: f64| if on && w > 0.0 { (d.abs() / w * 4.0).ceil().clamp(1.0, 64.0) } else { 1.0 };
        let n = part(closed[0], b.0 - a.0, u1 - u0).max(part(closed[1], b.1 - a.1, v1 - v0)) as usize;
        for k in 1..n {
            let t = k as f64 / n as f64;
            out.push((a.0 + (b.0 - a.0) * t, a.1 + (b.1 - a.1) * t));
        }
        out.push(b);
    }
    out
}

pub fn natural_loop(s: &NurbsSurface) -> Vec<(f64, f64)> {
    let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
    rect_loop([u0, u1, v0, v1])
}

/// The border of a parameter range (u0, u1, v0, v1) as a closed polyline.
fn rect_loop([u0, u1, v0, v1]: [f64; 4]) -> Vec<(f64, f64)> {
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
