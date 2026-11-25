# Fit Curve: recorded in Alias 2027.0.1 (2026-11-11)

Fit Curve Control window (opens with the tool, the tool runs on the picked curve at once): Curve Name
"fit_curve", Curvature off, Deviation on (shows "max=" at the curve), Degree 3, Spans 1, Create History
on, Modify target off, Reset. Prompt: "Select the segment curve to fit or manipulators to change the
range." Result: a new curve fit_curve#N.

Test: CV curve (620,420) (680,500) (740,420) (800,500) (860,420) (900,480), degree 3, 3 uniform spans.
Fit Curve with the defaults: degree 3, 1 span, max=9.7744; first CV (620,420), last CV (900,480), start
tangent (0.1455, 0.9894), arc length 316.4247, bounding box (620, 409.6414)-(921.8381, 517.1337).

Comparison (same 4-CV result shape, ends fixed):
- least squares on the old parameter (Surfcore Rebuild Uniform / curve_rebuild): tangent (0.8251, 0.565),
  arc 298.44, deviation 14.83: far from Alias.
- arc-length parameters (Surfcore Fit Curve's curve_fit): tangent (0.5515, 0.8342), deviation 11.92.
- geometric least squares (parameters corrected until converged): tangent (0.217, 0.976), arc 313.31,
  deviation 10.15.
- minimax geometric fit: deviation 9.03 (smaller than Alias' 9.77).
Alias' fit is a geometric fit between these two; its exact rule is not known.

Not built in Surfcore: Alias' Fit Curve on one curve with range manipulators, the deviation display and
history. Surfcore's Fit Curve fits through picked curves or mesh vertices (arc-length parameters).

Surfcore v0.56.0: Fit Curve fits geometrically (20 parameter corrections by default, option): on the test
10.91 mm two-sided deviation, start tangent (0.224, 0.975) (before: 11.92 mm, (0.552, 0.834); Alias 9.77 mm,
(0.1455, 0.9894)). Still not Alias' rule.

2026-11-11, Alias' CVs reconstructed from the record (P0 and P3 fixed; P1 on the start tangent at the CV
box's top y; P2 at the box's x max / y min): P1 = (634.28, 517.13), P2 = (921.84, 409.64) (their
two-sided deviation 10.01, Alias reports max=9.7744). Candidate rules, distance of P1/P2 from these:
- least squares with fixed parameters on 7..301 samples: uniform 154 mm, chord length 95 mm,
  centripetal 124 mm (far: Alias' end tangents are much longer);
- geometric least squares (parameters corrected to convergence, Surfcore's Fit Curve): (640.64, 518.13),
  (906.53, 409.03), 15.3 mm;
- orthogonal distances in the L4 norm: (627.45, 513.30), (923.48, 413.55), 7.8 mm (closest);
  L6 13.2 mm, L8 16.0 mm, minimax (L-infinity, deviation 9.01) 17.4 mm.
None reproduces Alias; its rule lies between L2 and L-infinity (about L4). Not changed.
