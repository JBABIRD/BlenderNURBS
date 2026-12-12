# Shell Subtract / Intersect / Union (Alias 2027.1, 2026-12-12)

Palette Surface Edit > Shells flyout: Shell Subtract, Shell Intersect, Shell Union (functions ShellSubtract /
ShellIntersect / ShellUnion). Options in DefaultPrefs.json: Keep Originals `sh_*_keep_orig 1` (on), Shrink
`sh_*_shrink 0` (off).

## Test (UI, results over the API)
Two cubes, each six bilinear faces (normals outward) stitched with AlToolStitch into a shell: `cubeA` 0..10 mm on
every axis, `cubeB` 5..15 mm. Top view, picks on edges only one cube has.

Prompts: Union "Select a SHELL to union from." then "Select a SURFACE or SHELL to union from the shell. (Normals should
point out on object.)"; Intersect "Select a SHELL to intersect from."; Subtract "Select a SHELL to subtract from."
- The first pick makes a copy of the first shell at once (`cubeA#2`, picked).
- The second pick (cube B) runs the operation into that copy; there is no Go button, Enter does nothing more, the
  tool stays active for further picks. `cubeA` and `cubeB` stay unchanged (Keep Originals).
- Volumes of `cubeA#2`, measured from a closed mesh of it (AlToolMeshFromNurbs, merged, signed tetrahedra):
  Union 1875.0 mm^3 (36 triangles), Intersect 125.0 (box 5..10 on every axis, 12 triangles), Subtract 875.0
  (box 0..10, 24 triangles).

Typing a shell's name into the prompt line was not accepted; the Object Lister is greyed out while the tool waits.
Not run: Keep Originals off, Shrink on, curved shells.

The test objects were deleted, Pick > Object active.

Surfcore's volumes were already these (smoke test with a cube and a bulged box). v0.296.0 adds Keep Originals (on by
default, as Alias): the input shells stay, the result is a new shell named as a copy of the first (shell#2), picked
(smoke test "Shell booleans as Alias"). Shell Stitch now names further shells shell#2, shell#3 ... as Alias (Blender had made shell.001).
