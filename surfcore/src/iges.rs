// SPDX-License-Identifier: Apache-2.0
//! Minimal IGES 5.3 writer: rational B-spline curves (entity 126), rational B-spline
//! surfaces (entity 128) and trimmed surfaces (entity 144 with 142 curves on surface whose
//! parameter-space curves are degree-1 B-splines through the trim polygon), units in millimetres.
//!
//! Purpose: get geometry from the add-on into Alias (File > Import) so that
//! Alias's own Surface Continuity / Deviation tools can judge it.

use crate::curve::NurbsCurve;
use crate::surface::NurbsSurface;

/// One entity to write, with an optional label (max 8 characters are kept).
pub enum Entity<'a> {
    Curve(&'a NurbsCurve, &'a str),
    Surface(&'a NurbsSurface, &'a str),
    /// Surface trimmed by closed (u, v) polygons: the first is the outer boundary, the others
    /// are holes. The polygons are open (the first point is not repeated at the end).
    Trimmed(&'a NurbsSurface, &'a [Vec<(f64, f64)>], &'a str),
}

/// One directory entry to write: entity type, parameters, label, status number.
struct Record {
    ty: u32,
    params: Vec<String>,
    label: String,
    status: &'static str,
}

/// Degree-1 B-spline through a closed (u, v) polygon (z = 0), for the parameter space.
fn uv_polyline_params(poly: &[(f64, f64)]) -> Vec<String> {
    let mut pts: Vec<(f64, f64)> = poly.to_vec();
    if let (Some(&a), Some(&b)) = (pts.first(), pts.last()) {
        if a != b {
            pts.push(a);
        }
    }
    let k = pts.len() - 1;
    let mut v = vec!["126".to_string(), k.to_string(), "1".into(), "1".into(), "1".into(), "1".into(), "0".into()];
    v.push("0.0".into());
    v.extend((0..=k).map(|i| real(i as f64)));
    v.push(real(k as f64));
    v.extend((0..=k).map(|_| "1.0".to_string()));
    for &(x, y) in &pts {
        v.extend([real(x), real(y), "0.0".to_string()]);
    }
    v.extend([real(0.0), real(k as f64), "0.0".into(), "0.0".into(), "1.0".into()]);
    v
}

pub struct IgesOptions {
    pub file_name: String,
    pub author: String,
    pub organization: String,
    /// Timestamp as YYYYMMDD.HHNNSS (IGES format). Pass a fixed value for reproducible files.
    pub timestamp: String,
    /// Model resolution in mm.
    pub resolution: f64,
}

impl Default for IgesOptions {
    fn default() -> Self {
        IgesOptions {
            file_name: "surfcore.igs".into(),
            author: "surfcore".into(),
            organization: "surfcore".into(),
            timestamp: "20260101.000000".into(),
            resolution: 1e-6,
        }
    }
}

fn hollerith(s: &str) -> String {
    format!("{}H{}", s.chars().count(), s)
}

fn real(x: f64) -> String {
    if x == 0.0 {
        return "0.0".into();
    }
    // 15 significant digits, IGES accepts the E exponent form
    let s = format!("{:.14E}", x);
    // trim trailing zeros of the mantissa: 1.50000000000000E0 -> 1.5E0
    if let Some(epos) = s.find('E') {
        let (mant, exp) = s.split_at(epos);
        let mant = mant.trim_end_matches('0');
        let mant = if mant.ends_with('.') { format!("{mant}0") } else { mant.to_string() };
        format!("{mant}{exp}")
    } else {
        s
    }
}

fn line(data: &str, section: char, seq: usize) -> String {
    format!("{:<72}{}{:>7}", data, section, seq)
}

