# Project (Alias 2027.1, over the API, 2026-12-08)

Inputs built over the API (mm):
- `pj_srf`: bicubic, 5 x 5 CVs, knots 0 0 0 0 1 2 2 2 2 both ways, CV (i, j) at x = 50 i, y = 50 j,
  z = 20 sin(1.1 i) cos(0.9 j).
- `pj_crv`: cubic, knots 0 1 2 (2 spans), CVs (20,30,80) (70,120,90) (130,60,85) (180,170,80) (190,140,75).

## The MCP `project` recipe creates nothing

`alias_run_recipe task=project` reported success along (0,0,-1), (0,0,1) and the surface normal, and with
Curve3D output, but no curve on surface or curve was created (cos_count 0, surface's
`get_curves_on_surface()` empty, "projected_curve" not in the DAG). Calling `AlToolProject` directly works
(`AlContact().create_free_curve(curve_node)`, `add_contact`, `add_node(surface_node)`, `AlProjectParams`,
`execute`). With `create_history = False` the curve on surface was there right after `execute` and gone in the
next script; keep the default `create_history = True`.

## Curve on surface (API defaults: CurveFit, degree 3, max_spans 100, tolerance -1, along (0,0,-1))

- Degree 3, 58 CVs, interior knots all triple: 19 cubic pieces joined C0 in the knot vector
  (`number_of_spans()` says 55, counting the zero-length spans).
