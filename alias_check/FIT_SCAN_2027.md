# Fit Scan in Alias 2027.1 (looked at 2026-12-15; rule found 2026-12-16, last section)

Tool: Surface Edit > Fit Scan (command `NewFitScan`), default options (prefs `mo_fit_scan_*`: direction 4 = Surface
Normal, match_surface 1, keep_originals 1, create_metadata 1, smoothness 0, proximity 0, auto_recalc 0). Prompts:
"Select surface to fit, or enter a position on scan data using a snap mode." (Accept), "Select scan data for
reference.", Build, then Update.

## The option window (opened with its command, painted once the mouse moved over it)

- Projection direction: X Axis, Y Axis, Z Axis, Window Normal, Surface Normal. After Reset it shows Surface
  Normal, so the pref value 4 counts from 0 and the default is Surface Normal, not Window Normal (Surfcore had
  Window Normal from 0.345.0 to 0.393.0).
- Proximity limit 0. Match Surface off after Reset (the prefs file says 1). Explicit Control Options U / V degree
  5, U / V spans 1, but picking a surface copies its degrees and spans into them (3, 3, 1, 1 for the plate).
- Control Options: Auto Update off, Deviation Check off, Create Metadata off after Reset (the prefs file says 1),
  Show original on. No Keep Originals: the fit is always a new surface (`fitscan`, `fitscan#2`).
- Buttons: Reset (asks first: it exits the tool, clears the picks and restarts it), Update, Undo All, Next.

## Set-up (mm)

As in REFIT_SURFACES_2027.md:
- Plate `fs_plate`: flat bicubic 1 x 1 span, CVs x = -30, -10, 10, 30 / y = -20, -20/3, 20/3, 20, z = 0.
- Mesh `rf_scan`: Alias' own tessellation of the cosine bump z = 6 cos(pi x / 60) cos(pi y / 40), 49 x 33 vertices.
- Perspective camera: eye (0, -90, 70), view point (0, 0, 0).

## Alias' result (Surface Normal, explicit 3 x 3 / 1 x 1): a new surface `fitscan`, 3 x 3 degrees, 1 x 1 span

z of the CVs (x, y stay within 0.0005 mm of the plate's):

```
row 0: -0.14909  0.11898 -0.08806 -0.05190
row 1:  0.01756  9.83740  9.15492 -0.16929
row 2: -0.08908  9.28406  9.86196  0.05677
row 3: -0.06033 -0.04513  0.08804 -0.14809
```

- Every CV moves, the boundary ones included, but only along the original surface's normal (here z). Surfcore
  moves CVs in 3D.
- The result is nearly symmetric under a 180 degree turn and not under a mirror. (1,1) and (2,2) are about 9.85,
  (1,2) and (2,1) about 9.2, the corners -0.15 / -0.05.
- The run used Surface Normal (the window shows the settings of that session). A second run on a fresh plate
  (`fitscan#2`) gave the same CVs to the last digit, so the result is deterministic.

## Tried, none matches (largest CV difference)

- z-only least squares over all vertices, parameters straight down: 0.89 mm, symmetric. Alias' result is lower
  (inner about 9.5 against 10.05) and uneven.
- Triangle centroids, with and without area weights: 0.95 mm.
- Every n-th vertex in Alias' own order (n = 1 ... 40): best 0.77 mm (n = 3).

An iterative solver stopped early, or some other subsampling, would explain the unevenness; not pursued.

## The rule (2026-12-16, about 40 fits of small meshes over flat, curved and doubly curved plates; CVs over the API)

- The surface is taken with its degrees and numbers of spans on even knots (uneven knots become even).
- It is sampled at both ends and at 4 x degree cell middles per span, in u and v (degree 3: 12 per span).
- Per sample: the line along the projection direction (Surface Normal: the normal there). If it misses the scan's
  triangles, the sample does not count. Else the scan vertex closest to the line gives the height, and the target is
  the sample moved by that height along the line. Only vertices count: which way the triangles split a cell does not.
- CVs X (positions, not moves) from (N'N + K) X = N'T, all samples with the same weight. K sums the squared second
  differences (weight 0.16694 / number of CVs) and third differences (0.04997 / number of CVs) of the CVs along
  every row, every column and one diagonal direction, (i, j) to (i + 1, j + 1). That one diagonal makes the result
  unsymmetric under a mirror.
- Fits: 3 x 3 (1 x 1, 3 x 2 spans), 5 x 5, 2 x 4 (2 x 1 spans) within 0.0005 mm; uneven CVs 0.001; a plane scan over an
  arched plate 0.002 mm; a doubly curved plate with a 1 mm scan 0.045 mm on the surface. Dense scans: 0.015 mm
  (48 x 32 cells) to 0.07 mm (144 x 96), because Alias sometimes takes a vertex that is not quite the closest; a 3 mm
  scan over a doubly curved plate up to 0.7 mm.
- Open: the border of rough scans, and the corners a scan does not cover (up to 15 mm apart there: both extrapolate).
- Not compared: point clouds without faces. (The axis directions, Window Normal, Proximity limit and an explicit
  structure: next section.)

Surfcore v0.420.0: `meshfit.fit_scan_alias`. The option Fairness became Smoothing, a factor on Alias' weights (1: as
Alias). Point clouds keep the older fit (closest points). Fits made by older versions keep their old rule in the history.
Smoke test "Fit scan alias" with Alias' CVs (0.003 mm).

## Projection direction, Proximity limit and explicit structure (2026-12-16, 23 fits, fit_scan_2027.json)

Plate: bicubic, 60 x 40 mm, bulged up to 5 mm, square to (1, 1, 1), so that every axis meets it on a slant. Scan:
12 x 12 cells, 1 to 8 mm behind it, wider than the plate. Run with the mouse, CVs read over the API.

- X, Y, Z Axis: the same rule with the axis as the direction of every line (largest CV difference 0.0007, 0.0006,
  0.0008 mm). The vertex whose height counts is the closest of the whole scan to the line, not only the closest corner
  of the triangle the line meets (v0.420.0: 1.36 mm off along Y, one sample of 196).
- Window Normal: in the perspective window exactly Z Axis' result, whatever the camera looks at (camera direction
  (0.85, 0.40, 0.34)). In the Left window the direction the window looks along, world Y (0.0008 mm).
