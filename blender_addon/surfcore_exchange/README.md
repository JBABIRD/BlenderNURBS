# Surfcore Exchange

Import and export of NURBS files for Blender 5.2, without the modelling tools of Surfcore Surfacing.

| Format | Import | Export |
|---|---|---|
| IGES (.igs, .iges) | yes | yes, shells as B-rep on request |
| STEP (.stp, .step) | yes | no |
| Alias (.wire) | Windows with Alias 2027.1 or newer | Windows with Alias 2027.1 or newer |

- File > Import > CAD (Surfcore Exchange), or drag files onto the 3D view. File > Export for IGES and Alias Wire.
- A surface becomes one mesh object that shows the exact surface cut to its trim. The NURBS is kept on the object, so an
  export writes the original surface, not the mesh. Moving, turning and scaling the object, also with Apply, moves the NURBS
  along. After edits of single points the surface is still written as it was imported.
- Layers, groups, names, colours and hidden objects come along in both directions. Blender's own NURBS, Bezier and poly
  curves and NURBS surfaces are exported too.
- Alias files keep the whole layer structure: layer folders, subfolders and layers are collections in collections, both ways,
  in the same order. With Objects: All, empty layers and folders are exported too. IGES knows layers only, no folders.
- Alias files are read and written by the installed Alias and need its licence. Files saved by the Alias Learning Edition
  cannot be imported: Autodesk's interface refuses them.
- Surfcore Surfacing contains all of this. Use one of the two: with both enabled it turns the imported objects into its
  own surfaces. Surfcore Exchange replaces the older Surfcore IGES add-on and reads its objects.

Licence: GPL-3.0-or-later; the native core and the wire helper: Apache-2.0.
