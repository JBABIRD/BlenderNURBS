# Surfcore Exchange

Import and export of NURBS files for Blender 5.3 and 5.2, an advanced switch solution with Variant Sets and a Shader Library, without the modelling
tools of Surfcore Surfacing.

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
- **Advanced switches and variants**: see below.
- **Shader Library**: 78 automotive materials (paints, plastics, metals, glass, leather, lights ...), ordinary Blender materials for
  Material Preview, EEVEE and Cycles. Click a shader for the picked surfaces, or drag it onto a surface; Apply Shaders gives the current one
  to what is clicked (part, material, object or layer); Pick Up reads one off a surface. Its colour is written to IGES and STEP.
- Surfcore Surfacing contains all of this. Use one of the two: with both enabled it turns the imported objects into its
  own surfaces, and its panels take the place of these. Files with switches and shaders open in either. Surfcore Exchange replaces the older Surfcore IGES add-on and reads its objects.

## Advanced switches and variants

An advanced switch solution for versions and variants of a model, more than showing and hiding objects:

- a switch shows one of its children at a time, in the view and in renders: versions of a part, or whole models;
- switches work inside switches;
- Variant Sets connect several switches, and materials if wanted, to one button or key;
- New Version copies the shown version as a start for the next one;
- an IGES or STEP export of what is visible writes the shown versions only;
- everything is stored in the .blend file.

The panel is in the sidebar (N) > Surfcore > Variants; Create Switch and New Version are also in the Object menu and in the Outliner's.

| Command | What it does |
|---|---|
| Create Switch | The picked objects or groups, for instance two imported files, become the states of a switch |
| Click on a state | Shows this version and hides the others; the arrows go to the previous or next one |
| !All, !None, !Next, !Previous | All versions, none, the next or the previous one |
| Set as Default, Defaults | The state a switch goes back to; Defaults sets all switches back at once |
| New Version | A copy of the shown version as a further state, to go on working on |
| Variant Sets | A set keeps a state for every switch, and materials if wanted: one click brings the combination back |
| Hotkey | A key for a state or a set, stored in the file |
| Export | Visible writes the shown versions, All writes every version |

Example: a switch for the bumper and one for the wheels; the set "Base" shows the base bumper with 18 inch wheels, the set "Performance" the performance
bumper with 20 inch wheels.

Licence: GPL-3.0-or-later; the native core: Apache-2.0.
