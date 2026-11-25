# Rebuild Curve: recorded in Alias 2027.0.1 (2026-11-11)

Option window (Curve Edit > Rebuild Curve): Rebuild Type Curvature / Reduce spans (default) /
Del multi-knots / Uniform knots / Match knots. Reduce spans: Tolerance 1.0000 (mm). Uniform knots:
Change Number of CVs (off; when on: Number of Spans, showing 3), Change Degree (off). Control Options:
Auto Update off, Interactive off, MinMax Display off, Smoothing off, Keep Originals on (the result is a
new curve "rebuildcurve", the original stays). Buttons Update, Undo All, Next; pick the curves, Go.

Test curve curve#3: degree 3, 3 uniform spans, CVs (0,200) (100,208.3333) (200,315.7407)
(300,299.0741) (400,169.4444) (500,150).

1. Reduce spans, tolerance 1 mm: "'Reduce spans' rebuild completed", the curve keeps its 3 spans
   (no knot can go within 1 mm). Surfcore: the same (3 spans); with 10 mm: 2 spans.
2. Uniform knots, Number of Spans 2, Update: degree 3, 2 spans. CVs read off the screen (2.036 px/mm,
   calibrated on curve#3's CVs; about +-0.5 mm): (0,200) (143.9,219.0) (250.0,407.3) (356.1,185.8)
   (500,150); edit point at the middle (250, 304.6) (the old curve passes (250,300) there).
   Least squares with fixed ends (Surfcore): (143.21,220.93) (250,400.69) (356.79,187.60), edit point
   302.5, largest deviation 2.5 mm. Alias' result deviates up to 4.8 mm, so it is not a least-squares
   or minimax fit; interpolation at Greville points, speed-weighted least squares, fixed end tangents,
   a one-span fit with an inserted knot were all 4 mm or more away. Alias' rule is still unknown.
   Also tried (2026-11-11): inserting the knot 1.5 and removing 1 and 2 by Piegl-Tiller knot removal (any
   order, averaged or one-sided): 21.9 mm away.
   2026-11-11 (largest CV difference to Alias' (143.9,219.0) (250.0,407.3) (356.1,185.8)): interpolation
   at 5 uniform parameters 18.8 mm, at chord-length parameters 79 mm, at equal arc lengths 58 mm; least
   squares with uniform parameters 6.6 mm (n = 9..301 samples), with the old end derivatives kept 6.6 mm
   (middle CV y 413.3), with the end tangent directions kept 7.7 mm, position + derivative least squares
   (H1, lambda 0.01..1) 6.4..4.5 mm (middle CV y tends to 403, Alias 407.3). Alias lies between plain
   least squares and derivative matching; still no rule within the reading accuracy.

Surfcore: Reduce spans removes interior knots one at a time (the one that moves the curve least)
while the curve stays within the tolerance (exact when a knot is removable: a 1-span curve refined to
4 spans comes back to the original CVs, 0.000000 mm); Del multi-knots fits onto simple knots; Uniform
knots is a least-squares fit with the ends kept. Curvature and Match knots are not built.
