# Align to a trimmed edge and Align Project: recorded in Alias 2027.0.1 (2026-11-25)

Test part `align/align_face_test.igs` (Surfcore's IGES writer; in Alias the part was moved by x + 10000 so it
does not overlap older test objects; values below are without that offset):
- masterT: bicubic Bezier, z = 0.002 (x - 100)^2 + 0.001 y^2 over x 0..200, y 0..100 (exact), trimmed to
  x 0..120 (uv loop u 0..0.6).
- slaveT: degree 3 x 3 plate beside it, CVs x 125 + 25 i, y 100 j / 3, z 5 + 2 i (i, j = 0..3).
- masterP / slaveP: the same at y + 300, untrimmed; the slave above it at z 30 + 2 i.

## Align Options (Object Edit > Align > Align, option box)

Continuity G0 / G1 / G2 / G3 (the window showed G3, kept from an earlier session), Lock Position Row,
Alignment Type Edge (default) / Project, Vector, Tangent Balance (greyed), Blending, Partial, Explicit Control
(on), Position Influence (on, 0.0000), Control Options: Auto Update (on), Create History (on), Continuity Check.
With Project: Blending, Partial (greyed), Explicit Control, Shrink to Fit, No COS, Vector Options X / Y / Z /
View. After a pick the window shows Explicit Control Settings (U / V Degree 3, Spans 1: the slave's).
Prompts: "Select a natural surface boundary or a free curve as input.", then "Select the master geometry for
input alignment.", then "Align was successful". Buttons: reset, Update, Revert, Accept (Restore after Accept).

## Edge alignment to the trimmed edge (G2)

Picked: slaveT's edge at x 125, then masterT's trimmed edge (x 120). The slave keeps 3 x 3, 1 x 1. The ends
are labelled Start / End [Skew]. Alias' continuity evaluation ("U Isoparm. on masterT" - this trim runs along
an isoparm): gap max 0.000064, normal angle max 0.000643 deg, curvature max 0.000008.

CV | Alias | Surfcore 0.118.0
--- | --- | ---
u0v0 | (120, 0, 0.8) | (120, 0, 0.8)
u0v3 | (120, 100, 10.8) | (120, 100, 10.8)
u1v0 | (145, 0, 2.8) | (145, 0, 2.8)
u2v0 | (169.7021, 0, 8.5262) | (169.7019, 0, 8.5262)
u0v1 | (120, 33.6645, 0.8004) | (120, 33.3333, 0.8)

So the slave's edge runs over the trim edge's full extent, corner to corner (Partial off), its tangent leg
keeps its length (the slave's 25 along x), G2 as with a natural edge. The interior edge CV u0v1 differs by
0.33 along the edge: the same curve on the master, parameterized differently (Surfcore maps the slave's
parameter proportionally, exact; Alias' mapping keeps it within 0.000064 of the master). Surfcore's gap,
angle and curvature difference are 1e-13, 1e-6 deg, 1e-14.

## Alignment Type Project (Vector Z, G2)

Picked: slaveP's edge at x 125, then masterP. Result: the slave's edge lies on the master at x 125 (y kept);
the tangent and curvature rows moved only along Z (their x and y stay): the CVs move along the vector.

CV | Alias | Surfcore 0.118.0
--- | --- | ---
u0v0 | (125, 0, 1.25) | (125, 0, 1.25)
u0v3 | (125, 100, 11.25) | (125, 100, 11.25)
u1v1 | (150, 33.3333, 3.75) | (150, 33.3333, 3.75)
u1v2 | (150, 66.6667, 7.0833) | (150, 66.6667, 7.0833)
u2v0 | (175, 0, 10) | (175, 0, 10)
u2v1 | (175, 33.3333, 10) | (175, 33.3333, 10)
u2v3 | (175, 100, 20) | (175, 100, 20)

(u1: master slope 0.1 along x at x 125: 1.25 + 25 x 0.1 = 3.75; u2: 6.25 + 0.004 x 75^2 / 6 = 10.)
A curve on surface could not be seen separately in the view (it lies under the slave's edge); the help says
Project creates one (No COS off), Surfcore makes one on the master.

Not compared: Vector View / Normal, G3, Partial, Blending, Tangent Balance, Skew, Shrink to Fit, a trim edge
that is not an isoparm, history behaviour.
