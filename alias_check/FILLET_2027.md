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
