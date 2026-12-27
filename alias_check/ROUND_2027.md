# Round: recorded in Alias 2027.0.1 (2026-11-10)

Input `roundtrip/lpair.igs` (exported by Surfcore): floor Skin of lines x = 900 and x = 1100
(y 800..1100, z 0) and wall Skin of lines z = 0 and z = 100 at x = 1100: an L sharing the edge
x = 1100, z = 0. Both degree 3 x 1, spans 1 x 1.

Alias Round dialog defaults: Continuity G1 Circular, Initial Radius 10, Create Corner Blends on
(Equal radius corner: three surfaces, Unequal: single surface, Mitred: sharp, Four sided: with
setbacks, Single fillet: trim, Fadeout: tangent), Trim Type Automatic. Workflow: Pick Edges,
click the edge (manipulator shows 10.0), Build.

Result: group `round`, surface `fillet`, degree (U, V) 3 x 5, spans 1 x 1, box (1090, 800, 0) ..
(1100, 1100, 10). U runs along the fillet with the edge's degree (3), V across (5).

Surfcore 0.19.7: identical (degree 3 x 5, spans 1 x 1, same box). Fillets from Surface Fillet and
Round now have U along the fillet as Alias (before 0.19.7 U was across); Round lowers the degree
along the fillet to the edge's degree when that is exact within the position tolerance.
Not done: corner blends where rounds meet, variable radii, trimmed edges.

## Curved surfaces and the continuities (Alias 2027.1, 2026-12-27, round_curved_2027.json: 3 rounds on one pair of curved plates)

- The Radius is the **ball's** for every Continuity: G1 Circular, G1 Tangent and G2 Curvature have the same contact lines; between them Surface Fillet's sections with Form Factor 0.5
  (G2: arms 1 : 0.75 : 0.5 and the surfaces' curvature). The Round window has no Form Factor and no Center Radius.
- Surfcore's G2 Curvature was in fact circular until v0.484.0 (the core's single fillet took no notice of the section), its G1 Tangent took the Radius for the middle of the section.

largest distance along the edge, mm | before | now
--- | --- | ---
G1 Circular | 0.005 | 0.005
G1 Tangent | 0.95 | 0.005
G2 Curvature | 1.04 | 0.005

- Alias runs the round about 1.3 mm past both ends of the edge as separate spans (knots -0.12 and 9.90 cm for an edge of 9.77), then trims; Surfcore ends at the plates' borders. Degree 3 along
  with 4 spans in between, where Surfcore needs 1 span of degree 5.
- History key `"ball": true`; older rounds keep their shape.
- Not compared: several edges (corner blends), changed manipulator radii, Trim Type.
