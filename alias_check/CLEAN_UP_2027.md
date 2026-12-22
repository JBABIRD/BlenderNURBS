# Clean Up in Alias 2027.1 (compared 2026-12-22)

Delete > Clean Up, driven in the window on a scene made over the API.

- Options, in this order: Delete Null Nodes (**off**), Delete Empty Layers and Folders, Delete Unused Shaders, Delete Empty Selection Sets, Delete Unused
  Curves on Surface, Delete Locators (these five on), Delete Construction History (off), Zero Transforms (off). The last two are not in the help of 2022 / 2023.
- Go asks "Are you sure you want to clean up the following items?" with the list, Yes / No. It works on the whole scene, nothing need be picked.
- Defaults: an empty layer and an unused shader went, a layer holding a curve, DefaultShader and an empty group stayed.
- All on: the empty group went ("1 dag node(s) being deleted."), a group holding a curve stayed. Zero Transforms: a group moved by 50 mm and turned by
  20 degrees, the curve in it and a curve moved by (10, 20, 0) mm had translation, rotation 0 afterwards, the CVs stayed in place.

Surfcore: the same options, order and defaults; the options and the question are one dialog. Zero Transforms leaves the pivot (Blender's location) where it was,
as Surfcore's own Zero Transforms does. Not tried in Alias: curves on surface, locators, sets, history (which of them count as unused).
