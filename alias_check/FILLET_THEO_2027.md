# Surface Fillet: Build / Existing Theoretical, recorded in Alias 2027.1 over the MCP (2026-12-11)

AlToolSurfaceFillet, Section G1 Tangent, Form Factor 0.5, Trim Off, history off, flow Auto / Auto / Auto, length
10 mm (API chordal_length 1.0 cm). Construction Type Arc (Chord) and Build Theoretical, each with Chordal Mode
Tangent Length and Chordal Distance.

## Planar corner C (floor z 0, wall x 3700, 90 degrees)

Build Theoretical gives exactly Arc (Chord)'s fillet (5 x 5, 1 x 1), for both modes:
- Tangent Length 10: section (3690, 0) (3694.2652, 0) (3697.1849, 1.3072) (3698.6928, 2.8151) (3700, 5.7348) (3700, 10)
- Chordal Distance 10: (3692.9289, 0) (3695.9449, 0) (3698.0094, 0.9243) (3699.0757, 1.9906) (3700, 4.0551) (3700, 7.0711)
(x, z at y = 0.) G1 Circular with Build Theoretical, Tangent Length 10: (3690, 0) (3693.3137, 0) (3696.3137, 1.3431)
(3698.6569, 3.6863) (3700, 6.6863) (3700, 10).

Existing Theoretical without further input: execute status 1, last_status 11 (no result): it needs an existing
theoretical edge (not given over the API).

## Curved floor

Floor: degree 2 x 1, CV rows x 5500 (z 0), 5650 (z 60), 5800 (z 0), y 0 .. 300 (z = 120 t (1 - t), x = 5500 + 300 t).
Wall: x 5700, z -50 .. 150. The theoretical edge (the surfaces' intersection) at y = 0: K = (5700, 26.6667).
Sections at y = 0 (x, z), all 5 x 5, 1 x 1 span:

case | contacts | inner CVs
--- | --- | ---
Arc, Tangent Length 10 | (5690.0566, 27.8606) (5700, 36.7985) | (5694.1762, 27.4206) (5697.0983, 28.4773) (5698.6389, 29.8621) (5700, 32.6554)
Build Theoretical, Tangent Length 10 | (5690.0713, 27.859) (5700, 36.6667) | (5694.161, 27.422) (5697.0698, 28.4488) (5698.6276, 29.7912) (5700, 32.5538)
Arc, Chordal Distance 10 | (5692.541, 27.587) (5700, 34.2476) | (5695.6254, 27.2371) (5697.8183, 28.0189) (5698.976, 29.0527) (5700, 31.1435)
Build Theoretical, Chordal Distance 10 | (5692.5086, 27.5907) (5700, 34.2148) | (5695.593, 27.2411) (5697.7903, 28.0103) (5698.964, 29.0258) (5700, 31.1107)

The rule for Build Theoretical's contacts (exact to 1e-4 here): in the plane square to the theoretical edge, both
contacts lie at the same straight distance d from K: Tangent Length: d = 10 (wall contact 36.6667 - 26.6667; floor
contact 10.0000 from K); Chordal Distance: the contacts 10 apart (d = 7.548 each). Arc (Chord) measures from the
corner of the contacts' tangent lines instead (Tangent Length: both 10 from it).

Surfcore (v0.278.0): Arc (Chord) and Build Theoretical contacts equal to Alias' (within 5e-5 mm). The inner CVs
differ by up to 0.12 mm: Alias' G1 Tangent section on a curved face is not the planar-corner table (`G1_TANGENT_TABLE`)
at the tangent lines' angle. Example, Arc Tangent Length: the legs are both 10 (corner angle 83.90 degrees), Alias'
leg CVs 4.1430 from the contacts (fraction 0.5857 of the leg from the corner), the planar table 0.5948 at 83.90
degrees (0.5857 would be about 88 degrees). With Build Theoretical's unequal legs (9.9852 / 9.8686) Alias' two leg
CVs are again equally far from their contacts (4.1129). Rule not found.
