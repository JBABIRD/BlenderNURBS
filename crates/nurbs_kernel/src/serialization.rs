// SPDX-License-Identifier: MIT
use crate::{invalid, unsupported, wire, Curve, Error};
const MAX_POINTS: usize = 100_000;
impl Curve {
    /// Native curve schema v0: mm, IEEE 754 f64 bits, full knots/weights. No display data.
    /// Limits: 100,000 points, 64 MiB payload. CRC-32 detects corruption, not authenticity.
    pub fn to_bytes(&self) -> Result<Vec<u8>, Error> {
        if self.points_mm.len() > MAX_POINTS {
            return Err(unsupported("native point resource limit exceeded"));
        }
        let mut out = b"NURBSCV\0".to_vec();
        out.extend_from_slice(&0u32.to_le_bytes());
        out.extend_from_slice(b"mm\0");
        out.push(self.degree as u8);
        out.extend_from_slice(&(self.points_mm.len() as u32).to_le_bytes());
        for (point, weight) in self.points_mm.iter().zip(&self.weights) {
            for value in point.iter().chain(std::iter::once(weight)) {
                out.extend_from_slice(&value.to_bits().to_le_bytes());
            }
        }
        for knot in &self.knots {
            out.extend_from_slice(&knot.to_bits().to_le_bytes());
        }
        Ok(wire::seal(out))
    }
    pub fn from_bytes(data: &[u8]) -> Result<Self, Error> {
        let mut reader = wire::open(data)?;
        if reader.bytes(8)? != b"NURBSCV\0" {
            return Err(invalid("invalid native curve magic"));
        }
        if reader.u32()? != 0 {
            return Err(unsupported("unknown native curve schema"));
        }
        if reader.bytes(3)? != b"mm\0" {
            return Err(unsupported("native canonical units must be mm"));
        }
        let degree = usize::from(reader.bytes(1)?[0]);
        let count = reader.u32()? as usize;
        if count > MAX_POINTS {
            return Err(unsupported("native point resource limit exceeded"));
        }
        let mut points = Vec::with_capacity(count);
        let mut weights = Vec::with_capacity(count);
        for _ in 0..count {
            points.push([reader.f64()?, reader.f64()?, reader.f64()?]);
            weights.push(reader.f64()?);
        }
        let mut knots = Vec::with_capacity(count + degree + 1);
        for _ in 0..count + degree + 1 {
            knots.push(reader.f64()?);
        }
        reader.finish()?;
        Curve::new(degree, points, weights, knots, false)
    }
}
