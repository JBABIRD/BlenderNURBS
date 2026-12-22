# Angular Deviation (Alias 2027.1, Locators > Deviation > Angular Deviation [AngularDeviation]), 2026-12-22

Recorded in the Learning Edition through the UI (screenshots), geometry made over the API. Two bilinear plates as Surfcore's smoke
check "Angular Deviation", moved 1200 mm along x: plate A x 1200 .. 1300, y 0 .. 100, z 0; plate B across a 10 mm gap, x 1310 .. 1410,
its far edge raised (twisted: z = 0.1 y; tilted: z = 100 tan 10 deg; flat: z = 0). Picked A's edge x = 1300 and B's edge x = 1310, Accept.

Tool: prompt "Select two connected edge sets for angular deviation measurement." Pick the first edge, then the second; an Accept
button appears at the bottom right of the view; the locator is made on Accept. Control window "Angular Deviation Control":
Check Spacing By (Arc Length / # Per Span, default # Per Span), Number Per Span 20 (Arc Length: Distance Between Checks 10.0000),
Show Max. Labels (on), Show Edge Labels (on, greyed while Show Comb is on), Show Comb (on), Chain Select (off), Auto Scale (on),
Comb Scale 1.0000 (greyed while Auto Scale is on); buttons Undo All, Next. All as Surfcore's defaults.

The locator is live: moving B's CVs over the API updated it at once.

Values (all as Surfcore's numbers, only the unit differs):
- twisted (z = 0.1 y): label "max angle=0.09967 rad" (atan 0.1 = 0.0996687 rad = 5.7106 deg), one label, at the end y = 100.
- tilted 10 deg: "max angle=0.17453 rad" twice, at both ends (y = 0 and y = 100): every point has the same angle; Alias labels the
  ends of the run of largest values (or every largest point at the ends: only the two ends were labelled, not the 9 points between).
- flat (tangent): no label; edges and the T circle green.

Drawing:
- The label text is "max angle=<value> rad", radians with 5 decimals, beside an arrow from each surface's side to the point
  (two arrows meet at the point, one from each edge).
- A circle with "T" at the middle of the first edge: yellow when not tangent, green when tangent (Surfcore the same).
- Show Comb: a comb on EACH edge (two combs), teeth parallel, all leaning the same way (toward -x here, plate A's side), length
  growing with the angle, tips joined by a line. Twisted: teeth green, tip line dark; tilted 10 deg: teeth dark, tip lines green.
  Surfcore draws one comb, on the first edge.
- Show Comb off, Show Edge Labels on: a small "T" mark at every check point of the second edge (11 at Arc Length 10 mm), green
  where ... (twisted: all green-cyan; tilted 10 deg: all dark); flat: small crosses instead of T. Surfcore marks only the lowest
  (blue) and highest (red) point.
- Show Max. Labels off: no label (comb unchanged).
- The edges' ends: a small red square at each start point.

Not recorded: Chain Select, edges of trimmed surfaces, the colours' rule for the marks, the exact comb length (Auto Scale).
