# Shell Stitch (Alias 2027.1, over the API, 2026-12-08)

`AlToolStitch(keep_originals, detach_single_curves, detach_periodics, tolerance)` run with the UI's defaults from
tool_option_defaults.json: keep originals 1, detach single curves 1, detach periodics 1, tolerance 0.02 cm
(0.2 mm). The palette tool itself was not driven.

Input: five bilinear patches 100 x 100 mm in z = 0:
- st_a1 (x 0-100) and st_a2 (x 100-200), sharing an edge;
- st_b1 (x 0-100) and st_b2 (x 100.3-200.3): 0.3 mm apart;
- st_c on its own.

Result: 4 shells (bounding boxes read back): a1 + a2 (x 0-200), b1 (x 0-100), b2 (x 100.3-200.3), c. So one shell
per set connected along edges within the tolerance, and a lone surface becomes a shell of its own. With keep
originals on, the five surfaces stayed in the model next to the shells.

The 0.2 mm limit matches Unify Surface Orientation's connection test (alias_check/UNIFY_2027.md: 0.19 mm connects,
0.2 mm does not).

## Surfcore (v0.180.0)

`surfcore.shell_stitch`: the shared edges from breptopo.build with the Stitch Tolerance (default 0.2 mm, before
1 mm), one shell collection per connected set, a lone surface its own shell; surfaces already in a shell move to
the new one (an emptied shell collection is removed). Smoke test "Shell Stitch Alias".

Not built: Keep Originals (Surfcore moves the surfaces into the shell instead of copying them), the detach
options.

## The detach options (Alias 2027.1, over the API, 2026-12-23)

Inputs: a cylinder R 50 (degree 2 x 1, closed in u) and a 300 mm plate, joined by a 5 mm Surface Fillet with Trim Automatic (the plate has a round hole,
the cylinder is trimmed, the fillet is a closed ring). Stitched alone and together with each option on and off, then `ShellUnStitch` to read the pieces.
- Detach periodic surfaces (on by default): each surface closed in a direction becomes two faces: the surface itself unchanged (CVs, knots, still closed),
  trimmed to 0 .. 0.5 and 0.5 .. 1 of its parameter range, i.e. cut at its seam and opposite. Cylinder, fillet ring alone and all three together: 2, 2 and
  5 faces. The first piece is the 0 .. 0.5 one; the pieces follow one another in the place of the surface. Off: one face each.
- Detach single curves (on by default): the plate with the hole stays one face with the same CVs; per the API's text the hole's one trim curve is cut in
  two edges. No difference in the faces.
Not read (Alias crashed in the second round, dev/UI_TESTING.md): torus and sphere, uneven knots (middle of the range or of the knots), a closed surface
trimmed lengthwise.
Not built in Surfcore yet.
