# Surfcore tool status

Every tool of the Alias-style palette and the foundations, 255 in all, as of **v0.297.0**. Generated from the status markers in [the tool catalogue](alias-tool-catalogue.md) by `dev/board_data.py` for every release; do not edit by hand.

![status of all tools](status/summary.svg)

| Scale | Meaning | Tools |
|---|---|---|
| 🟢 | Built and checked | 127 |
| 🟩 | Prototype, smoke-tested | 68 |
| 🟨 | Built, not in the catalogue | 0 |
| 🟧 | Partly built | 59 |
| 🟥 | Not built | 1 |

126 tools are compared with Alias 2027 (the reference data is in [alias_check](../alias_check)).

Groups: [Foundations](#foundations) · [Pick](#pick) · [Transform](#transform) · [Curves](#curves) · [Keypoint Curves](#keypoint-curves) · [Blend Curves](#blend-curves) · [Curve Edit](#curve-edit) · [Object Edit](#object-edit) · [Surfaces](#surfaces) · [Surface Edit](#surface-edit) · [Mesh](#mesh) · [Construction](#construction) · [Locators](#locators) · [Evaluate](#evaluate)

## Foundations

![Foundations](status/foundations.svg)

<details><summary>Notes</summary>

| | Tool | Version | Alias | Note |
|---|---|---|---|---|
| 🟢 | Snapping as in Alias | 0.7.0 |  | Snapping as in Alias, in v0.7.0: Alt = grid, Ctrl = point, Ctrl+Alt = curve. |
| 🟢 | Typed points | 0.7.0 |  | Typed points, in v0.7.0. Tab opens the input. "x y z" is absolute; "r dx dy dz" is relative to the last point. |
| 🟢 | Status-bar prompts | 0.17.0 |  | Prompt line in the status bar (v0.17.0). |
| 🟢 | Options window re-runs the tool | 0.18.1 |  | Options window at the bottom left changes the result (v0.18.1; tested through the UI for Extrude, Surface Fillet, Round, Draft). |
| 🟢 | Option boxes | 0.89.0 |  | Option boxes (v0.89.0, user request): every palette tool with options has an empty circle to the right of its name, as Alias' option box. It opens the tool's options before the tool starts; Go keeps them for later starts in this session (length options in units.py's memory in ... |
| 🟢 | Controls ON/OFF |  |  | Controls ON/OFF for curves and surfaces. |
| 🟢 | Box pick follows the pick mode | 0.89.1 |  | Box pick follows the pick mode (v0.89.1, user report). Alias 2027, checked: with Pick Component set to Curves only, a box over a line lying on a surface picks only the line; with Pick Object (or Component with every type on) the surface behind is picked too, even when the box ... |
| 🟧 | IGES import | 0.12.0 |  | IGES import, in v0.12.0. Tested on a generated test part; a real engineering file is still needed. |
| 🟢 | Structured IGES import | 0.90.0 | [STRUCTURED_IGES_2027.md](../alias_check/STRUCTURED_IGES_2027.md) | Structured IGES import (v0.90.0; checked in Alias, alias_check/STRUCTURED_IGES_2027.md). The structure follows Alias: |
| 🟢 | Parity with the IGES add-on | 0.95.0 |  | Import / export on a par with the separate Surfcore IGES add-on (v0.95.0, user request; cadio.py, iges_write.py, iges_info.py, blender_nurbs.py taken from that add-on): |
| 🟥 | Direct .wire import |  |  | Direct .wire import: not built. Alias ships Autodesk's OpenModel SDK (ODS/Common/include, libalias_api), which can read .wire files. The Learning Edition stamps its files "LearningEdition" and limits export to .wire. Wait for the user to check the licence before building ... |
| 🟩 | STEP import | 0.14.0 |  | STEP import (v0.14.0): B-spline, plane, cylinder and cone faces with edge loops. Spheres, tori and swept surfaces are skipped; colours are not read. |
| 🟢 | Trimmed IGES export | 0.19.2 |  | Trimmed surfaces in our own IGES export (v0.19.2): IGES 144 with parameter-space trim curves; Alias 2027 reads them trimmed (alias_check/roundtrip). |
| 🟢 | Units | 0.18.7 |  | Units (v0.18.6): files are in mm like Alias. Export writes mm using the scene's Unit Scale (1 Blender unit = 1000 x Unit Scale mm: 1000 mm in a default scene, 1 mm with Unit Scale 0.001). Import converts the file's unit (IGES flags 1-11 and named units, STEP SI prefixes, ... |
| 🟧 | Speed on large models | 0.172.0 |  | Speed on large models: 14 faces take 0.2 s. Measured 2026-12-08 (v0.169.0, synthetic scene of 1500 bicubic surfaces): building takes about 7 ms per surface (cage + display); moving one surface costs 0.05 s per depsgraph update, of which Surfcore's handler is 0.017 s ... |
| 🟢 | Degree under the mouse |  |  | Degree under the mouse: keys 1–9. |
| 🟢 | Security | 0.89.0 |  | Security (v0.89.0): malformed STEP/IGES files give an error instead of crashing Blender (depth limits for entity references and nesting, counts checked before allocating, no panics on short records or non-ASCII bytes, panics caught in the bridge); the native module is loaded ... |
| 🟩 | Floating Tool Options | 0.122.0 |  | The options of the last Surfcore tool float in a compact window of their own; changing one re-runs the tool; Trim Control shows there while Trim Surface runs. UI-tested on Surface Offset, Align, Rebuild Surface and Trim Surface. |
| 🟩 | Palette icons and groups | 0.121.0 |  | A line icon for every palette tool and tab, each of Alias' sub-groups in a box, Palette columns setting. Smoke test: every entry has its icon. |

</details>

## Pick

![Pick](status/pick.svg)

<details><summary>Notes</summary>

| | Tool | Version | Alias | Note |
|---|---|---|---|---|
| 🟢 | Nothing | 0.124.0 | [PICK_2027.md](../alias_check/PICK_2027.md) | Pick Mask (v0.124.0, alias_check/PICK_2027.md): Pick Component with Alias' option box (types, Surface Types Multi Span / Single Span / Trimmed / All; defaults all on and All), Pick Locator (Measurement / Deviation / Others), Face, Cloud, All Objects/Lights, Pick by Shader, ... |
| 🟢 | Object | 0.124.0 | [PICK_2027.md](../alias_check/PICK_2027.md) | Pick Mask (v0.124.0, alias_check/PICK_2027.md): Pick Component with Alias' option box (types, Surface Types Multi Span / Single Span / Trimmed / All; defaults all on and All), Pick Locator (Measurement / Deviation / Others), Face, Cloud, All Objects/Lights, Pick by Shader, ... |
| 🟢 | Component | 0.124.0 | [PICK_2027.md](../alias_check/PICK_2027.md) | Pick Mask (v0.124.0, alias_check/PICK_2027.md): Pick Component with Alias' option box (types, Surface Types Multi Span / Single Span / Trimmed / All; defaults all on and All), Pick Locator (Measurement / Deviation / Others), Face, Cloud, All Objects/Lights, Pick by Shader, ... |
| 🟢 | Template | 0.124.0 | [PICK_2027.md](../alias_check/PICK_2027.md) | Pick Mask (v0.124.0, alias_check/PICK_2027.md): Pick Component with Alias' option box (types, Surface Types Multi Span / Single Span / Trimmed / All; defaults all on and All), Pick Locator (Measurement / Deviation / Others), Face, Cloud, All Objects/Lights, Pick by Shader, ... |
| 🟩 | Selection Set | 0.49.0 |  | Selection Set (v0.49.0): save the pick under a name, pick / add / delete saved sets. Not compared with Alias. |
| 🟩 | Pick Reference | 0.143.0 |  | Pick Reference (v0.142.0, options v0.143.0, picking.py; Alias' tool clip: "pick or unpick entities that are part of a reference file. Reference objects cannot be selected ... using any other Pick tool"; option box from Alias' prefs: Curves, Surfaces, Shells, Meshes, all on, ... |
| 🟧 | Edit Point | 0.188.0 | [EDIT_POINT_2027.md](../alias_check/EDIT_POINT_2027.md) | Edit Point (v0.41.0): a tool that drags the edit points of curves; the curve passes through the new point, the other edit points and the knots stay. v0.188.0 (alias_check/EDIT_POINT_2027.md): cubic curves with simple knots as Alias (edit points interpolated again, circle end ... |
| 🟢 | CV | 0.124.0 | [PICK_2027.md](../alias_check/PICK_2027.md) | Pick Mask (v0.124.0, alias_check/PICK_2027.md): Pick Component with Alias' option box (types, Surface Types Multi Span / Single Span / Trimmed / All; defaults all on and All), Pick Locator (Measurement / Deviation / Others), Face, Cloud, All Objects/Lights, Pick by Shader, ... |
| 🟢 | Hull | 0.124.0 | [PICK_2027.md](../alias_check/PICK_2027.md) | Pick Mask (v0.124.0, alias_check/PICK_2027.md): Pick Component with Alias' option box (types, Surface Types Multi Span / Single Span / Trimmed / All; defaults all on and All), Pick Locator (Measurement / Deviation / Others), Face, Cloud, All Objects/Lights, Pick by Shader, ... |
| 🟧 | Blend Point | 0.30.0 |  | Blend Curve Edit (v0.30.0): workspace tool; click a blend curve, drag its blend points along their curves (the blend leaves the curve there), Shift+drag for the shape (tangent scale), keys 0-3 for G0-G3 at the active point, Enter. Keeps history. Not compared with Alias' edit ... |
| 🟢 | Edge | 0.124.0 | [PICK_2027.md](../alias_check/PICK_2027.md) | Pick Mask (v0.124.0, alias_check/PICK_2027.md): Pick Component with Alias' option box (types, Surface Types Multi Span / Single Span / Trimmed / All; defaults all on and All), Pick Locator (Measurement / Deviation / Others), Face, Cloud, All Objects/Lights, Pick by Shader, ... |
| 🟢 | Face | 0.124.0 | [PICK_2027.md](../alias_check/PICK_2027.md) | Pick Mask (v0.124.0, alias_check/PICK_2027.md): Pick Component with Alias' option box (types, Surface Types Multi Span / Single Span / Trimmed / All; defaults all on and All), Pick Locator (Measurement / Deviation / Others), Face, Cloud, All Objects/Lights, Pick by Shader, ... |
| 🟢 | Face Loop | 0.124.0 | [PICK_2027.md](../alias_check/PICK_2027.md) | Pick Mask (v0.124.0, alias_check/PICK_2027.md): Pick Component with Alias' option box (types, Surface Types Multi Span / Single Span / Trimmed / All; defaults all on and All), Pick Locator (Measurement / Deviation / Others), Face, Cloud, All Objects/Lights, Pick by Shader, ... |
| 🟩 | Subdiv | 0.145.0 |  | Pick > Subdiv, Subdiv Edge Loop, Subdiv Loop From Edge (v0.145.0, subdivpick.py; Alias' tool clips: Subdiv "Picks or unpicks subdivision objects", Subdiv Edge Loop "Picks or unpicks subdivision edge loops", Subdiv Loop From Edge "the edge loop of a pre-selected subdivision ... |
| 🟩 | Subdiv Edge Loop | 0.145.0 |  | Pick > Subdiv, Subdiv Edge Loop, Subdiv Loop From Edge (v0.145.0, subdivpick.py; Alias' tool clips: Subdiv "Picks or unpicks subdivision objects", Subdiv Edge Loop "Picks or unpicks subdivision edge loops", Subdiv Loop From Edge "the edge loop of a pre-selected subdivision ... |
| 🟩 | Subdiv Loop From Edge | 0.145.0 |  | Pick > Subdiv, Subdiv Edge Loop, Subdiv Loop From Edge (v0.145.0, subdivpick.py; Alias' tool clips: Subdiv "Picks or unpicks subdivision objects", Subdiv Edge Loop "Picks or unpicks subdivision edge loops", Subdiv Loop From Edge "the edge loop of a pre-selected subdivision ... |
| 🟢 | Curve on Surface | 0.124.0 | [PICK_2027.md](../alias_check/PICK_2027.md) | Pick Mask (v0.124.0, alias_check/PICK_2027.md): Pick Component with Alias' option box (types, Surface Types Multi Span / Single Span / Trimmed / All; defaults all on and All), Pick Locator (Measurement / Deviation / Others), Face, Cloud, All Objects/Lights, Pick by Shader, ... |
| 🟢 | Cloud | 0.124.0 | [PICK_2027.md](../alias_check/PICK_2027.md) | Pick Mask (v0.124.0, alias_check/PICK_2027.md): Pick Component with Alias' option box (types, Surface Types Multi Span / Single Span / Trimmed / All; defaults all on and All), Pick Locator (Measurement / Deviation / Others), Face, Cloud, All Objects/Lights, Pick by Shader, ... |
| 🟢 | All Objects/Lights | 0.124.0 | [PICK_2027.md](../alias_check/PICK_2027.md) | Pick Mask (v0.124.0, alias_check/PICK_2027.md): Pick Component with Alias' option box (types, Surface Types Multi Span / Single Span / Trimmed / All; defaults all on and All), Pick Locator (Measurement / Deviation / Others), Face, Cloud, All Objects/Lights, Pick by Shader, ... |
| 🟢 | Pick by Shader | 0.124.0 | [PICK_2027.md](../alias_check/PICK_2027.md) | Pick Mask (v0.124.0, alias_check/PICK_2027.md): Pick Component with Alias' option box (types, Surface Types Multi Span / Single Span / Trimmed / All; defaults all on and All), Pick Locator (Measurement / Deviation / Others), Face, Cloud, All Objects/Lights, Pick by Shader, ... |
| 🟢 | Pick by Layer | 0.124.0 | [PICK_2027.md](../alias_check/PICK_2027.md) | Pick Mask (v0.124.0, alias_check/PICK_2027.md): Pick Component with Alias' option box (types, Surface Types Multi Span / Single Span / Trimmed / All; defaults all on and All), Pick Locator (Measurement / Deviation / Others), Face, Cloud, All Objects/Lights, Pick by Shader, ... |
| 🟢 | Curves | 0.124.0 | [PICK_2027.md](../alias_check/PICK_2027.md) | Pick Mask (v0.124.0, alias_check/PICK_2027.md): Pick Component with Alias' option box (types, Surface Types Multi Span / Single Span / Trimmed / All; defaults all on and All), Pick Locator (Measurement / Deviation / Others), Face, Cloud, All Objects/Lights, Pick by Shader, ... |
| 🟢 | Surfaces | 0.124.0 | [PICK_2027.md](../alias_check/PICK_2027.md) | Pick Mask (v0.124.0, alias_check/PICK_2027.md): Pick Component with Alias' option box (types, Surface Types Multi Span / Single Span / Trimmed / All; defaults all on and All), Pick Locator (Measurement / Deviation / Others), Face, Cloud, All Objects/Lights, Pick by Shader, ... |
| 🟢 | Locator | 0.124.0 | [PICK_2027.md](../alias_check/PICK_2027.md) | Pick Mask (v0.124.0, alias_check/PICK_2027.md): Pick Component with Alias' option box (types, Surface Types Multi Span / Single Span / Trimmed / All; defaults all on and All), Pick Locator (Measurement / Deviation / Others), Face, Cloud, All Objects/Lights, Pick by Shader, ... |
| 🟢 | Pick Visible | 0.124.0 | [PICK_2027.md](../alias_check/PICK_2027.md) | Pick Mask (v0.124.0, alias_check/PICK_2027.md): Pick Component with Alias' option box (types, Surface Types Multi Span / Single Span / Trimmed / All; defaults all on and All), Pick Locator (Measurement / Deviation / Others), Face, Cloud, All Objects/Lights, Pick by Shader, ... |
| 🟢 | Pick Chain | 0.170.0 |  | Pick Chain with Position (G0) and Tangent (G1) criteria and Alias' options; Grow / Shrink; trimmed edges; Ctrl+click adds a chain. v0.170.0: large models fixed: the boundary sampling followed the whole scene's size, so one part far away (or a large model) made the samples so ... |
| 🟢 | Grow Current Selection | 0.170.0 |  | Pick Chain with Position (G0) and Tangent (G1) criteria and Alias' options; Grow / Shrink; trimmed edges; Ctrl+click adds a chain. v0.170.0: large models fixed: the boundary sampling followed the whole scene's size, so one part far away (or a large model) made the samples so ... |
| 🟢 | Shrink Current Selection | 0.170.0 |  | Pick Chain with Position (G0) and Tangent (G1) criteria and Alias' options; Grow / Shrink; trimmed edges; Ctrl+click adds a chain. v0.170.0: large models fixed: the boundary sampling followed the whole scene's size, so one part far away (or a large model) made the samples so ... |

</details>

## Transform

![Transform](status/transform.svg)

<details><summary>Notes</summary>

| | Tool | Version | Alias | Note |
|---|---|---|---|---|
| 🟩 | Move |  |  | Move, Rotate, Scale, Non-p Scale (Transform palette; workspace tools since v0.5): the mouse buttons pick the axis as Alias: Move and Non-p Scale in a perspective view left = X, middle = Y, right = Z, in an orthographic view left = free in the view plane, middle = horizontal, ... |
| 🟩 | Rotate |  |  | Move, Rotate, Scale, Non-p Scale (Transform palette; workspace tools since v0.5): the mouse buttons pick the axis as Alias: Move and Non-p Scale in a perspective view left = X, middle = Y, right = Z, in an orthographic view left = free in the view plane, middle = horizontal, ... |
| 🟩 | Scale |  |  | Move, Rotate, Scale, Non-p Scale (Transform palette; workspace tools since v0.5): the mouse buttons pick the axis as Alias: Move and Non-p Scale in a perspective view left = X, middle = Y, right = Z, in an orthographic view left = free in the view plane, middle = horizontal, ... |
| 🟩 | Non-p Scale |  |  | Move, Rotate, Scale, Non-p Scale (Transform palette; workspace tools since v0.5): the mouse buttons pick the axis as Alias: Move and Non-p Scale in a perspective view left = X, middle = Y, right = Z, in an orthographic view left = free in the view plane, middle = horizontal, ... |
| 🟩 | Transform |  |  | Move, Rotate, Scale, Non-p Scale (Transform palette; workspace tools since v0.5): the mouse buttons pick the axis as Alias: Move and Non-p Scale in a perspective view left = X, middle = Y, right = Z, in an orthographic view left = free in the view plane, middle = horizontal, ... |
| 🟧 | Transform CV |  |  | Query Edit, Transform CV. |
| 🟢 | Soft Proportional Modification | 0.164.0 | [TRANSFORM_2027.md](../alias_check/TRANSFORM_2027.md) | Transform tools checked against Alias 2027.1 (v0.164.0, alias_check/TRANSFORM_2027.md; smoke test, 9 checks): **typed input** for Move / Rotate / Scale / Non-p Scale (Tab with the tool active, as Alias' prompt line): "x y z" ABS, "r x y z" REL; Move ABS puts each picked ... |
| 🟢 | Proportional Mod | 0.164.0 | [TRANSFORM_2027.md](../alias_check/TRANSFORM_2027.md) | Transform tools checked against Alias 2027.1 (v0.164.0, alias_check/TRANSFORM_2027.md; smoke test, 9 checks): **typed input** for Move / Rotate / Scale / Non-p Scale (Tab with the tool active, as Alias' prompt line): "x y z" ABS, "r x y z" REL; Move ABS puts each picked ... |
| 🟢 | Move CV Normal | 0.164.0 | [TRANSFORM_2027.md](../alias_check/TRANSFORM_2027.md) | Transform tools checked against Alias 2027.1 (v0.164.0, alias_check/TRANSFORM_2027.md; smoke test, 9 checks): **typed input** for Move / Rotate / Scale / Non-p Scale (Tab with the tool active, as Alias' prompt line): "x y z" ABS, "r x y z" REL; Move ABS puts each picked ... |
| 🟧 | Rotational Scale | 0.164.0 |  | Rotational Scale (v0.59.0, from Alias' help: "scales picked objects around a rotational point"; Scale or Number of Divisions from/to): every CV of the picked curves and surfaces turns about the axis through the pivot (start: the 3D cursor; axis View/X/Y/Z) so its angle from ... |
| 🟢 | Set Pivot | 0.164.0 | [TRANSFORM_2027.md](../alias_check/TRANSFORM_2027.md) | Transform tools checked against Alias 2027.1 (v0.164.0, alias_check/TRANSFORM_2027.md; smoke test, 9 checks): **typed input** for Move / Rotate / Scale / Non-p Scale (Tab with the tool active, as Alias' prompt line): "x y z" ABS, "r x y z" REL; Move ABS puts each picked ... |
| 🟢 | Center Pivot | 0.164.0 | [TRANSFORM_2027.md](../alias_check/TRANSFORM_2027.md) | Transform tools checked against Alias 2027.1 (v0.164.0, alias_check/TRANSFORM_2027.md; smoke test, 9 checks): **typed input** for Move / Rotate / Scale / Non-p Scale (Tab with the tool active, as Alias' prompt line): "x y z" ABS, "r x y z" REL; Move ABS puts each picked ... |
| 🟢 | Set Local Axes | 0.164.0 |  | Set Local Axes (v0.46.0; v0.164.0 Alias' Method Interactive (default: typed angles relative to the object's turned axes, "0 0 30" as Alias) / Object (the active object's axes to the others) / Reset (the world axes), plus View and the construction plane): the geometry stays ... |
| 🟢 | Zero Transforms | 0.164.0 | [TRANSFORM_2027.md](../alias_check/TRANSFORM_2027.md) | Transform tools checked against Alias 2027.1 (v0.164.0, alias_check/TRANSFORM_2027.md; smoke test, 9 checks): **typed input** for Move / Rotate / Scale / Non-p Scale (Tab with the tool active, as Alias' prompt line): "x y z" ABS, "r x y z" REL; Move ABS puts each picked ... |
| 🟧 | Place | 0.250.0 | [TRANSFORM_2027.md](../alias_check/TRANSFORM_2027.md) | Place (v0.45.0): pick objects, click 1-3 source points, Enter, the same number of target points: move (1 pair), move and turn the line (2); snapping. v0.164.0 (Alias' Place Tool Control, alias_check/TRANSFORM_2027.md): three pairs are Alias' From / To Origin, Vector, Plane ... |
| 🟩 | Array | 0.226.0 | [ARRAY_2027.md](../alias_check/ARRAY_2027.md) | Array, Path Array, Surface Array (v0.164.0, arrays.py; Transform palette after Place, Alias ids ArrayTool / PathArray / SurfaceArray): option names, layout and defaults from Alias 2027.1's option boxes (alias_check/ARRAY_2027.md; the lengths in tool_option_defaults.json are ... |
| 🟩 | Path Array | 0.226.0 | [ARRAY_2027.md](../alias_check/ARRAY_2027.md) | Array, Path Array, Surface Array (v0.164.0, arrays.py; Transform palette after Place, Alias ids ArrayTool / PathArray / SurfaceArray): option names, layout and defaults from Alias 2027.1's option boxes (alias_check/ARRAY_2027.md; the lengths in tool_option_defaults.json are ... |
| 🟩 | Surface Array | 0.226.0 | [ARRAY_2027.md](../alias_check/ARRAY_2027.md) | Array, Path Array, Surface Array (v0.164.0, arrays.py; Transform palette after Place, Alias ids ArrayTool / PathArray / SurfaceArray): option names, layout and defaults from Alias 2027.1's option boxes (alias_check/ARRAY_2027.md; the lengths in tool_option_defaults.json are ... |

</details>

## Curves

![Curves](status/curves.svg)

<details><summary>Notes</summary>

| | Tool | Version | Alias | Note |
|---|---|---|---|---|
| 🟢 | New CV Curve |  |  | New CV Curve and New Edit Point Curve (Alias defaults, checked against Alias to 4 decimals). |
| 🟢 | New Edit Point Curve |  |  | New CV Curve and New Edit Point Curve (Alias defaults, checked against Alias to 4 decimals). |
| 🟧 | New Sketch Curve | 0.26.0 |  | New Sketch Curve (v0.26.0): workspace tool, drag to draw on the construction plane; fitted with Alias' option defaults (Curve Degree 3, Tolerance 3 mm, Maximum Spans 2; pivot at the first CV): the fewest uniform spans within the tolerance. Alias gave degree 3, 2 spans for an ... |
| 🟢 | Curve Fillet | 0.273.0 | [FILLET_ARC_2027.md](../alias_check/FILLET_ARC_2027.md) | Curve Fillet: degree 5, 1 span, curves not trimmed by default (checked in Alias); trimming is an option. Since v0.218.0 Alias' section and Center Radius (default 5 mm): CVs within 1e-4 mm of Alias' (alias_check/FILLET_ARC_2027.md). v0.251.0 (Alias 2027 help): Section Type G1 ... |
| 🟢 | Freeform Curve Blend | 0.265.0 | [FREEFORM_CURVE_BLEND_2027.md](../alias_check/FREEFORM_CURVE_BLEND_2027.md) | Freeform Curve Blend (v0.34.0; v0.165.0 rebuilt after Alias 2027.1, alias_check/FREEFORM_CURVE_BLEND_2027.md): workspace tool: click the first curve, then the second; as in Alias the blend joins the middles of the two curves (parameter 0.5, wherever they are clicked; Blend ... |
| 🟢 | Circle |  |  | Circle: periodic, degree 5, 12 spans; matches Alias' CVs. |
| 🟢 | New Curve on Surface | 0.251.0 | [NEW_COS_2027.md](../alias_check/NEW_COS_2027.md) | New Curve on Surface (v0.27.0): workspace tool; click points on a surface, Backspace, Enter. v0.251.0 (Alias 2027 help): middle click = the next point with the last point's U, right click = with its V (smoke test with the ray hit stubbed; the real mouse buttons not tested). ... |
| 🟧 | Text... | 0.247.0 |  | Text (v0.54.0): the outlines of a text (Blender's default font) as closed cubic curves, exact from the font's Bezier outlines, at the 3D cursor; height and letter spacing options. Font choice: v0.247.0, installed fonts or Blender's own; not compared with Alias. |
| 🟧 | Curve & COS Offset | 0.292.0 | [OFFSET_2027.md](../alias_check/OFFSET_2027.md) | Curve & COS Offset (v0.29.0, alias_check/OFFSET_2027.md): Alias' options Offset Distance 5 mm, Flip, Both Sides, Deviation Tolerance 0.1 mm; same degree and spans as Alias on two tests (1 and 6 spans), CVs within 0.2 mm on the 1-span test. v0.130.0: COS offset: a curve on ... |

</details>

## Keypoint Curves

![Keypoint Curves](status/keypoint-curves.svg)

<details><summary>Notes</summary>

| | Tool | Version | Alias | Note |
|---|---|---|---|---|
| 🟢 | Circular Arc | 0.288.0 | [KEYPOINT_LINES_2027.md](../alias_check/KEYPOINT_LINES_2027.md) | Circular Arc, Ellipse, Rectangle, Arc (three Point), Arc (two Point), Arc Tangent to Curve, Line, Polyline, Parallel Line, Line Tangent to Curve, Line Perpendicular. (2026-12-07: Alias' degree-6 Arc (three Point) lies on the same circle, but its inner CVs differ from ... |
| 🟢 | Ellipse | 0.288.0 | [KEYPOINT_LINES_2027.md](../alias_check/KEYPOINT_LINES_2027.md) | Circular Arc, Ellipse, Rectangle, Arc (three Point), Arc (two Point), Arc Tangent to Curve, Line, Polyline, Parallel Line, Line Tangent to Curve, Line Perpendicular. (2026-12-07: Alias' degree-6 Arc (three Point) lies on the same circle, but its inner CVs differ from ... |
| 🟢 | Rectangle | 0.288.0 | [KEYPOINT_LINES_2027.md](../alias_check/KEYPOINT_LINES_2027.md) | Circular Arc, Ellipse, Rectangle, Arc (three Point), Arc (two Point), Arc Tangent to Curve, Line, Polyline, Parallel Line, Line Tangent to Curve, Line Perpendicular. (2026-12-07: Alias' degree-6 Arc (three Point) lies on the same circle, but its inner CVs differ from ... |
| 🟢 | Arc (three Point) | 0.288.0 | [KEYPOINT_LINES_2027.md](../alias_check/KEYPOINT_LINES_2027.md) | Circular Arc, Ellipse, Rectangle, Arc (three Point), Arc (two Point), Arc Tangent to Curve, Line, Polyline, Parallel Line, Line Tangent to Curve, Line Perpendicular. (2026-12-07: Alias' degree-6 Arc (three Point) lies on the same circle, but its inner CVs differ from ... |
| 🟢 | Arc (two Point) | 0.288.0 | [KEYPOINT_LINES_2027.md](../alias_check/KEYPOINT_LINES_2027.md) | Circular Arc, Ellipse, Rectangle, Arc (three Point), Arc (two Point), Arc Tangent to Curve, Line, Polyline, Parallel Line, Line Tangent to Curve, Line Perpendicular. (2026-12-07: Alias' degree-6 Arc (three Point) lies on the same circle, but its inner CVs differ from ... |
| 🟢 | Arc Tangent to Curve | 0.288.0 | [KEYPOINT_LINES_2027.md](../alias_check/KEYPOINT_LINES_2027.md) | Circular Arc, Ellipse, Rectangle, Arc (three Point), Arc (two Point), Arc Tangent to Curve, Line, Polyline, Parallel Line, Line Tangent to Curve, Line Perpendicular. (2026-12-07: Alias' degree-6 Arc (three Point) lies on the same circle, but its inner CVs differ from ... |
| 🟢 | Concentric Arc | 0.288.0 | [KEYPOINT_LINES_2027.md](../alias_check/KEYPOINT_LINES_2027.md) | Concentric Arc (v0.166.0, alias_check/KEYPOINT_LINES_2027.md): as Alias, click an arc, then the start point (radius and start), then the end point (end angle); the new arc turns the same way as the picked arc, degree 6, 1 span; a curve that is not an arc is refused. Smoke ... |
| 🟢 | Line | 0.288.0 | [KEYPOINT_LINES_2027.md](../alias_check/KEYPOINT_LINES_2027.md) | Circular Arc, Ellipse, Rectangle, Arc (three Point), Arc (two Point), Arc Tangent to Curve, Line, Polyline, Parallel Line, Line Tangent to Curve, Line Perpendicular. (2026-12-07: Alias' degree-6 Arc (three Point) lies on the same circle, but its inner CVs differ from ... |
| 🟢 | Polyline | 0.288.0 | [KEYPOINT_LINES_2027.md](../alias_check/KEYPOINT_LINES_2027.md) | Circular Arc, Ellipse, Rectangle, Arc (three Point), Arc (two Point), Arc Tangent to Curve, Line, Polyline, Parallel Line, Line Tangent to Curve, Line Perpendicular. (2026-12-07: Alias' degree-6 Arc (three Point) lies on the same circle, but its inner CVs differ from ... |
| 🟢 | Parallel Line | 0.288.0 | [KEYPOINT_LINES_2027.md](../alias_check/KEYPOINT_LINES_2027.md) | Circular Arc, Ellipse, Rectangle, Arc (three Point), Arc (two Point), Arc Tangent to Curve, Line, Polyline, Parallel Line, Line Tangent to Curve, Line Perpendicular. (2026-12-07: Alias' degree-6 Arc (three Point) lies on the same circle, but its inner CVs differ from ... |
| 🟢 | Line at Angle | 0.166.0 | [KEYPOINT_LINES_2027.md](../alias_check/KEYPOINT_LINES_2027.md) | Line at Angle (v0.166.0, alias_check/KEYPOINT_LINES_2027.md): as Alias, click a curve (the line starts at its nearest point), then the end; the line runs at the Angle option (Alias: typed, 0 by default) to the curve's tangent there, counter-clockwise in the view; degree 1. ... |
| 🟢 | Line Tangent to Curve | 0.288.0 | [KEYPOINT_LINES_2027.md](../alias_check/KEYPOINT_LINES_2027.md) | Circular Arc, Ellipse, Rectangle, Arc (three Point), Arc (two Point), Arc Tangent to Curve, Line, Polyline, Parallel Line, Line Tangent to Curve, Line Perpendicular. (2026-12-07: Alias' degree-6 Arc (three Point) lies on the same circle, but its inner CVs differ from ... |
| 🟩 | Line Tangent From/to Curve |  |  | Line Tangent From/to Curve. (Alias' tangent-line tools accept only keypoint arcs and circles; Surfcore any curve.) |
| 🟢 | Line Perpendicular | 0.288.0 | [KEYPOINT_LINES_2027.md](../alias_check/KEYPOINT_LINES_2027.md) | Circular Arc, Ellipse, Rectangle, Arc (three Point), Arc (two Point), Arc Tangent to Curve, Line, Polyline, Parallel Line, Line Tangent to Curve, Line Perpendicular. (2026-12-07: Alias' degree-6 Arc (three Point) lies on the same circle, but its inner CVs differ from ... |
| 🟢 | Line-arc | 0.166.0 | [KEYPOINT_LINES_2027.md](../alias_check/KEYPOINT_LINES_2027.md) | Line-arc (v0.166.0, alias_check/KEYPOINT_LINES_2027.md): rebuilt as Alias: the start, then the ends of a line, a tangent arc, a line ... in turn (Enter to finish); one degree-5 curve, lines of parameter width 1, each arc 8 C2 quintic pieces over its angle, multiplicity 5 ... |
| 🟢 | Break Curve at Keypoint | 0.287.0 | [KEYPOINT_JOIN_2027.md](../alias_check/KEYPOINT_JOIN_2027.md) | Break Curve at Keypoint and Join Curves (v0.285.0, Alias 2027 help, Break & Join page): Break: click a curve at a keypoint (a keypoint curve's points that lie on it, e.g. a polyline's corners; a regular curve's edit points): it is split there in two (the nearest keypoint to ... |
| 🟢 | Join Curves | 0.287.0 | [KEYPOINT_JOIN_2027.md](../alias_check/KEYPOINT_JOIN_2027.md) | Break Curve at Keypoint and Join Curves (v0.285.0, Alias 2027 help, Break & Join page): Break: click a curve at a keypoint (a keypoint curve's points that lie on it, e.g. a polyline's corners; a regular curve's edit points): it is split there in two (the nearest keypoint to ... |
| 🟧 | Drag Keypoints | 0.32.0 |  | Drag Keypoints (v0.32.0): workspace tool; drag the keypoints (circles) of lines, polylines, arcs, circles, ellipses, rectangles ...; the curve is rebuilt from them (an arc stays an arc), with snapping and history. Points picked on other curves stay; a curve edited after ... |

</details>

## Blend Curves

![Blend Curves](status/blend-curves.svg)

<details><summary>Notes</summary>

| | Tool | Version | Alias | Note |
|---|---|---|---|---|
| 🟢 | Blend Curve Create | 0.285.0 | [BLEND_CURVE_2027.md](../alias_check/BLEND_CURVE_2027.md) | Blend Curve Create (G0–G3, degree 3/5/7; Alias defaults Uniform, Relaxed, degree 5, G2). v0.28.0: the Relaxed start shape measured in Alias (alias_check/BLEND_CURVE_2027.md): tangent lengths within 0.3 mm of Alias on five blends between lines, other CVs within 2.5 mm; a blend ... |
| 🟧 | Blend Curve Edit | 0.30.0 |  | Blend Curve Edit (v0.30.0): workspace tool; click a blend curve, drag its blend points along their curves (the blend leaves the curve there), Shift+drag for the shape (tangent scale), keys 0-3 for G0-G3 at the active point, Enter. Keeps history. Not compared with Alias' edit ... |
| 🟢 | Blend Constraint G0 | 0.285.0 |  | Blend Constraint G0 / G1 / G2 / G3 (v0.248.0; v0.285.0 compared with Alias 2027.1 over the MCP): sets the continuity of the picked blend curves' blend points (with nothing picked: the active blend point in Blend Curve Edit, Surfcore's Pick > Blend Point) and rebuilds the ... |
| 🟢 | Blend Constraint G1 | 0.285.0 |  | Blend Constraint G0 / G1 / G2 / G3 (v0.248.0; v0.285.0 compared with Alias 2027.1 over the MCP): sets the continuity of the picked blend curves' blend points (with nothing picked: the active blend point in Blend Curve Edit, Surfcore's Pick > Blend Point) and rebuilds the ... |
| 🟢 | Blend Constraint G2 | 0.285.0 |  | Blend Constraint G0 / G1 / G2 / G3 (v0.248.0; v0.285.0 compared with Alias 2027.1 over the MCP): sets the continuity of the picked blend curves' blend points (with nothing picked: the active blend point in Blend Curve Edit, Surfcore's Pick > Blend Point) and rebuilds the ... |
| 🟢 | Blend Constraint G3 | 0.285.0 |  | Blend Constraint G0 / G1 / G2 / G3 (v0.248.0; v0.285.0 compared with Alias 2027.1 over the MCP): sets the continuity of the picked blend curves' blend points (with nothing picked: the active blend point in Blend Curve Edit, Surfcore's Pick > Blend Point) and rebuilds the ... |
| 🟢 | Blend Curve Degree 1 | 0.286.0 |  | Blend Curve Degree 1 / 2 / 3 / 5 / 7, Blend Curve Shape Type Relaxed / Tight, Blend Curve Uniform (v0.248.0; v0.286.0 compared with Alias 2027.1 over the MCP): pick blend curves, then the button (as Alias: its buttons act on the picked blend curve); the blend is rebuilt with ... |
| 🟢 | Blend Curve Degree 2 | 0.286.0 |  | Blend Curve Degree 1 / 2 / 3 / 5 / 7, Blend Curve Shape Type Relaxed / Tight, Blend Curve Uniform (v0.248.0; v0.286.0 compared with Alias 2027.1 over the MCP): pick blend curves, then the button (as Alias: its buttons act on the picked blend curve); the blend is rebuilt with ... |
| 🟢 | Blend Curve Degree 3 | 0.286.0 |  | Blend Curve Degree 1 / 2 / 3 / 5 / 7, Blend Curve Shape Type Relaxed / Tight, Blend Curve Uniform (v0.248.0; v0.286.0 compared with Alias 2027.1 over the MCP): pick blend curves, then the button (as Alias: its buttons act on the picked blend curve); the blend is rebuilt with ... |
| 🟢 | Blend Curve Degree 5 | 0.286.0 |  | Blend Curve Degree 1 / 2 / 3 / 5 / 7, Blend Curve Shape Type Relaxed / Tight, Blend Curve Uniform (v0.248.0; v0.286.0 compared with Alias 2027.1 over the MCP): pick blend curves, then the button (as Alias: its buttons act on the picked blend curve); the blend is rebuilt with ... |
| 🟢 | Blend Curve Degree 7 | 0.286.0 |  | Blend Curve Degree 1 / 2 / 3 / 5 / 7, Blend Curve Shape Type Relaxed / Tight, Blend Curve Uniform (v0.248.0; v0.286.0 compared with Alias 2027.1 over the MCP): pick blend curves, then the button (as Alias: its buttons act on the picked blend curve); the blend is rebuilt with ... |
| 🟢 | Blend Curve Shape Type Relaxed | 0.286.0 |  | Blend Curve Degree 1 / 2 / 3 / 5 / 7, Blend Curve Shape Type Relaxed / Tight, Blend Curve Uniform (v0.248.0; v0.286.0 compared with Alias 2027.1 over the MCP): pick blend curves, then the button (as Alias: its buttons act on the picked blend curve); the blend is rebuilt with ... |
| 🟢 | Blend Curve Shape Type Tight | 0.286.0 |  | Blend Curve Degree 1 / 2 / 3 / 5 / 7, Blend Curve Shape Type Relaxed / Tight, Blend Curve Uniform (v0.248.0; v0.286.0 compared with Alias 2027.1 over the MCP): pick blend curves, then the button (as Alias: its buttons act on the picked blend curve); the blend is rebuilt with ... |
| 🟧 | Blend Curve Chord | 0.286.0 |  | Blend Curve Toolbox settings (v0.248.0, Alias 2027 help, Blend Curve Toolbox pages): Blend Constraint G0 / G1 / G2 / G3, Blend Curve Degree 1 / 2 / 3 / 5 / 7, Blend Curve Shape Type Relaxed / Tight as palette buttons: pick blend curves, then the button (as Alias); the blend ... |
| 🟢 | Blend Curve Uniform | 0.286.0 |  | Blend Curve Degree 1 / 2 / 3 / 5 / 7, Blend Curve Shape Type Relaxed / Tight, Blend Curve Uniform (v0.248.0; v0.286.0 compared with Alias 2027.1 over the MCP): pick blend curves, then the button (as Alias: its buttons act on the picked blend curve); the blend is rebuilt with ... |
| 🟢 | Blend Constraint Dissociate | 0.286.0 |  | Blend Constraint Dissociate (v0.250.0; v0.286.0 compared with Alias 2027.1 over the MCP): frees the picked blend point (with a blend curve picked: both; in Blend Curve Edit: the active one) from its curve. As Alias: the point stays where it is and becomes a G0 point, the ... |
| 🟧 | Blend Curve Planarize | 0.286.0 |  | Blend Curve Toolbox settings (v0.248.0, Alias 2027 help, Blend Curve Toolbox pages): Blend Constraint G0 / G1 / G2 / G3, Blend Curve Degree 1 / 2 / 3 / 5 / 7, Blend Curve Shape Type Relaxed / Tight as palette buttons: pick blend curves, then the button (as Alias); the blend ... |

</details>

## Curve Edit

![Curve Edit](status/curve-edit.svg)

<details><summary>Notes</summary>

| | Tool | Version | Alias | Note |
|---|---|---|---|---|
| 🟧 | Duplicate Curve | 0.241.0 | [DUPLICATE_CURVE_2027.md](../alias_check/DUPLICATE_CURVE_2027.md) | Duplicate Curve (v0.151.0, user report 2026-12-06: it only copied free curves; alias_check/DUPLICATE_CURVE_2027.md): free 3D curves from picked curves (a copy), curves on surface (degree 3, the fewest spans within the Fit Tolerance 0.1 mm as Alias, each fit with parameter ... |
| 🟧 | Combine Curves | 0.241.0 | [COMBINE_2027.md](../alias_check/COMBINE_2027.md) | Combine Curves (v0.20.0, checked in Alias, alias_check/COMBINE_2027.md): a 3D curve from two planar curves in two views, degree 3, fewest uniform spans within the tolerance (0.01 mm), with history. Same degree and spans as Alias (11 on the test); CVs within 0.76 mm of Alias' ... |
| 🟢 | Add Points | 0.20.0 | [ADD_POINTS_2027.md](../alias_check/ADD_POINTS_2027.md) | Add Points (v0.20.0, checked in Alias, alias_check/ADD_POINTS_2027.md): click the curve (or pick it and start from the palette), then the new CVs; they continue the nearer end with the last span's knot spacing, so a uniform CV curve gives exactly New CV Curve with all CVs (as ... |
| 🟢 | Transform Curve | 0.21.0 |  | Transform Curve (v0.21.0, checked in Alias): Translate / Rotate / Rotate_Scale (T / R / S, or the tool header); Rotate_Scale identical to Alias; Rotate turns about the other handle in the curve's plane, with Ctrl+Alt on a rail to where the handle's circle meets it (Alias' ... |
| 🟢 | Stretch | 0.275.0 | [STRETCH_TRANSFORM_2027.md](../alias_check/STRETCH_TRANSFORM_2027.md) | Stretch (v0.21.0, checked in Alias, alias_check/STRETCH_TRANSFORM_2027.md): click a curve, drag its handles; parameter Locked (Alias' default): the curve moves by the polynomial through the handle displacements (exact, knots kept), CVs identical to Alias with 2, 3 handles; ... |
| 🟢 | Break Curve at Inflections | 0.19.9 |  | Break Curve at Inflections (v0.19.9, checked in Alias: splits exactly at the inflection, the pieces replace the curve). |
| 🟢 | Rebuild Curve | 0.291.0 | [REBUILD_2027.md](../alias_check/REBUILD_2027.md) | Rebuild Curve (v0.291.0 checked against Alias 2027.1 on a non-planar curve, alias_check/REBUILD_2027.md: Curvature at 1 and 0.5 mm and Match knots give Alias' knots and CVs exactly; Match knots now picks as Alias: the curves, Enter, then the reference curve, which runs the ... |
| 🟩 | Project Tangent | 0.274.0 | [PROJECT_TANGENT_2027.md](../alias_check/PROJECT_TANGENT_2027.md) | Project Tangent (alias_check/PROJECT_TANGENT_2027.md): Surfcore projects the end tangent into the surface's tangent plane and keeps its length, moving the second CV from the end. Alias 2027.1 does exactly that with its default handles (flat plane, and a surface curved in one ... |
| 🟢 | Curve Planarize | 0.24.0 | [PLANARIZE_2027.md](../alias_check/PLANARIZE_2027.md) | Curve Planarize (v0.24.0, alias_check/PLANARIZE_2027.md): Alias' options (Best / Axis / User Defined Plane / View, Lock Ends on, Principal Plane, Keep Originals on). Best + Lock Ends identical to Alias on two 3D curves (ends, tangent, arc length to 4 decimals). Curves near ... |
| 🟢 | Curve & COS Trim | 0.290.0 | [CURVE_TRIM_2027.md](../alias_check/CURVE_TRIM_2027.md) | Curve & COS Trim (v0.290.0 checked against Alias 2027.1, alias_check/CURVE_TRIM_2027.md: two curves trimmed at once by a Ctrl-picked line, one curve cut by two lines with a Shift+click keep indicator (two pieces) and Trim Type Range: Alias' CVs and knots (every piece keeps ... |
| 🟢 | Curve Section | 0.289.0 | [CURVE_SECTION_2027.md](../alias_check/CURVE_SECTION_2027.md) | Curve Section (v0.22.0, alias_check/CURVE_SECTION_2027.md): Alias' option window (Trim / Segment / Slice; Create Curve / Insert Edit Points / Insert Points; Geometry / Parameter / Distance; defaults Trim, Geometry). Geometry: the last picked curve or surface, or the ... |
| 🟩 | Fit Curve | 0.247.0 | [FIT_CURVE_2027.md](../alias_check/FIT_CURVE_2027.md) | Fit Curve (Alias defaults: degree 3, 1 span). Checked in Alias (alias_check/FIT_CURVE_2027.md): Alias refits a picked curve geometrically (deviation 9.77 mm on the test; Surfcore's chord fit gave 11.92, since v0.56.0 a geometric fit with parameter corrections gives 10.91); ... |
| 🟧 | Sort Sections | 0.22.0 |  | Sort Sections (v0.22.0): picked curves go to the collections X_sections, Y_sections, Z_sections, Other_sections by their constant coordinate. In Alias the tool did nothing with ordinary curves (it probably needs section data), so not compared. |
| 🟢 | Reverse Curve |  | [REVERSE_CURVE_2027.md](../alias_check/REVERSE_CURVE_2027.md) | Reverse Curve (checked in Alias 2027.1, alias_check/REVERSE_CURVE_2027.md): the same result as Alias (CVs reversed, knots mirrored about the domain, the curve changed in place, name kept). Alias' tool waits with Reverse Active / Reverse All buttons; Surfcore reverses the ... |

</details>

## Object Edit

![Object Edit](status/object-edit.svg)

<details><summary>Notes</summary>

| | Tool | Version | Alias | Note |
|---|---|---|---|---|
| 🟢 | Attach | 0.192.0 | [ATTACH_2027.md](../alias_check/ATTACH_2027.md) | Attach for curves (Alias 2027.1, 2026-12-08, alias_check/ATTACH_2027.md; v0.191.0): surfcore.curve_attach with Alias' options Type Blend / Connect, Position 0.1, Blend Bias 0.5, Insert Spans, Keep Originals. Blend replaces the two end CVs on each side of the joint by one CV ... |
| 🟩 | Detach | 0.263.0 | [CLOSE_2027.md](../alias_check/CLOSE_2027.md) | Detach, Insert, Offset, Close, Smooth: each for curves and surfaces. Close for curves compared with Alias 2027.1 in v0.189.0 (alias_check/CLOSE_2027.md): default and Open exact; Preserve Shape exact except the closing span length (rule not found, closing CVs within 2.1 mm). ... |
| 🟩 | Insert | 0.263.0 | [CLOSE_2027.md](../alias_check/CLOSE_2027.md) | Detach, Insert, Offset, Close, Smooth: each for curves and surfaces. Close for curves compared with Alias 2027.1 in v0.189.0 (alias_check/CLOSE_2027.md): default and Open exact; Preserve Shape exact except the closing span length (rule not found, closing CVs within 2.1 mm). ... |
| 🟢 | Extend | 0.257.0 | [EXTEND_2027.md](../alias_check/EXTEND_2027.md) | Extend for curves (v0.31.0, alias_check/EXTEND_2027.md): Alias' options (Extend Type Linear / Extrapolate, Merge, Measurement Distance / Percentage), the end nearer the pick; Extrapolate identical to Alias on the test (1 span stays 1 span). v0.200.0: Measurement Percentage is ... |
| 🟩 | Extend Free | 0.149.0 |  | Extend Free (v0.149.0, extendfree.py, palette Object Edit after Extend; not an Alias tool, user request 2026-12-06): a modal tool: press near a curve's end or a surface's edge (untrimmed) and drag: out along the end tangent / across the edge makes it longer (the core's ... |
| 🟩 | Symmetric Modeling | 0.276.0 | [ALIGN_FACE_2027.md](../alias_check/ALIGN_FACE_2027.md) | Symmetric Modeling (v0.143.0 live: with Create History (on) the mirror image is a history object that follows its original when that changes, as Alias' symmetric objects; the trim is reflected with it (before v0.143.0 a trimmed original gave an untrimmed mirror); off: a plain ... |
| 🟢 | Align |  |  | Align (G0–G3, live history). |
| 🟩 | Symmetry Plane Align | 0.258.0 |  | Symmetry Plane Align. v0.258.0 (Alias 2027 help): Project For Position (on, Alias pref mo_symalign_project_bndy 1: the edge nearest the plane put on it and made tangent; off: only the tangent, the edge stays); smoke test, not compared in Alias. |
| 🟩 | Offset | 0.263.0 | [CLOSE_2027.md](../alias_check/CLOSE_2027.md) | Detach, Insert, Offset, Close, Smooth: each for curves and surfaces. Close for curves compared with Alias 2027.1 in v0.189.0 (alias_check/CLOSE_2027.md): default and Open exact; Preserve Shape exact except the closing span length (rule not found, closing CVs within 2.1 mm). ... |
| 🟩 | Close | 0.263.0 | [CLOSE_2027.md](../alias_check/CLOSE_2027.md) | Detach, Insert, Offset, Close, Smooth: each for curves and surfaces. Close for curves compared with Alias 2027.1 in v0.189.0 (alias_check/CLOSE_2027.md): default and Open exact; Preserve Shape exact except the closing span length (rule not found, closing CVs within 2.1 mm). ... |
| 🟧 | Query Edit |  |  | Query Edit, Transform CV. |
| 🟩 | Smooth | 0.263.0 | [CLOSE_2027.md](../alias_check/CLOSE_2027.md) | Detach, Insert, Offset, Close, Smooth: each for curves and surfaces. Close for curves compared with Alias 2027.1 in v0.189.0 (alias_check/CLOSE_2027.md): default and Open exact; Preserve Shape exact except the closing span length (rule not found, closing CVs within 2.1 mm). ... |
| 🟩 | Patch Precision | 0.147.0 |  | Isoparm display and Patch Precision (v0.147.0, isoparms.py; palette Settings > Show Isoparms, Object Edit > Patch Precision; Alias' tool clip: "Increases or decreases the number of descriptive isoparametric curves drawn on the picked surface"): with Show Isoparms on, every ... |
| 🟩 | Twist Rig | 0.149.0 |  | Twist Rig / Bend Rig (v0.149.0, rigs.py, palette Object Edit; Alias' tool clips: "Twists a surface or collection of surfaces about a single axis curve", "Bends selected geometry to conform to a curve that you create", the axis "the X, Y, or Z axis through the middle of the ... |
| 🟩 | Bend Rig | 0.149.0 |  | Twist Rig / Bend Rig (v0.149.0, rigs.py, palette Object Edit; Alias' tool clips: "Twists a surface or collection of surfaces about a single axis curve", "Bends selected geometry to conform to a curve that you create", the axis "the X, Y, or Z axis through the middle of the ... |

</details>

## Surfaces

![Surfaces](status/surfaces.svg)

<details><summary>Notes</summary>

| | Tool | Version | Alias | Note |
|---|---|---|---|---|
| 🟢 | Primitives | 0.277.0 |  | Primitives (checked in Alias): Sphere, Cylinder, Cone, Torus with degree 3 × 3 and 8 spans around (U). Caps are untrimmed disks; normals point outward. Plane and Cube are also there. v0.253.0 (Alias 2027 help, prefs mo_cylinder_* / mo_cone_* / mo_sphere_*): Degree (1-7, ... |
| 🟢 | Set Planar | 0.197.0 | [SET_PLANAR_2027.md](../alias_check/SET_PLANAR_2027.md) | Set Planar (v0.30.1, alias_check/SET_PLANAR_2027.md): a trimmed degree 1 x 1 plane on the curves' bounding rectangle, as Alias (checked on a circle). v0.197.0 (Alias 2027.1 over the MCP): the rectangle grown by 0.5 % on each side, v along world Y projected into the plane, the ... |
| 🟢 | Bevel | 0.242.0 | [BEVEL_2027.md](../alias_check/BEVEL_2027.md) | Bevel (v0.53.0; as Alias 2027.1 since v0.194.0, alias_check/BEVEL_2027.md): Sides Double / Single, Corner Type Arc / Line, Front / Back Cap, Bevel Width 1 mm, Bevel Depth 1 mm, Bevel Extrusion Depth 10 mm. A front bevel from the curve out to the outline offset by the width, ... |
| 🟢 | Revolve |  |  | Revolve (Alias defaults), |
| 🟢 | Skin | 0.273.0 |  | Skin (checked in Alias): ruled surfaces between neighbouring curves by default; one smooth surface with "Multiple surfaces" off. v0.252.0 (Alias 2027 help): Surface Structure Open (default) / Closed (three or more curves: also a skin from the last curve back to the first; ... |
| 🟢 | Rail Surface | 0.267.0 | [RAIL_2027.md](../alias_check/RAIL_2027.md) | Rail Surface: one generation curve on one rail, or one or two between two rails. Checked in Alias (alias_check/RAIL_2027.md): one and two rails identical to 4 decimals. Alias' default is 2 rails; Surfcore takes the rail count from the picks. Rational rails (arcs) not checked. ... |
| 🟢 | Extrude |  |  | Extrude, |
| 🟧 | Profile | 0.256.0 | [PROFILE_2027.md](../alias_check/PROFILE_2027.md) | Profile (v0.19.3; v0.211.0 as Alias 2027.1, alias_check/PROFILE_2027.md): profile curves swept along a path chain, one surface per profile and path curve, inputs' degrees and spans as Alias, U along the path. Five planar paths compared CV by CV: 2 and 3 spans exact ... |
| 🟢 | Square | 0.271.0 |  | Square. Square v0.266.0 (Alias 2027 help): boundaries may be surface edges (Pick > Edge, mixed with curves in pick order), each with its continuity Boundary 1-4 G0 (default) / G1 / G2 to the surface whose edge it is (a plain curve gets a note); the boundaries are aligned in ... |
| 🟢 | 4 Point Surface | 0.91.0 |  | 4 Point Surface (v0.91.0, user request, not an Alias tool; palette Surfaces after Square): click four corners with LMB (snapping as the curve tools: Ctrl points, Ctrl+Alt curves, Alt grid; Backspace removes the last, Esc cancels); the bilinear patch through them, 1 x 1 spans, ... |
| 🟧 | Multi Blend | 0.268.0 | [MULTI_BLEND_2027.md](../alias_check/MULTI_BLEND_2027.md) | Multi Blend (Alias' defaults: degree 3 x 3, G1 tolerance 0.1 degree, Chain Select on). Four sides (v0.60.0): pick the four surfaces around the hole (the edges facing it are used) or four edges with Pick > Edge; the Square surface through the edges is the start, all inner CVs ... |
| 🟢 | Surface Fillet | 0.279.0 | [FILLET_2027.md](../alias_check/FILLET_2027.md) | Surface Fillet: Alias' default G1 Tangent section (Center Radius 5 mm, Form Factor 0.5; shape table measured in Alias; since v0.152.0 the section shape follows each section's corner angle, from 805 sections read over the Alias API, form factor 0.1 .. 2.0) and G1 Circular ... |
| 🟧 | Symmetric Fillet | 0.139.0 | [SYMMETRIC_FILLET_2027.md](../alias_check/SYMMETRIC_FILLET_2027.md) | Symmetric Fillet (v0.73.0, as Alias: alias_check/SYMMETRIC_FILLET_2027.md): pick a tangent line (curve on surface) on the first surface and the second surface; the fillet touches the first surface exactly along the line and the second where the circle tangent to both meets it ... |
| 🟧 | Bridge Fillet | 0.217.0 | [BRIDGE_FILLET_2027.md](../alias_check/BRIDGE_FILLET_2027.md) | Bridge Fillet (v0.61.0; Alias: "a circular fillet between three surfaces ... tangent to all three; the size is determined by the geometry"): pick the first wall, the top, the other wall; at every station the ball touching all three is solved (centre and radius), circular ... |
| 🟢 | Freeform Blend | 0.275.0 | [FREEFORM_BLEND_2027.md](../alias_check/FREEFORM_BLEND_2027.md) | Freeform Blend (Blend Surface tool). Compared with Alias 2027.1 on 2026-12-06 (alias_check/FREEFORM_BLEND_2027.md: a straight and a bulging degree-3 edge against a slanted step) and matched in v0.150.0, both to 1e-6 mm: default continuity G1 / G1 as Alias (was G2); the edges ... |
| 🟢 | Profile Blend | 0.261.0 | [PROFILE_BLEND_2027.md](../alias_check/PROFILE_BLEND_2027.md) | Profile Blend (v0.63.0; as Alias since v0.150.0): pick two surfaces and a profile curve running from one to the other; the blend between their facing edges carries the profile's CVs along (in the frame of the chord between the edges, scaled by its length); with G1 (default) ... |
| 🟧 | Fillet Flange | 0.238.0 | [FILLET_FLANGE_2027.md](../alias_check/FILLET_FLANGE_2027.md) | Fillet Flange (v0.209.0, fflange.py, alias_check/FILLET_FLANGE_2027.md): Alias' options Shift Method (Off / Fillet Only / Flange+Fillet), Wall Flip, Continuity G1 Circular (Radius) / G1 Tangent / G2 Curvature (Center radius, Form factor), Fillet Flip, Sweep Angle, Create ... |
| 🟧 | Tube Flange | 0.239.0 | [TUBE_FLANGE_2027.md](../alias_check/TUBE_FLANGE_2027.md) | Tube Flange (v0.210.0): Alias' degree-5 arc sections at stations along the curve (the plane across it, the surface normal there), tube and flange as two surfaces, Tube Flip as Alias (turns against the normal). Checked in Alias 2027.1 (alias_check/TUBE_FLANGE_2027.md): flat ... |
| 🟢 | Tubular Offset | 0.283.0 | [TUBULAR_OFFSET_2027.md](../alias_check/TUBULAR_OFFSET_2027.md) | Tubular Offset (v0.87.0, tuboffset.py; checked in Alias, alias_check/TUBULAR_OFFSET_2027.md): pick a curve on surface (or a curve and the surface); Alias' control window (Surface None / Groove / Tube, Radius 10 mm, Tangent / Normal Offset, Trim Type Off / Curves On Surface / ... |
| 🟧 | Panel Gap | 0.255.0 | [PANEL_GAP_2027.md](../alias_check/PANEL_GAP_2027.md) | Panel Gap (v0.62.0, Alias' option defaults: gap 5 mm, G1 Tangent section with center radius 5 mm and form factor 0.5, 90 degrees, flange 10 mm, degree 5 x 5, trim): pick a curve on a surface; on both sides a G1 Tangent fillet turns from the surface into a flange wall, the ... |
| 🟢 | Round | 0.258.0 | [ROUND_2027.md](../alias_check/ROUND_2027.md) | Round (v0.19.5, checked in Alias in v0.19.7, alias_check/ROUND_2027.md): click surface edges (yellow), Enter builds a G1 circular 10 mm fillet between each edge's surface and its neighbour; identical to Alias (3 x 5, U along). Natural (untrimmed) edges only; no corner blends; ... |
| 🟧 | Multi-Surface Draft | 0.276.0 | [DRAFT_2027.md](../alias_check/DRAFT_2027.md) | Multi-Surface Draft: from curves (draft angle 0, length 10 mm as Alias), keeps the curve's degree and spans, linear across. Checked in Alias (alias_check/DRAFT_2027.md): angle 0 identical, angle 10 within 0.001. Also from surface edges picked with Pick > Edge (v0.19.8, tested ... |
| 🟧 | Combine Surfaces | 0.263.0 | [COMBINE_SURFACES_2027.md](../alias_check/COMBINE_SURFACES_2027.md) | Combine Surfaces (v0.43.0): surfaces meeting edge to edge in a grid (any orientations) become one surface: each piece's own parameters are mapped into its cell (chord-length cell sizes) and fitted, as few spans as the tolerance (0.1 mm) allows; four pieces split from one ... |
| 🟧 | Ball Corner | 0.272.0 | [BALL_CORNER_2027.md](../alias_check/BALL_CORNER_2027.md) | Ball Corner (v0.212.0 as Alias 2027.1, alias_check/BALL_CORNER_2027.md): three fillets meeting in a corner and the primary surface: one degree 5 x 5 surface (V 1 span), tangent to all four, the two fillets along the primary and the primary trimmed, Lock / Start / End Edge ... |
| 🟧 | Corner Blend |  | [CORNER_BLEND_2027.md](../alias_check/CORNER_BLEND_2027.md) | Corner Blend: the Corner Fill tool (three degree-7 patches); not compared with Alias. Alias 2027.1's options and prompts recorded (alias_check/CORNER_BLEND_2027.md); on the Ball Corner test part Alias built nothing (trimmed and untrimmed fillets, ... |
| 🟧 | Stitch And Seam | 0.137.0 | [STITCH_SEAM_2027.md](../alias_check/STITCH_SEAM_2027.md) | Stitch And Seam (v0.137.0, stitchseam.py; Alias' option defaults: French seam, Seam Offset 10 mm, Seam Depth 1 mm, Seam Shape 1, Gap 0, Flow Extend at both ends, Bulge A/B 1 mm, Groove A/B 2 mm, Stitches A/B diameter 1, length 10, spacing 1 mm, Tautness 0.5, Quick Stitch, ... |
| 🟧 | Surface From Mesh | 0.38.0 |  | Surface From Mesh (v0.38.0): fits a degree 3 x 3 surface to a mesh (Edit Mode: the selected faces) by least squares over its best-fit plane, the fewest uniform spans within 0.1 mm (at most what the points carry), trimmed to the area's border; a 64-segment sphere cap gives 4 x ... |
| 🟧 | Surface Offset | 0.235.0 | [OFFSET_2027.md](../alias_check/OFFSET_2027.md) | Surface Offset (v0.33.0): keeps the surface's degrees and knots and refines spans only while the deviation is above the tolerance (as Alias' curve offset; defaults 5 mm, 0.1 mm taken from the curve offset window); a 2 x 1-span test patch gives 4 x 1 spans within 0.02 mm (the ... |
| 🟧 | Variable Surface Offset | 0.42.0 |  | Variable Surface Offset (v0.42.0): a distance per corner (options window), bilinear between them, with the surface offset's fit (degrees and knots kept, spans as the tolerance needs); history. Alias sets the corners with manipulators; not compared. |
| 🟩 | Accelerated Surface | 0.263.0 |  | Accelerated Surface (v0.252.0, accelsurf.py, palette Surfaces after Variable Surface Offset; built from the Alias 2027 help page, not compared in Alias): pick a curve on surface; the surface leaves it G1 / G2 (default) / G3 continuous with the surface (degree 2 / 3 / 4 ... |

</details>

## Surface Edit

![Surface Edit](status/surface-edit.svg)

<details><summary>Notes</summary>

| | Tool | Version | Alias | Note |
|---|---|---|---|---|
| 🟩 | Project | 0.254.0 | [PROJECT_2027.md](../alias_check/PROJECT_2027.md) | Project and Intersect (Alias' Project read over the API 2026-12-08, alias_check/PROJECT_2027.md: its curve on surface is cubic pieces broken at the surface's knot lines, parametrised by arc length; Curve3D output uses max_spans uniform spans; the UI tool (2026-12-08, Vector ... |
| 🟩 | Intersect | 0.254.0 | [PROJECT_2027.md](../alias_check/PROJECT_2027.md) | Project and Intersect (Alias' Project read over the API 2026-12-08, alias_check/PROJECT_2027.md: its curve on surface is cubic pieces broken at the surface's knot lines, parametrised by arc length; Curve3D output uses max_spans uniform spans; the UI tool (2026-12-08, Vector ... |
| 🟧 | Geometry Mapping | 0.249.0 | [GEOMETRY_MAPPING_2027.md](../alias_check/GEOMETRY_MAPPING_2027.md) | Geometry Mapping (v0.44.0; as Alias 2027.1 since v0.227.0, alias_check/GEOMETRY_MAPPING_2027.md): Alias' options Surface U X / Y / Z (X), Surface V (Y), Mapping Type Parameter Base / Arc Length Base, Map Min Axis U / V 0, Map Max Axis U / V 10 mm; each CV's coordinates as a ... |
| 🟢 | Trim Surface | 0.114.0 | [TRIM_2027.md](../alias_check/TRIM_2027.md) | Trim Surface (v0.108.0, rebuilt after Alias 2027, alias_check/TRIM_2027.md): the tool starts with nothing picked ("Select surfaces to trim.") and does its own picking, with Alias' prompts. With 3D Trimming off (default) only surfaces with free curves on surface can be picked, ... |
| 🟩 | Untrim |  | [TRIM_2027.md](../alias_check/TRIM_2027.md) | Untrim (surfedit.py; Alias' options, alias_check/TRIM_2027.md): Untrim Stages Last (default: back to the trim before the last one) / All (natural boundary); Delete Curves on Surface Used in Trim / Not used in Trim (both off). Smoke tests (history: untrimming an original ... |
| 🟢 | Trim Convert | 0.111.0 | [TRIM_CONVERT_2027.md](../alias_check/TRIM_CONVERT_2027.md) | Trim Convert (checked in Alias, alias_check/TRIM_CONVERT_2027.md): keeps the original's degrees and spans (exact sub-surface for isoparm regions, fitted otherwise) and reports the largest deviation; "Auto spans" refines, "Original structure" off uses 3 × 3 / 5 × 5. Originals ... |
| 🟢 | Shell Stitch | 0.249.0 | [SHELL_STITCH_2027.md](../alias_check/SHELL_STITCH_2027.md) | Shell Stitch (v0.180.0, checked against Alias 2027.1 over the API, alias_check/SHELL_STITCH_2027.md): one shell per set of surfaces connected along edges within the Stitch Tolerance (0.2 mm as Alias), a lone surface its own shell. v0.249.0: Keep Originals (Alias default on, ... |
| 🟢 | Shell Unstitch | 0.294.0 | [SHELL_UNSTITCH_2027.md](../alias_check/SHELL_UNSTITCH_2027.md) | Shell Unstitch (v0.49.0): the picked shells' surfaces back to separate surfaces (out of the shell collection). v0.254.0 (Alias 2027 help): Keep Originals (keeps the shell, its surfaces come out as copies name#2; off by default, as Alias' sh_unstitch_keep_orig 0); smoke test, ... |
| 🟢 | Shell Subtract | 0.296.0 | [SHELL_BOOLEAN_2027.md](../alias_check/SHELL_BOOLEAN_2027.md) | Shell Subtract / Intersect / Union (v0.64.0): pick a surface of each of two closed shells (Shell Stitch); every surface of one shell is intersected with every surface of the other, the chains joined per surface split its trimmed region, and each region is kept by a ray-parity ... |
| 🟢 | Shell Intersect | 0.296.0 | [SHELL_BOOLEAN_2027.md](../alias_check/SHELL_BOOLEAN_2027.md) | Shell Subtract / Intersect / Union (v0.64.0): pick a surface of each of two closed shells (Shell Stitch); every surface of one shell is intersected with every surface of the other, the chains joined per surface split its trimmed region, and each region is kept by a ray-parity ... |
| 🟢 | Shell Union | 0.296.0 | [SHELL_BOOLEAN_2027.md](../alias_check/SHELL_BOOLEAN_2027.md) | Shell Subtract / Intersect / Union (v0.64.0): pick a surface of each of two closed shells (Shell Stitch); every surface of one shell is intersected with every surface of the other, the chains joined per surface split its trimmed region, and each region is kept by a ray-parity ... |
| 🟧 | Planarize Hull | 0.249.0 | [HULL_PLANARIZE_2027.md](../alias_check/HULL_PLANARIZE_2027.md) | Planarize Hull (v0.208.0, alias_check/HULL_PLANARIZE_2027.md): Alias' rule exact for Type All U / All V, Plane Best fit, Project Vector Closest point, Include Edges (every CV row through its end CVs on the least-squares plane about their line); v0.223.0: Project Vector ... |
| 🟢 | Rebuild Surface | 0.163.0 | [REBUILD_SURFACE_2027.md](../alias_check/REBUILD_SURFACE_2027.md) | Rebuild Surface (v0.160.0, alias_check/REBUILD_SURFACE_2027.md): Alias' option box; Uniform rebuild exactly as Alias (U and V, U Only, V Only, degree change); Reduce spans exactly as Alias since v0.161.0 (U and V); Del multi-knots and Match knots exactly as Alias since ... |
| 🟧 | Fit Scan | 0.254.0 |  | Fit Scan (v0.52.0): the picked surface keeps its degrees and knots, its CVs move onto the picked scan mesh (closest-point parameters, least squares with fairness, two passes; Keep Edges option); a flat patch over a sphere-cap scan ends within 0.24 mm of the true sphere. Not ... |
| 🟩 | Refit Surfaces | 0.254.0 |  | Refit Surfaces (v0.254.0, meshfit.py, palette Surface Edit after Fit Scan; Alias 2027 help, prefs mo_refitsrfs_*): pick surfaces and the scan mesh; each keeps its degrees (raised exactly to Minimum Degree, default 1), spans and knots, its CVs fitted to the scan points over ... |
| 🟩 | Set Visual Surface Orientation | 0.148.0 |  | Set Visual / Set Geometric Surface Orientation (v0.148.0, orient.py, palette Surface Edit; Alias' tool clips: "Left-click the surface to orient the normal towards the camera. Middle-click the surface to orient it away from the camera"): a click tool that stays on (Esc / Enter ... |
| 🟩 | Set Geometric Surface Orientation | 0.148.0 |  | Set Visual / Set Geometric Surface Orientation (v0.148.0, orient.py, palette Surface Edit; Alias' tool clips: "Left-click the surface to orient the normal towards the camera. Middle-click the surface to orient it away from the camera"): a click tool that stays on (Esc / Enter ... |
| 🟢 | Unify Surface Orientation | 0.179.0 | [UNIFY_2027.md](../alias_check/UNIFY_2027.md) | Unify Surface Orientation (v0.179.0, checked against Alias 2027.1 over the API, alias_check/UNIFY_2027.md): sets of surfaces connected by shared edges (gap below 0.2 mm; a corner alone does not connect) follow the first picked surface of each set (not forced outward); ... |
| 🟩 | Reverse Visual Surface Orientation |  | [ORIENTATION_2027.md](../alias_check/ORIENTATION_2027.md) | Reverse Surface Orientation. Compared 2026-12-08 (alias_check/ORIENTATION_2027.md): Alias' Reverse Visual Surface Orientation only sets a per-surface visual flag (CVs and knots kept) and Reverse Surface UV reverses U and flips that flag back; Surfcore has no visual flag and ... |
| 🟢 | NURBS to Bezier | 0.182.0 | [NURBS_TO_BEZIER_2027.md](../alias_check/NURBS_TO_BEZIER_2027.md) | NURBS to Bezier (v0.182.0, checked against Alias 2027.1 in its UI, alias_check/NURBS_TO_BEZIER_2027.md): one single-span surface per span, named surface, surface#2 ... in Alias' order (v outer, u inner), each keeping its span's knot range; options Surfaces Selected / Global, ... |

</details>

## Mesh

![Mesh](status/mesh.svg)

<details><summary>Notes</summary>

| | Tool | Version | Alias | Note |
|---|---|---|---|---|
| 🟧 | NURBS to Mesh | 0.47.0 |  | Mesh tools (v0.47.0, Blender's mesh functions under Alias' names and defaults): NURBS to Mesh (trimmed tessellation, shared edges welded), Mesh Subset, Mesh Project Curve (along the view), Mesh Boundaries (borders as curves), Mesh Smooth (4 iterations, borders fixed), Mesh ... |
| 🟩 | Cloud to Mesh | 0.140.0 |  | Cloud to Mesh (v0.140.0, meshtools.py; Alias' tool clip: "Converts cloud data to a mesh for processing and editing with Alias mesh tools"; options and defaults from Alias' prefs: Vertex Tolerance 0, Limit Edge Length off, Max Edge Length 0.5 mm, Max Hole Edges 30, Unify ... |
| 🟩 | Displacement Map to Mesh | 0.142.0 |  | Displacement Map to Mesh (v0.142.0, meshtools.py surfcore.disp_map_to_mesh; Alias' tool clip: "Converts a displacement map on a NURBS surface into mesh geometry"; options from Alias' prefs: Displacement Detail 40, Tolerance 0.05 mm): Blender's displacement map is the surface ... |
| 🟩 | Subdiv to Mesh | 0.142.0 |  | Subdiv to Mesh (v0.142.0, meshtools.py; Alias' tool clip: "Converts subdivision objects to mesh objects"; option from Alias' prefs: Subdivisions 3): Blender's subdivision objects are meshes with a Subdivision Surface modifier; each picked one becomes a new mesh '<name> mesh', ... |
| 🟧 | Mesh Subset | 0.47.0 |  | Mesh tools (v0.47.0, Blender's mesh functions under Alias' names and defaults): NURBS to Mesh (trimmed tessellation, shared edges welded), Mesh Subset, Mesh Project Curve (along the view), Mesh Boundaries (borders as curves), Mesh Smooth (4 iterations, borders fixed), Mesh ... |
| 🟢 | Mesh Merge | 0.297.0 | [MESH_MERGE_2027.md](../alias_check/MESH_MERGE_2027.md) | Mesh Merge, Mesh Weld Vertices (v0.134.0, evaluate.py / meshtools.py; Alias' tool clips: Mesh Merge "combines smaller meshes into one large mesh ... the normals are preserved", Mesh Weld Vertices "merges all coincident vertices ... normals are averaged"). Mesh Merge joins ... |
| 🟩 | Mesh Cut | 0.134.0 |  | Mesh Cut (v0.134.0, meshtools.py; Alias' tool clips: Mesh Cut "splits a mesh into components ... along degree 1 curves-on-mesh ... components ... do not constitute separate meshes"). Mesh Cut: pick the mesh and curves on it (from Mesh Project Curve or Mesh Intersect); each ... |
| 🟧 | Mesh Project Curve | 0.47.0 |  | Mesh tools (v0.47.0, Blender's mesh functions under Alias' names and defaults): NURBS to Mesh (trimmed tessellation, shared edges welded), Mesh Subset, Mesh Project Curve (along the view), Mesh Boundaries (borders as curves), Mesh Smooth (4 iterations, borders fixed), Mesh ... |
| 🟩 | Mesh Project Normal | 0.140.0 |  | Mesh Project Normal (v0.140.0, meshtools.py; Alias' tool clip: "Projects a curve normal (perpendicular) to one or more meshes. The result of the projection is a degree 1 NURBS curve on the mesh. Construction history is supported so that if the input curve is modified, the ... |
| 🟧 | Mesh Intersect | 0.134.0 |  | Mesh Intersect (v0.48.0): curves where two meshes cross (triangle pairs from Blender's BVH tree, the segments chained): two spheres give one closed curve. v0.134.0: as Alias ("two sets of meshes, or one set of meshes and one set of NURBS surfaces") meshes and surfaces too (a ... |
| 🟩 | Mesh Extract Theoretical Intersection | 0.142.0 |  | Mesh Extract Theoretical Intersection (v0.142.0, meshtools.py; Alias: MeshFeatureCurves; tool clip: "Creates theoretical intersection curves on a mesh that can later be used for surface development. You can also create feature curves approximations"; options from Alias' ... |
| 🟧 | Mesh Boundaries | 0.47.0 |  | Mesh tools (v0.47.0, Blender's mesh functions under Alias' names and defaults): NURBS to Mesh (trimmed tessellation, shared edges welded), Mesh Subset, Mesh Project Curve (along the view), Mesh Boundaries (borders as curves), Mesh Smooth (4 iterations, borders fixed), Mesh ... |
| 🟧 | Mesh Smooth | 0.47.0 |  | Mesh tools (v0.47.0, Blender's mesh functions under Alias' names and defaults): NURBS to Mesh (trimmed tessellation, shared edges welded), Mesh Subset, Mesh Project Curve (along the view), Mesh Boundaries (borders as curves), Mesh Smooth (4 iterations, borders fixed), Mesh ... |
| 🟧 | Mesh Reduce | 0.47.0 |  | Mesh tools (v0.47.0, Blender's mesh functions under Alias' names and defaults): NURBS to Mesh (trimmed tessellation, shared edges welded), Mesh Subset, Mesh Project Curve (along the view), Mesh Boundaries (borders as curves), Mesh Smooth (4 iterations, borders fixed), Mesh ... |
| 🟧 | Mesh Hole Fill | 0.47.0 |  | Mesh tools (v0.47.0, Blender's mesh functions under Alias' names and defaults): NURBS to Mesh (trimmed tessellation, shared edges welded), Mesh Subset, Mesh Project Curve (along the view), Mesh Boundaries (borders as curves), Mesh Smooth (4 iterations, borders fixed), Mesh ... |
| 🟩 | Mesh Bridge | 0.141.0 |  | Mesh Bridge (v0.141.0, meshtools.py; Alias' tool clip: "Builds small 'bridges' across gaps within a mesh. Use this tool to [build] two or more bridges across a gap so you can patch the remaining holes using Mesh Hole Fill"; Alias has no options for it): a click tool (palette ... |
| 🟢 | Mesh Weld Vertices | 0.297.0 | [MESH_MERGE_2027.md](../alias_check/MESH_MERGE_2027.md) | Mesh Merge, Mesh Weld Vertices (v0.134.0, evaluate.py / meshtools.py; Alias' tool clips: Mesh Merge "combines smaller meshes into one large mesh ... the normals are preserved", Mesh Weld Vertices "merges all coincident vertices ... normals are averaged"). Mesh Merge joins ... |
| 🟧 | Mesh Repair | 0.47.0 |  | Mesh tools (v0.47.0, Blender's mesh functions under Alias' names and defaults): NURBS to Mesh (trimmed tessellation, shared edges welded), Mesh Subset, Mesh Project Curve (along the view), Mesh Boundaries (borders as curves), Mesh Smooth (4 iterations, borders fixed), Mesh ... |
| 🟩 | Mesh Collar | 0.142.0 |  | Mesh Collar (v0.142.0, meshtools.py; Alias' tool clip: "Creates a collar NURBS surface along any boundary of a mesh, or curve on mesh. The collar surface is fitted to the mesh along the selected curve (edge or otherwise) and provides continuity information along that curve, ... |
| 🟧 | Mesh Offset | 0.47.0 |  | Mesh tools (v0.47.0, Blender's mesh functions under Alias' names and defaults): NURBS to Mesh (trimmed tessellation, shared edges welded), Mesh Subset, Mesh Project Curve (along the view), Mesh Boundaries (borders as curves), Mesh Smooth (4 iterations, borders fixed), Mesh ... |
| 🟧 | Mesh Stitch | 0.47.0 |  | Mesh tools (v0.47.0, Blender's mesh functions under Alias' names and defaults): NURBS to Mesh (trimmed tessellation, shared edges welded), Mesh Subset, Mesh Project Curve (along the view), Mesh Boundaries (borders as curves), Mesh Smooth (4 iterations, borders fixed), Mesh ... |
| 🟧 | Reverse Mesh Orientation | 0.47.0 |  | Mesh tools (v0.47.0, Blender's mesh functions under Alias' names and defaults): NURBS to Mesh (trimmed tessellation, shared edges welded), Mesh Subset, Mesh Project Curve (along the view), Mesh Boundaries (borders as curves), Mesh Smooth (4 iterations, borders fixed), Mesh ... |
| 🟩 | Mesh Positioning | 0.142.0 |  | Mesh Positioning (v0.142.0, meshtools.py; Alias: MeshAlignment; tool clip: "Aligns a scanned source mesh (from some area of an object) to a destination mesh (or surface) by specifying regions where the data matches on both. This is useful for updating a digital model based on ... |
| 🟩 | Mesh Edge Reconstruct | 0.142.0 |  | Mesh Edge Reconstruct (v0.142.0, meshtools.py; Alias: MeshSharpen; tool clip: "Creates clean sharp edges over areas of high curvature in a mesh, or reconstructs the edge where two meshes meet, or the edge where a mesh meet one or more surfaces. The edges on the mesh(es) are ... |
| 🟩 | Mesh Patch | 0.142.0 |  | Mesh Patch (v0.142.0, meshtools.py; Alias' tool clip: "Fills holes in meshes while recognizing the curvature characteristics of the surrounding area. As with the Mesh Hole Fill tool, the boundary must be a closed region"; options from Alias' prefs: Tessellation Size 1 mm, ... |

</details>

## Construction

![Construction](status/construction.svg)

<details><summary>Notes</summary>

| | Tool | Version | Alias | Note |
|---|---|---|---|---|
| 🟩 | Point | 0.39.0 |  | Construction (v0.14.0): Point, Vector, Plane, and Set Construction Plane. Toggle Construction Plane (set plane <-> ground) and Grid Preset (1 to 1000 mm for Alt snapping and the view grid) in v0.39.0. |
| 🟩 | Vector | 0.39.0 |  | Construction (v0.14.0): Point, Vector, Plane, and Set Construction Plane. Toggle Construction Plane (set plane <-> ground) and Grid Preset (1 to 1000 mm for Alt snapping and the view grid) in v0.39.0. |
| 🟩 | Plane | 0.39.0 |  | Construction (v0.14.0): Point, Vector, Plane, and Set Construction Plane. Toggle Construction Plane (set plane <-> ground) and Grid Preset (1 to 1000 mm for Alt snapping and the view grid) in v0.39.0. |
| 🟩 | Set Construction Plane | 0.39.0 |  | Construction (v0.14.0): Point, Vector, Plane, and Set Construction Plane. Toggle Construction Plane (set plane <-> ground) and Grid Preset (1 to 1000 mm for Alt snapping and the view grid) in v0.39.0. |
| 🟩 | Toggle Construction Plane | 0.39.0 |  | Construction (v0.14.0): Point, Vector, Plane, and Set Construction Plane. Toggle Construction Plane (set plane <-> ground) and Grid Preset (1 to 1000 mm for Alt snapping and the view grid) in v0.39.0. |
| 🟩 | Grid Preset | 0.39.0 |  | Construction (v0.14.0): Point, Vector, Plane, and Set Construction Plane. Toggle Construction Plane (set plane <-> ground) and Grid Preset (1 to 1000 mm for Alt snapping and the view grid) in v0.39.0. |

</details>

## Locators

![Locators](status/locators.svg)

<details><summary>Notes</summary>

| | Tool | Version | Alias | Note |
|---|---|---|---|---|
| 🟧 | Move Locator | 0.129.0 |  | Locators Distance, Angle, Radius, Closest Point (v0.36.0): click tools with snapping; the locator stays as an object and shows its value (mm) in the view. v0.129.0: they belong to the geometry as in Alias (checked: Alias' Distance locator, put on two surfaces, moved with ... |
| 🟧 | Annotate | 0.129.0 |  | Locators Distance, Angle, Radius, Closest Point (v0.36.0): click tools with snapping; the locator stays as an object and shows its value (mm) in the view. v0.129.0: they belong to the geometry as in Alias (checked: Alias' Distance locator, put on two surfaces, moved with ... |
| 🟢 | Distance | 0.284.0 | [LOCATORS_2027.md](../alias_check/LOCATORS_2027.md) | Locator values Distance, Angle, Radius: compared with Alias 2027.1 in v0.284.0 (alias_check/LOCATORS_2027.md: AlDistanceLocator / AlAngleLocator on curve points, AlRadialLocator at three curve parameters): distance, the angle at the middle point, the curvature radius and its ... |
| 🟢 | Angle | 0.284.0 | [LOCATORS_2027.md](../alias_check/LOCATORS_2027.md) | Locator values Distance, Angle, Radius: compared with Alias 2027.1 in v0.284.0 (alias_check/LOCATORS_2027.md: AlDistanceLocator / AlAngleLocator on curve points, AlRadialLocator at three curve parameters): distance, the angle at the middle point, the curvature radius and its ... |
| 🟢 | Radius | 0.284.0 | [LOCATORS_2027.md](../alias_check/LOCATORS_2027.md) | Locator values Distance, Angle, Radius: compared with Alias 2027.1 in v0.284.0 (alias_check/LOCATORS_2027.md: AlDistanceLocator / AlAngleLocator on curve points, AlRadialLocator at three curve parameters): distance, the angle at the middle point, the curvature radius and its ... |
| 🟧 | Closest Point | 0.129.0 |  | Locators Distance, Angle, Radius, Closest Point (v0.36.0): click tools with snapping; the locator stays as an object and shows its value (mm) in the view. v0.129.0: they belong to the geometry as in Alias (checked: Alias' Distance locator, put on two surfaces, moved with ... |
| 🟩 | Deviation | 0.104.0 |  | Deviation, Dynamic Section, Check Model, Deviation Map. v0.104.0: they respect trims. Dynamic Section keeps only the parts of each section on the trimmed surface (the ends found on the trim boundary); Deviation and Deviation Map sample the measured surface inside its trim and ... |
| 🟢 | Curve to Curve | 0.284.0 | [LOCATORS_2027.md](../alias_check/LOCATORS_2027.md) | Deviation locators Curve to Curve, Curve to Surface, Surface to Surface: compared with Alias 2027.1 in v0.284.0 (alias_check/LOCATORS_2027.md: Alias' Min/Max locators over the MCP on two cubic curves, a degree-2 bump and a bilinear surface): min and max equal Alias' to 1e-6 ... |
| 🟢 | Surface to Surface | 0.284.0 | [LOCATORS_2027.md](../alias_check/LOCATORS_2027.md) | Deviation locators Curve to Curve, Curve to Surface, Surface to Surface: compared with Alias 2027.1 in v0.284.0 (alias_check/LOCATORS_2027.md: Alias' Min/Max locators over the MCP on two cubic curves, a degree-2 bump and a bilinear surface): min and max equal Alias' to 1e-6 ... |
| 🟢 | Curve to Surface | 0.284.0 | [LOCATORS_2027.md](../alias_check/LOCATORS_2027.md) | Deviation locators Curve to Curve, Curve to Surface, Surface to Surface: compared with Alias 2027.1 in v0.284.0 (alias_check/LOCATORS_2027.md: Alias' Min/Max locators over the MCP on two cubic curves, a degree-2 bump and a bilinear surface): min and max equal Alias' to 1e-6 ... |
| 🟩 | Mesh to Surface | 0.149.0 |  | Mesh to Surface deviation (v0.149.0, diagnose.py, palette Locators after Curve to Surface): deviation from the picked mesh's vertices (a scan; thinned evenly above 20 000) to the picked surface, its trim respected; min / max / mean marks and whiskers at the vertices; a live ... |
| 🟩 | Object to Plane | 0.147.0 |  | Object to Plane (v0.147.0, diagnose.py, palette Locators after Curve to Surface; Alias' tool clip: "Adds a measurement showing the minimum and maximum deviation between a construction plane and a curve, surface, or mesh ... labeling the minimum, maximum, and mean ... a ... |
| 🟧 | Curve Curvature | 0.105.0 |  | Surface and Curve Continuity, Highlights (zebra), Curvature (combs), Gap Check. Zebra: see Diagnostic Shade > Horizontal/Vertical. Gap Check v0.105.0 (Alias 2025+: "uses a guide curve to measure the gap between surfaces, and then displays the maximum and minimum gap values on ... |
| 🟧 | Gap Check | 0.105.0 |  | Surface and Curve Continuity, Highlights (zebra), Curvature (combs), Gap Check. Zebra: see Diagnostic Shade > Horizontal/Vertical. Gap Check v0.105.0 (Alias 2025+: "uses a guide curve to measure the gap between surfaces, and then displays the maximum and minimum gap values on ... |

</details>

## Evaluate

![Evaluate](status/evaluate.svg)

<details><summary>Notes</summary>

| | Tool | Version | Alias | Note |
|---|---|---|---|---|
| 🟧 | Surface Continuity | 0.145.0 | [DIAGNOSTICS_2027.md](../alias_check/DIAGNOSTICS_2027.md) | Curve to Curve / Curve to Surface / Surface to Surface deviation and Surface / Curve Continuity (v0.92.0, diagnose.py; option names and defaults read in Alias, alias_check/DIAGNOSTICS_2027.md): deviation locators with min / max / mean labels (Show Min. / Max. on, Mean off) ... |
| 🟧 | Curve Continuity | 0.145.0 | [DIAGNOSTICS_2027.md](../alias_check/DIAGNOSTICS_2027.md) | Curve to Curve / Curve to Surface / Surface to Surface deviation and Surface / Curve Continuity (v0.92.0, diagnose.py; option names and defaults read in Alias, alias_check/DIAGNOSTICS_2027.md): deviation locators with min / max / mean labels (Show Min. / Max. on, Mean off) ... |
| 🟧 | Highlights | 0.105.0 |  | Surface and Curve Continuity, Highlights (zebra), Curvature (combs), Gap Check. Zebra: see Diagnostic Shade > Horizontal/Vertical. Gap Check v0.105.0 (Alias 2025+: "uses a guide curve to measure the gap between surfaces, and then displays the maximum and minimum gap values on ... |
| 🟧 | Curvature | 0.105.0 |  | Surface and Curve Continuity, Highlights (zebra), Curvature (combs), Gap Check. Zebra: see Diagnostic Shade > Horizontal/Vertical. Gap Check v0.105.0 (Alias 2025+: "uses a guide curve to measure the gap between surfaces, and then displays the maximum and minimum gap values on ... |
| 🟩 | Dynamic Section | 0.104.0 |  | Deviation, Dynamic Section, Check Model, Deviation Map. v0.104.0: they respect trims. Dynamic Section keeps only the parts of each section on the trimmed surface (the ends found on the trim boundary); Deviation and Deviation Map sample the measured surface inside its trim and ... |
| 🟧 | Min/Max Curvature | 0.284.0 | [LOCATORS_2027.md](../alias_check/LOCATORS_2027.md) | Min/Max Curvature and Mass Properties (v0.36.0): curvature extremes of curves and surfaces (principal curvatures on a grid) with locators there; length, trimmed area, centroid and enclosed volume (text 'Surfcore Mass Properties'). v0.284.0: the curve length is exact ... |
| 🟧 | Mass Properties | 0.284.0 | [LOCATORS_2027.md](../alias_check/LOCATORS_2027.md) | Min/Max Curvature and Mass Properties (v0.36.0): curvature extremes of curves and surfaces (principal curvatures on a grid) with locators there; length, trimmed area, centroid and enclosed volume (text 'Surfcore Mass Properties'). v0.284.0: the curve length is exact ... |
| 🟩 | Check Model | 0.104.0 |  | Deviation, Dynamic Section, Check Model, Deviation Map. v0.104.0: they respect trims. Dynamic Section keeps only the parts of each section on the trimmed surface (the ends found on the trim boundary); Deviation and Deviation Map sample the measured surface inside its trim and ... |
| 🟩 | Deviation Map | 0.104.0 |  | Deviation, Dynamic Section, Check Model, Deviation Map. v0.104.0: they respect trims. Dynamic Section keeps only the parts of each section on the trimmed surface (the ends found on the trim boundary); Deviation and Deviation Map sample the measured surface inside its trim and ... |
| 🟩 | Dynamic Measurement | 0.148.0 |  | Dynamic Measurement (v0.148.0, dynmeasure.py, palette Evaluate; Alias' tool clip: "Quickly measures distances. It is especially useful on shaded models during design reviews"): press on the model and drag; the distance and its X / Y / Z parts (mm) are drawn and shown in the ... |
| 🟩 | Visual Clip | 0.146.0 |  | Visual Clip (v0.146.0, visualclip.py, palette Evaluate; Alias' tool clip: "Lets you visually clip the wireframe and shaded model, leaving the sections visible"; Alias' defaults: Visual Clip off, Flip off, Clip Offset off / 10 mm, Capping on): every 3D view is clipped at a ... |
| 🟩 | Random Color | 0.128.0 | [MULTI_COLOR_2027.md](../alias_check/MULTI_COLOR_2027.md) | Diagnostic Shade > Random Color (v0.128.0, alias_check/MULTI_COLOR_2027.md; palette Evaluate > Random Color): every surface in a colour of its own, Color Saturation 0.8 as Alias; the colours come from the surface names (stable), not Alias' random sequence. Smoke test. |
| 🟩 | Light Tunnel | 0.145.0 |  | Diagnostic Shade > Light Tunnel (v0.142.0, lighttunnel.py; palette Evaluate > Light Tunnel; Alias' tool clip: "Creates linear reflections on the model by surrounding it in a cylindrical tunnel of long lights"; settings from Alias' prefs: Number of Bands 10, Band Width 0.2, ... |
| 🟩 | Clay w/ AO | 0.133.0 |  | Diagnostic Shade > Clay w/ AO (v0.133.0, clayshade.py; palette Evaluate > Clay w/ AO): the model in Alias' clay colour (126, 97, 75) with occlusion, using Blender's Solid shading with cavity (Concentration 0.3, Contrast 1.0 as Alias' defaults, mapped onto the cavity ... |
| 🟩 | User Defined Texture | 0.145.0 |  | Diagnostic Shade > User Defined Texture (v0.142.0, usertexture.py; palette Evaluate; Alias' tool clip: "Displays a user-defined texture reflected on the selected surfaces. Use one of the default textures or load one of your own in the Shader Settings"): the texture reflected ... |
| 🟩 | Box Mode | 0.142.0 |  | Diagnostic Shade > Box Mode (v0.142.0, boxmode.py; palette Evaluate; Alias' tool clip: "Shades the subdivision control cage in a flat default material ... for detecting surface quality problems such as odd-sized faces, zigzagging edge loops"; settings from Alias' prefs: Color ... |
| 🟢 | Show Orientation | 0.127.0 | [MULTI_COLOR_2027.md](../alias_check/MULTI_COLOR_2027.md) | Diagnostic Shade > Multi Color > Show Orientation (v0.127.0, alias_check/MULTI_COLOR_2027.md; palette Evaluate > Show Orientation): every surface in its own colour, the side against its normals dark red as Alias (Geometric; Visual is the same in Surfcore); checked on Alias' ... |
| 🟢 | Horizontal/Vertical | 0.145.0 | [ZEBRA_2027.md](../alias_check/ZEBRA_2027.md) | Diagnostic Shade > Horizontal/Vertical (zebra; v0.126.0, alias_check/ZEBRA_2027.md; palette Evaluate > Zebra stripes and Highlights): Alias' rule, an OpenGL sphere map of the eye-space reflection: BW Horz / BW Vert (16 stripe pairs, Color 1 black / Color 2 white, Thickness 1, ... |
| 🟢 | Iso Angle | 0.145.0 | [ISO_ANGLE_2027.md](../alias_check/ISO_ANGLE_2027.md) | Diagnostic Shade > Iso Angle (v0.125.0, alias_check/ISO_ANGLE_2027.md; palette Evaluate > Iso Angle): highlights from a light beam as Alias, all from n . v mirrored about 0: Map Type Single (white band \|n . v\| <= Width / 180, Width 4, Blur tail 0.76 exp(-d / 0.7 Blur)), ... |
| 🟢 | Isophotes | 0.123.0 | [ISOPHOTES_2027.md](../alias_check/ISOPHOTES_2027.md) | Diagnostic Shade > Isophotes (v0.123.0, alias_check/ISOPHOTES_2027.md; palette Evaluate > Isophotes): thin lines of equal brightness for a light vector, as Alias: lines where n . v = -1 + (2k+1)/Count (Count 8: +-0.125 .. +-0.875), Thickness x the line spacing wide, Sharpness ... |
| 🟢 | Draft Angle | 0.145.0 | [DRAFT_EVAL_2027.md](../alias_check/DRAFT_EVAL_2027.md) | Diagnostic Shade > Surface Evaluation > Draft Angle (v0.120.0, alias_check/DRAFT_EVAL_2027.md; palette Evaluate > Draft Angle): the draft angle asin(n . d) against the pull direction (default +Z; X / Y / Z / View buttons or typed) colours the surfaces flat as Alias: blue ... |
| 🟢 | Curvature Evaluation | 0.119.0 | [CURVATURE_EVAL_2027.md](../alias_check/CURVATURE_EVAL_2027.md) | Diagnostic Shade > Curvature Evaluation (v0.119.0, alias_check/CURVATURE_EVAL_2027.md; palette Evaluate > Curvature Evaluation): the surfaces are coloured flat by their curvature with Alias' default radius ramp (11 colours, magenta - blue - cyan - green 'flat' - yellow - ... |

</details>
