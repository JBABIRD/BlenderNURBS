# Release notes

What changed in each published version, newest first. More detail, tool by tool: [alias-tool-catalogue.md](alias-tool-catalogue.md).
A fixed security problem is named in the notes of the version that fixes it.

## v0.499.0 (2027-01-01)

**Fill Surface for the holes of removed fillets; fillets follow while their own CVs are shown**

- Fill Surface: the picked edges may be longer than the hole, only the pieces round it are used (before, such edges were refused or gave a surface far off).
- A small open end, e.g. the end edge of a fillet that was not picked, is closed with a curve and told. For a larger gap the message names the two edges beside it.
- Sides the hole does not leave tangentially, as the faces at a fillet's ends, are met in position only and named; a continuity set for a side by hand stays.
- Where G2 makes the surface fold, G1 and then G0 is built, and the note says so. Spans go where the edges bend.
- History: fillets, blends and other built surfaces follow their inputs at once while their own CVs are shown in Pick CV. Before, they waited until that mode was left. Changes made by hand, undo and redo are kept.

- Known: one surface cannot follow a hole that crosses a sharp edge; fill it in two pieces.

- Tested on Blender 5.3 and 5.2: 0 failed.

## v0.498.0 (2027-01-01)

**Buttons for the Shader Library and the Variants**

- Two buttons at the very top of the sidebar tab Surfacing, always there: Shaders opens and closes the Shader Library, Variants the switches and Variant Sets. A button is pressed while its panel is open.
- The entries in the menus Visualization and Windows and in the palette stay.
- README: group the surfaces of one version first, then Create Switch.

- Tested on Blender 5.3 and 5.2: 0 failed.

## v0.497.0 (2026-12-30)

**Fill Surface**

- New tool Fill Surface (palette tab Surfaces, after Multi Blend): one smooth surface for a hole with any number of sides.
- Pick the edges round the hole; one trimmed edge brings its whole loop. Curves inside the hole are guides.
- G0, G1 or G2 for all sides, or for each side by itself.
- Starts with as few CVs as possible and adds more only until the tolerances are kept; degree and spans can be limited, and the note tells what deviation is left.
- Where the surroundings do not allow G2, the edges and tangents are kept and the note says so. What one surface cannot fill is refused.
- With history and Query Edit.

- Known: a deep dome filled from its rim alone comes out flatter; a guide curve gives it its height.

- Tested on Blender 5.3 and 5.2: 0 failed.

## v0.496.0 (2026-12-30)

**Design Helper: Pendulum Test, Lamp Visibility and Radar Area; parts lists and public builds**

- Pendulum Test: the impactor of UN R42 at the front and rear, straight and at both corners, and how many mm it can go in before it touches a lamp, the bonnet, the grille or the tailgate. Worst Place looks for the sideways place with the least way to a lamp.
- Lamp Visibility: the angles of UN R48 (or FMVSS 108) in which a lamp has to be seen, what hides it there and up to which angle it is free.
- Radar Area: where the skin at the car's corners suits a radar behind it (at least 5 degrees from the vertical, no radius under 250 mm), and whether an area is big enough once the sensor's cone is entered.
- All three follow the model. Design aids, no proof of approval; not tried on a real car's data.
- Each package has the list of its software parts beside it (SBOM, CycloneDX). GitHub runs tests and security checks and builds the packages from the source at every push.
- New: CONTRIBUTING.md, docs/release_notes.md.
- Tested on Blender 5.3 and 5.2 LTS.

## v0.495.0 (2026-12-30)

**Pick B-Side, Qcheck (Unify Object Normals, Surface Checker) and Design Helper**

- Pick B-Side: one click picks the whole inner side of a part with a wall thickness, with its ribs and the narrow faces of the material thickness.
- Unify Object Normals: all normals of an object made to agree and turned to the outside in one click; once more turns them all round.
- Surface Checker: a finished part against the limits of a phase (Concept, Development, Class A, Final Release, all editable): G0 to G3, mini edges, duplicates, flipped and folded surfaces and more, with marks in the view and a report.
- Inversions: closed areas of an outward curved skin that are hollow in every direction, like a shallow lake, with their depth; a recommendation, never a fault. The Hollow Map shows where a valley is about to become one.
- Design Helper: the lines of the pedestrian rules (UN R127) on a car's front, live on the model: bonnet side line with an addition for the real car, joined with the line 1000 mm from the ground, bumper lines, wrap around distances, head areas; also as curves. A design aid, no proof of approval.
- Delete: many surfaces go in one step (5246 surfaces in 0.4 s, 45 s before).
- Security: a Surfcore marking menu file from somebody else could start any Blender command behind any label; now only Surfcore's own commands and a short list of Blender's are taken. New security review (docs/security_review_2026-12-30.md).
- Tested on Blender 5.3 and 5.2 LTS.

## v0.494.0 (2026-12-29)

**Advanced switch solution and Shader Library in Surfcore Exchange too**

- Advanced switches: flip between versions of a part or whole models, switches in switches, Variant Sets that connect several switches (and materials) to one button or key, New Version.
- Surfcore Exchange (import / export only) has a sidebar tab with the panels Variants and Shader Library: the same commands, keys and 78 shaders as in Surfcore Surfacing.
- Files with switches and shaders open in either add-on; when Surfcore Surfacing takes the objects over, versions, Variant Sets and materials stay.
- IGES and STEP: Visible writes the shown versions, All writes every version, with the shaders' colours.
- New Version in Exchange copies the surfaces: it has no construction history.
- Tested on Blender 5.3 and 5.2 LTS.

## v0.493.0 (2026-12-29)

**Switches and Variant Sets**

