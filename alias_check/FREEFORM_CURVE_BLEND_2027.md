# Freeform Curve Blend in Alias 2027.1 (recorded 2026-12-07; curves built and results read over the Alias MCP,
the tool run in the UI)

Inputs (mm, z = 0), cubic Bezier curves (knots 0..1):
- `ffc_a`: (0,0,0) (30,0,0) (60,20,0) (90,0,0)
- `ffc_b`: (150,60,0) (180,80,0) (210,70,0) (240,90,0)

Tool: Curves > Freeform Curve Blend (prompt `ffcbln`, "Select first side end point."). Control window defaults:
Side 1 / Side 2 Continuity G1 Tangent (G0 Position / G1 Tangent / G2 Curvature / G3 Curvature), Side 1 / 2
Alignment Curve Flow (Curve Flow / Connect), Flip 1 / Flip 2 buttons, Planar (off, greyed), Closest Point (off),
Blend Control Shape (Form Factor / Shape), Lock Shape Controls (on), Side 1 / 2 Shape 1.0 (Form Factor 1.0 when
Blend Control is Form Factor), Rebuild (off, greyed); Control options Auto Update (off), Create History (on),
Create Metadata (on). With Auto Update off the blend appears after the in-canvas "Build" button; option changes
apply with Update.

Picks: clicks on A at t = 0.9 and on B at t = 0.1. The blend's ends were at **t = 0.5 of each curve**
(A(0.5) = (45, 7.5), B(0.5) = (195, 75)), not at the clicks. With Closest Point on, side 2's point is the point
of B closest to side 1's point (here B's start, (150, 60)); side 1 stays at A(0.5).

Results (always 1 span, non-rational):

| Side 1 / Side 2 | Shape | degree | CVs (x, y) |
|---|---|---|---|
| G1 / G1 | 1 | 3 | (45, 7.5) (99.083269, 16.513878) (140.916731, 65.986122) (195, 75) |
| G2 / G1 | 1 | 4 | (45, 7.5) (85.562452, 14.260409) (126.081081, 4.763514) (154.437548, 68.239591) (195, 75) |
| G2 / G2 | 1 | 5 | (45, 7.5) (77.449961, 12.908327) (109.873629, 8.562272) (131.707452, 64.451242) (162.550039, 69.591673) (195, 75) |
| G3 / G3 | 1 | 7 | (45, 7.5) (68.178544, 11.363091) (91.344567, 10.581237) (114.804236, 5.205468) (127.454451, 63.742409) (149.408329, 67.401388) (171.821456, 71.136909) (195, 75) |
| G0 / G0 | - | 1 | (45, 7.5) (195, 75) |
| G0 / G1 | 1 | 3 | (45, 7.5) (95, 30) (140.916731, 65.986122) (195, 75) |
| G1 / G1 | 2 (locked: both) | 3 | (45, 7.5) (153.166538, 25.527756) (86.833462, 56.972244) (195, 75) |
| G2 / G2 | 2 | 5 | (45, 7.5) (109.899923, 18.316654) (130.841853, -17.193024) (115.482471, 61.747078) (130.100077, 64.183346) (195, 75) |
| G1 / G1, Closest Point | 1 | 3 | (45, 7.5) (84.033356, 14.005559) (117.074295, 38.04953) (150, 60) |
| same, Form Factor 1 | | 3 | (45, 7.5) (68.157532, 11.359589) (103.684937, 29.123291) (150, 60) |
| same, Form Factor 0.5 | | 3 | (45, 7.5) (72.87304, 12.145507) (94.25392, 22.835947) (150, 60) |
| same, Form Factor 2 | | 3 | (45, 7.5) (62.302965, 10.383828) (115.39407, 36.92938) (150, 60) |

## The rule (every case above to 5e-7 mm)

