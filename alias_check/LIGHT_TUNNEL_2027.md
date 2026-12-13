<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Diagnostic Shade > Light Tunnel in Alias 2027.1

Recorded 2026-12-13 in a perspective view (Look At; eye (496.2, -1125.6, 250.9) mm, view (1100, 75, 10) mm,
angle of view 44 deg across the view width: fitted to 12 surface corners within 0.73 px rms).

Test surfaces (mm), all with default settings (Number of Bands 10, Band Width 0.2, Band Fringe 0, Intensity 1,
Transparency 0, white, Show Tunnel on):
- a flat plane x 1000..1200, y -200..200, z 0;
- a plane tilted 45 deg about y, x 1000..1200, y 300..500, z -100..100;
- a vertical plane at y -350 facing -y, x 1010..1060, z 50..120.

Without bands the surfaces keep their plain diffuse grey (47 / 85 / 173 in the capture). The bands are pure white.

The rule fitted to about 4500 pixels: the eye ray is reflected at the surface and followed to the wall of a cylinder about the world X axis
through the origin, **radius 1000 mm**. White where the hit point lies within +-3.6 deg (Band Width 0.2 x 36 deg) of
one of 10 lights 36 deg apart round the axis, the first at +Z.
- It agrees on 98.5 % of the pixels (flat 95.7 %, tilted 99.8 %, vertical 100 %). The misses lie on band edges.
- Radius 980 / 1020 mm: 98.2 %. Half-width 3.3 / 3.9 deg: 96.8 / 97.0 %. Radius 100 mm: 74.8 % (no bands at all).
- Alias' preferences hold "radius 100, length 1000"; these values are in cm, Alias' internal unit.
- The reflected rays met the wall 840..2020 mm along X, so the tunnel is longer than 4 m. Its length is taken
  as 1000 cm = 10 m (the same unit; not measured).

Center Tunnel with the four test surfaces picked moved the manipulator to their bounding-box centre (1100, 75, 10)
mm. The bands then fit a tunnel through that point (98.6 %; the origin 93.8 %), with the radius unchanged.

Show Manip shows a translate / rotate manipulator at the tunnel's centre ("Use the manipulator to place and resize
the tunnel"). The tunnel itself was not drawn in these views (Show Tunnel on).

Not examined: the length (ends), Band Fringe, Intensity, Color and Transparency in Alias, the manipulator's resize,
and why the tunnel is not drawn. On 2026-11-26 no bands reached the surfaces; why
is unknown.
