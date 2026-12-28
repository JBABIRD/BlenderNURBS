# Surfcore Exchange

Import and export of NURBS files for Blender 5.3 and 5.2, without the modelling tools of Surfcore Surfacing.

| Format | Import | Export |
|---|---|---|
| IGES (.igs, .iges) | yes | yes, shells as B-rep on request |
| STEP (.stp, .step) | yes | yes, AP242 or AP214, shells with shared edges |

- File > Import > CAD (Surfcore Exchange), or drag files onto the 3D view. File > Export for IGES and STEP.
- A surface becomes one mesh object that shows the exact surface cut to its trim. The NURBS is kept on the object, so an
  export writes the original surface, not the mesh. Moving, turning and scaling the object, also with Apply, moves the NURBS
  along. After edits of single points the surface is still written as it was imported.
- Layers, groups, names, colours and hidden objects come along in both directions. Blender's own NURBS, Bezier and poly
  curves and NURBS surfaces are exported too.
- STEP keeps groups in groups (as an assembly). It has layers but no folders: a layer in folders is written with its path as its
  name ("Body/Doors/Left"), and such names become collections in collections on import. Alias shows them as flat layers.
- Surfcore Surfacing contains all of this. Use one of the two: with both enabled it turns the imported objects into its
  own surfaces. Surfcore Exchange replaces the older Surfcore IGES add-on and reads its objects.

Licence: GPL-3.0-or-later; the native core: Apache-2.0.
