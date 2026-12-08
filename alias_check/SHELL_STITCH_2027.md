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
