// SPDX-License-Identifier: MIT
//! Immutable mm document snapshots with stable caller-provided IDs and optimistic,
//! atomic transactions. No globals, Python handles, display meshes or Blender IDs.
#![forbid(unsafe_code)]
use nurbs_kernel::{wire, Curve, Error, Status};
use std::collections::BTreeMap;
fn invalid(message: &'static str) -> Error {
    Error {
        status: Status::Invalid,
        message,
    }
}
fn supported_id(id: &str) -> bool {
    !id.is_empty()
        && id.len() <= 64
        && id
            .bytes()
            .all(|x| x.is_ascii_alphanumeric() || x == b'_' || x == b'-')
}

#[derive(Clone, Debug)]
pub struct Entity {
    id: String,
    revision: u64,
    curve: Curve,
}
impl Entity {
    pub fn id(&self) -> &str {
        &self.id
    }
    pub fn revision(&self) -> u64 {
        self.revision
    }
    pub fn curve(&self) -> &Curve {
        &self.curve
    }
}
#[derive(Clone, Debug)]
pub struct Document {
    id: String,
    source_unit: String,
    source_to_mm: f64,
    revision: u64,
    entities: BTreeMap<String, Entity>,
}
impl Document {
    pub fn new(id: String) -> Result<Self, Error> {
        Self::new_with_source(id, "mm".into(), 1.0)
    }
    /// Source provenance only: all supplied geometry is already in canonical mm.
    pub fn new_with_source(
        id: String,
        source_unit: String,
        source_to_mm: f64,
    ) -> Result<Self, Error> {
        let expected = match source_unit.as_str() {
            "mm" => 1.0,
            "m" => 1000.0,
            "in" => 25.4,
            _ => return Err(invalid("unsupported source unit")),
        };
        if source_to_mm != expected {
            return Err(invalid("source unit conversion factor mismatch"));
        }
        if !supported_id(&id) {
            return Err(invalid(
                "document ID must be 1..64 ASCII alphanumeric/underscore/hyphen",
            ));
        }
        Ok(Self {
            id,
            source_unit,
            source_to_mm,
            revision: 0,
            entities: BTreeMap::new(),
        })
    }
    pub fn id(&self) -> &str {
        &self.id
    }
    pub fn source_unit(&self) -> &str {
        &self.source_unit
    }
    pub fn source_to_mm(&self) -> f64 {
        self.source_to_mm
    }
    pub fn revision(&self) -> u64 {
        self.revision
    }
    pub fn entities(&self) -> impl Iterator<Item = &Entity> {
        self.entities.values()
    }
    pub fn get(&self, id: &str) -> Option<&Entity> {
        self.entities.get(id)
    }
    pub fn begin(&self) -> Transaction {
        Transaction {
            base: self.clone(),
            candidate: self.entities.clone(),
            open: true,
        }
    }
    /// Schema v0: explicit mm, IDs/revisions, lossless nested curves and CRC-32.
    /// Resource limits: 10,000 entities, 64 MiB total; no executable deserialization.
    pub fn to_bytes(&self) -> Result<Vec<u8>, Error> {
        let mut out = b"NURBSDC\0".to_vec();
        out.extend_from_slice(&0u32.to_le_bytes());
        out.extend_from_slice(b"mm\0");
        put_string(&mut out, &self.source_unit);
        out.extend_from_slice(&self.source_to_mm.to_bits().to_le_bytes());
        put_string(&mut out, &self.id);
        out.extend_from_slice(&self.revision.to_le_bytes());
        out.extend_from_slice(&(self.entities.len() as u32).to_le_bytes());
        for e in self.entities.values() {
            put_string(&mut out, &e.id);
            out.extend_from_slice(&e.revision.to_le_bytes());
            let bytes = e.curve.to_bytes()?;
            out.extend_from_slice(&(bytes.len() as u32).to_le_bytes());
            out.extend_from_slice(&bytes);
            if out.len() > wire::MAX_BYTES - 4 {
                return Err(invalid("document payload resource limit exceeded"));
            }
        }
        Ok(wire::seal(out))
    }
    pub fn from_bytes(data: &[u8]) -> Result<Self, Error> {
        let mut reader = wire::open(data)?;
        if reader.bytes(8)? != b"NURBSDC\0" {
            return Err(invalid("invalid native document magic"));
        }
        if reader.u32()? != 0 {
            return Err(Error {
                status: Status::Unsupported,
                message: "unknown native document schema",
            });
        }
        if reader.bytes(3)? != b"mm\0" {
            return Err(Error {
                status: Status::Unsupported,
                message: "native document must use mm",
            });
        }
        let source_unit = read_string(&mut reader)?;
        let source_to_mm = reader.f64()?;
        let id = read_string(&mut reader)?;
        let mut doc = Document::new_with_source(id, source_unit, source_to_mm)?;
        doc.revision = reader.u64()?;
        let count = reader.u32()?;
        if count > 10_000 {
            return Err(invalid("entity resource limit exceeded"));
        }
        for _ in 0..count {
            let id = read_string(&mut reader)?;
            if !supported_id(&id) {
                return Err(invalid("invalid entity ID"));
            }
            let revision = reader.u64()?;
            if revision > doc.revision {
                return Err(invalid("entity revision exceeds document revision"));
            }
            let length = reader.u32()? as usize;
            let curve = Curve::from_bytes(reader.bytes(length)?)?;
            if doc
                .entities
                .insert(
                    id.clone(),
                    Entity {
                        id,
                        revision,
                        curve,
                    },
                )
                .is_some()
            {
                return Err(invalid("duplicate entity ID"));
            }
        }
        reader.finish()?;
        Ok(doc)
    }
}
fn put_string(out: &mut Vec<u8>, value: &str) {
    out.extend_from_slice(&(value.len() as u32).to_le_bytes());
    out.extend_from_slice(value.as_bytes());
}
fn read_string(reader: &mut wire::Reader<'_>) -> Result<String, Error> {
    let count = reader.u32()? as usize;
    if count > 64 {
        return Err(invalid("ID resource limit exceeded"));
    }
    String::from_utf8(reader.bytes(count)?.to_vec()).map_err(|_| invalid("ID is not UTF-8"))
}

