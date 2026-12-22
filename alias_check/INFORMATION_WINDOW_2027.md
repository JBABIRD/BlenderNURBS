# Information Window in Alias 2027.1 (compared 2026-12-22)

Windows > Information > Information Window. The layout of a surface is in DELETE_HISTORY_2027.md; new here (objects made over the API, mm):

- One block per picked object, the last picked first; nothing picked: "Nothing Selected. Pick an Object".
- **Bounding Box Info is the box of the CVs** in world space, not of the shape: a cubic with CVs at y 120 / 130 / 120 / 130 / 120 shows 120 .. 130;
  a 2 x 3 surface turned by 30 degrees shows its turned CVs' box (-41.3397, -12.3205 .. 70.6218, 121.6025).
- **Curve Geometry Info:** Degree, Spans, Form, End Tangents (Locked / Free; Free), Tangent (unit, at the start), First CV Position, Last CV Position,
  Distance (last - first, with sign), ABS Length (its size), Arc Length. No Param. Min / Max.
- Example: CVs (50, 10, 20), (40, 30, 25), (10, 20, 5), (5, -20, 10): Tangent -0.4364 0.8729 0.2182, Distance -45 -30 -10, ABS Length 55.0000,
  Arc Length 74.8947.
- Surf Geometry Info of a one-span 2 x 3 surface: OPEN / OPEN, 2 / 3, 1 / 1, Curves 2 / 2, Param. 0 .. 1.

Surfcore: the same rows and values. Not built: End Tangents' Locked. Not compared: trimmed surfaces' box.