/// Pack tokens into lines of at most `width` characters (tokens already carry their delimiter).
fn pack(tokens: &[String], width: usize) -> Vec<String> {
    let mut lines = vec![];
    let mut cur = String::new();
    for t in tokens {
        if !cur.is_empty() && cur.len() + t.len() > width {
            lines.push(std::mem::take(&mut cur));
        }
        if t.len() > width {
            // very long token (only possible with absurd labels): hard split
            let mut rest = t.as_str();
            while rest.len() > width {
                let (a, b) = rest.split_at(width);
                lines.push(a.to_string());
                rest = b;
            }
            cur.push_str(rest);
        } else {
            cur.push_str(t);
        }
    }
    if !cur.is_empty() {
        lines.push(cur);
    }
    lines
}

fn with_delims(values: Vec<String>) -> Vec<String> {
    let n = values.len();
    values
        .into_iter()
        .enumerate()
        .map(|(i, v)| if i + 1 == n { format!("{v};") } else { format!("{v},") })
        .collect()
}

fn curve_params(c: &NurbsCurve) -> Vec<String> {
    let k = c.points.len() - 1;
    let m = c.degree;
    let mut v = vec!["126".to_string(), k.to_string(), m.to_string()];
    let planar = 0; // not flagged as planar; the receiver computes it
    v.push(planar.to_string());
    v.push("0".into()); // open
    v.push(if c.is_rational() { "0" } else { "1" }.into()); // 1 = polynomial
    v.push("0".into()); // non-periodic
    v.extend(c.knots.iter().map(|&x| real(x)));
    v.extend((0..=k).map(|i| real(c.weight(i))));
    for p in &c.points {
        v.push(real(p.x));
        v.push(real(p.y));
        v.push(real(p.z));
    }
    let (a, b) = c.domain();
    v.push(real(a));
    v.push(real(b));
    v.extend(["0.0".to_string(), "0.0".into(), "1.0".into()]); // unit normal (ignored when not planar)
    v
}

fn surface_params(s: &NurbsSurface) -> Vec<String> {
    let (k1, k2) = (s.count_u - 1, s.count_v - 1);
    let mut v = vec![
        "128".to_string(),
        k1.to_string(),
        k2.to_string(),
        s.degree_u.to_string(),
        s.degree_v.to_string(),
        "0".into(),
        "0".into(),
        if s.is_rational() { "0" } else { "1" }.into(),
        "0".into(),
        "0".into(),
    ];
    v.extend(s.knots_u.iter().map(|&x| real(x)));
    v.extend(s.knots_v.iter().map(|&x| real(x)));
    // IGES order: first index (u) varies fastest
    for j in 0..s.count_v {
        for i in 0..s.count_u {
            v.push(real(s.weight(i, j)));
        }
    }
    for j in 0..s.count_v {
        for i in 0..s.count_u {
            let p = s.cp(i, j);
            v.push(real(p.x));
            v.push(real(p.y));
            v.push(real(p.z));
        }
    }
    let (u0, u1) = s.domain_u();
    let (v0, v1) = s.domain_v();
    v.extend([real(u0), real(u1), real(v0), real(v1)]);
    v
}

