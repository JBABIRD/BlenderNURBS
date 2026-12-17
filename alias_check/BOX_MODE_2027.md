# Diagnostic Shade > Box Mode in Alias 2027.1 (measured 2026-12-17)

Defaults: Color 117, Transparency 0, Shading Mode Color, Edge Display off, Use Bands off, Min Angle 0, Max Angle 35, Line Thickness 1, Subdivision only on.

1. BOX MODE, FACES (cube 100 mm with one top corner moved by 30 % in x and y, then a cage ball of 1152 flat faces in two views). Every cage face has ONE even colour, lit by its angle (facets; a face that is not flat too).
   The smooth subdivision surface is not drawn while the shade is on, only the cage. Cube, eye (240,-280,240) looking at (5,-5,0) mm: top 139 142 143, front 42 44 46, right 93 92 85 (the same at five places per face).
   The light is fixed to the CAMERA: two directional lights, no ambient, nothing specular. With n = the face normal in camera axes (x right, y up, z towards the eye):
      L(n) = max(0, n . (-0.603, 0.620, 0.502)) x (0.910, 0.952, 1.001)  +  max(0, n . (0.823, 0.212, 0.526)) x (1.001, 0.986, 0.909)        (factors for R, G, B)
      pixel = min(255, base x L(n)), base = the Color, 117 117 117 by default.        Fitted on 589 faces, two views: rms 0.3, largest 0.6 of 255.
   Shading Mode (menu "SM"): the list shows Color, ..., Sky Texture, User Defined Texture, Face Normal, View Normal, Face Angle Analysis, Edge Angle Analysis (entries above Sky Texture not read, the two textures not measured). Base colour:
      Face Normal = 255 x (|nx|, |ny|, |nz|) of the WORLD normal; View Normal = 255 x the same of the normal in camera axes; both times L(n) (186 faces each, rms 0.3, largest 0.7).
      Face Angle Analysis and Edge Angle Analysis: base = the angle colour of point 2 (cube: all faces dark violet x L(n); ball, 7.5 degrees, with Min Angle 10: all green). How a face with different edges is coloured was not measured;
      in Edge Angle Analysis Edge Display and Line Thickness are greyed out.
2. EDGE DISPLAY, MIN / MAX ANGLE, USE BANDS (two folded strips, 11 and 28 edges, both directions). With Edge Display on (Use Bands, the angles and Line Thickness are greyed out while it is off) the faces keep their colours and every cage EDGE
   gets a band along both sides, coloured by the angle a between the normals of its two faces (0 = flat). Line Thickness 8 is about 8 px on each side. Boundary edges are black.
   The sign counts: a VALLEY (faces fold towards the normal side) runs green - yellow - red, a RIDGE (as on a cube) green - blue - indigo - violet. t = a / Max Angle:
   | t | valley | ridge |
   |---|---|---|
   | 0 | 0 255 0 | 0 255 0 |
   | 1/3 | 255 255 0 | 0 0 255 |
   | 2/3 | (on the line to red) | 75 0 130 |
   | 1 and more | 255 0 0 | 148 0 211 |
   linear in between (valley from 1/3 straight to 1). Checked at 3, 5, 7, 9, 12, 15, 18, 21, 24, 27, 30, 33 degrees, within about 4 of 255.
   Use Bands: steps instead: t < 0.2 green; 0.2 - 0.6 yellow 255 255 0 / blue 0 0 255; 0.6 - 1 orange 255 128 0 / indigo 75 0 130; from 1 red / violet. Max Angle 35 -> 90 only moves the steps (7, 21, 35 -> 18, 54, 90 degrees); the faces
   do not change. Exactly on a step the result is not certain (7 of 35: valley still green, ridge already blue).
   Min Angle: edges below it are green; the colours above it stay as they are (the scale still starts at 0).
   The edge colour is lit too: pixel = edge colour x L(n) of the face it lies on x 255/255 (so L(n) as above, cut at 255), and it fades evenly towards green from the edge to about the middle of the face (seen as 0.037 per px on faces 52 px wide;
   the exact fade was not fitted). The band's ends are cut to a point at the corners.
