# Extend (Object Edit): recorded in Alias 2027.0.1 (2026-11-11)

Extend Object Options: Extend Type Linear / Extrapolate (default) / Along Edge; Merge on; Chain Select off;
Inter Continuity Check (greyed); Measurement Distance (default) / Percentage; Distance 0.000 (0 = drag
interactively); Percentage. Prompt "Select a CURVE, SURFACE or CURVE on SURFACE to extend."; the end nearer the
pick is extended ("Extend length: 20.000000 mm" on the prompt line).

Test (Top view, 3.5 px/mm): CV curve (1240,-520) (1260,-520) (1280,-510) (1300,-490), degree 3, 1 span, Extrapolate,
Merge, Distance 20, picked near its end. Result: still 4 CVs (degree 3, 1 span); read off the screen: CV1 (1264.6,
-520), CV2 (1288.9, -505.1), the end moved out along the curve.

Surfcore (core curve_extend, already used before): the end span's polynomial carried on by 20 mm of arc (s = 1.2229):
CV1 (1264.457,-520), CV2 (1288.914,-505.046), CV3 (1313.372,-475.138), 1 span: identical within the reading.
v0.31.0 adds Alias' options (Extend Type Linear, Merge off = separate curve, Measurement Percentage) and extends
the end nearer to the pick by default.

Not recorded: multi-span curves, Linear, Merge off, Along Edge, surfaces.
