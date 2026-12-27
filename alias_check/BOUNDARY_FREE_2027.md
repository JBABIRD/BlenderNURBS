# Do the boundaries beside a G1 / G2 edge move? Square and Rail, Alias 2027.1 (2026-12-27)

Short answer: in Square a boundary at Free Boundary moves and one at G0 Position holds. In Rail there is no Free Boundary, the default is
G0 Position, and the boundary moves all the same.

Inputs, result CVs and knots: `boundary_free_2027.json` (mm). Curves of degree 3 with one span:

- 1: the edge y = 0 of a flat floor (z = 0, from y = 0 to -15), from (0,0,0) to (50,0,0). It gets the continuity.
- 2: curve at x = 50, starts 70 degrees off the floor: (50,0,0) (50,4.1042,11.2763) (50,28,22) (50,45,20)
- 3: curve at the far end, (0,45,15) (17,47,20) (34,46,24) (50,45,20)
- 4: curve at x = 0, starts 30 degrees off the floor: (0,0,0) (0,10.3923,6) (0,30,14) (0,45,15)

## 1. The choices shown

Read from the option windows with nothing changed before.

tool | boundary | choices, in this order | default
--- | --- | --- | ---
Square | a surface edge | Free Boundary, G0 Position, G1 Tangent, G2 Curvature, Implied Tangent, Implied Curvature, Tangent Angle | Free Boundary
Square | a free curve (no surface) | Free Boundary, G0 Position, Implied Tangent, Implied Curvature | Free Boundary
Rail | Generation 1, Generation 2, Rail 1, Rail 2 | G0 Position, G1 Tangent, G2 Curvature, Implied Tangent, Implied Curvature, Tangent Angle | G0 Position

Rail shows the same six before and after the picks, for curves and for surface edges, with one and with two generation curves (not looked at with 2+).

## 2. Square: how far the neighbours go off their curves

Largest distance from the result's edge to the input curve (201 points on the edge). The angle is between the result and the floor along
boundary 1.

boundary 1 | the others | curve 4 (30 degrees) | curve 2 (70 degrees) | curve 3 | CVs | angle to the floor
--- | --- | --- | --- | --- | --- | ---
G1 | all Free Boundary (default) | 2.4548 | 4.1782 | 0 | 4 x 4 | 0 everywhere
G1 | all G0 Position | 0 | 0 | 0 | 14 x 4 | 30 and 70 at the corners; over 0.1 from 0 to .434 and from .9991 to 1
G1 | 2 at G0 Position, 3 and 4 Free | 2.4548 | 0 | 0 | 14 x 4 | 0, but over 0.1 from .9991, 70 at the corner
G1 | 2 and 4 Implied Tangent, 3 Free | 0 | 0 | 0 | 14 x 4 | 30 and 70 at the corners; over 0.1 from 0 to .435 and from .998 to 1
G2 | all Free Boundary | 3.4548 | 5.4545 | 0 | 6 x 6 (degree 5) | 0 everywhere
G2 | all G0 Position | 0 | 0 | 0 | 16 x 6 (degree 5) | 30 and 70 at the corners; over 0.1 from 0 to .349 and from .9993 to 1
Tangent Angle | all Free Boundary | 0 | 0 | 0 | 4 x 4 | 30 to 70 (the angle the curves have)

- With surface edges in place of curves for 2, 3 and 4 the G1 rows are the same (Free Boundary and G0 Position).
- Free Boundary, G1: the neighbour's second CV is put straight down onto the floor's plane, (0,10.3923,6) -> (0,10.3923,0) and
  (50,4.1042,11.2763) -> (50,4.1042,0). The other three CVs of the neighbour stay.
- G0 Position: the ten new spans (Max. New Spans) all go to the 70 degree corner, halved each time: .5, .75, .875 ... .99902. The 30 degree
  corner gets none and stays wrong over 43 % of the edge.

## 3. Rail

Two rails, every boundary not named at G0 Position (the default). "not an input" is an edge the tool makes itself.

generation, rails | with continuity | curve 4 | curve 2 | curve 3 | angle to the floor
--- | --- | --- | --- | --- | ---
1; 4 and 2 | none | 0 | 0 | not an input | 30 to 70
1; 4 and 2 | generation G1 | 2.4548 | 4.1782 | not an input | 0 everywhere
1; 4 and 2, all surface edges | generation G1 | 2.4548 | 4.1782 | not an input | 0 everywhere
1; 4 and 2 | generation G2 | 7.3990 | 11.9189 | not an input | 0 everywhere
4; 1 and 3 | rail 1 G1 | 2.4548 | not an input | 0 | 0 everywhere
4; 1 and 3 | rail 1 G2 | 7.3990 | not an input | 0 | 0 everywhere
2; 1 and 3 | rail 1 G1 | not an input | 4.1782 | 0 | 0 everywhere
1 and 3; 4 and 2, all surface edges | generation 1 G1 | 2.4548 | 4.1782 | 0 | 0 everywhere
4 and 2; 1 and 3 | rail 1 G1 | 2.4548 | 4.1782 | 0 | 0 everywhere

All results are degree 3 x 3 with 4 x 4 CVs, no new spans. So Rail's G0 Position does what Square's Free Boundary does: the second CV drops
onto the tangent plane by the same amounts. G2 keeps degree 3 (Square goes to degree 5) and moves the neighbour's third CV onto the plane
as well, which is why it goes further. No choice in Rail holds the neighbour on its curve.

## What this means for Surfcore

- Square: "Free Boundary" as the default that moves, and "G0 Position" that holds, are Alias' choices.
- Square with G1 (`squarerule.py`) now gives Alias' CVs within 0.00001 mm for the G1 rows of part 2 (Free, and all at G0 Position) and for 14 more surfaces between
  other curves (set V of `square_2027.json`). A history holds "POSITION" for a boundary at G0 Position; the option itself comes with branch fin7.
- Square with G2 and Rail were not compared with these inputs.
- Rail: Alias' name for the default is "G0 Position". A choice "Free Boundary", and one that holds the edge exactly, are not in Alias.

## Not measured

- Rail: neighbours at Implied Tangent, Implied Curvature or Tangent Angle; Sweep Modes other than Natural; 2+ generation curves;
  Explicit Control; Colinear; Max. New Spans above the default.
- Square: neighbours at Implied Curvature; G2 with surface edges as neighbours; Blend Type Cubic, Explicit Control and Colinear with these inputs.
- A neighbour that is itself at G1 / G2 to another surface, floors that are not flat, trimmed edges, curves with more spans.
- One pair of angles (30 and 70 degrees) and one build of each case.
