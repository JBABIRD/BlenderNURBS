# Pick > Object and Pick > Component on a structured import (Alias 2027.1, 2026-12-26)

Question: what does Pick > Object take after a file with groups in it was imported? Answer: the topmost group, that is the
file's group with everything in it. Pick > Component takes the single surface. A group in between is picked by its name in the
prompt line, in the Object Lister or in the SBD window, not by a click in the view.

## Scene
- `90_structured.igs` (the copy `roundtrip/struct90.igs`, imported with `alias_api.retrieve`): struct90 (the file's group) holds
  SRFC, SRFD (blanked), the line CRVE and the group grp_AB; grp_AB holds front_floor_long_name and SRFB.
- A second tree with one level more, groups made over the script interface around five 100 x 100 mm plates: top holds mid and p4;
  mid holds low and p3; low holds p1 and p2.
- Clicks and box drags posted to Alias' view (perspective window, seen from above); the pick list read over the script interface.
- STEP was not imported again for this. A STEP assembly arrives as the same kind of group nodes (STEP_STRUCTURE_2027.md), so the
  same rule is expected there, not measured.

## Pick > Object, left button
| Action | Picked afterwards |
|---|---|
| click front_floor_long_name (in grp_AB in the file's group) | struct90 only (one node, the file's group) |
| the same click again | nothing (the group is unpicked) |
| click SRFC (directly in the file's group) | struct90 |
| then click front_floor_long_name | nothing: any member unpicks the whole group |
| box over SRFB alone | struct90 |
| then click p1 (in low in mid in top) | struct90 and top: another tree is added, always its topmost node |

So grp_AB, mid and low are never picked by a click or a box in the view.

## Pick > Component, left button
| Action | Picked afterwards |
|---|---|
| click front_floor_long_name | front_floor_long_name |
| then click SRFC, box over SRFB, click p1 | all four surfaces |
| then click front_floor_long_name again | the other three |

Never a group.

## A level in between
- **Prompt line** ("Use mouse or enter name of item to pick / unpick"): `mid` + Enter picks the group mid, with Object and with
  Component.
- **Object Lister** (Windows > Object Lister, By Objects): the arrow at the left end of a row opens the group, a click on the row of
  mid picks mid. (Posted clicks needed the window activated first, and after a Pick > Nothing the first click on the same row did
  nothing.)
- **SBD window** (Windows > History View > SBD Window), Pick > Object and a box in it: over the whole tree it picks the topmost
  nodes; over the lower part only, it picked low (a group two levels down), p3 and front_floor_long_name: the highest nodes
  touched by the box.
- Arrow keys: up and down with Pick > Object and top picked, all four with Pick > Component and p1 picked: no change. They were
  posted to the main window, so a real key press with the focus in the view is not ruled out.
- No "pick parent / child / Nth level" command in Alias' menu files (`alias_ref/ui/Menus.json`, `menus_tree.txt`), and none found
  in the public help, which sends the reader to the Object Lister or the SBD window for intermediate nodes (Pick Component page).
- **Nodes above and below each other are not picked together:** with mid picked, a click on p1 with Pick > Object leaves top alone
  picked; with Pick > Component it leaves p1 alone picked.

## Transform > Move
- File's group picked, left drag over empty space: struct90 gets the translation, everything in it moves along (5.991 cm for a drag
  of 131 px), the nodes inside keep translation 0; the other tree stays.
- Inner group mid picked (by name), the same drag: mid gets the translation (5.991 cm), p1, p2 and p3 move, p4 and top stay.
- A press on an object while Move is active picks first, by the last pick tool: after Object it replaced mid by the topmost group
  of what was hit (struct90, top); after Component it picked the single surface p2.

## Not measured
- What is highlighted: Alias lay behind other windows, no screenshot was taken. The pick list holds one node, the group.
- Middle and right button (add, unpick), the option Filter unpickable layers with groups (PICK_2027.md has it for single objects).

## Surfcore
Outside imported files Pick Object takes the topmost group on a click or box, as Alias. Inside an imported file (v0.480.0, user request:
"Object in alias is grouped entities", the whole file is not what a click should take) it takes the innermost group the surface sits in, or the
surface alone when it is in no group. Pick Object's option Whole File, as Alias gives the behaviour recorded above. A click in Surfcore replaces
the picks and does not unpick; Ctrl+click adds.