pub struct Transaction {
    base: Document,
    candidate: BTreeMap<String, Entity>,
    open: bool,
}
impl Transaction {
    pub fn put(&mut self, id: String, curve: Curve) -> Result<(), Error> {
        if !self.open {
            return Err(invalid("transaction is closed"));
        }
        if !supported_id(&id) {
            self.open = false;
            return Err(invalid("invalid entity ID; transaction aborted"));
        }
        if !self.candidate.contains_key(&id) && self.candidate.len() >= 10_000 {
            self.open = false;
            return Err(invalid(
                "entity resource limit exceeded; transaction aborted",
            ));
        }
        let revision = match self.base.get(&id) {
            Some(e) => e
                .revision
                .checked_add(1)
                .ok_or_else(|| invalid("entity revision overflow"))?,
            None => 0,
        };
        self.candidate.insert(
            id.clone(),
            Entity {
                id,
                revision,
                curve,
            },
        );
        Ok(())
    }
    /// Requires exact base snapshot as well as revision, guarding same-revision branches.
    /// Failure never mutates current; successful commit returns a new owned snapshot.
    pub fn commit(&mut self, current: &Document) -> Result<Document, Error> {
        if !self.open {
            return Err(invalid("transaction is closed"));
        }
        if current.to_bytes()? != self.base.to_bytes()? {
            self.open = false;
            return Err(invalid("stale transaction base; transaction aborted"));
        }
        let candidate = Document {
            id: self.base.id.clone(),
            source_unit: self.base.source_unit.clone(),
            source_to_mm: self.base.source_to_mm,
            revision: self
                .base
                .revision
                .checked_add(1)
                .ok_or_else(|| invalid("document revision overflow"))?,
            entities: self.candidate.clone(),
        };
        candidate.to_bytes()?; // Validate serialization/resource limits before commit.
        self.open = false;
        Ok(candidate)
    }
    pub fn rollback(&mut self) -> Result<Document, Error> {
        // Idempotently discards the private candidate; even failed transactions can rollback.
        self.open = false;
        self.candidate.clear();
        Ok(self.base.clone())
    }
}
