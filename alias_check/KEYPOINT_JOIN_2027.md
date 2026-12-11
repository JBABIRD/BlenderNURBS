# Join Curves and Break Curve at Keypoint (Keypoint Curve Toolbox): Alias 2027.1, 2026-12-11

Read over the Alias MCP; the tools were started with `alias_api.execute("DE_Join")` / `execute("DE_Break")`
and the point clicked in the Persp view (prompts: "Select keypoints or edit points to join at." / "Select
keypoints to break at."). Inputs: lines made over the API (degree 1, one span, knots 0 1), in mm.

## Join Curves

a (60,100,0)-(114.621151,100,0), b (114.621151,100,0)-(150,130,0), the shared point clicked:
- one curve, degree 3 (the lines raised exactly), knots 0 0 0 1 1 1 2 2 2 (Alias' list without the end knots:
  each piece keeps its parameter range, b's after a's, a full knot = C0 at the joint), CVs
  (150,130) (138.20705,120) (126.414101,110) (114.621151,100) (96.414101,100) (78.20705,100) (60,100);
- named b and starting at b's free end; a is gone.
The same with b created first, with both lines ending at the point (result named b, from b's free end) and
with both starting at it (result named a, from a's free end): the result keeps the name of the curve the click
picked and starts at that curve's free end. Which of the two coincident curves the click picks was not
determined.

`AlCurveNode.join` over the API agrees: two degree-1 polylines give a degree-3 curve (full knots at every
corner); cubic + cubic stays cubic with the ranges chained (0..2 then 2..3 for a 2-span and a 1-span piece);
cubic + degree 5 gives degree 5 (the cubic raised).

## Break Curve at Keypoint

That joined curve (from a's free end: (60,100) .. (150,130)) clicked at the joint: two pieces, the first keeps
the name (kj4_a), the second is named kj4_a#2; both degree 3, knots 0 0 0 1 1 1 (each piece starts at 0), CVs
(60,100) (78.20705,100) (96.414101,100) (114.621151,100) and (114.621151,100) (126.414101,110)
(138.20705,120) (150,130).

Surfcore v0.287.0 builds both this way (smoke test "Break Join keypoint").
