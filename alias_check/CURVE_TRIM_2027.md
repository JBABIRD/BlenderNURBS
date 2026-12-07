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

Surfcore v0.167.0: the same crossing and CVs (4e-7 mm); its knots are the same scaled to 0..1 (Surfcore keeps
curve domains at 0..1). The new curve is now named "trim_curve" as in Alias (was the original's name).

Test objects deleted, camera restored, Pick > Object active.
