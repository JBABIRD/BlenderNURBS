# Rebuild Surface: recorded in Alias 2027.1 (2026-12-07)

Palette Surface Edit > Rebuild Surface, option box. Rebuild Type: Rebuild / Non-rational / Reduce spans (default)
/ Del multi-knots / Uniform rebuild / Match knots. Control Options: Auto Update (off), Keep Originals (on),
MinMax Display (off), Max Deviation (off). Buttons Reset, Update, Undo All, Next; pick the surfaces, Go. The result
is a new surface "rebuild<name>" (Keep Originals); prompt e.g. "Rebuild surface rs_srf (uniform in U) completed.
Deviation not computed."

- Reduce spans: Tolerance 1.0000, Rebuild Direction U and V / V Only / U Only.
- Non-rational: Tolerance 1.0000, Continuity Angle 0.1000 (no direction).
- Rebuild and Uniform rebuild: Rebuild Direction, Change Number of CVs (off; on: Number of Spans 3 3, with one
  direction "Number of Spans in U"), Change Surf. Degree (off; on: Surface Degree 3 3).
- Del multi-knots, Match knots: not opened.

## Uniform rebuild: the rule (exact)

Input built over the API: `rs_srf`, degree 3 x 3, real knots 0 1 2 3 both ways, CVs x = 100 i, y = 100 j (mm),
z = 100 at CV (u 1, v 2), -60 at (u 3, v 4), else 0. Uniform rebuild, Change Number of CVs on, 2 x 2 spans:

- U and V: degree 3 x 3, 2 x 2 spans, 5 x 5 CVs (in dev/smoke_test.py, ALIAS_REBUILD_SURFACE["UV"]). Only the
  four corner CVs are kept: the edge CVs move (u = 0 edge x = 1.315789, the v = 0 edge y = 1.859818 / 0.607287).
- U Only: 2 x 3 spans ("UV" key "U"); V Only: 3 x 2 spans (key "V").
- U and V with Surface Degree 5 x 3: degree 5 x 3 (key "UV53").

The rule (all four 0.000000 mm, Surfcore surfedit.rebuild_surface_on): each line of CVs is rebuilt like a curve
with Rebuild Curve's rule (alias_check/REBUILD_2027.md: old and new knots written on their union, at the higher
degree, control points fitted by least squares):
- along v: every line (one per u index) with free ends; with V Only the two edge lines (u min / max) get their
  corner CVs back;
- along u: the two edge lines (v min / max) with their ends fixed at the original corners, the inner lines with
  free ends;
- U and V: v first, then u.

A separable fit with the ends fixed on every line differs by 0.7 mm, a 2D fit of the whole control net with the
corners fixed 0.7 mm.

## Surfcore v0.160.0

Rebuild Surface with Alias' options and defaults (Reduce spans, 1 mm, U and V, Keep Originals). Uniform rebuild
exact as above. Match knots and Del multi-knots use the same rule (Match: the last picked surface's degrees and
knots; not compared). Reduce spans removes interior knots one at a time (the least change first) while the
surface stays within the Tolerance (deviation at equal parameters; Alias' choice of knots not compared). Rebuild
is treated as Uniform rebuild (not compared). Non-rational refits a rational surface (spans doubled until within
the Tolerance; Continuity Angle not used). Rational surfaces: Uniform rebuild uses the sampled fit of the Rust
core. Smoke test: the four Uniform cases and Reduce spans of a refined patch.

The option box was restored (Reduce spans, Tolerance 1.0, U and V, Change Number of CVs off, Change Surf. Degree
off, spans 3 3, degree 3 3).

## Reduce spans: the rule (2026-12-07, exact)

Test surface `rd_srf` (dev/smoke_test.py ALIAS_REDUCE["srf"]): the bicubic 3 x 3 test surface with u knot 1.5 and
v knot 1.3 inserted, CV (3, 2) z + 0.5, CV (2, 3) z - 0.4. Removal errors (Rebuild Curve's rule, the largest of
the lines across the knot): u 1.5 3.0, v 1.3 5.70; after removing u 1.5 the v error is 6.97, after removing v 1.3
the u error 4.62. Alias, U and V: 2.9 mm 4 x 4 spans, 6 mm 3 x 4 (CVs identical, 3e-7 mm), 7.1 mm 3 x 3. So
u first, then v, each with the curve rule on every line (v first would give 3 x 3 at 6 mm). V Only / U Only not
tested. Surfcore since v0.161.0: surfedit.reduce_surface_spans (rational surfaces: the old refit).
