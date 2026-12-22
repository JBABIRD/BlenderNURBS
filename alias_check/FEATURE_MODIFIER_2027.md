# Feature Modifier in Alias 2027.1 (2026-12-22)

Recordings: `feature_modifier_2027.json` (mm; each result = degree u, degree v, CVs u-major). Checked by the smoke check
"Feature modifier Alias". Two setups, each one source patch, one source reference surface, one target surface:

- even: flat reference, arched target;
- uneven: curved reference, target with uneven parameters.

Window defaults: Continuity G1, Multiple Outputs on, Minimum Degree 3, vector Normal, Auto Update, Create History and
Create Metadata on.

## Rules found

- A source CV goes to the target at the same (u, v) as its foot on the reference, at the same distance along the normal.
- Mirror is applied last, after Rotation, Scale and Slide.
- Flip Side turns the target's U direction round. So the normal turns too, and so do the positions along U.
- Copies built by Surfcore before v0.460.0 keep the old order (spec key `placing` is missing in them).

## Result

20 of the 24 recordings agree within 0.006 mm, most within 0.001 mm.

## Not matched

- Keep Ratio. Even target: 0.39 mm off. Alias measures the lengths there as a polyline through three points (start, middle, end)
  of the feature's box on the target (k = 0.499318). Uneven target: 0.49 to 0.85 mm off, rule not found (fitted scales
  k_u = 0.471305 without rotation, 0.330282 at +90, k_v = 1). Tried with Surfcore: the three-point rule in the middle of the box brings
  the even case to 0.0001 mm and the uneven +90 one to 0.06 mm, but the other two uneven ones to 1.2 and 1.7 mm, so it is not
  built in. Next to record: a flat reference with an uneven target, then an uneven reference with a flat target.
- Vector X on an almost flat reference: X runs nearly along the surface there, so the distance is not well defined.
- Flip Side together with a fixed vector (X, Y, Z): not recorded.

Alias crashed when CVs of the reference were changed over its script interface while a copy with history existed.
