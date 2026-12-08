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

## Not measured

A loop over max_spans 10 / 3 and tolerance 0.01 / 0.1, deleting each result node with `delete_object()` while
its `AlToolProject` was still alive, closed Alias at once (no error report dialog, the process was gone). Unsaved
changes since the last save were lost. Untested: the UI tool's results, tolerance, max_spans.

Surfcore keeps a curve on surface as a uv polyline plus a fitted 3D curve (no NURBS uv curve), so the uv
representation above is not copied; nothing in Surfcore was changed from this.
