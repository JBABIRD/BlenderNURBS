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

**Not built: profiles with several spans.** Alias makes one span of them: 5 CVs in two spans gave degree 4 (G1 / G1) and 5 (G2 / G2). A least-squares fit of the led-along profile with its end
directions held comes within 0.07 mm (degree 4) and 0.011 mm (degree 5, along the tangents) of Alias' CVs; not exact, and one profile does not decide the degree for others. The result leaves the
drawn profile by up to 1.2 mm in z there. Surfcore goes through the profile and keeps its spans.
Not compared: several profiles, curved edges, Explicit Control, Chain Select.
