# Tube Flange: recorded in Alias 2027.0.1 (2026-11-09)

Units mm. Input: the edge x = 0 of the floor from FILLET_2027.md (Skin c1 -> c2; c1 is
(0,0,0) (0,100,30) (0,200,30) (0,300,0), degree 3, 1 span). Alias' floor normal points down
(U along the curve x V across the skin).

Alias defaults (dialog): Tube Continuity G1 Circular, Radius 10, Flip off; Flange Type Sweep
angle, Sweep Angle 90, Create Flange on, Length 10. The arrows showed the tube going outward
(-x) and down. Build gives a group `Tube_Flange` with **two surfaces**:

surface | Alias degree (U, V) / spans | Surfcore 0.18.4
--- | --- | ---
tube_srf | 5 x 5 / 1 x 1 | 5 x 5 / 1 x 1
flange_srf | 5 x 1 / 1 x 1 (U along the edge) | 5 x 1 / 1 x 1

Group CV box: Alias (-10, 0, -19.1565) .. (0, 300, 27.2466);
Surfcore (-10, 0, -19.1565) .. (0, 300, 27.0).

So the tube starts on the edge, tangent to the surface, heads away from it and bends 90 degrees
with radius 10 toward the normal side; the flange continues straight for 10. Before 0.18.4
Surfcore centred the arc on the edge, joined tube and flange into one surface and kept the
edge's degree 3.

Open: the box top (27.2466 vs 27.0) differs, so Alias' tube rows are not exactly the
degree-elevated edge; the separate tube/flange boxes in Alias were not read. Surfcore carries the
section with a rotation-minimizing frame from the curve start, not the surface normal at each
station (identical here because the edge is planar).

# Alias 2027.1 (2026-12-08), curves on surface

Flat bicubic plate 200 x 200 mm (z 0, normal +z), curve on surface x = 100 along +y (AlToolProject), defaults
(G1 Circular radius 10, Flip off, Sweep angle 90, Create Flange on, length 10): group Tube_Flange with tube_srf
(5 x 5, 6 x 6 CVs, 1 span along, knots 0 .. 20 = the curve's length in cm) and flange_srf (5 x 1, same knots).
Every tube row (x, z): (100,0) (96.858407,0) (93.709679,1.233701) (91.233701,3.709679) (90,6.858407) (90,10);
the flange (90,10) -> (90,20). So the tube starts on the curve itself, runs along n x t (here -x), turns toward the
normal over the sweep, and its section is Alias' degree-5 arc (the same as Fillet Flange's G1 Circular,
alias_check/FILLET_FLANGE_2027.md), not Surfcore's arc_three_points.

Doubly curved plate (CV z = [0,18,18,0][i] + [0,6,-6,0][j]) with the cubic curve on surface of FILLET_FLANGE_2027.md
test 2: tube_srf 7 x 6 CVs, 2 spans along (knots 0 10.1776 20.3553 cm), the whole curve. The first row starts at
the curve's start (96.372205, 0, 13.482233), the section lies in the plane across the curve, along n x t and the
normal there. Tube Flip: the same side, the arc turns against the normal (first row ends (86.88701, -1.94076,
3.17376), the flange runs down).

Surfcore v0.210.0 (fflange.tube_flange, history rule "STATIONS"): sections at 81 stations, each in the plane across
the curve with the surface normal there, fitted along (degree 5, uniform spans, first and last rows exact, fewest
spans within the position tolerance). Flat plate exact (4e-7 mm); curved plate: first and last rows within 0.0001
mm, Tube Flip's first row too; Alias' surface within 0.1 mm of Surfcore's (Alias 2 spans, Surfcore 4 at 0.01 mm;
the same span difference as Fillet Flange). Side: n x t on a curve on surface; on a surface edge outward (the
2027.0.1 test above: now box top 27.2576 against Alias' 27.2466, before 27.0; the rest of the box and 1 span as
Alias). Tube Flip now keeps the side and turns the arc against the normal (before it also swapped the side).
Builds made before keep their old rule. Not built: Flange Type Parting line, Explicit Control, Tube Flange Range,
Continuity other than G1 Circular (Alias' Continuity list was not opened).
