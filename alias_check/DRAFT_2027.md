# Multi-Surface Draft: recorded in Alias 2027.0.1 (2026-11-09)

Units mm. Input: free curve c2 (300,0,0) (300,100,30) (300,200,30) (300,300,0), degree 3, 1 span.

Alias defaults (dialog): Type Draft, Draft Angle 0, Length 10, Angle Calculation 3D Rotation,
Length Mode Default, Crown Mode Off, To Surface / Radial / Double Sided / Intersect Flanges off.
Pull direction +Z (manipulator). The draft tilts toward -x for a positive angle.

draft angle | Alias degree / spans | Alias CV box | Surfcore 0.18.4
--- | --- | --- | ---
0 | 3 x 1 / 1 x 1 | (300,0,0) .. (300,300,40) | identical
10 | 3 x 1 / 1 x 1 | (298.2627,0,0) .. (300,300,39.8481) | same structure; x min 298.2635

So Alias keeps the curve's degree and spans along the draft (U) and is linear across (V). The
direction is pull * cos(angle) + (pull x tangent) * sin(angle); Surfcore interpolates the far
edge at the curve's Greville parameters. The remaining 0.0008 in x min is unexplained
(Alias' "3D Rotation" may differ slightly from this direction away from the middle of the curve).
Before 0.18.4 Surfcore fitted 4 spans of degree 3 and its default length was 0.1 instead of 0.01.
