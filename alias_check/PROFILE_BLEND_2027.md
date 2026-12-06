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
