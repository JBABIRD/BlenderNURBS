// SPDX-License-Identifier: MIT
//! Immutable CV edit drafts in canonical f64 millimeters. No Blender or Python.
//! Recompute every draft from the captured base; publication belongs to the adapter.
#![forbid(unsafe_code)]
use nurbs_domain::Document;
use nurbs_kernel::Curve;
use std::collections::{BTreeMap, BTreeSet};
pub mod pointer;

pub const MAX_DOCUMENT_CVS: usize = 10_000;
pub const MAX_SELECTED_CVS: usize = 2_000;
pub const MAX_TEXT_BYTES: usize = 128;

#[derive(Debug, Clone, PartialEq)]
pub enum Error {
    Invalid(&'static str),
    Resource(&'static str),
    Range(&'static str),
    Resolution(&'static str),
    Singular(&'static str),
    Stale,
    Geometry(nurbs_kernel::Error),
}
impl Error {
    pub fn code(&self) -> &'static str {
        match self {
            Self::Invalid(_) => "Invalid",
            Self::Resource(_) => "Resource",
            Self::Range(_) => "Range",
            Self::Resolution(_) => "Resolution",
            Self::Singular(_) => "Singular",
            Self::Stale => "Stale",
            Self::Geometry(_) => "Geometry",
        }
    }
}
impl std::fmt::Display for Error {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Invalid(s)
            | Self::Resource(s)
            | Self::Range(s)
            | Self::Resolution(s)
            | Self::Singular(s) => f.write_str(s),
            Self::Stale => f.write_str("current document differs from exact edit base"),
            Self::Geometry(e) => e.fmt(f),
        }
    }
}
impl std::error::Error for Error {}
impl From<nurbs_kernel::Error> for Error {
    fn from(e: nurbs_kernel::Error) -> Self {
        Self::Geometry(e)
    }
}

/// ASCII decimal/scientific notation only; round once directly to f64.
/// Whitespace is ASCII only; underflow of a nonzero decimal to zero is rejected.
pub fn parse_mm(text: &str) -> Result<f64, Error> {
    if text.len() > MAX_TEXT_BYTES {
        return Err(Error::Resource("numeric field exceeds 128 bytes"));
    }
    if !text.is_ascii() {
        return Err(Error::Invalid("numeric input must be ASCII decimal mm"));
    }
    let s = text.trim_ascii();
    let b = s.as_bytes();
    let mut i = usize::from(b.first().is_some_and(|c| *c == b'+' || *c == b'-'));
    let mut digits = 0;
    let mut nonzero = false;
    while i < b.len() && b[i].is_ascii_digit() {
        digits += 1;
        nonzero |= b[i] != b'0';
        i += 1;
    }
    if b.get(i) == Some(&b'.') {
        i += 1;
        while i < b.len() && b[i].is_ascii_digit() {
            digits += 1;
            nonzero |= b[i] != b'0';
            i += 1;
        }
    }
    if digits == 0 {
        return Err(Error::Invalid("decimal mantissa required"));
    }
    if b.get(i).is_some_and(|c| *c == b'e' || *c == b'E') {
        i += 1;
        if b.get(i).is_some_and(|c| *c == b'+' || *c == b'-') {
            i += 1;
        }
        let start = i;
        while i < b.len() && b[i].is_ascii_digit() {
            i += 1;
        }
        if i == start {
            return Err(Error::Invalid("decimal exponent required"));
        }
    }
    if i != b.len() {
        return Err(Error::Invalid(
            "expressions, units and locale separators are unsupported",
        ));
    }
    let value = s
        .parse::<f64>()
        .map_err(|_| Error::Range("decimal outside f64 range"))?;
    if !value.is_finite() || (value == 0.0 && nonzero) {
        return Err(Error::Range(
            "decimal overflow or nonzero underflow to zero",
        ));
    }
    Ok(value)
}

#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub struct CvRef {
    pub entity_id: String,
    pub index: usize,
}

#[derive(Clone, Debug)]
pub struct EditBase {
    document: Document,
    bytes: Vec<u8>,
    selection: Vec<CvRef>,
    primary: CvRef,
}
impl EditBase {
    pub fn new(document: &Document, selection: Vec<CvRef>, primary: CvRef) -> Result<Self, Error> {
        let count: usize = document
            .entities()
            .map(|e| e.curve().points_mm().len())
            .sum();
        if count > MAX_DOCUMENT_CVS || selection.len() > MAX_SELECTED_CVS {
            return Err(Error::Resource("CV edit resource limit exceeded"));
        }
        if selection.is_empty() {
            return Err(Error::Invalid("selection must not be empty"));
        }
        let mut seen = BTreeSet::new();
        for r in &selection {
            if !seen.insert(r.clone()) {
                return Err(Error::Invalid("duplicate CV reference"));
            }
            Self::point(document, r)?;
        }
        if !seen.contains(&primary) {
            return Err(Error::Invalid("primary must belong to selection"));
        }
        Ok(Self {
            document: document.clone(),
            bytes: document.to_bytes()?,
            selection,
            primary,
        })
    }
    fn point(document: &Document, r: &CvRef) -> Result<[f64; 3], Error> {
        document
            .get(&r.entity_id)
            .and_then(|e| e.curve().points_mm().get(r.index))
            .copied()
            .ok_or(Error::Invalid("unknown entity or CV index"))
    }
    pub fn base_bytes(&self) -> &[u8] {
        &self.bytes
    }
    /// Off-mask nonzero input is rejected; signed zero preserves original bits.
    pub fn translate(&self, delta_mm: [f64; 3], mask: [bool; 3]) -> Result<Draft, Error> {
        for a in 0..3 {
            if !delta_mm[a].is_finite() {
                return Err(Error::Range("nonfinite delta"));
            }
            if !mask[a] && delta_mm[a] != 0.0 {
                return Err(Error::Invalid("delta outside component mask"));
            }
        }
        self.build(delta_mm, mask, None)
    }
    /// None/ASCII-blank fields are unchanged. Target mode moves the selection by
    /// the primary target delta, assigning primary components directly to avoid
    /// subtract/add cancellation. Other CVs incur normal f64 addition rounding.
    pub fn text(
        &self,
        fields: [Option<String>; 3],
        mask: [bool; 3],
        absolute: bool,
    ) -> Result<Draft, Error> {
        let mut values = [0.0; 3];
        let mut active = [false; 3];
        for a in 0..3 {
            if let Some(text) = &fields[a] {
                if text.len() > MAX_TEXT_BYTES {
                    return Err(Error::Resource("numeric field exceeds 128 bytes"));
                }
                if text.is_ascii() && text.trim_ascii().is_empty() {
                    continue;
                }
                if !mask[a] {
                    return Err(Error::Invalid("text outside component mask"));
                }
                values[a] = parse_mm(text)?;
                active[a] = true;
            }
        }
        if !absolute {
            return self.translate(values, active);
        }
        let primary = Self::point(&self.document, &self.primary)?;
        let mut delta = [0.0; 3];
        for a in 0..3 {
            if active[a] {
                delta[a] = values[a] - primary[a];
                if !delta[a].is_finite() {
                    return Err(Error::Range("target delta overflow"));
                }
                if values[a] != primary[a] && delta[a] == 0.0 {
                    return Err(Error::Resolution("target delta lost to f64 resolution"));
                }
            }
        }
        self.build(delta, active, Some(values))
    }
    fn build(
        &self,
        delta: [f64; 3],
        mask: [bool; 3],
        target: Option<[f64; 3]>,
    ) -> Result<Draft, Error> {
        let mut points = BTreeMap::new();
        for r in &self.selection {
            let old = Self::point(&self.document, r)?;
            let mut new = old;
            for a in 0..3 {
                if !mask[a] || delta[a] == 0.0 {
                    continue;
                }
                new[a] = match target {
                    Some(t) if *r == self.primary => t[a],
                    _ => old[a] + delta[a],
                };
                if !new[a].is_finite() {
                    return Err(Error::Range("translated coordinate overflow"));
                }
                if new[a] == old[a] {
                    return Err(Error::Resolution(
                        "requested movement lost to f64 coordinate spacing",
                    ));
                }
            }
            let entity_points = points.entry(r.entity_id.clone()).or_insert_with(|| {
                self.document
                    .get(&r.entity_id)
                    .unwrap()
                    .curve()
                    .points_mm()
                    .to_vec()
            });
            entity_points[r.index] = new;
        }
        let mut replacements = BTreeMap::new();
        for (id, p) in points {
            let old = self.document.get(&id).unwrap().curve();
            let curve = Curve::new(
                old.degree(),
                p,
                old.weights().to_vec(),
                old.knots().to_vec(),
                false,
            )?;
            if curve.to_bytes()? != old.to_bytes()? {
                replacements.insert(id, curve);
            }
        }
        Ok(Draft {
            base: self.clone(),
            replacements,
        })
    }
}

#[derive(Clone, Debug)]
pub struct Draft {
    base: EditBase,
    replacements: BTreeMap<String, Curve>,
}
impl Draft {
    pub fn is_no_change(&self) -> bool {
        self.replacements.is_empty()
    }
    pub fn replacements(&self) -> impl Iterator<Item = (&str, &Curve)> {
        self.replacements.iter().map(|(id, c)| (id.as_str(), c))
    }
    /// Privately prepare one candidate through the unchanged M1 transaction.
    /// Even no-change checks exact current bytes. No scene/undo write is performed.
    pub fn prepare(&self, current: &Document) -> Result<Document, Error> {
        if current.to_bytes()? != self.base.bytes {
            return Err(Error::Stale);
        }
        if self.is_no_change() {
            return Ok(current.clone());
        }
        let mut tx = self.base.document.begin();
        for (id, curve) in &self.replacements {
            tx.put(id.clone(), curve.clone())?;
        }
        Ok(tx.commit(current)?)
    }
}
