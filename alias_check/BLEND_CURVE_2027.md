# Blend Curve (Blend Curve Toolbox > new): recorded in Alias 2027.0.1 (2026-11-11)

Blend Curve Options (double-click "new"): Knot Spacing Uniform (Chord), Shape Type Relaxed (Tight),
Curve Degree 5 (1, 2, 3, 5, 7), Auto Align at Surface Curves on, Curve to Curve Continuity G2 (G0),
Pivot Position First Blend Point (Origin, Curve Center). Toolbox: new, pt add, edit, planar, detach,
mk mst, pt loc, pt ray, pt G0, geomtr, deg 1, chord, relax.
Workflow: "new", Ctrl+click near the end of the first curve, Ctrl+click near the end of the second.
Result blend#N, degree 5, 1 span (6 CVs).

CVs read off the screen (Top view, 1.92 px/mm, about +-0.5 mm):

1. Lines (150,-150)-(250,-150) and (350,-50)-(450,-50), blend from the first end to the second start:
   (250,-150) (270,-150) (290,-150) (310,-50) (330,-50) (350,-50). Tangent lengths 20, 20 / 20, 20.
2. Lines (500,-150)-(600,-150) and (750,-50)-(750,50):
   (600,-150) (659.9,-150) (707.3,-150) (750,-122.4) (750,-89.6) (750,-50).
   Lengths along the tangents: a = 59.9, b = 47.4 (start), c = 39.6, d = 32.8 (end).

3. Lines (500,150)-(600,150) and (650,250)-(650,350): (600,150) (620.3,150) (636.5,150) (650,178.1) (650,209.9)
   (650,250): a = 20.3, b = 16.2, c = 40.1, d = 31.8.

4. Lines (850,-500)-(950,-500) and (1050,-400)-(1120.71,-329.29) (45 degrees; the tangent lines meet at the first
   end), 3.5 px/mm: (950,-500) (P1 hidden under P0's marker) (959.6,-500) (978.7,-471.1) (1009.9,-440) (1050,-400).
5. Lines (850,-650)-(950,-650) and (1010,-530)-(1110,-530) (parallel, chord 60 x 120): (950,-650) (961.7,-650)
   (973.7,-650) (986,-530) (998,-530) (1010,-530): all four tangent lengths 12 = 0.2 x 60 (|chord| / 5 would be 26.8).

6. Curved end: CV curve (800,-480) (850,-480) (900,-460) (930,-430) (degree 3, 1 span) to the line (990,-340)-(990,-310):
   (930,-430) (953.7,-406.0) (966.0,-377.7) (990,-365.7) (990,-351.7) (990,-340). Surfcore v0.28.0: (954.0,-406.0)
   (965.5,-378.5) (990,-367.0) (990,-352.0): within 1.3 mm (G2 to the curved end included).

Adopted in v0.28.0 (core align::relaxed_start, test blend_curve_relaxed_like_alias): the blend starts from the
parabola P0, K, P5 when the end tangent lines meet ahead of both ends at K, otherwise from the cubic with tangent
lengths of a third of the chord's projection on each tangent; raised to degree 5, then aligned G2 as before (which
moves the second CVs onto the tangent lines). Result: tangent lengths within 0.3 mm of Alias, second CVs within
2.5 mm (cases 2 and 3 are about 2 mm short of Alias there), case 1 identical.

Pattern in cases 2 and 3 (end tangents meet at a corner K): P1 = P0 + 0.4 (K - P0), P2 = P0 + 0.72 (K - P0), and the
same from the other end (0.4 = degree elevation of the quadratic P0, K, P5; P2 is then moved onto the tangent line
for G2, a little further than the elevated quadratic's 0.7). Case 1 (parallel tangents, no corner) instead gives
P1, P2 at 0.2 and 0.4 of the chord's projection: the elevated cubic Hermite with tangents of the chord length.
With a, c fixed, minimising |C'''|^2 gives b = 5/6 a, d = 5/6 c (Alias 0.8).

Surfcore's blend (core blend_curve, tangent length |chord| / 5 for all four): case 1 gives 28.28 (Alias 20),
case 2 36.06 for all four. Candidates for Alias' "Relaxed" shape (free tangent lengths, G2 to the lines):
- minimum of the integral of |C''|^2: case 1 exact (20 x 4), case 2 (48.5, 41.5, 32.3, 27.7): about 20 % short.
- |C'|^2: case 2 negative lengths; |C'''|^2: (75, 50, 50, 33.3); bending energy and curvature variation: far.
- |C''|^2 + 0.063 |C'''|^2: (59.5, 49.0, 39.7, 32.7), within 1.6 mm, but the weight was fitted to these numbers.
These energy ideas were not adopted (see the rule above). Not recorded: G0/G1/G3, Tight, blends in 3D.

## Freeform Curve Blend (Curves palette)

Control window: Side 1 / Side 2 Continuity G1 Tangent, Alignment Curve Flow, Flip 1 / Flip 2, Planar off, Closest Point off,
Blend Control Shape, Lock Shape Controls on, Side 1 / Side 2 Shape 1.0, Rebuild off; Update, Undo All, Next; Build button.
Prompt "Select first side end point.": the clicks pick points on the curves (they snapped to the lines' middle edit
points), the blend runs between them. Result on the 45-degree lines of case 4: degree 3, 1 span. Its CVs were not
displayed, so not recorded. Surfcore: the palette entry runs Blend Curve with G1/G1 (degree 3) from the curve ends.
