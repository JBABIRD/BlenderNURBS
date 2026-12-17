<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# New Edit Point Curve, degree 2, 3, 5 and 7, Alias 2027.1 (2026-12-17)

P: (0,0,0) (40,30,0) (90,10,0) (150,40,0); R: (0,0,0) (75,11.25,0) (150,0,0) mm. All CVs in ep_curve_degree_2027.json.

- CVs = spans + degree: the points plus (degree - 1) end conditions; the knots are the chord lengths in cm (Chord) or 0 1 2 3.
- **The end tangent does not depend on the degree**: P Uniform (21.12182, 45.31963) at the start with degree 3, 5 and 7. Its direction is the tangent of the circle
  through the first three points (P 65.0, R 17.06 degrees), its length chord / knot interval.
- **Degree 5 and 7 also have a set second derivative, the same for both, and it is NOT the cubic's**: P Uniform start (12.12975, -0.45016), the cubic there has (61.47, 3.70).
  Degree 7 has third derivative 0 at both ends as well.
- Second derivatives (start / end): P Chord (2.42595, -0.09003) / (-1.5525, 0.22426); P Uniform (12.12975, -0.45016) / (-10.41452, 1.5044); R Chord (0.13033, -0.37389) / (-0.13033, -0.37389).
  Uniform against Chord they differ by the first (last) chord in cm ONCE (5.0 and 6.708), as a first derivative does, not squared. The formula: see the next section.
- Degree 2 (P): 5 CVs for 3 spans; start tangent as the others, the end tangent is free (11.09, 19.31).

## The rule for degree 5 and 7: solved (2026-12-17)
All seven recorded curves of degree 3, 5 and 7 (P and R, Chord and Uniform) come out within 5e-9 mm (max CV difference, 8-digit data).
1. End tangents as with degree 3: direction = the tangent of the circle through the first (last) three points, length = first (last) chord / first (last) knot interval.
2. Second derivative at the ends: take the **cubic C2 spline through the same points with CHORD knots (chord lengths in cm, also when the curve is Uniform)** and the same end tangents (length 10 mm per cm); its second derivative at
   the start (end) is the value. With Chord knots it is used as it is. **With Uniform knots it is multiplied ONCE by first (last) chord in cm / first (last) knot interval** (not squared, as it should be mathematically).
3. Degree 7: third derivative 0 at both ends as well.
4. Interpolate the points with the curve's own knots and these end conditions (n points: n + 2 conditions for degree 3, + 4 for 5, + 6 for 7; square system).
Degree 2: only the start tangent is set (4e-9 mm). Degree 4 (from Edit Point moves): both tangents and the second derivative at the start. Space curves: checked with Edit Point moves. Code: alias_check/edit_point_rule.py (`ep_curve`).
