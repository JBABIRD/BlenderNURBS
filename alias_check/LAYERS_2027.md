<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Layers menu in Alias 2027.1 (2026-12-17)

Six short curves; the menu's commands run from a script, layers / objects read back over the API. "Picked" = the layer's button is light blue. One layer is the **current** one (dark blue button): new objects go there.

## New ones
- New Layer `L<n>`, New Folder `F<n>`: n = the lowest free number, layers and folders together (L7, F8, L9, L10, F11 ...; numbers of deleted ones are used again). A new layer has no colour, becomes current and the only picked one. With
  layers of a folder picked it is still made outside the folder, at the end.
- New Layer from Selected Objects: `L<n>` as above with the picked objects; they stay picked.
- New Folder from Selected Layers: `F<n>` at the end with the picked layers in their order; they stay picked.
- Duplicate Layer(s) and Contents: `name#2`, right after the original in the same folder; also for a renamed layer (hood -> hood#2). Objects copied as `ly0#2`. Original and copy are both picked afterwards. A folder: `F11#2` with all layers
  (`L7#2`, `L10#3` ...: next free #) and objects; only the two folders picked. An empty layer can be duplicated. No layer picked: nothing.

## Objects
- Assign Objects: into the **current** layer, not into layers that are only picked ("Objects assigned to "L10" number 10"). A click on a layer's button makes it current and picked.
- Pick Objects: the picked layers' objects are **added** to the pick, also from Reference and Inactive layers. Hidden layer: nothing, and the box "Objects on Invisible Layers were not picked". After All Layers it picks the
  construction entities too (they are on the DefaultLayer).
- Setting Reference or Inactive unpicks the layer's objects.

## Selecting layers
- Layers by Picked Objects: the picked objects' layers become the picked ones (replaces the pick); **the DefaultLayer is always picked with them**; nothing picked: only the DefaultLayer.
- All Layers: every layer and folder, the DefaultLayer too.
- Layer Range: no window; the prompt line asks "Select Layers by Name, Number or Range(eg. L123-L128):". `L7-L10` and `2-4` both go by **number** (2-4 took the layers with the numbers 2, 3, 4, named oldO, oldX, oldZ), layers inside a folder
  and folders in the range too (L7-L10: F9, L7, L8, L10). Replaces the pick. Empty input ends it.

## Colours
- Random Layer Colors: the picked layers, or with none picked **all**; only those **without a colour** get one. Dark colours: in the 10 seen, one channel is 127, one 0, the third anything between. The same for Random Folder Colors.
- A folder's colour shows on all layers in it (their own colour is kept and comes back when the folder's is cleared).
- Clear Layer Colors / Clear Folder Colors: the picked ones; Clear Folder Colors with none picked: all folders. (Clear Layer Colors with none picked: not tried.)

## Symmetry
- On / Off: the picked layers; plane through the origin with normal Y at first.
- Create Symmetric Geometry: a real copy `ly3_symmetric`, mirrored in the CVs, on the same layer; then the layer's **symmetry is switched off**.

## Deleting (each asks first; the first button is the default)
- Merge Duplicate Layers: "The duplicate named layers will be merged. For example, L10#2, L10#3, L10#4, will be merged to L10" OK / Cancel. All layers of the scene, none has to be picked, also across folders; folders `F11#2` -> `F11`.
  Objects keep their names. The first layer keeps its colour.
- Delete Unused Layers and Folders: "Delete empty Layers and Folders?" Yes / No. All empty ones, also inside folders; a folder with a used layer stays.
- Delete, a layer: "Delete layer "hood" ?" (with Don't Ask Again) OK / Cancel: **its objects go to the DefaultLayer**.
- Delete, a folder: "Delete folder "F11" and its layers, or only the folder?" **Folders and Layers** (default) / Folders Only / Cancel. The first: folder and layers gone, objects on the DefaultLayer. (Folders Only not tried.)
- Delete Layer/Folder and content: "Delete all folders, layers, and their contents? This cannot be undone." OK / Cancel: the objects are deleted.

Not looked at: Toggle Unused Layers in Layer Bar, Set Symmetry Plane, Suspend Symmetry Display, the deletion of a layer that is still symmetric.

## Where Surfcore differs (read in layers.py, v0.430.0)
Copies are `Name.001` (Blender's own rule); Delete on a folder moves its layers up instead of deleting them (Alias' "Folders Only"); Delete, Merge and Delete Unused ask nothing; a folder's colour does not pass to its layers; Layer Range takes
positions in the list, not numbers.
