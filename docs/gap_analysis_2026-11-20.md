# Gap analysis: trim, align, offset, draft/flange, fillet, rail/profile, diagnostics (2026-11-20)

Scope: the ten tool groups below, compared between Alias 2027 and Surfcore. This is a reading of the code and of the
Alias reference files only. Nothing was run in Blender or Alias for this report, so every "works" below means "the
code does it", not "tested today". Where a smoke test or Rust test exists it is named.

Sources:
- Alias option defaults: `alias_ref/ui/tool_option_defaults.json` (keys `mo_<tool>_<option>`).
- Palette and option-box names: `alias_ref/ui/Menus.json`, `alias_ref/ui/menus_tree.txt`; tool tips: `alias_ref/ui/ToolClips.json` (ENU).
- Recorded Alias results: `alias_check/*_2027.md`. Status: `docs/alias-tool-catalogue.md`.
- Surfcore: `blender_addon/surfcore_surfacing/*.py`, `surfcore/src/*.rs`, `surfcore-py/src/lib.rs`, `dev/smoke_test.py`, `surfcore/tests/*.rs`.

Units in the Alias prefs: lengths are stored in cm. This is confirmed by the recorded results for Surface Fillet
(`mo_fillet_srf_radius = 1.0` is Alias' 10 mm), Curve/Surface Offset (`0.5` = 5 mm) and Draft (`mo_draft_height = 1.0`
= Length 10 mm). Below, lengths are given as stored with the mm value in brackets where the key is clearly a length.
Tolerance keys (`mo_tol_*`, `mo_taneval_*`) are given as stored; their unit is not confirmed.

Enum values (e.g. `mo_curve_trim_type = 1`) are stored as numbers; which menu entry a number means is only known
where the option window was read in Alias (noted in the text).

## Summary

| # | Tool | Parity | Top missing items |
|---|------|--------|-------------------|
| 1 | Curve & COS Trim | partial | history, COS stays COS (today the result loses its surface link), construction plane as cutter, trimmed surfaces as cutters, Project option |
| 2 | Align (curves) | missing in the UI | operator for curve to curve (core and bridge exist, unused), curve to surface edge, Curve Continuity check |
| 3 | Align (surfaces) | partial | automatic knot/degree matching, trimmed edges, curve-as-master, partial align, blending/rows options, interior isoparm |
| 4 | Trim / Untrim | partial | Divide, history, several surfaces per run, 3D trim (surface as cutter), Untrim "last stage" |
| 5 | Trim Convert | good on 4-sided single regions | Switch U/V, regions on surfaces with several regions or holes, edge-deviation display, history |
| 6 | Offsets | curve: partial; surface: partial; variable: partial | curve: COS offset, history, chains/Blend/Restore Connection; surface: keep trims, Both Sides, Explicit; variable: corner manipulators, waits for picks |
| 7 | Flange / Draft | Draft: good for the default; Fillet Flange: prototype | Draft: arbitrary pull vector, crown, double sided, trimmed edges, variable angle; Fillet Flange: section types, rebuild frame per station, trim, Alias defaults |
| 8 | Surface Fillet | good (the most complete tool here) | trimmed inputs as trimmed, Construction Type Chordal, Lead/Bias/Crown, flow control and clipping, V degree default 3, span rule on curved inputs |
| 9 | Rail / Profile | Rail: good for 1-2 gens; Profile: shape 0.26 mm off | Rail: boundary continuity, explicit control, >2 generation curves, sweep/transform options; Profile: Alias' frame rule, orientation and transition options |
| 10 | Diagnostics | thin | Deviation locators with comb/min/max that update, Curve Continuity, Angular Deviation, interactive Dynamic Section, trims respected by all distance checks, Alias' tolerances |

---

## 1. Curve & COS Trim

### (a) Alias
Palette: Curve Edit > Curve & COS Trim (`CurveTrim`, option box `CurveTrimControlBox`). Tool tip: "Trims or segments
curves and curves-on-surfaces at points that intersect with other curves, surfaces, or construction planes. Use the
in-canvas indicators to specify trim regions ... you can enable Create History, which then allows you to edit the
trim regions by modifying the original input curves."

Defaults (`mo_curve_trim_*`): `type = 1`, `segment = 0`, `project = 0`, `vector_name = ""`, `vector_presets = 3`,
`vector_refresh = 0`, `vector_save = 0`, `vector_create = 0`, `auto_update = 0`, `keep_originals = 1`,
`create_history = 1`, `create_metadata = 1`, `original_state = 0`.

The catalogue records the option window as Trim Type (Segment / Range), Keep Originals on; Project Curves with a
vector; history on by default.

### (b) Surfcore
- Operator `surfcore.curve_trim`, `blender_addon/surfcore_surfacing/curveedit.py:885`. Palette `palette.py:123`. Waits
  for picks (`prompts.py:39`).
- Options: Segment (off), Keep Originals (on), "Exact 3D intersections" (set from the view: perspective = 3D,
  orthographic = crossings as seen, like Alias).
- Picks: the first curve is trimmed; later curves or surfaces cut it. The kept piece is the one nearest the click
  point (`_pick_where`); without a click point the longest piece.
- Crossings: curve-curve by sampled segments plus Gauss-Newton (`curve_curve_hits`, `curveedit.py:1267`),
  curve-surface by sign changes along the curve (`curve_surface_hits`, `curveedit.py:1324`), cut by `split_many`
  (`curveedit.py:1407`).
- Missing compared with Alias:
  - Create History (Alias default on): no `sc_build` is written, so the trimmed curve does not follow the cutters.
  - Trim Type Range and the in-canvas region indicators.
  - Project (cut along a vector) and its vector presets.
  - Construction planes as cutters (`curve_plane_hits` exists at `curveedit.py:1354` but is used only by Curve Section).
  - Curves on surface: the result is made with `new_curve` (`curveedit.py:48`), which does not copy `sc_cos`, so a
    trimmed COS becomes a free 3D curve. COS-to-COS crossings are found in 3D/view space, not in (u, v).
  - Surfaces as cutters are treated as untrimmed (`curve_surface_hits` uses the natural surface).
  - Auto Update, Original State.
- Report: number of crossings and curves. No smoke test, no UI test recorded beyond the option window.

### (c) Core
No Rust trim function; the work is in Python. Uses bridge `curve_eval`, `curve_closest`, `curve_split`
(`surfcore/src/ops.rs:194`), `surface_closest` (`ops.rs:1061`), `surface_eval`. Limits: crossings are sampled at a
fixed density (`_samples`), so near-tangent crossings or two crossings inside one sample interval can be missed.

### (d) Priorities
1. Keep a trimmed COS a COS (copy `sc_cos` and cut its uv polyline at the same parameters).
2. History (`sc_build` on the curve, `update_curve_build` already exists for Combine Curves, `curveedit.py:1121`).
3. Construction plane as cutter; trimmed surfaces as cutters (ignore crossings outside the trim loops).
4. Project option with a vector; Range type and region indicators.
5. Smoke test against an Alias reference (none recorded yet).

---

## 2. Align for curves

### (a) Alias
Palette: Object Edit > Align (`Align`, option box `AlignControlBox`, the "nova" Align) and Align 2008 (`Align2008`,
`Align2008Controls`). Tool tip (Align): "Aligns a curve or surface edge to another curve, or surface edge as well as
aligning an edge to the interior of a surface ... positional, tangent, or G2 curvature continuity ... and it offers
G3 curvature continuity." Align 2008: "Aligns the endpoints/edges of curves and/or surfaces, or interior
isoparametric curves."

The Align option keys are shared by curves and surfaces; they are listed in full under section 3. Keys that matter
mostly for curves: `mo_align_nova_crv_srf_alignType = 0` (curve-to-surface align type), `mo_align_nova_continuity = 0`,
`mo_align_nova_enable_partial = 0`, `mo_align_nova_partial_auto_snap = 99.0`, `mo_align_nova_lock_G1_values = 0`,
`mo_align_nova_lock_G2_values = 0`, `mo_align_nova_create_history = 1`, `mo_align_nova_want_continuity_check = 1`.

Curve Continuity (Evaluate, `CurveContinuity`, no option box): "Checks the position, tangent, or curvature continuity
between curves, and displays a locator showing the deviation."

### (b) Surfcore
- No operator aligns one curve to another. `surfcore.align` (`__init__.py:1139`) polls for two surfaces
  (`__init__.py:1153`).
