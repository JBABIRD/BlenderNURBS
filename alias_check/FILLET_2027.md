# Surface Fillet: recorded in Alias 2027.0.1 (2026-11-09)

Units mm. Input curves: degree-3 CV curves, 1 span, typed in (ABS).

- Floor = Skin c1 -> c2: c1 (0,0,0) (0,100,30) (0,200,30) (0,300,0); c2 the same at x = 300.
- Wall = Skin c4 -> c3: c4 (200,0,100) (200,100,100) (200,200,100) (200,300,100); c3 the same at z = -50.
- Both skins: degree 3 x 1, spans 1 x 1 (Alias and Surfcore agree).

Surface Fillet: wall picked as set 1, floor as set 2 (Alias adds picks; Next did not start a new set),
then Build. Alias chose the corner x < 200, above the floor.

Alias option defaults seen in the dialog: Construction Type Radius, **Section Type G1 Tangent**,
Specify Center radius, **Center Radius 5.0**, Form Factor 0.5, Flow Control Auto/Auto/Auto,
Surface Type Multiple surfaces. With G1 Circular the default **Radius is 10.0** (stored as 1.0 cm).
Both inputs are **trimmed** at the contact lines by default.

section | Alias degree / spans (U, V) | Alias CV box
--- | --- | ---
G1 Tangent, center radius 5 (default) | 5 x 5 / 2 x 1 | (192.5641, -0.0465, 0) .. (200, 300.0464, 34.6302)
G1 Circular, radius 10 | 5 x 5 / 2 x 1 | (190, 0, 0) .. (200, 300, 37.1708)

Surfcore 0.18.3, circular radius 10, same corner: degree 5 x 5, spans 1 across x 1 along,
CV box (190, 0, 0.8381) .. (200.0006, 300, 37.1558). Before 0.18.3: degree 5 x 3, 21 spans along.

