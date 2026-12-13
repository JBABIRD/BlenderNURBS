<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Evaluate > Min/Max Curvature in Alias 2027.1 (2026-12-13)

Option box: **Mode** Active / All, default All (pref `mo_crvminmax` 0). With All, Alias searched every surface in
the scene: the dome stayed in the results while only the saddle was picked.

The Min/Max Curvature window has four tabs: Mean, Gaussian, Princ. Min, Princ. Max. For the tab's quantity it
shows two columns, Minimum Curvature and Maximum Curvature, each with:
- the surface's name and its U, V;
- the curvature (6 decimals) and radius = 1 / curvature ("infinity" at 0) of Mean, Gaussian, Principal Min and
  Principal Max there.

The view gets MIN and MAX markers at the two points.

Test surfaces (mm, made over the API):
- **dome**: bicubic Bezier, CVs (2000 + 100 i, 100 j, z), z = 50 at the four middle CVs.
- **saddle**: biquadratic Bezier, CVs (2600 + 150 i, 150 j, 22.5 a_i - 112.5 a_j), a = (1, -1, 1).
  It is z = 0.001 (x - 2750)^2 - 0.005 (y - 150)^2, curvatures +0.002 along x and -0.01 along y at its centre.

| tab        | minimum: surface (u, v) value          | maximum: surface (u, v) value        |
|------------|----------------------------------------|--------------------------------------|
| Mean       | saddle (0.5, 0.5) -0.004               | dome (0, 1) 0                        |
| Gaussian   | dome (0, 0) -0.000025                  | dome (0.5, 0.5) 0.000006 (6.25e-6)   |
| Princ. Min | dome (0, 1) -0.005                     | dome (0, 0) 0.005                    |
| Princ. Max | saddle (0.5, 0.5) -0.010               | dome (0, 1) 0.005                    |

The four values at each point (Mean / Gaussian / Principal Min / Principal Max, radius):
- saddle (0.5, 0.5): -0.004 (-250) / -0.00002 (-50000) / 0.002 (500) / -0.010 (-100);
- dome (0.5, 0.5): -0.0025 (-400) / 0.000006 (160000) / -0.0025 / -0.0025;
- dome (0, 0): 0 (infinity) / -0.000025 (-40000) / 0.005 (200) / -0.005 (-200);
- dome (0, 1): 0 / -0.000025 / -0.005 / 0.005.

Rules read from these:
- Signs come from the normal S_u x S_v, with L = S_uu . n: the dome, bulging along its normal, is negative.
- Principal Min / Max are the principal curvatures of the smaller / larger size, not value: at the saddle,
  Min is 0.002 and Max is -0.010.
- At the dome's corners the sizes are equal (+-0.005, twist z_uv = +-450). Alias' Principal Min there had the sign
  of the normal curvature along S_u + S_v: +0.005 at (0, 0), -0.005 at (0, 1). Surfcore follows this rule on a
  tie. It is seen at only these two points; Alias may break ties by rounding.
- The minimum / maximum is taken over all the surfaces, and each column names its surface.

Not examined:
- curves (Surfcore keeps its largest / smallest radius locators for picked curves);
- trimmed surfaces (Surfcore searches inside the trim);
- how Alias searches: its (u, v) were exact here, at the corners and the centre;
- Mode Active.
