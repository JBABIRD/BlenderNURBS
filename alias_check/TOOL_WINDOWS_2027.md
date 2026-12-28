# Alias 2027.1's option and control windows (recorded 2026-12-28)

Learning Edition 2027.1, tools started over the script interface, windows read with UI Automation, own test plates. Reset was not pressed.

Two kinds; Alias' own menu file tells which a tool has (`Menus.json`: `optionFunc` = control window, `optionEditor` = option box).

## Control window (Surface Offset, Skin, Surface Fillet, Rail, Project, Panel Gap, Curve & COS Offset, Revolve, Horizon ...)

| When | What |
|---|---|
| The tool starts | The window opens at once, before anything is picked, with the values of the last use. |
| A pick builds the result | The window stays as it is, the tool goes on for the next pick. |
| A value is changed, Auto Update on | The result changes at once (Surface Offset, distance 5 to 7). |
| Auto Update off | The value stands in the window, the result stays; Update becomes active, a press on it changes the result (7 to 9). |
| Esc, Undo, Pick > Nothing | The window stays, the tool goes on. Undo in Surface Offset took nothing of the result back (tried once, over the script interface). |
| Pick > Object, Move | The tool ends, its window closes. The result keeps the last values. |
| Another tool starts | The first window closes, the new tool's opens in the same place (only one is open). A tool without a control window shows none. |
| The window's X | The tool goes on without a window. At the tool's next start it stays closed (Panel Gap, Revolve, Surface Offset); the option icon in the palette opens it again, and from then on it opens with the tool. (Once, for Surface Offset, it opened again without that.) |
| The tool starts again | The values are the last ones (distance 9). |

Buttons at the bottom: Reset, Update, Undo All, Next.

## Option box (Detach, Attach, Extrude, Close, Transform Curve, Apply Shaders ...)

Opens only from the option icon. Reset, Cancel, Go. Go: the values are kept and the tool starts, the box closes. Cancel: the changed value is not kept, the tool that was on goes on.
Another tool started while the box is open: the box closes.

## Surfcore (Floating Tool Options)

Built after this comparison:

- A tool that waits for picks shows its options, with the values it will run with; changed before the picks, they count for this run and are kept for the next start, also when the tool is ended without a run.
- For the tools that have a control window in Alias (`CONTROL_TOOLS` in `floatopts.py`, from `optionFunc`) the window opens with the tool. The others open it with their result, as before.
- Another tool takes the window over at its start.
- Closed on a tool, the window stays closed for that tool until its option box is opened (or the setting Floating Tool Options is switched on again).

Different, left as it was:

| | Alias | Surfcore |
|---|---|---|
| Move, Rotate, Scale, Pick Object after a tool | the window closes | the last tool's options stay (while they can be changed; user request) |
| Esc | nothing | ends the tool |
| Auto Update, Update, Undo All, Next | buttons in the window | a changed value changes the result at once; Ctrl+Z; the next pick |
| Tools with an option box only | no window after the result | the options of the result can be changed there |
| Option box | a window | a dialog at the mouse (the palette's option circle) |
