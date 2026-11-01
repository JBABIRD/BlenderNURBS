// SPDX-License-Identifier: MIT
//! Bounded little-endian native storage primitives. CRC-32 detects accidental
//! corruption, not malicious edits/authenticity. Readers never execute content.
use crate::{invalid, Error};
pub const MAX_BYTES: usize = 64 * 1024 * 1024;

pub fn crc32(data: &[u8]) -> u32 {
    let mut crc = !0u32;
    for byte in data {
        crc ^= u32::from(*byte);
        for _ in 0..8 {
            crc = (crc >> 1) ^ (0xedb88320u32 & (0u32.wrapping_sub(crc & 1)));
        }
    }
    !crc
}
pub fn seal(mut data: Vec<u8>) -> Vec<u8> {
    data.extend_from_slice(&crc32(&data).to_le_bytes());
    data
}
pub fn open(data: &[u8]) -> Result<Reader<'_>, Error> {
    if data.len() < 4 || data.len() > MAX_BYTES {
        return Err(invalid("native payload length outside resource limits"));
    }
    let (body, crc) = data.split_at(data.len() - 4);
    if crc != crc32(body).to_le_bytes() {
        return Err(invalid("native CRC-32 mismatch"));
    }
    Ok(Reader {
        data: body,
        offset: 0,
    })
}
pub struct Reader<'a> {
    data: &'a [u8],
    offset: usize,
}
impl<'a> Reader<'a> {
    pub fn bytes(&mut self, n: usize) -> Result<&'a [u8], Error> {
        let end = self
            .offset
            .checked_add(n)
            .ok_or_else(|| invalid("length overflow"))?;
        let value = self
            .data
            .get(self.offset..end)
            .ok_or_else(|| invalid("truncated native payload"))?;
        self.offset = end;
        Ok(value)
    }
    pub fn u32(&mut self) -> Result<u32, Error> {
        Ok(u32::from_le_bytes(
            self.bytes(4)?
                .try_into()
                .map_err(|_| invalid("invalid u32"))?,
        ))
    }
    pub fn u64(&mut self) -> Result<u64, Error> {
        Ok(u64::from_le_bytes(
            self.bytes(8)?
                .try_into()
                .map_err(|_| invalid("invalid u64"))?,
        ))
    }
    pub fn f64(&mut self) -> Result<f64, Error> {
        Ok(f64::from_bits(self.u64()?))
    }
    pub fn finish(self) -> Result<(), Error> {
        if self.offset == self.data.len() {
            Ok(())
        } else {
            Err(invalid("trailing native data"))
        }
    }
}
