# Delete > Delete Construction History / Delete Construction Metadata (Alias 2027.1), 2026-12-22

Recorded in the Learning Edition through the UI (objects picked over the API, menu clicked); messages read from the prompt line.

Delete Construction History (short name in the prompt line: dhist):
- nothing picked: no question; prompt line "No active objects to delete construction history for."
- picked objects without history (a plain surface made over the API): no question; "No active objects have construction history."
- a Surface Fillet (variable) with history picked: a "Confirm" dialog "Delete construction history\nfor active objects ?" with
  Yes / No (Yes is the default button); after Yes: "Construction history of type 'SurfaceFillet' removed"; has_history() then
  False; the fillet's inputs (floor, wall) had no history of their own and kept none.
- a plate changed by Soft Proportional Modification (history of the move) picked: the same question; after Yes
  "Construction history of type 'SoftMod' removed". So Soft Mod's link counts as construction history.

Delete Construction Metadata:
- nothing picked: "No active objects to delete construction metadata for."
- picked objects without metadata: "No active objects have construction metadata." (no question).
- the fillet (after its history was deleted it still had metadata: the Information Window listed it) picked: a "Confirm"
  dialog "Delete construction metadata\nfor active objects ?" Yes / No; after Yes the Metadata section is gone from the
  Information Window; the prompt line then showed only the pick prompt (a message, if any, was not seen).
- So the history and the metadata are separate: deleting the history keeps the metadata.

Delete > Delete Active (Alt+A) asks "Delete active?" Yes / No (answered No).

Information Window (Windows > Information Window), the picked fillet, all sections opened:
- a header per object (name, a pin button) with Name (editable), Bounding Box and Invisible check boxes, Layer (number, editable),
  Layer Name;
- Transform Info: Translate (mm), Rotate (rad), Scale, each X / Y / Z editable (red / green / blue marks), a Manipulate button;
- Pivot Info: Rotate Pivot (mm), Local Axes (rad), Scale Pivot (mm), read only;
- Bounding Box Info: Min, Max, Size (mm);
- Surf Geometry Info: Form(U,V) OPEN / OPEN, Degree(U,V), Spans(U,V), Curves(U,V) (editable), Param. Min(U,V), Param. Max(U,V)
  (0 / 30 along, 0 / 1 across for the fillet);
- Metadata: Command (Surface Fillet), then every stored option by its control-window name and value (Construction Type Radius,
  Section Type G1 Tangent, Variable Fillets On, Default Tangent Offset 5.0000, Form Factor 1.0000, Explicit Control Off, Flow Control
  Start / Interior / End Default, Modify range Off, Surface Type Single Surface, Short Edge Tolerance 0.0010, Create History On).