- Switch: a node that shows one of its children at a time, in the view and in renders: versions of a part or whole models. Switches in switches work.
- Variants panel: a click shows a state; !All, !None, !Next, !Previous, a default state, hotkeys.
- Variant Sets: a state for every switch (and materials, if wanted), brought back with a click or a key.
- New Version (Surfcore's own): a copy of the shown version with its construction history.
- STEP and IGES: Visible and Selected leave hidden versions out, All writes them.
- Older files keep their shapes. Tested on Blender 5.3 and 5.2 LTS.

## v0.492.0 (2026-12-29)

**Align with Auto Detect; Enter repeats the last tool; Fit Curve closer to Alias and much faster**

- Align: one click near an edge finds the best master beside it (surface edge, trimmed edge or free curve) and shows the result at once. Tab: the next one, Enter: accept. Partial switches on by itself when the master edge is much longer.
- Repeat Last Tool: Enter in the 3D view while no tool runs starts the last tool again for new picks.
- Fit Curve and Project's Curve Fit: closer to Alias 2027.1, above all for gentle curves; usually about 1 ms instead of 21 ms, and the fit follows while a CV is dragged.
- Fixed: Deviation, Closest Point and other measuring tools sometimes took the farther of two places at nearly the same distance.
- Older files keep their shapes. Tested on Blender 5.3 and 5.2 LTS.

## v0.491.0 (2026-12-29)

**Blender 5.3; New Sketch Curve gives Alias' curve; Mesh Patch divided cell by cell**

- Developed and tested on Blender 5.3 from now on, tested on 5.2 LTS too. Fixed in 5.3: Zebra and User Defined Texture (the reflection did not reach them), points drawn in the view (one pixel large: Trim Surface's marks, the clicked points of the mesh tools, the CVs of Soft Proportional Modification).
- New Sketch Curve: 26 of 28 strokes of a blind test have Alias 2027.1's CVs, 7 of 8 in perspective views.
- Mesh Patch: finer triangles where the mesh bends, as in Alias.
- Icons of Circle and Transform CV in the toolbar (empty before). Older files keep their shapes.

## v0.490.0 (2026-12-28)

**Move in perspective as Alias, shader tools and palette compared, large models faster**

- Move in a perspective view goes as far as in Alias 2027.1 (20 recorded drags within 0.001 mm). Before, in millimetre scenes with more than about a metre in view, or with the pivot behind the viewer, a sideways drag moved nothing.
- Apply Shaders, Shader Editor, Default Shader, the palette's order and groups compared with Alias 2027.1; new surfaces get the current shader once one was chosen in the file.
- Tool Options opens at the start of tools with a control window; what is set there while a tool waits counts for the run.
- New Sketch Curve: Alias' fit, the tolerance follows the zoom. Mesh Patch: Max edge length as Alias, closer to its shape.
- 5000 surfaces: box pick ten times, IGES export three times, STEP export six times as fast. Older files keep their shapes.

## v0.489.0 (2026-12-28)

**Non Proportional View, Mouse Sensitivity, 18 more shaders, more tools exactly as Alias 2027.1**

- Set / Toggle Non Proportional View: drag a box, it fills the view, across and up each by its own scale; curves, edges, combs and CVs, picking and moving CVs work in it.
- Mouse Sensitivity for Move, Rotate and Scale; Shift while dragging: ten times finer.
- Shader Library: 78 shaders, new category Grille.
- As Alias 2027.1: Attach's ends by the clicks, Intersect on trimmed surfaces, Tubular Offset's factors, Skin's clicks, Profile Blend with one span, Panel Gap over several curves, Radial draft's Refit, Retain Vector, Fit Curve's clicks, box drags for edges, Trim Convert and Rebuild Surface at a point, Align's attach point, Project along a picked vector.
- Gap Check's and Surface Continuity's locators follow; Axis Constrained Tumble. Older files keep their shapes.

## v0.488.0 (2026-12-27)

**Attach on clicked edges, Extend Along Edge, Curve Planarize's User Defined Plane and Transform Curve's Rotate on a rail as Alias 2027.1**

- Attach for surfaces joins the edges that were clicked, else the closest ones; U and V stay the first surface's.
- Extend Along Edge: the rows between the side edges as Alias, also on tubes.
- Curve Planarize: straight onto the construction plane, which can be picked with the curves.
- Transform Curve: Rotate with a snap turns the curve until it passes through the snapped point.
- Multi Blend: Edge Continuity G2 works with two sides (Surfcore's own solver). Intersect compared, unchanged. Older files keep their shapes.

## v0.487.0 (2026-12-27)

**Curve Fillet in space, Tubular Offset's ends and Freeform Curve Blend with a flipped side as Alias 2027.1**

- Curve Fillet: curves that do not lie in one plane (at most 0.09 mm from Alias, before up to 5.6; G2 Curvature / Arc still 0.58).
- Tubular Offset: how far tube and groove run past the rail's ends on curved plates and at trim edges; the lines end at the trim edge.
- Freeform Curve Blend: one side flipped keeps the handles. Project compared on curved plates, unchanged. Older files keep their shapes.

## v0.486.0 (2026-12-27)

**Fit Scan fits several neighbouring surfaces together with G0, G1 or G2 joints; Trim Surface names the gap between trimming curves**

- Fit Scan: pick several surfaces and the scan; common edges are joined exactly, degrees and spans stay, picked surfaces can stay as they are.
- One picked surface is fitted as before.
- Trim Surface: curves that do not divide the surface: the two curves, the gap and the place are told, a red mark in the view.

## v0.485.0 (2026-12-27)

**Eleven tools compared with Alias again, tools used step by step with the mouse, shell operations right on hard parts**

- Align, Multi-Surface Draft, Skin, Rail, Fillet and Tube Flange, Symmetric Fillet, Round and Freeform Blend closer to Alias 2027.1.
- Every tool started with Go has its own undo step and options window; shell booleans on touching and far away parts.
- Existing histories keep their shape.

## v0.484.0 (2026-12-27)

**Nine tools compared with Alias again, surfaces that end in a point as inputs, large fits up to 50 times as fast**

- Align, Square G2, Surface and Bridge Fillet ends, Panel Gap, Profile Blend and Rail closer to Alias 2027.1.
- Edges and curves that run into a surface's tip work or are told; Cloud to Mesh and the mesh tools on uneven data.
- Existing histories keep their shape.

## v0.483.0 (2026-12-27)

**Fillets and blends at surfaces closed to a point, ring fillets 4 to 6 times as fast**

- Surface, Symmetric and Bridge Fillet, Fillet Flange and Multi Blend no longer fold at a surface's tip; folds are told.
- Fillets on narrow rings and moved FDesign copies are faster. Existing fillets and blends keep their shape.

## v0.482.0 (2026-12-27)

**Surface Fillet's Auto, Align on curved edges and Square with G2 as Alias 2027.1**

- New fillets with Flow Control Auto end where the first surface ends when the other runs on much further. Align places the edge by planes across it.
- Square with G2 Curvature (Linear) builds Alias' surface. Older histories and links keep their shape.

## v0.481.0 (2026-12-27)

**Trims and fillets on one surface keep their order, projected curves no longer swing out, Square as Alias 2027.1**

- Trims before and after a fillet both follow their inputs; mirrored and array copies take later trims of their source; Surface Fillet on domes
- and other three-sided patches; Multi-Surface Draft and Fillet Flange on curves with many spans much faster.

## v0.480.0 (2026-12-27)

**Shader Library, Pick Object inside imported files, more for Fit Curve, Align, Curve Section, Square and Rail**

- 60 automotive Blender materials to drag onto picked surfaces. Pick Object takes the group a surface sits in, not the whole imported file (option
- Whole File, as Alias). Curves and edges picked together count in either order. Align for curves takes edges and surfaces as master.

## v0.479.0 (2026-12-27)

**Hand changes on surfaces with history are kept and go along**

- A surface built by a tool can be changed by hand (CVs, Move, Rotate, Scale); when its curves change, the tool builds it again and the hand
- change is adapted to the new shape. Remove Hand Changes takes them out.

## v0.478.0 (2026-12-26)

**Set Planar on edges, Trim Convert, Detach, Untrim and Object Offset closer to Alias; surfaces closed to a point (domes) put right in Extend, Attach, Project, Align, Freeform Blend, Fillet, NURBS to Mesh**

## v0.477.0 (2026-12-26)

**Speed in large models (undo, hiding, history), Freeform Blend Chain Select along trim edges and without far-off CVs, Fit Curve arrows in the view**

## v0.476.0 (2026-12-26)

**Set Planar as Alias 2027.1 on curves that are not flat (up to 1 degree taken, beyond refused, one surface per plane), Freeform Blend closer to Alias**

## v0.475.0 (2026-12-26)

**Construction history after undo and redo, hand edits kept, arrows under the mouse in perspective, bug fixes**

## v0.474.0 (2026-12-26)

**Curve Fillet, Freeform Blend, Multi-Surface Draft, Curve Planarize, Smooth on hulls and Offset compared with Alias 2027.1**

## v0.473.0 (2026-12-26)

**Four Panes with every tool's handles, perspective drags under the mouse, hand edits survive Esc, FDesign and NURBS to Subdiv fixes**

## v0.472.0 (2026-12-26)

**Surface tools as Alias 2027.1 (Extend, Attach, offsets, Revolve, Skin, Rail, Freeform Blend), picked edges for four more tools, quicker picks on large models**

## v0.471.0 (2026-12-26)

**2 Planes, Adjust, GExtrap, FDesign (Surfcore's own tools); trims kept when a closed surface is extended at its seam**

## v0.470.0 (2026-12-25)

**New Sketch Curve's number of spans and Mesh Patch's sides as recorded in Alias 2027.1; Fit Curve fits every picked curve, Join Curves**

## v0.469.0 (2026-12-25)

**Transformer Rig takes points, isoparms and trim edges as Alias' pick mask lists them; the History Visualizer opens as the node graph; appended parts drop the other file's shade**

## v0.468.0 (2026-12-25)

**Transformer Rig's stress, pick mask and edges as constraints, History Visualizer's node graph, Blender's own commands no longer damage a model**

## v0.467.0 (2026-12-25)

**Mesh Positioning by Alias 2027.1's own rule, Contact Analysis' Radius on meshes as Alias, both and Stitch And Seam much faster, fixes to v0.466.0**

## v0.466.0 (2026-12-24)

**Transformer Rig's Tangential constraints and rigs without a constraint, Generate Surface, offsets over a crease and Contact Analysis as Alias 2027.1; bug fixes**

## v0.465.0 (2026-12-24)

**Transformer Rig's rigid groups and clampers as Alias 2027.1, Subdiv Align Surface's Align and Generate Surface**

## v0.464.0 (2026-12-24)

**Alias marking menu sets, Transformer Rig as Alias 2027.1, Subdiv Align Curve / Surface, NURBS to Subdiv, one surface per face, watertight shells from converted cages**

## v0.463.0 (2026-12-23)

**Subdivision and NURBS in one model: Surface From Subdiv, Settle Area, Take Back Area**

## v0.462.0 (2026-12-23)

**Panel Gap over a sharp edge between two surfaces; Surface Fillet's Center Radius as Alias 2027.1 on curved surfaces; fillets round pipes**

## v0.461.0 (2026-12-23)

**Point of Interest as Alias 2027.1; Panel Gap for tooled parts; Project with one-span curves on surface; STEP keeps surfaces whose trim points almost coincide**

## v0.460.0 (2026-12-22)

**Feature Modifier, Transformer Rig windows, History Visualizer and Edit Comment as Alias 2027.1; low ridges in set fillets**

## v0.459.0 (2026-12-22)

**Renamed objects keep their history; fillets over a sharp ridge; Arc (Chord) sets; Intersect Flanges with a crown**

## v0.458.0 (2026-12-22)

**Fillets over creased floors meet, Bridge Fillet tangent on bent and closed ribs, Bridge Fillet / Panel Gap / Tube Flange measure themselves**

## v0.457.0 (2026-12-22)

**Seven tools compared with Alias (Object Editor, Surface Evaluate, Cross Section Editor, Information Window, Clean Up, Deviation Table, Edit Comment); fillets keep the tolerance on every path; set fillets with history; closed flanges**

## v0.456.0 (2026-12-22)

**Surface Fillet round closed walls with uneven spans mended; fillet tools warn over the tolerances; Single Span fillets; Trim Surface from a script**

## v0.455.0 (2026-12-22)

**Fillet Flange and Tube Flange take surface and trim edges, Surface Evaluate and Cross Section Editor options, Object Editor locators, stress run of the rigs and editors (eight bugs fixed); packages of earlier versions removed**

## v0.454.0 (2026-12-22)

**Pick Chain measures gaps on the true edges (large curved faces chain again), construction vectors keep their true length**

## v0.453.0 (2026-12-22)

**Information Window laid out as Alias 2027.1's, Pick / Construction and Transform stress runs (clicks pick construction objects, bound points keep their surface, typed amounts refuse nan / inf, Move CV Normal on scaled objects)**

## v0.452.0 (2026-12-22)

**Soft Proportional Modification's weights as Alias 2027.1 (14 recordings), Delete Construction History / Metadata as Alias, background-safe checks, Alias recordings of variable fillet spans and Contact Analysis**

## v0.451.0 (2026-12-22)

**Surface Fillet Variable's radius law and Tubular Offset's as Alias 2027.1 (no clamp), Angular Deviation drawn as Alias, Alias recordings of variable spans, Soft Mod weights, Contact Analysis**

## v0.450.0 (2026-12-22)

**Stress runs of all palettes (ten bugs fixed), Object Editor and Feature Modifier completed, Baseball Trim Seams, Surface Fillet angle tolerance, Variable fillet compared with Alias 2027.1, curvature at poles, degree raise of split pieces, Stitch And Seam faster**

## v0.449.0 (2026-12-21)

**Object Editor; History Visualizer node graph and presets; Transformer Rig fitting and Alias' defaults for new rigs; Feature Modifier continuity between copies; set fillets' history; symmetric Chain Select; Duplicate Object Instance as Alias; four evaluate/menu fixes**

## v0.448.0 (2026-12-21)

**Transformer Rig Region of Interest a setting of each rig, on for new rigs, off for rigs saved before**

## v0.447.0 (2026-12-21)

**Transformer Rig Region of Interest, Scale Tangent, meshes as targets, right-click menus; variable fillet manipulators at the fillet's ends again**

## v0.446.0 (2026-12-21)

**Surface Evaluate compared with Alias 2027.1 (Contour, Horizon, Curvature, Light Width); Freeform Blend chain joints exact; variable fillet law ends fixed; Use Minimum Radius and Build Theoretical with several surfaces per side; Feature Modifier Keep Continuity, Shrink to Trim, curve references, Multiple Outputs off, Vector View / Picked, Reset All**

## v0.445.0 (2026-12-21)

**Transformer Rig Toolbox with its options; Feature Modifier; Chain Select in every tool that has it in Alias (Set Planar and Profile on by default), exact chain joints; Surface Fillet Variable over several surfaces, Center Radius on curved inputs, Bezier; Duplicate Object Instance; History Visualizer Suspend / Replace / Revert**

## v0.444.0 (2026-12-21)

**Duplicate Object and Surface Evaluate (Highlights, Contour, Horizon) as Alias 2027.1, Bias switch at 0.2; Project Tangent and Iso Angle history, Variable fillet options, Multi-Surface Draft manipulators, Lattice Rig options, Contact Analysis, Clean Up**

## v0.443.0 (2026-12-21)

**Align with Alias 2027.1's options; Surface Fillet Flow Control, Curvature-Arc / Bias sections, Variable with every section type, fillets built again on their old trims; trim edges and Chain Select as inputs; Rail / Square / Skin / Revolve options; Tubular Offset Variable Radius; Draft and flange variables; Soft Proportional Modification; Cross Section Editor, Deviation Table, evaluate curves; rig handles; Project / Intersect history; Edit / Delete / Windows menu tools**

## v0.442.0 (2026-12-18)

**STEP export with groups in groups and layer folders, STEP import keeps them, large files written in seconds; Alias .wire taken out of both add-ons (code kept in surfcore-wire)**

## v0.441.0 (2026-12-18)

**Large files import two to three times as fast (STEP reader and trimmed displays on all cores); export of switched-off collections fixed**

## v0.440.0 (2026-12-18)

**Structured Alias wire files: layer folders, subfolders and layers as collections in collections, both ways**

## v0.439.0 (2026-12-18)

**Object Edit's curve-or-surface buttons and the manipulators also hand over to the next tool at once**

## v0.438.0 (2026-12-17)

**One tool at a time, as Alias: choosing a tool or Pick > Nothing ends the running one**

## v0.437.0 (2026-12-17)

**Surfcore Exchange, a second add-on with import and export only**

- IGES and STEP in, IGES out, Alias .wire in and out, without the modelling tools; built from the same modules as Surfcore Surfacing.
- Fixed in both: the side of a cylinder from an IGES B-rep whose rim is one straight edge round the whole turn was not displayed.

## v0.436.0 (2026-12-17)

**Alias .wire files, import and export through the installed Alias**

## v0.435.0 (2026-12-17)

**Combine Curves and Mesh Edge Reconstruct as recorded in Alias 2027.1**

- Combine Curves starts where Alias does: the same number of spans in 95 of 98 recorded results; results in older files keep their shape. Mesh Edge
- Reconstruct takes Alias' number of sections and runs a guide that ends close to the mesh's border on to it. Mesh Positioning's options and densely
- drawn sketch strokes are recorded.

## v0.434.0 (2026-12-17)

**MacOS package, Query Edit opens the tool itself, Mesh Patch, Make Master and Pick Reference as recorded in Alias 2027.1**

- A second package for Macs with Apple silicon (built on Windows, not yet tried on a Mac). Query Edit opens the tool that built an object with its
- options, picks and manipulators; Change Inputs picks other inputs. Blend Pt Make Master, Pick Reference, Mesh Patch and Displacement Map to Mesh
- follow the Alias recordings (Alias' height is the new default). The palette shows Alias' short names where the full ones do not fit. Picking,
- moving and the diagnostic shades are faster on large models. Mirrored Copy takes curves; copies of symmetric surfaces keep their own plane.

## v0.433.0 (2026-12-17)

**Layers menu, camera dolly and track, plane on a curve, Mesh Subset and Displacement Map as recorded in Alias 2027.1**

- Layer commands work on the picked layers and ask before deleting, as Alias. The camera's dolly and track move evenly by the distance at the last
- Look At (preference: the former way). Ctrl+Alt binds a construction plane's centre to a curve. Mesh Subset's Brush and Lasso, the cells of
- Displacement Map to Mesh and Gap Check follow Alias' rules. Look At and Numpad-period frame surfaces with Controls off. Profile sets within
- 0.1 mm of the path's start or end.

## v0.432.0 (2026-12-17)

**Edit Point corners, Subdiv loops, Conform Rig with curves, Mesh Bridge and Positioning as recorded in Alias 2027.1**

- Subdiv Edge Loop and Subdiv Loop From Edge pick Alias' loops with Alias' mouse buttons. Conform Rig conforms copies and takes curves as
- Alias does. Mesh Bridge builds rows of triangles, Mesh Positioning takes Alias' steps. Scale of picked CVs goes step by step.
- Dynamic Measurement as Alias in perspective views (On Geometry: the former way). Blends with Curvature about four times faster.

## v0.431.0 (2026-12-17)

**26 more tools compared with Alias 2027.1; one rule for all blend curves; large files four times faster**

- Multi Blend with two and four sides, Transform CV as a tool of its own, Twist / Bend / Lattice Rig, the Blend Curve Toolbox, Surface From
- Mesh, Mesh Reduce, Collar, Project Normal, Theoretical Intersection, Subset, Clay w/ AO, Box Mode, Mesh to Surface and STEP import follow
- Alias' recorded results. Profile on path chains, Stitch And Seam and Ball Corner corrected. Snapping in all handle tools. Displays without
- needless points, faster undo, moves, picking and import. Clicks, snaps and drags are exact in turned orthographic views. Fixes a crash after two undos.

## v0.430.0 (2026-12-17)

**Edit Point, Blend Curve Edit, Sort Sections and the mesh tools after Alias 2027.1; Stitch And Seam over several surfaces; more IGES / STEP kinds**

- Edit Point follows Alias' complete rule (385 recorded results), Blend Curve Edit has the circle and the third handle on every pair of
- constraints, Blend Curve Knot Spacing Chord gives Alias' CVs, Sort Sections Alias' rule. Surface From Mesh's edges and handles as Alias,
- Deviation Check. Stitch And Seam: neighbouring surfaces, chained and closed curves. Multi Blend: sides of several edges. Mesh tools in the
- Rust core, Mesh Subset picks in the view. IGES 114, 140, 130, 106, 102, 116; STEP trimmed, composite and conic curves, bounded surfaces.
- History follows over several steps.

## v0.429.0 (2026-12-17)

**Construction Vector and points on a surface as Alias 2027.1; the mesh tools wait for their picks**

- A vector appears with its origin, is turned by circles there and keeps a move manipulator at its end until Next Vector. Points clicked on a surface are bound at u, v and follow it.

## v0.428.0 (2026-12-16)

**Intersect, Trim Surface, Fit Scan and the arrays as Alias 2027.1; more tools wait for their picks**

- Intersect cuts branches at their crossings and drops fragments; Trim Surface uses the same refined curves. Fit Scan has Alias' exact smoothing weights. Surface Array and Path Array follow Alias along curves on surface, isoparms and edges. Fit Scan, Refit Surfaces, Combine Surfaces, the shell booleans and others wait for their inputs.

## v0.427.0 (2026-12-16)

**Symmetric Modeling and Symmetry Plane Align as Alias 2027.1**

- Both act on the clicked curve or surface across its layer plane and keep their history; CVs dragged later move their partners.
- The former mirrored copy is now Mirrored Copy.

## v0.426.0 (2026-12-16)

**Object Edit > Offset with Curve Cutting Radius and Normal Mode NUV (compared with Alias 2027.1); smoke tests in a Blender window of their own**

## v0.425.0 (2026-12-16)

**Offsets of curves with corners as Alias (Object Edit > Offset, Curve & COS Offset); Close Preserve Shape's span limits**

## v0.424.0 (2026-12-16)

**Visual surface orientation as Alias (Set / Reverse Visual, Reverse Surface UV, Unify types)**

## v0.423.0 (2026-12-16)

**Object Edit's Offset, Detach, Close and Intersect as Alias 2027.1; curve tools, Project and Trim robust on unusual inputs**

## v0.422.0 (2026-12-16)

**Alias' rules for Smooth, Fit Curve, Project Curve Fit, Corner Blend, Rotational Scale; surface tools robust on unusual inputs**

## v0.421.0 (2026-12-16)

**Combine Surfaces as Alias 2027.1, Stitch And Seam on curved surfaces, handles in the view, undo after an option change fixed**

## v0.420.0 (2026-12-16)

**Fit Scan, Project Match Original and the offsets' spans by Alias 2027.1's rules; Mirror Display, Wheel Instances, Make Real Surfaces**

## v0.419.0 (2026-12-16)

**Profile, Multi Blend and Corner Blend closer to Alias 2027.1**

## v0.418.0 (2026-12-16)

**NURBS to Mesh by tolerance and edge length, Mesh Repair, Mesh Stitch, Mesh Subset and Reverse Component as Alias 2027.1**

## v0.417.0 (2026-12-16)

**Stitch And Seam's five seam types, Surface From Mesh and the mesh tools (Intersect, Offset, Smooth, Boundaries, Hole Fill) as Alias 2027.1; Ball Corner sides from Alias' helper curves**

## v0.416.0 (2026-12-16)

**Corner Blend as Alias 2027.1 (one surface, 4th edge on the base), Text as Alias, Profile transition types**

## v0.415.0 (2026-12-16)

**Blend Constraint G4, inner blend points and Blend Curve Planarize as Alias 2027.1, Pivot Position for sketched, CV and edit point curves**

## v0.414.0 (2026-12-16)

**Blend Curve Edit with Alias' manipulator (tangent and curvature magnitude, angle, both end points), Edit Point moves several points**

## v0.413.0 (2026-12-16)

**Construction plane manipulator, Plane Slice / Geom, Grid Preset, snapping and Move as Alias 2027.1; Rotational Scale drag rate; typed dialogs take the keys at once**

## v0.412.0 (2026-12-16)

**Blend Curve Add Points with the blend picked appends blend points after the end (as Alias 2027.1), Construction Plane starts in mode View (Alias)**

## v0.411.0 (2026-12-16)

**Gap Check Chain Select (Surfaces / Guide Curve, compared in Alias), Construction Plane World always the world XY plane (Alias), Rotational Scale: typed pivot move during scaling, Pick Chain contacts cache keyed by geometry**

## v0.410.0 (2026-12-15)

**Rotational Scale interactive as Alias 2027.1 (pivot, base axis, dragged or typed scale, orthographic views only)**

## v0.409.0 (2026-12-15)

**Clay w/ AO lit as Alias 2027.1 (headlight matcap cos^1.5, no highlight, measured tones), Alias' point-snap marker (filled green square)**

## v0.408.0 (2026-12-15)

**Isoparm display checked against Alias 2027.1: Patch Precision counts both span boundaries (2 = span lines only), Alias' isoparm colours on shaded surfaces (mid-span lines dotted, edges blue, picked white), Isoparm Display U / V per surface**

## v0.407.0 (2026-12-15)

**Duplicate Curve checked against Alias 2027.1: picked curves use Rebuild Curve's exact Curvature / Reduce spans / Uniform knots, Uniform knots numbered 0..spans, Alias' names (rebuild<name>, rebuildCurve)**

## v0.406.0 (2026-12-15)

**IGES B-rep faces on closed surfaces (seam crossing, seam edges, whole-surface loops): speedWay.igs 0 empty faces (was 38)**

## v0.405.0 (2026-12-15)

**STEP faces read on all cores (real 988 MB file: reader 86 s -> 33 s)**

## v0.404.0 (2026-12-15)

**STEP edge fix (open edge curves no longer wrapped to their start), edge sampling 7x faster**

## v0.403.0 (2026-12-15)

**IGES 112 splines and conics in general position; STEP closed edge rings, robust loop projection, seams on B-spline tubes**

## v0.402.0 (2026-12-15)

**STEP assembly placements (item-defined transformations, mapped items), instances as groups, solids as shells**

## v0.401.0 (2026-12-15)

**STEP swept surfaces (revolution, linear extrusion), offset surfaces fitted to 0.01 mm, colours from styled items; full-turn loops paired by height**

## v0.400.0 (2026-12-15)

**IGES ruled surfaces (118), planes (108) and B-rep faces on analytic surfaces (190 - 198); STEP spheres and tori; full-turn trim loops closed across the seam**

## v0.399.0 (2026-12-15)

**Detach on trimmed surfaces keeps each piece's part of the trimmed face; Close maps trim loops to the new range**

## v0.398.0 (2026-12-15)

**Extend Free on trimmed surfaces (loops, stages, COS follow; face grows / is cut), Extend keeps trimmed faces in place, exact Extend Free length on curved surfaces; UI tests of Shift+Alt navigation, Set Surface Orientation, Blend Curve Add Points, Edit Point**

## v0.397.0 (2026-12-15)

**Planarize Hull View based (default) and User Defined as Alias 2027.1, Gap Check Check Radius, Refit Surfaces Minimum Degree compared, closest point on surface edges fixed in the core**

## v0.396.0 (2026-12-15)

**Profile orientations as Alias 2027.1 (Rotate to Target, Surface Normal, Guide Curve, 2nd Rail, Profile Scaling, profile sets on one-span paths), Slide to Target surface target compared**

## v0.395.0 (2026-12-15)

**Variable Surface Offset as Alias (CV Offset steps to convergence), Profile Slide to Target (curve or surface target) compared in Alias, plane crossing at a curve end fixed**

## v0.394.0 (2026-12-15)

**Refit Surfaces Z Axis and Smooth as Alias, Fit Scan default Surface Normal, Dynamic Measurement labels with five digits**

## v0.393.0 (2026-12-15)

**Refit Surfaces as Alias 2027.1 (boundary CVs kept, one pass of surface samples to their closest mesh points); Lattice Rig keeps the targets' spans (Minimum Spans 1)**

## v0.392.0 (2026-12-15)

**Bend Rig as Alias 2027.1 (length kept, Slide, Frenet-started rotation-minimising frame, spans kept); Conform Rig compared (Minimum Spans 1)**

## v0.391.0 (2026-12-15)

**Twist Rig as Alias 2027.1 (0..90 deg default, smootherstep angle law between the 10 %/90 % handles, spans split evenly to 3, compared with Alias' CVs)**

## v0.390.0 (2026-12-15)

**Surface Array primary row on an isoparm or a curve on surface**

## v0.389.0 (2026-12-15)

**Isoparm display looked at in the live view (catalogue)**

## v0.388.0 (2026-12-15)

**Snap markers in the view (point / curve / grid)**

## v0.387.0 (2026-12-15)

**Rig review fixes (periodic targets, parameter range kept, twist handles end on undo)**

## v0.386.0 (2026-12-15)

**Combine Surfaces edge labels, normal arrow and Flip Normal**

## v0.385.0 (2026-12-15)

**Twist / Bend Rig NURBS Control (Minimum Degree / Spans, refit)**

## v0.384.0 (2026-12-15)

**Lattice Rig Minimum Degree / Spans with refit; surface span split fix**

## v0.383.0 (2026-12-15)

**Conform Rig Minimum Degree / Spans with refit through the conformed points; Extend Free mouse-tested**

## v0.382.0 (2026-12-15)

**Conform Rig (targets laid onto a surface by geodesic polar coordinates)**

## v0.381.0 (2026-12-15)

**Lattice Rig (lattice box, engage, split / delete belts, revert, commit)**

## v0.380.0 (2026-12-15)

**Twist Rig handles in the view (drag / type angles, add and remove twist handles)**

## v0.379.0 (2026-12-15)

**Multi Blend Edge Split Type User Defined (seam positions per side)**

## v0.378.0 (2026-12-15)

**Multi Blend Single Surface (off as Alias: four patches around a star point); Rotational Scale curve fit exact as Alias; Edit Point re-interpolates quintic curves as Alias**

## v0.377.0 (2026-12-15)

**Deviation exact on trimmed faces (several starts, slides along trim edges); IGES trim edges subdivided**

## v0.376.0 (2026-12-14)

**Tube Flange Parting Line Vector View and Picked**

## v0.375.0 (2026-12-14)

**Fillet Flange draft / pull vectors View and Picked**

## v0.374.0 (2026-12-14)

**Bend Rig Bend Curve Sequence**

## v0.373.0 (2026-12-14)

**Arc Length on surface isoparms, Twist Rig handles**

## v0.372.0 (2026-12-14)

**Mesh Collar Auto Update and Fit Scan follow their meshes, Arc Length at a typed value**

## v0.371.0 (2026-12-14)

**Mesh Collar Periodic**

## v0.370.0 (2026-12-14)

**Horizontal/Vertical Lock Texture and Link Light to Camera, Curve Curvature Torsion, Extrude Create caps**

## v0.369.0 (2026-12-14)

**Layer Bar views, Multi Blend Star Point View, Construction Plane Slice/Geom/World, Fit Scan from four corners, Twist Rig axis curve**

## v0.368.0 (2026-12-14)

**User Defined Texture Repeats, Lock Texture, Link Light to Camera**

## v0.367.0 (2026-12-14)

**Trim Convert Edge / Surface Deviation options; edge deviations measured on the surface**

## v0.366.0 (2026-12-14)

**Curve Offset Show Deviation**

## v0.365.0 (2026-12-14)

**Surface Offset Show Deviation**

## v0.364.0 (2026-12-14)

**Inter Continuity Check (Surface Fillet, Draft, Fillet Flange, Tube, Tubular Offset)**

## v0.363.0 (2026-12-14)

**Revolve Continuity Check (on by default, as Alias)**

## v0.362.0 (2026-12-14)

**Continuity Check option for 11 surface tools**

## v0.361.0 (2026-12-14)

**Multi Blend Star Point Planar**

## v0.360.0 (2026-12-14)

**Profile Orientation Rotate to Target (curve target, Use Profile Point); Profile's guided fits used a 10 mm tolerance in millimetre scenes**

## v0.359.0 (2026-12-14)

**Ball Corner Trim Type Curves On Surface**

## v0.358.0 (2026-12-14)

**Profile with several profile sets and Alias' Transition type (Global / Local / Limited / Linear)**

## v0.357.0 (2026-12-14)

**Blend Pt Make Master, Multi Blend Edge Split Type and Star Point Normal (3 / 5+ sides)**

## v0.356.0 (2026-12-14)

**Blend Curve Add Points, inner blend point constraints Interp Location / Directed / Parallel**

## v0.355.0 (2026-12-14)

**Create Metadata for 24 tools (Alias' rule: source picked alone, without history), Combine Surfaces / Fit Scan metadata wired**

## v0.354.0 (2026-12-14)

**Create Metadata (tool settings stored on results, loaded when picked; Stitch And Seam, Fit Scan), Stitch And Seam Chain Select**

## v0.353.0 (2026-12-14)

**Pick Object Filter Unpickable Layers, Pick Curve on Surface Visual / Geometry (Alias 2027 help)**

## v0.352.0 (2026-12-14)

**Smooth for curves: Alias' Smoothing Factor 0.2, Undo, Check Deviation, Proxy Display, Keep Originals**

## v0.351.0 (2026-12-14)

**Smooth (surfaces) Undo, Edge Influence, Check Deviation, Proxy Display (Alias 2027 help)**

## v0.350.0 (2026-12-14)

**Refit Surfaces Refit Direction, Deviation Check / Scale, Create History, Auto Update (Alias 2027 help)**

## v0.349.0 (2026-12-14)

**Profile Orientation Guide Curve and 2nd Rail, Profile Scaling (Alias 2027 help)**

## v0.348.0 (2026-12-14)

**Ball Corner Continuity Check, Show Helper Curves, Auto Update (Alias 2027 help)**

## v0.347.0 (2026-12-14)

**Stitch And Seam Trim Stitches, Trim Seams, Auto Update (Alias 2027 help)**

## v0.346.0 (2026-12-14)

**Combine Surfaces CV Guide Edge, Show Deviation, Create History, Auto Update (Alias 2027 help)**

## v0.345.0 (2026-12-14)

**Fit Scan Projection Direction, Deviation Check, Show Original, Auto Update, Create Metadata (Alias 2027 help)**

## v0.344.0 (2026-12-14)

**Duplicate Curve Interactive, Auto Update, MinMax Display, Smoothing (Alias 2027 help)**

## v0.343.0 (2026-12-14)

**Blend Curve Degree 2 / 3 / 7 for every constraint pair as Alias 2027.1**

## v0.342.0 (2026-12-14)

**Project Tangent checked against Alias**

## v0.341.0 (2026-12-14)

**Project Tangent Tangent Stats; Combine Curves construction recorded**

## v0.340.0 (2026-12-14)

**Project Tangent Normal (along) and Reverse as Alias**

## v0.339.0 (2026-12-14)

**Surface Offset Explicit Max UV capped per direction at Automatic's spans as Alias**

## v0.338.0 (2026-12-14)

**Project Create Curves Match Original keeps the source's knots as Alias; Profile Rebuild recorded**

## v0.337.0 (2026-12-14)

**Profile Modify range as Alias (fractions of the path's parameter domain, the piece swept anew)**

## v0.336.0 (2026-12-14)

**Bridge Fillet Modify range and Explicit Control (section degree) as Alias; Surface Offset Max UV below the original's spans**

## v0.335.0 (2026-12-14)

**Panel Gap Specify (Tangent offset / Both) and Fillet-Flange Range; Symmetric Fillet Modify range and Explicit Control as Alias**

## v0.334.0 (2026-12-14)

**Symmetric Fillet G1 Circular as Alias (its degree-5 circle, Form Factor scaling)**

## v0.333.0 (2026-12-14)

**Panel Gap per-side section types, sweeps, lengths, Parting line and Center Line as Alias (Alias' sampled clearance)**

## v0.332.0 (2026-12-14)

**Tube Flange Parting line and Range as Alias; Fillet Flange Modify range**

## v0.331.0 (2026-12-14)

**Fillet Flange Wall Angle, Wall Type Draft and Flange Type Parting line as Alias; shift falls back to Off when the section would cross the wall; transforms compared in a perspective window**

## v0.330.0 (2026-12-14)

**Distance locators with Alias' offset dimension line; Move Locator moves the line, the points stay**

## v0.329.0 (2026-12-14)

**Scale's middle / right buttons and Rotate's speed as Alias (compared in Alias 2027.1)**

## v0.328.0 (2026-12-14)

**Query Edit edits construction history as Alias (history window, offset / fillet manipulators)**

## v0.327.0 (2026-12-14)

**Variable Surface Offset corner manipulators (drag or type each corner's distance, as Alias' Control window)**

## v0.326.0 (2026-12-14)

**Locators as Alias 2027.1 (labels, Diameter, Arc Length, Annotate with a leader)**

## v0.325.0 (2026-12-14)

**Variable Surface Offset as Alias 2027.1 (its CV Offset rule with the bilinear corner distance, original knots kept)**

## v0.324.0 (2026-12-14)

**Drag Keypoints as Alias 2027.1 (a picked keypoint takes typed positions, absolute or relative; one-span keypoint arcs with knots in radians)**

## v0.323.0 (2026-12-14)

**Construction Point / Vector / Plane as Alias 2027.1's click tools (a click or typed point; Plane View and 3 Pt)**

## v0.322.0 (2026-12-14)

**As Alias 2027.1: Pick Reference's Pick Level names (Alternative, File, Layer, Object, Component), Layer Symmetry's mirrored objects named <name>_symmetric, new layers / folders named L<n> / F<n>, Expand Instances keeps the instance as a group; Text compared (notes)**

## v0.321.0 (2026-12-14)

**Curve / Surface to Surface deviation as Alias 2027.1's Min/Max locators: only points with a perpendicular foot on the face (trimmed or smaller reference), the minimum over both directions**

## v0.320.0 (2026-12-14)

**Project Tangent with two intersecting curves as Alias 2027.1 (Align U with the old tangent's sense, Align V along the second curve); Patch Precision default 2 as Alias**

## v0.319.0 (2026-12-13)

**Pick by name and Selection Set as Alias 2027.1 (typed names toggle; Create Selection Set with Members, sets named set, set#2 ...); Untrim Last with Used in Trim deletes only the undone stage's curves**

## v0.318.0 (2026-12-13)

**Path Array as Alias 2027.1 on non-planar paths (Frenet frame), Range Fit (floor) and Chain Select (tangent-joined curves from one pick); Insert Curve On Surface compared**

## v0.317.0 (2026-12-13)

**Visual Clip as Alias (normal side kept, Clip Offset slab, in Dynamic Section Control); Line Tangent From/to, Place and Closest Point compared in Alias 2027.1 (Alias' T/P labels)**

## v0.316.0 (2026-12-13)

**Check Model and Deviation Map compared in Alias 2027.1 (topologies, Alias' columns and colours, 3 bands); second pick step keeps its picks**

## v0.315.0 (2026-12-13)

**Deviation Map as Alias 2027 (Accept / Go sets, signed ramp, bands, legend, live)**

## v0.314.0 (2026-12-13)

**Check Model with Alias 2027's options, results table and view marks**

## v0.313.0 (2026-12-13)

**Dynamic Section as Alias 2027.1 (control window, plane rules, Geom curves)**

## v0.312.0 (2026-12-13)

**Closest Point (point first, curve/surface/mesh, Length True/Projected) and the Deviation locator as Alias**

## v0.311.0 (2026-12-13)

**IGES conic arcs (104: ellipse, hyperbola, parabola) and free circular arcs (100), as Alias builds them**

## v0.310.0 (2026-12-13)

**IGES subfigure instances (308/408, nested, grouped as Alias), bounded surfaces (143), multi-turn surfaces of revolution, import report names the commonest warning**

## v0.309.0 (2026-12-13)

**IGES surfaces of revolution (120) and tabulated cylinders (122); IGES import 2-10x faster on large files**

## v0.308.0 (2026-12-13)

**Shift+Alt navigation with Alias' Mouse Button Mapping (Azimuth/Twist or Tumble/Zoom), also in orthographic views; Query Edit finding**

## v0.307.0 (2026-12-13)

**Rotational Scale refits the moved curve / surface on its knots as Alias 2027.1; Variable Surface Offset Corner 1..4 as Alias, compared**

## v0.306.0 (2026-12-13)

**Accelerated Surface as Alias 2027.1 (section from Length across to Normal Distance above the curve, Form Factor spacing, Alias defaults); Mesh to Surface notes**

## v0.305.0 (2026-12-13)

**Surface Continuity as Alias 2027.1 (5 check points per span, curvature across the exact edge tangent, Tangent / Curvature tolerances 0.1 deg / 10 % as Alias); Curve Continuity, Curve to Surface and Surface to Surface compared with Alias**

## v0.304.0 (2026-12-13)

**Mass Properties and Min/Max Curvature as Alias 2027.1; Light Tunnel radius 1 m / length 10 m; Random Color new colours at each switch-on; Multi-Surface Draft 3D Rotation, Explicit Control, Single Surface and Crown as Alias; Curve to Curve range and mean as Alias**

## v0.303.0 (2026-12-13)

**Dynamic Measurement as Alias 2027.1 (crosshair, ruler, constraints); board: Curve Curvature on its own card**

## v0.302.0 (2026-12-13)

**Curve Curvature as Alias 2027.1 (samples, auto scale, radius / unit normal, labels, inflections)**

## v0.301.0 (2026-12-12)

**The first click on a large model no longer waits for every surface's border (16 s -> 1 s at 20000 faces)**

## v0.300.0 (2026-12-12)

**Object to Plane as Alias 2027.1 (exact min/max, 11-point mean, Pick filter); Gap Check and Delete Locators compared**

## v0.299.0 (2026-12-12)

**Picking and IGES import fast on large models (no more freeze per click); Delete Locators options as Alias 2027.1**

## v0.298.0 (2026-12-12)

**Mesh Cut as Alias 2027.1 (curves used up, Keep / Discard / Divide components); Mesh Project Curve degree 1 as Alias**

## v0.297.0 (2026-12-12)

**Mesh Merge / Mesh Weld Vertices as Alias 2027.1 (vertex counts, nothing picked afterwards)**

## v0.296.0 (2026-12-12)

**Shell Subtract / Intersect / Union as Alias 2027.1 (volumes compared, Keep Originals, result shell#2); Shell Stitch names shell#2**

## v0.295.0 (2026-12-12)

**Group / Ungroup / Delete Null Nodes as Alias 2027.1 (names node#2, picks afterwards, confirm)**

## v0.294.0 (2026-12-12)

**Shell Unstitch as Alias 2027.1 (the shell goes; its surfaces in a new group shell#2, named shell_xshell...)**

## v0.293.0 (2026-12-12)

**Notes: Curve & COS Offset Auto plane on 3D curves is a fixed plane in Alias 2027.1 (correction); Min. Span Length compared**

## v0.292.0 (2026-12-12)

**Curve & COS Offset Plane X/Y/Z on 3D curves as Alias 2027.1 (full distance in the plane, deviation from the exact offset)**

## v0.291.0 (2026-12-12)

**Rebuild Curve checked against Alias 2027.1 on a 3D curve (Curvature, Match knots); Match knots picks the reference after Enter as Alias**

## v0.290.0 (2026-12-12)

**Curve & COS Trim checked against Alias 2027.1 (several curves, keep indicators, Range: pieces keep the original parameters)**

## v0.289.0 (2026-12-12)

**Curve Section with a surface as Alias (orthographic: the clicked isoparm as seen; perspective: 3D intersection)**

## v0.288.0 (2026-12-12)

**Concentric Arc as Alias (Degree/Spans options, refused in perspective views); keypoint arcs with Spans 2+ as one B-spline as Alias**

## v0.287.0 (2026-12-11)

**Join Curves and Break Curve at Keypoint as Alias**

## v0.286.0 (2026-12-11)

**Blend Curve Toolbox compared with Alias, Chord range, Dissociate as Alias**

## v0.285.0 (2026-12-11)

**Blend Curve for every constraint pair as Alias, Break Curve at Keypoint, Join Curves**

## v0.284.0 (2026-12-11)

**Deviation locators exact and curve length exact as Alias 2027.1; 6 tools checked**

## v0.283.0 (2026-12-11)

**Tubular Offset ends (0.5 % of the curve) and normals as Alias 2027.1**

## v0.282.0 (2026-12-11)

**Surface Fillet on curved inputs compared with Alias 2027.1 (smoke test, notes)**

## v0.281.0 (2026-12-11)

**Tubular Offset Groove with Normal Offset as Alias 2027.1**

## v0.280.0 (2026-12-11)

**Tubular Offset Periodic as Alias 2027.1**

## v0.279.0 (2026-12-11)

**Surface Fillet G1 sections under Arc (Chord) / Build Theoretical as Alias 2027.1**

## v0.278.0 (2026-12-11)

**Crown Options and Surface Fillet Build Theoretical compared with Alias 2027.1**

## v0.277.0 (2026-12-11)

**Sphere Self Inflated Cube, Plane/Cube degree 3, Curve Section trimmed surfaces**

## v0.276.0 (2026-12-11)

**Picked construction vectors in Align Project and Draft, Draft Retain Vector**

## v0.275.0 (2026-12-11)

**Stretch Floating, Draft Crown Type, Freeform Blend crown shape**

## v0.274.0 (2026-12-11)

**Project Tangent with intersecting curves, Curve Trim Create Vector, Offset Plane Picked**

## v0.273.0 (2026-12-11)

**Crown Shape / Position, Curve Fillet G3 and Tangent Offset**

## v0.272.0 (2026-12-11)

**Ball Corner Explicit Control**

## v0.271.0 (2026-12-11)

**Square Explicit Control**

## v0.270.0 (2026-12-11)

**Square Blend Type (Linear / Cubic), Boundary Blend and Influence sliders**

## v0.269.0 (2026-12-11)

**Surface Fillet Use Minimum Radius**

## v0.268.0 (2026-12-11)

**Multi Blend Edge Continuity G2**

## v0.267.0 (2026-12-11)

**Implied Tangent (Square, Rail), Ball Corner Continuity Curvature**

## v0.266.0 (2026-12-11)

**Square boundary continuity (surface edges, G0/G1/G2, Max. New Spans), Rail Sweep Mode Parallel**

## v0.265.0 (2026-12-11)

**Freeform Curve Blend Surface Flow, Rail Rotate Xform**

## v0.264.0 (2026-12-11)

**Freeform Blend Crown, Rail Transform Control and Gen. Blend Value**

## v0.263.0 (2026-12-11)

**Accelerated Surface Explicit Control, Combine Surfaces Maximum Gap G0, Smooth defaults as Alias**

## v0.262.0 (2026-12-11)

**Surface Fillet G0 Chamfer Crown, Multi-Surface Draft To Surface**

## v0.261.0 (2026-12-10)

**Profile Blend G2, Combine Surfaces U/V Smooth and Auto Smooth**

## v0.260.0 (2026-12-10)

**Crown Options (Skin, Draft), Extrude Picked Vector, Ball Corner Build Surface**

## v0.259.0 (2026-12-10)

**Curve Fillet Curvature Side, Torus Relative Size, Revolve Periodic and Picked Vector**

## v0.258.0 (2026-12-10)

**Curve Fillet G2 Curvature and Chord, Round options, Symmetry Plane Align Project For Position**

## v0.257.0 (2026-12-10)

**Extend Merge, Insert Curve on Surface, Accelerated offset COS, Combine Extend fix**

## v0.256.0 (2026-12-10)

**Profile Surface Normal, Draft Type Normal, Smooth U/V options, Detach Keep Originals**

## v0.255.0 (2026-12-10)

**Panel Gap Closeout, Tubular Offset Periodic, Draft Single Surface, Combine Surfaces Extend**

## v0.254.0 (2026-12-10)

**Refit Surfaces, Fit Scan options, Project Create Curves, Intersect On First, Unstitch Keep Originals**

## v0.253.0 (2026-12-10)

**Extrude along a path, Primitives options, Draft Length Mode / Flip Angle**

## v0.252.0 (2026-12-10)

**Accelerated Surface, Revolve Segments/Pitch/Global axis, Skin Closed**

## v0.251.0 (2026-12-10)

**Freeform Curve Blend Alignment/Planar, Curve Fillet Section Type, Offset Plane, New Curve on Surface same U/V**

## v0.250.0 (2026-12-10)

**Place From/To fields, Curve & COS Trim Shift+click keep indicators, Blend Curve Planarize, Chord/Uniform, Blend Constraint Dissociate**

## v0.249.0 (2026-12-10)

**Offset Min. Spans Length, Shell Stitch Keep Originals (+ stitch fix for edges meeting end to end), Geometry Mapping history, Planarize Hull User Defined**

## v0.248.0 (2026-12-10)

**Curve & COS Trim with several curves (Ctrl picks the cutters), Blend Curve Toolbox settings (G0-G3, degree, shape type)**

## v0.247.0 (2026-12-10)

**Fit Curve control window (Curve Name, Curvature and Deviation locators, Start/End range); Text font choice**

## v0.246.0 (2026-12-10)

**Palette tabs close each other; pick surfaces by their border (also behind others); Hardware Shade off draws borders only**

## v0.245.0 (2026-12-10)

**Planarize Hull Check Deviation and Proxy Display**

## v0.244.0 (2026-12-09)

**Planarize Hull several hulls onto one plane, Iterations**

## v0.243.0 (2026-12-09)

**Planarize Hull Type Single (the picked hull in Edit Mode)**

## v0.242.0 (2026-12-09)

**Bevel of an open curve as Alias 2027.1 (closed by the chord, concave fan, arcs)**

## v0.241.0 (2026-12-09)

**Curve & COS Trim Range / Project / Display Original, Duplicate Curve Chain Select, Combine Curves Automatic Direction; README lists today's tools**

## v0.240.0 (2026-12-09)

**Profile Explicit control as Alias 2027.1**

## v0.239.0 (2026-12-09)

**Tube Flange Explicit Control; Fit Curve and degree-6 arc studies recorded**

## v0.238.0 (2026-12-09)

**Fillet Flange Explicit Control as Alias 2027.1 (V degree 3..6 sections, span halving along)**

## v0.237.0 (2026-12-09)

**Surface Offset Explicit Max UV as Alias 2027.1**

## v0.236.0 (2026-12-09)

**Curve Offset Keep Continuity as Alias 2027.1**

## v0.235.0 (2026-12-09)

**Surface Offset Explicit Min UV as Alias 2027.1**

## v0.234.0 (2026-12-09)

**Curve Offset Explicit Degree Min, 2 x degree samples as Alias 2027.1**

## v0.233.0 (2026-12-09)

**Surface Offset Keep Continuity as Alias 2027.1**

## v0.232.0 (2026-12-09)

**Curve Offset split at cusps, Cut Curve Loops as Alias 2027.1**

## v0.231.0 (2026-12-09)

**Surface Offset Create Wall as Alias 2027.1**

## v0.230.0 (2026-12-09)

**COS Offset Measure Arc Length as Alias 2027.1; history for offsets of connected curves**

## v0.229.0 (2026-12-09)

**Curve & COS Offset Blend G2 as Alias 2027.1**

## v0.228.0 (2026-12-09)

**Curve & COS Offset of connected curves as Alias 2027.1 (Restore Connection, Blend G1, Attach)**

## v0.227.0 (2026-12-09)

**Geometry Mapping as Alias 2027.1**

## v0.226.0 (2026-12-09)

**Surface Array as Alias 2027.1**

## v0.225.0 (2026-12-09)

**Array radial and Stagger, Path Array as Alias 2027.1**

## v0.224.0 (2026-12-09)

**Array (linear) and Planarize Hull Closest boundary as Alias 2027.1**

## v0.223.0 (2026-12-09)

**Planarize Hull Project Vector Adaptive as Alias 2027.1**

## v0.222.0 (2026-12-09)

**Profile Frame travel Parallel and profile anchor as Alias 2027.1**

## v0.221.0 (2026-12-09)

**Blend Curve Curve Degree 1 and 2 as Alias 2027.1**

## v0.220.0 (2026-12-09)

**Blend Curve Curve Degree 3 as Alias 2027.1**

## v0.219.0 (2026-12-09)

**Blend Curve Curve Degree 7 as Alias 2027.1**

## v0.218.0 (2026-12-09)

**Curve Fillet as Alias 2027.1 (section, Center Radius, 5 mm default)**

## v0.217.0 (2026-12-09)

**Fillet and Bridge Fillet sections as Alias 2027.1**

## v0.216.0 (2026-12-09)

**Blend Curve Shape Type Tight as Alias**

## v0.215.0 (2026-12-09)

**Blend Curve Relaxed G2 as Alias (fixed quadratic energy of the CVs, measured over the Alias MCP)**

## v0.214.0 (2026-12-09)

**Ball Corner in corners other than 90 degrees (sections square to the contact line)**

## v0.213.0 (2026-12-08)

**Ball Corner with fillets of different radii; Surface Fillet's extent between trimmed surfaces as Alias 2027.1**

## v0.212.0 (2026-12-08)

**Ball Corner as Alias 2027.1; trim cut and trimmed-wall fillet fixes**

## v0.211.0 (2026-12-08)

**Profile as Alias 2027.1 (one-span fit, U along the path)**

## v0.210.0 (2026-12-08)

**Tube Flange as Alias 2027.1 (sections at stations, Alias' arc, Tube Flip)**

## v0.209.0 (2026-12-08)

**Fillet Flange as Alias 2027.1 (two surfaces, Alias' sections, shift methods, flips)**

## v0.208.0 (2026-12-08)

**Planarize Hull as Alias 2027.1 (rows through their end CVs)**

## v0.207.0 (2026-12-08)

**Bevel refinement one span at a time (Alias 2027.1, width 5 exact)**

## v0.206.0 (2026-12-08)

**Bevel of cubic curves exact as Alias 2027.1 (hull offset, adaptive refinement)**

## v0.205.0 (2026-12-08)

**Bevel bevels nested curves on their own (Alias 2027.1)**

## v0.204.0 (2026-12-08)

**Rebuild Curve keeps closed curves periodic (Alias 2027.1)**

## v0.203.0 (2026-12-08)

**IGES closed/periodic flags; Alias import of periodic geometry checked**

## v0.202.0 (2026-12-08)

**Detach on closed surfaces as Alias 2027.1**

## v0.201.0 (2026-12-08)

**Insert on closed curves and surfaces as Alias 2027.1 (seam fix)**

## v0.200.0 (2026-12-08)

**Curve Extend Percentage (end span) and Merge off as Alias 2027.1**

## v0.199.0 (2026-12-08)

**Curve Extend Linear as Alias 2027.1; Extrapolate compared on 4 spans**

## v0.198.0 (2026-12-08)

**Detach on closed curves and surface Attach Connect as Alias 2027.1**

## v0.197.0 (2026-12-08)

**Set Planar as Alias 2027.1 (0.5 % margin, orientation); two-span surface Extend compared**

## v0.196.0 (2026-12-08)

**Surface Extend Type Linear as Alias 2027.1**

## v0.195.0 (2026-12-08)

**Bevel Corner Type Line and Sides Single as Alias 2027.1**

## v0.194.0 (2026-12-08)

**Bevel as Alias 2027.1 (outward bevel, arc corners, concave fans, 12 mm layering)**

## v0.193.0 (2026-12-08)

**Extend for surfaces as Alias (the step from the two corners)**

## v0.192.0 (2026-12-08)

**Insert, Detach, Attach and Close for surfaces as Alias**

## v0.191.0 (2026-12-08)

**Attach for curves as Alias (Blend / Connect, Position, Blend Bias, Insert Spans)**

## v0.190.0 (2026-12-08)

**Insert and Detach for curves as Alias (knots kept / span-count range)**

## v0.189.0 (2026-12-08)

**Close for curves as Alias (periodic, Open, Preserve Shape)**

## v0.188.0 (2026-12-08)

**Edit Point moves as Alias (circle end tangents, chords before the move)**

## v0.187.0 (2026-12-08)

**Project Tangent Align U / V with Alias' fixed signs**

## v0.186.0 (2026-12-08)

**Project Tangent's Tangent Angle as Alias (turn about U); options measured**

## v0.185.0 (2026-12-08)

**Surface Offset modes as Alias (CV Offset, Explicit, Original)**

## v0.184.0 (2026-12-08)

**Surface Offset as Alias (parameters, fit, deviation check, Edge Accuracy), Combine Surfaces Explicit Control**

## v0.183.0 (2026-12-08)

**Multi-Surface Draft fit and Double Sided as Alias, Rebuild Curve Curvature as Alias**

## v0.182.0 (2026-12-08)

**New Curve on Surface and NURBS to Bezier as Alias**

## v0.181.0 (2026-12-08)

**Curve & COS Offset CV Offset exact as Alias, Explicit Max spans**

## v0.180.0 (2026-12-08)

**Shell Stitch per connected set (0.2 mm) and Edit > Duplicate > Mirror as Alias**

## v0.179.0 (2026-12-08)

**Unify Surface Orientation as Alias (sets by shared edges, first pick leads, Swap UV)**

## v0.178.0 (2026-12-08)

**Displays follow renamed curves and trimmed surfaces**

## v0.177.0 (2026-12-08)

**Review fixes (nested Reference layers, display cache, Pick by Name speed)**

## v0.176.0 (2026-12-08)

**Pick by name (Tab in the Pick tool)**

## v0.175.0 (2026-12-08)

**Curve & COS Offset Mode CV Offset**

## v0.174.0 (2026-12-08)

**Pick Face Loop as Alias**

## v0.173.0 (2026-12-08)

**Curve & COS Offset modes Explicit and Original**

## v0.172.0 (2026-12-08)

**Offset split checked in Alias, faster trimmed displays**

## v0.171.0 (2026-12-08)

**Speed on large models (import, export, picking, tessellation)**

## v0.170.0 (2026-12-08)

**Offset as Alias, Pick Chain on large models, COS-COS trim**

## v0.169.0 (2026-12-07)

**Curve Section modes as Alias, Project Tangent options, Fit Curve history**

## v0.168.0 (2026-12-07)

**Curve Section Slice > Create Curve as Alias 2027.1**

## v0.167.0 (2026-12-07)

**Curve Edit checks against Alias 2027.1 (Reverse Curve, Project Tangent, Curve & COS Trim)**

## v0.166.0 (2026-12-07)

**Line at Angle, Concentric Arc and Line-arc as Alias 2027.1**

## v0.165.0 (2026-12-07)

**Freeform Curve Blend as Alias 2027.1 (picks at the curve middles, G0-G3, Shape / Form Factor, Closest Point, Flip)**

## v0.164.0 (2026-12-07)

**Transform palette as Alias 2027.1 (typed transforms, pivots, Proportional Mod, Move CV Normal, Place), Array / Path Array / Surface Array**

## v0.163.0 (2026-12-07)

**Rebuild Surface Del multi-knots / Match knots checked against Alias**

## v0.162.0 (2026-12-07)

**Rebuild Curve double knots and Del multi-knots as Alias**

## v0.161.0 (2026-12-07)

**Reduce spans (Rebuild Curve / Rebuild Surface) exactly as Alias**

## v0.160.0 (2026-12-07)

**Rebuild Curve Uniform/Match knots and Rebuild Surface as Alias (exact rule)**

## v0.159.0 (2026-12-06)

**Duplicate Curve's Duplicate Types; trim edges compared with Alias**

## v0.158.0 (2026-12-06)

**Surface Fillet Curvature Side 1/2 and G2 on curved surfaces as Alias 2027.1; ball centres refined onto both surfaces**

## v0.157.0 (2026-12-06)

**Surface Fillet Lead section as Alias 2027.1 (Knee Ratio); G2/G3 above form 1 compared with Alias**

## v0.156.0 (2026-12-06)

**Board shows each tool's latest version; Surface Fillet catalogue line updated**

## v0.156.0 (2026-12-06)

**Form Factor 0.1 .. 2.0 in Surface / Bridge Fillet as Alias**

## v0.155.0 (2026-12-06)

**Duplicate Curve of trim edges (click on the edge of a trimmed surface); faster span search for curves on surface**

## v0.154.0 (2026-12-06)

**Surface Fillet ends in the plane of the input edges as Alias 2027.1 (within 0.024 mm of Alias' fillet on the curved test part, before 0.6 mm at the ends)**

## v0.153.0 (2026-12-06)

**Catalogue entry**

## v0.153.0 (2026-12-06)

**Surface Fillet checked against Alias 2027.1 on curved inputs (1 span as Alias; within 0.003 mm away from the ends) and G2 Curvature with Center Radius on oblique corners**

## v0.152.0 (2026-12-06)

**Surface Fillet G1 Tangent follows the corner angle as Alias 2027.1 (805 sections read over the Alias API, interpolated table); Rust and smoke tests on 45-150 degree corners**

## v0.151.0 (2026-12-06)

**Duplicate Curve as Alias 2027.1: free curves from curves on surface (fewest spans within 0.1 mm), surface edges (Pick > Edge) and isoparms (the surface clicked), compared over the Alias MCP**

## v0.150.0 (2026-12-06)

**Profile Blend and Freeform Blend as Alias 2027.1 (compared over the Alias MCP): Profile Blend turns the tangent CVs into the tangent plane with their length kept (0.0001 mm to Alias); Freeform Blend defaults to G1/G1, makes edges of different degree compatible, tangent lengths a third of the chord at the edge ends and along the edge's control polygon between (1e-6 mm to Alias)**

## v0.149.0 (2026-12-06)

**Personal marking menus (edit, saved in Blender's config, export/import/reset), Extend Free (drag a curve end or surface edge longer/shorter, change shown), Twist / Bend Rig, Mesh to Surface deviation; palette-started Dynamic Measurement / Set Surface Orientation take clicks in the view**

## v0.148.0 (2026-12-06)

**Set Visual / Geometric Surface Orientation, Expand Instances, Dynamic Measurement; smoke tests keep the user's scene settings**

## v0.147.0 (2026-12-06)

**Isoparm display and Patch Precision, Group / Ungroup / Delete Null Nodes, Object to Plane**

## v0.146.0 (2026-12-06)

**Suspend / Resume / Toggle Rebuilds, Curve Curvature locator, Visual Clip, Iso Angle curves skip degenerate edges**

## v0.145.0 (2026-12-05)

**Pick Subdiv / Subdiv Edge Loop / Loop From Edge, Draft Angle Create Curves, Iso Angle curves, shade Transparency, live deviation locators**

## v0.144.0 (2026-12-05)

**Layers menu (Alias), layer states Pickable / Reference / Inactive; fix: replacing picks kept already picked surfaces**

## v0.143.0 (2026-12-05)

**Symmetric Modeling live (history, trims mirrored), Layers > Symmetry, Pick Reference options**

## v0.142.0 (2026-12-05)

**Mesh Patch, Mesh Collar, Mesh Positioning, Mesh Extract Theoretical Intersection, Mesh Edge Reconstruct, Subdiv to Mesh, Displacement Map to Mesh, Light Tunnel, User Defined Texture, Box Mode, Pick Reference**

## v0.141.0 (2026-12-05)

**Mesh Bridge**

## v0.140.0 (2026-12-05)

**Mesh Project Normal, Cloud to Mesh; Mesh Cut on edge points and out-and-back spikes**

## v0.139.0 (2026-12-05)

**Symmetric Fillet Curvature Side 1 / Side 2 (as measured in Alias)**

## v0.138.0 (2026-12-05)

**Variable fillet radius manipulators (click, drag, type, remove radius points)**

## v0.137.0 (2026-12-05)

**Stitch And Seam; a click on a curve on surface picks the curve**

## v0.136.0 (2026-11-26)

**Pick CV box picks every CV in the box (coincident, behind each other, under surfaces); Shell Stitch gap report on small parts**

## v0.135.0 (2026-11-26)

**Shells as IGES B-rep (export and import), Shell Stitch edge count on small parts**

- The IGES export writes each shell with shared edges (502/504/508/510/514, a 186 around closed
- shells) when Shells as B-rep is on; the import reads them back into shells. Checked in Alias 2027:
- closed and open test shells come in with the right faces and open edges.

## v0.134.0 (2026-11-26)

**Mesh Cut, Mesh Merge, Mesh Weld Vertices as Alias describes them**

- Mesh Cut: splits a mesh into components along curves on it (from Mesh
  Project Curve or Mesh Intersect); the curve is traced across the
  triangles, its edge crossings become vertices, the mesh is split there.
- Mesh Merge combines meshes without welding; Mesh Weld Vertices is its
  own tool (coincident vertices merged, normals averaged).
- Mesh Intersect also between meshes and surfaces; segments are chained
  as a graph and candidate triangle pairs come from range queries, so
  crossings along triangle edges no longer break the curve.

## v0.133.0 (2026-11-25)

**Diagnostic Shade > Clay w/ AO**

- The model in Alias' clay colour with occlusion (Blender's Solid shading
- with cavity), the views' own shading back afterwards.
- Tool status board regenerated.

## v0.132.0 (2026-11-25)

**COS offset with Create History**

- The offset curves on surface follow their curve and surface.
- Tool status board regenerated.

## v0.131.0 (2026-11-25)

**Rebuild Curve > Match knots**

- The picked curves are refitted to the degree and knot spacing of the last
- picked curve (ends kept). Tool status board regenerated.

## v0.130.0 (2026-11-25)

**Curve & COS Offset on curves on surface; Tubular Offset on curved surfaces**

- Offsetting a curve on surface gives curves on surface at the distance on
- the same surface (side n x t, Flip / Both Sides, cut at the edges).
- Fix: Tubular Offset's lines were not found on curved rational surfaces.

## v0.129.0 (2026-11-25)

**Locators belong to their geometry, as in Alias**

- Distance, Angle, Radius and Closest Point keep a reference to the curve
- (parameter), surface (u, v) or snapped object of each point and are
- measured again when it moves or changes; a plain click on a surface lands
- on it. The board takes its version from the manifest.

## v0.128.0 (2026-11-25)

**Diagnostic Shade > Random Color; one list for the shades**

- Every surface in a colour of its own (Color Saturation 0.8 as Alias).
- The diagnostic shades switch each other off through shades_off.
- Light Tunnel's settings recorded (not built). Tool status board regenerated.

## v0.127.0 (2026-11-25)

**Show Orientation (Alias' Multi Color > Show Orientation); export colour fix**

- The back of surfaces in Alias' dark red (alias_check/MULTI_COLOR_2027.md).
- IGES export no longer takes a diagnostic shade's material as the surface
- colour while that shade is on. Tool status board regenerated.

## v0.126.0 (2026-11-25)

**Diagnostic Shade > Horizontal/Vertical (zebra) as Alias 2027**

- Alias' zebra is an OpenGL sphere map of the eye-space reflection with 16
- stripe pairs (Thickness, Repeats), rainbow bands and the light at the eye;
- rule measured on Alias' pixels and checked on Blender's
- (alias_check/ZEBRA_2027.md). Tool status board regenerated.

## v0.125.0 (2026-11-25)

**Diagnostic Shade > Iso Angle as Alias 2027**

- Map Types Single / Double / Multiple / Rainbow, Width, Number of Bands,
- Blur and vector as Alias' window; rules measured on Alias' pixels and
- checked on Blender's (alias_check/ISO_ANGLE_2027.md).

## v0.124.0 (2026-11-25)

**The Pick palette as Alias 2027**

- Pick Component with Alias' option box (types, Surface Types), Pick Locator
- options, Face, Cloud, All Objects/Lights, Pick by Shader, Pick by Layer,
- Pick Visible as a pick mode; palette order as Alias. Set-mode box picks
- filter everything they pick; Pick CV / Hull / Face keep the displayed
- surfaces out of Edit Mode. Recorded in alias_check/PICK_2027.md.

## v0.123.0 (2026-11-25)

**Diagnostic Shade > Isophotes as Alias 2027**

- Lines of equal brightness for a light vector: n.v = -1 + (2k+1)/Count,
  Thickness x the line spacing wide, Sharpness the faded part; Alias'
  defaults, line positions and pixel profiles recorded in
  alias_check/ISOPHOTES_2027.md (smoke test within 0.09).
- Drawn by a material (Material Preview while on) plus the line centres
  traced on the display and drawn 1 pixel wide, as Alias does.

## v0.122.0 (2026-11-25)

**Compact floating Tool Options window**

- As narrow as Blender allows; the height follows the options (counted while
  drawing) and changes with them; the tool name is the window title.
- The Text Editor panels are hidden in that window (one "Options" tab) and
  its main area is painted in the sidebar colour.

## v0.121.0 (2026-11-25)

**Palette icons, boxed tool groups, floating Tool Options window**

- A simple line icon for every palette tool and tab header (dev/make_icons.py,
  icons/*.png); Alias' sub-groups each in a box; Settings > Palette columns.
- The options of the last Surfcore tool float in a window of their own
  (floatopts.py); changing an option re-runs the tool (undo + redo), Trim
  Control shows there while Trim Surface runs.
- Smoke test: every palette entry has an icon; 171 checks pass.
