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
minimises the largest error. Max: built in v0.181.0, see below.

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

More measurements (2026-12-08 afternoon, read exactly over the API; raw data kept with the analysis scripts):
- B flipped (d = -5), tolerance 0.1: 6 spans, knots 0 0.487484 1.080176 1.413407 1.746638 2.334849 2.826812, breaks
  (solved) 0 0.420791 1 1.5 2 2.575164 3. Tolerance 0.05: the same. Explicit Max 6 and Max 8: the same. Explicit
  Max 4 and Max 5: 4 spans, knots 0 1.080367 1.413599 1.74683 2.827197, CVs (300,-5) (321.685072,-5.475275)
  (336.785514,22.345731) (350,34.870878) and mirrored. At 3 spans the middle span's error is the largest (0.82 mm
  against 0.68 for the outer pair), so each round splits the worst span, spans of equal error together.
- Tolerance 0.01: d = -5 gives 14 spans (knots 0 0.487484 0.616352 1.080138 1.220825 1.223565 1.411725 1.413152
  1.545021 1.740852 1.746136 1.766365 2.016697 2.334263 2.826226), d = +5 gives 20 spans (knots 0 0.027237
  0.078201 0.109228 0.135882 0.168395 0.446142 0.451035 0.919771 1.490683 1.580727 1.586304 2.25267 2.725578
  2.732893 2.979135 3.011959 3.045259 3.073792 3.108079 3.17244). Pairs of nearly equal knots (1.220825 /
  1.223565, 0.446142 / 0.451035) and the asymmetry show that the splits are not at span middles. Surfcore gives
  10 spans for both.
- CV Offset on C (cubic, knots 0 1 2, CVs (300,-200) (330,-200) (350,-160) (370,-200) (400,-200)): d = 5: CVs
  (300,-195) (327.880931,-195) (350,-155) (372.119069,-195) (400,-195); d = 10: (300,-190) (325.746693,-190)
  (350,-150) (374.253307,-190) (400,-190). The middle CV moves exactly by d. Surfcore's iteration (stop 0.0025)
  gives 327.929 / 325.762: 0.049 / 0.015 mm off; converged 327.939. Alias leaves 0.0143 mm (5) and 0.0063 mm (10)
  at the 2nd CV's Greville point, against 0.0016 on B, so its stop is not a fixed geometric error.
- CV Offset on A (the Bezier (300,-400) (350,-400) (400,-380) (430,-350)): d = 5: (348.761479,-395)
  (397.474326,-375.454606); d = 10: (347.522958,-390) (394.94866,-370.909204). Exactly linear in d. Surfcore's start
  (no iteration) is 0.0006 / 0.0013 mm off, one iteration 0.0002 / 0.0004.

CV Offset rule (found 2026-12-08 from the six results A, B, C at 5 / 10 mm): start as above (CVs along their
Greville normals, 2nd / 2nd-last projected onto the end tangent lines); Jacobi steps in which each interior CV moves
by e_i / sqrt(N_i(g_i)) along the foot point's normal (N_i its own basis function at its Greville parameter g_i;
the 2nd / 2nd-last only along the end tangent); at least one step, stopping when max |e_i| over the CVs other than
the 2nd / 2nd-last is below 1e-4 * d. A and C have no such CVs carrying an error, so they get exactly one step
(hence A's linearity in d and C's residual); B gets 21 (5 mm) and 18 (10 mm) steps. All six results within
5.5e-5 mm (A and C within 4e-7). The stop is the weak point: B at 10 mm stops at 0.0009991 against 0.001; "step
below ~4e-4 d" or "residual below ~6.5e-4 of the first" fit too. Ruled out: least squares / interpolation fits,
same-parameter errors, step factors 1 and 1 / N_i, Gauss-Seidel, Tiller-Hanson polygon offset, end-curvature
formulas for the 2nd CV.

Surfcore v0.181.0 builds CV Offset with this rule and Explicit's Spans "Max": Automatic with the given degree, stopping before a round that would
exceed the maximum; Automatic now splits per round the worst span(s) (the same results as before on the tests).
Alias' B Max 4 CVs within 0.0004 mm, Max 5 / 6 / 8 give Alias' span counts. Min (degree) is not built.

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

## Automatic: facts found on the split positions (2026-12-08)

