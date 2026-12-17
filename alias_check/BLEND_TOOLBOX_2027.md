# Blend Curve Toolbox: the buttons for blend points (Alias 2027.1, 2026-12-17)

(Alias 2027.1, 2026-12-17; part 1 read by 02:14, parts 2 and 3 follow below) `curves_14_blend_toolbox.json` (also alias_check/blend_toolbox_2027.json).

1. THE BUTTONS FOR AN INNER POINT (170,115), G2 / G2 Uniform degree 5.
- A new inner point interpolates its LOCATION only: knots 0 1 2, the point on the knot t = 1. On it BlendCurveDirectionRay / Parallel change nothing; prompt "The direction type of 0 constraint(s) has been changed to: directed (ray)".
- **Interp Direction first** (BlendCurveToggleXYZ, prompt "N constraint(s) changed to world space direction."): the curve gets one more span, knots 0 1 2 3, and **the point stands in the MIDDLE of its own span, t = 1.5**, not on a knot.
  The direction starts as the curve's own tangent there (44.0 degrees here); type Parallel. The symbol becomes a circle.
- a / b. **Directed (ray): C'(1.5) = the unit direction x 10 mm** (length exactly 10.000 = 1 cm, Alias' internal unit, whatever the spacing; knots Uniform): (9.806, 1.961) for (1, 0.2), (-9.578, 2.873) for (-1, 0.3). The sign counts: the curve
  makes a loop for (-1, 0.3).
- c / d. **Parallel: C'(1.5) only has to be parallel to the direction, its length and sign are free**: for (1, 0.2) (17.865, 3.573), for (-1, 0.3) (2.881, -0.864), i.e. the other way round. Three constraints in 2D (point + 1), Directed has four.
- e. BlendCurveToggleLoc is no on / off switch: "N constraint(s) changed to interpolate location": the point goes back to location only (knots 0 1 2, the first curve again); a second press changes nothing. Interp Direction on again starts with the
  curve's tangent again. BlendCurveToggleGeom ("changed to geometry direction.") on a free point changes nothing.
- f. Directed, point moved by (5, 5) with Move (typed, Abs): the direction stays (C' = (9.806, 1.961) again), the point stays in the middle of its span.
- Manipulator (Blend Curve Edit with the point picked): an arrow with one head for Directed, two heads for Parallel; its tip cannot be dragged; the three arcs turn it: click an arc, then drag, or type the angle (absolute, from X for the blue arc).

(02:34) 2. BLEND PT MAKE MASTER (`BlendCurveMakeMaster`): run over the API (returns 0) on four picks; **no curve changed, no prompt, no message in any of them.** The palette button itself was not clicked.
- M = blend between a and b; N = Blend Curve from M's end (b hidden while clicking, so it is on M's blend point) to c: degree 5, (200,160) (190.7741311,144.0203264) (185.5248328,134.928275) (202.8787405,120) (226.7872944,120) (260,120):
  N leaves M's end BACKWARDS (against M's running direction), G2. N clicked with b visible gives the same CVs.
