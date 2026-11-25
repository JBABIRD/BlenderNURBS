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
