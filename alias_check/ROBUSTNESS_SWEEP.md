# Robustness sweep of the surface creation and surface edit tools (2026-12-16)

Not a comparison with Alias: the tools were run in Blender 5.2 in the background on inputs unlike the compared test
parts and the results measured (distance to the inputs' edges, angle at the joined edges, NaN, folds, trims, the display
against the surface, the same result in both unit scales, after a moved / rotated / scaled object transform, with the
inputs reversed or picked in the other order, after a history update and after undo). Inputs: degrees 1, 2, 3, 5, 7 with
uneven spans, rational surfaces (cylinders, half sphere, cone), closed and periodic surfaces, trimmed surfaces, short and
nearly tangent edges. The fixes keep every result compared with Alias (smoke tests "Sweep ...", and the tools' own).

## What was wrong and now holds
- Surface Fillet round a closed shape (a pipe, cone or half sphere through a plate, a pipe on a pipe, a pipe of several
  surfaces): the fillet runs once round, 360 degrees, starts on the seam (or where the ring leaves the surfaces) and
  closes; its contact lines do not jump across the seam, so both surfaces are trimmed along them. It ran on past its
  start before (394 degrees) or stopped at the seam. Build Theoretical likewise.
- Intersect and Trim's intersection lines on a closed surface: cut at the seam, or turned to start there, so that a trim
  divides the surface.
- The trim a fillet, flange or gap makes on a surface that is trimmed already: holes inside the part cut away go with it,
  and a line that crosses a hole or the border cuts there. The hole's loop stayed before, so a plate with a hole came out
  with the part inside the fillet filled again.
- Closed surfaces made by Close (not clamped): the border curve is the surface's, not the row of border CVs; Offset,
  Blend, Align and Rebuild clamp first. Closest points are found across the seam.
- Closest points on curves and surfaces with corners or thin sections (polylines and their extrusions, bevelled
  profiles): every span whose CVs come near enough is searched on its own. One point in ten on an extruded zigzag line was
  up to 4 mm off before; this is what picks, measuring, trimming and the fit of contact lines use.
- Rational surfaces: Extend is exact; Offset, Freeform Blend, Align, Square and Draft take them through a polynomial
  surface or curve within the tolerance (they were refused or up to 5 mm off).
- Rail Surface: the result does not depend on the directions of the rails and generation curves or on the order of the
  rails.
- Curves on surface and trims follow Reverse, Close, Detach and Rebuild of their surface.
- Surface Offset: ends at the closest fit when more spans stop helping (an offset larger than the radius of curvature
  ran to 64 x 64 spans); the pole row stays one point.
- Set Planar from open curves that meet end to end: one loop; curves that do not close are refused.
- Trim Convert: a region with few points per side converts; five sides are refused ("does not have 4 edges", as Alias).

## Known limits
- A fillet whose ball is larger than the space inside a pipe: refused when its surface runs away; with a ball slightly too
  large the fillet follows the pipe's side instead of going round (geometrically right, rarely wanted).
- A fillet round a pipe on a plate that does not reach all the way round: G1 Circular runs on over the plate's border all
  round (Alias' rule "as far as either surface reaches"), the sections built through Center Radius stop there with slanted
  ends. Not compared with Alias.
- A variable radius round a closed shape with different start and end radius steps at the seam by the difference; since
  v0.423.0 the trimmed surfaces are cut along that step too (the plate stayed whole between the two ends before).
- Draft To Surface keeps the draft's spans (Alias' rule): a straight line drafted to a curved surface only meets it at
  its ends (1.2 mm off on the test part).
- Draft angle, Fillet Flange, Tube Flange and Panel Gap take their side from the curve's direction.
- Skin does not turn a curve that runs the other way; a revolve profile that crosses the axis folds.

# Second sweep (2026-12-16): curve tools and Trim Surface's regions
Offline in background Blender, not compared with Alias beyond the rules already recorded. 16 curves (degrees 1 to 7, even
and uneven knots, repeated knots, polylines, closed and periodic curves, a nearly straight and a 3D one) through Rebuild,
Offset, Extend, Duplicate Curve, Reverse, Detach, Insert, Close, Trim, Fillet, Blend, Attach and Combine, each also as
history update, in a millimetre scene, on rotated and on scaled objects and with the curves reversed; 37 trims of plates,
pipes, a torus and a half sphere with the surface's U and V reversed and swapped. Rational curves do not occur: every
curve the add-on writes is polynomial (within 2e-5 mm).

## What was wrong and now holds
- Project / Trim's projection across the seam of a closed surface: separate curves on each side of the seam, all on the
  wall they started on. Before: one curve through the inside of the pipe (28 mm off), or on to the other wall; a hole
  over the seam cut nothing.
- A projected curve that leaves the surface ends on its edge (bisected), one curve per part.
- Trim Surface: lines that meet end to end with rounding between their ends cut; a line along the border or along an
  earlier trim adds no region.
- Curve Fillet on crossing curves: the corner of the picked parts (the curves' middles when nothing was picked), not one
  that depended on the directions. Trim on a closed curve removes only its part at the corner.
- Curve Offset, plane Auto: the side no longer depends on rounding in the object's matrix (left of the curve seen from +Z,
  the rule of OFFSET_2027.md).
- Combine Curves with a straight curve slanting to the axes (up to 400 mm off before); the result reaches the ends.
- Closed curves: Rebuild > Match knots keeps the shape; Extend refuses them with a message; Close with Preserve Shape
  keeps corners (repeated knots).
- Extend by more than about three times the curve's own length: the length asked for.

## Measurements in Alias that would decide what is left as it is
1. Skin, second curve reversed: lines (0,0,0)-(100,0,0) and (100,60,0)-(0,60,0), Skin, defaults. Does the surface cross
   itself (area 3000 mm2 of two triangles) or does Alias turn the curve (6000 mm2)? Surfcore: crosses.
2. Side of Fillet Flange, Tube Flange, Panel Gap: plate 100 x 100 in z = 0, curve on surface from (20,50) to (80,50), tool
   with defaults; then Reverse Direction on the curve and the tool again. Read the side of the flange (y of its free edge)
   and the sign of z. Surfcore: changes side with the direction.
3. Draft, angle 10, pull +Z, length 20 on the line (0,0,0)-(100,0,0) and on its reverse: sign of y at the free edge.
   Surfcore: changes sign.
4. Variable fillet round a pipe: cylinder r 50 (z 0..80) and plate 160 x 160 at z = 40, Surface Fillet, Variable, 6 mm at
   the start, 9 at the end. Radius on both sides of the seam, one closed surface or a step? Surfcore: a step of 3 mm.
5. Fillet span count on uneven degree 2 surfaces: Surface Fillet, defaults, on two 2 x 2 surfaces with CVs at the Greville points
   of (200u, 200v, 8 sin(pi u) sin(0.9 pi v)), inner knots u 0.1 0.6, v 0.3 0.35, and (100 + 10u + 6 sin(pi v), 200v,
   -40 + 140u), inner knots u 0.2, v 0.15 0.8. Read the spans (Surfcore 22 x 1) and the largest angle at the contact
   lines (Surfcore 0.25 degrees, beside the first surface's inner knots, where its curvature jumps). Surfcore counts spans by position
   only; adding spans until 0.1 degrees was tried and no number up to the limit reached it.
6. Rebuild, Reduce spans, 1 mm, on a closed degree 3 circle r 25: largest deviation. Surfcore 4 mm (the recorded rule
   tests each removed knot by itself).
7. Curve Fillet with Trim, circle and line: which part of the circle is left.
8. Attach of a degree 2 and a degree 3 curve: refused (Surfcore) or raised to degree 3?
9. Project along a vector through a pipe: curves on both walls or only on the near one (Surfcore)?
10. Trim, hole over a pipe's seam: does one selector take both halves? (Surfcore: two regions.)

Stitch And Seam: a seam that runs past the border where the line meets it obliquely is Alias' own rule (Flow Extend,
STITCH_SEAM_2027.md), no defect.