/// Write entities to an IGES string.
pub fn write_iges(entities: &[Entity], opts: &IgesOptions) -> String {
    let mut out: Vec<String> = vec![];

    // Start section
    let start = ["Exported by surfcore (open-source NURBS core). Units: mm."];
    for (i, s) in start.iter().enumerate() {
        out.push(line(s, 'S', i + 1));
    }

    // Global section
    let max_coord = entities
        .iter()
        .flat_map(|e| match e {
            Entity::Curve(c, _) => c.points.clone(),
            Entity::Surface(s, _) | Entity::Trimmed(s, _, _) => s.points.clone(),
        })
        .map(|p| p.x.abs().max(p.y.abs()).max(p.z.abs()))
        .fold(0.0, f64::max);
    let g = vec![
        "1H,".to_string(),
        "1H;".into(),
        hollerith("surfcore"),
        hollerith(&opts.file_name),
        hollerith("surfcore"),
        hollerith(env!("CARGO_PKG_VERSION")),
        "32".into(),
        "38".into(),
        "6".into(),
        "308".into(),
        "15".into(),
        hollerith("surfcore"),
        "1.0".into(),
        "2".into(), // units flag: millimetres
        hollerith("MM"),
        "1".into(),
        "1.0".into(),
        hollerith(&opts.timestamp),
        real(opts.resolution),
        real(max_coord.max(1.0)),
        hollerith(&opts.author),
        hollerith(&opts.organization),
        "11".into(), // IGES 5.3
        "0".into(),
        hollerith(&opts.timestamp),
    ];
    let g_lines = pack(&with_delims(g), 72);
    for (i, l) in g_lines.iter().enumerate() {
        out.push(line(l, 'G', i + 1));
    }

    // Records: referenced entities come before the entity that points at them
    let clean = |l: &str| -> String { l.chars().filter(|c| c.is_ascii_graphic()).take(8).collect() };
    let mut recs: Vec<Record> = vec![];
    let de_of = |index: usize| (2 * index + 1).to_string();
    for e in entities {
        match e {
            Entity::Curve(c, l) => recs.push(Record { ty: 126, params: curve_params(c), label: clean(l), status: "00000000" }),
            Entity::Surface(s, l) => recs.push(Record { ty: 128, params: surface_params(s), label: clean(l), status: "00000000" }),
            Entity::Trimmed(s, loops, l) => {
                let loops: Vec<&Vec<(f64, f64)>> = loops.iter().filter(|lp| lp.len() >= 3).collect();
                if loops.is_empty() {
                    recs.push(Record { ty: 128, params: surface_params(s), label: clean(l), status: "00000000" });
                    continue;
                }
                let srf = recs.len();
                recs.push(Record { ty: 128, params: surface_params(s), label: clean(l), status: "00010000" });
                let mut cos = vec![];
                for lp in loops {
                    let uv = recs.len();
                    recs.push(Record { ty: 126, params: uv_polyline_params(lp), label: String::new(), status: "00010500" });
                    cos.push(recs.len());
                    // 142: creation unspecified, surface, parameter-space curve, no model curve, prefer parameter space
                    recs.push(Record {
                        ty: 142,
                        params: vec!["142".into(), "0".into(), de_of(srf), de_of(uv), "0".into(), "1".into()],
                        label: String::new(),
                        status: "00010000",
                    });
                }
                let mut p = vec!["144".to_string(), de_of(srf), "1".into(), (cos.len() - 1).to_string(), de_of(cos[0])];
                p.extend(cos[1..].iter().map(|&i| de_of(i)));
                recs.push(Record { ty: 144, params: p, label: clean(l), status: "00000000" });
            }
        }
    }

    // Parameter data (so directory entries can point at it)
    let mut p_lines: Vec<(String, usize)> = vec![]; // (64-col data, DE pointer)
    let mut de_records: Vec<(u32, usize, usize, String, &str)> = vec![]; // (type, P start, P count, label, status)
    for (n, r) in recs.iter().enumerate() {
        let de_ptr = 2 * n + 1;
        let lines = pack(&with_delims(r.params.clone()), 64);
        let start = p_lines.len() + 1;
        for l in &lines {
            p_lines.push((l.clone(), de_ptr));
        }
        de_records.push((r.ty, start, lines.len(), r.label.clone(), r.status));
    }

    // Directory entries
    let f8 = |s: String| format!("{:>8}", s);
    for (n, (ty, pstart, pcount, label, status)) in de_records.iter().enumerate() {
        let seq = 2 * n + 1;
        let l1 = [
            f8(ty.to_string()),
            f8(pstart.to_string()),
            f8("0".into()),
            f8("1".into()),
            f8("0".into()),
            f8("0".into()),
            f8("0".into()),
            f8("0".into()),
            status.to_string(),
        ]
        .concat();
        let l2 = [
            f8(ty.to_string()),
            f8("0".into()),
            f8("0".into()),
            f8(pcount.to_string()),
            f8("0".into()),
            f8("".into()),
            f8("".into()),
            f8(label.clone()),
            f8("0".into()),
        ]
        .concat();
        out.push(line(&l1, 'D', seq));
        out.push(line(&l2, 'D', seq + 1));
    }

    for (i, (data, de)) in p_lines.iter().enumerate() {
        let body = format!("{:<64} {:>7}", data, de);
        out.push(line(&body, 'P', i + 1));
    }

    let t = format!(
        "S{:>7}G{:>7}D{:>7}P{:>7}",
        start.len(),
        g_lines.len(),
        de_records.len() * 2,
        p_lines.len()
    );
    out.push(line(&t, 'T', 1));
    let mut s = out.join("\n");
    s.push('\n');
    s
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::Vec3;

    #[test]
    fn lines_are_80_columns_and_sections_counted() {
        let c = NurbsCurve::bezier(vec![Vec3::new(0.0, 0.0, 0.0), Vec3::new(1.0, 2.0, 0.0), Vec3::new(3.0, 1.0, 0.5)]).unwrap();
        let mut pts = vec![];
        for i in 0..4 {
            for j in 0..4 {
                pts.push(Vec3::new(i as f64 * 10.0, j as f64 * 10.0, ((i * j) as f64).sin()));
            }
        }
        let s = NurbsSurface::bezier(4, 4, pts).unwrap();
        let txt = write_iges(&[Entity::Curve(&c, "crv"), Entity::Surface(&s, "srf")], &IgesOptions::default());
        let lines: Vec<&str> = txt.lines().collect();
        assert!(lines.iter().all(|l| l.len() == 80), "all lines must be 80 columns");
        let count = |ch: char| lines.iter().filter(|l| l.as_bytes()[72] as char == ch).count();
        let t = lines.last().unwrap();
        assert_eq!(&t[0..8], &format!("S{:>7}", count('S')));
        assert_eq!(&t[8..16], &format!("G{:>7}", count('G')));
        assert_eq!(&t[16..24], &format!("D{:>7}", count('D')));
        assert_eq!(&t[24..32], &format!("P{:>7}", count('P')));
        // parameter data of the surface starts with entity type 128
        let p_first_surface = lines.iter().find(|l| l.starts_with("128,")).unwrap();
        assert_eq!(&p_first_surface[65..72].trim(), &"3");
    }

    #[test]
    fn trimmed_surface_round_trip() {
        let mut pts = vec![];
        for i in 0..4 {
            for j in 0..4 {
                pts.push(Vec3::new(i as f64 * 10.0, j as f64 * 10.0, 0.0));
            }
        }
        let s = NurbsSurface::bezier(4, 4, pts).unwrap();
        let outer = vec![(0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9)];
        let hole = vec![(0.4, 0.4), (0.6, 0.4), (0.5, 0.6)];
        let loops = vec![outer.clone(), hole.clone()];
        let txt = write_iges(&[Entity::Trimmed(&s, &loops, "trim")], &IgesOptions::default());
        assert!(txt.lines().all(|l| l.len() == 80));
        let m = crate::iges_read::read_iges(&txt).unwrap();
        assert!(m.warnings.is_empty(), "{:?}", m.warnings);
        assert_eq!(m.faces.len(), 1);
        let f = &m.faces[0];
        assert!(!f.natural, "read back as trimmed");
        assert_eq!(f.loops.len(), 2);
        let near = |a: (f64, f64), b: (f64, f64)| (a.0 - b.0).abs() < 1e-9 && (a.1 - b.1).abs() < 1e-9;
        for &p in &outer {
            assert!(f.loops[0].iter().any(|&q| near(p, q)), "outer corner {p:?} missing");
        }
        for &p in &hole {
            assert!(f.loops[1].iter().any(|&q| near(p, q)), "hole corner {p:?} missing");
        }
    }

    #[test]
    fn real_formatting() {
        assert_eq!(real(1.5), "1.5E0");
        assert_eq!(real(-0.25), "-2.5E-1");
        assert_eq!(real(0.0), "0.0");
        assert_eq!(real(100.0), "1.0E2");
    }
}
