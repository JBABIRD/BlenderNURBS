# Curve & COS Offset: recorded in Alias 2027.0.1 (2026-11-11)

Curve & COS Offset Control: Offset Mode Automatic (CV Offset, Explicit, Original), Offset Distance 5.0000 (mm),
Flip Offset, Offset Measure Arc Length (greyed); More Options: Deviation Tolerance 0.1000, Min. Span Length 0.1000,
Both Sides off, Attach off, Restore Connection on, Cut Curve Loops off, Blend on (G1 ...). Prompt "Select curve to
offset."; the offset appears at once (live) as "offset"; Next finishes.

Test (Top view, 3.48 px/mm): CV curve (800,-480) (850,-480) (900,-460) (930,-430), degree 3, 1 span. Offset to the
left (+5 mm): "offset", degree 3, 1 span; CVs read off the screen: (800,-475.1) (848.6,-475.2) (-, -) (926.4,-426.3);
the third CV was hidden.

Surfcore v0.29.0 (curveedit.offset_fit): the exact offset sampled at the original's parameters, fitted with the
original's knots, ends on the exact offset and end tangent directions kept, spans doubled only while the deviation
is above the tolerance: (800,-475) (848.74,-475) (897.58,-455.35) (926.46,-426.46), 1 span, deviation 0.028 mm.
Same span count, CVs within 0.2 mm of Alias' readings. A plain chord-length fit would have needed 2 spans (0.104 mm).

Test 2: CV curve (1000,-640) (1020,-640) (1040,-600) (1060,-600) (1080,-640) (1100,-640), degree 3, 3 spans, offset
5 mm: Alias "offset#2", degree 3, 6 spans. Surfcore v0.29.0 needed 12 (its 6-span fit was 0.159 mm off); with one
round of parameter correction (v0.29.1) 6 spans, 0.093 mm, and the 1-span test stays 1 span (Q1 848.78).

Not recorded: CV Offset / Explicit modes,
Both Sides, curves on surface (COS offset is not built in Surfcore).

## Surface Offset (Surfaces > Surface Offset)

Test 3 (2026-11-11): Skin of two CV curves (820,-370,0) (845,-370,15) (875,-370,-10) (900,-370,0) and
(820,-410,0) (845,-410,-12) (875,-410,8) (900,-410,0): "skin", degree 3 x 1, 1 x 1 spans (ruled). Surface Offset
with the skin picked runs at once (default distance; Alias' prefs are in cm: 0.5 = 5 mm): "offset#3", degree 3 x 1,
1 x 1 spans, CV box (817.8364, -412.2340, -17.1257) .. (901.8569, -366.7125, 9.6816).

Rules tried (at 5 mm): plain least squares over the surface: 0.15 mm off at best (any distance); every CV moved
along the normal at its Greville point: x exact (the corners), y 2.3 mm off; each edge's exact offset curve fitted
with its ends fixed: 0.028 mm off (adopted in v0.51.0: edges first, then the inside by least squares with the edges
fixed). Alias keeps 1 x 1 although that surface is about 0.4 mm from the true 5 mm offset inside; Surfcore checks
the whole surface against its tolerance (0.1 mm) and refines to 2 x 4 spans here.
