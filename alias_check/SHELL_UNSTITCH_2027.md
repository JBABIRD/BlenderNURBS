# Shell Unstitch (Alias 2027.1, 2026-12-12)

Palette Surface Edit > Shell Unstitch (Alias function ShellUnStitch, option editor sh_unstitch.options). Its only
option, Keep Originals, is `sh_unstitch_keep_orig 0` (off) in Alias' DefaultPrefs.json and in the user profile.

## Test (over the API)
Two bilinear plates (1 x 1 cm, side by side at x 0..1 and 1..2 cm) stitched with AlToolStitch (keep originals off)
into a shell, the shell picked, then `alias_api.execute("ShellUnStitch")`:
- A new group node at the top level, named as a copy of the shell: shell `shell` -> group `shell#2`, shell `uqshell`
  -> group `uqshell#2`. The group is picked; its surfaces are not picked by themselves.
- In the group, one surface per shell face, named `<shell>_xshell`, `<shell>_xshell#2` in the shell's face order
  (the first stitched plate is `_xshell`), CVs unchanged, untrimmed (the plates were untrimmed).
- The shell node stays in the DAG at first, unpicked and invisible; it is gone after the next command (Pick > Nothing,
  or Delete Active). With Keep Originals off the shell is therefore deleted.

Keep Originals on was not run (the option box needs the UI).

Side note: `alias_api.execute("DelActive")` opens a "Delete active?" Confirm dialog (Yes / No) and blocks the API
call until it is answered; it was answered through UI Automation (InvokePattern on the Yes button), without the mouse.

The test objects were deleted.

Surfcore v0.294.0 unstitches so (smoke test "Shell Unstitch as Alias").
