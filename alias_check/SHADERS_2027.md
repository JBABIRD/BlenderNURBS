# Apply Shaders, Shader Lister, Shader Editor in Alias 2027.1 (recorded 2026-12-28)

Learning Edition 2027.1. Fourteen test plates of 80 x 80 mm: six single ones (p0 to p5), four of which two form a group (q0 and q1), four of which two lie on a layer of their own (r0, r1).
Two shaders made for the test ("red", "blue"). Which plate has which shader was read over the script interface after every step; clicks, boxes and the radial menus were posted to Alias' window.
Nothing of Alias' shader library was opened or recorded. The display was off, so nothing was judged by eye: what stands here is prompts, window contents and which surface has which shader.

## Apply Shaders

| Step | What Alias does |
|---|---|
| Start | Everything is un-picked; nothing is assigned to what was picked. Prompt "Use the MMB or the RMB to see tool menus", after the first press "Click on the geometry that you wish to assign the shader to". No option window opens. |
| Which shader | The one selected in the Shader Lister. |
| Click a surface (Component) | That surface gets the shader. Of a group only the clicked surface. Nothing stays picked. |
| Click it again, click another | The same: the tool goes on, each click assigns. |
| Box drag | Every surface the box touches gets it, also those only partly inside. Nothing stays picked. |
| Surfaces picked while the tool runs (over the script interface; the same would happen from the Object Lister) | The click works as a pick (it toggles) and the shader then goes to all that is picked, after which nothing is picked. So: a click on an unpicked surface assigns to it and to all picked ones; a click on a picked one assigns to the other picked ones and not to it; a click on empty space assigns to the picked ones. A box toggles in the same way. |
| Middle button | Radial menu: up Assign By Component (the start value), right By Material, down By Object, left By Layer. Prompt while held: "Choose an assignment mode to assign a shader to geometry". |
| By Material | All surfaces with the clicked one's shader. |
| By Object | All surfaces of the clicked one's group. |
| By Layer | All surfaces on the clicked one's layer. |
| Right button | Radial menu of four tools, each then waits for a left click. Prompt while held: "Choose a tool". |
| up, Make Material Active | "Click on geometry to make shader active/assignable". The click makes that surface's shader the active one, DefaultShader as well, and the tool goes back to assigning. |
| right, Shader Edit Tool | "Click on geometry to open the Shader Editor". The editor shows the clicked surface's shader; the tool stays in this step, the next click shows the next surface's shader. |
| down, New From Current | "Click on geometry to duplicate shader". Makes a copy ("blue" gives "blue#2", then "blue#3"), opens the Shader Editor with it and makes it the active shader. The copy is NOT given to the clicked surface (the help says it is). The tool stays in this step. |
| left, Add Layer | "Click on geometry to create a new layered shader" (prompt only, not carried out). |
| Undo | Takes back the last click; the tool goes on. |
| Esc | Nothing: the tool goes on. Another tool ends it (also Alias' help). |

From the help, not seen (display off): the view switches to hardware shade when the tool starts.

## Shader Lister and Shader Editor

| Command | What Alias does |
|---|---|
| Click a row | The shader becomes the active one; an open Shader Editor shows it. |
| Assign to Objects (button in the row) | The picked objects get the shader and stay picked. The Shader Editor does not change to it. |
| Pick Objects (button in the row) | The objects that have the shader are picked, instead of what was picked. |
| New | A shader "Shader" at the end of the list, shown in the Shader Editor, on no object, also when objects are picked. |
| Duplicate | A copy "name#n" of the selected shader, shown in the Shader Editor and active. Picked objects do not get it. |
| Delete | Asks: "OK to delete the active shader ?", OK / Cancel. After OK the surfaces that had it have DefaultShader; DefaultShader is then the active one. |
| Rename (Shader Name in the editor, Enter) | The lister shows the new name at once, the surfaces keep the shader. A name that is taken gets the next number ("blue" gives "blue#2"). |
| A value changed (Diffuse Intensity 0.4, Enter) | It is the shader's value at once, for every surface that has the shader; there is no Go or Update. (Read over the script interface; the display was off.) |
| Undo | One Undo after a delete, two renames and a changed value took none of them back. One Undo after Assign to Objects did not bring the old shader back either (tried once). |
| DefaultShader > Assign to Objects | The picked objects have the default shader, stay picked; the active shader stays the one it was. The old shader stays in the lister. |
| Shader Edit Tool (Apply Shaders) | The clicked surface's shader is also the active one afterwards. |

## Which shader new geometry has

**The active one** (the row selected last in the Shader Lister), not always DefaultShader. Measured: Sphere with "red" active: red; Cube with "blue" active: all six faces blue;
Cylinder with DefaultShader active: DefaultShader; Skin between two red plates and Surface Offset of a red plate, a third shader active: that third one.
Pieces of a surface keep theirs: Detach of a blue plate with the third shader active gave two blue pieces.

## Option box of Apply Shaders

Show Shader-lister (off), Apply shaders to hidden objects (off), Use FullScreen Mode (off), Hide Main Menu UI and Hide Windows (on, greyed while FullScreen is off). Reset, Cancel, Go.
