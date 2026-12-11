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

Surfcore v0.278.0: Arc (Chord) and Build Theoretical contacts equal to Alias' (within 5e-5 mm), inner CVs up to
0.12 mm off (it drew the Radius construction's G1 Tangent table).

## The section under Arc (Chord) / Build Theoretical (found 2026-12-11, Surfcore v0.279.0)

Alias draws other sections here than under Construction Type Radius (same corner, same contacts):
- G1 Circular: the cubic circle approximation (legs 4/3 tan(sweep / 4) r, sweep = 180 - corner angle) raised to
  degree 5. (Radius: a different quintic, `arc::fillet_arc`.) Planar 60 degrees, Tangent Length 10: (7690, 0)
  (7692.66667, 0) (7694.83333, 1.44338) (7696.16667, 3.75278) (7696.33333, 6.35085) (7695, 8.66025); Radius
  construction, Tangent Offset 5.7735 (the same contacts): (7692.53324, 0) (7694.86888, 1.38938) (7696.2312, 3.74899)
  (7696.26662, 6.46641).
- G1 Tangent: that polygon's edge directions kept, its five arms set to a x (1, (1 + F) / 2, F, (1 + F) / 2, 1)
  (F the Form Factor), a closing it from contact to contact (core `arc_g1_shape`). The turning angles depend only
  on the corner angle (90: 24.119 / 20.881, 60: 33.671 / 26.329, 120: 15.497 / 14.503 degrees).

Alias' Arc (Chord) G1 Tangent sections, Tangent Length 10 (x, z at y 0; floor z 0; corner (3700, 0) at 90 degrees,
(7700, 0) at 60 and (9700, 0) at 120, the wall leaning over (60) or away from (120) the floor):

case | section
--- | ---
90, F 0.5 | (3690,0) (3694.2652,0) (3697.1849,1.3072) (3698.6928,2.8151) (3700,5.7348) (3700,10)
90, F 1.0 | (3690,0) (3693.30203,0) (3696.3158,1.34931) (3698.65069,3.6842) (3700,6.69797) (3700,10)
90, F 0.3 | (3690,0) (3694.82859,0) (3697.69318,1.28252) (3698.71748,2.30682) (3700,5.17141) (3700,10)
90, F 1.5 | (3690,0) (3692.69373,0) (3695.76694,1.37592) (3698.62408,4.23306) (3700,7.30627) (3700,10)
60, F 0.5 | (7690,0) (7693.5157,0) (7695.7101,1.4619) (7696.589,2.9842) (7696.7578,5.6156) (7695,8.6603)
60, F 1.0 | (7690,0) (7692.63677,0) (7694.8312,1.46187) (7696.14958,3.74538) (7696.31839,6.37674) (7695,8.66025)
120, F 0.5 | (9690,0) (9694.70122,0) (9698.09894,0.94211) (9700.13463,2.11742) (9702.64939,4.58888) (9705,8.66025)
120, F 1.0 | (9690,0) (9693.71022,0) (9697.28554,0.99136) (9700.49869,2.84647) (9703.14489,5.44711) (9705,8.66025)
60, Radius, Tangent Offset 10 | (7682.6795,0) (7688.5673,0) (7692.6387,2.4219) (7694.2219,5.1641) (7694.2837,9.901) (7691.3397,15)
(Chordal Distance 10 at 60 degrees equals Tangent Length 10.)

Surfcore v0.279.0: Arc (Chord) G1 Tangent / Circular equal to Alias' on all these and on the curved floor (every CV
within 5e-5 mm). Open: Build Theoretical on the curved floor, where the two tangent legs differ (9.9852 / 9.8686):
Alias keeps the arms equal on both sides (4.1130, x 0.75, x 0.5: a = 0.41432 x the mean leg, as Arc's 0.4143 at the
same angle) and turns the polygon unevenly (25.54, 21.31, 22.83, 26.42 degrees against Arc's symmetric 25.98, 22.07,
22.07, 25.98). Surfcore draws the symmetric shape in the oblique frame (inner CVs 0.033 mm off). Neither equal cubic
legs solved by closure nor an antisymmetric turn change reproduced it.
