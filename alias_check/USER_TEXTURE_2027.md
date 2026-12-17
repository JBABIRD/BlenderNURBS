<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Diagnostic Shade > User Defined Texture, Alias 2027.1 (2026-12-17)

USER DEFINED TEXTURE. It is the SAME SPHERE MAP as Horizontal/Vertical's (alias_check/ZEBRA_2027.md), not flat over the disc: r = the eye ray reflected at the surface, m = 2 sqrt(rx^2 + ry^2 + (rz + 1)^2), s = rx / m + 0.5,
t = ry / m + 0.5 (eye space, y up), and the orthographic view too has its eye at a FINITE distance (that of the camera). Measured with a picture of my own (R = s, G = t, B = 255) on a sphere R 50 seen orthographic from the top:
fitted eye distance 6.60 R, s and t then right to rms 0.0022 over about 1600 pixels (flat rule: rms 0.0124, at most 0.02 off); with parallel eye rays the rule IS the flat one (s = x / 2R + 0.5). So the
difference is only the finite eye: straight lines of the picture bow a little (on a line texture seen clearly).
Centre of the picture at the sphere's centre, UPRIGHT (picture's top at the top), NOT mirrored (its left edge on the left). The same in Perspective.
Brightness = Ambient 0.5 + Diffuse 0.5 x (n . l), l towards the (finite) eye: rms 0.006.
Options: L None; MT (Map Type): Showroom (default), Photo-Horizon, Diffuse, Shade-Sky, Double-horizon, User-defined; Transparency 0; with User-defined "Change texture to" (file); Lock Texture off, Repeats 1.000, Ambient Light 0.500,
Diffuse Light 0.500, Link Light to Camera on. What the pictures look like (height t): Showroom grey to bluish grey above, a white line at t 0.54, brown black below; Photo-Horizon grey to white down to a sharp edge at t 0.54, below black
getting grey, then black; Diffuse black at the bottom, widening to a light warm grey around 0.5 .. 0.6, dark at the top; Shade-Sky blue sky with clouds, pale yellow at 0.5, grey stone below; Double-horizon dark blue above, orange at 0.54,
black band 0.35 .. 0.54, dark grey below. (Alias' pictures are its own files: not copied.)
