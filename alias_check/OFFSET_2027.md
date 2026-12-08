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

## Exact results over the Alias MCP (Alias 2027.1, 2026-12-07; defaults: Automatic, 5 mm, tolerance 0.1 mm)

Curve & COS Offset is the last entry of the Curves palette; picking a curve makes the offset at once (in a group
"Offset_Group"), Next finishes. Inputs built over the API (mm, z = 0), offset to the left of the curve direction:
- A: cubic Bezier (0,0) (50,0) (100,20) (130,50) (test 1 moved): "offset", degree 3, 1 span, knots [0, 0.972301],
  CVs (0,5) (48.599914,5.01205) (97.264769,24.37641) (126.464466,53.535534).
- B: degree 3, 3 uniform spans (knots 0 1 2 3), CVs (300,0) (320,0) (340,40) (360,40) (380,0) (400,0):
  "offset#2", degree 3, 6 spans, knots [0, 0.451039, 0.919859, 1.586629, 2.253398, 2.726391, 3.173256], CVs
  (300,5) (309.017937,4.966158) (322.33658,15.155546) (336.539072,38.13461) (349.999776,45.009854)
  (363.492581,38.120165) (377.702479,15.073279) (391.06457,4.962387) (400,5).

Findings: the ends lie exactly on the offset, but the end tangents are NOT kept (A's second CV is 0.012 mm off the
tangent line; B's start tangent turns 0.2 deg). Alias' curves lie within 0.018 mm (A) and 0.035 mm (B) of the
exact offset. Every original span is split in two for B; each original span's parameter range is scaled
(B: 0.919859, 1.333539, 0.919858; A: 0.972301), close to but not equal to the ratio of offset to original arc
length (0.9725; 0.914, 1.306, 0.914) and not 1 - kd at any one point. Not matched by: least squares of exact
offset points at the original's parameters (uniform or interior samples, ends fixed), chord-length
parameters, moving each CV along the normal at its Greville point. Rule still open; Surfcore (same span counts)
differs by about 0.2 mm in the CVs.

## Rule found (2026-12-08, offline from the two exact results above)

For given span breaks (intervals of the ORIGINAL's parameter t; the original's knots are always breaks):
1. each result span is sampled at 6 equal steps of t (7 points, ends shared); the samples are the exact offset
   points O(t) = C(t) + d n(t) (n: the left normal in the curve's plane);
2. their parameters on the result add up from the original's start: u[i+1] = u[i] + (t[i+1] - t[i]) |O[i+1] - O[i]| /
   |C[i+1] - C[i]|; the result's knots are the u at the breaks (simple interior knots);
3. the CVs are the plain least-squares fit to all samples with the first and last CV on the exact offset ends (no
   tangent constraint, no parameter correction).
A: knot 0.9723015 (Alias 0.972301), CVs within 1.1e-5 mm. Any other sample count than 6 per span is 20 to 100 times
worse. B with the breaks t = 0 0.527572 1 1.5 2 2.476953 3: knots within 5e-7, CVs within 5.7e-5 mm (two breaks
solved from two of Alias' knots; the other three knots then follow to 1e-7, so the model is well supported).
Not found: where Alias splits a span that misses the tolerance (B's 0.527572 and 2.476953 are not mirror images
although B is symmetric: Alias splits one span at a time and refits, or works along the curve). Ruled out as the
split point: the middle in t, u, arc length or turning angle, the worst point, error zero crossings / centroid /
median / balance, optimal knots. Measurements that would settle it: A at Deviation Tolerance 0.01 mm (2 spans: one
split alone), the same with A's CVs reversed, and B reversed.
Measured 2026-12-08 in the Alias 2027.1 UI (no API: the curve typed in, CVs read in the Information Window, 4
decimals): A moved by (40, -60), Deviation Tolerance 0.01 mm: still 1 span (the rule's fit is 0.0040 mm from the
true offset, measured as distance to the original minus 5 mm; the 0.022 mm above is the parametric error, which
Alias does not use). Tolerance 0.0025 mm: 2 spans, CVs (40,-55) (64.3769,-54.9982) (112.9843,-45.2717)
(151.9143,-21.0078) (166.4645,-6.4645): the rule with the split at t = 0.5000005 gives exactly these (solved from
CV 1; CVs 2 and 3 then agree to the last digit). So a single span is split at the middle of the original's
parameter. B's uneven splits (0.527572, 2.476953) remain unexplained: B reversed would show whether they depend
on the direction.
B reversed (same UI session): CVs (400,0) (380,0) (360,40) (340,40) (320,0) (300,0) moved by (-240, +20), offset
with Flip Offset (distance -5, so the offset lies on the same side as B's): 6 spans; its interior CVs (moved back)
(391.0646,4.9624) (377.7025,15.0733) (363.4926,38.1202) (349.9998,45.0098) (336.5391,38.1346) (322.3366,15.1555)
(309.0179,4.9662) are B's result in reverse order (to the 4 decimals shown). So the result does not depend on the
curve's direction, yet it is not mirror-symmetric although B is (B's CV 1 mirrored about x = 350 would be
(390.982, 4.966), Alias has 391.065): the uneven splits come from something else (perhaps Alias reverses a curve
offset to the negative side and offsets it to the positive side; B with Flip against reversed B without Flip, both
offset into the bump, would test that).
Offset Mode Original (same session, on the reversed B above, Flip): 3 spans (the original's), the tolerance greyed
out; CVs moved back (300,5) (318.1795,7.0054) (339.3652,46.6202) (360.6348,46.6202) (381.8205,7.0054) (400,5),
mirror-symmetric. The rule above with the original's knots as the only breaks gives (318.1797,7.0033)
(339.365,46.621) ...: 0.0021 mm off. Other sample counts are worse (5: 0.008, 8: 0.008, 100: 0.020), and so are
the plain original parameter (6.9 mm), the original's knots (2.5), end tangents kept (2.0), one parameter
correction (0.54) and the exact speed ratio instead of chords (0.021). Surfcore v0.173.0 builds Original this way.
Offset Mode Explicit (same session, same curve): Explicit Control Options Degree Explicit 3 (or Min), Spans Explicit 1
(or Max); with Spans 2: 2 spans, CVs 1 and 3 (moved back) (328.3102,13.0159) (371.6898,13.0159), symmetric (the
middle CV was above the view). The rule with the break at the middle of the original's parameter (t = 1.5) and 6
samples per span gives (328.3135,13.0058): 0.010 mm off; other total sample counts are worse (10: 0.033, 14: 0.022),
and samples on the union of the original's knots and the break are 0.65 mm off. Surfcore v0.173.0 builds Explicit this
way (Degree / Spans; the Min / Max choices are not built).
Offset Mode Explicit with Spans "Max" (same curve, 5 mm, Deviation Tolerance 0.01; choosing Max resets the
spans field to 1): Max 4 gives 4 spans, CVs (moved back) (318.1724,5.8821) (333.1260,36.8551) (350,44.7249)
(366.874,36.8551) (381.8276,5.8821): the Automatic rule with breaks 0 1 1.5 2 3 (the middle span split at its
middle) within 0.0009 mm. Max 5 also gives 4 spans (so the two outer spans, with equal errors 0.2001 mm, seem to
be split as a pair). Where Automatic then splits them (0.527572 and 2.476953) is still not explained: not the
error maximum in the span (t 0.175), not the split that balances the halves' errors (0.393), not the one that
minimises the largest error. Max is not built in Surfcore.

Offset Mode CV Offset (same session, same curve, tolerance 0.1 active, extra option Keep Continuity off): 3 spans,
the original's knots; CVs (moved back) (300,5) (318.0790,5.0) (334.7716,44.4259) (365.2284,44.4259) (381.9210,5.0)
(400,5), displacements from the original's CVs (0,5) (-1.921,5) (-5.2284,4.4259) and mirrored. Not a fit: its
distance to the original runs from 4.46 to 5.12 mm. Not found: hull legs offset and intersected (2.1 mm off), CVs
moved along the normal at their Greville point (1.4) or at their closest point (2.3), interpolation at the Greville
points (1.9), least squares on the original's knots with end tangents kept (2.3, with parameter correction 0.9).
Rule (agent study, 2026-12-08): Alias moves the CVs until the result's point at each CV's Greville parameter lies
at distance d from the original (its foot point there); the 2nd and 2nd-last CVs stay on the offset's end tangent
lines. Alias' result meets this within 0.0016 / 0.0005 mm at those parameters, so it stops before converging (the
converged solution is 0.0055 mm from Alias' CVs). More measurements, same curve: Deviation Tolerance 0.01 gives the
same CVs as 0.1 (the stop does not follow the tolerance); distance 10 mm: CVs (moved back) (315.8805,10)
(329.7701,48.7756) (370.2299,48.7756) (384.1196,10). Surfcore v0.175.0 builds CV Offset with that iteration
(start: CVs moved along their Greville normals, the 2nd / 2nd-last onto the end tangent lines; all CVs moved
together by the error along the foot point's normal) stopped at 0.0025 mm: Alias' CVs within 0.0023 (5 mm) and
0.0027 mm (10 mm). The stop is fitted to these two results; Alias' exact update and stop are not known.
Surfcore v0.170.0 uses this rule; it splits the worst span at its middle in t (so a curve needing splits differs
from Alias' by a fraction of a mm; B still gets 6 spans).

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
