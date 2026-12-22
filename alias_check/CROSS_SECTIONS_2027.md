# Cross Section Editor in Alias 2027.1 (compared 2026-12-22)

Driven in Alias' window (Windows > Editors > Cross Section Editor), results read over the API. Data: `cross_section_promote_2027.json` (mm).

## The editor
- New (+), Tools (wrench), Delete (bin; asks "Delete ... section group?"), All Objects (off), Apply, Clear; a row per group: visibility, name, comb.
- Three groups are always there, switched off: "X axis aligned 100.00 mm", "Y axis aligned 100.00 mm", "Z axis aligned 100.00 mm".
- New groups are called Axis Group, X Group / Y Group / Z Group (Axis Discrete), Picked Reference Group, Planar Group, Radial Group.
- Options (Cross Section Control), as they start:
  - Axis Increment: X / Y / Z on, Step 100 mm each, Auto range on (Start -5000, End 5000).
  - Axis Discrete: Section location 0, Delete.
  - Picked Reference: Number of references 0 (shown only). No Chain selection.
  - Planar: Number of planes 1, Step size 100, Mirror planes off.
  - Radial: Number of planes 10, Chain selection off. Prompt: "Pick a curve or isoparm".
  - Store as default off in all.

## Planes
- Axis Increment: whole multiples of the step (x -100, 0, 100).
- Radial, 10 planes on a cubic curve: at 0, 1/9 ... 1 of its length within 0.0002 of a ninth (not of its parameter), ends included, square to the
  curve within 0.002 degrees. Surfcore's rule was the same already.

## Promote
- Options: Sections type Section Data (default) / NURBS, Sort sections on, Merge sections on (grey with NURBS), Tolerance 0.1. A tool: the sections
  are picked in the view ("Pick sections to promote"), the space bar confirms. Surfcore promotes the whole active group at once.
- One group `xsec_group` per run on the default layer; its curves `xsec` in X_sections, Y_sections, Other_sections (Radial) with Sort sections.
- **Section Data:** degree 1, knots 0, 1, 2 ... The section of each surface is halved by its parameter until a chord lies within half the tolerance
  (0.05 mm). This rule gives Alias' points exactly on a quadratic dome (largest kept sagitta 0.0499, smallest split one 0.0515) and on the section at
  x -100 of the two cubic patches (26 of 26). At x 0 and x 100 it gives 22 and 34 CVs, Alias has 21 and 36: Alias joins and moves a few points near
  inflections by a rule not found. Pieces of touching surfaces are merged, the joint stays a CV.
- **NURBS:** degree 3, cubic pieces with triple knots at 1/2, 1/4 ... of the section, one curve per surface (never merged), one span where the section
  is a parameter line of a quadratic patch. 15 to 32 pieces (6 for a short section), 0.00002 to 0.031 mm off the true section.
  Surfcore: the ends first, halved until within 0.001 mm: 4 to 10 pieces, at most 0.00098 mm off. The number of spans therefore differs from Alias'.

## Not compared
Planar's manipulator, the curvature combs, Lock Curvature, Dynamic Section's options, Picked Reference's result, meshes.
