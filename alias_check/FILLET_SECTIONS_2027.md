# Surface Fillet: Curvature-Arc, Bias, Chamfer crown, explicit degrees (Alias 2027.1 over the API, 2026-12-18)

Raw numbers: `data/fillet_sections_2027.txt`. `AlToolSurfaceFillet`, radius 10 mm, history and trim off, Multiple, flows Auto, API form_factor (centre radius =
radius x form). Planar corners of 60 / 90 / 120 degrees: CVs (floor, wall) = distances from the corner along the floor and along the wall (oblique frame), wall's contact
first. Curved floor: z = 0.0025 (60 - x)^2, wall x = 60, CVs (x, z). Run 4 holds one earlier Bias table (Knee 0.5 and 1; CVs (floor, wall)).

## Chamfer crown (rule complete)
Chord = straight line between the contacts (length c), h = crown height: the value (Absolute) or value x c (Proportional). Height off: a degree 1 section.
- Crown Shape 1: degree 2, the middle CV 2 h from the chord's middle, square to the chord, towards the corner (Flip: the other way).
- Any other shape s: degree 3, the two inner CVs 4/3 h off the chord, centred, (1 - 2 s / 3) c apart, not below 0 (s >= 1.5: both on one spot).
- Crown Position p (-1 .. 1) shifts along the chord towards the floor (the second set): shape 1: by p c / 2; otherwise by p (1 - apart / c) c / 2.
Curved floor, Absolute 3: middle CV (58.86687, 0.91736), same rule from the chord of the contacts.

## Explicit Control (planar 90 degrees)
Sections keep the shape's rule with the degree asked for: Circular 3: (0, 4.4772); 6: (0, 7.3133) (0.8662, 4.713) (2.4942, 2.4942); Tangent 3: (0, 2.612); 6: (0, 6.2736)
(0.9011, 3.5687) (2.03, 2.03); Curvature with degree 3 stays at 5, 6: (0, 5.8918) (0, 2.8106) (1.0382, 1.0382). Spans asked for did not act on this straight run (1 span).

## Curvature-Arc (rule found 2026-12-18 from the numbers)
In the oblique frame of the two tangent lines (corner 0, contacts at distance d = 1). Degree 5, knots 0, 1/3, 2/3, 1, 8 CVs, symmetric:
- P1 = 7/9, P2 = (112 + 49 a) / 270, a = Arc Range (0.1 .. 1), both on the tangent line.
- Middle radius of curvature R = the middle radius of the **G2 Curvature** section (`curvature_shape`) with the same contacts and Form Factor.
- P3 (its mirror P4): radius of curvature R at t = 0.5 and at t = 0.4 (so 0.6). That is the arc in the middle.
- P3 never goes beyond the line P2 P5 (x + y <= P2). Where the two radii cannot both be had inside it, R holds at 0.5 and the curvature at 0.4
  comes as near as it can.
