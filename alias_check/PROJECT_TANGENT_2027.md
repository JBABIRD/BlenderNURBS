# Project Tangent: recorded in Alias 2027.1 (2026-12-07; UI run, results read over the Alias MCP)

Curve Edit > Project Tangent. Window "Project Tangent Adjustment": Transform Control Tangent (or Curvature),
Region Control (greyed; "4 CVs" after the picks), Tangent Align Normal (or U, V), Reverse button; Tangent
Adjustment Parameter / Scale / Rotation X / Y / Z before the picks, then Scale 1, Rotation 0, Tangent Angle 0;
Tangent Stats (Position, Vector = the end derivative, mm). Buttons Undo All, Next.

Prompts: "Select curve or surface boundary to modify; the pick location is used to resolve multiple
intersections." then "Select first intersecting curve which defines tangent plane or intersecting surface." (a
surface is picked on its edge or isoparm lines, not inside), then "Select a handle to adjust or select another
curve to modify." The result appears at once; only the second CV from the end moves.

Test 1, flat plane z = 0 (degree 1, 100 x 100 mm), cubic Bezier (-20,-30,30) (0,10,40) (25,40,20) (40,60,0) ending
on it: the third CV became (20.790627, 34.387503, 0): the end tangent (15,20,-20) projected into the plane,
(15,20,0), with its length kept (32.0156 mm). Same as Surfcore.

Test 2, surface curved along x only (after the Alias restart): degree 2 x 1, CVs x = 0 / 50 / 100 with
z = 0 / 40 / 0, y = 0 / 100; cubic (-20,-30,59.2) (0,10,69.2) (25,40,39.2) (40,60,19.2) ending on it at u = 0.4.
Alias: third CV (24.086013, 32.336636, 16.653762), i.e. the tangent (15,20,-20) projected into the tangent plane
at the end, length kept (32.015621; normal component 8e-8). Same as Surfcore.

Test 3, doubly curved degree 2 x 2 Bezier, CVs (50i, 50j, Z[i][j]), Z = [[0,10,0],[20,40,10],[0,30,20]] mm, the
cubic (-20,-30,47.664) (0,10,57.664) (25,40,37.664) (40,60,17.664) ending on it at (u, v) = (0.4, 0.6): three
runs gave three different results, none in the tangent plane at the end; they are not usable. Tangent Angle was
84.4998 in the window: a click had landed on the tool's angle handle (the green arc that appears once the
surface is picked), and the value is REMEMBERED by the tool (Undo All and a new start keep it). The last run
also showed Tangent Stats Position (0, 100, 0), a surface corner, not the curve end. Tangent Angle set back to 0
afterwards. Still to measure, on a fresh start with the window open and all handles at 0: a doubly curved
surface.

Window fields after the picks: Scale, Rotation, Tangent Angle, and the Reverse button; what each does was not
measured.

An earlier attempt was cut short: deleting a test curve over the API while the tool still held it crashed Alias
(Emergency Save; the stage was saved and reopened).

## Doubly curved surface and the options (Alias 2027.1, 2026-12-08; UI run, CVs read over the API)

Test 3's surface and curve built again over the API, translated by (220, -560, 0) mm (`pt3_srf`, `pt3_crv`; the
numbers below are moved back). Clicks found with `AlWindow.map_to_world_space` (three rays give the pinhole; screen
pixel = (x, 1555 - y) for the maximised Persp window). Fresh start from the option box: Scale 1, Rotation 0,
Tangent Angle 0; picks: the curve near its end, then the surface's v = 1 edge. Tangent Stats Position
(260, -500, 17.664): the curve end.

Results (third CV; the end (40, 60, 17.664) and the first two CVs stay unless said):
- Default: (26.037187, 31.191216, 17.489133). The end tangent keeps its length (32.0146 of 32.0156) and lies in a
  plane whose normal is 0.45 deg from the exact one at the end (it is the exact normal at (u, v) = (0.408, 0.610),
  not at (0.4, 0.6)): Alias' frame at the end is approximate (perhaps from the display tessellation; this would also
  explain the scattered runs of 2026-12-07). Surfcore (exact plane): 0.25 mm off.
- Scale 1.5: (19.055781, 16.786824, 17.4017): the tangent exactly 1.5 times as long.
- Rotation 30: (41.969024, 28.214963, 20.945936): turned by 30.000 deg, length kept, right-handed about an axis 1 deg
  from the exact normal Su x Sv.
- Tangent Angle 10 / 20 / 45: (27.115973, 31.18323, 12.564314) / (28.177277, 32.050827, 7.712655) /
  (30.546376, 37.814372, -3.146558): a right-handed turn by the angle about the surface's **U direction** (the fitted
  axis is 0.33 deg from Su; the tangent here runs mostly along V, so the angle between old and new tangent is only
  9.04 / 18.07 / 40.56 deg), lifting the forward tangent (end minus third CV) towards Su x Sv; the length shrinks by
  0.12 / 0.24 / 0.50 % (not explained).
- Transform Control Curvature: the CV before (index 1) moves from (0, 10, 57.664) to (13.170155, 4.386854,
  6.762657), 2.4 deg off the normal direction; the curve's normal curvature at the end is then -0.006703 / mm against
  the surface's -0.006387 in that direction (4.9 % more; also at the shifted frame). Rule not found.
