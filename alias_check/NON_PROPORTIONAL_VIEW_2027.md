# Set / Toggle Non Proportional View (Alias 2027.1, 2026-12-28)

View palette: **Set Non Proportional View** (`SetNonProportional`) and **Toggle Non Proportional View** (`TglNonProportional`). Neither has an option box. The preference is in
General Preferences > Miscellaneous > "Set Non Proportional View Tool": **Non Proportional Scaling Box**, off by default (`use_nonp_scaling_box` 0; off here too).
Off = drag, on = **draw a box** (this is what the user asked for: the box's two side lengths give the two scales).

Measured in an own Top window of 2297 x 1322 px (W x H); its two scales read over the API (world place of two pixels), drags by posted messages. The perspective window was put back afterwards.

## Prompt line
`Enter window SCALES (horiz, vert) (ABS):` in both ways. It stays after a drag; the tool goes on until another one starts.

## Drag (the option off)
| button | does |
|---|---|
| left | across: horizontal scale, up / down: vertical scale, both at once in a slanting drag |
| middle | horizontal only (the vertical part of the drag is ignored) |
| right | vertical only |

- About the **middle of the view**, wherever the drag starts (also from a corner): the world point there does not move.
- Right / up = larger (stretched), left / down = smaller.
- **Per mouse step of dx, dy px: horizontal scale x (1 + 2 dx / W), vertical x (1 + 2 dy / H)**; the other way divided by (1 + 2 |dx| / W): a drag there and back cancels exactly.

| drag | steps | measured mm per px, before -> after | rule |
|---|---|---|---|
| left, 200 right | 20 | h 0.1088376 -> 0.0915120 (1.18932) | 1.18932 |
| left, 100 up | 20 | v 0.1088376 -> 0.0936103 (1.16267) | 1.16267 |
| middle, 100 right + 100 up | 20 | h 1.09077, v unchanged | 1.09076 |
| right, 100 right + 100 up | 20 | v 1.16266, h unchanged | 1.16267 |
| left, 300 left + 300 down, from (1700, 600) | 10 | h 1 / 1.29415, v 1 / 1.55871 | 1 / 1.29420, 1 / 1.5589 |

## Box (the option on)
- Press, drag, let go: **the window then shows exactly the box**: horizontal scale = W / box width, vertical = H / box height, the box's middle in the middle of the view (600 x 100 px box: 0.0387767 and
  0.0112292 mm per px from 0.1484502, both exact). Same result from any corner, and the same with the left, middle and right button. A click without a drag does nothing.
- A second box works in the stretched view and multiplies on. (That the rubber band is drawn while dragging was not seen: the display was off.)

## Typed values
"1 5" gives exactly the ratio 1 : 5 (vertical : horizontal scale), "1 10" 1 : 10, "2 2" proportional. But the view jumps to the world origin with another zoom (2560 mm wide after the first entry, 6000 mm high
after the next): the model is out of sight until Look At. Seen three times; an oddity, nothing to copy.

## With the stretched view on
- **Toggle**: back to proportional with the *smaller* of the two scales (the larger stretch is taken away; ratio 12.3: the horizontal scale stays, ratio 0.29: the vertical), middle kept; again: the same two scales as
  before. The ratio is remembered through a zoom in between. In a window that never was stretched it does nothing (from the tool clip).
- **Look At** keeps the ratio: the picked objects fill the view in whichever direction is the tighter one (box + 25 %: 64 mm high -> 80 mm; without the ratio 200 mm -> 250 mm wide), centred.
- **Previous View** goes back to the view before with that view's own ratio. **Reset View** changed nothing in the Top window (neither ratio nor zoom nor place).
- **Track** (the palette tool): the picture follows the cursor in both directions (100 px right, 50 down at 0.30257 / 0.02458 mm per px: 30.257 and 1.229 mm).
- **Dolly** (the palette tool): while the stretched view is on it *is* the non proportional tool (same prompt, same rates per direction); after Toggle it is the usual dolly again.
  Dolly and track with Shift+Alt held: not measured (a posted message carries no modifier keys).
- **Picking** a curve and a CV with a click works at their place in the stretched picture.
- **Move** follows the cursor: left 100 px right and 100 up moved by 72.792 and 6.050 mm at 0.72792 / 0.06051 mm per px; middle horizontal only, right vertical only, as always.
- **Curvature combs**: not measured (the laptop's display was off, Alias does not draw then) and the help does not say. Its text ("the model appears squished or stretched, which may help reveal curvature problems")
  speaks of the model only.

## In the perspective window
Both ways work there too (also from the help: the icon in the NavBar).
- Drag: only the ratio of the two scales changes the picture: the vertical angle of view stays, across the picture is stretched by (vertical / horizontal) (100 px right and 100 up: 1.06592 = 1.16267 / 1.09076);
  the camera does not move.
- Box: the camera moves along its view direction to box width / W of the distance (120 -> 20.897 cm for 400 px) and sideways to the box's middle; the ratio becomes (box width / box height) / (W / H) = 2.302.
- Toggle takes the ratio away, the camera stays.
- Look At, track etc. in a stretched perspective: not tried. Front and Side windows: not tried.