- The pieces break exactly at the surface's knot lines: CV 21 = (u 1.0, v 0.97662), CV 27 = (u 1.2585, v 1.0)
  (the surface's interior knots are u = 1, v = 1).
- Parameter = arc length of the 3D curve in cm: knots 0, 2.2186523, 3.4700666, ... 22.5794827 (curve 225.79 mm).
- Starts at uv (0.1430813, 0.2230203).

## Curve3D output (same, output_type Curve3D)

- `projected_curve`: degree 3, **100 spans** (= max_spans), uniform knots 0 ... 22.5794827 (arc length in cm,
  step 0.2257948). Starts at (20, 30, 4.85111), ends at (190, 140, 10.78246) mm.
- So with the API defaults Curve3D is not fitted to a tolerance: it uses max_spans uniform spans. Whether the UI's
  Project (options Explicit Control, degree 3, spans 1 by default per tool_option_defaults.json) behaves the same
  was not checked.

## Curve3D: tolerance and max_spans (2026-12-08, one projection per call)

Same inputs rebuilt. tolerance 0.01 cm (0.1 mm), max_spans 100: again 100 uniform spans; tolerance 0.01 cm,
max_spans 10: 10 uniform spans (knots 0, 2.2841, 4.5682 ... 22.8412). So the API's Curve3D output always has
max_spans uniform spans (arc-length parameter), whatever the tolerance. (The total parameter came out 22.84 here
against 22.58 in the first run on the "same" inputs; not explained.)

## The UI tool (palette Surface Edit > Create CurvesOnSurface > Project, 2026-12-08)

Option window defaults: Create Curves On Surfaces (or Curves), Vector Options X / Y / Z / **View** (default) /
Picked / Normal, Refresh / Retain / Create Vector, Limit Projection off (Positive / Negative Distance 0). Prompts:
"Select surface(s) or projection vector. Enter X, Y, or Z for axes.", Go, then "Select projecting curve(s)",
then the Project button. Inputs `pj2_srf` / `pj2_crv`: the ones above moved by (250, -300, 0) mm.

With Vector Z the curve on surface equals the API's: degree 3, 58 CVs, interior knots all triple (19 cubic pieces),
the same uv CVs (first (0.143081, 0.22302), CV 21 = (1.0, 0.97662), CV 27 = (1.258517, 1.0), last (1.931008,
1.493316)). Only the knot values differ: they run from -22.579483 to 0 (the API's 0 .. 22.579483 shifted by the
length), the piece lengths the same. So the API result describes the UI tool with Vector Z.

## Create Curves (same session, the live result switched in the option window)

Create = Curves shows the choices Curve Fit (default) / Match Original and, for Curve Fit, Explicit Control
Settings Degree 3, Spans 2 at the start (the json default is 1; 2 is the original's span count here). The result
`projected_curve` (mm):
- Curve Fit, spans 1 / 2 / 3 / 4: uniform knots over the curve on surface's parameter (-22.579483 .. 0), ends on
  the projected ends (270,-270,4.85111) and (440,-160,10.78246); Alias shows max = 1.1112 (2 spans), 0.0671
  (4 spans). 2 spans: CVs (312.57735,-185.48582,1.71465) (386.12047,-234.58798,-9.2752)
  (429.73276,-130.28001,10.84548). Not a plain least squares on the exact projection (7 to 60 mm off).
- Match Original: the original's knots (0 1 2) and its CVs' x, y; z = 4.85111, 1.39505, -9.13543, 10.48315,
  10.78246; max = 1.2202. Not a least squares of z at the original's parameter (0.59 mm off) nor interpolation.
Surfcore's Project makes curves on surface only (Create Curves not built).

## Not measured

A loop over max_spans 10 / 3 and tolerance 0.01 / 0.1, deleting each result node with `delete_object()` while
its `AlToolProject` was still alive, closed Alias at once (no error report dialog, the process was gone). Unsaved
changes since the last save were lost. Untested: tolerance, max_spans (the UI tool with Vector Z: see above).

Surfcore keeps a curve on surface as a uv polyline plus a fitted 3D curve (no NURBS uv curve), so the uv
representation above is not copied; nothing in Surfcore was changed from this.

## Curve Fit and Match Original: rules searched (2026-12-08, not found)

Data: scratchpad record of the four Curve Fit results (1 to 4 spans) and Match Original (PROJECT_2027.md above).
- The curve on surface (58 CVs) lies within 0.0024 mm of the exact projection; its knot range 22.579 is not its
  arc length (225.01 mm) nor that of the projection; dk / d(uv arc length) is about 9.15, changing region by region.
- Match Original: x, y are exact, so a z-only least squares at the original's parameters; the best sample rule
  (evenly in 3D arc length, ends fixed) is 0.10 mm off; samples evenly in the COS parameter 0.28, speed weights
  0.34, Rebuild's control-point fit 0.61, free ends 0.9.
- Curve Fit: fixed-parameter least squares (COS, chord, centripetal, uniform parameters) 7.5 mm or more off; a
  converged orthogonal-distance fit (arc-length samples, ends fixed) is 0.37 / 0.48 mm off for 3 / 4 spans but
  6.9 / 86 mm for 2 / 1 span (Alias stops at a different state).
- Alias' "max=" figures (1.1112, 0.0671, 1.2202) are not the distances to the projection (1.51, 0.152, 1.236).
Next: probe the linear response to small moves of the original's CVs (as for Fit Curve). Surfcore unchanged.

## Create Curves > Match Original (Alias 2027.1, 2026-12-14)

Project Control: Create Curves On Surfaces (default) / Curves; with Curves: Curve Fit (shown selected: Explicit
Control Settings Degree 3, Spans 1) / Match Original; Vector View (Top window: (0, 0, -1)). Pick the surface, Go,
the curve, Project: `projected_curve`.

Surface: bicubic, CV (i, j) = (80 i / 3, -310 - 80 j / 3, 4 (i - 1.5)^2 + 2.5 (j - 1.5)^2 (+ 3 at (1, 2))) mm. Curve:
cubic, knots 0 0 0 0 1 3 3 3 3, CVs (10,-320) (25,-340) (40,-315) (55,-370) (70,-350) at z 30.
Match Original: degree 3, 2 spans, knots 0 1 3 (the source's), CVs (10,-320,10.394703) (25,-340,5.827179)
(40,-315,6.083231) (55,-370,4.778845) (70,-350,8.296143): x, y kept, the ends on the surface.
Not found: the surface's height at each CV (2.1 mm off), interpolation at the Greville points (0.30), the edit points
with the projected end tangents, least squares with even samples over the whole range (0.23 with 120). Closest:
ends kept, equal samples per span, least squares (0.0145 mm with 13 steps per span; it stays there with more).
Options restored (Curve Fit, then Curves On Surfaces); objects deleted.

Surfcore v0.338.0: `surfedit.project_match_original` (that closest rule); smoke test "Project Match Original Alias".

## Match Original: the rule (2026-12-16, over the API: AlToolProject with Curve3D output and MatchOriginal)

About 100 projections of straight, evenly and unevenly running curves along -z onto strips z = f(x) made of single
bumps. The result is linear in the heights, so the sample places can be read from it.
- The source's degree and knots stay; the end CVs lie on the projected ends; the inner CVs are ordinary least squares
  over samples of the source's parameter. Every span counts the same (weight 1 / number of its samples; the knots
  belong to both spans).
- A span is divided into 2 (p + floor(10 / m)) cells (p the degree, m the number of spans), each sampled at its ends
  and middle. While a cell covers more than 1 / (P + floor(10 / M)) of a span of the surface (P, M: the surface's degree
  and spans; sqrt(du^2 + dv^2) in these units), it is halved.
- Surfcore's rule gives Alias' CVs within 5e-10 mm on 45 combinations (source degree 3 and 5; surface degree 2 to 7, 1 to
  3 spans), and to the printed digits on curved plates: 2 spans with knots 0 1 3, a 2 x 2-span surface, degree 5, an
  oblique vector, along the normals (4e-8).
- Off the surface: the source is cut where the projection leaves the surface, its knots in between stay (knots
  0.14008 ... 0.84438 for example). The cells stay those of the whole span; a cell across the edge gives only its inner
  end. With few cells left (a third or less) a cut cell that is at least about 0.4 of a cell long gives its middle too;
  with less than a fifth of the cells left there are twice as many. 28 of 33 cases within 5e-4 mm (Alias finds the edge
  to about 7e-7 of the parameter).
- Open: five short remnants (15 % of a span and less, one of 33 %): 0.008 to 0.02 mm, and 0.02 to 1.4 mm under a 10 mm bump for
  remnants of 15 to 2 % of a one-span curve.

Surfcore v0.420.0: `surfedit.project_match_original`.

## Rule found (2026-12-16): Curve Fit is Fit Curve's fitter

Over the API (AlToolProject, Curve3D, CurveFit); the UI result recorded above (2 spans) equals the API's to 1e-5 mm.
The fitter's rule: FIT_CURVE_2027.md. Its 25 samples are uniform in the parameter of the intermediate curve on surface,
and the result's end knot is that curve's end knot (cm).
- A straight curve on a strip: its curve on surface is a line in uv, so the samples are equal steps in x, not in arc
  length (2026-12-16). With that most of the 150 planar cases come nearer: degrees 5 to 7 from at most 3.7 to 1.14 mm
  (degree 7: median 1.4 to 0.24); the worst poor fits of degree 3 with 2 spans and degree 4 stay at about 3 mm (2.9 to
  3.3, 2.8 to 3.2); degree 2 see FIT_CURVE_2027.md. Built: `project_curve_fit(uv=)`, used where the uv points lie on one
  straight line (1e-6 of its length); other curves keep equal arc lengths.
- The curve on surface consists of cubic pieces (a straight projection onto a strip: degree 1, 3 points with the
  middle one at parameter 0.501). Its knots are not arc lengths: they make the pieces meet with equal derivatives
  (ratio 1.0000 at 70 of 87 joints; the others differ by 0.3 to 36 %). The total
  is near the length of the pieces' control polygons, above the arc length (by 0.1 to 0.8 %); not found exactly,
  nor where the pieces break.
- With Alias' own curve on surface as the source the fitter gives Alias' CVs to 1e-5 mm in 3D (bicubic surface,
  cubic 2 spans and degree 4; a plane: degrees 3, 4, 5). With true arc lengths, as built
  (`curveedit.project_curve_fit`), the same cases are 0.01 to 0.2 mm off (one: 4.0); poor fits (1 span on a
  curve with several bends) can differ by more, see the open points there.
Data: project_curve_fit_2027.json (planar sources, samples at equal steps in x), project_curve_fit_3d_2027.json
(curves on surface with knots and CVs, and the fits).

Surfcore v0.422.0: Project > Curve Fit uses `curveedit.project_curve_fit`.

## Curved plates, oblique and along the normals (2026-12-27, over the API, project_curved_2027.json, 16 projections)

Two curved plates (cubic, 3 x 2 uneven spans; degree 5 x 2), sources with one and two uneven spans that cross the plate or end above it; along Z, along (0.3, 0.1, -1) and
along the normals. (AlContact.create_free_curve counts from 1, with 0 the projection fails; AlProjectParams.project_normal is on by default.)
- Match Original: Surfcore's rule gives all five curves within 0.00002 mm, also along the vector and the normals.
- Curves on surface along a direction: Surfcore's line within 0.013 mm of Alias' (its polyline between the points), the curve in space within 0.004 mm, the ends the same.
- Along the normals Alias' curve on surface is up to 1.77 and 0.94 mm beside the feet of the normals (it takes few samples: AlProjectParams.data_factor, "sampling density factor");
  its ends and its Match Original are exact. Surfcore's goes through the exact feet (0.002 mm). Not copied.
- Curve Fit along a direction (degree 3, 4, 5; 2 to 4 spans): Surfcore's curves run within 0.02 to 0.11 mm of Alias', the CVs lie up to 33 mm further along the curve (the knots of
  Alias' curve on surface are still not known, see above). Along the normals 0.95 mm, from the curve on surface above.
Nothing changed in Surfcore.
