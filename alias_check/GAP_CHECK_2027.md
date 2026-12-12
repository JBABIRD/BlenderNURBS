# Gap Check: Alias 2027.1 (Learning Edition), 2026-12-12

Palette Locators > Gap Check, run from the palette with the option defaults (Number of Sections 10, G0 0.01 mm,
G1 0.1 deg, Show Min. / Max. on, Clip off). The geometry was made over the API, in mm.

## Workflow (prompts)

1. "Pick Side A surface(s) or existing Gap Check Locator": the plane was clicked.
2. "Pick Side B surface(s)": the plate was clicked.
3. "Pick Guide Curve": the click lay near both the guide and the plate's edge, so Alias offered both in a list
   (gc_guide, gc_plate.U=0). A surface edge can be the guide too.
4. "Start" and "End" are marked on the guide's ends, and an Accept button appears at the bottom right.
5. Accept: "Gap Check Locator ready. To modify it use the Gap Check Control tool."

## Display

- Side A is drawn magenta and Side B yellow.
- The sections are lines across the gap, spread evenly along the guide, both ends included (10 of them).
  They run roughly across the guide.
- Labels sit at the ends of the guide, with 3 significant digits: "Max gap = 1.5", "Min gap = 0.504".

## Case 1

- Plane: (0,0,0) (100,0,0) (0,100,0) (100,100,0).
- Plate: (100.5,0,0) (200,0,9.95) (101.5,100,0) (201,100,9.95). Its edge runs from x 100.5 to 101.5, and the plate
  rises 1 in 10.
- Guide: a cubic line from (100.25,0,0) to (100.75,100,0).
- Alias: Min gap = 0.5 at Start, Max gap = 1.5 at End.

## Case 2 (strong skew)

- Plane: (0,200,0) (100,200,0) (0,300,0) (100,300,0).
- Plate: (100.5,200,0) (200,200,9.95) (110,300,0) (209.5,300,9.95).
- Guide: a cubic line from (100.25,200,0) to (105,300,0).
- Alias: Min gap = 0.504 at Start, Max gap = 9.96 at End.

Candidate rules, computed:

| Rule | Start | End |
|---|---|---|
| Closest points between the two edges near the guide point (Surfcore v0.105.0) | 0.5 | 9.955 |
| Edge points in the section plane across the guide | 0.5001 | 9.989 (9.980 clamped) |

## Case 3 (20 mm, wide angle)

- Plane: x 0..100, y 400..420.
- Plate: edge from (100.5,400) to (110.5,420), 100 wide, rising 1 in 10.
- Guide: from (100.25,400) to (105.25,420).
- Alias: Min gap = 0.518, Max gap = 9.62.
- Teeth: about perpendicular to Side A's edge; the max tooth slopes down toward B, as with closest points.

## Case 4 (case 3 scaled 10x along, offsets kept)

- Guide: from (100.25,500) to (150.25,700). The gap grows to about 97 mm at the end.
- Alias: only the first part of the guide got teeth. Min gap = 0.531 at Start, Max gap = 18.9 about 40 mm along.
  Nothing near End. So Alias drops sections; maybe this is Check Range 1.0, whose meaning is unknown.

## Fit

Each guide point's closest points on the two faces (Surfcore's rule) fit both ends of each case when the sections
are moved in from the ends by the same amount:

| Case | Inset in the guide's parameter | Inset in mm |
|---|---|---|
| 2 | 0.0006 to 0.0007 | 0.06 to 0.07 |
| 3 | 0.0062 to 0.0066 | 0.13 |

The inset is neither a fixed length nor a fixed fraction, so its rule is not found. Other rules miss at least one
end: section planes across the guide, A then B, B then A.

Surfcore v0.299 gives 0.5 / 9.966 (case 2) and 0.5 / 9.68 (case 3). That is within 0.02 mm at the start and 0.06 mm
at the end. Case 4: Surfcore measures the whole guide, and Alias leaves most of it out.

Not tested: the Gap Check Control tool, Check Range, the angle (G1) display, trimmed faces.
