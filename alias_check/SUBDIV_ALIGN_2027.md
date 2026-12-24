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
  5 recorded, exact); the points are then laid on it. **Align** does the same without keeping the curve.
- **Generate Srf** (one span each way; five recordings with 18, 25 and 42 points, `subdiv_align_2027.json`, every CV within 0.00015 mm,
  the 18 points in three rows within 0.005 mm), lengths in cm, N points:
  1. Parameters along the points' two longest principal axes, the box 5 % larger at each end (its sides a, b).
  2. A bicubic S by least squares of S(t_i) - P_i plus 0.889 (N + 1) times the bending energy: the mean over the 4 x 4 places 1/8, 3/8, 5/8, 7/8 of
     |Suu|^2 / a^4 + 2 |Suv|^2 / (a b)^2 + |Svv|^2 / b^4.
  3. The points' nearest places on S are the new parameters (once).
  4. The same fit again with 0.0016 / 9 sqrt(N) as the weight: that is the surface.
  Degree 2 and 1: this cubic reduced with its corners kept (exact). Three rows of points give a surface that swings far out (CVs 100 mm away on a 100 mm sheet), also in Alias.

Surfcore: Control Cage and Limit Surface as Alias; Whole Edge (G0, G1, G2 along the entire edge) is Surfcore's own. Subdiv Align Curve's Align and
Generate Curve: Edit Mode's right-click menu (`surfcore.subdiv_align_row`; with Limit Surface the curve goes through the limit positions, not recorded). Subdiv Align
Surface's Align and Generate Srf: the same menu (`surfcore.subdiv_align_patch`), by the rule above (until v0.465.0 plain
least squares, up to 0.12 mm off). Before this comparison Arc Length was spread closer in bends (up to 5 mm off) and Closest went to a table of
the curve (0.1 mm off); both fixed.

NURBS to Subdiv cannot be compared: Alias 2027.1 (Learning Edition) lists it in its menu file but has no such command (it answers as to an unknown one, and the
palette does not show it).
