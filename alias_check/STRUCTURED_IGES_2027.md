# Structured IGES import: observed in Alias 2027.0.1 (2026-11-13)

Test files (written by a script, not by Surfcore's exporter): `90_structured.igs` (= `roundtrip/struct90.igs`)
and `91_structured_levels.igs` (= `roundtrip/struct91.igs`). Plain 100 x 100 mm degree 1 planes (128) and one
line (126). Imported with File > Import > File (IGES options at their defaults); the prompt line said
"Translation of struct90.igs succeeded." Read in Windows > Object Lister (By Layers / By Objects) and the
layer bar.

struct90.igs: level 10 = SRFA (406/15 name "front_floor_long_name", colour 314 orange), SRFB; level 20 = SRFC
(colour 2 red), CRVE (line); level 0 = SRFD (status blanked); 402 form 7 group GRPAB (406/15 name "grp_AB") =
SRFA, SRFB; 406 form 3 on level 10 "body", on level 20 "trims".
struct91.igs: level 30 = PLAIN1 (no colour), PLAIN2 (colour 4 blue), 406/3 "plain"; level 40 = NONAME (no
level name, no colour); level 0 = COLGRN (colour 3 green), INNER; 402/7 GOUTER = (402/7 GINNER = INNER), PLAIN1.

Result:
- Each file becomes one top-level group named after the file (struct90, struct91), on DefaultLayer.
- Level n (not 0) becomes a layer. Its name is the 406 form 3 text on that level ("body", "trims", "plain");
  without one it is "LEVEL40". Level 0 stays on DefaultLayer. Layers are global: a second file's levels add
  layers next to the first file's.
- Layer colour: the colour of a coloured entity on that level (body orange from SRFA's 314 colour, trims red,
  plain blue from PLAIN2 although PLAIN1 came first and has none). A level without colours gives a layer
  without colour (LEVEL40). Which colour wins when one level holds several was not tested.
- Object names: 406 form 15 name if present (front_floor_long_name), else the DE entity label (SRFB, CRVE).
- 402 form 7 group: a group node named by its 406/15 name (grp_AB) inside the file group; members keep their
  own layers (front_floor_long_name and SRFB on "body" inside grp_AB). Nested groups are flattened: GOUTER
  holds PLAIN1 and INNER directly, GINNER is gone.
- Order inside the file group: ungrouped objects in file order, then the groups (SRFC, SRFD, CRVE, grp_AB).
- Blanked status (01) becomes an invisible object (SRFD, crossed-out icon).
- Not checked: what Alias does with an entity colour on level 0 (COLGRN green), DE label subscripts, 402 forms
  1/14/15, subfigures (308/408), transformation matrices (124) on entities, several colours on one level.
