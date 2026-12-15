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

## Check Radius (2026-12-15)

Case 4 built again (plane x 0..100, y 500..700; plate edge (100.5, 500)-(200.5, 700), the far edge at x + 99.5,
rising 9.95; guide a cubic line (100.25, 500)-(150.25, 700)), Gap Check with the defaults, then the Gap Check
Control window (it opens with the locator: Check Radius 10, Samples 10, Flow Control: Modify Range off, Chain Select:
Surfaces on / Guide Curve off, Control Options: Show Min Gap / Show Max Gap on):
- Check Radius 10: Max gap = 18.9 (as on 2026-12-12); 20: Max gap = 37.7; 500 (typed 20 at first, the field
  then showed 500.0000: its upper limit, it seems): the sections cover the whole guide, Max gap = 92.1 at End.
- Samples 20 with Check Radius 10: Max gap 18.9 again (Samples is the number of sections; it does not move the
  cut).

So the pref `mo_gap_check_check_range` 1.0 is this Check Radius in cm (10 mm): the sections are spread only over the
part of the guide where the surfaces lie within the radius of the guide; the rest is left out. Along this guide the
plane's distance grows as 0.25 + 50 t and the plate's as 0.894 of that; the gap reaches 18.9 at t = 0.200 and 37.7 at
t = 0.404 (the distance to the plane 10.25 / 20.45), where "both within the radius" ends at t = 0.195 / 0.395 (gap
18.44 / 36.88). Alias' cut lies about 2 % further out; its exact rule (and the end inset found before) is not found.
Surfcore v0.397.0: Check Radius option (10 mm), the sections over the part within it; 18.44 / 36.88 / 92.68 (smoke
test).
The check also found a core bug: the closest point on the plate stopped near its corner (200.38, 699.75) where the
foot lies on the u = 0 edge (190.45, 679.90): a clamped Newton step in both parameters. v0.397.0's project_uv takes
the 1-D step along the edge once one parameter is clamped (Rust test project_uv_edge); every closest-point query on
untrimmed surfaces (Gap Check, deviation locators, trims, fillets) goes through it.

Not tested: Modify Range, Chain Select, the angle (G1) display, trimmed faces.

## Chain Select (2026-12-15, late)

Built over the API (mm): plane x 0..100, y 0..100; plate in two bilinear pieces joined at y 50 (gch_plate1 edge
x 100.5 for y 0..50, gch_plate2 edge from (100.5, 50) to (101.5, 100)); guide two cubic lines gch_g1 (100.25, 0..50)
and gch_g2 (100.25, 50..100). Gap Check started with alias_api.execute("GapCheck"), top view, clicks:
- Defaults (Gap Check Control: Chain Select Surfaces on, Guide Curve off): a click on the plane (Side A, magenta),
  one click on gch_plate1 drew both plate pieces yellow (Side B: the joined surface chained); the guide click
  offered a list (gch_plate1.U=0, gch_g1, gch_plane.U=1), gch_g1 chosen: Start / End on gch_g1's ends only.
- Guide Curve on (ticked in the Gap Check Control opened by the palette's option box): the same picks put End at
  gch_g2's far end: the guide runs over both joined curves.
No Min / Max gap labels were drawn in the custom top camera view (constant 0.5 mm on the first piece; only a few
short teeth seen when zoomed in). In Alias' Top / Front views the labels showed: defaults Max gap = 0.5 (Min 0.5),
Guide Curve on Max gap = 1.5 / Min gap = 0.5, the same values as Surfcore's.
Surfcore v0.411.0: options Chain Select Surfaces (on; Pick Chain's tolerances) and Guide Curve (off; the curves joined
end to end with the same tangent) as Alias; smoke test (max 0.5 / 1.5 / not 1.5 with Surfaces off).
