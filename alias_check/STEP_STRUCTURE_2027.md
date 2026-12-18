# STEP: structure and geometry as Alias 2027.1 reads them (2026-12-18)

Recorded with `alias_api.retrieve` in Alias Learning Edition 2027.0.1 / 2027.1, files made by hand and by Surfcore's writer
(`surfcore/src/step_write.rs`).

## Structure
- **Assembly** (PRODUCT / NEXT_ASSEMBLY_USAGE_OCCURRENCE, placed at the origin): group nodes in group nodes, exactly as the file
  has them. The top group is the root product. A part may hold its own geometry and parts below it.
- GROUP + APPLIED_GROUP_ASSIGNMENT given to SHELL_BASED_SURFACE_MODELs: groups, but flat (neither GROUP_RELATIONSHIP nor a group
  listed as an item nests them). Given to faces: ignored.
- **Layers** (PRESENTATION_LAYER_ASSIGNMENT): only when given to the SHELL_BASED_SURFACE_MODEL, solid or curve (given to a face:
  dropped). The name comes from the description. Layers are flat; a name with slashes ("Body/Doors/Left", also "Left//Right",
  umlauts, "#") arrives as it is, as one layer.
- **Names** of surfaces, curves and shells are kept ("tray#2" too; a blank becomes "_").
- **Colours** arrive as shaders called "Shader", "Shader#2" ...: their names are lost. INVISIBILITY is shown as visible.
- **Curves**: every GEOMETRIC_CURVE_SET becomes a group of its own named after the set ("node" when it has no name). Curves listed
  directly in a SHAPE_REPRESENTATION come without that group; Surfcore writes the set (the form the standard names), called "curves".
- **Shells**: a solid (CLOSED_SHELL) and an open shell of several faces (OPEN_SHELL) are shell nodes. A shell whose parts do not
  share edges is split into its connected parts, in a group. One face in an open shell is a surface.

## Geometry
- A face bounded by its surface's own border arrives untrimmed (a ball, a tube and a bent patch checked).
- Trimmed faces with a hole, also on a tube, arrive trimmed.
- Four shells of a real model (487 faces, among them slivers 0.005 mm wide and balls with holes) arrive as 20 shells and 4
  surfaces; their bounds agree with the file (Alias gives the box of the untrimmed surfaces, so up to some mm larger).
- Not checked in Alias: the areas of single trimmed faces inside shells (the API does not give them), files of tens of thousands
  of faces.

## What Surfcore does
- Export: groups as an assembly, collections as layers (the folders around a collection in its name, "/" in a name doubled),
  shells with shared edges (sewn at 1/100, 1/10 and all of the shell tolerance, the next one only when it leaves fewer open edges).
- Import: as Alias; layer names that are paths become collections in collections (option, on). Open shells of several faces are
  shells since v0.442.0.
