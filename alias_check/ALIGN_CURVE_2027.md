# Alias 2027 Align, curve to curve (read in Alias 2026-11-24)

Palette: Object Edit > Align > Align (option box). Prompts: "Select a natural surface boundary or a free curve
as input." (the curve to change, picked near the end that moves), then "Select the master geometry for input
alignment." Result message: "Align was successful".

## Align Options (defaults)
- Continuity: G0 (default) / G1 / G2 / G3 (`mo_align_nova_continuity = 0` is G0)
- Lock Position Row (greyed), Alignment Type Edge (default) / Project, Vector (greyed), Tangent Balance (greyed)
- Blending off, Partial off, Explicit Control on, Position Influence on, Position Influence 0.0000
- Control Options: Auto Update on, Create History on, Continuity Check on (CCT, Tool Defined; greyed)
- After a curve align: Explicit Control Settings Degree / Spans (the slave's own: 3 / 3), Tangent Scale (the
  slave's tangent CV distance in cm, here 1.8028 = 18.028 mm), Attach Point 1.0000 (G1); with G2 also
  AutoScale G2 off and Curvature Scale (3.4669 = 34.669 mm, the second CV's distance along the tangent).

## Test (mm, all z = 0)
Master curve#2: degree 3, 1 span, CVs (0 0 0) (30 0 0) (60 10 0) (90 30 0); its end (90, 30) is the joint.
Slave curve#3: degree 3, 3 spans, CVs (95 40 0) (105 55 0) (120 65 0) (135 70 0) (150 72 0) (165 72 0),
picked near (95, 40).

| Continuity | CVs moved | u1 | u2 | u3 |
|---|---|---|---|---|
| G1 | u0, u1 | 105.0000 40.0000 0 | (unchanged) | (unchanged) |
| G2 | u0, u1, u2 | 105.0000 40.0000 0 | 116.5385 52.6923 0 | (unchanged) |
| G3 | u0 .. u3 | 105.0000 40.0000 0 | 116.5385 52.6923 0 | 142.1006 36.8491 0 |

u0 goes to the master's end (90, 30, 0). Degree and spans stay 3 / 3; u4, u5 do not move.

## Rule read from the numbers
Each moved CV keeps its coordinate along the slave's own original end tangent, measured from the slave's
original end point (u1: 18.028, u2: 34.669, u3: 47.150 mm), now laid along the master's end tangent; the
continuity fixes only the components across the tangent. (u1 keeps the tangent length; u2's normal component
gives the master's curvature; u3's gives the curvature derivative.)

Surfcore before v0.93.0 projected the slave's derivatives onto the master's tangent instead, which gave the
same G1 result but u2 = (120, 55) at G2.
