<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# New Edit Point Curve, degree 2, 3, 5 and 7, Alias 2027.1 (2026-12-17)

P: (0,0,0) (40,30,0) (90,10,0) (150,40,0); R: (0,0,0) (75,11.25,0) (150,0,0) mm. All CVs in ep_curve_degree_2027.json.

- CVs = spans + degree: the points plus (degree - 1) end conditions; the knots are the chord lengths in cm (Chord) or 0 1 2 3.
- **The end tangent does not depend on the degree**: P Uniform (21.12182, 45.31963) at the start with degree 3, 5 and 7. Its direction is the tangent of the circle
  through the first three points (P 65.0, R 17.06 degrees), its length chord / knot interval.
- **Degree 5 and 7 also have a set second derivative, the same for both, and it is NOT the cubic's**: P Uniform start (12.12975, -0.45016), the cubic there has (61.47, 3.70).
  Degree 7 has third derivative 0 at both ends as well.
- Second derivatives (start / end): P Chord (2.42595, -0.09003) / (-1.5525, 0.22426); P Uniform (12.12975, -0.45016) / (-10.41452, 1.5044); R Chord (0.13033, -0.37389) / (-0.13033, -0.37389).
  Uniform against Chord they differ by the first (last) chord in cm ONCE (5.0 and 6.708), as a first derivative does, not squared. The formula for the vector itself: not found.
- Degree 2 (P): 5 CVs for 3 spans; start tangent as the others, the end tangent is free (11.09, 19.31).
