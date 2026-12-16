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
- A variable radius round a closed shape with different start and end radius stays open at the seam by the difference.
- Draft To Surface keeps the draft's spans (Alias' rule): a straight line drafted to a curved surface only meets it at
  its ends (1.2 mm off on the test part).
- Draft angle, Fillet Flange, Tube Flange and Panel Gap take their side from the curve's direction.
- Skin does not turn a curve that runs the other way; a revolve profile that crosses the axis folds.
