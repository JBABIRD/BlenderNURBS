# NURBS to Bezier (Alias 2027.1, UI, 2026-12-08)

Palette Surface Edit > NURBS to Bezier. Option window "NURBS To Bezier": Surfaces **Selected** (default) / Global,
**Keep Originals** on (tool_option_defaults.json: `mo_nurbs_to_bezier_all` 0, `mo_nurbs_to_bezier_keep_originals` 1);
buttons Split and Next. No API tool (searched `bezier`: only fillet / tubular options).

Input `pj2_srf` (built over the API): bicubic, knots 0 0 0 0 1 2 2 2 2 both ways, CV (i, j) =
(250 + 50 i, -300 + 50 j, 20 sin(1.1 i) cos(0.9 j)) mm. Picked, Split:

| name | u knots | v knots | CV (0,0) | CV (3,3) |
|---|---|---|---|---|
| surface | 0 0 0 0 1 1 1 1 | 0 .. 1 | (250, -300, 0) | (350, -200, -2.165) |
| surface#2 | 1 1 1 1 2 2 2 2 | 0 .. 1 | (350, -300, 11.7523) | (450, -200, 3.506) |
| surface#3 | 0 .. 1 | 1 .. 2 | (250, -200, 0) | (350, -100, -10.5389) |
| surface#4 | 1 .. 2 | 1 .. 2 | (350, -200, -2.165) | (450, -100, 17.0671) |

So: one bicubic single-span surface per span, named surface, surface#2 ..., ordered v outer / u inner, each keeping
its span's knot range; the original stays (Keep Originals). Not measured: Global, Keep Originals off, trimmed input,
curves on surface on the input.

## Surfcore (v0.182.0)

`surfcore.to_bezier` as above: options Surfaces Selected / Global and Keep Originals (on); Alias' names, order and
knot ranges. Before, it deleted the original, named the patches name.b0 ... in u-outer order and normalised the
knots to 0 .. 1 over the whole surface. Trims are not carried to the patches (not measured in Alias). Smoke test
"NURBS to Bezier Alias".
