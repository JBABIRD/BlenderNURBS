# Curve & COS Trim: recorded in Alias 2027.1 (2026-12-07; UI run in a top view, results read over the Alias MCP)

Curve Edit > Curve & COS Trim, default options. Prompts: "Select Curve(s) or COS to trim.", then "Select Curve(s)
to trim. Hold CTRL to select intersecting curves, surfaces or construction planes. Move manipulator(s) to select a
trim region or Shift+LMB to add or re..." A blue region marker sits where the curve was picked; a "Trim" button
appears at the bottom right once a cutter is picked (Ctrl+click). Trim makes the result; the tool then waits for
the next curve.

Test: tr_a, degree 3, real knots [0 0 0 1 3 3 3] (2 uneven spans), CVs (0,0) (30,40) (60,-10) (90,30) (120,0) mm;
cutter tr_b, a line (50,-40) - (70,60). tr_a picked at about (22, 22.5) (its left part), tr_b Ctrl+clicked, Trim.
Result: a NEW curve "trim_curve#2" (Keep Originals: tr_a stays), degree 3, real knots
[0 0 0 1 1.350357 1.350357 1.350357] (the original parameters, cut at the crossing u = 1.350357), CVs (0,0)
(30,40) (43.503572,17.494047) (57.007144,13.222739) (60.564473,12.822367): a plain split at the crossing.

Surfcore v0.167.0: the same crossing and CVs (4e-7 mm); its knots then started at 0 (since v0.290.0 the
original parameters, as Alias). The new curve is now named "trim_curve" as in Alias (was the original's name).

Test objects deleted, camera restored, Pick > Object active.

# Several curves, keep indicators, Range (Alias 2027.1, 2026-12-12; UI in a Top window, results over the MCP)

Curves (mm, z = 0, degree 3):
- ctA real knots [0 1 3], CVs (60,30) (80,40) (100,20) (115,35) (130,30)
- ctB real knots [0 2 3], CVs (60,-20) (80,-10) (100,-30) (115,-15) (130,-20)
- ctC real knots [0 1 2], CVs (60,50) (80,60) (100,45) (115,58) (130,50)
- cutters (lines): ctL (95,-50)-(95,45), ctM (80,40)-(80,65), ctN (110,40)-(110,65)

1. ctA clicked at x = 72 (left part), ctB at x = 122 (right part), ctL Ctrl+clicked, Trim: two curves
   - trim_curve#3 (ctA): knots [0 1 1.1224855] (interior form), CVs (60,30) (80,40) (87.483237,32.516763)
     (94.266488,29.933424) (95,29.702856)
   - trim_curve#2 (ctB): knots [1.4668146 2 3], CVs (95,-20.308553) (98.362225,-21.190408)
     (107.334073,-22.665927) (115,-15) (130,-20)
2. ctC clicked at x = 72, Shift+click on ctC at x = 122 (a second keep indicator), ctM and ctN Ctrl+clicked,
   Update: two pieces of ctC
   - trim_curve#3: knots [0 0.4059875], CVs (60,50) (68.11975,54.059875) (74.591241,55.235298) (80,55.16574)
   - trim_curve#4: knots [1.4285714 2], CVs (110,53.521866) (115.306122,54.408163) (121.428571,54.571429) (130,50)
3. Trim Type Range on ctA: the control window has no Start / End fields; two arrow handles sit at the curve's ends
   ("Use the arrow manipulators to trim a region."), no value is shown while dragging. Start dragged to about
   x = 78.6, Trim: trim_curve#6, knots [0.4040611 1 3], CVs (78.555991,35.314598) (85.296778,35.24744)
   (102.020305,22.020305) (115,35) (130,30).

Every piece keeps the source's parameters (knots u0 .. u1 of the original; Curve Section's pieces start at 0).
The Geometry results of runs 1 and 2 went into one group "trim_curves" (the Range result did not); not built in
Surfcore (when Alias makes the group is not clear: the single-curve run of 2026-12-07 noted no group).

Surfcore v0.290.0: the same CVs (1e-6 mm) and now the same knots (pieces were reparametrised from 0 before; also for
Range and the history update). Range's Start / End stay fractions typed in the options window (Alias has only the
drag handles). Smoke test "Curve Trim several Alias" (3 checks).

Test objects deleted; Trim Type set back to Geometry; Pick > Object active; the Top#3 window was left open.
