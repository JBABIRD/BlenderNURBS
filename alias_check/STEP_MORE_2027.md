# STEP: what Alias 2027.1 reads of surfcore/tests/data_more.stp (2026-12-17)

The file: dev/make_step_more.py (every item and where it lies).

(`alias_api.retrieve`, all retrieve options at their defaults: curves, points, invisibles, topology on). "Translation of files_more.stp succeeded", but of the file as it is ONLY THE MAPPED ITEM
   arrives: root > Twice > one 1 x 1 surface 0 .. 10 mm, i.e. SQ, WITHOUT the operator (no scale 2, no mirror, not at x 500); the shell model and the geometric set in the same plain
   SHAPE_REPRESENTATION are dropped without a message. With the root replaced by a MANIFOLD_SURFACE_SHAPE_REPRESENTATION with only the shell model, or a GEOMETRICALLY_BOUNDED_SURFACE_SHAPE_REPRESENTATION with
   only the geometric set, everything comes (the group gets the file's name, below it a group "node#n"):
   - CONE2, EDGES, PARAB, HYPER: trimmed surfaces, names LOST (face#n); the cone degree 1 x 2, 7 spans in v; the planes 1 x 1 with 0.001 mm to spare.
     BEZ: "surface", not trimmed, 3 x 3 (from 1 x 2). SQ also came (face#n, 0 .. 10), as a part of its own.
   - RTSCYL, RTSBSP, DISC: names kept, trimmed surfaces: RTSCYL the whole cylinder round (1 x 2, 7 spans) z 5 .. 15 with a trim; RTSBSP the whole 100 x 100 plane with a trim; DISC a plane with a circle as
     trim, with a new shader (the red); the others DefaultShader.
   - ELL degree 2, CVs (146,0) (146,3) w 0.70711 (140,3); BACK degree 2 from (160,4) over (164,4) w 0.70711 to (164,0): the direction follows the sense.
   - COMP: ONE curve, degree 1, 2 spans, 3 CVs, the corner kept. QUN: degree 2, 2 spans, 4 CVs.
   - PNT: a construction point, named Point#n.
   - RTSBSP (INVISIBILITY) is VISIBLE.
   - The layer comes in and holds RTSCYL and RTSBSP, but its name is the assignment's DESCRIPTION ("it's /* no comment */ here"), not its name (Koerper with umlaut).