From the tolerance-0.01 results (breaks solved exactly from Alias' CVs): samples per span are
min(6, 99 // spans) (the 20-span result needs 4); the tolerance is checked at those sample points only; a split
that would land within Min Span Length (0.1 mm) of an existing break is clamped to it; breaks never move once
made. Where Alias puts a new break is still not known (Surfcore: 10 spans where Alias makes 14 / 20).

## Surface Offset: the rule (Alias 2027.1, CVs read over the API, 2026-12-08)

Surface Offset Control (Surfaces > Offset Surfaces > Surface Offset, option box): Offset Mode Automatic (default) /
CV Offset / Explicit / Original, Offset Distance 5, Flip Offset; More Options: Deviation Tolerance 0.1, Min. Span
Length 0.1, Shrink to Trim on, Edge Accuracy off, Both Sides off, Create Wall off, Keep Continuity off (G1 / G2).
With a surface picked, the palette entry offsets it at once.

Three surfaces (CVs of inputs and results in the dev data):
- `cb_a`: bicubic, one span, gentle: `offset#4` 1 x 1 spans.
- `os_skin` (test 3 above, degree 3 x 1): 1 x 1, CV box as recorded in 2027.0.1.
- `os_two`: bicubic 2 x 2 spans (knots 0 1 2), CV(i,j) = (300 + 40i, 500 + 35j, z table): `offset#6` 3 x 3 spans,
  u knots 0 0.991848 1.609121 2, v knots 0 0.993902 1.427338 2.

Rule (cb_a within 5e-6 mm, the skin within 4e-4, os_two within 0.0017 with its split positions):
- Samples: 6 equal steps of the original's parameter per span (between the breaks); a degree-1 direction only at
  its span ends.
- Parameters on the result: per direction, the chord ratio (offset chord / original chord) of the steps along the
  middle isoparm of the other direction, accumulated and scaled to the original's range; the result's knots are
  those parameters at the breaks (os_two's old break at 1 -> 0.991848 / 0.993902 exactly).
- Fit: the four edges first (ends exact, least squares), then the inside with the edges fixed.
- Deviation: at the inner sample points (the boundary ones only with Edge Accuracy), measured as the result's
  distance to the original against the offset distance (Alias' 3 x 3 os_two offset is 0.080 mm off so, under 0.1;
  the 2 x 2 fit 0.133). The ruled skin has no inner samples across, so its 1 x 1 offset stays (0.6 mm off in the
  middle of the rulings, as Alias shows).
- Splits: os_two's second span in each direction, at 1.6136 (u) and 1.4209 (v) of the original's parameter: not
  the middle, not the largest deviation; open (as for curves).
Ruled out: one map per row (0.077), maps averaged over all rows (0.0075), maps from the edges (0.017), corners
fixed with a plain least squares on the 3 x 3 (0.26).

Surfcore v0.184.0 builds surface offsets this way (`surftools.surface_offset_fit`), with Alias' Edge Accuracy
option; its splits halve the worst sample's spans (os_two: 3 x 3 as Alias, breaks at 1.5). Smoke test "Surface
offset Alias".

## Surface Offset: Original, Explicit, CV Offset (Alias 2027.1, os_two and cb_a, 5 mm, 2026-12-08)

- **Original**: os_two gives 2 x 2 spans, knots 0 0.991852 2 / 0 0.993935 2: the Automatic rule without splitting
  (the old break mapped by the chord ratio). Surfcore's CVs within 0.0021 mm.
- **Explicit** (Explicit Control Options: Explicit / Min UV, U and V degree 3, Explicit / Max UV, U and V spans 1):
  1 x 1 bicubic; U spans 2: the break at the original's middle (1), mapped to 0.991852; U degree 5: degree 5 x 3,
  1 span. Best rule found: the breaks evenly spaced in the original's parameter, 2 x degree samples per result span,
  the same map and edges-first fit: CVs within 0.011 (1 x 1), 0.016 (2 x 1) and 0.015 mm (5 x 3); the edges alone
  within 0.0012. Not exact; tried: samples per original span, separate map / fit samples, 2 .. 14 samples per span.
- **CV Offset** (Deviation Tolerance active, Edge Accuracy grey): the original's degrees and knots (os_two 2 x 2,
  knots 0 1 2). Rule (os_two: all 25 CVs within 1e-5 mm, the data's rounding):
  1. start: every CV moved by d along the surface normal at its Greville point (corners are then exact);
  2. one step: p = the start surface's point at the CV's Greville parameters, q = the closest point to p on the
     exact offset surface (for a CV on the boundary: on the exact offset of that edge); the CV moves by
     (q - p) / sqrt(N_i(g_i) N_j(g_j)).
  Interior CVs so move along their own Greville normals (to 0.00°), boundary CVs across the edge. More steps move
  away from Alias. On cb_a (one span) the rule is exact except the u=0 edge's two inner CVs (0.023 / 0.028 mm): there
  Alias' step is exactly 2/3 of the rule's (factor 1 instead of 1/sqrt(N) = 1.5), although 1.5 would leave the smaller
  error; that edge is straight and planar in the original. Why is not known.
  Ruled out: Jacobi steps along the foot normal (0.8 mm), hull-leg normals, edge-curve fits, steps toward the exact
  point at the Greville parameter.

Surfcore v0.185.0: Surface Offset's Offset Mode (Automatic / CV Offset / Explicit / Original) with Explicit's U / V
degree and spans (`surftools.surface_offset_fit`, `surface_cv_offset`). Smoke test "Surface offset modes".
Not built: Explicit's Min UV / Max UV, Keep Continuity, Create Wall, Shrink to Trim off, Min. Span Length.

## Connected curves: Restore Connection, Blend, Attach (Alias 2027.1, 2026-12-09)

Two cubic lines picked one after the other in the tool, A (0,0)-(100,0) and B (100,0)-(100,80) (mm), defaults
(Automatic, 5 mm, Restore Connection on, Blend on G1, Attach off); results read over the API, data in
offset_chain_2027.json. The option window had been left at CV Offset by an earlier session; set back to Automatic.
- Inside the corner (+5): both offsets trimmed where they cross, (0,5)..(95,5) and (95,5)..(95,80), 1 span each, CVs
  uniform. With a curved A, Alias cuts the original where the offsets cross and offsets that piece again
  (Surfcore so: within 0.0003 mm of Alias' CVs; splitting the fitted offset instead is 0.1 mm off).
- Outside (Flip, -5): both offsets kept whole and a third curve, a cubic Bezier from A's offset end to B's offset start,
  G1 to both: (100,-5) (103.047379,-5) (105,-3.047379) (105,0). Over B turned to 10 .. 170 degrees (history) the
  tangent lengths are c (2 - cos a) / 3 at each end (c the chord, a the angle between the chord and that end's
  tangent): exact to 1e-6 at all 13 angles. With a curved A the two ends differ; the rule holds with the fitted
  offset's own end tangent (which is not exactly the original's).
- Blend off: both offsets extended along their lines to meet at (105,-5) (1 span each, CVs uniform).
- Attach: one curve, the three pieces joined with triple knots (0 0.555556 1.555556 2: the offsets get their
  original's share of the chain's length, the blend 1.0).
The options were set back to the defaults (Automatic, 5, Attach off, Blend on) and the test objects deleted.

- Blend G2 (the radio under Blend; Keep Continuity has its own G1 / G2): a degree-5 blend, 1 span; over the same 13
  angles the tangent lengths are c (2 - cos a) / 5 and the third CV sits at twice that along the tangent (lines);
  from the curved A the third CV is off the tangent line by 5/4 k a^2 (k the fitted offset's end curvature vector,
  as Blend Curve), Alias' CVs within 0.0006 mm (P1, P4, P5 exact). Set back to G1 afterwards. The window also has
  an Offset Plane section (X / Y / Z ...), not looked at.

Surfcore v0.228.0 builds Restore Connection, Blend (G1) and Attach (smoke test "Offset chain Alias" with these
results). v0.229.0: Blend G2 (smoke test). v0.230.0: history for connected curves. Not built: Cut Curve Loops, Attach's knot values (Surfcore joins with the pieces' own knots),
extension of curved offsets with Blend off
(Surfcore carries the end span's polynomial on; Alias was only seen on lines).

## Curves on surface: Offset Measure (Alias 2027.1, 2026-12-09)

A curve on surface made with Geometry Mapping on a bicubic surface `cso_srf` (CV x 0 / 33.3 / 66.7 / 100, y 20 .. 80,
z 0 / 25 / 25 / 0 mm), picked in Curve & COS Offset (defaults): the result is a curve on surface on the same surface,
degree 3, 1 span (Automatic), named in no Offset_Group. For a curve on surface the option Offset Measure becomes active:
Arc Length (default) / Chordal Length. The window also shows CoS Start / End (Default), not looked at.
- Diagonal uv line (0.2,0.2) .. (0.8,0.7): offset CVs (0.1811832,0.2758225) (0.3801188,0.4436814) (0.5800255,0.6103883)
  (0.7809823,0.7758225); ends 5 mm away. With z 0 / 90 / 90 / 0 (history): (0.1933814,0.2805999) (0.3897855,0.4515471)
  (0.5895876,0.6183881) (0.793274,0.7805998).
- Along V at u = 0.5 on the z 90 surface (the offset runs across the strongly curved direction): Arc Length gives the
  line u = 0.4505809 (5.000 mm along the surface, chord 4.9857); Chordal Length u = 0.45044169 (chord 5.0000, along
  the surface 5.0144). So Arc Length measures along the surface.
The option was set back to Arc Length, the objects deleted; Geometry Mapping had become the palette flyout's default
and was set back to Project.

Surfcore up to v0.229.0 measured the chord (Chordal Length). v0.230.0: Offset Measure with Arc Length as default (a
straight walk on the surface across the curve; the smoke test reproduces both of Alias' lines within 1e-5 in u).

## Surface Offset: Create Wall (Alias 2027.1, 2026-12-09)

Bicubic patch `sow_srf` (CV x 0 / 33.3 / 66.7 / 100, z 0 / 25 / 25 / 0, y 0 / 20 / 40 / 60 mm), picked before Surface
Offset (the tool runs at once). The Surface Offset Control had been left at CV Offset by an earlier session; set to
Automatic (Alias' default; the window's defaults: Automatic, 5, tolerance 0.1, Min. Span Length 0.1, Shrink to Trim on,
Edge Accuracy off, Both Sides off, Create Wall off, Keep Continuity off / G1). Create Wall on: five surfaces, offset#8
(1 x 1, CVs x -3 / 32.33752 / 67.66248 / 103, z 4 / 30.36068 / 30.36068 / 4) and wall, wall#2, wall#3, wall#4 for the
edges V = 1, U = 0, V = 0, U = 1. Each wall is degree 3 x 1, U along the edge (its knots 0 .. 1, same direction), V
from the original's edge (first row of CVs) to the offset's edge, rows = the two edges' CVs; V range 0.52262 for the
curved edges and 0.5 for the straight ones: the mean distance of the CV pairs in cm (5, 5.4524, 5.4524, 5 mm -> 5.2262).
Create Wall set back to off, the objects deleted (also the empty Offset_Group#7 the deletion left).

Surfcore v0.231.0: Create Wall (untrimmed surfaces; walls for both offsets with Both Sides, not compared; trimmed
surfaces get no walls).

## Curve & COS Offset past the curve's radius: cusps and Cut Curve Loops (Alias 2027.1, 2026-12-09)

Data: alias_check/offset_loops_2027.json. Curve A: one Bezier span, CVs (0,10) (10,-10) (15,-10) (25,10) mm (smallest
radius 4.22 mm at the middle); curve B: (0,10) (8,-10) (16,-8) (25,12) (radius 5.04 mm). Offset to the inside (Alias'
default side here), Automatic, tolerance 0.1.

- Cut Curve Loops off (the Curve & COS Offset default; DefaultPrefs mo_curve_offset_loop_cutting 0): the offset is
  split at its two cusps (1 - d k = 0) into three curves, each fitted with the usual rule (6 samples per span, chord
  speed ratio, ends on the exact offset); the middle curve is the turned-back piece. The knots chain: each piece starts
  where the previous one ends (A at 5 mm: 0 .. 0.31605, .. 0.3307, .. 0.64675). Surfcore's rule per piece gives the
  knots to 1e-5 and the CVs within 0.0005 mm.
- Cut Curve Loops on: the first and last piece are cut where the exact offsets cross (A at 6.5 / 7 / 8 mm: (12.5,
  2.0131) / (12.5, 2.7508) / (12.5, 4.3435); B at 7.15: (11.6019, 3.543)) and the loop is left out: two curves, knots
  chained across the gap (A 8 mm: 0 .. 0.19628 .. 0.39256).
- Small loops are not cut: A cut from 6.4 mm (6.35 not), B from 7.12 (7.08 not); neither the deviation tolerance
  (0.05 gave the same) nor the crossing angle (exact 89.5 / 90.2 deg on A, 88.4 / 89.0 on B; on the fitted pieces
  88.5 / 89.2 and 87.5 / 88.0), the loop's length, area or the original's turning separate the two curves. The
  original's parameter gap between crossing and cusp does: min 0.0969 / 0.0985 (A), 0.0965 / 0.0978 (B); Surfcore cuts
  from 0.0974 (fitted, the rule is not known).
- Options restored: tolerance 0.1, distance 5, Cut Curve Loops off; objects deleted (also the empty Offset_Group#7).

Surfcore v0.232.0: Automatic offsets of clamped curves are split at the cusps; Cut Curve Loops option. Not compared:
CV / Explicit / Original modes past the radius (not split), offsets of connected curves and curves on surface with
cusps, closed curves.

## Surface Offset: Keep Continuity (Alias 2027.1, 2026-12-09)

Data: alias_check/offset_keep_continuity_2027.json. Two bicubic one-span patches kc_a (x 0 .. 50) and kc_b (x 50 ..
100), tangent along x = 50 (the CVs at x 33.3 / 50 / 66.7 on one line in each row), rows y 0 / 20 / 40 / 60 scaled in z
by 1.0 / 1.2 / 1.5 / 1.3. Both picked, Surface Offset 5 mm, Automatic: one-span offsets; their shared edges differ by up to
0.1 mm (each fitted on its own) and they meet with a kink of about 0.75 degrees.

Keep Continuity on (G1): only the rows next to the shared edge move (offset#9's third row, offset#8's second row,
about 0.11 mm); the edge rows stay (the 0.1 mm gap remains); the kink drops to 0.01 .. 0.03 degrees. At the corner
rows (where the edges meet) each CV moves along the normal and both sides turn by the same angle (the moves are in the
ratio of the two rows' lengths): Surfcore's rule gives these to 1e-5 mm. Between the corners Alias' moves are 2 .. 3
degrees off every normal tried (original, either offset, their mean); Surfcore sets the slopes at the Greville points
(least squares on the evaluated rows) and is within 0.0056 mm there. G2: the same CVs as G1 on this test (one span
each way). Options restored (G1, Keep Continuity off).

Surfcore v0.233.0: Keep Continuity for picked surfaces that share an edge with the same CVs and knots and are tangent
there (within 2 degrees, an assumption); G2 builds G1. Not compared: multi-span edges, trimmed surfaces, edges whose
offsets get different spans (Surfcore then leaves them and reports it).

## Curve & COS Offset, Explicit: Degree Min (Alias 2027.1, 2026-12-09)

Explicit Control Options: Degree Explicit / Min (DefaultPrefs: degree_definition 1 = Explicit, fix_degree 3,
min_degree 2), Spans Explicit / Max (span_definition 1 = Explicit, fix_spans 1, max_spans 1; the Max field had been left
at 8 by an earlier session and was set back to 1). Tests with Spans Explicit 1, 5 mm:
- a cubic 3-span curve (0,0) (20,30) (40,-20) (60,25) (80,-10) (100,0): Min 2 and Min 1 give degree 3 (CVs (-4.1603,
  2.7735) (57.7214, 18.744) (42.9814, 6.1804) (97.7639, 4.4721), knots 0 .. 3.00158), Min 5 gives degree 5;
- a degree-2 parabola (0,-40) (50,-10) (100,-40): Min 1 gives degree 2, Min 3 gives degree 3 ((-2.5725, -35.7125)
  (32.4779, -14.7501) (67.5221, -14.7501) (102.5725, -35.7125), knots 0 .. 1.05141).
Rule: the original's degree, raised to Min when lower. With Spans Max 8 the parabola stayed degree 2, one span (within
the tolerance already), so whether Min also raises the degree before adding spans was not seen.

Surfcore v0.234.0: Degree Explicit / Min in Explicit mode.

Degree 5 (Min 5 on the cubic): Alias' CVs and knot range (0 .. 3.03758) come from 10 samples per span: the offset fit
samples 2 x degree points per span (degree 3: 6). Surfcore used degree + 3 (8 for degree 5, 5.8 mm off); since v0.234.0
2 x degree (degree 5 within 0.006 mm). Degrees 1, 2 keep 6 (not compared), degree 4 now 8 (not compared).

## Surface Offset, Explicit: Min UV (Alias 2027.1, 2026-12-09)

Explicit Control Options: Explicit (U degree, V degree; DefaultPrefs fix_degree_u / _v 3; the U degree had been left at
5 by an earlier session and was set back to 3) / Min UV (one Degree field, min_degree 2); spans Explicit (U spans, V
spans 1) / Max UV (one Spans field, 1). Test: bicubic patch x 0 / 33.3 / 66.7 / 100, z 0 / 25 / 25 / 0 plus 8 on the two
middle rows, y 0 / 20 / 40 / 60; 5 mm, spans 1 x 1. Min UV 2 gives 3 x 3, Min UV 5 gives 5 x 5 (the original's
degrees, raised to Min). Explicit U 5 V 3 recorded too. Surfcore's fit (2 x degree samples per span) gives the 5 x 5
and 5 x 3 CVs within 0.00005 mm (smoke test). Max UV not tried.

Surfcore v0.235.0: Min UV in Surface Offset's Explicit mode.

## Curve & COS Offset: Keep Continuity (Alias 2027.1, 2026-12-09)

Two cubic one-span curves meeting tangent at (50, 15): kcc_a (0,0) (20,25) (40,20) (50,15) and kcc_b (50,15) (70,5)
(85,20) (100,0); both picked (the second added while the tool waited), 5 mm, Restore Connection on (default). Off:
offset#8 (-3.90434, 3.12348) (18.60691, 30.91669) (40.95419, 24.95611) (52.23607, 19.47214), offset#9 two spans
(52.23607, 19.47214) (59.92007, 15.66638) (78.43086, 16.68464) (94.00926, 16.10727) (104, 3), knots chained (0 ..
0.37478, 0.37478 .. 1.07262); the slopes at the joint differ (-0.486 / -0.495). Keep Continuity on (G1): only the CV
before the joint on offset#8 and the one after it on offset#9 move, both by the same vector (0.01661, 0.0339) = 0.03775
mm along the joint's normal; the three CVs are then on one line (slope -0.48981 both). Rule: s = -(a x b) / ((a + b) x
n) with a, b the two end legs and n the normal: 0.03776. G2 gave the same CVs (the originals are only G1). Options
restored (G1, off).

Surfcore v0.236.0: Keep Continuity for connected picked curves (tangent within 1 degree); G2 builds G1; offsets of
curves on surface not included. Applied to Alias' own offsets the rule gives Alias' CVs (smoke test). On this test
Surfcore's own offset of kcc_b splits its two spans elsewhere than Alias (0.46 of the range against Alias' 0.37, the
known Automatic split rule), so its first leg and the move differ from Alias'; Alias' knots chain along the curves
(0 .. 0.37478 .. 1.07262: a third of Surfcore's 1.1243 on the one-span curve, two thirds on the two-span one; not
understood, Surfcore's start at the original's parameters).

## Automatic: where Alias splits a span (data, 2026-12-09; rule still not found)

Two one-span cubics whose 5 mm offset needs two spans (tolerance 0.1). With Surfcore's fit (6 samples per span,
chord-ratio parameters, ends exact) the split in the original's parameter that reproduces Alias' CVs is sharp:
- kcc_b (50,15) (70,5) (85,20) (100,0) (offset to n x t): Alias' CVs (52.23607, 19.47214) (59.92007, 15.66638)
  (78.43086, 16.68464) (94.00926, 16.10727) (104, 3); split t = 0.4259 reproduces them within 0.0002 mm (0.42: 0.12
  mm, 0.5: 1.6 mm off). Inflection at 0.4179, arc-length middle 0.494.
- spl_a (0,0) (5,45) (70,40) (100,0): Alias' CVs (-4.96942, 0.55216) (-2.20927, 24.12645) (33.4679, 48.79603)
  (86.90125, 25.86814) (104, 3), knots 0 / 0.528095 / 1.097537; split t = 0.4658 within 0.002 mm. Its one-span
  offset deviates 0.110 mm (just over the tolerance).
Not the middle, the inflection, the arc-length or offset-arc-length middle, the middle of the chord-ratio parameter
(0.558 / 0.485), the one-span result's middle projected back (0.559 / 0.486), the place of the largest deviation
(0.14 / 0.16), nor the minimum of the largest deviation, of their sum or of the least-squares residual (0.40 .. 0.42
on the first). Surfcore still halves.

## Surface Offset, Explicit: Max UV (Alias 2027.1, 2026-12-09)

Test mx_a: bicubic 1 x 1, CVs x 0 / 33.3333 / 66.6667 / 100, y 0 / 20 / 40 / 60, z = zx + zy with zx 0 / 70 / 70 / 0 and
zy 0 / 30 / 30 / 0; 5 mm, tolerance 0.1 (data: offset_maxuv_2027.json). Automatic: 3 x 3, u knots 0 0.4999476
0.6493392 1, v knots 0 0.4999521 0.759042 1. Explicit, degrees 3 / 3, spans Max UV: Max 1 gives 1 x 1, Max 2 gives
2 x 2 (knots 0 0.5 1), Max 3 and Max 8 give the Automatic result. So Max UV is the Automatic refinement capped at
Max spans per direction (as the curve offset's Spans Max). Options restored (spans Explicit, Max 1, Automatic).

Surfcore v0.237.0: Max UV (Max 2 within 0.001 mm of Alias' 25 CVs; smoke test). Its Automatic on this patch splits
the other half than Alias (the patch is symmetric, so both halves have the same worst deviation; Alias also does not
split at the middle of the span: 0.649 / 0.759, Surfcore halves): 3 x 3 as Alias but other knots, not compared further.

## Automatic: span splits at four tolerances (data offset_split_2027.json, 2026-12-09; rule still not found)

Eight one-span cubics offset 5 mm at Deviation Tolerance 0.3 / 0.1 / 0.03 / 0.01 (all eight picked, the tool run
once, the tolerance changed in its window; restored to 0.1). Offline study (helper agent, 2026-12-09):
- With the breaks solved from Alias' data, the fit model reproduces all 32 results (CVs within 5e-4 mm, most 1e-5;
  knots within 5e-6): samples per span min(6, 99 // spans) uniform in the original's t, the result's parameter
  chained by the chord ratio, ends exact, the rest least squares.
- The tolerance is checked on the geometric deviation at the samples (the distance to the original minus d); the
  parametric residual contradicts 5 of the 32.
- Alias splits one span at a time, the first failing one from the start (curve 7 at 0.1: the left span, 0.119,
  although the right one is worse, 0.129).
- The first split does not depend on the tolerance and is not the middle: t 0.3746 / 0.4658 / 0.4964 / 0.4009 /
  0.5 (the symmetric curve) / 0.4023 / 0.4675, all at or below 0.5. Ruled out (0.03 .. 0.13 off in t): arc length,
  offset arc length, turning, curvature-weighted medians and centroids, error maxima / zero crossings / medians /
  centroids, optimal knots (least squares or minimax), balanced pieces, projections, flatness points, speed or
  curvature extrema. Curve 4 shows the split ignores the error (0.5 would give 0.0044 mm, Alias' 0.4009 gives
  0.0157).
- Curves 3, 6, 7 cannot come from inserting Alias' final breaks one at a time into this model (curve 7's break 0.2575
  at 0.03 lies in a span that never exceeds 0.0287): Alias' intermediate check differs, or splits depend on the
  tolerance, or knots are removed later.
- Close break pairs keep a constant gap in t per curve (curve 6: 0.000945 twice, curve 7: 0.000887).
Surfcore's halving gets 19 of the 32 span counts (the agent's first-failing bisection 20): unchanged.

## Offset Plane on a non-planar curve (Alias 2027.1, 2026-12-12; UI in a Top window, results over the MCP)

Curve `ofn`: cubic, real knots 0 1 2 3, CVs (60,-30,0) (80,-10,15) (105,-60,-10) (130,0,20) (150,-40,5)
(160,-20,-15) mm; Curve & COS Offset defaults (Automatic, 5 mm, tolerance 0.1 mm, Min. Span Length 0.1) and the
Offset Plane section of the control window: X / Y / Z / View / Picked / Auto (Auto selected by default) with the
buttons Refresh Vector and Retain Vector. The result "offset" in "Offset_Group" is updated live when the plane
changes (Auto Update on).
- Z: 15 spans, knots 0 .. 3.0483641; start CV (56.464466,-26.464466,0), end (155.527864,-17.763932,-15): the ends
  moved exactly 5 mm within the horizontal plane (z kept).
- Y: 11 spans, knots 0 .. 2.8335065; start (63,-30,-4), end (155.527864,-20,-17.236068): 5 mm within the XZ plane.
- X: the curve folds back as seen along X: five pieces split at the cusps (offset .. offset#5).
- Auto: 14 spans, start (63.378977,-30.65951,-3.625957), end (156.189714,-21.129127,-18.03427): one fixed plane
  normal n = (-0.08381, 0.96373, -0.25339) (from the two end offset directions: n ~ d0 x d1) gives both ends to
  1e-4 mm as 5 mm along unit(n x t), so Auto is a fixed plane as X / Y / Z, not a varying one (corrected the same
  day; the first reading compared t x d, which varies because n is not square to t). Where n comes from is not
  found: not the CVs' best plane (48 deg off, Surfcore's choice), nor the curve points' (31 deg), nor any plane of
  three CVs or edit points (nearest: the edit points' least-variance axis, 6.5 deg).
(All CVs: dev data in the smoke test "Offset plane 3D Alias".)

Surfcore before v0.292.0 offset along n x t without making it a unit vector, so the offset was shorter than 5 mm
where the curve rises out of the plane (start 4.4 mm away, curve up to 2 mm from Alias'), and the tolerance was
measured as the 3D distance to the original (wrong for a plane offset: up to 28 spans). v0.292.0: the unit
in-plane direction, and the deviation measured from the exact offset when the curve leaves the plane: Z and Y start
and end exactly as Alias, the curves within 0.11 / 0.06 mm of Alias' (16 / 12 spans against Alias' 15 / 11: the
split positions, see above). Auto on a twisted curve still differs (Surfcore: the CVs' best plane; Alias: another
fixed plane, see above).

Test objects deleted; Offset Plane set back to Auto; Pick > Object active.

**Auto found (2026-12-16, offline).** The normal is that of the best plane (least squares, through the centroid) of the
curve's own points at the Greville abscissae: 0.0002 degrees from the measured one, the rounding of its five decimals. (Next
best of some 2000 candidates: 0.27 degrees, three arbitrary points; uniform samples 0.5 to 6 degrees, CVs 48.) Built: both
ends within 1e-4 mm of Alias' and 14 spans as Alias. One curve only.

## Min. Span Length (Alias 2027.1, 2026-12-12; UI, results over the MCP)

Planar curve `opl`: cubic, real knots 0 1 2 3, CVs (60,-30) (80,-10) (105,-60) (130,0) (150,-40) (160,-20) mm, z = 0;
Automatic, 5 mm, tolerance 0.1 mm, offset to the left of the curve's direction (the default side). Knots (no end
piles) as Min. Span Length changes (live update):
- 0.1 (default): 15 spans, 0 .2248678 .7895323 1.0771458 1.0950595 1.1728153 1.2866692 2.0088524 2.0478134
  2.3073978 2.3601004 2.3997574 2.4316534 2.4530351 2.841267 2.9067985
- 5: 12 spans, 0 .714616 .9744176 1.0763731 1.134222 1.230882 1.7027717 2.0483143 2.4125043 2.6115606 2.7361628
  2.795774 2.9040744
- 10: 9 spans, 0 .7223824 .9339695 1.0763815 1.230937 1.5026984 2.048208 2.5844041 2.7358884 2.904031

Surfcore v0.292.0 on the same curve: 11 / 11 / 7 spans (0.1 / 5 / 10 mm); at 10 mm its deviation stays 0.33 mm
(the split it needs is refused), and at the default it needs fewer spans than Alias (Alias' split positions differ:
see "Automatic: facts found on the split positions"). Not fixed; Min. Span Length stays "not compared exactly".
Test objects deleted; Min. Span Length set back to 0.1; Pick > Object active.

## Variable Surface Offset (Alias 2027.1, 2026-12-13)

Surfaces palette > Offset Surfaces > Variable Surface Offset (prompt "Select untrimmed surface(s) to offset.");
option window Variable Surface Offset Control: Offset Distances Corner 1 .. Corner 4 (5.0 each), Control Options
Auto Update, Create History, Create Metadata (all on). The corners are drawn with numbered manipulators: 1 = U0 V0,
2 = U1 V0, 3 = U1 V1, 4 = U0 V1. Test plate: bicubic Bezier, CVs (1400 + 40 i, -460 + 80/3 j, 2 (i in 1, 2) +
1 (j in 1, 2)) mm. Result `varoff`: degree 3 x 3, 1 x 1 span (the plate's).

All corners 5: CVs (rows i = 0..3)
    (1399.75049, -460.18713, 4.99026) (1399.75025, -433.39577, 5.99493) (1399.75025, -406.60423, 5.99493) (1399.75049, -379.81287, 4.99026)
    (1439.91669, -460.18745, 6.99856) (1439.91661, -433.39587, 8.00325) (1439.91661, -406.60413, 8.00325) (1439.91669, -379.81255, 6.99856)
    (1480.08331, -460.18745, 6.99856) (1480.08339, -433.39587, 8.00325) (1480.08339, -406.60413, 8.00325) (1480.08331, -379.81255, 6.99856)
    (1520.24951, -460.18713, 4.99026) (1520.24975, -433.39577, 5.99493) (1520.24975, -406.60423, 5.99493) (1520.24951, -379.81287, 4.99026)
Corners 5 / 10 / 15 / 2:
    (1399.75049, -460.18713, 4.99026) (1399.80011, -433.38329, 4.99687) (1399.85015, -406.62919, 3.9979) (1399.90019, -379.92515, 1.99611)
    (1439.88888, -460.24991, 8.66708) (1439.8906, -433.41538, 9.56388) (1439.89238, -406.58595, 9.45714) (1439.89421, -379.76225, 8.34721)
    (1480.13889, -460.3126, 10.3332) (1480.15203, -433.44735, 12.12157) (1480.16507, -406.54286, 12.90425) (1480.17798, -379.59927, 12.67889)
    (1520.49903, -460.37427, 9.98053) (1520.58279, -433.47905, 12.65743) (1520.66619, -406.50014, 14.32234) (1520.74854, -379.4386, 14.97079)

Found: each corner is the plate's corner + its distance along the normal; the distance between them is linear
(smoothstep or quintic blends are millimetres off). Surfcore (Surface Offset's fit with a bilinear distance in
u, v): all 5 within 0.00015 mm; 5 / 10 / 15 / 2 corners exact, inside within 0.094 mm (edge CVs 0.056 with plain
u, 0.006 / 0.061 with chord parameters; offsetting each CV by the distance at its Greville point gives 0.021 at
most, but Alias' uniform result is the fit, not that). Rule for the inside not found.

### 2026-12-14: Variable Surface Offset follows the CV Offset rule (Alias 2027.1)

- Flat bicubic plate (CVs (1700 + 40 i, -460 + 80/3 j, 0)), corners 5 / 10 / 15 / 2: every CV at exactly the
  bilinear distance of its Greville point along z (rows i: 5 4 3 2 / 6.66667 6.55556 6.44444 6.33333 / 8.33333
  9.11111 9.88889 10.66667 / 10 11.66667 13.33333 15).
- 2 x 1-span bicubic `vf_two` (u knots 0 0 0 0 1 2 2 2 2; CVs (2000 + 30 i, -460 + 80/3 j, z), z rows 0 1 1 0 /
  2 4 3 1 / 3 5 6 2 / 1 3 4 2 / 0 1 2 0), same corners: the result keeps the knots 0 1 2 (no chord map); CVs (mm):
      (1999.66764, -460.18695, 4.98544) (1999.5832, -433.3831, 4.98151) (1999.84788, -406.62917, 3.99959) (1999.93342, -379.92509, 1.99749)
      (2029.70898, -460.42011, 7.82042) (2029.66335, -433.40279, 9.29492) (2029.71898, -406.51214, 7.72326) (2029.86675, -379.812, 5.1573)
      (2060.12462, -460.56013, 10.47697) (2060.06274, -433.56138, 12.81876) (2059.93376, -406.39141, 14.25789) (2059.85881, -378.70273, 10.47173)
      (2090.38634, -460.70239, 10.13166) (2090.5744, -433.70028, 13.38363) (2090.62732, -406.50199, 15.59902) (2090.50817, -378.97154, 14.7861)
      (2120.33291, -460.37453, 9.98744) (2120.73478, -433.62461, 12.6511) (2120.90223, -406.49987, 15.34318) (2120.995, -378.88062, 14.92504)
  Its inner CVs lie exactly on the surface normal at their Greville point (residual 0.000 mm), at about the
  bilinear distance there (8.263 for 8.167 at most); the edge CVs leave that normal by up to 0.34 mm.
- Tried (max CV error, curved plate / vf_two): the Automatic fit with the bilinear distance (Surfcore before,
  0.094 / 0.456); each CV the uniform fit's CV at its own distance, or a blend of the four corner offsets
  (0.0157 / 0.449); CVs moved along their Greville normals until the result's point at the Greville parameter is
  at the distance (0.0157 on the plate); interpolation or least squares of the bilinear offset at any point set
  (0.146 on the plate); maps of the chord ratio from uniform offsets (0.145).
- Best: Alias' CV Offset rule (Greville normals, then one step towards the exact offset, boundary CVs on their
  edge's offset) with the bilinear distance in the exact offset: 0.010 / 0.163 mm (vf_two's edge CVs up to 0.05,
  an inner CV next to the V1 edge 0.163). Surfcore v0.325.0 builds Variable Surface Offset this way. The edge rule
  for variable distances is open.

### 2026-12-15: the CV Offset steps run to convergence

Alias' results are converged: at every CV's Greville parameter the result's point lies on the exact variable offset
(its distance from the original equals the bilinear distance at its foot point, to 1e-4 mm on all 20 CVs of
`vf_two`). So the CV Offset step is repeated, as in Alias' curve CV Offset (stop: the largest step below 1e-4 of the
distance), and an inner CV moves only along its Greville normal (the record above: Alias' inner CVs lie on it). Edge
CVs take the whole step towards the edge's exact offset (moving them only along the normal gave 0.34 mm).
A constant distance (Surface Offset's CV Offset) is not converged in Alias: the smoke test's 2 x 2-span surface
matches one full step within 1e-5 mm, while converging gives 1.27 mm (and one step along the normals 0.0003).

| case | one step (v0.325.0) | converged (v0.395.0) |
|---|---|---|
| curved plate, all corners 5 (the rule tried on Alias' uniform result; Surfcore keeps its Automatic fit there) | 0.0022 | 0.00001 |
| curved plate, 5 / 10 / 15 / 2 | 0.0100 | 0.0023 |
| `vf_two` (2 x 1 spans), 5 / 10 / 15 / 2 | 0.163 | 0.0092 (inner CVs 0.0008) |

Three steps reach the stop on the plate. The remaining 0.009 mm is on one edge CV of `vf_two` (the V1 edge's middle).

## Explicit Max UV below the original's spans (Alias 2027.1, 2026-12-14)

Bicubic surface 4 x 2 spans (knots u 0 1 2 3 4, v 0 1 2; CVs x = 80 i / 6, y = -310 - 20 j, z = 5 (i - 3)^2 / 9 +
3 (j - 2)^2 / 4 mm, plus 1.5 mm at CV (2, 1)), Surface Offset 5 mm, Explicit, degrees 3 / 3, Max UV, Deviation
Tolerance 0.01 mm. The window: Explicit / Min UV (U degree, V degree), Explicit / Max UV (Explicit: U spans and V
spans; Max UV: one Spans field).
- Spans 1: 1 x 1. Spans 3: 3 x 2, u knots 0 0 0 0.99652 3.00349 4 4 4, v knots 0 0 0 0.99848 2 2 2 (the breaks moved
  by the fit). Spans 6: 4 x 2.
Options restored (Automatic); the test objects deleted (Variable Surface Offset, started by the palette entry with
the surface still picked, made one more offset, deleted too).
Rule (v0.339.0, from both Max UV records): Max UV is the Automatic result capped in each direction; a direction is
not refined past Automatic's span count (here Automatic 4 x 2: Spans 3 -> 3 x 2, Spans 6 -> 4 x 2; mx_a: Automatic
3 x 3, Max 2 -> 2 x 2, Max 3 / 8 -> 3 x 3). Surfcore v0.339.0 builds this (each cap the smaller of Spans and its own
Automatic count); the split positions stay Surfcore's.
Confirmed the same night (about 05:10): Automatic on that surface gives 4 x 2, u knots 0 0.9965 1.99447 3.00351 4, v knots
0 0.99848 2; Max UV Spans 3's breaks (0.99652, 3.00349) are Automatic's with the middle one dropped.

## Where a span is split: more facts, rule still open (Alias 2027.1, 2026-12-16)

A family of 24 one-span cubics offset at tolerances 0.1 and 0.02 mm (`offset_split_family_2027.json`).
- Turning the curve does not move the split; reversing it mirrors it exactly (0.374579 / 0.625421, 0.400939 / 0.599061).
- Spans whose one-span fit is off by less than about 0.0055 mm split at exactly 0.5; from about 0.03 mm elsewhere.
- It depends on the neighbours' current fit: the left half of a symmetric curve splits at 0.253466 when split first, at
  0.252075 after the right half. Close pairs of breaks are the 0.1 mm Min. Span Length.
- Ruled out: equal errors of the two halves, zeros / extremes / medians / centroids of the error. The knot with the
  smallest remaining error is within 0.015 for some curves, not for others.

## Automatic: the span rule (found 2026-12-16, offline from all records above)

The sections "facts found on the split positions", "where Alias splits a span", "span splits at four tolerances" and
"more facts, rule still open" are answered here. All numbers come from results recorded in Alias 2027.1; nothing new was
measured (except curve 6's third break, below).

**Fit.** Equal parameter steps of the original per span: 6 for up to 14 spans, 4 from 15 spans on (not 99 // spans: with
5 steps at 17 .. 19 spans B's 20-span result cannot be followed); the result's parameter chained by the chord ratio, as
before. The least squares solves *all* CVs with the two end samples weighted 10 (100 in the squares), then the first and
the last CV are put on the exact ends. Surfcore had fixed the ends before solving; that was the remaining error:
- curve, one span: 4e-7 mm (was 1e-4); Original on B and Explicit 3 / 2 spans now within the reading (4 decimals; was
  0.002 and 0.010 mm); Explicit Max 4 within 2e-5 mm (was 4e-4).
- surface: the same operator in u and in v (no separate edges-first step): the ruled skin 5e-6 mm (was 4e-4), Original
  5e-6 (was 0.0021), Explicit 1 x 1 / 2 x 1 / degree 5 x 3 5e-6 (was 0.011 .. 0.016), Max UV 2 5e-7 (was 9e-4).

**Breaks.** One break is added at a time until the deviation is within the tolerance:
1. The worst sample of the whole curve is taken (not the first failing span).
2. From it Alias goes to the true local maximum of the deviation, where the line between the two curves is square to both
   (Newton in both parameters); t = the place on the original. The tolerance is compared with the deviation at this peak
   (curve 3 at 0.03 mm: 0.0299 at the sample, and Alias still adds a break).
3. The new break s puts a Greville point (the mean of 3 consecutive knots, in the original's parameter, end knots three
   times) exactly on t: with k1, k2 the knots shared by the two Greville points around t, s = 3 t - k1 - k2. In a single
   span: 3t, 3t - 1 or 3t - 2. s may lie in another span than the peak; that is why earlier searches inside the failing
   span found nothing. First splits: within 1e-7 of Alias'.
4. When t is already within 2 % of its Greville interval from a Greville point, the break is t itself (largest share
   seen so: 0.0157, smallest seen with rule 3: 0.0219).
5. Min. Span Length: a break closer than it to another is moved to that distance, measured as a parameter step of
   Min. Span Length / (the original span's length by 3-point Gauss quadrature); this gives the constant gaps 0.000945 and
   0.000887 (curves 6, 7) and all gaps at 5 and 10 mm.

Surface Offset: the same in both directions: the peak of the deviation over the surface next to the worst inner sample,
one new u break and one new v break from its two parameters by rule 3 (mx_a: 0.637774 / 0.745535 against Alias' 0.637798 /
0.745563; os_two: 1.613696 / 1.420935 against 1.613607 / 1.420920).

A curve leaving the offset plane (`ofn`): the deviation is the distance to the exact offset curve, not to the original; the
first break then is 0.166327 (Y) as Alias'.

Fitted details (numbers chosen from the records, not understood):
- Newton is not followed when its first step is longer than about 0.4 of a sample step (followed up to 0.388 and twice at
  0.42, refused at 0.393, 0.406 and from 0.426 on: the first step alone does not separate them). Below 0.01 mm deviation
  (seen up to 0.0055) the sample itself is then taken.
- Otherwise one damped step is made instead (found 2026-12-16 with the curve 6 measurement below; before: 10.26
  Gauss-Newton steps uphill, the same number in disguise: 1.05 / (1.05^2 - 1) = 10.244):
  - start: the sample pairs (u, foot of the result's point on the exact offset) and (foot of the offset's point at the
    sample's t on the result, t): the one with the larger distance;
  - step: Levenberg-Marquardt in (u, t) on that distance, the diagonal of the matrix times 1.05;
  - t moves as the foot of the result's point moves; the tolerance is compared with the deviation there.
  All five known places come out within 2e-8, 6e-7, 6e-9, 2e-8 and 4e-8 (f11, f23 twice, curve 6 at 0.760822 and at 0.089652).
- Equal peaks of a symmetric curve: Alias takes one or the other by round-off; Surfcore takes the last (3 of 4 right).
- Explicit Max: the closest result met within the maximum (B at -5 mm: 5 spans are worse than 4, so Max 5 gives 4).

**Score.** Planar curves: 85 results (63 with added breaks: 8 cubics at 4 tolerances, 23 of the family at 2, B at both
sides, opl at Min. Span Length 0.1 / 5 / 10). Given Alias' earlier breaks the rule gives the next one within 3e-5 in 178 of
184 cases. Whole runs in Surfcore: the span count of 82 of 85, all breaks within 1e-5 in 80 of 85. `ofn` Z and Y: 15 and 11
spans as Alias, but the breaks in another order and place. The halving used before gives 65 of these
87 span counts.

**Not explained** (Surfcore differs there):
- Curve 6 at 0.01 mm: the break 0.235352 comes from a peak whose Newton step (0.422) Alias follows and Surfcore does not;
  12 spans instead of 11.
- opl at Min. Span Length 5: the eighth break belongs to the second highest peak (0.1605 against 0.1611 mm); 13 spans
  instead of 12. It looks as if Alias had passed over the highest peak. Ranking the samples by the larger of
  the two distances above gives 12 spans too, but the break is 0.014 off; not built.
- B at -5 mm, 0.01: one break (0.53896) whose Newton step Alias follows at 0.42; 15 spans instead of 14.
- `ofn`: three times the second highest peak comes first.
- Degrees other than 3 (s = p t - the p - 1 shared knots is assumed) and the sample count of such degrees from 15 spans on:
  no data.

Ruled out on the way: halving; arc length, turning, curvature extrema; medians, centroids, zeros and extremes of the error as
the break; equal errors of the halves; the break with the least error after refitting; growing spans to the tolerance from
either end; the first failing span; the parametric error; ranking the peaks by their refined height or a parabola's.

**Curve 6's third break, measured in Alias 2027.1 (2026-12-16).** Curve 6 (Bezier (0,0) (20,-30) (70,50) (90,0) mm, 5 mm to
the left), Deviation Tolerance changed in the tool:

| Tolerance (mm) | Alias | Surfcore |
|---|---|---|
| 0.14, 0.135, 0.1337, 0.1334 | 3 spans | 3 spans |
| 0.1332, 0.1331, 0.1325, 0.13, 0.125, 0.1 | 4 spans | 4 spans |

The sample deviates 0.13229 mm, the refined peak 0.158 mm; the limit 0.1332 .. 0.1334 is neither. The other pair (the
offset's point at the sample's t) has 0.13316 mm, after the damped step 0.13325 mm. The break is then a little above the
knot 0.402338 and is moved to the gap behind it (0.403283). Surfcore has Alias' knots within 1e-6 and CVs within 5e-6 mm at
3 and 4 spans (smoke test "Offset third break alias").

Surfcore: `offsetrule.py` (the rule), used by `curveedit.offset_fit` and `surftools.surface_offset_fit`. Smoke tests
"Offset spans alias" and "Surface offset spans alias"; the older tests' limits tightened to 2e-5 .. 1e-4 mm.

## Object Edit > Offset (OffsetHistory; Alias 2027.1, 2026-12-16; mouse, CVs over the API, object_edit_2027.json)

A tool of its own, with other fits than Curve & COS Offset and Surface Offset (Surfcore ran those two until v0.421.0).
Takes curves and surfaces together. Options (default): Curve Break Connection (Linear), Curve Offset Plane (Active view;
Geometry average), Distance (1.0), Curve Cutting Radius (0), Curve Loop Cutting (on), Copy curves on surfaces (on),
Explicit Control (on), Max. Spans Factor (1.0, shown with Explicit Control), Normal Mode (Off), Create History, Auto
Update, Create Metadata (on). Results go into a group `Offset_Group#n`, the original stays.

Surfaces: the original's degrees, knots and number of CVs. The unit normals are taken at degree + 1 equal steps per span in
u and in v (ends included, a joint once) and fitted by plain least squares on the surface's own basis; every CV moves by
distance x its fitted value. Nothing is held, so the corners are off a little too (0.004 mm at 1 mm). Five surfaces (3 x 3
at 1 and 5 mm, 2 x 5, 1 x 4): within Alias' single precision (0.0008 mm at x = 9 m, 0.0002 mm near the origin).
Trims and curves on surface are copied with the same (u, v).

Curves, Explicit Control on: the original's degree and CVs. The unit side directions in the offset plane at 6 equal steps
per span, least squares with the span ends held exactly (degree 2, 3, 5: 5e-7 mm). z along the view stays. The knots are
scaled to the number of spans (0 1 3 becomes 0 0.6667 2), those of surfaces are not.
Explicit Control off: the offset itself is fitted the same way; while a sample is more than the tolerance off, the span is
split at the worst sample of the whole curve, one at a time. Two curves at 5 mm: 6 and 15 spans, Alias' CVs to 5e-7 mm.
The tolerance is 0.1 mm (Alias kept 0.090 and split above 0.1). The surface at 5 mm stayed as it was (0.067 mm off).

Side: 11 of 12 curves go to the right of their direction in the view; one (a twisted curve of 3 spans) went left in all
its runs, its flat copy right. No rule found; a negative distance gives the other side.

Surfcore v0.423.0: `surfcore.object_offset` (objoffset.py), palette Object Edit > Offset. Smoke test "Object offset".
Not built: Curve Break Connection, Curve Cutting Radius, Curve Loop Cutting, Normal Mode, the group. A closed curve or
one with corners is offset as by Curve & COS Offset. Max. Spans Factor above 1 is read as "at most this many times the
original's spans" and was compared on 2026-12-26 (last section of this file); not compared were Geometry average and rational curves and surfaces.

### Curves with corners, cusps, double knots (2026-12-16 evening; offset_corners_2027.json; distance 10 mm, Explicit Control on)

17 results on 8 curves (degree 1 and 3), Curve Offset Plane Geometry average. Surfcore gives every CV within 5e-5 mm (Alias'
output rounding) and the same knots; smoke test "Object offset corners".

- The curve is taken apart at its corners (a knot where the direction jumps); each part gets its own fit as above.
- Curve Break Connection Linear (default): both end tangents run on to where they meet, two straight pieces of one knot length
  each; no limit for sharp corners. Off: separate curves, not cut where they cross. Circular: two rational cubic pieces round
  the corner. Alias' arc swept 105 degrees at a 90 degree corner (weights 0.93123; its rule not found); Surfcore makes the
  arc of the distance round the corner, as plain cubic pieces (its curves hold no weights; 4e-6 of the distance off).
- A polyline keeps its CV count, the corners mitred.
- Curve Loop Cutting on: inside a corner both parts are cut where they cross. Off: both run on by 0.15 x the distance and a
  straight piece joins them.
- Knot range: the number of CVs minus the degree.
- A cusp without a corner knot (zero derivative): the sample there takes the direction just before it.
- A part with a double knot is not fitted: its hull is offset (every CV to where its two offset legs meet).
- The side with Geometry average: some curves went to the left (corner3, zig, sharp), the others to the right; no rule found.
  Surfcore always goes to the right; Flip / a negative distance gives the other side.
Not built: Alias' result group. Not measured: a corner where the curve turns straight
back (180 degrees), corners out of the plane.


### Curve Cutting Radius (2026-12-16 evening; offset_radius_2027.json; distance 10 mm, Linear, Loop Cutting on)

Alias' help: above zero, a smooth arc where the tool cuts loops, instead of a corner. Measured on 7 curves at 1 to 4 radii:
- Where loop cutting cuts (the inside of a corner, or the loop a tight bend makes) both sides are cut back and joined by an
  arc, as rational pieces of the curve's degree: one up to 84 degrees, two from 97 degrees on (88 to 101 per pair measured).
- No effect on polylines (degree 1), on outer corners, on curves without loops. A radius that does not fit (40 mm on a 40 mm
  curve) leaves the plain corner.
- Alias' arc is only near the circle asked for: its radius is 2.99 for 3, 5.96 for 6, 11.86 for 12, but 3.54 for 4 at a
  sharp (140 degree) corner and 5.05 for 4 in a tight loop; it meets the curves up to 4 degrees off their tangents. How Alias
  places the arc's ends was not found (not the tangent circle, not the crossing of the sides offset again by the radius).
- Knots: an arc piece is as long as its length over the mean speed of the first side (within 1 %).
Surfcore v0.426.0: the circle of exactly the radius, tangent to both sides. 0.03 to 0.17 mm from Alias' curves at ordinary
corners, 0.6 mm in the tight loop, 2.1 mm at the sharp corner. Plain pieces (Surfcore's curves hold no weights): the same
number of CVs as Alias on 5 of the 7 curves with an arc, more on degree 2 and where the radius is large. Smoke test "Object offset radius".

### Normal Mode NUV (surfaces; 2026-12-16 evening, distance 10 and 2 mm, history on; offset_nuv_2027.json)

Off is the least-squares rule above. NUV keeps the original's degrees, knots and CV count too, but moves every CV by itself:
- Direction: the surface's unit normal at the parameters where the CV's basis functions are largest, rounded to 0.01
  (cubic: 0, 0.33, 0.67, 1; degree 6: 0.17 ...). Exact on the 16 CVs of a bicubic patch and on 11 profiles. On several spans:
  a hundredth of the basis function's own range (knots 0 1 3 7, degree 3: 0.51, 1.68, 3.43, 5.38), exact on two profiles.
- Length at a corner: the distance. Next to an end (an edge's second CV): so long that the CV stays on the offset tangent
  plane of that end, distance / (n_i . n_end). Exact on all edges measured. Everything is proportional to the distance.
- Length of CVs farther in (a cubic patch's inner four, degree 4 and higher): not found. Ruled out: the normal component or
  the distance being right at those parameters, least squares over 4 .. 51 samples with the directions held, and up to 20
  relaxation steps (factors 1, 1/N, 1/sqrt(N)), averages of the cosines round the CV weighted by its basis function (3 .. 201
  samples), correction steps stopped early (30 steps, factors up to 3): 0.27 mm off at 10 mm at best.
Surfcore v0.426.0: directions, corners and the CVs next to the ends as Alias (within 0.0002 mm); the lengths farther in by least
squares on the offset's part along the normals: up to 0.6 mm (patch) and 0.93 mm (profiles) from Alias' at 10 mm.

## Curve & COS Offset of one curve with a corner (Alias 2027.1, 2026-12-16 evening; "curve_offset" in offset_corners_2027.json)

Defaults, 5 mm, both sides of a polyline (corner) and a cubic (corner3):
- Polyline: one polyline, mitred, knots from 0 to 1, on both sides.
- Cubic, inside the corner: two curves, cut where they cross. Outside: one curve, the two fits with the G1 blend (as between two
  connected curves) joined by triple knots; the blend's knot length is 1.
Surfcore does this now with its rules for connected curves: CVs within 0.002 mm, smoke test "Curve offset corners". Before, the
corner was fitted as if it were smooth. Not compared: Blend off, G2, Restore Connection off, Attach, Explicit on such curves.

## Surfaces with a crease (Alias 2027.1, 2026-12-24; degree 1 x 1, 2 x 1 spans, 50 + 50 mm, the crease along V)

- **Surface Offset** (Automatic, CV Offset, Explicit, Original): nothing is built, "Offset failed: kink(s) detected (check your construction tolerances)". Limit 0.1 degrees between the
  normals: 0.02, 0.05, 0.08, 0.095, 0.099 are offset (one surface), 0.101, 0.105, 0.12 to 71.6 are not. A flat surface picked together with a creased one is offset, the creased one is not.
- **Variable Surface Offset**: nothing is built on a creased surface (71.6 degrees); a flat one works.
- **Object Edit > Offset**: the surface is cut at the crease, each side is a surface of its own with its exact offset (degree 1 x 1, 1 span; they do not meet: x 200 and 199.05 at the crease of
  71.6 degrees, 1 mm). Limit 1 degree: 0.95 stays one surface, 1.0 is cut.
- Not recorded: a crease of degree 2 and more (the API refused inner knots of full multiplicity), a crease that comes later through history, curves on surface across the crease.

Surfcore (until v0.465.0: a surface with the crease's CVs moved along one side's normal, up to 2 mm off at 5 mm): the same, `surftools.without_creases` with the scene's tangent tolerance
(`surfcore_tol_angle`), `objoffset.crease_piece`. An offset made before, or whose original gets a crease later, is kept with a note in its report. Smoke test "Offset over a crease".

## Alias 2027.1, 2026-12-26: samples per degree, weights, edges

5 mm, Automatic, tolerance 0.01, Edge Accuracy off. New histories hold `"rule": "ALIAS2027B"`; check "Offset degrees and weights, Alias 2027.1".

- Surface Offset takes 2 x degree samples per span in each direction (degrees 2 to 5; degree 1 only the ends): five surfaces within 5e-6 mm, one of them
  0.011 mm off before (136.43997 against 136.45109).
- With inner samples in both directions the edges' samples are checked too, unrefined (a ruled skin stays 1 x 1, 0.14 mm off at tolerance 0.1).
  Degree 2 x 3, 2 spans: Alias 7 x 3 spans, u .50428 1.03318 1.15215 1.27207 1.51363 1.78101 2, v .50936 .85465; Surfcore 7 x 3, u .50299 .. 1.78098,
  v .50936 .85466 (before 6 x 5). What Edge Accuracy itself changes in Alias is not measured.
- Rational: a quarter cylinder of r 50 gives the exact cylinder of r 45 / 55, one span, its weights kept (before 8 plain spans). General: one joint
  rational least-squares fit, end samples x10, corners on their points (5e-6 mm at Alias' own breaks). A mild rational plate: Alias' break .4994753,
  Surfcore's .5, CVs within 0.05 mm, weights within 0.001. A plate with strong weights: Alias 5 x 6 spans (u .498218 .783246 .872169 .998639; v .236419
  .498420 .810203 .904103 .998881), Surfcore 4 x 5: where the breaks go there is not solved.
- Curve & COS Offset now: degree 7 equal (5 spans); degree 4 7 spans, CVs within .0084 mm; degree 5 6 spans, .037; degree 2 7 spans (before 8), .0009; an arc is an
  exact arc of r 45 in one span (before 8 plain); a rational cubic 6 spans, .0009, weights as Alias (before 8 plain); a degree-1 polyline is mitred
  (247, 4) (289.24797, 35.68598) (341.85695, 14.64238), equal.
- Not compared: Create Wall with Both Sides or trimmed, Keep Continuity with several spans at the edge (plain fit without weights there), cusps in the other
  modes, connected and closed curves with this rule.

## Object Edit > Offset: more spans on surfaces (Alias 2027.1, 2026-12-26, offset_spans_2027.json)

Bicubic one-span patches (16 mm CV grid), Explicit Control off or Max. Spans Factor above 1, 10 / 20 / 40 mm, 13 runs:

- The offset is the usual one (normals fitted at degree + 1 steps per span) on a refined surface: with Alias' knots every CV within 5e-5 mm.
- While a sample is more than 0.01 mm off, one span is halved, the one the worst sample lies in. Kept: 0.0084 mm; halved: 0.0102 mm. Before, Surfcore ignored
  both options for surfaces (0.016 mm off at 10 mm, 0.065 at 40 mm on this patch; now within 0.01).
- The factor limits the spans of a direction: 4 at 40 mm gives 2 x 4 spans, 2 gives 1 x 2 (Alias stops there although U could still be halved: when the direction it chose is full, it ends).
- Which direction is halved (found later that day by walking back from Alias' knots: every choice that can lead to them, for each patch): the direction along
  whose line of samples through the worst one the errors are **smaller on the average** (mean over the whole line), but the longer side of the piece when the
  offset's piece is about 6 times as long as wide (any limit from 5.5 to 7 fits). Of equally bad samples the first (u, then v). This gives Alias' knots in
  7 of the 9 runs that add spans (the longer side alone: 1), also the useless halves; the two rough patches at 20 mm part from it at the 9th of 16 and
  the 19th of 23 steps (15 x 14 and 9 x 10 spans, Alias 13 x 12 and 8 x 10). (Tested on new patches and built in changed: see the next section.)
  **Fitted, not proven**: it is the best of several hundred variants (what is averaged, over which samples, which length, which limit) scored on these same
  9 runs, 5 of them on one patch; no run was left over to test it on (Alias was gone by then). The two misses say that it is not Alias' whole rule.
  First thing to do with Alias again: record a few new patches and score this rule on them unchanged.
- Tried before that: longer side of the piece (on the surface, on the offset, in u / v), turning of the normals, bow of the edges,
  sum or spread of the errors, the better result of the two: each gives Alias' knots at 10 mm, none on all seven patches. Surfcore takes the longer side
  (up to 3 spans a direction beside Alias, within the same 0.01 mm). Alias also leaves
  halves that no measured error asks for (V .125 and .0625 at 40 mm). On the strongest saddle Alias stops at 0.0147 mm although its worst span (1/8) could be halved; Surfcore goes on to 0.008 mm there. Surfcore does not halve spans below 1/128 of the range (Alias' smallest).
- Curves (8 runs, 5 mm, factor 1.5 to 20, and Explicit Control off): Alias' knots every time. The factor is the largest number of spans as a multiple of the
  original's (1.5 x 3 = 4). The split rule of 2026-12-16 holds, but Alias now goes on to 0.01 mm (8 and 27 spans; 0.1 mm gave 6 and 15), with the
  factor and with Explicit Control off alike. The tool has no such option, so the limit probably is
  Construction Options > Curve Fit Distance (0.01 mm today; what it was on 2026-12-16 was not recorded, and it was not changed for a test). Surfcore takes the scene's position tolerance (0.01 mm by default; spec key "fit"); older histories keep 0.1 mm.

### The same evening: 34 new patches (offset_halving_2027.json)

Made-up patches of degree 2 to 6, 1 to 4 spans, 35 to 200 mm, 8 to 25 mm distance, Explicit Control off. With Alias' knots every compared CV is within 0.00005 mm.
"Same" = exactly Alias' knots; "off" = knots missing plus knots too many, added up.

| rule | n0 to n13 (14) | o0 to o9 (10) | p0 to p9 (10) |
|---|---|---|---|
| longer side (Surfcore until now) | 0 same, 112 off | 0 same, 42 off | 0 same, 65 off |
| trial rule above, unchanged | **4 same, 60 off** (unseen) | 3 same, 15 off (unseen) | 3 same, 31 off (unseen) |
| built in now | 7 same, 40 off (fitted) | 8 same, 3 off (fitted) | **5 same, 21 off (unseen)** |

- The trial rule was scored unchanged on n first, as planned: far better than the longer side, but not Alias' whole rule.
- Built in (spec key "halve": "ERROR"; older histories keep the longer side): the direction along whose line of samples through the worst one the errors are smaller as **root mean
  square**; but a direction with **more than 3 times** the other's spans is not halved. Fitted on the 6 old runs, n and o (20 of 30 by the plain reconstruction), then recorded p: 5 of 10.
  The limit of 3 was never wrong in the 30 fitted runs and stands out (2.8: 15 runs, 3.2: 19). So it is still **not the whole rule**: where it misses it mostly halves 1 to 3 times too often; every result is within 0.01 mm.
- Which span: the one with the worst sample, first of equals; on a knot the span after it, but the one before when the knot's single-precision value is below it (.35, .7). Explains all 20 old and n runs.
- Alias goes down to 1/512 of the range (Surfcore stopped at 1/128, which left n9 and n12 0.06 mm off; now 1/2048, Surfcore's own).
- Alias gives up on some rough patches: n8 at 0.117 mm (16 x 20 spans), p3 at 0.020 (17 x 6), p8 at 0.014 (24 x 12). n8 and p8 both have 36 spans in all, 31 added; p3 only 23. Why is not known; Surfcore
  goes on to 0.01 mm.

## Surface Offset where the surface bends tighter than the offset (Alias 2027.1, 2026-12-26)

Bicubic valleys, 1 x 1 span: profile (0, 0) (8, -h) (12, -h) (20, 0), 45 mm long, smallest radius R; Automatic, 5 mm, tolerance 0.01, into the valley.
Alias builds without a word and goes on adding breaks; its result is folded and further off than one span. Distance from the exact offset (largest / mean):

| h | R | Alias: spans, mm | Surfcore: spans, mm |
|---|---|---|---|
| 30 | 1.80 | 17 x 16, 2.69 / 0.77 | 1 x 1, 1.00 / 0.47 |
| 22 | 2.45 | 12 x 10, 1.58 / 0.38 | 1 x 1, 0.56 / 0.28 |
| 17 | 3.18 | 14 x 14, 0.81 / 0.11 | 1 x 1, 0.37 / 0.20 |
| 14 | 3.86 | 12 x 12, 0.31 / 0.022 | 3 x 3, 0.22 / 0.091 |

On the outer side (no fold) both are within the tolerance: Alias 12 x 11, 8 x 7, 7 x 7, 7 x 6 spans, Surfcore 9 x 9, 10 x 10, 7 x 7, 7 x 7.
Surfcore keeps its stop (fewest spans, the deviation told in mm): a wanted difference, Alias' folded surface is of no use. When Alias stops is not found.

## Surfaces with a side closed to a point (Alias 2027.1, 2026-12-27, offset_pole_2027.json)

A quarter dome (radius 100, height 60 mm, degree 3 x 3, one span), the same cut off near the tip, an exact eighth of a sphere (rational, degree 2 x 2).

- **Object Edit > Offset**, 55 mm: dome and cut dome: every CV within 0.0001 mm of Surfcore's; so the normal at the tip is taken as Surfcore takes it since 2026-12-26 (one normal
  for the whole side). The tip itself is not held: its four CVs lie 0.01 mm apart, in both. The eighth of a sphere: Alias turns it into a surface without weights of 18 x 16 spans that swings tens of
  millimetres up and down at the tip (z 55 to 193); Surfcore keeps the weights and gives the sphere. Left as it is.
- **Surface Offset**, 5 mm: dome and cut dome within 0.000001 mm. Eighth of a sphere, 40 mm: the exact sphere, one span, weights kept, within 0.00003 mm.
- **Surface Offset, 40 mm, tolerance 0.01** (more spans needed): different spans.
  - Alias adds no span along the side closed to a point. The reason is Min. Span Length (0.1 mm), measured along the shorter end side: a dome whose side at the tip is 0.149 mm long gets none, with 0.296 mm it gets one; the
    same with the tip at the other end or in the other direction. When the largest error then lies on the rim, where only such a span would help, Alias stops: 4 x 1 spans, 0.032 mm off at tolerance 0.01.
  - Surfcore measures along the middle and adds the span: 2 x 2 spans, 0.007 mm off. Its offset is the better one and keeps the tolerance, so it was left.
  - First break: Alias at 0.50026 of the original's parameter, Surfcore at 0.733: where the first Newton step to the peak of the error is long Alias takes one damped step from the sample, as with curves (0.50027 by
    the curves' formula, step 0.81 and 0.90 of a sample step), but follows it at 0.79 and 0.80 (offset inward, 0.2784, equal in both). On curves the limit was 0.4. A sample on the rim is never followed (0.75014 and 0.75013, by the
    curves' formula 0.75014 and 0.75013). With Alias' breaks given, Surfcore's fit has all its CVs within 0.00003 mm on all nine records.
  - Not built; the limit of the Newton step is not known well enough.