- Related tools that exist: Blend Curve / Freeform Curve Blend with G0-G3 ends (`blendedit.py`, `__init__.py:1020`),
  Project Tangent (curve end tangent into a surface's tangent plane, `curveedit.py:991`), Join/Attach
  (`curveedit.py:747`).
- Palette "Curve Continuity" (`palette.py:251`) starts `surfcore.check`, which also needs two surfaces, so curve
  continuity cannot be checked from the palette.

### (c) Core
- `surfcore/src/align.rs:160` `align_curve(master, master_end, slave, slave_end, opts)`: G0-G3 by the beta
  constraints, keeps the slave's tangent length (b1) and tangential components (b2, b3); `tangent_scale`, explicit
  `beta2`/`beta3`. Exposed in the bridge as `align_curve` (`surfcore-py/src/lib.rs:138`) but not called from Python.
- `surfcore/src/continuity.rs:112` `curve_joint` (gap, angle, curvature, G3 difference); bridge `curve_continuity`
  (`lib.rs:172`), used only for blend curve reports (`__init__.py:471`).
- Limits in `check_slave` (`align.rs:143`): the slave must be non-rational, clamped at the joint, degree >= k, and
  have at least k+1 CVs; with fewer than 2(k+1) CVs the far end moves too (reported as `far_end_affected`).
- Rust tests: `curve_align_reaches_each_level`, `curve_align_works_for_every_end_combination` (`surfcore/tests/align.rs`).

### (d) Priorities
1. Curve Align operator on the existing `align_curve`: pick slave near its end, then master; G0-G3; live history like
   the surface Align (`sc_align`).
2. Curve Continuity on `curve_continuity` (palette button with its own operator that accepts curves).
3. Curve to surface edge / curve to surface interior (needs a new core function: rows solved against surface
   derivatives across the edge; Project Tangent already does G1).
4. Rational slaves (arcs) and degree raise when the slave degree is below the continuity order (Alias'
   `degreeSync`).
5. Compare in Alias (no reference recorded).

---

## 3. Align for surfaces

### (a) Alias
All Align keys with their defaults:

- Nova Align (`mo_align_nova_*`): `SS_align0 = 2`, `SS_align1 = 2`, `SS_align_linked = 0`, `aSlider_G2_infer = 0`,
  `aSlider_G3_infer = 0`, `autoRecalc = 1`, `blending_decay = 1.0`, `blending_num_rows_modified = 0`, `continuity = 0`,
  `continuity_check_type = 0`, `create_history = 1`, `crv_srf_alignType = 0`, `diagnostic_feedback = 0`,
  `enable_blending = 0`, `enable_directional = 0`, `enable_overhang_tolerance = 0`, `enable_partial = 0`,
  `enable_position_influence = 1`, `lock_G1_values = 0`, `lock_G2_values = 0`, `lock_row0 = 0`,
  `partial_auto_snap = 99.0`, `project_vector_name = ""`, `project_vector_presets = 3`, `proxy_display = 0`,
  `slaveSrf_explicit = 1`, `slaveSrf_udeg = 3`, `slaveSrf_uspans = 1`, `slaveSrf_vdeg = 3`, `slaveSrf_vspans = 1`,
  `slave_influence_value = 0.0`, `slave_tangent_balance = 0`, `specify_continuity_check_type = 0`,
  `vector_constraint = 0`, `want_continuity_check = 1`.
- Align 2008 and shared (`mo_align_*`): `align_by_project = 0`, `align_mode = 1372`, `alignment_type = 0`,
  `alignment_type_end = 0`, `alignment_type_start = 0`, `alignmode_C0 = 1372`, `alignmode_G1 = 1372`,
  `alignmode_G2 = 1372`, `attach_hardness = 1`, `auto_recalc = 1`, `continuity = 1`, `continuity_check = 0`,
  `continuity_check_same = 1`, `continuity_check_type = 2`, `dirAlignPreset = 2`, `dirAlignVector = (0, 0, 1)`,
  `explicit_control = 0`, `history = 1`, `insert_at_param = 0`, `interp_int_from_ends = 0`,
  `interp_int_from_ends2 = 0`, `intersection_type = 0`, `keep_orig = 0`, `lock_position_row = 0`,
  `lock_tangent_row = 0`, `mod_type = 1376`, `modify_interior_allowed = 0`, `modify_type = 1`,
  `partial_joins = 0`, `se_controls = 0`, `skews_allowed = 0`, `snap_mode = 1372`, `tangent_scaling = 0`.
- Per item (`mo_align_item1_*` / `mo_align_item2_*`): `cv_rows_affected = 0 / 0`, `decay = 1.0 / 1.0`,
  `degreeSync = 0 / 0`, `g1_scale = 1.0 / 1.0`, `g1_scale_end = 1.0 / 1.0`, `g1_skew0 = 0.0 / 0.0`,
  `g1_skew1 = 0.0 / 0.0`, `g2_scale = 0.0 / 0.0`, `g2_scale_end = 0.0 / 0.0`, `g2_skew0 = 0.0 / 0.0`,
  `g2_skew1 = 0.0 / 0.0`, `num_manip = 0 / 2`.
- Hull/mesh variants (probably other align modes): `mo_align_hull_c0_tolerance = 0.1`, `hull_keep_orig = 0`,
  `hull_lock_u = 0`, `hull_lock_v = 0`, `hull_modify_mode = 1`, `hull_percentage = 100.0`;
  `mo_align_mesh_c0_tolerance = 0.1`, `mesh_keep_orig = 1`, `mesh_modify_mode = 1471`.
- VSR Align (`mo_surface_align_vsr_*`): `0..3_adapt = False`, `0..3_adopt = False`, `0..3_mode = 0`,
  `auto_update = False`, `clip = False`, `continuity_check = False`, `continuity_mode_modifier = 0`.

Which continuity `mo_align_nova_continuity = 0` stands for was not read in Alias.

### (b) Surfcore
- Operator `surfcore.align`, `__init__.py:1139`. Palette `palette.py:137`. Waits for picks: slave first, then master
  (`prompts.py:107`, master = active object).
- Options: Continuity G0/G1/G2/G3 (default G2), Master edge / Slave edge (Auto = closest pair of natural edges,
  `auto_edges`), Tangent scale (1.0 keeps the slave's tangent length), Keep live (history, default on).
- History: the slave keeps `sc_align` and is re-aligned whenever master or slave changes (`__init__.py:608-619`).
  Freeze removes it (`surfcore.unlink`, `__init__.py:1207`).
- Report: continuity level, gap, angle and curvature difference after the align (`check`, `__init__.py:362`), plus a
  note when the slave's far edge moved.
- Missing compared with Alias:
  - Automatic compatibility: the core refuses boundaries that differ in degree, knots or CV count
    (`align.rs:354-360`); Alias inserts knots / syncs degree itself (`degreeSync`, `insert_at_param`).
  - Align to a curve (curve as master), to a trimmed edge or COS, to a surface interior isoparm
    (`modify_interior_allowed`, Align 2008's interior isoparms).
  - Partial align (`enable_partial`, `partial_auto_snap`), directional/vector constraint and projection vector.
  - Blending into the slave (`enable_blending`, `blending_decay`, `blending_num_rows_modified`, per item
    `cv_rows_affected`, `decay`).
  - Separate G1/G2 scale and skew per end (`g1_scale`, `g1_skew0/1`, `g2_scale`, ...); Surfcore has one tangent
    scale and keeps the slave's tangential components.
  - Lock rows (`lock_row0`, `lock_position_row`, `lock_tangent_row`), Explicit slave degree/spans
    (`slaveSrf_explicit`, 3 x 3, 1 x 1).
  - Continuity check display in the view (`want_continuity_check = 1`); Surfcore reports text only.
  - Rational masters and slaves (`align.rs:340`, `align.rs:145`).
  - Symmetry Plane Align exists separately (`surfedit.py:1207`).
- No smoke test for Align. Catalogue marks it [x]; no Alias comparison recorded in `alias_check/`.

### (c) Core
`surfcore/src/align.rs:337` `align_surface`: column by column the first k+1 rows are solved from the master's
derivatives with common betas (least squares over all columns, `default_betas`, `align.rs:107`). Bridge
`align_surface` (`lib.rs:116`). Check: `continuity.rs:186` `surface_edge` (natural edges, sampled, closest point on
the other edge). Limits: non-rational only; same degree, knot vector and CV count along the joint; natural edges
only; the boundary may run reversed. Rust tests `surface_align_g2_and_g3_rows`,
`surface_align_handles_other_edges_and_reversed_boundaries`.

### (d) Priorities
1. Make boundaries compatible inside Align (degree raise and knot merge of the slave, as Alias does), instead of
   refusing.
2. Curve as master (surface edge to a free curve or COS) and trimmed edges.
3. Partial align and blending rows (`cv_rows_affected`, `decay`).
4. Per-end G1/G2 scale controls (the core already takes `beta2`/`beta3`; only `tangent_scale` is passed).
5. In-view continuity markers after Align; a smoke test; an Alias reference record.

---

## 4. Trim Surface and Untrim

### (a) Alias
Trim Surface (`Trim`, option box `TrimControlBox`): "Trims or splits surfaces using curves-on-surface, at the
intersection between surfaces, or by using cross sections." Untrim (`Untrim`, no option box): "Recovers the trimmed
part of a surface."

Defaults (`mo_trim_*`): `3d_trim = 0`, `3d_trim_type = 1`, `continuity_check_type = 0`, `default_trim_type = 1`,
`divide_history = 1`, `edit_stages = 0`, `extend = 0`, `extend_tol = 0.1` (1 mm), `extend_type = 1`,
`last_selectors = 0`, `limit_distance = 0`, `mouse_trim_mode = 0`, `msf = 1`, `negative_limit = 0.0`,
`pick_chain = 1`, `positive_limit = 0.0`, `project_history = 1`, `selector_length = 25`, `selector_line_width = 4`,
`show_diagnostics = 1`, `show_overlaps = 1`, `show_preview = 0`, `vector_name = ""`, `vector_presets = 3`,
`vector_refresh = 0`, `vector_save = 0`, `vector_create = 0`, `want_continuity_check = 0`,
`trim_project_use_normal = 0`. Related: `mo_tol_trim_crv_fit = 0.001`, `mo_disp_trim_cv = 0`,
`mo_proj_trim_create = 1`, `mo_proj_trim_enabled = 0`, `mo_proj_trim_match_original = 1`, `mo_proj_trim_mode = 1`.

Untrim (`mo_untrim_*`): `delete_cos_free = 0`, `delete_cos_history = 0`, `delete_cos_trim = 0`, `last_stage = 1`.

`default_trim_type` chooses between Alias' Keep / Discard / Divide; the number-to-name mapping was not read in Alias.

### (b) Surfcore
- `surfcore.trim`, `surfedit.py:364` (palette `palette.py:186`, Untrim `palette.py:187`, prompt `prompts.py:88`). Pick surfaces and curves,
  start Trim, click the piece to keep (Shift+click: discard). Free curves are projected along the surface normal
  (`cos_uv`, `surfedit.py:244`); COS use their stored uv polyline. Cut in uv by `trim_with_uv` (`surfedit.py:171`),
  `split_polygon` (`surfedit.py:125`); surfaces with several regions are handled region by region
  (`surfedit.py:207`). Open uv lines are extended by 2 % of the domain to reach the boundary (`_extend_line`).
- `surfcore.untrim`, `surfedit.py:437`: deletes all trim loops (back to the natural boundary). No options.
- Trim results feed the display, Mass Properties, IGES export (IGES 144), Trim Convert.
- Missing compared with Alias:
  - Divide (split into two trimmed surfaces) as a trim type.
  - Several surfaces in one run: the modal finishes after the first click (`surfedit.py:411`).
  - 3D trimming with surfaces as cutters (Alias "at the intersection between surfaces"); today Intersect must be run
    first.
  - Trim by cross sections; Project with a vector (`vector_*`), Limit distance.
  - Pick chain of trim curves (`pick_chain = 1`), Extend with a tolerance (`extend`, `extend_tol`), diagnostics for
    open/overlapping curves (`show_diagnostics`, `show_overlaps`), preview.
  - History: a trimmed surface does not re-trim when its COS or the curve moves (`divide_history`,
    `project_history`). Only fillets, Panel Gap and Tubular Offset re-trim their inputs (`retrim_inputs`,
    `surftools.py:504`).
  - Options window: Trim has no properties and runs from `invoke`, so the redo panel cannot re-run it.
  - Untrim: only "all"; Alias' default `last_stage = 1` undoes only the last trim stage; COS deletion options.
- Limits in the uv cut: a curve that crosses the region boundary more than twice uses only the first and last hit
  (`split_polygon`); closed curves become holes or the kept region.
- No smoke test for Trim or Untrim (they are used indirectly by fillet and Tubular Offset tests).

### (c) Core
No Rust trim. Python polygon code in uv; projection by `ops::project_curve` (`ops.rs:836`), closest point
`ops::surface_closest` (`ops.rs:1061`). Trim loops are stored in `sc_trim` as uv polylines (not NURBS trim curves),
fitted later for IGES export.

### (d) Priorities
1. Trim several surfaces per run (keep the modal running until Enter, one click per surface/region).
2. Divide.
3. 3D trim: pick two surface sets; intersect, then cut both (core `intersect_surfaces` exists).
4. History for trims (store the trim inputs; re-cut on change, as `retrim_inputs` does for fillets).
5. Untrim Last Stage (keep a stack of trim loops).
6. Robust region cut for curves crossing the boundary more than twice; pick chain; diagnostics.

---

## 5. Trim Convert

### (a) Alias
`TrimConvert`, option box `TrimConvertControlBox`: "Trims a surface and converts a four-sided trimmed surface into an
untrimmed natural surface."

Defaults (`mo_trim_convert_*`): `3d_trim = 0`, `3d_trim_type = 1`, `auto_recalc = 0`, `create_metadata = 1`,
`default_trim_type = 1`, `direction = 0` (Switch U/V), `edge_deviations = 0`, `extend = 0`, `extend_tol = 0.1`,
`extend_type = 1`, `keep_originals = 1`, `mouse_trim_mode = 0`, `selector_length = 25`, `show_diagnostics = 1`,
`show_overlaps = 1`, `show_preview = 0`, `surface_deviation = 0`, `udegree = 3`, `uspans = 5`, `vdegree = 3`,
`vspans = 5`, `vector_create = 0`, `vector_name = ""`, `vector_presets = 3`, `vector_refresh = 0`,
`vector_save = 0`.

Recorded (`alias_check/TRIM_CONVERT_2027.md`): on the pick Alias replaces the degree/spans fields with the
original's; isoparm regions become the exact sub-surface; other four-sided regions keep the original's structure
and Alias does not add spans; three-sided regions fail with "Trimmed region does not have 4 edges. Trim convert
failed."

### (b) Surfcore
- `surfcore.trim_convert`, `surfedit.py:630` (palette `palette.py:188`, prompt `prompts.py:90`).
- Options: Original structure (on), Auto spans (off; Surfcore extra), Degree U/V 3/3, Spans U/V 5/5, Keep originals
  (on), Shrink other regions (off; Surfcore extra).
- Method (`trim_convert_surface`, `surfedit.py:562`): isoparm rectangle -> exact sub-surface by splitting; otherwise
  four corners by the sharpest turns (>= 30 degrees, `_loop_corners`), a Coons map in uv, a 41 x 41 grid, a grid
  fit with the original's degrees and spans. Largest deviation reported; Alias' failure message for non-four-sided
  regions.
- Checked in Alias (two cases identical to 4 decimals); catalogue [x].
- Missing compared with Alias:
  - Switch U/V (`direction`).
  - Extend, 3D Trimming and the trim-type options (Alias' Trim Convert can trim and convert in one go).
  - Show Edge Deviations / Surface Deviation as in-view display (Surfcore reports the number only).
  - Only surfaces with exactly one loop (`surfedit.py:661`): a surface with a hole or with several regions (e.g.
    after Tubular Offset Automatic) is reported as not four-sided.
  - Corners with less than a 30-degree turn (smooth four-sided regions) are not found.
  - History / Auto Update.
- No smoke test.

### (c) Core
Python only; uses bridge `surface_split` (`ops.rs:554`), `surface_eval`, `surface_fit_grid`
(`ops::fit_surface_params`, `ops.rs:607`). Limit: grid fit (41 x 41 samples), so the boundary is matched only at the
samples; exact only for isoparm regions.

### (d) Priorities
1. Smoke test with the recorded Alias cases.
2. Pick one region of a multi-region surface (click inside it) instead of refusing.
3. Switch U/V.
4. Corner detection with a lower threshold or user corners.
5. Edge deviation display.

---

## 6. Offsets: Curve & COS Offset, Surface Offset, Variable Surface Offset, Object Edit > Offset

### (a) Alias
Curve & COS Offset (`CurveOffsetTool`, `CurveOffsetToolControlBox`): "Creates an offset curve with the specified
distance from the original curve. The distance of a Curve-on-Surface offset is measured on the surface. For each
selected curve chain, a vector handle is displayed ..."

`mo_curve_offset_*`: `auto_recalc = 1`, `blend = 1`, `blend_continuity = 1`, `both = 0`, `chain_selection = 0`,
`check_curvature = 0`, `connection = 1`, `create_metadata = 1`, `degree_definition = 1`, `deviation_tolerance = 0.0`,
`fix_degree = 3`, `fix_spans = 1`, `flow_control_start = 0`, `flow_control_end = 0`, `history = 1`,
`keep_continuity = 0`, `loop_cutting = 0`, `max_continuity = 1`, `max_spans = 1`, `merging = 0`, `min_degree = 2`,
`mode = 0`, `offset = 0.5` (5 mm), `short_edge_tolerance = 0.01` (0.1 mm), `show_deviation = 0`,
`span_definition = 1`, `vector_create = 0`, `vector_name = ""`, `vector_presets = 7`, `vector_refresh = 0`,
`vector_save = 0`. Shared: `mo_offset_arc_radius = 0.0`, `mo_offset_connect_breaks = 1`,
`mo_offset_cos_distance_domain = 2215`, `mo_offset_loop_cutting = 1`, `mo_offset_plane = 2218`,
`mo_offset_subdiv = 5.0`.

Recorded window (`alias_check/OFFSET_2027.md`): Offset Mode Automatic (CV Offset, Explicit, Original), Offset Distance
5 mm, Flip Offset, Offset Measure Arc Length; More Options: Deviation Tolerance 0.1, Min. Span Length 0.1, Both Sides
off, Attach off, Restore Connection on, Cut Curve Loops off, Blend on (G1).

Surface Offset (`SurfaceOffsetTool`, `SurfaceOffsetToolControlBox`): "... For each selected surface composite, a vector
handle is displayed ..." `mo_surface_offset_*`: `auto_recalc = 1`, `both = 0`, `check_continuity = 0`,
`create_metadata = 1`, `create_trim = 1`, `degree_definition = 1`, `deviation_tolerance = 0.0`, `edge_accuracy = 0`,
`face_cropping = 1`, `fix_degree_u = 3`, `fix_degree_v = 3`, `fix_spans_u = 1`, `fix_spans_v = 1`, `history = 1`,
`interlink = 0`, `keep_continuity = 0`, `max_continuity = 1`, `max_spans = 1`, `min_degree = 2`, `mode = 0`,
`offset = 0.5` (5 mm), `process_cos = 1`, `short_edge_tolerance = 0.01`, `show_deviation = 0`,
`span_definition = 1`.

Variable Surface Offset (`VariableSurfaceOffset`): "... customizable distances at each corner ... Use the
manipulators at each corner ..." `mo_variable_surface_offset_*`: `auto_recalc = 1`, `create_metadata = 1`,
`history = 1`, `offset00 = 0.5`, `offset10 = 0.5`, `offset11 = 0.5`, `offset01 = 0.5` (5 mm each).

Object Edit > Offset (`OffsetHistory`, `OffsetHistoryControlBox`): "Every point on the copy is a specific distance from
the corresponding point on the original." `mo_ch_offset_*`: `create_metadata = 1`, `curve_break = 1`,
`curve_cutting_radius = 0.0`, `curve_loop_cutting = 1`, `distance = 0.1` (1 mm), `max_spans_factor = 1.0`,
`normal_mode = 0`, `offset_autorecalc = 1`, `offset_control = 1`, `offset_copy_cos = 1`, `offset_history = 1`,
`plane = 1`.

### (b) Surfcore
- Curve offset: `surfcore.curve_offset`, `curveedit.py:460` (palette `palette.py:80` and Object Edit Offset
  `palette.py:139`; prompt `prompts.py:24`). Options: Offset Distance 5 mm, Flip Offset, Both Sides, Deviation
  Tolerance 0.1 mm. Fit: `offset_fit` (`curveedit.py:394`): exact offset sampled at the original's parameters,
  original knots, spans doubled until within tolerance, one parameter correction. Checked in Alias on two curves
  (same degree and spans; CVs within 0.2 mm). Report: spans and deviation. Smoke test `t_rebuild_planarize_offset`.
  Missing: COS offset (distance on the surface), history (Alias on), modes CV Offset / Explicit / Original, Min. Span
  Length, chain selection and the chain options (Blend, Restore Connection, Cut Curve Loops, Attach), Offset Measure,
  flow control, offset plane choice (Surfcore uses the best-fit plane, else the view), vector handle. Unclamped curves
  fall back to the old Rust fit (`ops.rs:343`).
- Surface offset: `surfcore.surface_offset`, `surftools.py:1627` (palette Surfaces > Surface Offset and Object Edit
  Offset; prompt `prompts.py:84`). Options: Offset Distance 5 mm, Flip Offset, Deviation Tolerance 0.1 mm (Alias'
  stored surface tolerance is 0.0, the 0.1 mm comes from the curve window). Fit: `surface_offset_fit`
  (`surftools.py:71`): original degrees and knots, edges fitted first with exact corners, then the inside, spans
  doubled in the direction that helps. History (`OFFSET` spec, `surftools.py:195`). Checked in Alias on a ruled skin
  (within 0.03 mm when kept 1 x 1; Surfcore refines further because it checks the whole surface). Smoke test
  `t_surface_offset`.
  Missing: Create Trim (the offset of a trimmed surface comes out untrimmed: `_compute` returns no loops for
  `OFFSET`), Process COS, Both Sides, Explicit degree/spans (`fix_*`), Interlink (shared edges between offsets of a
  composite), Face Cropping, Keep Continuity, Show Deviation, the vector handle, several surfaces as one composite.
- Variable offset: `surfcore.variable_offset`, `surftools.py:1649` (palette `palette.py:179`). Options: four corner
  distances (5 mm each, as Alias), tolerance. Bilinear distance law, same fit as Surface Offset; history
  (`VAROFFSET`). Smoke test `t_variable_offset`. Missing: corner manipulators; it is not in `prompts.NEEDS`, so it
  does not wait for picks; Flip; trims; not compared in Alias.
- Object Edit > Offset: dispatches to the curve or surface offset. Alias' own defaults for this tool (distance 1 mm,
  copy COS, curve break, loop cutting) are not used; Surfcore uses the 5 mm of the other windows.

### (c) Core
- `ops.rs:343` `curve_offset` (planar offset, fitted with twice the spans; only the fallback now). The tolerance-driven
  fit is Python (`curveedit.offset_fit`).
- `ops.rs:637` `surface_offset` (refit with twice the spans, degree at least 3) is used only for surfaces built before
  v0.33. The current fit is Python (`surftools.surface_offset_fit`).
- Limits: curve offset is planar only; no self-intersection or loop cutting; surface offset does not handle
  degenerate normals (poles) or self-intersecting offsets; deviation is checked at mid-sample points only.

### (d) Priorities
1. Surface Offset keeps the input's trim (map the uv loops; Alias default `create_trim = 1`).
2. Curve offset history (`sc_build` on the curve) and COS offset (offset in uv with geodesic-like distance, result a
   COS).
3. Both Sides for surfaces; Explicit degree/spans for both.
4. Chains: offset a picked chain as one, with Blend / Restore Connection.
5. Variable offset: wait for picks; corner manipulators (or at least Flip and picking the corner order shown in the
   view).

---

## 7. Fillet Flange and Multi-Surface Draft

### (a) Alias
Multi-Surface Draft (`MSDraft`, `MSDraftControlBox`): "extrudes flange surfaces from curves or surface edges in a
chosen direction, optionally adding a draft angle and a crown shape."

`mo_draft_*`: `angle_calc = 0`, `auto_recalc = 0`, `continuity_check = 0`, `create_history = 1`,
`create_metadata = 1`, `crown_absolute_value = 0.0`, `crown_bias = 0.0`, `crown_flip = 0`, `crown_mode = 0`,
`crown_proportional_value = 0.0`, `crown_shape = 1.0`, `crown_type = 1`, `degree = 5`, `double_sided = 0`,
`draft_angle = 0.0`, `exact_spans = 1`, `explicit_control = 0`, `fitting_method = 0`, `flange_angle = 0.0`,
`flange_from_curve = 0`, `flip = 0`, `from_curve_mode = 0`, `height = 1.0` (Length 10 mm), `hybrid_infl = 0.0`,
`inter_continuity_check = 0`, `intersect_flanges = 0`, `length_mode = 0`, `max_spans = 100`, `miter_mode = 1`,
`modify_range = 0`, `orient_vect_create = 0`, `orient_vect_name = ""`, `orient_vect_presets = 2`,
`orient_vect_refresh = 0`, `orient_vect_save = 0`, `orient_vector = (0, 0, 1)`, `orientation_vector = 0`,
`pick_COS = 1`, `pick_chain = 0`, `pick_curve = 1`, `pick_isoParam = 1`, `pick_trimEdge = 1`,
`pull_vect_create = 0`, `pull_vect_name = ""`, `pull_vect_presets = 2`, `pull_vect_refresh = 0`,
`pull_vect_save = 0`, `pull_vector = (0, 0, 1)`, `radial_orient = 0`, `radial_refit = 1`, `range_end = 1.0`,
`range_start = 0.0`, `segmentation = 0`, `single_span = 0`, `single_surface = 0`, `surface_type = 1`,
`tangent_angle_maximum = 30.0`, `to_surface = 0`, `type = 0`, `vDegree = 1`, `variable_param = 0`.
Display: `mo_disp_draftprop_dirvec = 0`, `parting_line = 1`, `tesselation = 0`, `ucutlength = 0.0`,
`usampsperspan = 3`, `vsampsperspan = 3`.

Recorded window (`alias_check/DRAFT_2027.md`): Type Draft, Draft Angle 0, Length 10, Angle Calculation 3D Rotation,
Length Mode Default, Crown Mode Off, To Surface / Radial / Double Sided / Intersect Flanges off, pull +Z.

Fillet Flange (`FilletFlange`, `FilletFlangeControlBox`): "maintains the selected boundary of the input surfaces as
the specification for the finished component. A rolled-edge fillet surface is then built to match this boundary,
and optionally a flange added. The input can be an edge, curve-on-surface, boundary edge, or iso-parametric line."

`mo_fillet_flange_*`: `auto_recalc = 0`, `auto_trim = 0`, `center_radius = 0.5` (5 mm), `continuity_check = 0`,
`create_flange = 1`, `create_history = 1`, `create_metadata = 1`, `degree = 5`, `draft_angle = 0.0`,
`explicit_control = 0`, `ext_degree = 5`, `ext_distance = 1.0` (10 mm), `ext_explicit_control = 0`,
`ext_max_spans = 100`, `ext_type = 0`, `extend_end = 0`, `extend_start = 0`, `flange_angle = 0.0`, `flip = 0`,
`form_factor = 0.5`, `form_factor_version = 2014`, `inter_continuity_check = 0`, `max_spans = 100`,
`parameter_type = 1`, `parting_line_angle = 0.0`, `partline_vector_create = 0`, `partline_vector_name = ""`,
`partline_vector_presets = 2`, `partline_vector_refresh = 0`, `partline_vector_save = 0`, `pick_chain = 0`,
`pull_vect_create = 0`, `pull_vect_name = ""`, `pull_vect_presets = 2`, `pull_vect_save = 0`, `radius = 1.0`
(10 mm), `range = 0`, `range_end = 1.0`, `range_start = 0.0`, `section_type = 10`, `shift_method = 1`,
`short_edge_tol = 0.001`, `show_wall = 0`, `single_span = 0`, `surface_type = 1`, `sweep_angle = 90.0`,
`v_degree = 5`, `variable_param = 0`, `wall_flip = 0`, `wall_type = 1`.

### (b) Surfcore
- Draft: `surfcore.draft`, `surftools.py:878` (palette `palette.py:171`, prompt `prompts.py:81`; also takes picked
  natural edges, `EDGE_TOOLS`). Options: Pull direction X/Y/Z (Z), Draft angle 0, Length 10 mm, Flip side. History
  (`DRAFT` spec). Checked in Alias: angle 0 identical, angle 10 within 0.001 mm (catalogue). Smoke test
  `t_rail_draft`, Rust tests `draft_matches_alias_2027`, `draft_and_flange`.
  Missing: arbitrary pull vector (only axes; no vector presets/manipulator), Type other than Draft, Crown (all
  crown options), Double Sided, To Surface, Radial, Intersect Flanges / Miter, Angle Calculation and Length Mode
  options, Explicit control (degree 5, V degree 1, max spans), Single Surface / Segmentation, variable angle along
  (`variable_param`, range), trimmed edges and isoparms as input (natural edges only, `edges.py:4`), chain pick.
- Fillet Flange: palette "Fillet Flange" starts `surfcore.flange`, `surftools.py:921` (prompt `prompts.py:75`).
  Options: Angle 90, Length 50 mm, Fillet radius 0 (0 = plain flange; > 0 = arc then flange), Flip side. History
  (`FLANGE` / `FFLANGE`). Catalogue marks it [p] (prototype). Defaults differ from Alias (radius 10 mm, centre
  radius 5 mm, flange length 10 mm, sweep 90, flange angle 0).
  Missing: section types (G1 Tangent with centre radius and form factor, circular; `section_type = 10` not read in
  Alias), sweep angle, draft angle / parting line angle and vectors, wall type / wall flip / show wall, extension type
  and degree, extend start/end, range, auto trim, explicit degrees, trimmed edges / isoparms as input. Not compared in
  Alias. Tube Flange (`surfcore.tube_flange`) is a separate tool and was checked in Alias.
- Plain flange (`build::flange`) is a ruled surface at an angle to the tangent plane, fitted with twice the curve's
  spans (not the curve's own structure as the draft does).

### (c) Core
- `build.rs:373` `draft` uses `ruled_keep` (`build.rs:345`): the curve's own degree and knots along, degree 1 across,
  far edge interpolated at Greville parameters; rational curves fall back to the fitted `ruled_from`. Direction
  `pull*cos + (pull x tangent)*sin`; the remaining 0.0008 mm difference to Alias is unexplained (DRAFT_2027.md).
- `build.rs:384` `flange`: `ruled_from` (`build.rs:317`), degree >= 3 and twice the spans, re-fitted; surface normal
  by projecting each sample (`project_uv`).
- Fillet Flange is assembled in Python (`_fillet_flange`, `surftools.py:275`): the arc frame is taken only at the
  curve's start point, then the arc+line profile is swept with `rail1_alias` (rotation-minimizing frame). On a curved
  surface or a curved line the section is therefore not tangent to the surface along the whole curve. The arc is
  degree 6 (`arc_three_points(..., 6, 1)`).

### (d) Priorities
1. Fillet Flange rebuilt properly: section per station from the surface normal along the curve (like Tube Flange /
   Panel Gap do), G1 Tangent section with Alias' centre radius 5 mm / form 0.5 / radius 10 mm defaults, flange
   extension 10 mm, then compare in Alias.
2. Draft: arbitrary pull vector (view, construction vector, typed), Double Sided, trimmed edges as input.
3. Draft crown and variable angle (range manipulators).
4. Plain flange keeping the curve's structure (`ruled_keep` instead of `ruled_from`).

---

## 8. Surface Fillet

### (a) Alias
`SurfaceFillet`, `FilletSrfControlBox`: "Builds a fillet surface between two sets of surfaces. These can be
automatically trimmed to create a continuous flow of surfaces."

`mo_fillet_srf_*`: `auto_recalc = 0`, `bias = 0`, `bias_factor = 0.0`, `center_radius = 0.5` (5 mm),
`central_K_radius = 0.5`, `central_K_ratio = 0.5`, `chord_distance = 1.0` (10 mm), `chordal_type = 1`,
`constr_method = 0` (Construction Type Radius), `continuity_check = 0`, `couple_form_and_range_factor = 1`,
`create_history = 1`, `create_metadata = 1`, `crown_absolute_value = 0.0`, `crown_bias = 0.0`, `crown_flip = 0`,
`crown_mode = 0`, `crown_proportional_value = 0.0`, `crown_shape = 1.0`, `curvature_comb = 0`,
`curvature_in_bias = 0`, `curvature_toggle = 0`, `end_edge_flow = 9`, `explicit_control = 0`, `form_factor = 0.5`,
`form_factor_version = 2014`, `interior_flow = 9`, `is_G3_curvature = 0`, `knee_ratio = 1.0`,
`lead_in_factor = 1.0`, `lead_radius = 1.0`, `lead_type = 1`, `max_num_spans = 100`, `minimum_radius = 3.14`,
`num_uniform_spans = 1`, `parameter_type = 1`, `primary_clip = 0`, `primary_clip_end = 1.0`,
`primary_clip_start = 0.0`, `radius = 1.0` (10 mm), `radius_type = 0`, `range_factor = 1.0`,
`secondary_clip = 0`, `secondary_clip_end = 1.0`, `secondary_clip_start = 0.0`, `short_edge_tol = 0.001`,
`single_span = 0`, `single_span_V = 0`, `start_edge_flow = 9`, `surface_type = 1`, `three_segments = 0`,
`trim_type = 2`, `u_degree = 5`, `uniform_spans = 0`, `use_central_K = 0`, `use_minimum_radius = 0`,
`v_degree = 3`, `variable_mode = 0`.

Older fillet keys (probably the legacy tool): `mo_fillet_autopos = 0`, `mo_fillet_bias = 0.5`,
`mo_fillet_inter_continuity_check = 0`, `mo_fillet_inter_tangent_angle_maximum = 90.0`, `mo_fillet_pos = 1`,
`mo_fillet_radius = 10000`, `mo_fillet_tolrnc = 10`, `mo_fillet_trim = 0`.

Recorded window (`alias_check/FILLET_2027.md`): Construction Type Radius, Section Type G1 Tangent, Specify Center
radius, Center Radius 5, Form Factor 0.5, Flow Control Auto/Auto/Auto, Surface Type Multiple surfaces; G1 Circular
radius 10; both inputs trimmed.

### (b) Surfcore
- `surfcore.surface_fillet`, `surftools.py:1026` (palette `palette.py:160`). Own modal: set 1, Enter, set 2, Enter
  (set 1 outlined); two surfaces picked before the start build at once.
- Options: Section Type G1 Tangent (default) / G1 Circular / G2 Curvature / G3 Curvature; Specify Center Radius /
  Radius; Center Radius 5 mm; Form Factor 0.5; Radius 10 mm; Variable (off) with Start / End / Mid Radius, Mid
  Position, More Points (typed list); Surface Type Single / Multiple (default) / Bezier; Explicit Control with U
  Degree 5, V Degree 5, Uniform Spans, Spans 1, Maximum Spans 100; Flip side A / B; Trim (on).
- History: `FILLET` / `FILLETSET` spec; the inputs are re-trimmed from their pre-fillet loops at the new contacts
  (`retrim_inputs`, `surftools.py:504`).
- Paths: one surface per side with G1 Circular / G1 Tangent (Center) and no explicit control uses the path checked in
  Alias (`make_fillet`, `surftools.py:1338`); everything else goes through `make_fillet_sets` (`surftools.py:1284`).
- Checked in Alias: G1 Circular and G1 Tangent structure and contacts (FILLET_2027.md); G2/G3 CV rule taken from the
  Symmetric Fillet comparison. Smoke tests: `t_variable_fillet*`, `t_fillet_retrim`, `t_fillet_sets`; Rust tests
  `fillet_structure_matches_alias_2027`, `g1_tangent_fillet_matches_alias_2027`,
  `g2_and_g3_are_curvature_continuous_on_a_curved_floor`, `several_surfaces_per_side_...`. UI-tested for the
  options window and Variable.
- Missing compared with Alias:
  - Construction Type Chordal (`constr_method`, `chordal_type`, `chord_distance` 10 mm).
  - Lead (`lead_type`, `lead_radius`, `lead_in_factor`), Bias (`bias`, `bias_factor`, `curvature_in_bias`),
    Crown, Three Segments / knee ratio, Central K (`use_central_K`, ratio, radius), Minimum Radius,
    `range_factor` / `couple_form_and_range_factor`.
  - Flow Control (start edge / end edge / interior flow, all "9" = Auto in Alias); Surfcore always runs out to the
    edges (Auto-like).
  - Clipping (primary / secondary clip ranges).
  - Trim Type choices (Alias `trim_type = 2`; Surfcore has on/off only; curves-on-surface-only mode missing).
  - V Degree default: Alias 3, Surfcore 5 (raised to the section's degree anyway; only matters under Explicit
    Control).
  - Single Span (U / V) switches; Parameter Type.
  - Curvature comb and continuity check display.
  - Variable radius: G1 Circular only and one surface per side (`surftools.py:1217`); radius points are typed, not
    clicked along the fillet.
  - Span count on curved inputs: Alias used 2 spans along, Surfcore 1 (open item in FILLET_2027.md).
  - Specify for G2/G3 not compared in Alias.

### (c) Core
- `build.rs:401` `fillet` / `fillet_tol` / `fillet_spans` (rolling ball on inputs extended by 2r, cut where the
  contacts leave the originals), `build.rs:459` `fillet_g1_tangent` (Alias' G1 Tangent table, `g1_tangent_shape`
  `build.rs:427`, measured at three form factors and interpolated), `build.rs:589` `Section` (Circular, Fixed,
  Curvature m=2/3), `build.rs:843` / `build.rs:875` variable radius, `fillet_sets.rs:157` `fillet_sets`.
- Bridge: `surface_fillet` (`lib.rs:618`), `surface_fillet_variable` (`lib.rs:632`), `surface_fillet_sets`
  (`lib.rs:646`).
- Limits visible in the code:
  - Trims are ignored by the core: `outside` (`build.rs:500`) tests only the natural parameter domain, so on a
    trimmed input the ball may roll on the trimmed-away part and the fillet runs to the natural edges, not the trim
    edges.
  - G1 Tangent shape is an interpolated table, not Alias' rule ("Alias' exact rule is not known", `build.rs:426`).
  - Default fit tolerance 0.001 x radius (`FilletOptions.tol = 0`).

### (d) Priorities
1. Trimmed inputs: limit the contacts to the trim loops (needed for real parts after a first fillet).
2. Span rule on curved inputs (compare more cases in Alias).
3. V Degree default 3 under Explicit Control; Trim Type choices.
4. Construction Type Chordal; Lead; Bias.
5. Variable radius for G1 Tangent and sets; click radius points along the fillet.
6. Flow control and clipping options.

---

## 9. Rail Surface and Profile

### (a) Alias
Rail Surface (`Birail_I`, `RailControls`): "Create a surface by calculating the area swept out by a generation curve
moving along one or more rail curves. You can use one generation curve or blend between two or more generation
curves."

`mo_rail_*`: `achieved_continuity_check = 1`, `auto_recalc = 1`, `blend = 1`, `blend_value = 0.5`,
`boundary_labels = 1`, `colinear_gen1 = 0`, `colinear_genL = 0`, `colinear_isoparms = 0`, `colinear_path1 = 0`,
`colinear_path2 = 0`, `cont_max_iter = 10`, `contegc = 0`, `contepc = 0`, `continuity_check = 0`, `contsgc = 0`,
`contspc = 0`, `create_metadata = 1`, `crvseg = 0`, `degreeSync = 0`, `explicitSpansGen = 1`,
`explicitSpansPath = 1`, `explicit_control = 0`, `explicit_max_iter = 0`, `fixedcrv = 1`, `gen1_pivot = 0.0`,
`gen1_segment_end = 0.0`, `gen1_segment_start = 0.0`, `gen2_pivot = 0.0`, `gen2_segment_end = 0.0`,
`gen2_segment_start = 0.0`, `gencrvs = 1`, `history = 1`, `insert_at_midpoint = 0`, `path1_segment_end = 0.0`,
`path1_segment_start = 0.0`, `path2_segment_end = 0.0`, `path2_segment_start = 0.0`, `path_pivot1 = 0.0`,
`path_pivot2 = 0.0`, `pathcrvs = 2`, `pivots = 0`, `rebuild_gen1 = 0`, `rebuild_genI = 0`, `rebuild_genL = 0`,
`rebuild_path1 = 0`, `rebuild_path2 = 0`, `rotate_xform = 0.0`, `scale_xform = 1.0`, `space1_pivot = (0, 0, 0)`,
`space2_pivot = (0, 0, 0)`, `srfDegreeGen = 3`, `srfDegreePath = 3`, `surfeval = 0`, `sweepmode = 1`,
`swproj = 0`, `transform = 0`, `view_vector = (1, 0, 0)`, `xsec_show_previous = 0`. Also
`mp_railsrf_com = Birail_I`, `mp_railsrf_command = Birail_I`.

Recorded (`alias_check/RAIL_2027.md`): defaults 1 generation curve, 2 rails, Sweep Mode Natural, Sweep Pivot Closest,
Fixed Curve Rail, Transform Control Scale. `contsgc/contegc/contspc/contepc` are the continuity choices for the start
and end generation and path boundaries (all 0 = position).

Profile (`Profile`, `ProfileControlBox`): "sweeping one or more profiles along a rail path composed of one or more path
curves that must be tangent continuous. Additional control can be used to maintain the profiles relative to the
coordinate system, the path normal, or defined vectors."

`mo_profile_*`: `auto_recalc = 0`, `continuity_check = 0`, `create_history = 1`, `create_metadata = 1`,
`deviation_check = 0`, `explicit_control = 0`, `frame_name = ""`, `frame_presets = 2`, `frame_refresh = 0`,
`frame_save = 0`, `frame_travel = 2`, `max_num_spans = 100`, `modify_range = 0`, `orientation = 3`, `param = 0.0`,
`pick_chain = 1`, `plane_name = ""`, `plane_presets = 2`, `plane_refresh = 0`, `plane_save = 0`, `preview = 0`,
`preview_param = 0.0`, `profile_orientation = 5`, `range_end = 1.0`, `range_start = 0.0`, `rebuild = 0`,
`scaling = 0`, `short_edge_tol = 0.001`, `single_span = 0`, `surface_location = 1`, `surface_type = 1`,
`target = 1`, `target_end = 1.0`, `target_start = 0.0`, `touch_line_type = 0`, `transition_type = 1`,
`u_degree = 5`, `use_point = 0`, `v_degree = 5`.

Recorded (`alias_check/PROFILE_2027.md`): Profile orientation Natural, Frame travel Radial, Transition type Global,
Surface type Multiple surfaces, Chain Select on.

### (b) Surfcore
- Rail: `surfcore.rail`, `surftools.py:835` (palette `palette.py:153`, prompt `prompts.py:58`). Options: Generation
  curves 1-2, End scale (1 rail). The number of rails follows from the picks (at most 2; `cs[:profiles+2]`), while
  Alias' default is 2 rails. History (`RAIL` spec). Checked in Alias: 1 and 2 rails identical to 4 decimals.
  Smoke test `t_rail_draft`; Rust tests `rail1_matches_alias_2027`, `rail2_structure_matches_alias_2027`.
  Missing: continuity at the boundaries (G1/G2 to the surfaces whose edges are used as generation curves or rails,
  `contsgc/contegc/contspc/contepc`), surface edges as inputs, Explicit Control (degree 3 / spans per direction),
  Rebuild of inputs, more than two generation curves, Sweep Mode / Pivot / Transform Control (Scale, Rotate, No
  Scale), blend value between two generation curves, curve segments (`crvseg`, segment ranges), degree sync,
  continuity check display. Rational rails are not compared in Alias.
- Profile: `surfcore.profile`, `surftools.py:814` (palette `palette.py:155`, prompt `prompts.py:61`). Option: number of
  profile curves (the first picks; the rest is the path). Profiles and path are joined into chains, swept with
  `rail1_alias`, then split into one surface per profile curve and path curve (`_profile_piece`, `surftools.py:325`).
  History (`PROFILE`). Shape within 0.26 mm of Alias on the recorded test (box top 141.9975 vs 142.2564).
  Missing: Alias' section placement ("Frame travel Radial"), Profile orientation choices (`profile_orientation`,
  `orientation`, frame / plane vectors), Transition type, Scaling, Surface Type Single, Explicit Control (U/V degree 5,
  spans), Rebuild, Target / range options, Touch line, continuity and deviation checks. No smoke test.

### (c) Core
- `build.rs:119` `rail1_alias` (rotation-minimizing frame, sections at the rail's Greville parameters, rail knots;
  rational rails fall back to the fitted `rail1`, `build.rs:90`).
- `build.rs:174` `rail2_alias` (frame along the chord, up direction blended from the two rails' tangents; needs both
  rails non-rational with the same degree and knots, and 1-2 profiles, else falls back to `rail2`, `build.rs:250`,
  which fits with twice the spans).
- Bridge `surface_rail1` / `surface_rail2` (`lib.rs:593`, `lib.rs:597`).
- Limits: no boundary continuity anywhere in the core; at most two generation curves; rails with different knots
  give a fitted (not exact) structure.

### (d) Priorities
1. Rail boundary continuity G1/G2 to neighbouring surfaces (most-used Alias option after the defaults; the Align
   core can supply the row solve).
2. Surface edges (natural and trimmed) as generation curves and rails.
3. Profile: find Alias' Radial frame rule (more recorded cases); a smoke test.
4. Explicit Control for both tools; Rail with 3+ generation curves.
5. Rail transform/pivot options.

---

## 10. Diagnostics: Deviation, Deviation Map, Sections, Intersect, angles and continuity

### (a) Alias
Palette Locators: Distance, Angle, Radius, Diameter, Arc Length, Closest Point, Deviation (`Deviation`), Curve to Curve
(`MinMaxDeviation`, `MinMaxDeviationControlBox`), Surface to Surface (`MinMaxDevSrfSrf`), Curve to Surface
(`MinMaxDevCrvSrf`), Mesh to Surface (`MinMaxDevMeshSrf`), Object to Plane (`MeasureToPlane`), Angular Deviation
(`AngularDeviation`, `AngularDeviationControlBox`); Curve Curvature, Gap Check (`GapCheck`, `GapCheckControlBox`).
Evaluate: Surface Continuity (`SurfaceContinuity`), Curve Continuity (`CurveContinuity`), Highlights, Curvature,
Dynamic Section (`DynamicCrossSection`, `DynamicCrossSectionControlBox`), Min/Max Curvature, Mass Properties, Check
Model, Deviation Map (`DeviationMap`, `DeviationMapControlBox`). Surface Edit: Intersect (`Intersect`, no option box).
Windows: Cross Section Editor (`CrossSectionManager`), Deviation Table.

Tool tips: Deviation "the deviation between two curves"; Curve to Curve / Surface to Surface / Curve to Surface
"a locator showing ... the minimum, maximum, and mean. It also displays a deviation comb"; Deviation Map "deviation
... between a set of meshes and a set of NURBS surfaces as a colored error map ... also between two sets of surfaces,
or two sets of meshes"; Dynamic Section "dragging a plane through the model ... a series of parallel planes with a
distance between them specified by Step Size"; Intersect "curves-on-surface at the intersections between existing
surfaces and subdivision objects"; Surface Continuity "positional, tangent plane, and curvature continuity between
and inside surfaces"; Curve Continuity "... displays a locator showing the deviation"; Angle locator "the angle
between three points"; Angular Deviation "Checks for G1 (tangent) continuity between surfaces, regardless of whether
or not positional continuity has been achieved"; Gap Check "the gap between two sets of surfaces ... guide curve and a
radius".

Defaults:
- Deviation locators (`mo_deviation_*`): `create_range_manips = 1`, `crvcrv_fixed_plane = 1`, `crvcrv_show_comb = 1`,
  `crvcrv_show_max = 1`, `crvcrv_show_mean = 1`, `crvcrv_show_min = 1`, `crvcrv_chain_select = 0`,
  `crvcrv_connect = 0`, `chain_cont_type = 0`, `crvsrf_show_comb = 1`, `crvsrf_show_max = 1`,
  `crvsrf_show_mean = 0`, `crvsrf_show_min = 1`, `srfsrf_show_comb = 1`, `srfsrf_show_max = 1`,
  `srfsrf_show_mean = 0`, `srfsrf_show_min = 1`, `meshsrf_show_comb = 1`, `meshsrf_show_max = 1`,
  `meshsrf_show_min = 1`, `min_comb_step = 0.02`, `start_range = 0.0`, `end_range = 1.0`.
  Object to Plane (`mo_measure_to_plane_*`): `selection_type = 7`, `show_comb = 1`, `show_max = 1`,
  `show_mean = 1`, `show_min = 1`; `mo_measure_type = 1521`.
- Deviation Map (`mo_dev_*`): `acceptable_distance = 0.1` (1 mm), `ramp_distance = 1.0` (10 mm),
  `identical_ramp = 0`, `use_bands = 0`, `tool_type = 0`. Deviation Table bands (`mo_devtable_*`):
  `C0BandStart = 0.0`, `C0BandEnd = 1e15`, `G1BandStart = 0.0`, `G1BandEnd = 90.0`, `G2BandStart = 0.0`,
  `G2BandEnd = 1.0`. Scan-related: `mo_cmm_devacceptdist = 0.1`, `mo_cmm_devrampdist = 1.0`,
  `mo_livescan_devacceptdist = 0.1`, `mo_livescan_devrampdist = 1.0`.
- Dynamic Section (`mo_dyn_xsec_*`): `clip_offset = 10.0`, `curva_draw_scale = 1.0`, `curva_sample_count = 50`,
  `history = 0`, `number = 0`, `rotate = (0, 0, 0)`, `step = 1.0` (10 mm), `translate = (0, 0, 0)`,
  `use_clip_offset = 0`, `visual_clip = 0`, `visual_clip_capping = 1`, `visual_clip_history = 0`,
  `visual_flip = 0`.
- Cross Section Editor (`mo_xsection_*`): `apply_active = 1`, `apply_global = 0`, `auto_range = 1`,
  `auto_range_x/y/z = 1`, `axis_buttons = Buttons`, `axis_discrete_location = 0.0`, `center_x/y/z = 0.0`,
  `create_section_data = 1`, `curvature_x/y/z = 0`, `end = (10, 10, 10)`, `end_x/y/z = 500.0`,
  `event_curvature_x/y/z = -1`, `event_x/y/z = -1`, `group_auto_range = 1`, `group_end = (500, 500, 500)`,
  `group_group_name = My XSections`, `group_lockCurvature = 0`, `group_numCurvatureSamples = 20`,
  `group_start = (-500, -500, -500)`, `group_step = (10, 10, 10)`, `group_store_as_default = 0`,
  `group_usePicked = 1`, `group_use_x/y/z = 1`, `history = 1`, `merge_sections = 1`, `parallel_mode = 1`,
  `pick_chain = 0`, `polyline = 1`, `promote_tol = 0.01`, `promote_type = 0`, `radial_sections = 10`,
  `rebuild = 0`, `section_data_tol = 0.01`, `sort_sections = 1`, `start = (-10, -10, -10)`,
  `start_x/y/z = -500.0`, `step = (1, 1, 1)`, `step_x/y/z = 10.0`, `type = 0`, `update_axis = -1`,
  `update_value = 0`, `usage_x/y/z = 1`, `variable_step = 0`. Also `mo_planarXSec_mirror_planes = 0`,
  `mo_planarXSec_num_planes = 1`, `mo_planarXSec_step = 10.0`, `mo_radXSec_chain = 0`,
  `mo_radXSec_num_planes = 10`, `mo_refXSec_num_planes = 0`; legacy `mo_section_*` (x/y/z on, spacing 1.0, offset
  0.0, colors 1), `mo_sections = 8`.
- Surface / Curve Continuity (`mo_taneval_*`): `checkpoints = 10`, `continuity_angle = 0.1`,
  `crv_cont_display = 4`, `curvature_check = 1`, `init_c_scale = 5.0`, `init_scale = 10.0`,
  `init_t_scale = 10.0`, `locator_persistance = 1`, `locator_simple = 0`, `ovlptol = 0.01`. Global tolerances
  (`mo_tol_*`): `ang_unit = 650`, `checkpoints = 5`, `continuity_angle = 0.1`, `continuity_gap = 0.01`,
  `cos_gap = 0.1`, `crv_fit = 0.01`, `curvature = 0.1`, `lin_unit = 667`, `maxsurfspans = 100`,
  `topological_G0 = 0.02`, `topological_G1 = 30.0`, `topological_G2 = 1.0`, `trim_crv_fit = 0.001`,
  `vertex = 0.01`. Also `mo_cont_startu/endu/startv/endv = 1822`, `mo_contact_continuity_angle_tolerance = 0.0`.
- Angular Deviation (`mo_angular_dev_*`): `arc_length = 1.0`, `auto_scale = 1`, `chain_select = 0`,
  `comb_scale = 1.0`, `num_per_span = 20`, `show_comb = 1`, `show_edge_labels = 1`, `show_max_labels = 1`,
  `spacing_type = 1`.
- Gap Check (`mo_gap_check_*`): `check_range = 1.0`, `num_sections = 10`, `tol_g0 = 0.01`, `tol_g1 = 0.001745`
  (0.1 degree in radians), `want_min = True`, `want_max = True`, `want_chain_pick = False`, `want_clip = False`,
  `clip_start = 0.0`, `clip_end = 1.0`, `want_srf_chain_pick = True`.
- Curve curvature display (`mo_crvcurva_*`): `auto_range = 0`, `auto_scale = 1`, `enable_radius_threshold = 0`,
  `max_radius_threshold = 10000.0`, `max_range = 1.0`, `min_radius_threshold = 0.3`, `min_range = 0.0`,
  `modify_range = 1`.
- Intersect: no `mo_` keys found and no option box in Menus.json. Angle locator: no keys.

### (b) Surfcore
- Deviation: `surfcore.deviation`, `evaluate.py:128`; all four palette entries Deviation / Curve to Curve / Surface to
  Surface / Curve to Surface start it (`palette.py:240-243`); prompt `prompts.py:114`. Samples the first object
  (30 x 30 on a surface's natural domain, `curve_polyline(.., 30)` on a curve, `evaluate.py:93`), measures the closest
  distance to the second (`evaluate.py:110`), reports max and mean and puts the 3D cursor at the max. Missing: min,
  comb, a locator that stays and updates, range manipulators, fixed plane for curve-curve, chain select, mm in the
  report (it prints scene units without a unit), trims (both sides untrimmed), symmetric measurement (one direction
  only), Mesh to Surface, Object to Plane. No options window (`bl_options = {'REGISTER'}` only, no properties).
- Deviation Map: `surfcore.deviation_map`, `evaluate.py:153` (prompt `prompts.py:111`). Colours the first surface's
  display mesh (trimmed tessellation) by the distance to the second surface (untrimmed closest point): green within
  the tolerance (1 mm, the same as Alias' acceptable distance), then a red ramp up to 3 x tolerance (Alias ramps to
  the separate ramp distance, 10 mm). Switches every 3D view to vertex colours. Missing: sets of surfaces, meshes as
  reference or target, ramp distance, bands, signed distance, a legend, mm in the report, a way to switch it off.
- Dynamic Section: `surfcore.dynamic_section`, `evaluate.py:41` (palette `palette.py:255`, prompt `prompts.py:110`).
  Options: Axis X/Y/Z, Sections 10, Search grid 24. Cuts the picked surfaces with evenly spaced axis planes across
  their CV box and keeps degree-1 section curves in a "Sections" collection (replaced on each run). Missing: dragging
  the plane, Step Size (10 mm), arbitrary orientation (translate/rotate), curvature combs on the sections, visual
  clip, trims (sections run over trimmed-away parts), meshes, the Cross Section Editor (axis/planar/radial/reference
  sections, promote). Curve Section and Sort Sections exist separately.
- Intersect: `surfcore.intersect`, `surfedit.py:338` (palette `palette.py:184`, prompt `prompts.py:87`). Option:
  Search grid 32. For every pair of picked surfaces, COS on both surfaces (`_make_cos`, uv kept exactly, 3D curve
  fitted within the position tolerance). Smoke test `t_intersect`; Rust test `project_and_intersect`. Missing:
  trims (natural surfaces are intersected), history, subdivision objects; small loops and tangential contacts below
  the grid size can be missed.
- Surface Continuity: palette starts `surfcore.check`, `__init__.py:1189`. Two surfaces, master active, the closest
  pair of natural edges; reports level, gap, angle and curvature difference as text (also in the panel via
  `sc_report`). Tolerances: Surfcore position 0.01 mm, tangent 0.01 degree, curvature 0.5 % (`__init__.py:1353-1356`)
  against Alias' continuity angle 0.1 degree. Missing: in-view markers at the check points (Alias: `checkpoints = 10`,
  coloured icons, persistent locators), several surfaces at once, trimmed edges, continuity inside a surface (Alias
  checks "between and inside surfaces"), no options window. Check Model (`evaluate.py:192`) does use trimmed edges
  (`face_contacts`) and lists gaps and tangent breaks above 1 degree.
- Curve Continuity: palette starts `surfcore.check`, which needs two surfaces, so it does not work on curves. The core
  function exists (`continuity.rs:112`, bridge `curve_continuity`).
- Gap Check: palette starts `surfcore.check` as well; Alias' Gap Check (two surface sets, guide curve, radius,
  sections, min/max comb) is not built.
- Angle: Angle locator (`measure.py:62`, tool `measure.py:228`): click three points (corner second) with snapping;
  the locator stays and shows degrees; Move Locator re-measures. Same idea as Alias. Not attached to geometry.
- Angular Deviation (G1 angle along an edge, comb, labels): not built; the nearest is Check Model's tangent break list.
- Curvature combs and zebra (`scene.surfcore_combs`, `scene.surfcore_zebra`, `__init__.py:915`) exist as toggles.

### (c) Core
- `ops.rs:1061` `surface_closest` and the bridge `curve_closest`: natural surfaces only.
- `ops.rs:863` `intersect_surfaces`: both surfaces tessellated on a (steps+1)^2 grid, triangle-triangle segments
  chained, every point refined onto both surfaces by alternating projections, chains split at seams/poles
  (since v0.67.0). Natural domains only.
- `continuity.rs:186` `surface_edge` (natural edges, sampled), `continuity.rs:112` `curve_joint`;
  `adjacency.rs:77` `face_contacts` (trimmed boundaries, used by Pick Chain and Check Model).
- No core function for a deviation comb, signed distance or section curvature.

### (d) Priorities
1. Curve Continuity operator on `curve_continuity` (two curves, ends picked), and make the palette's Surface
   Continuity accept picks the Alias way (any edge pair, trimmed edges via `face_contacts`).
2. Deviation locators: Curve to Curve, Curve to Surface, Surface to Surface with min/max/mean, comb and a locator
   object that re-measures on change (the locator system in `measure.py` already re-measures on Move Locator);
   report in mm.
3. Respect trims in closest-point checks, Deviation Map, Dynamic Section and Intersect (clip by the uv loops).
4. Continuity markers in the view (coloured icons at check points, Alias' 0.1 degree default) and Angular Deviation.
5. Dynamic Section as an interactive plane with Step Size and curvature combs; Deviation Map with ramp distance and
   legend.
6. Gap Check (two sets, guide curve, radius).

---

## Cross-cutting findings

- **Trims are ignored in the Rust core.** Fillet (`build.rs:500`), intersect, closest point, curve-surface crossings
  and sections all work on the natural surface. Only `face_contacts` and Python's uv polygon code know trims. This
  limits Surface Fillet, Intersect, Curve Trim, Dynamic Section and every deviation check on real (trimmed) parts.
- **History gaps:** Curve & COS Trim, Trim Surface, Curve Offset, Intersect, Trim Convert have no history; Alias has
  history on for all of them except Trim Convert (`auto_recalc = 0`).
- **Waiting for picks:** `surfcore.variable_offset` and `surfcore.check` are not in `prompts.NEEDS`, so they do not
  wait for picks; `surfcore.trim` and `surfcore.untrim` have no options window that re-runs them.
- **Tolerances differ from Alias:** Surfcore's tangent tolerance 0.01 degree is ten times stricter than Alias' 0.1
  degree (`mo_tol_continuity_angle`, `mo_taneval_continuity_angle`).
- **Reports in scene units:** Deviation and Deviation Map print raw scene-unit numbers; most other tools report mm.
- **No smoke tests** for Curve Trim, Align, Trim, Untrim, Trim Convert, Profile, Deviation, Deviation Map, Dynamic
  Section or the continuity check (checked by searching `dev/smoke_test.py`).
- **Unused core:** `align_curve` and `curve_continuity` are in the bridge but have no operator.

## What was and was not checked for this report

Read: the files and lines cited above, the option defaults, Menus.json entries, the English tool tips and the
`alias_check` records for offset, trim convert, draft, rail, profile and fillet. Not done: no run in Blender, no
comparison in Alias, no reading of Alias' option windows beyond what `alias_check` already records. The meaning of
numeric enum defaults (e.g. `mo_align_nova_continuity = 0`, `mo_fillet_flange_section_type = 10`,
`mo_trim_default_trim_type = 1`) was not confirmed in Alias.
