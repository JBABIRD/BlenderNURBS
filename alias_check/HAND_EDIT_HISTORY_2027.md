# A surface with construction history changed by hand: recorded in Alias 2027.1 (2026-12-26)

Surfcore does not do this, by the user's decision (2026-12-26): it asks nothing, keeps the history and puts the hand change on the surface again, adapted, whenever
it is rebuilt (`handchange.py`, `handmath.py`). Input: a Skin (tool Skin, Create History on) between two degree 3 curves, and a Surface Fillet of radius
10 mm between two surfaces (built over the script interface with history on). The picks and drags were posted mouse input, never a CV edit over the script interface.

| built surface | picked | tool | Alias |
|---|---|---|---|
| Skin | one CV (Pick > CV) | Transform > Move | asks at the press of the mouse button, before anything moves |
| Surface Fillet | one CV | Transform > Move | the same question |
| Surface Fillet | the whole surface | Transform > Move | the same question |

The box is titled "Confirm":

    An active item has construction
    history.  Transforming the item
    will cause history to be removed.
    Do you wish to continue?

Buttons Yes and No; Yes has the keyboard focus (the default).

- **No** (tried on both): nothing moves, the history stays, the pick stays and Move goes on. The next press asks again.
- **Yes**: the prompt line says "Construction history of type 'SkinTool' removed" ('SurfaceFillet' for the fillet). The press that asked moves nothing: the next drag
  does, without a question. Afterwards the surface has no history (`is_construction_history_resulting_surface` 1 before, 0 after).
- After Yes the hand edit stays because nothing rebuilds the surface any more: the input curve of the Skin was moved by 20 mm, without a question, and the Skin kept its CVs,
  the one moved by hand too. So Alias has no case "hand edit and history together", nothing is lost silently and nothing is merged.
- The two surfaces the fillet had trimmed stay trimmed after Yes. Their own history mark went from 1 to 0 together with the fillet's.

Not tried: Yes for a CV of the fillet, Move on a whole Skin, Rotate / Scale / Move CV, tools that change the shape (Align, Smooth), an Extrude, Undo after Yes, a
setting that switches the question off (none was looked for), a built surface that is itself the input of another tool.
