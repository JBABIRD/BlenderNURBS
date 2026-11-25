# Add Points: recorded in Alias 2027.0.1 (2026-11-10)

Units mm, Top view. curve#14 = New CV Curve, degree 3, CVs (0,2000,0) (100,2000,0) (200,2100,0)
(300,2100,0): 1 span. Pick the curve (Pick > Object), Curve Edit > Modify > Add Points (the tool
says "No active curve to add points to" when nothing is picked), prompt "Enter new CV position
(x,y,z) (ABS)", CV (400,2000,0) appended after the last CV (u4).

Result: curve#14, degree 3, 2 spans, CVs u0..u4 as typed. Reference curve#15 = New CV Curve with
the same five CVs (y + 300): the two curves (and their edit point at the span joint) coincide on
screen at 2.8 px/mm. So Add Points on a uniform CV curve = New CV Curve with the CVs appended
(uniform knots; the old last span changes shape).

Not recorded: adding at the start, non-uniform or edit point curves, rational curves.
Note for driving Alias: typed digits that repeat ("400", "2000") lost one keystroke in this
tool's prompt; the CV was corrected in the Information Window (double-click the field, Ctrl+A).
