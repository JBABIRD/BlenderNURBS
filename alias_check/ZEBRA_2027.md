# Diagnostic Shade > Horizontal/Vertical (zebra): first look in Alias 2027.0.1 (2026-11-25), not matched yet

Control Panel > Diagnostic Shade, shelf button "HorVer". Shader Settings: L None, MT **BW Horz**, Color **black**,
Color **white**, Transparency 0.000, **Thickness 1.000**, Lock Texture off, **Repeats 1.000**, **Ambient Light
0.500**, **Diffuse Light 0.500**, Link Light to Camera on (prefs `mo_diagnosticshade_zebraColor1/2`,
`zebraThickness`).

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

Open: test parts that separate position from direction (a large flat plate at several tilts, spheres of two
sizes at two places), then a model. Surfcore's Zebra stripes are not Alias' yet (sin of the world reflection z).