- Who follows (before and after the tool the same): b moved 5 in y: M and N follow; c moved: only N.
- M's end freed (Dissociate, "N constraint(s) dissociated."): it becomes G0, N stays on it. M's free end moved to (205,165): N's start goes along, so N hangs on M's blend point, not on b. N's own blend point moved with Move to (210,170): nothing moves.
- Make Master with N's point picked, then N's point moved: still nothing moves, M stays master. With M's free end picked: nothing.
- Not seen: any case in which the tool swaps the two. Tried: both points picked; N's picked (M attached); N's picked (M's end free); M's free end picked.

3. BLEND CURVE PLANARIZE, a as above, b (200,160,0) -> (230,211.961524,20), Top view (perspective camera, eye (210,130,605.8457), looking straight down). Planarize is a LOCK and a toggle. Nothing suitable picked gives a box:
   "To lock a curve to be planar: - Select one or more points on the curve, or - Select the curve, or - Select the curve and a construction plane. Select a planar curve to unlock it."
   Prompts "Planarized 1 blend curve(s)" / "Unplanarized 1 blend curve(s)". Unlocking changes no CV; each lock makes a new InfinitePlane, old ones stay.
- (a) no inner point: no message, curve unchanged (it is not planar: CVs 3 and 4 at z -15.11 and -8.04), an InfinitePlane is made.
- While locked, a blend point added or moved goes onto the plane at once (typed (170,115,10) -> (159.5228,128.9696,10.8647)).
- (b) inner point (170,115,10), then locked: no message; the point goes to (159.5228,128.9696,10.8647) = the foot of the perpendicular on the plane; ends stay.
- **The plane in (a) and (b) is edge-on**: normal (-0.6, 0.8, 0.0495), it holds both end points and the camera's eye (checked: within 0.02 mm). The same for a blend with a Directed inner point at z 0.
  This contradicts the note of 2026-12-16 ("facing the view", both ends G2): I do not know what decides between the two; that blend was not tested again.
- (c) start dissociated (G0), inner point (170,115,10): **no message.** The plane now FACES the view: z = 3.33333 = the mean z of the three blend points (0, 10, 0). The free start goes to (120,100,3.3333), the inner point to (170,115,3.3333), and
  **the attached end slides along b to where b meets the plane: (205,168.660254,3.3333)**. So an attached point fails only if its curve does not meet the plane; that would explain the Confirm of 2026-12-11 (my reading, not tested).
CVs of all of these in the JSON.

## Planarize: which plane (requests/curves_15)
(Alias 2027.1, 2026-12-17 02:51) Inner point (170,115,10) before Planarize in 1 and 2; no message in 1 and 2.
1. Orthographic Top (checked: the view rays are parallel): **edge-on again**: the inner point goes to (159.2, 129.4, 10.0) = the foot on the vertical plane through the chord. Ends stay.
2. a = (60,100,10) -> (120,100,20), b = (200,160,20) -> (230,211.961524,40), perspective: **edge-on again**: (158.9218, 129.77093, 10.94549), the plane holds both ends and the eye (210,130,605.8457). Ends stay.
   The same once more with only the inner blend point picked instead of the curve: the same numbers.
3. Yes. Blend with the start free, b = (200,160,10) -> (230,211.961524,30), the three points at z 3.3333 (start), 3.3333 (inner), 13.3333 (attached end, slid on b): mean 6.67, b starts at 10: **Confirm "The blend curve blend#44 cannot be
   planarized.  Cannot satisfy attachment of blend point blend#44.p3."**, the blend unchanged, no new plane kept. (Points counted p1 .. along the blend, inner ones too.)
So the rule that fits all seven readings of tonight: **both ends attached -> plane through both ends and the view direction at them (edge-on; perspective: through the eye), free points go to its foot; an end free -> plane facing the view
at the mean of all blend points, attached points slide along their curve to it, and if their curve does not reach it, the Confirm.**
The recording of 2026-12-16 (both ends G2, plane facing the view) stays unexplained; I could not repeat it. Neither the camera type nor tilted ends nor picking a point instead of the curve changes the plane.
Also: moving b afterwards moves the attached end of a locked blend off the plane (its place ON b stays); the lock does not pull it back by itself. Not tested: one end attached and no inner point; both ends free.

## Blend pt Make Master, solved (2026-12-17, 10:25)
Help (Alias 2015 and 2019, "Attach or detach blend points"): reverses the attachment of two blend curves where two blend points overlap; pick the blend points, then Make Master. Last night's four tries could not work, see "when" below.

Case (mm): a = line (0,0) -> (60,0); M = blend from a's end to a typed point (130, 40) (a FREE end); N = blend from M's end (clicked with Ctrl+Alt, curve snap) to the start of c = line (200,-40) -> (260,-40). Both degree 5, one span, G2.

**When: both overlapping points picked (Pick > Blend Point, a box over them) AND the leading curve's point free.** Then "mk mst" in the toolbox is active and the prompt says **"Exchanged master and dependent points."**
Grey, nothing happens and no message (also over the API, which still returns 0): only one of the two picked; both picked but M's end attached to a curve b of its own (last night's case).

**What it does**
- The dependent point becomes a free point (G0 by position, at the same place); the former master's point is attached to the other curve's end there. Which curve follows is reversed: before, moving a moves N; after, moving c changes N and M, moving a only M.
- **The newly attached point always gets G2**, whatever either point had: M set to G3, exchanged, exchanged back -> N G2, M G2; N set to G1, exchanged twice -> G2. (Curve Continuity in Blend Curve Create stood at G2, the default; whether the tool
  takes that option or a fixed G2 was not tested.) Pressing it again exchanges back, with the first curves' CVs.
- The G buttons with both points picked act on the attached one only.
- The CVs do not change at the press, only at the next update (here: an input moved over the API, then twice). Surfcore should rebuild at once.

| | N | M |
|---|---|---|
| before (N on M) | (130,40) (106.1638,8.0453) (83.577,-4.8315) (111.8186,-40) (148.1874,-40) (200,-40) | (59.191,0) (73.3529,0) (87.5147,0) (101.6763,8.1726) (115.8381,21.0146) (130,40) |
| after (M on N) | (130,40) (144.0001,2.0292) (158.0001,-23.6549) (171.9999,-40) (185.9999,-40) (200,-40) | (59.191,0) (93.3963,0) (119.2524,0) (140.293,14.2613) (135.8941,24.0142) (130,40) |
| after, M's end G1 | the same | (59.191,0) (93.3963,0) (117.5835,0) (131.7539,11.2332) (135.8941,24.0142) (130,40) |
| after, M's end G3 (degree as made by Alias, 7 CVs) | the same | (59.191,0) (76.254,0) (106.558,0) (141.467,12.114) (138.128,19.034) (132.935,32.039) (130,40) |

(M starts at 59.191, not 60: the click fell 0.8 mm before a's end.) The attached end runs against the other curve: M arrives where N leaves, in N's opposite direction, as N did on M.