Rows: 23 of 27 within 7e-5 mm, among them 60 / 2.0 / 0.1, 60 / 2.0 / 0.5, 60 / 1.0 / 0.1, 90 / 2.0 / 0.1, 120 / 2.0 / 0.1 (P3 on the line P2 P5: no
failed solutions, the limit acts). The other four have no arc (60 / 0.5 / all ranges, 90 / 0.5 / 1.0: the curvature at 0.4 stays 8, 18, 28 and 5 %
off): P3 0.091, 0.034, 0.024 and 0.021 mm from the nearest point, a flat minimum (Alias' own miss is at most 3e-5 above the least one).
Curved floor (2 rows): the curvature at 0.4, 0.5, 0.6 is the same again, 1 / 3.98335 and 1 / 5.83742 mm = the middle of the curved G2 section
(`curvature_section_g2`) to 1e-5; the floor's third CV is off the tangent line by 5/2 |k| arm^2 (G2). **Not found**: the arms at the two ends differ
(P1: 0.218573 / 0.225837 d and 0.219266 / 0.225157 d against 2/9 = 0.222222; P2 likewise). Tried: the corner moved along the tangents, the normals of
the G2 section's middle, the line through its lifted CV, least change of all CVs. With 2/9 at both ends the curves are 0.041 and 0.011 mm apart.

## Bias (rule found)
Degree 7, 1 span, every CV on the triangle E, contacts; also on the curved floor (no curvature taken there). C = the cubic circle approximation of the
ball's arc (legs l = 4/3 tan(sweep / 4) r); b = Bias Factor <= 0.5 (1 - b: the mirror image); k = Knee Ratio.
- E = where C's normal at t = b meets the first tangent line (b = 0.5: the corner).
- P1 = where C's normal at t = u b meets it; u = 0.1 + 8/9 (1 - k), not below 0.1 (measured: k 0.5: 0.54444 = 49/90, k >= 1: 0.1).
- P6: as far from its contact as P1 for b > 0.2; up to b = 0.2 it is 3/7 l (C raised to degree 7). Run 5: 0.201 already takes P1's distance,
  at 60 / 90 / 120 degrees and Knee 0.5 / 1 / 2 (21 more rows within 1e-4 mm).
- P3 = E + s (P1 - E), P4 = E + s (P6 - E); P2 and P5 the same with min(2 s, (1 + s) / 2).
- s >= 0.05 so that the radius of curvature at t = 0.5 is k x C's radius of curvature at t = b.
Rows: all 60 of run 2 within 8e-5 mm but 60 / 0.1 / 2.0 (4e-4), the 18 of run 4 within their 4 decimals, the curved floor's three within 2e-5.
**Side 1 / Side 2**: the matched side has P1, P2 of C raised to degree 7, P2 moved square onto the tangent line and then off it by 7/6 |k| arm^2 (G2);
Side 1: P3, P4 = E + q (P2 - E), E + q / 2 (P2 - E), P5, P6 = E + q / 2 (P7 - E), E + q (P7 - E); Side 2 mirrored; q >= 0.1. Exact to 5e-5 mm with q read from
the rows (90 degrees: Side 1 b 0.1 / 0.3 / 0.5: 0.27472 / 0.1 / 0.58737, Side 2: 0.1 / 0.2999 / 0.58737). **The rule for q is not found**: the radius at
t = 0.5 is not k x C's (4.161 mm at b 0.5); also tried: at t = b and 1 - b, the smallest radius, least bending, least change of curvature, even speed.
Run 5 (2026-12-21, rows in the data file): **Knee Ratio has no effect** on Side 1 / 2 (0.5 .. 5, same CVs). Side 1 at b > 0.5 = Side 2 at 1 - b mirrored
(and the other way round). With E from the rule above (computed, not read back) the structure holds in 20 of 21 rows, the curvature is 0 at both
ends (planar sides), q >= 0.1. q at 90 degrees, Side 2 (E on the unmatched side) b 0.1 / 0.15 / 0.2 / 0.25 / 0.3 / 0.4 / 0.45 / 0.5: 0.1 / 0.1 / 0.12412 /
0.21434 / 0.2999 / 0.45871 / 0.52798 / 0.58737; Side 1 (E beyond the matched arm, the section doubles back): 0.27472 / ? / 0.1 / 0.1 / 0.1 / 0.3451 /
0.46994 / 0.58737; 60 degrees b 0.1 / 0.3: Side 1 0.22714 / 0.10061, Side 2 0.1 / 0.30993; 120 degrees: Side 2 0.1 / 0.29428, b 0.5: 0.52102.
The exception: 60 degrees, b 0.5: q = 0.68522 and P4, P5 at 0.54061 (not 1/2) of P3, P6 from the corner. 120 degrees Side 1 below b 0.5: Alias builds
nothing (status 11). Rule for q still not found.
2026-12-21, from the rows (scripts not kept; E = 2 P3 - P4 on Side 2, q = |P1 - E| / |P0 - E|, rebuilt within 3e-5 mm): also **not** the rule:
the least of the integral of |B'|^2, |B''|^2, |B'''|^2 or |B''''|^2 over q (minima 0.55 .. 1.05, flat in b); the edge of the range of q where the section
stays outside the ball (Alias' q lies inside that range, e.g. 90 degrees b 0.3: outside for 0.15 .. 0.65, q 0.2999). Nearest so far: on Side 2 the section
crosses C's normal through E at 0.573 .. 0.588 of the way from E to C(b) (90 degrees b 0.2 .. 0.5, 60 and 120 degrees b 0.3), but 0.553 at 120 degrees b 0.5
and 0.629 at 60 degrees b 0.5 (the exception row): close, not exact.

## Explicit degrees (rule found for the recorded ones)
- Circular 3: the cubic (4/3 tan(sweep / 4) r). 6: legs sweep / 6 r x the degree-5 arc's series, curvature 1 / r at the ends and the middle, middle on
  the circle.
- Tangent 6: the edges of the circular degree-6 polygon times 1, (1 + f) / 2, f, f, (1 + f) / 2, 1 and the whole scaled to the contacts. The same with the
  degree-5 arc IS the normal G1 Tangent section: `G1_TANGENT_TABLE`'s 280 sections within 5e-8 (2e-7 at 178 degrees). Tangent 3: arms 1, f, 1 (one row, f 0.5).
- Curvature 6: arms 1, (1 + f) / 2, f, f, (1 + f) / 2, 1; directions: those of the degree-5 section's three inner arms (0, half, whole sweep) raised as a
  hodograph: 30.36 degrees = atan(2 - sqrt 2). Symmetric Fillet's degree 7 (22.5, 45, 67.5) is the same once more.

## V Degree by section type (2026-12-26, API, fillet_degrees_2027.json)

| Section | V Degree Alias takes |
| --- | --- |
| G1 Tangent, G1 Circular | 3 to 6 (1, 2 and 7: Alias builds nothing) |
| Lead | always 3 |
| Bias, G3 Curvature | always 7 |
| G2 Curvature | 5 to 7 |
| Chamfer | 1 to 7 |
| Curvature-Arc | 5 only |

Surfcore follows this in new fillets. Not explained: Bias on the 75 degree corner is 0.045 mm off. Along: Alias halves spans where it needs them,
Surfcore takes fewer, evenly spread ones for the same tolerance (left so); Uniform Spans is not limited by Maximum Spans.
