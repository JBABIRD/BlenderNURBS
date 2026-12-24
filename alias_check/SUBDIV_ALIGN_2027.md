# Subdiv Align Curve / Surface in Alias 2027.1 (2026-12-24)

Recorded with three sheets (cm; `subdiv_align_2027.json`), rule and numbers: `python dev/rec_subdiv_align.py`; smoke check "Subdiv Align as Alias".

Pick at least 3 points of the cage, then one of three buttons: Align, Align To Curve / Align To Srf (pick the target), Generate Curve / Srf.

- Options, curve: Align Control Cage (default) / Limit Surface; Approximation Degree 1 to 5 (2 default); Projection Type Closest (default) / Uniform with
  Distribution Type Parametric (default) / Arc Length; Modify Range Start 0, End 1; Create History on. Surface: the same Align; Approximation
  Degree 3 (default), 2, 1; Projection direction Closest (default), X, Y, Z Axis. No tangent or curvature continuity in either.
- Only the picked points move.
- **Control Cage**: each picked point goes to its target: the nearest point, the point along the axis, or (Uniform) even steps along the curve by
  parameter or by plain arc length, first point to last.
- **Limit Surface**: the targets of the points' limit positions (as they were), and the picked points are moved until their limit positions are there.
- All eight recordings follow this within 0.00002 mm. An axis that misses the surface: nothing changes.
- **Generate Curve**: one span of the Approximation degree from the first to the last point, inner CVs by least squares at chord-length parameters (degrees 2 and
  5 recorded, exact); the points are then laid on it. **Align** does the same without keeping the curve. **Generate Srf** (degree 3, 1 x 1 span, 42 points): parameters along the points' principal axes, the box
  5 % larger on each side (exact on a flat grid). Degrees 2 and 1 are the degree 3 surface reduced with its corners kept (degree 2: inner CV (3 (b1 + b2) - b0 - b3) / 4 each
  way, exact; degree 1: its four corners). On a flat grid with one point lifted by 0.01 mm the cubic is plain least squares (3e-4 of the response); with a lift of 5 mm its
  CVs are up to 0.06 mm from it, on the rough sheet up to 11.5 mm (at the points 0.12 mm). The difference grows with the square of the height and the CVs leave the regular
  grid sideways too, so the parameters are shifted. Tried without a match: refits after projecting the points onto the surface (degrees 1 to 3, one step or to the end, clipped or
  not, 1 to 6 rounds), smoothing terms, point weights, limit positions, any affine parameters.

Surfcore: Control Cage and Limit Surface as Alias; Whole Edge (G0, G1, G2 along the entire edge) is Surfcore's own. Subdiv Align Curve's Align and
Generate Curve: Edit Mode's right-click menu (`surfcore.subdiv_align_row`; with Limit Surface the curve goes through the limit positions, not recorded). Subdiv Align
Surface's Align and Generate Srf: the same menu (`surfcore.subdiv_align_patch`), with the parameters above and plain least squares; Alias' surface is up to 0.12 mm
from the points laid on Surfcore's (recording "generate srf"). Before this comparison Arc Length was spread closer in bends (up to 5 mm off) and Closest went to a table of
the curve (0.1 mm off); both fixed.

NURBS to Subdiv cannot be compared: Alias 2027.1 (Learning Edition) lists it in its menu file but has no such command (it answers as to an unknown one, and the
palette does not show it).