Open differences:
- Section Type G1 Tangent (Alias default): implemented in 0.19.0, see below.
- Spans along: Alias 2, Surfcore 1 at tolerance 0.01 (forcing 2 spans gives box top 37.1886,
  not 37.1708, so this one case does not settle Alias' rule).
  2026-11-11: not Alias' tangent tolerance either: Surfcore's 1-span fillets on this part are tangent to
  wall and floor within 0.011 degree (G1 Circular and G1 Tangent), far inside Alias' 0.1 degree.
- Ends: fixed in 0.18.9. Like Alias, the fillet runs out to the surface edges: CV box
  (190, 0, -0.003) .. (200.0004, 300, 37.1484) against Alias' (190, 0, 0) .. (200, 300, 37.1708).
  Before, it ended where the ball centre line ends (z min 0.84). The trimmed wall then converts
  (Trim Convert) to 3 x 1, 1 x 1 with z min 10.4285 (Alias 10.432).
- Radius default: 10 mm as Alias since 0.18.7 (real lengths).

## G1 Tangent section (2026-11-10)

Planar 90 degree corner: floor z = 0 (Skin of lines x = 500 and x = 800, y 0..300), wall x = 700
(Skin of lines z = 100 and z = -50). Alias defaults G1 Tangent, Center Radius 5, Form Factor 0.5.
Result 5 x 5, spans 1 x 1. Contact distance d from the corner (CV box) per form factor:

form factor | Alias d | Surfcore 0.19.0
--- | --- | ---
0.25 | 10.2699 | 10.2699
0.5 | 7.4359 | 7.4359
0.75 | 5.9259 | 5.9259

Section CVs read in Alias' Left view (orthographic, fillet framed with Alt+L, CV/Hull on), in units
of d, corner at 0, legs along the two tangent lines (symmetric, P3..P5 mirror P2..P0):

form factor | P1 (on the leg) | P2
--- | --- | ---
0.25 | 0.5089 | (0.2143, 0.1229)
0.5 | 0.5821 | (0.2813, 0.1265)
0.75 | 0.6357 | (0.3304, 0.1283)

These sections have the radius of curvature 5 (= Center Radius) in the middle (checked from the
CVs). Surfcore interpolates this table quadratically in the form factor (P2's second coordinate
tuned by at most 2 pixels so d matches Alias exactly), draws it in the oblique frame of the two
tangent lines (other corner angles), takes d from the middle-curvature condition and rolls a
ball that touches at that distance. Alias' exact rule behind the table is not known.

Curved test part (Alias default G1 Tangent fillet between wall and floor above): Alias
(192.5641, -0.0465, 0) .. (200, 300.0464, 34.6302), 5 x 5, spans 2 x 1; Surfcore 0.19.0
(192.5641, 0, -0.0026) .. (200.0005, 300, 34.6125), spans 1 x 1.

Side: Alias puts the fillet into the corner between the larger parts of both surfaces (both
tests); Surfcore does the same since 0.19.0 (Flip side A/B invert it).

UI test in Blender (0.19.4, 2026-11-10): palette Surface Fillet, click the wall, Ctrl+click the
floor -> G1 Tangent fillet with Alias' box (692.5641 .. 700, z 0 .. 7.4359), both inputs trimmed
(larger parts kept); options window Form Factor 0.25 -> (689.7301, z 10.2699) as Alias.

## G1 Tangent on other corner angles (2026-12-06, Alias 2027.1 over the Alias MCP)

`AlToolSurfaceFillet` with Section Tangent, Specify Center Radius, flow Auto/Auto/Auto, Multiple
surfaces, trim Off, history off; planar corners: floor z = 0 (x 500..800), wall through x = 700
leaning so that the angle between the floor (toward -x) and the wall (upward) is theta.
The API's defaults are not the UI's (Form Factor 1.0, flow Simple, Single surface), so every
parameter was set. The API's `radius` with Center Radius gives a section whose middle radius of
curvature is form x radius (at every angle); the UI's Center Radius is the middle radius itself
(radius 10 at form 0.5 = the UI's Center Radius 5: d = 7.4359 at 90 degrees, as recorded above).
The normalized section shapes are the UI's (90 degrees: P1 0.5089 / 0.5818 / 0.6359 for form
0.25 / 0.5 / 0.75, as read in the UI).

Findings:
- The section shape depends on the corner angle (Surfcore up to v0.151.0 drew the 90 degree shape
  for every angle). Form 0.5: P1 = 0.715 d at 45, 0.660 at 60, 0.582 at 90, 0.534 at 120,
  0.508 at 150 degrees.
- At form 1.0 the section is a quintic approximation of the circle of the radius (end and middle
  curvature 1/R, d = R tan(turn / 2) within 1e-4). Not a conic; no closed rule found.
- The form factor is clamped at 0.1 from below (0.05 and 0 give 0.1's section); above 1 it goes on
  (1.25 .. 2.0 measured). Corners of 5 degrees fail (status 1, code 11).
- Measured 805 sections (theta 10..175 step 5 and 178; form 0.1..1.0 step 0.05 and 1.25..2.0);
  Surfcore v0.152.0 keeps a 10 degree x 0.1 grid (`G1_TANGENT_TABLE` in surfcore/src/build.rs)
  and interpolates cubically: within 9e-5 d of every measured section.

Contact distance d (mm) for the UI's Center Radius 5, Form Factor 0.5:
theta 45: 17.8231, 60: 12.8452, 90: 7.4359, 120: 4.2873, 150: 1.9858 (Rust test
`g1_tangent_fillet_oblique_corners_match_alias_2027`).

Curved test part (wall/floor above) through the API: G1 Circular radius 10 and G1 Tangent
(radius 10 = Center Radius 5) both give 1 span along (box top 37.1064 / 34.5846), also with trim
Automatic or history on; the UI built 2 spans (37.1708 / 34.6302). So the span count on curved
inputs is set by something the API does not share with the UI (a construction tolerance?); still open.

## Curved test part in Alias 2027.1 (2026-12-06, UI and API)

The default Surface Fillet run in the UI (wall picked, then floor, Build; G1 Tangent, Center Radius 5)
now gives **1 span along** (box (192.5641, -0.0465, 0) .. (200, 300.0465, 34.5846)), the same as the
API; the 2 spans recorded above came from Alias 2027.0.1. So Surfcore's 1 span is Alias 2027.1's.
G1 Circular radius 10 (API): 1 x 1, box top 37.1064.

Surface against surface (Alias' fillet sampled 21 x 21, closest distance to Surfcore v0.152.0's):
G1 Tangent max 0.5715 mm (mean 0.0355), 0.0026 mm away from the ends (10 %);
G1 Circular max 0.5960 mm (mean 0.0374), 0.0059 mm away from the ends.
All of the difference is at the two ends: Alias' end sections lie in the plane of the input edges
(y = 0 / 300; the inner end CVs within 0.05 mm of it), Surfcore cuts its fillet across the rolling
direction where the contacts leave the inputs (inner end CVs at y 299.43 / 0.57). Next step: end the
fillet in the plane of the two input edges (flow Auto) and refit.

Alias' CVs (mm), rows along the fillet from y = 300 to 0, each row across from the wall to the floor
(degree 5 x 5, Bezier):

G1_TANGENT:
```
[[[200.0, 300.0, 7.7588], [200.0, 300.0, 4.5149], [199.0601, 300.0264, 2.1742], [197.9094, 300.0465, 0.9673], [195.6737, 300.0, -0.0], [192.5641, 300.0, 0.0]], [[200.0, 241.6317, 25.0213], [200.0, 241.6157, 21.8859], [199.06, 241.6352, 19.6252], [197.9102, 241.66, 18.4569], [195.6742, 241.6465, 17.506], [192.5641, 241.6587, 17.5024]], [[200.0, 180.8878, 34.5846], [200.0, 180.8856, 31.5151], [199.0599, 180.9024, 29.3097], [197.9104, 180.9227, 28.1734], [195.6743, 180.9345, 27.2433], [192.5641, 180.955, 27.2447]], [[200.0, 119.1122, 34.5846], [200.0, 119.1144, 31.5151], [199.0599, 119.0976, 29.3097], [197.9104, 119.0773, 28.1734], [195.6743, 119.0655, 27.2433], [192.5641, 119.045, 27.2447]], [[200.0, 58.3683, 25.0213], [200.0, 58.3843, 21.8859], [199.06, 58.3648, 19.6252], [197.9102, 58.34, 18.4569], [195.6742, 58.3535, 17.506], [192.5641, 58.3413, 17.5024]], [[200.0, 0.0, 7.7588], [200.0, 0.0, 4.5149], [199.0601, -0.0264, 2.1742], [197.9094, -0.0465, 0.9673], [195.6737, 0.0, 0.0], [192.5641, 0.0, 0.0]]]
```

G1_CIRCULAR:
```
[[[200.0, 300.0, 10.4321], [200.0, 300.0, 7.0698], [198.7007, 299.9762, 3.8526], [196.3147, 299.9745, 1.3636], [193.2241, 300.0, 0.0], [190.0, 300.0, 0.0]], [[200.0, 241.6211, 27.6126], [200.0, 241.6042, 24.3628], [198.7005, 241.5933, 21.2426], [196.3159, 241.6078, 18.8269], [193.2247, 241.6427, 17.5072], [190.0, 241.6549, 17.5035]], [[200.0, 180.868, 37.1064], [200.0, 180.8664, 33.9238], [198.7003, 180.8788, 30.8741], [196.3163, 180.9062, 28.52], [193.2249, 180.9415, 27.2425], [190.0, 180.9634, 27.2439]], [[200.0, 119.132, 37.1064], [200.0, 119.1336, 33.9238], [198.7003, 119.1211, 30.8741], [196.3163, 119.0938, 28.52], [193.2249, 119.0585, 27.2425], [190.0, 119.0366, 27.2439]], [[200.0, 58.3789, 27.6126], [200.0, 58.3958, 24.3628], [198.7005, 58.4067, 21.2426], [196.3159, 58.3922, 18.8269], [193.2247, 58.3573, 17.5072], [190.0, 58.3451, 17.5035]], [[200.0, 0.0, 10.4321], [200.0, -0.0, 7.0698], [198.7007, 0.0238, 3.8526], [196.3147, 0.0255, 1.3636], [193.2241, -0.0, -0.0], [190.0, 0.0, 0.0]]]
```

Surfcore v0.154.0: the fillet's ends lie in the plane through both contacts that holds the two input
edges' directions there (where the edges are not nearly in one plane: as before, straight in the
fillet's parameters). On the curved part Alias' fillet is now within 0.0240 mm (G1 Tangent; mean 0.0022)
and 0.0059 mm (G1 Circular) of Surfcore's everywhere (before: 0.57 / 0.60 mm at the ends); the end CVs
lie within 0.001 mm of the planes y = 0 / 300. Rust test `fillet_on_curved_inputs_matches_alias_2027_1`,
smoke test "Surface Fillet on the curved floor as Alias 2027.1". The CV boxes still differ (top 34.6126
against 34.5846): the CVs along are spread differently, the surfaces agree.

Surfcore v0.156.0: Form Factor 0.1 .. 2.0 in Surface Fillet, the variable fillet and Bridge Fillet (before 0.05 .. 1.0;
Symmetric Fillet already 0.1 .. 2.0). Smoke-checked against the measured G1 Tangent node theta 90, form 1.5
(p 0.7376777); G2 Curvature above 1 follows the same arm rule, not measured in Alias.

## Form factors above 1, Lead and Bias (Alias 2027.1 API, 2026-12-06)

Planar corners as above (floor z = 0, wall through x = 700 at theta), API radius 10 mm, flow Auto,
Multiple, trim Off. Section CVs read in the oblique frame of the tangent lines.

G2 / G3 Curvature, forms 0.5 / 1.0 / 1.5 / 2.0 at 90 and 120 degrees: Surfcore's `curvature_shape`
gives Alias' CVs within 5e-7 (normalized) for every case; Alias' middle radius of curvature is
API radius x form (5 / 10 / 15 / 20 mm), i.e. the UI's Center Radius. Contact distances d (mm):
G2 90: 12.70277 / 17.20915 / 20.58181 / 23.63857; G2 120: 6.61846 / 9.20983 / 11.13631 / 12.86087;
G3 90: 15.94319 / 22.01687 / 27.02616 / 31.76056; G3 120: 8.24631 / 11.62508 / 14.3817 / 16.9639.
Rust test `curvature_sections_above_form_one_as_alias`.

Lead (API defaults: knee_ratio 0.5, lead_in_factor 1.0; the UI's mo_fillet_srf_knee_ratio 1.0): degree 3
across, contacts those of the ball of the radius (d = 10 at 90, 5.7735 at 120 degrees), inner CVs on the
tangent lines, symmetric. Inner CV distance from the corner (mm) for Knee Ratio 0.5 / 1 / 2 / 5:
90: 2.1592 / 4.4575 / 6.4237 / 8.2363; 120: 0.8452 / 2.1986 / 3.4044 / 4.5699.
Rule (exact to 1e-4 mm): the middle radius of curvature is Knee Ratio x radius (5 / 10 / 20 / 50 mm).
Form Factor, Lead-in Factor, Specify (Center Radius / Tangent Offset) and v_degree change nothing on
these planar corners. Surfcore v0.157.0: `lead_shape` (Rust test `lead_sections_as_alias`, smoke test).
Not checked: the UI's Lead options (labels, whether its radius is the ball radius), curved inputs
(where the Lead-in Factor may act).

Bias (API, 90 degrees): degree 7 across; Bias Factor 0 (the UI default) fails (status 1, code 11), as
BiasSide1 at -0.5. Bias 0.5: symmetric, CVs on the tangent lines at 10 / 9.1772 / 6.6342 / 4.0912 mm
from the corner (Knee Ratio 2: 10 / 9.1772 / 7.5803 / 5.9834). BiasSide1 0.5: asymmetric, wall side
10 / 7.6331 / 5.4155 / 3.1809 / 1.5905, floor side 2.9368 / 5.8737 / 10. Bias -0.5 and 0.9 put CVs off
the tangent lines (e.g. 0.9: (7.3047, 0.9608)). No rule found yet; not built.

## Curvature Side 1 / Side 2 and curved inputs (Alias 2027.1 API, 2026-12-06)

Planar corners: Curvature, CurvatureSide1 and CurvatureSide2 give identical sections (nothing to match).

Curved floor z = 0.0025 (700 - x)^2 (degree 2, x 670..710; curvature radius 200 mm at the wall) and the flat
wall x = 700, G2, form 0.5. Section CVs (x, z) in mm:
- Tangent Offset (ball radius 10), Both = floor matched:
  (689.4744, 0.277) (694.4188, 0.0168) (698.1319, -0.0259) (700, 1.5986) (700, 5.312) (700, 10.2631)
- Tangent Offset, floor unmatched (CurvatureSide1 with the wall picked first, CurvatureSide2 with the floor
  first: Side 1 / Side 2 = the first / second picked set):
  (689.4744, 0.277) (694.4552, 0.0148) (698.1908, -0.1818) (700, 1.5347) (700, 5.2755) (700, 10.2631)
- Center Radius 5, Both: (686.6092, 0.4483) (692.8851, 0.0281) (697.5967, -0.0412) (700, 1.9705) (700, 6.6825)
  (700, 12.9725); its smallest radius of curvature is 5.0000 (at t 0.507; at t 0.5: 5.0053).
- Center Radius 5, floor unmatched: (686.2526, 0.4725) (692.7345, 0.0269) (697.6079, -0.3081) (700, 1.9252)
  (700, 6.8101) (700, 13.3074); radius 5.0000 at t 0.5, but its arms run 1 : 0.7518 : 0.5037 (the form's
  rule: 1 : 0.75 : 0.5, kept exactly with a ball radius). Not explained.
Rule (Tangent Offset, within 0.0001 mm): the Symmetric Fillet rule of 2026-12-05 - the matched side's third CV
leaves the tangent line by 5/4 |k| a^2, its second arm keeps its length, a solved so that the arm across the
corner stays form x a; an unmatched side keeps the planar CVs on its tangent line.
Steeper floor (curvature radius 20 mm at the wall, about the fillet's size): Alias builds it; Surfcore v0.157.0
built a section 0.2 mm off the floor's tangent (approximate offset surfaces put the ball centres off).

Surfcore v0.158.0: G2 sections in the core use the rule (`curvature_section_g2`), Surface Fillet has the
Curvature option (Both / Side 1 / Side 2), every ball centre is refined onto both surfaces (`ball_at`), and
Center Radius solves the ball radius so that the actual section's smallest radius of curvature is the Center
Radius (`ball_radius_for_center`). Against Alias: Tangent Offset 0.0001 mm (both cases), Center Radius
Both 0.025 mm, floor unmatched 0.06 mm (the 0.5037 arms). Rust test
`curvature_sides_on_a_curved_floor_as_alias`, smoke test. G3 with sides: the old lift, not measured.

## Curved floor, Radius construction (Alias 2027.1 over the MCP, 2026-12-11)

Floor / wall of alias_check/FILLET_THEO_2027.md (floor degree 2, z = 120 t (1 - t); wall x 5700). Form 0.5, flows
Auto, sections at y 0 (x, z), all 5 x 5, 1 x 1. Over the API the Center Radius is `radius` x Form
Factor (radius 10 mm, Form 0.5: Center Radius 5; checked with radius 20: Center Radius 10, the same section as Surfcore's
Center Radius 10; corrected 2026-12-11, first read as "keeps the default 5 mm").

case | section
--- | ---
G1 Tangent, Center Radius 5 | (5691.742,27.6768) (5695.0831,27.3049) (5697.5896,28.1246) (5698.908,29.3044) (5700,31.7048) (5700,35.0666)
G1 Circular, radius 10 | (5688.9665,27.9755) (5692.3968,27.619) (5695.818,28.7584) (5698.5132,31.188) (5700,34.4731) (5700,37.9219)
G1 Tangent, Tangent Offset 10 | (5688.9665,27.9755) (5693.4409,27.5105) (5696.7877,28.6251) (5698.5455,30.2097) (5700,33.4234) (5700,37.9219)
G2 Curvature, Center Radius 5 | (5685.5385,28.316) (5692.3871,27.667) (5697.5144,27.0247) (5700,29.4251) (5700,34.5925) (5700,41.4718)

Surfcore v0.278.0: the three G1 cases equal Alias' (all CVs within 1e-4 mm); smoke test "Fillet curved radius
Alias" since v0.282.0, with G2 Curvature at Tangent Offset 10 (equal to Alias, below). G2 Curvature, Center Radius 5: 0.04 mm off (ball
13.249 against Alias' 13.215). Both sections have their smallest radius 5.0000 and the floor's curvature at the
contact (0.00263), and both lift the floor's second CV by 5/4 |k| arm^2; but Alias' arms (contact arm, second arm,
arm across the corner) are 1 : 0.7512 : 0.5023 (still evenly stepped, 0.2488) where Surfcore keeps the planar
1 : 0.75 : 0.5 (exact on planar corners and on the earlier curved cases). Open: what sets Alias' step here.

G2 Curvature on the curved floor, more cases (Alias 2027.1, 2026-12-11), sections at y 0 (x, z):

case | section
--- | ---
Center Radius 5, Form 0.5 | (5685.53847,28.31602) (5692.38712,27.66698) (5697.51443,27.02472) (5700,29.42512) (5700,34.5925) (5700,41.47185)
Center Radius 10, Form 1.0 | (5680.89129,28.72764) (5687.89108,28.15102) (5694.88877,27.41125) (5700,32.26677) (5700,39.30346) (5700,46.32696)
Center Radius 3, Form 0.3 | (5688.62834,28.01047) (5694.73266,27.38167) (5698.68714,26.85011) (5700,28.14425) (5700,32.1343) (5700,38.27091)
Tangent Offset 10, Form 0.5 | (5688.96646,27.97549) (5694.18664,27.43305) (5698.09141,26.93647) (5700,28.73742) (5700,32.67364) (5700,37.92193)

(API radius 10 mm, so Center Radius = 10 x Form.) Also Center Radius 10, Form 0.5 (API radius 20): (5671.83783,29.36415)
(5685.27429,28.58168) (5695.33501,27.39401) (5700,32.34422) (5700,42.47481) (5700,55.93402).

With Tangent Offset (the ball radius given) the arms are exactly 1 : 0.75 : 0.5 and Surfcore's section equals Alias'
(1e-5 mm: the floor's second CV lifted by 5/4 k a^2). With Center Radius Alias' smallest radius is exactly the Center
Radius (5.0000 / 10.0000 / 3.0000), but its arms are evenly stepped at a slightly larger Form Factor: 0.50229 (set 0.5),
1.00376 (1.0), 0.30041 (0.3), so the ball differs from Surfcore's (which keeps the Form Factor and solves the ball):
contacts 0.04 (CR 5), 0.04 (CR 10, Form 1), 0.007 (CR 3, Form 0.3), 0.18 mm (CR 10, Form 0.5) off. Not found: the
planar relation centre radius -> ball at some corner angle (the angles that would give Alias' balls, 79.4 .. 81.7
degrees, are not a fixed angle of the inputs). Solved below (2026-12-23).

## Center Radius with G2 Curvature: the rule (2026-12-23)

Data: `fillet_center_radius_2027.json`: a plane and a cylinder R 50 running along each other (the section is the same everywhere, so no fit noise), corner 90 and 60
degrees, Center Radius 0.5 .. 12, Form Factor 0.25 .. 1.0, both sides matched or one; and a pipe R 20 on a pipe R 50. T = the UI's Center Radius:
1. R = T / Form Factor (the API's `radius`). The ball of radius R rolls between the inputs; its G2 section (with the inputs' curvature there) has some radius
   of curvature r at its middle, t = 0.5.
2. The fillet's ball is R x T / r. (One step only: on flat inputs that is the answer already.)
3. At the contacts of that ball the Form Factor is changed until the section's smallest radius of curvature is T. That is the 0.5023 / 0.5037 seen before.
All CVs of 29 sections within 0.00002 mm. (Form Factor 0.25 at 90 degrees was outside the script's own search of the arms.)
G1 Tangent and G3 Curvature follow the same rule. In Radius mode the form is kept.

G3 Curvature on curved inputs (both sides or one side matched; Radius and Center Radius): the arms on each side are a, then evenly stepped down to form x a
across the corner (form 0.5: 1, 5/6, 2/3, 1/2), and keep these lengths; the second CV leaves the tangent line by 7/6 |k| a^2 (degree 7), the third
stands where the section also has the surface's change of curvature along it. a is solved so that the arm across the corner is form x a.

Limit in Surfcore: where the Form Factor would differ by more than 0.2 x form along one fillet (a pipe R 20 inside a pipe R 50 from 4.5 mm on: 0.5 .. 0.66,
within a few degrees), the former way is used, which holds the radius at the given form; the rule left a kink of 9 degrees at the ring's seam there. Alias is
recorded up to a spread of 0.18 (4 mm).

Surfcore with this (core `center_ball`, `center_form`, `curvature_section_g3`): the 62 sections of the file: G2 within 0.000012, G3 within 0.000022, G1
within 0.00015 mm (its table). Before: G2 up to 0.47, G3 up to 3.5, G1 up to 0.0057 mm. Every station has its own ball and form, so the radius also
holds between stations (pipe R 20 on a pipe R 50, 4 mm, outer side: 3.57 .. 4.05 before, 3.998 .. 4.004 now; the surface within 0.028 / 0.078 mm of Alias',
1.21 before; the other pipe cases within 0.002 .. 0.05 mm, Alias' own radius there is up to 0.002 mm off).
