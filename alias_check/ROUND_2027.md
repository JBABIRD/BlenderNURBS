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