- Tangent Align U: (8.60802, 60.052055, 11.380874): forward tangent along +Su (1.1 deg off), length kept.
  Tangent Align V: (39.997959, 91.883247, 14.766536): forward tangent along **-Sv**, although the old tangent ran
  along +Sv (so the sign is not "nearest to the old tangent"); length kept.
- Choosing Tangent Align Normal again (after V) lays the tangent along the surface normal (+n, length kept: third CV
  (46.829857, 57.15923, -13.484391)); Reverse flips it (-n: (33.170143, 62.84077, 48.812391)) and back. The tool's
  starting state is the in-plane projection although the list shows Normal. Reverse did not change Align V's result.

Surfcore v0.186.0: Tangent Angle turns about the U direction as measured (before: lifted towards the normal on the
curve's side, which here had the opposite sign). Scale, Rotation and Align U already agreed. Left as before (one
case is not enough to settle the signs): Align V, Normal / Reverse, Curvature. Smoke test "Project Tangent Alias
options" (directions within 1.2 deg, which covers Alias' frame offset; measured 0.45 / 0.08 / 0.38 deg).

### Second case: the curve mirrored in v (2026-12-08)

Same surface, the curve's CVs set over the API to (-20, 150, 47.664) (0, 110, 57.664) (25, 80, 37.664) (40, 60,
17.664) (it now arrives along -V), picked near its end and the surface on its u = 0 edge. Third CV:
- Default: (24.54439, 87.647863, 13.231088): 2.6 deg off the exact tangent plane this time (case 1: 0.45 deg), so
  Alias' end frame depends on the run (perhaps on the pick: a loose intersection started there). Surfcore's exact
  projection is 1.4 mm away.
- Align U: (8.75558, 60.0005, 10.829006): forward tangent +Su (0.02 deg).
- Align V: (39.646564, 91.955187, 16.37094): forward tangent -Sv (3 deg, the frame again).
Together with case 1 (old tangent along +Sv, Align V also gave -Sv): Align U and V use a fixed sign, the forward
end tangent (end minus third CV) along +U and -V, whichever way the curve arrives.

Surfcore v0.187.0: Align U / V as that rule (before: the sign nearest the old tangent, which gave +V in case 1).
Smoke test "Project Tangent Alias options" includes both alignments of case 1.

### Curvature on a singly curved surface (2026-12-08)

Surface z = 80 u (1 - u), x = 100 u, y = 100 v (degree 2 x 1; the smoke test's), translated by (220, -560, 0);
curve (-20, -30, 59.2) (0, 10, 69.2) (25, 40, 39.2) (40, 60, 19.2), picked near its end, the surface on its v = 0
edge. Default: third CV (24.086013, 32.336636, 16.653762), exactly in the tangent plane (the frame is exact here),
length kept. Transform Control Curvature: the second CV moves from (0, 10, 69.2) to (10.858938, 9.343943,
8.459311): perpendicular to the end tangent (component along it 1e-7 mm), -61.693433 mm along the normal (Surfcore:
-61.693434, which gives the surface's normal curvature exactly) and -1.303 mm along n x t. The curve's normal
curvature at the end is -0.00390360 / mm, the surface's -0.00390360 (ratio 1.0000). So Curvature = G2 normal
curvature, as Surfcore; the small sideways part (geodesic curvature 0.00139 -> 0.00054) is not explained. The 5 %
of the doubly curved case comes from Alias' approximate frame there. Switching back to Tangent restores the CV.

## Two intersecting curves (2026-12-13, Alias 2027.1)

Curves made over the API (mm): cubic (20,-400,30) (30,-380,30) (45,-365,15) (60,-350,0); line L1 (30,-350,0) -
(90,-350,0), line L2 (60,-390,0) - (60,-310,0). Curve Edit > Project Tangent: the curve near its end, L1 ("Select
first intersecting curve which defines tangent plane or intersecting surface."), L2 ("Select second intersecting
curve which completes tangent plane definition."). Third CV read over the API (the others stay):

| case | Normal | Align U | Align V |
|---|---|---|---|
| L1 +x, L2 +y | (41.62883, -368.37117, 0) | (34.01924, -350, 0) | (60, -375.98076, 0) |
| L1 -x, L2 -y (lines reversed) | - | (34.01924, -350, 0) | (60, -324.01924, 0) |
| same, L1 / L2 picked on their other halves | - | same | same |
| mirrored curve (100,-400,30) (90,-380,30) (75,-365,15) (60,-350,0), lines reversed | (78.37117, -368.37117, 0) | (85.98076, -350, 0) | (60, -324.01924, 0) |

Normal: the end tangent (15, 15, -15) projected into z = 0, length kept (25.98 mm). Align U: along L1 with the
sense of the old tangent (not L1's direction, not the pick point). Align V: the end tangent along L2 as it runs.
The tool window opened with ProjectTangent/option after the picks; Tangent Align set back to Normal.

Surfcore v0.340.0: Tangent Align Normal (along) = Alias' Normal chosen again (the forward tangent along +Su x Sv,
length kept), Reverse turns it round and leaves Align U / V (as measured above in case 1); the starting state stays
the in-plane projection (Alias' list shows Normal there too). Smoke test "Project Tangent Alias options": Alias' third
CVs within 0.004 deg (Normal, Normal + Reverse) and Align V + Reverse equal to Align V.
