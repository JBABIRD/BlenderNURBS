# IGES import of closed (periodic) curves and surfaces in Alias 2027.1 (2026-12-08)

Surfcore wrote a periodic cubic curve (7 distinct CVs, unclamped knots -3 .. 10, the 3 wrap CVs repeated) and a
surface periodic in u (the same 7 CVs x 4 rows) as IGES 126 / 128; Alias read it with `alias_api.retrieve`.

- Flags 0 (Surfcore up to v0.202.0): Alias makes a closed curve (form Closed, not Periodic), 7 spans, 10 CVs, knots
  0 0 0 1 .. 7 7 7: the same shape, clamped at the seam (first CV = the curve's point at the old u = 0). The surface
  likewise: closed in u, 10 x 4 CVs.
- Closed and periodic flags set to 1 (126 PROP2 / PROP4, 128 PROP1 / PROP4): exactly the same result. Alias ignores the
  flags and never makes a periodic curve from IGES.

Surfcore v0.203.0 writes the flags as IGES defines them (closed: start = end, or periodic; periodic: unclamped, the
wrap CVs repeated); closed trim loops get closed = 1 too. Surfcore's reader reads the file back unchanged (smoke test).