- P0, P3: the two blend points. Tangent directions: the curve's unit tangent at its point, the blend leaving
  side 1 towards side 2 and arriving at side 2 (here both along the curves' own direction); a G0 side uses the
  chord direction P3 - P0.
- Degree n = max(3, gA + gB + 1); G0 / G0 gives the straight line (degree 1).
- Shape: start from a cubic with P1 = P0 + sA L tA, P2 = P3 - sB L tB, L = |P3 - P0| / (3 cos^2(theta / 4)),
  theta = the angle between tA and tB (parallel tangents: chord / 3; the circular-arc handle length).
- Form Factor F: X = the intersection of the two tangent lines (P0 + a tA = P3 - b tB); P1 = P0 + k a tA,
  P2 = P3 - k b tB, k = 2w / (2w + 1), w = cos(theta / 2) / F (the rational quadratic P0, X, P3 with weight w
  raised to a cubic, the weights dropped).
- The cubic is raised to degree n. G2 side: its third CV moves perpendicular to the tangent so that the blend's
  second derivative has the normal part of lambda^2 C'' (lambda = |B'(0)| / |C'(u)|), i.e. the curvature
  matches; the part along the tangent stays as raised. G3 side: then its fourth CV moves perpendicular to the
  tangent so that the blend's third derivative has NO normal part (it is not matched to the curve's: dk/ds at
  the ends is -2.6e-5 against the curve's -4.9e-4 and 0 against 4.7e-4).

Not measured here (Connect, Planar, space curves, Flip, multi-span inputs: below): Rebuild, 3D (non-planar)
inputs, Form Factor with parallel tangents, unlocked Shape controls with different values, dragging the blend
points. The test objects were deleted, the camera restored, and every option was set back to its default.

## Curves in space (2026-12-26, freeform_curve_blend_2027.json, 10 cases)

- Alignment Connect holds at most G1 (G2 / G3 on such a side build as G1). Surfcore now too (rule key "ALIAS2027").
- Form Factor is refused where the two tangents do not meet in a common corner: the blend is built as without it.
- Planar changed nothing with G1 / G2 sides in space. Surfcore's Planar follows the help and was left.
- Five of ten cases exact. In the others Alias takes unequal handles for G1 / G1: 18.269 and 8.223 mm where the arc's handle is 19.553 (16 pairs of
  lines, twisted ones too, follow the arc; lines with the same tangents as the curves give 19.23 and 7.26). It depends on the curves, not only
  on ends and tangents; rule not found.

## Lines in space, uneven spans, flips (2026-12-27, freeform_curve_blend_lines_2027.json, 42 blends)

- 33 pairs of lines, G1 / G1. 22 follow the arc's handle L (Surfcore within 0.00002 mm). A curve whose tangent points away from the other point (more than 90 degrees
  from the chord) is left the other way, and theta is then measured between the turned tangents.
- **The 11 others are one and the same pair, turned in space** (angles to the chord 63.1 and 34.8 degrees, chord 56.58): lying with the chord along X Alias builds the arc's
  handles (19.55 / 19.55), turned otherwise 20.45 / 6.03, 17.55 / 8.94, 18.75 / 7.74, 19.23 / 7.26, 20.70 / 5.78 ... or again the arc. Longer or shorter lines, half the size and a
  half turn about Z change nothing. So Alias' result depends on how the model lies in space; ha + hb stays at 26.486 to 26.497. That explains the five open cases above: no rule in
  terms of the two curves can give them. Surfcore keeps the arc, which is what Alias builds in the other positions.
- "0.5" is the middle of the whole parameter range, also with uneven spans (degree 3 with 0 / .2 / .65 / 1, degree 2 with 0 / 1.5 / 2.75 / 5): nine blends exact (0.00003 mm):
  G1 / G1, G2 / G2, G3 / G1, sides changed over, Shape 1.05 / 1.8 unlocked, G3 with Shape 1.8.
- **Flip** turns the side's direction only; the handles keep the length they have without it. One side flipped: Surfcore was 10.3 mm off, now exact (link key "flip_rule";
  older blends keep theirs). Measured with G1 / G1. The flips stay pressed for the next blend in Alias.
- Rebuild is greyed for all of these. Not measured: one flipped side with G2 / G3, Form Factor with a flip, the control window's Reset (it asks for a confirmation).
