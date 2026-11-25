# Diagnostic Shade > Horizontal/Vertical (zebra): recorded in Alias 2027.0.1 (2026-11-25)

Control Panel > Diagnostic Shade, shelf button "HorVer". Shader Settings: L None, MT **BW Horz**, Color **black**,
Color **white**, Transparency 0.000, **Thickness 1.000**, Lock Texture off, **Repeats 1.000**, **Ambient Light
0.500**, **Diffuse Light 0.500**, Link Light to Camera on (prefs `mo_diagnosticshade_zebraColor1/2`,
`zebraThickness`).

## The rule (found 2026-11-25)

Seen on `isophotes/isophotes.igs` in the orthographic Top view (same view as ISOPHOTES_2027.md). Alias maps a
striped picture as an OpenGL sphere map in eye space: r = the reflection of the eye ray (eye coordinates: x right,
y up, z towards the viewer), m = 2 sqrt(r.x^2 + r.y^2 + (r.z + 1)^2), s = r.x / m + 0.5, t = r.y / m + 0.5.

- BW Horz: Color 1 where frac(16 Repeats t + 0.25) < Thickness / 2, else Color 2. Measured stripe edges in t:
  Thickness 1: 0.0151, 0.0463, 0.0794, 0.1125 ... (= (k + 0.5) / 32); Thickness 0.5: 0.0468, 0.0627, 0.1139, 0.1299
  (black only from k/16 - 1/64 to k/16); Repeats 2: 0.0076, 0.0229, 0.0381 ... (half the spacing).
- BW Vert: the same in s. RB Horz / RB Vert: red, orange, yellow, green, blue, (indigo, violet) in bands 1/7
  wide in t (s), as Iso Angle's rainbow colours; no colour or Thickness fields.
- Light at the eye: the colour times (Ambient + Diffuse max(0, n . l)), l towards the eye: white 127 for n . l
  < 0.1, 146, 159, 169 for n . l 0.15, 0.25, 0.35 (predicted 146, 159, 172).
- In this orthographic view Alias' eye is not at infinity: the eye rays come from a point of Alias' camera
  about (0, 0, 50 m) (only its direction is well determined: about (0.93, 0, -0.38) towards the part at
  x 120 m). That is why the sphere's stripes curve and run together on its lower edge (where r = -z, the sphere
  map's singular point) and why the cylinders are black (r.y = 0: t = 0.5) except one white line at n . x 0.83.
  With that eye the rule gives the right colour on 96.7 % of 25 000 sphere pixels (the rest at stripe edges)
  and the cylinder's single line.

Surfcore 0.126.0 (zebra.py): the same rule as an emission material (Blender's camera space has z into the view,
so z is negated). Checked on Blender's pixels, same part, Top view: all 2152 sampled sphere pixels as the rule
(Blender's orthographic eye rays are parallel, so its Top view shows straight stripes where Alias' are curved),
white brightness within 3 grey levels. Perspective views: both use the camera position.

## First look (before the rule was found)

Seen on `isophotes/isophotes.igs` in the orthographic Top view (same view as ISOPHOTES_2027.md):

- The quarter cylinders (axis along y) are black except one thin white line at n . x = 0.83 (x = +83 mm).
- The sphere octant shows curved stripes that run together in one point on its lower edge at n . x = 0.84,
  n . y = 0, like parallel lines in perspective meeting at a vanishing point; the white stripes are shaded
  (grey 96 .. 190: ambient + diffuse light), the black ones are 0.
- No function of the reflection vector of the view (r = d - 2 (d . n) n, d = -z) alone separates black from
  white on the sphere (tested: r components, latitude and longitude about every axis on a 3-degree grid; best
  purity 0.66 where 1 is a perfect fit), nor of the normal. The cylinder and the sphere disagree at the same r
  (the sphere's lower edge has a white stripe at n . x = 0.45 where the cylinder is black). So the stripes
  probably also depend on the position (an environment at a finite distance, maybe from the camera's eye).

