# Symmetry Plane Align and Symmetric Modeling: measured in Alias 2027.1 (2026-12-16)

Over the Alias MCP (tools `SymAlign` and `ObjectSymmetric`), CVs read before and after. Lengths in cm. Both tools use
the symmetry plane of the object's layer (default Y = 0), also a slanted one, and act on curves and surfaces as soon as
one is clicked.

## Symmetry Plane Align (data: symplane_align_2027.json, 15 cases)

Help: https://help.autodesk.com/cloudhelp/2027/ENU/Alias-Tool-Palette-Reference/files/Object-Edit-palette/GUID-ECDCFDE5-F465-4F82-AB79-7FB762EA2699.html

With o a point of the plane, n its unit normal, E the CVs of the edge (or curve end) nearest the click (also when it is
the far or a side edge) and S the next row:

    E' = E - ((E - o).n) n          Project For Position on (default); off: E' = E
    S' = E' + ((S - E').n) n        S keeps its own height over the plane, straight above E'

All other CVs, the weights, degree and knots stay. Exact on all 15 cases (5e-6 cm). Project For Position is the only
option. Message: "Maximum distance a cv was moved was: (mm) ..."; the tool stays on for the next object.

History: moving a CV of S takes its partner in E along the plane (E keeps its height) and the other way round; E's own
height is not projected again. Moving the whole object ends the history.

## Symmetric Modeling (data: symmetric_modeling_2027.json)

Help: https://help.autodesk.com/cloudhelp/2027/ENU/Alias-Tool-Palette-Reference/files/Object-Edit-palette/GUID-237F638E-51BD-4EB1-BAA0-C1080379D562.html

The tool makes the object symmetric in itself; it makes no mirrored copy. CV i of the first half is kept, CV n-1-i
becomes its mirror image, the middle CV of an odd count is projected onto the plane. Nothing is split or joined: an
object lying on one side of the plane also keeps its CV count. The second half's knots mirror the first half's
(spans 1, 0.5, 1.5 become 1, 0.5, 1). The button Flip Master Side keeps the end half of the original instead; Alias
then leaves the original's knots, so that curve is not exactly symmetric (Surfcore mirrors the knots here too).

Surfaces: opposite U rows or opposite V rows are partners. Alias picks the direction itself. Nearest rule found: the
direction in which opposite CVs face each other best across the plane (smaller mean distance along the plane). It gives
Alias' choice for all ordinary surfaces tried and for 98 of 104 random ones; the exact rule was not found. Surfcore has
the option Surface Direction (Auto, U, V) for the rest.

Afterwards a moved CV moves its partner, a middle CV stays on the plane, and the plane goes with the object. In Alias'
window the side that is picked drives (help page); over the API a moved CV of the side that does not drive is put back.
Show Plane (on) draws the plane yellow, partners of picked CVs are marked blue.

## Surfcore (v0.427.0, symmodel.py)

`surfcore.symmetry_align` and `surfcore.symmetric_modeling`; the links are stored on the object (`sc_symalign`,
`sc_symmodel`) and applied when its CVs change, also while they are dragged. Freeze (remove history) ends them. Smoke
tests "Symmetry plane align Alias" and "Symmetric modeling Alias" check every case above.

Differences: the knots after Flip Master Side (above); Edge and Surface Direction can be chosen; a picked construction
plane or X / Y / Z = 0 can take the layer plane's place; the tools run on one click but must be started again for the
next object; objects with construction history of their own are refused with a message (not compared). The mirrored copy
with history that Surfcore called Symmetric Modeling before is now Mirrored Copy (`surfcore.mirror`), under the Layer
Symmetry box.