- Explicit degrees and spans (Match Surface off): the picked surface itself is sampled, at the places of the new
  structure (4 x new degree per span), not the surface rebuilt to it. 5 x 5 with 1 x 1 and 2 x 1 spans 0.0002 mm, 2 x 4
  0.0005 mm (sampling the rebuilt surface: 0.18 mm). Uneven knots (0, 0.3, 1) become even and the original is sampled
  too: 0.0003 mm (the rebuilt one: 0.78 mm).
- Proximity limit: no effect in any run. 0.5, 1, 2, 3, 4, 5 mm with the whole scan (heights 1 to 8 mm), 1 mm along X,
  2, 8, 20 mm with a scan over a part of the plate, and 4 mm typed after Build and Update: always the CVs of limit 0.
  Surfcore's limit keeps working as Alias' help describes it (samples farther from the scan do not count).
- A scan over a part of the plate (10 x 10 of the 14 x 14 samples meet it): Surfcore is up to 1.9 mm off, at the corner
  without scan; the covered part is within 0.5 mm. Open. Tried: the missing samples with the height of the vertex closest
  to their line (1.1 mm), of the nearest sample that counts (0.63 mm), their mean (1.1 mm), a Laplace fill (0.94 mm),
  polynomials (1.7 mm and more), left out but the smoothing weights scaled, conjugate gradients stopped early.

## The partial scan again (2026-12-16, offline)

Still open. The samples without scan filled with the height of the nearest sample that counts stay the best guess on this
one case (0.63 mm against 1.92; with other weights for them 0.63 to 1.78), pulling the CVs toward the plate or stronger
smoothing is worse (1.94 and more). It was not built in: in the earlier case with uncovered corners Alias runs up to 15 mm
off, which such a fill can't give, and one case is no rule. A second partial scan on the same plate, with another part
covered, would be needed.

## The partial scan solved, the weights exact (2026-12-16)

Flat 60 x 40 mm plate (x -30 .. 30), scans of 2.5 mm cells that end at x 0 or x 15: a tilted plane and a parabola z = 0.004 (x + 30)^2.

- Samples without scan do not count and are not filled: the tilted scan over the first half gives CV heights 1, 2, 3, 4 mm, the plate
  goes on in the scan's direction.
- The far edge comes out 0.030 mm too short in x (0.004 with the scan to x 15): the smoothing also has a term on the first differences
  of the CVs. All three weights fitted together: **first 0.0005, second 1/6, third 0.05** (each / number of CVs). With them every CV of
  four fits is within 0.00001 to 0.0001 mm of Alias' (before: 0.0005 to 0.013, and 0.03 at the uncovered edge).
- In each of these fits Alias takes a wrong vertex for one and the same sample (x -7.5, y 8.33: the height of a vertex at x -2.5, two cells
  away). So "the vertex closest to the line" is Alias' intention and its search slips now and then; this explains the small
  differences on dense scans. At an uncovered corner such a slip is magnified (here to 0.17 mm). Surfcore takes the closest vertex.
- The partial scan of 2026-12-16 (fitscan#18) keeps its 1.9 mm at the uncovered corner; no one or two slips explain it.

Surfcore v0.428.0 uses these weights. Smoke test "Fit scan part Alias".
