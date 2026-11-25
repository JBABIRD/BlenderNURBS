<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# ICEM Surf reference for Surfcore tools

Source: ICEM Surf Learning Edition 2026.2 online manual (HTML), folder
`C:\Program Files\Dassault Systemes\ICEM Surf\icemsurflearning-2026.2\manual\online_help_english\ICEMSurfManual_Express\`,
plus `matching_diagnoses.pdf` in the same folder. Collected 2026-11-20 by reading the manual only (ICEM was not run).

Purpose: compare our Alias-style tools with ICEM Surf and pick up ideas that make them better. Everything below is what the
manual says. Lines marked **[inferred]** are my reading, not manual text. Values marked **(screenshot)** are what the
dialog screenshot in the manual shows; the manual does not say they are factory defaults, but they usually are the
start values.

## Conventions in ICEM (read this first)

- **Order = degree + 1.** ICEM speaks of "order" everywhere. Order 2 = linear, order 4 = cubic, order 6 = Alias degree 5,
  order 7 = degree 6. Translate when comparing with Alias (degree).
- **Patch** = untrimmed 4-sided surface (Bezier or B-Spline/NURBS). **Face** = base patch + trim loops (an Alias trimmed
  surface). **Segment** = Bezier span. **Surface/cluster** = several patches/faces.
- Lengths in mm; angles typed as degrees + minutes (`1°15` or `1o15` = 1 deg 15 min) or decimal degrees (`1.25`).
  The screenshot value `0°15` is 0.25 degrees, `0°01` is 1 arc minute.
- Most dialogs share a footer: Cancel (red X; for fillets this also **commits** the temporary result), info, undo/redo
  icons, "Variant" (save up to 15 named option sets, 6 on quick buttons V1–V6, assignable to function keys), "Continue",
  OK. Many dialogs have a **"Visibility of values"** toggle: numbers hidden behind shaded surfaces vs. always on top.
- Continuity names: Position (G0), Tangent (G1; for surfaces "Normal"), Curvature (G2), Torsion/G3.
- Many tools work in two stages: OK makes a **temporary result** that stays editable with sliders/handles; it becomes
  permanent on Cancel/Select. This is ICEM's equivalent of Alias' construction history / our Adjust Last Operation.
- Typical selection flow: tool starts in selection mode; buttons in the dialog (Select, Surface 1, Reference, Limitation,
  Active Region, "+") re-open individual pick steps; "+" adds to the selection.

---

## 1. Curve trim

### 1a. Curve segment modification – Trim (`crvs_mod_e.33.09.html`)
**What:** trims a curve or raw-data segment at the intersection with a limitation object, at the intersection point
nearest the pick position. If there is no intersection, the curve is **extrapolated** up to it.

**Limitation types and how the trim point is found:**
- Surfaces/patches/faces: curve–surface intersection point.
- Curves, raw data, diagnosis lines: crossing point **seen along a projection direction** (apparent intersection).
- Point: projected onto the curve, trimmed there.
- Current work plane: intersection with the plane; if the plane cuts the curve into several parts, the part next to the
  pick is kept.

**Picks:** Select → Limitation (object/position/plane) → Active Region (the curve to trim; the picked side is kept).
After a trim, another curve can be picked and trimmed at the same limitation (repeat mode).

**Options** (screenshot: Object on; Duplicate/Both/Obj.+Lim. off; projection Normal; Deviation 0.05; Order 8):
| Option | Meaning |
|---|---|
| Object / Position / Plane / Segment | limitation type. Object with only an active region picked → trims at the work plane. |
| Segment: Parameter / Arc Length / Curvature, Count (2) | cut the curve into Count pieces, equal in parameter, arc length, or curvature (curvature: boundaries distributed regularly by curvature). |
| Duplicate | keep the original, trim a copy. |
| Both | keep both pieces (otherwise only the picked piece). Only with Object/Position. |
| Obj. + Lim. | trim object **and** limitation at the same time (both are extended/cut to the common point). With Object, several crossing curves can be trimmed against each other in succession. |
| Projection direction X/Y/Z/Vector/Plane/View/Normal | direction for curve–curve apparent intersections (Normal = normal to target). |
| Maximum (UnFace): Deviation, Order | when a face edge is picked as the curve, it is first rebuilt as a curve within Deviation, raising order up to Order. |
| 3D-Distance (display) | the 3D distance between object and limitation at the trim point (shows if the apparent intersection is a real one). |

### 1b. Curve modification – Global Trim (`crv_mod_e.35.17.html`)
**What:** trims many curves at once at surfaces or the work plane.
**Picks:** Select (curves, "+" adds) → Limitation (surfaces) → Active Region (trim runs immediately after this pick).
**Options** (screenshot: Objects on; Duplicate/Invert/Both off; Close Gaps 0.02):
- Objects / Plane: trim at the picked surfaces or at the work plane.
- Duplicate: On = copies are trimmed. Off = curves are trimmed in place, **but edges are never changed** (a copy is made).
- Invert: keep the curves outside the active region instead of inside.
- Both: keep pieces from both regions (Invert then ignored).
- Close Gaps: topology tolerance used to see contiguous curves/surfaces, so the active region is found correctly.

**Ideas:** apparent (view/vector) curve–curve trimming with a displayed real 3D gap; "Obj.+Lim." mutual trim; extrapolate
to the limitation if the curve is too short; Segment-by-arc-length/curvature into N pieces; a global multi-curve trim with
a single active-region pick.

---

## 2. Curve align / matching

### 2a. Curve segment modification – Matching (`crvs_mod_e.33.05`–`33.08`)
**What:** connects a curve end to a reference with G0/G1/G2/G3; normally only the connecting curve changes, optionally
both. The reference can be a curve end, **any point inside a curve or surface** (matching into the interior), or a
symmetry plane.

**Picks:** Curve End (pick near the end to move) → Reference. ICEM **auto-searches a reference** near the picked end
(priority: curves, edges, end points over corner points). Swap button exchanges Curve End and Reference.

**Main tab** (screenshot: Pos+Tan checked in first column; Opp. Pos+Tan checked; Fix checked; Blend off; Type One-sided;
Alignment Auto; Projection Normal off; Order 2 shown):
- **Transition matrix:** rows Pos / Tan / Crv / Tor; columns = "internal" (the connecting end) and **Opp.** (the
  opposite end). Opp. fixes CV 1 (Pos) … CV 4 (Tor) at the other end so its existing match is kept.
  - Pos: CV1 moves onto the reference end. Tan: CV2 on the tangent line through CV1/CV2 of the reference.
    Crv: CV3 controls curvature; moving CV3 parallel to the tangent keeps G2. Tor: continuous curvature course (G3).
  - Rule: order should be > 2 for Tangent, > 3 for Curvature.
  - Priorities: with Fix off, the connecting-side settings win over Opp.; with Fix on, Opp. wins (target continuity may
    then fail for lack of CVs). Opp. always wins over Blend.
- **Transition (button):** after picking, computes the actual deviations and **ticks the continuity levels already met**
  (within the Transition Check tolerances). Lets you inspect an existing join and re-match it one level higher.
- **Fix:** fixes 1/2/3/4 CVs at the opposite end according to the continuity set.
- **Blend:** move the whole CV polygon, not only the needed CVs, to keep an even CV spacing. Slider No Blend↔Blend
  interpolates between the two results.
- **Type:** One-sided (only the connecting curve moves); Both – Mean (end CVs meet halfway, others follow); Both – Shape
  (meet where the other CVs move least, keeping both shapes). Both-modes cannot match into the interior (snaps to nearest
  end).
- **Alignment** (matching into a surface interior): Auto (linear U or V), Linear U, Linear V, None (curve's own direction).
  With Linear, the first 2/3/4 CVs are aligned along a surface iso-curve.
- **Symm** Y=0 or Plane: match to a symmetry plane; then the matrix shows Tor.3 / Tor.4 (G3 using CV3 or CV4).
- **Projection: Normal:** the end point is projected normally onto the reference curve (matching into the interior).
- **Order:** change the order of the connecting curve (number keys also work).
- **Duplicate**; **Undo↔Redo slider:** continuous blend between original and matched curve.

**Parameter tab** (screenshot: Sort Ref. on, Pos 1.0, Tan 5°; Auto Transition off; Apply off; Deviation off; Transition
Check Pos 0.001, Tan 0°01, Crv 0.001, Tor 0°01):
- Sort Ref.: prefer references within the given position/tangent tolerance; several candidates → a pick list sorted by
  tangent deviation; none → the one with the smallest tangent deviation. Only visible objects are considered.
- Auto Modes: Transition (auto-tick achieved continuities when picking), **Apply** (re-run the match automatically after
  each CV edit of the connecting curve = live constraint).
- Options: Deviation (show original vs. modified curve).
- Transition Check: tolerances only used for the Transition button (not for the result).

**Diagnosis footer** (`33.08`): toggles Position, Tangent, Curvature, Torsion/G3 deviation display in the viewport with
the current values in the dialog.

### 2b. Curve modification – Matching (`crv_mod_e.35.05.html`)
Matches segments of one or several curves in one go; sequence and orientation are found automatically. Pick the reference
segment at the end that should get the continuity. Options: Transition Quality Pos/Tan/Crv; Order Local (one segment) or
Global (all selected segments).

**Ideas:** Opp./Fix matrix (protect the other end's continuity explicitly); "Transition" button that reads the existing
continuity and ticks it; Both-Mean/Both-Shape two-sided matching; Undo↔Redo and Blend sliders; Auto-Apply (re-match after
every CV edit); reference auto-search with a sorted pick list.

---

## 3. Surface align / matching

### 3a. Patch modification – Matching (`patch_mod_e.37.05`–`37.08`)
**What:** connects one patch edge to a reference (patch/face edge, curve segment(s), a patch/face interior, or a symmetry
plane). Start/end of connecting and reference edge are labelled **"S" and "E"** in the viewport. Can toggle with Control
Point modification without re-picking.

**Picks:** Edge (connecting edge) → Reference (one object; "+" for several). Swap button. The reference found depends on
Gap and Corner Distance. **Base** option: if the base is a face, the edge is projected onto the underlying surface.

**Main tab** (screenshot: matrix Pos internal ✓, Opp ✓; Tan internal ✓, B ✓, E ✓, Opp ✓; Fix Opp ✓; Type Minimal;
Mapping Arc Length; Alignment Auto; Projection Normal; Order U 2, V 2; Blend off; Partial/Extrapol off):
- **Transition matrix:** rows Pos/Tan/Crv/Tor × columns internal / **B** (begin corner) / **E** (end corner) / **Opp.**
  - Internal only: continuity along the inside of the edge. With B/E off, cross tangents at the corners may differ: the
    angle is reported as **Corner Bend**. With B/E on, continuity also holds between the two edge curves at the corners
    (cross tangents collinear with the reference's; for G2/G3 also the iso-curves are joined with that quality).
  - Opp.: fix CV rows 1 (Pos) … 4 (Tor) on the opposite edge.
  - Fix row: **Fix Begin/End** (fix the length/ratio of the existing CV distribution at the corners) and **Fix Opp.**
    (keep the opposite matching). Priority rules as for curves.
- **Transition button:** ticks continuities already met (deviation 0); Auto Modes can do it on pick.
- **Modification mode:** One-sided; Both – Mean (mean derivatives); Both – Shape (mean shapes).
- **Blend:** move the whole CV net for an even distribution (with a curve as reference, all CVs translate like the edge
  row). Slider No Blend↔Blend.
- **Type** (how the CV net is changed): Smooth Iso (align all CVs, removes inner CV influence; may change a lot); CtrlP Iso
  (like Smooth but follows the existing CV structure); **Minimal** (project CVs into the local tangent planes of the
  reference: the least change, no implicit smoothing); Smooth Lin / CtrlP Lin (as Iso, plus row-2 CVs collinear with the
  reference CVs when edges are G1 and CVs pair up; with G2/G3, rows 3/4 continue the reference's CVs).
- **Mapping:** Exact (take over the reference parameterisation; needs equal length within Corner Distance and raises
  order if Adapt is on), **Arc Length** (equal relative arc length on both), Projection (use the Projection direction).
  Second menu, for G1+ into a surface interior: U, V, Radial (projected curve sets the direction), Auto (parametric if
  possible, else Begin-End), Begin-End (average of projected start/end tangents).
- **Partial:** match only to a range of the reference edge; begin/end point handles on the reference with context menu
  (Position…, Parameter (distance from the end), Reset, Expand, Expand Both, Mousewarp, Snap).
- **Extrapolate:** if the reference edge is shorter, extrapolate it (contiguous references only); into a surface interior,
  extend the edge to the surface border if within Corner Distance.
- **Projection:** X/Y/Z/Vector/Plane/View/Normal for the moved CV rows (used by Partial, Minimal and Mapping Projection;
  anything except Normal forces Type Minimal).
- **Order U/V**, **Adapt** (take over the reference's higher cross order), **Segmentation** (insert a G1 knot where you
  pick; tip: insert it where the deviation is largest), **Duplicate**.

**Parameter tab** (screenshot: Corner 0.01, Gap 1.5; Auto Transition/Adapt/Conversion/Apply off; Display Count 100,
Scaling 10.0, Both Sides; Options Deviation off, Normals off, Preview on, Partial off; Transition Check Pos 0.010,
Tan 0°01, Crv 0.100, Tor 0°01):
- Corner Distance: length tolerance for "equal length" references (Exact mapping). Gap: tolerance to find the reference.
- Auto Modes: Transition, Adapt (auto order), Convert (Bezier → B-Spline so knots can match the reference), Apply (re-run
  after every CV edit).
- Display: Count (points along the edge for the deviation check), Scaling (needle length factor for normal deviation),
  Both Sides (show the reference patch's CVs too).
- Options: Deviation (show the change), Normals (normal-deviation needles), Preview (show the found reference), Partial
  (diagnose only where a reference exists, markers "B"/"E").
- Undo↔Redo and No Blend↔Blend sliders.

**Diagnosis footer** (`37.08`; screenshot rows Min/Max with columns Position, Normal, Curvature, Torsion/G3,
Corner Bend B:/E:): reference-edge points are projected onto the connecting edge; each pair is measured:
- Position: min/max distance; the locations can be shown in the viewport.
- Normal: min/max angle between surface normals; locations shown.
- Curvature, Torsion/G3: min/max deviation.
- Corner Bend B/E: angle at the start/end corners when B/E are off.
- At a symmetry plane the value is half of the value against the mirrored edge.

### 3b. Surface modification – Matching (multiple matching) (`surf_mod_e.39.05.html`)
**What:** matches 3 or 4 Bezier patches around a common corner (**star point**) in one step, including K/T junctions
and partial edges. Topology around the star point must be closed.
**Picks:** Select (box-select across the star point; "+" when ≤3). Reference patches stay fixed; patches whose edge only
partly meets the neighbour are made references automatically; more can be added; at least one must stay free.
**Options** (screenshot: Position+Tangent on, Curvature off; Plane off; Projection off; Exact on; Gap 0.50; Adapt off;
Outer Edges Linear on, Fix off; Min. Order 2; Diagnosis Tangent on):
- Transition Pos/Tan/Crv; two free neighbours meet at mean properties.
- Projection Off: continuity along the whole edge (CV net may change strongly). On: only at base points (count = CVs on
  the edge, evenly spread); little CV change. Plane (with Projection): project along the work-plane normal instead of the
  tangent-plane normal.
- Exact (only without Projection/Plane): controls how the cross-tangent ratio from the star point is carried along the
  edge (the manual's text and table contradict each other on which state keeps the ratio constant).
- Gap: max distance and max length difference between adjacent edges. Adapt: raise to the higher neighbour order.
- Outer Edges: Fix (keep existing transitions to outer patches) / Linear (outer edges G1/G2 per the setting).
- Min. Order; Diagnosis: max Position/Tangent/Curvature deviation along the transition edges.

### 3c. Patch modification – Alignment (`patch_mod_e.37.13`–`37.16`)
**What:** match a patch to arbitrary references on **all four edges at once**; contradictory picks resolve to the most
suitable alternative. A symmetry plane can be a reference.
**Options** (screenshot: Position+Tangent on; Separate/Symmetry/Deviation/Exact/Linear/Blend off; Diagnosis
Position+Tangent on; Order U 2, V 2):
- Matching type Position/Tangent/Curvature/Torsion.
- Separate: On = pick references per edge (edges labelled); Off = references assigned to the 4 edges automatically
  (only references within Gap of an edge count).
- Symmetry (plane from Parameter tab: Y=0 or work plane); Deviation (show change); Exact (take over reference
  parameterisation if lengths match within Corner Distance); Linear (with Tangent: iso-lines collinear with the reference
  iso-lines); Blend + slider; Order U/V; Segmentation (insert a G1 knot at a picked point).
- Diagnosis Position/Tangent/Curvature; tangent needle scaling taken from Context Diagnoses – Matching.
- Parameter tab (screenshot): Gap 1.5, Corner Distance 0.1, Symmetry Plane Y=0.

**Ideas:** per-corner B/E continuity switches and a reported **Corner Bend** angle; S/E labels on both edges; "Type"
choice with a **Minimal**-change mode; Partial range handles on the reference; Undo↔Redo slider; auto-tick existing
continuity; 4-edge alignment in one go; star-point multi-match with selectable fixed references.

---

## 4. Surface trim, untrim, global trim

### 4a. Trimmed patches (faces) – concept (`patch_cre_e.36.06.html`)
Two ways to trim: (1) **Trim** = reapproximate a new 4-sided patch (trim curve must join opposite edges; trimming at an
iso-curve gives zero deviation); (2) **Face** = base patch unchanged + trim loops + active region (Alias trim). Faces can
be untrimmed step by step or completely. The manual advises making faces late, because not all functions take faces.

### 4b. Patch creation – Face (`patch_cre_e.36.38.html`) – the trim tool
**What:** project curves onto a patch/face, build 2D trim curves, blank the inactive region. Overlapping curves are
fine: a closed loop is found automatically. Can also **enlarge** a face (partial UnFace) by replacing picked edge
segments with new limitation curves (button Replace).
**Picks:** Select → Limitation (curves, edges, patches/faces/scans → SSI curve, raw data, diagnosis lines; "+" adds) →
[Replace edge segments] → Active Region (pick runs the tool).
**Options** (screenshot: Object; projection Normal; Duplicate/Invert/Both/Extrapolate/Reconstruct off; Gaps 0.0500;
Deviation 0.0010; Max. Distance off 10.0; Limitation Extrapolate Tangent/Curvature off):
- Limitation type: Object, Iso-Curve (pick a point; one iso-curve at an edge, two inside; next click chooses the
  iso-curve and the side), Plane (work plane).
- Projection X/Y/Z/Vector/Plane/View/Normal. Manual warns: Normal only if the curve is almost on the surface or the
  surface is concave; otherwise use Plane (normals can cross on convex areas).
- Duplicate, Invert (keep the non-picked region), Both (both regions become faces).
- Extrapolate: if the trim curve does not reach the edges, extend the patch internally (and the curve tangentially) until
  it does. With a surface as limitation (SSI), **the pick position on the active region controls extrapolation along
  the SSI curve**: pick near the middle of an edge → only up to the trim curve; near an edge end → that side also to the
  end of the trim curve; in the patch centre → both ends. About a 10 % margin; repeated clicks extend stepwise.
- Reconstruct: rebuild an existing face (UnFace without approximation + Reface without projection) – closes gaps.
- **Gaps** (tolerance): closes gaps between trim curves (extend to their intersection, or pull end CVs to the common
  centre if > ~2× gap) and between a trim curve and an edge (pull the end CV along its tangent). A normal projection
  over a crease: gap < tol → merge ends; gap > tol → insert an extra edge segment. If the curves do not form a closed
  region, an error offers **"Save Gaps as Texts"** (a text object with an anchor at each gap); Diagnosis: Delete removes them.
- **Deviation:** max allowed deviation between the built 2D/edge curves and the projected trim curves. The actual max is
  shown in the dialog; if exceeded, the face is still made and **the max deviation is shown in red at its location**.
  Definition by type: A polygon/raw data with normal projection (sum of two steps), B curve + normal projection and
  C curve + direction (max deviation of projections onto the plane normal to the local surface normal), D surface (as B
  with the SSI curve).
- Limitation Projection: Max. Distance – ignore limitation curves farther than this from the surface.
- Limitation Extrapolate (Tangent, Curvature, slider): when projected curves do not reach the boundary within Gaps:
  off = only within gap; Tangent = linear in UV; Tangent+Curvature = keep end curvature; plus slider = curvature fades to
  linear, slider sets where. Curved part drawn red, linear part yellow.
- Footer: Deviation value.

### 4c. Patch modification – Trim (`patch_mod_e.37.09.html`) – trim with reapproximation
**What:** cut a patch at a projected curve, SSI curve, iso-curve or plane and **refit a new 4-sided patch** (no face).
Optionally keep both sides. Trim curve must cross opposite edges (extrapolation can make that happen).
**Options** (screenshot: Object; Normal; Duplicate/Invert/Both/Extrapolate off; Gaps 0.0500; Deviation 0.0010; Order U 2,
V 2): same as Face plus:
- Deviation: max deviation of new edges from the trim curve; result shown, red marker if exceeded.
- Order U/V (max order; raised only until Deviation is met; should not be lower than the original's).
- Deviation display: Patch (max normal deviation new vs. original patch), Curve (max deviation of new edges from trim curve).
- UV Display on/off (show U/V directions).
- Manual notes: deviation depends on curve shape/course and order; iso-curve trim = no deviation; NURBS with kinks may fail –
  convert to Bezier and trim per segment.

### 4d. Patch modification – Untrim Face (`patch_mod_e.37.17.html`)
**What:** undo trimming fully or **partially**, and/or make curves from face boundaries.
**Picks:** Select + (faces, face edges or edge segments).
**Options** (screenshot: Duplicate off, Complete off, Untrim Face on; Approximate greyed; Deviation 0.05, Order 8):
- Complete: Off = only the picked edges/segments; On = whole face.
- Untrim Face: from a picked edge segment, search both ways to segments on the natural edge and untrim only between them
  (**sequential untrim**); inner loops → whole loop.
- Untrim Face + Curve: also create a curve for every removed edge segment (not for natural edges).
- Curve: only create curves from the picked boundaries; face unchanged.
- Approximate: On = new approximating curves; Off = show the 3D trim curves stored in the face (approximate if none).
- Maximum Deviation / Order: curves within Deviation, order raised up to Order. Actual deviation shown; if exceeded:
  beep + yellow point pair joined by a dotted line.

### 4e. Surface modification – Global Trim (`surf_mod_e.39.17.html`)
**What:** trim whole patch/face clusters in one step at curves or iso-curves; result as faces (Faces All) or as
reapproximated patches where possible.
**Picks:** Select → Limitation → Surfaces (the **first** patch must be picked singly: it defines the active region; the
rest can be box-picked).
**Options** (screenshot: Curve; Plane on; Patch Edge off; Distance 50.0; Faces All on; Segmentation 4; Tolerance 0.010;
Delta Order 0; Gap 0.0100; Display Curve/Surface off; Trim Options Duplicate/Both/Invert off, "New Alg." on):
- Curve / Iso-Curve limitation. Plane: On = project along work-plane Z; Off = along each patch normal.
- Patch Edge: extend projected curves to the nearest patch edge. Distance (normal projection only): ignore points
  farther than this.
- Faces All: On = faces; Off = split into patches where possible (not if faces already, or the curve does not cross
  opposite edges). Segmentation: max segments per trim curve.
- Tolerance + Delta Order: raise patch order at the trim edge (up to +Delta Order) until the edge is within Tolerance.
- Gap: adjacency tolerance between patches.
- Display/Deviation: Curve (show projected curves + max deviation), Surface (max deviation for segmented patches).
- Duplicate, Both, Invert; **Alternative** button cycles through results (active / both / inverted).

### 4f. Patch modification – Crop (`patch_mod_e.37.11.html`)
Shrinks the **base patches of faces to the size of the face** (all at once with OK, or one by one with Single). Base
patch colour can be set to see them. **[inferred]** This is the closest ICEM match to Alias' "shrink surface" part of
Trim Convert.

**Ideas:** Gaps closing with "Save gaps as markers"; red marker at max deviation; pick-position-controlled extrapolation
along an SSI; Limitation Extrapolate with red/yellow curved/linear display; sequential partial untrim from one picked
edge segment and "Untrim + Curve"; Reconstruct face; Alternative button to cycle keep-side results; Max. Distance filter.

---

## 5. Trim convert equivalent (untrimmed patch from a face)

ICEM has no single "Trim Convert" tool; the manual offers these routes:
- **Patch modification – Trim** (`37.09`, see 4c): makes an untrimmed, reapproximated 4-sided patch directly from a
  patch + trim curve; Deviation, max Order U/V and Patch/Curve deviation readouts. Works when the trim curve joins two
  opposite edges (Extrapolate helps).
- **Global Trim with Faces All off** (`39.17`): splits patches into reapproximated patches where the cut crosses opposite
  edges; Tolerance/Delta Order controls accuracy.
- **Crop** (`37.11`): keeps the face but shrinks its base patch to the face size.
- **Refit Patch** (`37.10`): fits a patch shape to any underlying geometry (also scans): fixed edges/corners, projection
  direction, Smooth Factor, Max. Distance, Max. Angle (scan region), Order U/V, Deviation display. **[inferred]** Usable
  to rebuild a 4-sided patch over a face region with given edges.
- Untrim Face + Curve (`37.17`) gives the boundary curves for a rebuild (e.g. by 4 curves).

---

## 6. Offset (curves and surfaces, variable)

### 6a. Curve creation – Offset (`crv_cre_e.34.15.html`)
**What:** parallel/offset curve(s) with given distance and direction, optionally **on a target surface** (projected,
trimmed or extended to its edges). Vector handles at start and end show and edit the distances interactively;
Variable/Law add more handles.
**Picks:** Curves + (several at once), Surfaces + (optional target), Point (offset through a picked surface point; with
several curves the nearest sets the distance).
**Options** (screenshot: Distance B 10.0, E coupled; Duplicate on; Patch Edge off (greyed); Smoothing Implied on;
Transition Linear; Offset Direction Plane; Max. Distance off 50.00; Order 4; Dev 0.00000):
- Distance B / E with **±** (flip), **Swap B/E**, **Couple E to B** (chain icon).
- Transition: **Linear** (B→E linear; constant if E coupled); **Variable** (a mean of B and E is applied at a picked
  "centre point"); **Law** (distance given at any number of picked points; click Law again to add points). Variable/Law
  only for curve segments and patch edges.
- Offset Direction (always perpendicular to the curve tangent, plus): **Plane** (vectors perpendicular to the work-plane
  normal, distance measured along them; with a target surface the result is projected normally onto it); **Chord**
  (target surface: the surface point at straight distance d); **Surface** (target surface: distance measured as **arc
  length on the surface**, geodesic).
- Max. Distance (Chord/Surface): ignore projection points farther than this.
- Patch Edge: extend/trim the result to the target surface edges.
- Smoothing Implied: On = approximated curve with the original parameterisation; Off = raw-data polyline, then **Smooth**
  opens Curve Approximate.
- Min. Order: minimum order of the result (useful when a line is projected onto a curved surface).
- Deviation: max deviation of the smoothed curve from the exact points (display).
- Handle context menu: **Spread** (set all vectors to this length), **Parameter** (move this point to another curve parameter).

### 6b. Patch creation – Offset (`patch_cre_e.36.33`–`36.36`)
**What:** offset surface along patch normals; for a **single patch also variable** per corner.
**Options** (screenshot: Delta 1.000 with ±; Duplicate on; Deviation on; Order U+ 0, V+ 0):
- Select + shows normal vectors; **Orientation**: click a vector to flip that patch's normal.
- Delta ±: constant distance. **Point:** offset passes through a picked point (distance = normal length to the
  highlighted patch; others use Delta); warns if impossible.
- Deviation: show deviation of the result from the exact internal offset.
- Order U+, V+: raise the result's order above the original's.
- **Variable tab** (single patch): per-corner distance; + / − buttons move that corner along ± normal by the step value.
- Manual note: offsets amplify curvature irregularities; NURBS with sharp bends give a warning.

### 6c. Surface creation – Global Offset (`surf_cre_e.38.13.html`)
**What:** constant offset of many surfaces at once; surfaces are grouped into regions and transitions are kept; offset
results are **trimmed or extended** where they overlap/gap; failed surfaces are **outlined red**; topology regions
**outlined blue**.
**Options** (screenshot: Duplicate on; Side Surfaces off; Deviation off; Delta 1.00; Distance (Topo) 0.050;
Angle (Topo) 1°30; Delta Order selected with 0, Appr. Tol. 0.0):
- Orientation: one average offset vector per region; click to flip.
- Duplicate (results go into a new molecule), **Side Surfaces** (walls between original and offset boundary),
  Deviation, Delta ±.
- Distance (Topo) / Angle (Topo): neighbour and smooth-vs-crease detection.
- Appr. Tol. (try to meet this accuracy) or Delta Order (raise order by at most this).

### 6d. Offset law in Blend (`patch_cre_e.36.30.html`)
Connecting edge for a blend can be offset into the neighbour patch: B/E values, Linear / Variable (mean at a picked
centre point) / Law (values at picked points) / Iso-Curve (iso parameter Iso 1/Iso 2). Measured normal to the edge, as a
chord on the patch.

**Ideas:** B/E distances with couple/swap/flip icons; Linear/Variable/Law distance profiles with draggable handles and a
"Spread" command; offset measured as geodesic on a surface; Point-through offset; per-patch normal flip by clicking
arrows; global offset with red outline for failures, side walls, trim/extend of the results.

---

## 7. Flange / draft surfaces

### 7a. Surface creation – Flanges (`surf_cre_e.38.44`–`38.47`)
**What:** ruled (order 2 across) flange surfaces from a spine curve (curve or edge), optionally to a target patch or work
plane. Order along the spine = spine order. Angle 0 = "basic flange direction". After picking, 2 or 4 **draggable
vector handles** show the flange directions.
**Picks:** Spine Curve (+), Target Patch (+, optional).
**Main tab** (screenshot: Plane; Connect off; Increase Ord. on; Gap 0.001; One Normal off; One Side; Depth 50.00 (E
off); Angle 0° (E off); Quality Design; sliders for Depth and Angle):
- Basic direction: **Patch Normal** (edge → base patch normal; with target patch, normal of target or base as set);
  **Plane** (work-plane normal; with a target patch the spine is projected onto it); **Vector** (picked vector; no
  Connect/target).
- Connect: flange runs from the spine to the target patch or the work plane.
- Increase Ord.: raise order if flange points deviate more than an internal tolerance.
- Gap: chain spine pieces within this gap. One Normal: one direction for separate spine curves.
- Direction: One Side / Both Sides – 1 Surface / Both Sides – 2 Surfaces.
- **Depth B/E** and **Angle B/E**: constant (with a live slider) or linearly varying (E active; no slider then).
- Quality: Design (optimised flange-curve parameterisation), Standard (spine's parameterisation; good at angle 0),
  Construction (chordal or mean parameterisation; often best for angle ≠ 0).
- **Continue:** make another flange from the opposite edge of the one just made.
- Vector-handle context menu: **Order…** (raise order 2–9; 2 resets), **Segmentation…** (Automatic N equal segments; Manual
  insert at picked points, max 30; Reduction removes them).
- **Alternative** cycles through possible flange solutions. Where spine pieces are not contiguous and target normals
  differ, several vectors are shown per piece.
- Footer: Retrieve flange parameters / **Edit selected flange** (re-open a stored flange, `38.06`, `38.09`–`38.12`).

**Parameter tab** (screenshot: B-Spline off; Tangent off; Length Direction; Vector Lock; One Side; Deviation on):
- B-Spline: multi-segment spines give one B-Spline (off = Bezier per segment).
- Tangent: opposite edge takes the spine tangent at both ends.
- Appr. Tol.: tolerance for face-edge segments (default 0.02 when off — stated).
- Deviation: show depth and angle deviation of flange points from the flange curve.
- Length (Patch Normal/Plane): **Distance** (depth measured along the basic direction) or **Direction** (along the
  flange direction).
- Begin: Starting Curve / Target Patch; Normal Direction: Target Patch / Base Patch (Patch Normal only).
- Vector (Plane only): **Lock** (use the vector as is) / **Norm** (project it into the spine's normal plane).
- Approximation tab: shared approximation panel (see below).

**Shared Approximation panel** (`surf_cre_e.38.05.html`): Type **Exact** (add segments until the tolerance holds;
max order fixed 7, segments unlimited), **Smooth** (raise order first; max order 7, max segments 3; may exceed the
tolerance), **Manual** (all limits free, Priority Min. Order or Min. Segments). Fields Min/Max Order, Min/Max Segments,
Tolerance, Smooth F. (0 = no smoothing … 1 = no approximation). Diagnosis shows max deviation, order and segments
in the dialog **and at the location in the viewport**.

**Edit workflows** (`38.08`–`38.12`): Edit selected flange shows handles with depth and angle values on the surface;
Retrieve copies parameters from another flange; changing the work plane + Alternative realigns a flange; re-running Edit
after changing the input edge refits the flange to the new edge (history-like).

### 7b. Surface creation – Fillet Flange (`surf_cre_e.38.49.html`)
**What:** a flange **tangent to a fillet** surface. Spine = fillet patch edge; the "starting edge" (where the flange
leaves the fillet) is moved along the fillet by the angle. Fillet can be trimmed/extended to the starting edge or
replaced by a tube.
**Options** (screenshot: Extrapolation Circle; Angle mode; Trim off; Tube off; Fix greyed; Indiv. Order on; Depth 50.00;
Angle 0°; sliders):
- Extrapolation: Parameter (extend iso-lines; free-form fillets) / Circle (treat as circular tube; arc fillets; enables
  Trim and Tube).
- Starting edge: **Angle** (0 = spine cross tangent; − inside, + outside the fillet); **Direction** (0 = silhouette
  w.r.t. the work-plane direction, i.e. a draft-like flange); **Target Patch** (move until the cross tangent equals the
  target normal; angle and depth then fixed, flange ends on the target).
- Trim (trim/extend fillet to the starting edge), Tube (replace fillet by a tube), Fix (keep flange direction fixed, no
  longer tangent), Order U/V or Indiv. Order (U from the input, V = 2), Depth, Angle (live sliders).

**Ideas:** live vector handles; Depth/Angle B-E linear variation; Continue (chain a flange from the last one); Alternative
to cycle solutions; Lock/Norm vector; Distance vs. Direction depth measuring; edit/retrieve parameters of existing
flanges; flange tangent to a fillet at a silhouette (draft) angle.

---

## 8. Surface fillet

### 8a. Surface creation – Fillet (classic) (`surf_cre_e.38.36`–`38.41`)
**What:** fillets between surface clusters with a crease; OK makes a **temporary fillet** that can still be changed;
becomes permanent on Cancel or Select.
**Picks:** Surface 1, Surface 2 (+), optional Surface 3 (→ Corner type), optional Curve on surface 1 (→ Curve type).
**Normal arrows** are shown; click the circle in the middle to flip.
**Fillet tab** (screenshot: Radius 10.0; Arc; Edge Extended B ✓, E ✓; Matching off; Underlying Surfaces Face/Approx
off; Quality Standard):
- Type: **Radius**, **Chord** (distance between the two contact lines), **Curve** (contact line given on surface 1; radii
  follow), **Corner** (3 surfaces; triangular corner patch with its degenerate corner toward surface 3).
- Corner result: Face / Approx (with edge matching: faces or reapproximated patches).
- Profile cross section: **Arc** (default arc order 7), **Acc Tangent** (accumulating G1 profile, order 4), **Acc
  Curvature** (accumulating G2 profile, order 6), **Profile** (a picked single-segment, symmetric profile curve scaled
  to the radius and made G1; order 7; trick: edit an arc profile into a one-sided accumulating profile).
- Edge B(1,2) E(2,3) (3,1): **Extended** (extend to the outer edges of the larger surface) and **Matching** (G1 match of
  the extended end to the outer edges; may need extra segments → Segmentation tolerance).
- Underlying Surfaces: Face (trim at the contact lines) / Approx (trim + reapproximate). Only after a temporary fillet;
  applied on exit; trimmed faces grow if Fillet Modify moves edges outward.
- **Fillet Modify** submenu (Radius/Chord/Corner): Insert (add a cross-section at any position), Delete, Corner Only,
  numbered **sliders/fields per cross-section** + one global slider. Kept when other parameters change unless Radius or
  Type changes.

**Parameter tab** (screenshot: Deviation 0.02; Segmentation 1.0; Distance (Topo) 1.0; Angle (Topo) 0°10; Spread 0.0;
Diagnosis off 0.01; Active/Limit; Centre Radius 100.0 with % ✓; Form Factor 1.0; Order Longit. 5, Arc 7):
- Deviation: contact lines lie on the surfaces within this; extra knots inserted along the fillet.
- Segmentation: min distance between fillet knots taken from the inputs' patch boundaries (avoids tiny patches).
- Distance/Angle (Topo): what counts as G0/G1 between cluster patches (Angle only with Design/Isoparam; then fillet across
  small creases).
- Spread (Corner only): spread the degenerate corner by this value.
- Diagnosis: distance diagnosis fillet ↔ inputs (shown when above the value) and curvature diagnosis showing the minimum
  radius as **"CRad:xx.x"** in the viewport.
- Edge Active (Corner: also make the 3 connecting fillets (1,2)(2,3)(3,1)); Limit (limit fillet extent by a patch, edge or curve).
- Arc Deformation: **Centre Radius** (for Acc profiles; absolute or %; Min = treat it as a minimum; rule of thumb radius ≈
  1.5 × centre radius); **Form Factor** (<1 flatter, >1 steeper; tangents unchanged).
- Order Longit. (along; lower order → more segments) and Arc (across; defaults per profile above).

**Quality tab** (editable only with Quality Manual):
- Internal transitions Position/Normal; Patch Type Bezier / B-Spline / **NURBS (exact arcs, order 3; Arc profile only)**.
- **Design: Isoparam.** – take order and CV distribution along the fillet from the inputs (needs equal patch counts and
  bends below Angle (Topo)).
- Construction: **No Gaps** (join non-contiguous fillet pieces; also removes their overlaps), **No Overlaps** (remove
  overlaps inside contiguous fillets); tolerances may be exceeded.
- Presets: Standard (Bezier, G0 internal, all off, tolerances kept); Design (Bezier, G0, Isoparam on); Construction
  (B-Spline, G1 internal, No Gaps + No Overlaps on).

**Global tab** (`38.40`): fillet several clusters at once incl. intersecting surfaces: Select +, Radius, profile (Arc /
Acc Tangent / Acc Curvature), Fillet Location (**Topo Bend**: only at creases found by Surface Check, quadrant automatic;
**All**: where normals allow), Trim Face / Edge.

### 8b. Surface creation – Advanced Fillet (Fillet+) (`surf_cre_e.38.61`–`38.68`)
**What:** fillet between two surface sets with G0…G3 to each side, many radius definitions, optional trimming.
Needs at least two surfaces and one radius. OK = initial (editable) fillet; Cancel/Select commits. If only one solution
exists, normals are flipped automatically; otherwise arrows (always placed in the visible part) choose the quadrant.
Fillet normal follows the inputs if they agree, else surface 1.
**Fillet types** (screenshot default: Radius 10.000):
| Type | Inputs |
|---|---|
| Radius | radius; optional **Lead-in R1/R2** (G1/G2 arc lead-in, the value defines where it starts) |
| Chord Length | chord = distance between the two contact lines; Lead-in optional |
| Curve | a curve on surface 1 is one fillet edge (pick surface 1 first) |
| 3 Radii | Radius + R1 + R2 (asymmetric); Radius must lie between R1 and R2 |
| 2 Chord Lengths | L1, L2 = distances from the virtual tangent intersection to each contact line (ball-based sections) |
| True Min Rad | the profile's radius never falls below the value while keeping continuity |
| Var Radius | radii at points on a spine; Radius B/E with Swap and Couple |
| Var Chord Length | chord lengths along a spine; Chord B/E with Swap/Couple |
| 2 Lengths Spine | L1, L2 driven from a spine (tube of each radius ∩ surface = runout line); for fading edges |

- **Spine curve** (Var types and 2 Lengths Spine): pick one, or finish the surface-2 pick with OK to **auto-make it**
  from the common edge or the intersection (errors: "More than one Shell selected!", "The intersection curve decomposes into
  multiple segments.", "No intersection curve found."). Spine length limits the fillet; it is saved in the DB.
- **Max. Distance** (screenshot off, 50.000): max distance spine point ↔ its two runout-line points; stops multiple
  solutions; the preview respects it.
- **Transition** per side: Position / Tangent / Curvature / Torsion-G3 (screenshot Tangent/Tangent). Min order across
  follows the continuity.
- **Limitation** per side: Trim (trim + reapproximate), Face, None (screenshot None/None); Duplicate.
- **Extrapolate** Begin/End and **Matching** Begin/End (match extended ends to the outer edges with the set continuity;
  chamfers G0 only); **Relimitation** Face/Approx when matching.
- Shape popup: None / **Form Factor** (flat <1, steep >1; **Individual** B/E values with Linear / Local / Smooth Shape for
  the inner CVs) / **Min. Rad.** (true minimum mid radius; ≈ radius/1.5 rule) / **Mid Radii** (several variable mid radii,
  Couple B/E; not for Var types).

**Variable radii window** (`38.64`): Insert (pick a spine point), Delete (keep ≥2), **Weight** = Local Shape (constant
around each value, then smooth merge), Smooth Shape (uses next-but-one values; only G1 law), Global Shape (all values);
numbered sliders/fields + global slider; numbered buttons toggle each value's colour red/green; the value being edited is
**highlighted white** in the viewport. **Dynamic:** runout-line preview updates live while dragging sliders.
- Viewport preview: **B/E labels**; **point handles on the spine** (drag along it); **active region highlighted green**
  (where both runout points exist); **runout lines as yellow dashed curves**; **yellow circles** at the assigned
  runout points; **red arcs** on the fillet where values are defined.
- Point context menu: Parameter (0…1 along the spine), Radius/Chord value, Insert, Delete, **to Boundary** (move value to
  the end of the active region – for exact radii at the input edges), **Save** (create a point to remember the position).

**Approximation tab** (screenshot: Result Tolerances Position ✓ 0.020, Tangent off 0°30; Order U Min 2, V Max 7;
Segmentation V Min 1; Output Bezier; Parameterisation Reference Both, Stitch, 1.000):
- Result tolerances for G0 and G1 to the inputs; Order U/V and Segmentation with **Min / Fix / Max** modes; Output Bezier /
  B-Spline / Scan.
- Parameterisation from Surface 1, Surface 2, or Both: **Merge** (every input knot), **Stitch** (knots closer than tol →
  take one side's), **Average** (one knot in the middle), **Rip** (one knot, G0 joins to the input knots), **RipMatch**
  (one knot, joins with the fillet's Transition continuity).

**Parameter tab** (screenshot): Topology Position 0.005, Tangent 0°15 (shell building and kink detection).
**Display tab** (screenshot): Edges ✓, CtrlP ✓, Segment ✓, Iso-Crvs (2) off, Shading off.
**Local Diagnosis** (`38.68`; screenshot: Diagnosis ✓, Position ✓, Tangent ✓, Curvature off, Torsion off; rows Surface 1,
Surface 2, Internal; Min. Rad. off 10.0 with result 10.0000): max deviation fillet ↔ surface 1, ↔ surface 2, and between
fillet pieces (Internal), per continuity level, shown **in the viewport**; values within the result tolerances are
**green, exceeded ones red**. Min. Rad. turns on a shaded curvature diagnosis against a given minimum radius and shows the
smallest radius found (temporary diagnosis group, removed on exit).
**Edit/Retrieve** (`38.08`): retrieve highlights inputs of a hovered fillet (surface 1 blue, surface 2 red, curve
yellow); Edit shows a radius handle, B/E, local diagnosis; after changing the inputs, Edit + OK **re-fits the fillet to the
changed inputs** (fillets from 2020 on; not for fillets trimmed with Trim/Face).

### 8c. Surface creation – Tri-Tangent Fillet (`surf_cre_e.38.69`–`38.73`)
**What:** fillet tangent to three surfaces (radius follows from them): a ball rolls on surfaces 1 and 2 along a Limit
surface. Auto normal correction as in Advanced Fillet.
**Options** (screenshot: 3T; Transition Tangent; Factor off 1.000 / 1.000; Limitation None/None; Extrapolate/Matching off;
Relimitation Face):
- Type 3T (touches the limit) / **3T + Offset** (Fillet Offset: virtual offset of the limit, ±).
- Transition Tangent / Curvature / Torsion-G3.
- **Factor** per side: moves that contact line toward the other surface; off = default for the continuity.
- Limitation Face/None, Duplicate, Extrapolate, Matching (G1), Relimitation Face/Approx.
- Approximation and Parameter tabs as Advanced Fillet; Local Diagnosis adds **Limit** (max deviation to the limit surface).

### 8d. Surface creation – Global Fillet (`surf_cre_e.38.74`–`38.77`)
**What:** fillets on many clusters in one go, also between intersecting surfaces.
**Options** (screenshot: Arc; Radius 10.000; Mid Radius off 10.000; Int. Transitions Position; Limitation None; Edge
Matching Begin/End off; Fillet Location Topo Bend ✓, All off; Order U 4, V 7):
- Profile Arc / Acc Tangent / Acc Curvature (+ Centre Radius); Internal transitions Position/Normal; Limitation Face/None;
  Edge Matching (fillets as faces, G1 at the ends); Fillet Location Topo Bend / All.
- Order U (along) and V (across; Acc Tangent ≥ 5, Acc Curvature ≥ 7, because G1 needs 2 and G2 needs 3 CVs per side, +1
  for the centre radius).
- Parameter tab: Deviation, Segmentation, Topology Position/Angle, Output Bezier / B-Spline / NURBS (exact arc, order 3 across).

### 8e. Surface creation – Chamfer (`surf_cre_e.38.78`–`38.83`)
**What:** straight-section surface between two surface sets, G0 to both. Meant for "sharp" theoretical class-A models.
**Types** (screenshot: Chamfer + Ang.; Chamfer 10.000; L1/L2 10.000/10.000; A1/A2 0°/0°; crowning 5.000 Distance):
Chamfer + Ang. (CL + A1 or A2), Chamfer + Len. (CL + L1 or L2), Chord (CL only = Advanced Fillet chord with G0), 2 Lengths
(L1 + L2), Length 1 + Ang. (L1 + A1), Length 2 + Ang. (L2 + A2), Curve + Cham. (curve on surface 1 + CL), Curve + Angle
(curve + A1). Unspecified lengths/angles are computed.
- **Crowning:** the cross-section becomes an arc: Distance (bulge D at mid-chord, ± convex/concave) or Radius (±).
  Order across: chamfer 2, crown D 3, crown R 3 (U: Fix on the Approximation tab).
- Limitation Trim/Face/None, Duplicate, Extrapolate, Matching (G0 only).
- Approximation (tolerance only across, V), Parameter (topology), Display as Advanced Fillet.
- Local Diagnosis: Position max deviation to surface 1 and 2; **Crowning** deviation from the ideal crowning radius.

**Ideas for the fillet family:** temporary editable fillet with per-section radius sliders; runout-line live preview
with active-region colouring and to-Boundary; auto spine from the intersection with clear errors; per-side continuity
G0…G3 with lead-in radii; True Min Rad / Min. Rad. constraint; Form Factor (with B/E values); knot Merge/Stitch/
Average/Rip/RipMatch; local diagnosis with green/red against result tolerances; edit-and-refit stored fillets; the
Construction quality (No Gaps / No Overlaps); chamfer types incl. crowning.

---

## 9. Rail / profile surfaces – Surface creation – Profiles (`surf_cre_e.38.22`–`38.30`)
**What:** sweep one or more profiles along a spine (connected curve segments or edges) using a **moving frame**;
consecutive profiles are blended (arithmetic mean). Profiles can be attached to an attachment geometry and adapted to
limit geometry by rotating or sliding.
**Picks:** Spine Curve + and Profiles +. Auto-sorting/joining: bends < 1° are smoothed; segments with end gaps < 0.02 mm
are joined and profiles are numbered automatically (no OK after each profile). Several profiles work if they have no
kinks, or equal segment counts, or equal kink counts.

**Profiles tab** (screenshot: Radial to Spine; Local Shape; Axis Auto ✓; Priority Tangent; Diagnosis off):
- Transition between profiles: **Linear Shape** (linear average), **Local Shape** (each profile held locally, then merged),
  **Smooth Shape** (uses next-but-one profiles, no oscillation), **Global Shape** (all profiles).
- OK with inputs still selected: delete and rebuild the last result with new settings.
- Diagnosis: deviation of the result from Profile, (sliding) Surface, Attach Geo, Limit Geo.

**Moving frame** (`38.26`; shared with Global Blend, Tube, Addenda, Development):
- **Parallel to Plane** (frame moves parallel to the work plane, no Priority).
- **Radial to Spine Curve:** Priority Tangent (z = spine tangent, y from the vector; sections ⟂ spine) or Priority Vector
  (y = vector exactly; sections look perpendicular when seen along the vector).
- **2nd Curve:** x-axis = connection to the matching point of a 2nd curve (matched by segment boundaries if equal counts,
  else by arc length); Priority Tangent (z from tangent) / Vector (y from vector). Swap Sides exchanges spine and 2nd curve.
  A limit curve is used as 2nd curve.
- **Normal to Surface:** y-axis = surface normal under the spine (good with sliding); Priority Tangent / Vector.
- Axis: **Auto** (vector = normal of the best-fit plane of the spine) or a picked Vector.

**Advanced tab** (screenshot: Rot No Limit; Attach to Curve; Scale off, 3D ✓):
- Rotate types: **Rot No Limit DC** (discontinuous profile pieces treated as one; one surface per piece), **Rot No Limit**,
  **Rot Limit Curve** (rotate until touching a limit curve; optional **Scale**, 3D or local x only, to end exactly on it),
  **Rot Surf Tangential** (rotate until tangent to a limit surface), **Rot Surf w Point** (rotate until a chosen limit point
  touches the surface; default profile end).
- Slide types: **Slid No Limit**, **Slid Limit Curve**, **Slid Surf Tangential**, **Slid Surf w Point** – profile slides
  over an attachment ("sliding") surface along its section with the local xy plane, kept tangent.
- Attach to Curve/Surface; **Attach Point** (point on the profile that rides on the attachment geometry); **Sliding Vector**.
- Limit Geometry Curve/Surface, **Limit Point**. If several solutions: the one closest to the start position.

**Preview tab** (`38.28`): slider / parameter field / graphical pick moves a **live frame + intermediate profile** along
the spine; colours **blue = OK, yellow = cannot reach the limit geometry, red = cannot be attached** (after OK). Rotate /
Slide sliders adjust the profile; **Insert Profile** (a stored profile in the work plane is placed at the current
position); **Save Profile** (store the intermediate profile at this position).
**Approximation** (screenshot: Position tolerance 0.020; Order U Max 7, V Max 7; Segmentation U Min 1, V Min 1; Output
Bezier): Min/Fix/Max order and segment limits; Output Bezier/B-Spline/Scan. **Topology:** Position/Tangent tolerances.

**Ideas:** shape-law choice between several profiles (Linear/Local/Smooth/Global); moving-frame choices with a Priority
switch; live preview slider showing the frame and the intermediate profile with OK/failed colouring; insert/save an
intermediate profile; rotate/slide to touch a limit curve or surface; profile scaling to a limit curve.

---

## 10. Diagnoses

### 10a. Sections (`diag_e.24.03`–`24.10`, `first_steps_e.14.24`)
**What:** intersect surfaces/scans with sets of parallel planes; a set is a **section group**. Shortcut Ctrl+Y. Sections
are diagnosis lines that can be turned into curves with Curve Approximate.
**Main tab** (screenshot: Model; X; Count 10; Increm. 100.0; Selection All; Dynamic off, Increm. 4.0; Curvature off;
Default colour yellow, width 1; Entity Colour/Colour on Scans/Labels/Saved Version off; Symm greyed; Arc Leng. off):
- **Group list** with per-group visibility, colour, line width; global on/off (off speeds up dynamic edits); sort by
  colour/width/name; double-click → Discrete list of plane positions. Identify (pick a line → its group), **New** (next
  OK makes a new group; otherwise the marked group is updated), Rename, Delete, All, Graphical (delete single lines).
- Default colour/width; per-line colour via Display; **Entity Colour** (use the object's colour); Colour on Scans.
- **Labels:** show coordinate values of all section lines.
- **Saved Version:** compare with the last "Freeze": saved version's sections red, current yellow.
- Coordinate system Model / Plane / View (true sections in the work or view plane appear as straight lines in it).
- Types: **X, Y, Z**; **Plane** (parallel to the work plane, which can be defined here by **Trace** (2 points, X axis) or
  **Points** (≥3, best fit)); **True** (planes normal to a curve/edge tangent at points along picked curves).
  Plane/View buttons align the work plane/view to the marked section.
- Spacing: **Count** (evenly in the Min/Max box), **Increm.** (fixed step; round numbers snap the box), **Discrete** (list:
  Delete/Insert/Append; Graph.+ picks positions). Manual recommends Discrete for X/Y/Z groups so they reload correctly.
- Selection: All surfaces/scans, or a Set (Select +).
- **Symm:** also mirror the planes at y=0 (Y, Plane, True).
- **Arc Leng.:** show the length of each section line.
- **Dynamic section:** a plane you drag with LMB (up/down) shows its live section and its **distance from the origin** (X/Y/Z),
  from the work plane (Plane) or arc length (True); **MMB stores a section** at the current position; Point option starts it
  through a picked point; Increm. = drag step.
- **Curvature** on sections (curvature comb along the section lines): Invert, Auto (scale to computed min/max), Scaling
  with log thumb wheel; Inspect (hover read-out, Save/Hide/Show/Reset of inspected values); visibility of values.

**Parameter tab** (screenshot: Tolerance 0.001; Limitation Min/Max; 2D Projection off; Clipping Plane off; Display Offset
X 0.0 Y 0.0; Dynamic Line Width 1, Plane ✓; Rough Geometry Offset off 5.0, Both ✓, On Plane):
- Tolerance: a section point is kept if its distance to the chord of its neighbours exceeds this (controls comb density too).
- **2D Projection** (Plane/True): project 3D section lines into a main-axis view plane (classic body design).
- Section range: Min/Max (box around the objects), Manual (typed), 2 Points (picked).
- Dynamic: line width, show the plane.
- Clipping Plane: temporary section in the clipping plane.
- **Section Display Offset:** display X/Y/Z sections shifted on screen in x/y so they don't overlap (a "staggered" view).
- **Rough Geometry Offset:** offset the section lines by a material thickness (±), Both (keep originals), direction **On
  Plane** (normal projected into the section plane) or **Normal**.

### 10b. Distance (point to point) (`diag_e.24.46.html`)
Distance between any two picked positions; 1st/2nd Point can be re-picked; Multiple; Direction X / Y / Z / 3D (switchable
right after creation); 2D distance in the view or work plane.

### 10c. Dynamic Distance (curve–curve) (`diag_e.24.34`–`24.36`)
**What:** distance between two curves (object and reference; each may be several contiguous curves) at a **point
handle you slide along the object curve**, plus the overall min and max.
**Options** (screenshot: Gap 0.1): Gap (pieces closer than this count as one curve); read-out Distance / Maximum /
Minimum and X/Y/Z components (Model: 3D or other system via the context menu); OK re-reads geometry and recomputes.
**Handle context menu:** Edge Swap (swap object/reference), **Maximum / Minimum** (jump the handle to the max/min
position), **Reset** (restart min/max for the region you drag over next), **Save** (store the distance as a straight
line), **Optimal Distance + Deviation** (values within optimum ± deviation are shown **green**), Deviation system
Model/Plane/View.

### 10d. Deviation (curve/surface/scan vs. reference) (`diag_e.24.47`–`24.50`)
**What:** deviation of an object from a reference; points evenly spread over the object are projected onto the
reference (raw data: all points). Min and/or max (absolute) shown. Meant to stay on while modelling (e.g. against scan
data). Two display types:
- **Bar:** deviation **needles** (vectors) at the sample points, scaled.
- **Colour:** for patches/faces against patches/faces/scans: **colour-shaded deviation map**; shading must be off for the
  surface. Areas with no projection get the max value. With a sparse scan as reference, holes appear (points go scan →
  object).
**Options** (screenshot: Multiple off; Display All off; Count 10; Scaling 10.0; Range 0.0 … 1000.0; Projection Norm;
Display Type Bar; System Model; Min off, Max ✓; Direction 3D):
- Multiple; Display All (Bar: also show failed projections); Count (samples per direction in U and V; faces get extra edge
  points by display tolerance); Scaling (needle factor, 1 = 1:1); Region/Range (Bar: show only deviations within min–max;
  Colour: opens the tolerance window).
- Projection: Norm (object normal; if the object is a curve/point/scan and the reference a surface, the reference normal)
  or Plane (work-plane normal).
- Edge / Shading for the colour map; System Model/Plane/View with Direction X/Y/Z(Depth)/3D (component of the deviation;
  Plane/View project it into that plane).
- **Inspect:** hover read-out with Save/Hide/Show/Reset.
- **Tolerance window** (screenshot): a **5-value colour scale** from **blue (above +10.000)** through cyan/green (**0**) and
  yellow to **red (below −10.000)**, labels `> 10.000`, `5.000`, `0.000`, `-5.000`, `< -10.000`. You enter min and max; the
  three middle values are computed. Positive = along the surface normal. **Update:** after a run, set the range to the
  computed min/max; **Symmetric:** make it ± the largest absolute value. Rerun needed after changing the display tolerance.

### 10e. Min/Max (`diag_e.24.51.html`)
Minimum and/or maximum distance between two objects, using Count evenly spread points (U and V on surfaces); Direction X/Y/Z/3D;
Multiple. Note: the pick order changes the result (different sample points).

### 10f. Flat Region – disk deviation (`diag_e.24.31.html`, context)
Part of the Flat Region diagnosis: a disk (radius = half the ruler Length, default length 100 mm → 50 mm) is placed on
the surface at a picked point; colours on the disk: **red** = closer than Distance (default 0.1 mm), **green** = farther,
**blue** = no result (disk beyond the edge). The minimum-curvature direction is an arrow; the deviation at the arrow tip is
shown as a number. The disk centre and radius are draggable. **[inferred]** Useful pattern for a local "flatness" probe.

### 10g. Surface–Surface Intersection (`diag_e.24.59.html`)
Intersection curve(s) of any two objects (surfaces or scans) as a diagnosis line; Multiple; **Tolerance** (screenshot
0.001); optional **curvature comb along the intersection** (patches/faces only; radius r or 1/r as set in Preferences):
Invert, Auto Scale, Scaling (log thumb wheel), Count (points along the curve), Display Min/Max radius.

### 10h. Angle (`diag_e.24.57.html`)
Angle between two vectors; each vector is a surface **Normal** at a picked point, a curve/edge **Tangent** at a picked
point, or **2 Points**; the second can also be the **X, Y, Z or Depth axis** of Model / work Plane / View. The second
vector is moved to start at the first. System Model: 3D angle; Plane/View: both vectors projected into that plane first.
Multiple (screenshot: Tangent / Tangent, Model, Multiple off).

### 10i. Matching diagnosis (`diag_e.24.58.html`, `matching_diagnoses.pdf`)
**What:** continuity between two neighbouring patch/face edges or curve segments, or of an edge into the interior of a
patch/face (pick the patch as reference).
**Options** (screenshot: Count 25; Type Tangent ✓ with Graph ✓, Scaling 10.0; others off; Distance (Topo) 0.2; Min off,
Max ✓; Apply immediately off):
- Connecting Edge / Reference picks; **Topology** button: pick many objects, find all neighbour pairs within
  Distance (Topo) (checked at 3 points per edge) and diagnose every pair at once.
- Count: sample points along the edge. Type Position / Tangent (normal for surfaces) / Curvature (ratio of absolute
  curvatures) / Torsion-G3, each with **Graph** (needle plot along the edge) and its own **Scaling** (field + thumb wheel);
  Apply immediately (thumb wheel changes update at once). Min / Max labels.
- **Diagnosis groups:** list with global/individual on-off, Identify, New, Rename, Delete, All (like section groups).

**Formulas** (`matching_diagnoses.pdf`):
- Curves: Δ0 = ‖x − y‖; Δ1 = ∠(tˣ, tʸ); Δ2 = ‖κˣhˣ − κʸhʸ‖ / (|κˣ| + |κʸ|) = ‖ρˣhˣ − ρʸhʸ‖ / (|ρˣ| + |ρʸ|) (h = principal
  normal; a relative, dimensionless curvature-vector difference); Δ3 = ∠(ḋˣ, ḋʸ) where d = x + ρh is the **evolute-like
  offset curve** (curvature centre curve): G2 joins make these meet, G3 makes their tangents collinear;
  ḋ = (1 − (κ)²)ẋ + κ̇h + ‖ẋ‖κτb (depends on curvature derivative and torsion).
- Surfaces: evaluated at corresponding points along the linkage curve on the **plane normal sections across the edge**
  (largest deviation is perpendicular to the edge). Δ0 = ‖x − y‖; Δ1 = ∠(nˣ, nʸ); Δ2 = ‖κₙˣnˣ − κₙʸnʸ‖ / (|κₙˣ| + |κₙʸ|)
  with normal curvature κₙ = du²h_uu + 2du dv h_uv + dv²h_vv (h_rs = ⟨x_rs, n⟩); Δ3 = ∠(ḋˣ, ḋʸ) with
  ḋ = (1 − κₙ²)ẋ + κ̇ₙn and κ̇ₙ from third derivatives.
- Curve to surface: either against an iso-curve (as curve–curve) or against the **best-fitting surface curve**: Δ1 = 90° −
  ∠(tˣ, nʸ); Δ2 against the section of the surface with the curve's **osculating plane**; Δ3 = smallest angle allowed by the
  free third-derivative component (formula in the PDF).

**Ideas for diagnostics:** colour map with a 5-step blue–green–red legend, Update-to-min/max and Symmetric; needles
with Count/Scaling and "show failed projections"; hover Inspect with Save; min/max markers you can jump to; sliding
dynamic distance with optimum ± tolerance in green; section groups with labels, arc length, staggered display, saved-version
comparison, dynamic plane with MMB-to-store; curvature combs on sections and SSI curves; Topology mode that checks
every edge pair; the dimensionless Δ2 ratio and the G3 offset-curve angle as the continuity measures.

---

## Cross-cutting patterns worth copying

1. **Two-stage tools:** OK makes an editable temporary result (sliders, handles); exit commits. Plus "Edit selected"
   to reopen a stored fillet/flange with its parameters and refit it after inputs change (`38.06`, `38.08`).
2. **In-dialog diagnosis footer** on every creation/matching tool: G0–G3 deviations to each input, green/red against the
   tolerance, locations drawn in the viewport.
3. **Undo↔Redo slider** and **No Blend↔Blend slider** (continuous mix between before/after) in matching tools.
4. **Variants:** named option presets (15, 6 on buttons, hot-keyable).
5. **B/E value pairs** with Couple / Swap / ± icons (offset, flange depth/angle, variable radius).
6. **Approximation panel** with Exact/Smooth/Manual and Min/Fix/Max order and segment limits, shared by many tools.
7. **Alternative** button to cycle solutions (flange, global trim).
8. **Visibility of values** toggle (labels hidden behind shading or always on top).
9. **Auto Apply** in matching: re-run the match after every CV edit (live constraint).
