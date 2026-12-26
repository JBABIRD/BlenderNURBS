# Revolve: recorded in Alias 2027.1 (2026-12-26)

Units mm. Profile r1 (200,0,10) (230,0,20) (260,0,40) (240,0,70), degree 3, one span; axis X; Construction Options set to Rational. The recorded CVs are in
`t_revolve_2027` (dev/smoke_test.py, check "Revolve options, Alias 2027.1"; within 3e-5 mm).

- One piece per 90 degrees or less: the exact rational quadratic arc RAISED to Degree (default 5; weights of 90 degrees 1 .882843 .824264 .824264 .882843 1),
  full inner knots, in radians in Alias (0 .. 1 in Surfcore). Surfcore always built degree 2 and hid Degree and Pitch.
- Sweep 100: two pieces of 50 degrees; first row (200,0,10) (200,-1.75629,10, w .962523) (200,-3.49842,9.62151, .943785) (200,-5.12176,8.86453, .943785)
  (200,-6.53152,7.77327, .962523) (200,-7.66044,6.42788) (200,-8.78937,5.08248, .962523) (200,-9.61925,3.50464, .943785) (200,-10.08283,1.77451, .943785)
  (200,-10.15305,-.00687, .962523) (200,-9.84808,-1.73648); last CV (240,-68.93654,-12.15537). Degree 3: the arc raised to 3. Degree 1: one chord, 3 x 1.
- Pitch 20 with 100 degrees: a positive pitch runs AGAINST the axis, 20 x 100 / 360 in all: x 200, 199.44095, 198.88642, 198.33581, 197.78127, 197.22222, 196.66317,
  196.10864, 195.55803, 195.0035, 194.44444. Each piece's CVs are such that the turned share of the angle is met at the Greville parameters (shares .2012580
  .4008888 .5991084 .7987427 for 50 degrees). Before, Surfcore went along the axis.
- Segments 2: two surfaces of 50 degrees whose V ranges run on. Per Segment 40 of 100: 40, 40, 20, as Surfcore.
- Not compared: Chain Select, a picked axis, sweeps above 360, Periodic, pitch without Rational (only the direction is taken from the above), Surface Type other than
  Freeform, Global axis away from the pivot.

New histories hold `"rule": "ALIAS2027"`; without it Rational is degree 2 and the pitch runs along the axis.
