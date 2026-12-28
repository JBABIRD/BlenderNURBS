# Alias 2027.1's tool palette against Surfcore's (2026-12-28)

Source: the "Palette" level of Alias' own layout file (`alias_ref/ui/Menus.json`), which lists tabs, tools, their order and the named sub-groups.
The palette on the screen was then read with UI Automation, tab by tab (below).

Compared, twelve tabs (Pick, Transform, Curves, Curve Edit, Object Edit, Surfaces, Surface Edit, Subdivision, Mesh, Construction, Locators, Evaluate):

| | Before | Now |
|---|---|---|
| Names of the tools | the same | the same |
| Order | the same in eleven tabs; Object Edit had the rigs and Object Editor last and Query Edit, Smooth before Patch Precision | the same in all twelve |
| Boxes | wider than Alias' sub-groups in most tabs (Pick had 3, Alias 6) | each named sub-group in its own box, the single tools between two sub-groups in one |

What stays different:

- Tabs Paint and View are not there, as are Subdivision's modelling tools (Blender's own are used) and Align 2008, Skin 2012, Animation Sweep, Dynamo, Dynamo Player, Pedestrian Protection.
- Primitives is one menu entry, in Alias six tools in a sub-group. Alias' tool boxes (Keypoint Curve, Blend Curve, the rigs) are inside the tabs, not windows.
- Tools of Surfcore's own stand beside the ones they are nearest to: Curves and Surfaces (Pick), 2 Planes, Adjust, Extend Free, GExtrap, FDesign, 4 Point Surface, Settle Area,
  Take Back Area, Deviation Table and Cross Section Editor (Alias: Windows menu), the two Non Proportional View commands (Alias: View tab).
- The icons are Surfcore's own drawings; Alias' are not copied.

## The palette on the screen

- All twelve tabs show the tools in the order of the layout file.
- **A named sub-group is one entry: the member used last. The others fly out from it.** Surfcore shows all members, in a box per sub-group: nothing is hidden, but the tabs are longer.
- Several tabs can be open at once (Surfcore: one at a time).
- In the layout file but not shown on the screen: Visual Clip (Evaluate), Subdiv Radial Symmetry and NURBS to Subdiv (Subdivision). Surfcore has Visual Clip and NURBS to Subdiv in these tabs.
