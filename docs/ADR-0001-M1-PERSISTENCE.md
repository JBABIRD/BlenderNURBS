# ADR-0001: M1 native persistence and Blender undo

Status: implemented M1 feasibility choice; independent review pending.

The authoritative document is an immutable Rust value in millimeters. Blender
Scene ID property `nurbs_m1_document` stores a JSON envelope with schema 0, explicit
`length_unit: mm`, base64 native bytes and SHA-256. Geometry is never represented
by JSON float numbers or read back from preview splines. Native bytes round-trip
IEEE 754 f64 bit patterns, including signed zero and subnormals.

The Scene property participates in Blender's global undo and .blend persistence.
The alternative Text datablock was not selected: the small M1 document is naturally
scene-owned and one scene property can be published as one operator undo action.
Size is bounded, not intended as a large-document storage strategy.

## Native schema v0

All integers and f64 bit patterns are little-endian; strings are UTF-8 with u32
byte lengths. IDs are 1..64 ASCII alphanumeric/underscore/hyphen characters.

- Curve: 8-byte `NURBSCV\0`, u32 version 0, 3-byte `mm\0`, u8 degree, u32 point
  count; each point's x/y/z and positive weight as four f64 bit patterns; full knot
  vector (N+p+1 f64 values); trailing u32 CRC-32 of the preceding bytes.
- Document: 8-byte `NURBSDC\0`, u32 version 0, 3-byte `mm\0`; source unit string and
  f64 conversion-to-mm factor; document ID string and u64 revision; u32 entity count;
  sorted entities each with ID string, u64 revision, u32 nested-curve byte length and
  exact curve bytes; trailing CRC-32. Source provenance currently supports mm/1,
  m/1000 and in/25.4. Geometry is already canonical mm; loading never converts again.
- Limits: 100,000 points per serialized curve, 10,000 document entities, 64 MiB native
  payload, 90 MiB JSON envelope. Truncation, extra bytes, invalid counts/data/IDs,
  duplicate IDs and checksum failures reject without constructing a partial document.
- Unknown versions/units reject explicitly and preserve original data. No migration,
  pickle, eval, executable Text or display-based reconstruction is attempted.

CRC-32 detects accidental native corruption; SHA-256 provides envelope integrity.
Neither is an authentication mechanism. No input content is executed.

## Transactions and displays

Transactions stage validated curves against a private immutable base. Each commit
increments the document revision; replaced entities increment their own revision,
and newly inserted entities begin at revision 0. Stable IDs survive replacement,
serialization and undo. Commit compares the exact base bytes, preventing stale and
same-revision branch commits. Rollback/context-manager exceptions discard staged
work. Invalid IDs poison the transaction; current snapshots remain unchanged.

Blender stages owned display objects in an unlinked collection, then publishes the
document/cache together. A staging failure removes only newly allocated owned data
and restores prior scene metadata. Cache ownership/shared-use checks refuse to
replace unrelated content. Semantic owned selection is remapped; unrelated selection,
objects, data, transforms, materials and collection links are preserved.

Display uses Blender POLY splines with bevel geometry, colored paths and control
cages. Every centerline point is obtained from the Rust evaluator or Rust control
points; none uses Blender NURBS evaluation. Repeated-knot discontinuities are separate
strips. The float32 display is disposable. Load/undo/redo regenerate it from document
bytes. Scene-scale changes invalidate display coordinates without changing mm data.
No background workers exist in M1; stale document candidates are rejected explicitly.

Acceptance correction: display refresh is supported only for the active scene in
Object Mode and rejects cross-scene/shared cache pointers before allocation. Display
coordinates must be representable as nonzero finite float32 where nonzero values
are requested. Following a successful native publication, cleanup failure for an
unlinked old owned cache returns/stores an explicit warning rather than raising a
failed/rolled-back command. The resource remains for investigation; console output
is best effort. This does not authorize deleting unrelated data or masking staging
failure, which still restores the prior document/cache.

Sampling uses 128 segments per nonzero knot span with a 20,000-point resource limit.
This is a measured preview, not an adaptive/certified chord-error bound. Stroke
radii and control crosses are display decoration, not authoritative geometry.

## Reproducible evidence

See M1_PROGRESS.md and artifacts/m1-completion for numerical, transaction,
save/reopen, undo/redo, failure-injection, display-error and viewport evidence.
Unknown/corrupt documents are tested as rejected/preserved, not successful opens.
M1 does not claim a finalized release schema/migration framework or certification.
