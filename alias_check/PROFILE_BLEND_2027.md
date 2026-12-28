# Profile Blend in Alias 2027.1 (recorded 2026-12-06 over the Alias MCP)

Inputs (mm, built over the API like `t_profile_blend` in `dev/smoke_test.py`):
- `pb_floor`: bilinear, (0,0,0) (0,200,0) (100,0,0) (100,200,0).
- `pb_step`: bilinear, (160,0,40) (180,200,40) (260,0,40) (280,200,40) (edge x 160..180 slanted).
- `pb_prof`: cubic Bezier (100,100,0) (125,100,5) (135,100,35) (170,100,40).

Run by the user in the UI (Surfaces > Multi-Surface Blend flyout > Profile Blend), default options, picks:
the floor edge, the step edge, the profile curve.

Result `ProfileBlend_srf` (history on): degree 5 along (6 CVs, 1 span) x 3 across (4 CVs, 1 span),
non-rational. CVs (x, y, z; y of the inner CVs off by up to 0.035, the fit's noise):

| along | floor edge | 2nd | 3rd | step edge |
|---|---|---|---|---|
| u0 | (100, 0, 0) | (122.8035059, -0.0109, 0) | (128.3772425, 0.0348, 40) | (160, 0, 40) |
| u1 | (100, 40, 0) | (123.8560097, 39.9947, 0) | (130.9174606, 40.0170, 40) | (164, 40, 40) |
| u2 | (100, 80, 0) | (124.9354758, 79.9995, 0) | (133.4204340, 80.0015, 40) | (168, 80, 40) |
| u3 | (100, 120, 0) | (126.0357124, 120.0038, 0) | (135.8947044, 119.9879, 40) | (172, 120, 40) |
| u4 | (100, 160, 0) | (127.1529290, 160.0076, 0) | (138.3455076, 159.9757, 40) | (176, 160, 40) |
| u5 | (100, 200, 0) | (128.2842691, 200.0110, 0) | (140.7767889, 199.9646, 40) | (180, 200, 40) |

Reading: at the profile (y = 100) the section's tangent CVs are at x = 125.495 and 134.645: the profile's
second / third CVs turned into the surfaces' tangent planes with their distance to the edge kept
(|(25, 0, 5)| = 25.495, |(-35, 0, -5)| = 35.355), not projected (125 / 135).

Surfcore v0.149.0 (projection): the same structure, surfaces up to 0.16 mm apart. With the CVs turned
(v0.150.0): Alias' surface lies on Surfcore's within 0.0001 mm (9 x 9 samples); smoke test
"Profile Blend as Alias".

Not compared: several profiles, curved edges / surfaces (span count along), Alias' options other than the
defaults (fitting method, segmentation, G0).

## Continuity G0 to G3, profiles of other degrees (Alias 2027.1, 2026-12-27)

`profile_blend_continuity_2027.json`: 16 blends between two curved surfaces (sloping 0.18 and 0.12 at their edges, case 0 flat), a profile of degree 2, 3, 4, 5 or two spans of degree 3.
Every result has one span along and one across. Rules, read from the CVs:

- **Degree across**: the profile's own, at least 3; at least 5 as soon as one side is G2, at least 7 as soon as one is G3 (Alias' help gives 4 and 6 for one side; the results have 5 and 7).
- **The profile is carried along** as Surfcore did already (chord frame): G0 / G0 with degree 5 agrees to 0.011 mm in every CV.
- **Tangent CVs are turned first, at the profile's own degree** (raised to 3 only), their length kept; the degree is raised afterwards.
- **The other CVs are led along**: the change is one cubic whose ends stay and whose end tangents change by what the two CVs were turned. On a degree 5 profile the third CV moves by the
  second's change plus half the fifth's; at degree 3 there is nothing between.
- **G2**: the third CV moves along the surface's normal only. **G3**: G2 at degree 5 first, then raised to 7, then G3 moves the fourth along the normal.

Surfcore (history key `"rule": "ALIAS2027"`; histories without it keep their shape): the 14 blends with one-span profiles within 0.0106 mm in the CVs up to degree 5, 0.017 mm at degree 7, 0.006 mm
between the surfaces; Alias' own fit along the edge wavers by as much. Before: up to 0.05 mm with G2 on both sides, 2.5 mm with G2 on one side, 0.6 mm in the CVs with G1 and a degree 5 profile.

**Profiles with several spans** (worked out 2026-12-28 from cases 12 and 13, one profile of 5 CVs in two spans, knots 0 0.4 1). Alias makes one span of the profile *before* anything is turned:
the least-squares fit over the profile's own parameter (continuous), the ends and the directions at the ends held, their lengths free. Then everything as for a one-span profile of that degree.

- How it was found: the two results were turned back into the one-span curve that the rules above need to give them (free CVs, 36 or 24 CVs to meet): it fits to 0.008 mm, so the order "one span
  first, then turn and lead" holds. That curve was then compared with fits that have no free numbers. Tangent CVs' lengths 30.3428 / 30.1518 mm (Alias 30.3426 / 30.152) at degree 4.
- Distance to Alias, largest CV: **0.0147 mm (degree 4, G1 / G1), 0.0138 mm (degree 5, G2 / G2)**; one-span profiles have 0.0106 there, which is Alias' own fit along the edge (at the middle row 0.003).
- Ruled out: ends held only (0.64 / 0.068 mm), arc length as the parameter (18.7 / 11.1), samples spread evenly in each span (0.22 / 0.17), few samples (13: 0.016 / 0.045; from 20 on no
  difference), degree 4 raised to 5 for G2 (3.3).
- **Proven on 19 further blends** (`profile_blend_spans_2027.json`, recorded after the rule was written down; two, two, three and three spans and a degree 5 profile of two spans; G0 / G0, G1 / G1,
  G2 / G2, G1 / G2): the 18 of degree 4 to 6 without a CV between the G2 ones came out within 0.0162 mm unchanged. They also decide the degree: the profile's number of CVs less one, at least 5 with G2.
- The nineteenth (7 CVs, degree 6, G2 / G2; middle CV 0.34 mm off at first) shows that **G2 leads the other CVs along as G1 does**: the change is the quintic whose ends and end tangents stay, so
  the middle CV takes 3/4 of what the third and the fifth CV move (exact in all 18 numbers). With it 0.0118 mm. Largest of all 19: **0.0162 mm**; Alias' own fit along the edge wavers by 0.0106.

Surfcore: history key `"one_span": true` (option `span_rule`); histories without it go through the profile and keep its spans. The report tells how far the blend is from the drawn profile.
Assumed, not recorded: G3 with several spans (fit at degree 7 or more, the change led along as the polynomial of degree 7), more than 10 CVs (degree at most 9), several profiles, Chain Select on the
profile (joined first, then one span).

Recordings wanted (the same two surfaces): profile a with G3 / G3 and e with G3 / G3; a cubic profile of 12 CVs (degree 11, 9 or less?); two profiles of 5 CVs; Chain Select on a profile of two
tangent cubic curves.
