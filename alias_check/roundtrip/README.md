# IGES round trip Surfcore -> Alias 2027 (2026-11-10)

`floor_mm.igs`: the floor of FILLET_2027.md (Skin, degree 3 x 1, spans 1 x 1, 300 x 300 x 30)
exported by Surfcore 0.18.7 from a Blender scene with Unit Scale 0.001 (1 unit = 1 mm). The
file is in mm (units flag 2).

Alias: File > Import > File (IGES options: Shrink Surfaces off, Logfile off; no unit option, the
unit comes from the file). "Translation of floor_mm.igs succeeded". Result: group `floor_mm`
with surface `skin#3`, degree 3 x 1, spans 1 x 1, bounding box (0,0,0) .. (300,300,30) mm,
lying exactly on the floor built in Alias from the same curves.

From a default Blender scene (1 unit = 1 m) the same 300-unit surface is written as 300000 mm,
so it arrives in Alias at its real size of 300 m (checked in the file, not imported in Alias).

## Trimmed surfaces (2026-11-10, Surfcore 0.19.2)

`trimmed_parts.igs`: the floor and wall of FILLET_2027.md after Surfcore's fillet trimmed them
(one outer loop each), exported from Blender (Unit Scale 0.001) as IGES 144 trimmed surfaces:
128 surface + per loop a 142 curve on surface with a degree-1 parameter-space 126 curve through
the trim polygon (no model-space curve, preference parameter space).

Alias: "Translation of trimmed_parts.igs succeeded"; surfaces `skin#6` and `skin_001`, both
degree 3 x 1, spans 1 x 1, displayed trimmed exactly like the Alias-built originals (floor cut at
x = 190, wall from the curved contact line up), checked after moving the copy by -400 in x.
Surfcore's own reader reads the file back trimmed as well (unit test and Blender re-import).
