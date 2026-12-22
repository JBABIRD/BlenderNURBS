# Object Edit > Object Editor (Alias 2027.1, 2026-12-22)

Recorded through the UI (tool started with `alias_api.execute("ObjectEditor")`, handles dragged with the mouse, CVs read over the API).
Raw CVs: object_editor_2027.json. Curve: cubic, 4 uniform spans; surface: bicubic, 3 x 3 spans, 6 x 6 CVs.

## How the CVs move
- **Minimum change, with the place AND the first derivatives asked for at every control point** (curves C, C'; surfaces S, Su, Sv, not
  Suv): of all CV moves that give each point its new place and keep its derivatives (direction and length), the one with the
  smallest sum of squares. Curve, one point dragged: Alias' CVs within 2.4e-15 cm of the rule; without the derivatives 3.5e-5 cm off.
  Surface: 6.2e-16 cm; without the derivatives 4.2e-3 cm off.
- Two points: both hold place and derivatives; the CVs of both take part (dragging the second moved CVs only the first reaches):
  2.2e-15 cm.
- Edge constraints hold whole CV rows as they are: Position 1, Tangent 2, Curvature 3; the rest solves by the same rule, also when it
  gets wild (Curvature left two rows for a point: CVs moved up to 5.3 m; the rule within 2.8e-11 cm).
- Not seen: what happens when too few CVs are left for all requests (Alias crashed before that test); the influence buttons.

## Handles
- The click that picks the object also sets the first control point there; Shift + middle button adds more; the right button on a point
  removed it (also without Shift).
- A drag moves the current handle, wherever it starts: left button X, middle button Y in the perspective view.
- The long arrow slides the point along its tangent (moved along C'(u) exactly), the box on it, the arcs and the dotted axis lines
  belong to the tangent; a small cone behind the point changes its parameter ("shift-select to change handle parameter").
- An edge is clicked on its line (not on its word): Free, Position (blue, thick), Tangent (green), Curvature (red), the word in yellow at
  the edge's middle; the CVs that can move are drawn light, held rows dark red.

Surfcore since v0.457.0: the same CVs; control points hold their tangent from the start (Hold Tangent can be switched off); drags by
button as above when they start on the point; the edge colours and words as Alias (orange: continuity not met).
