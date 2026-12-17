# Profile: recorded in Alias 2027.0.1 (2026-11-10)

Units mm. Path (0,-1000,0) (200,-1000,50) (400,-1000,-50) (600,-1000,0); profile
(0,-1000,0) (0,-900,100) (0,-800,100) (0,-700,0); both degree-3 CV curves, 1 span (the Rail
test of RAIL_2027.md moved to y = -1000).

Alias (Surfaces > Swept Surfaces > Profile, defaults: Profile orientation Natural, Frame travel
Radial, Transition type Global, Surface type Multiple surfaces, Chain Select on; pick the
profile set, Done, pick the rail path, Build): surface `profile`, degree 3 x 3, spans 1 x 1, CV box
(0, -1000, -50) .. (600, -700, 142.2564).

Surfcore 0.19.3 (Profile = the profile set swept along the path chain on the path's
rotation-minimizing frame, sections interpolated at the path's Greville parameters, one
surface per profile curve and path curve): degree 3 x 3, spans 1 x 1, box top 141.9975 (the same
as Rail Surface with one rail, which matches Alias' Rail exactly). So Alias' Profile places its
sections differently: a least-squares fit of 6 evenly spaced sections gives 142.2583, close but
not exact. Open: Alias' rule ("Frame travel Radial"); the other orientation and transition
options.

# Alias 2027.1 (2026-12-08): the rule, from CVs read over the API

Profile Control: Profile orientation Natural (/ Rotate to Target / Slide to Target / Guide Curve / Surface Normal /
2nd Rail), Frame travel Radial (/ Parallel), Transition type Global (/ Local / Limited / Linear), Explicit control
off, Rebuild off, Modify range off, Surface type Multiple surfaces, Bezier surfaces off, Short edge tolerance 0.01,
Chain Select on, Create History on. Pick the profile(s), Done, pick the path, Build.

Profile (0,0,0) (0,100,100) (0,200,100) (0,300,0) as above (the path's start), five planar paths in y = 0 (x, z):
1. (0,0) (200,50) (400,-50) (600,0), 1 span (the 2027.0.1 test): middle rows (248.304842, 142.256365) ...
2. (0,0) (150,80) (450,-20) (600,30), 1 span: profile CV 1's row (0,100) (222.595401,165.254424)
   (521.66104,55.119311) (616.74147,128.588656).
3. (0,0) (200,80) (400,80) (600,0), 1 span: (0,100) (223.051359,180.88852) (452.885926,168.954693)
   (668.965517,72.413793).
4. (0,0) (120,60) (300,-40) (480,70) (600,0), 2 spans (knots 0 1 2): (0,100) (183.274476,148.004697)
   (334.878144,45.612687) (515.851452,173.36998) (683.696961,54.724936).
5. (0,0) (100,50) (250,-30) (380,60) (500,-20) (600,10), 3 spans: (0,100) (159.46349,138.842865)
   (300.310012,53.332762) (427.285022,147.226221) (568.643889,59.793228) (617.134117,108.521175).
Every result: degree 3 x 3, the path's knots, **U along the path**, V the profile; the first row is the profile,
the last the profile turned with the path's tangent (exact), y unchanged.

Rule: the exact section at path parameter t is the profile turned with the path's rotation-minimizing frame (in a
plane: by the change of the tangent's angle). Paths of several spans (4, 5): the CV rows interpolate the exact
sections at the path's Greville points (exact, 0.0 mm; this is Surfcore's surface_rail1). One-span paths (1-3):
not that interpolation (0.26 / 1.06 / 0.08 mm off); a least-squares fit of the sections at 6 even steps of the
parameter (0, 0.2 .. 1) with the end rows kept comes within 0.0019 / 0.0052 / 0.0002 mm. Tried without a better
match (until v0.422.0, see "How Alias adds the spans": the end sections are weighted 10, not kept; then it is exact): 4 .. 29 samples, arc-length and chord samples, Chebyshev and mid-point samples, interpolation at any
symmetric pair, refinement + interpolation + Alias' knot removal or L2 back to one span, a degree-5 interpolation
reduced to 3, end-derivative (Hermite) rows. Alias' surfaces lie 0.14 .. 5.6 mm from the exact sweep; Surfcore
follows Alias, not the exact sweep.

Surfcore v0.211.0 (surftools._profile_piece, history rule "ALIAS2027"): one-span paths get the 6-sample fit,
paths of several spans keep surface_rail1; the surface is transposed so that U runs along the path as in Alias.
Profiles built before keep their old shape and orientation. Not compared: non-planar paths, a profile away from the
path's start, chains of several path curves, the other orientation / frame / transition options (not built).

## Frame travel Parallel and a profile away from the path's start (Alias 2027.1, 2026-12-09)

Path 2 above, x-z (0,0) (150,80) (450,-20) (600,30) in y = 0, profile (0,0,0) (0,100,100) (0,200,100) (0,300,0);
`profile` read over the API, then the profile moved through history to (20,50,30) (20,150,130) (20,250,130)
(20,350,30) (the plane x = 20, away from the path's start).
- Frame travel Parallel, profile at the start: CV (i, j) = path CV i + profile CV j exactly (a translational
  surface, 1 x 1 spans, U along the path).
- Parallel, profile moved: row 0 is the profile translated by (-20, 0, -9.28424): the profile is attached at the path
  point where the path crosses its plane (x = 20: t0 = 0.0426751, point (20, 0, 9.28424)), and the sweep still
  covers the whole path: CV (i, j) = path CV i + profile CV j - path(t0), exact.
- Frame travel Radial (default), profile moved: the same anchor; the sections are the profile carried on the path's
  rotation-minimizing frame from t0 (in the plane: turned by the tangent's angle change since t0), so row 0 is the
  profile turned back to the path's start ((-2.226155, 50, 20.595798) ...), exact; the inside rows within 0.006 mm
  of the one-span 6-sample fit (the residual known above).
Not the path point nearest the profile's start (t 0.0562), nor the nearest point between the curves.

Surfcore v0.222.0 (history rule "ALIAS2027B"): option Frame travel Radial / Parallel; the profile is first moved to
the path's start this way (`_profile_anchor`: the crossing with the profile's plane nearest the profile's start;
a non-planar profile, or no crossing: the path point nearest the profile's start, not compared with Alias);
Parallel builds the translational surface (non-rational inputs; rational ones take Radial). Profiles built before
keep rule "ALIAS2027" and their shape. Not built: Profile orientation other than Natural, Transition types,
Explicit control, Rebuild, Modify range.

### Two profiles on one path (Alias 2027.1, 2026-12-09)

Path (0,0,0) (200,0,80) (400,0,80) (600,0,0); profile A (0,0,0) (0,100,100) (0,200,100) (0,300,0) at the start,
profile B (600,0,0) (600,100,60) (600,200,60) (600,300,0) at the end, both picked as the profile set, Radial: Alias
builds two surfaces ("2 picked surfaces"), no transition between them. `profile`: B attached at the path's end
(where the path crosses B's plane) and carried back over the whole path: last row = B, first row (0,0,0)
(-41.37931,100,43.448276) ... = B turned by the tangent change 43.6 deg (exact), as the anchor rule above.
`profile#2`: A is its last row and the path is turned about A (first row (-434.482759,0,-413.793103) ..., 600 mm
from A): not a sweep of A along the path; looks like a quirk of two profile sets. Surfcore joins the picked
profiles into one chain (one profile set); separate profile sets are not built.

## Explicit control (Alias 2027.1, 2026-12-09; data profile_explicit_2027.json)

Explicit control on shows (Length) U degree 5, (Section) V degree 5, Maximum spans 1. Path 2, the profile at its start:
- The profile is raised to V degree exactly (V 5: (0,60,60) (0,120,90) ...); V 2: one span, the middle CV where the
  end tangents meet ((0,150,150)). The edge along the path is the path raised (or, with more spans, split) exactly.
- Maximum spans 1: one span of U degree; the inner rows are a least-squares fit of the exact sections at U degree + 3
  even steps of the path's parameter, end sections kept: U 5 (8 steps) within 0.00023 mm, U 7 (10 steps) within
  7e-6 mm (other step counts 0.15 .. 0.68 mm off). The non-explicit one-span rule (6 steps for degree 3) is the same.
- Maximum spans 2 / 3 / 4 (U 3): breaks 0.324898 / 0.313504 0.324898 / 0.313504 0.324898 0.397295: not halving,
  uneven and close together like Curve Offset's splits: the rule of "How Alias adds the spans".

Surfcore v0.240.0: Explicit control with these options (surftools._profile_explicit): the profile's degree changed as
above (one-span profiles; several spans: curve_change_degree), the U degree + 3 section fit; more spans by halving
within the position tolerance (until v0.422.0; now Alias' breaks). Not compared: several path or profile curves, a
profile away from the path's start with Explicit control, rational inputs (they keep the non-explicit build).

## Modify range (Alias 2027.1, 2026-12-14)

Options: Modify Range > Modify range (off), Profile start 0, Profile end 1 (shown when on; blue arrow pairs on the
path mark them). Profile (5,-360,0) (5,-350,10) (5,-340,10) (5,-330,0) mm at the start of a path in y = -360,
Frame travel Radial, range 0.2 .. 0.7.
1. One-span path, x-z (5,0) (22.5,9.333333) (57.5,-2.333333) (75,3.5) (path 2 above scaled by 70/600, moved 5 in x):
   `profile` degree 3 x 3, 1 x 1 spans, u knots 0.2 .. 0.7. Rows (profile CVs 0 and 1, x z):
   (17.32, 3.388) (21.059765, 12.662382); (28.87, 4.624667) (34.395821, 13.101434); (43.045, 2.536333)
   (48.708212, 10.736904); (55.47, 1.9355) (60.59657, 10.521435). Row 0 is the path's point at t = 0.2 and the
   profile turned with the path's tangent; the path row is the path's piece 0.2 .. 0.7 (exact). The full sweep
   (range off) clipped at 0.2 / 0.7 is 0.48 mm away from these rows: Alias sweeps the piece anew.
2. Two-span path (5,0) (19,7) (40,-4.666667) (61,8.166667) (75,0) (path 4 scaled the same way, knots 0 1 2):
   2 x 1 spans, u knots 0.4 0.4 0.4 1 1.4 1.4 1.4 (so the range is a fraction of the parameter domain). Rows:
   (20.344, 3.453333) (24.992687, 12.30713); (27.4, 3.313333) (33.806483, 11.013522); (37.9, -0.07)
   (43.387573, 8.647883); (48.4, 2.671667) (50.430933, 12.521331); (52.824, 3.423) (55.735431, 12.989795).
Options restored (Modify range off, 0 / 1); the curves and surfaces deleted; the Swept Surfaces group shows Rail
Surface again (clicking its entry started Rail Surface; Pick > Object after).

Surfcore v0.337.0: `_profile_range` (the profile carried to the start on the rotation-minimizing frame, the path
split at the fractions), then the usual rules (one span: the 6-sample fit; several: interpolation at the Greville
points); smoke test "Profile range Alias".

## Rebuild (Alias 2027.1, 2026-12-14; recorded, not built)

Rebuild has no further fields. The one-span path of Modify range case 1 (full range, Radial): `profile` degree 3 x 3,
7 x 1 spans, u knots 0 0.116623 0.316024 0.326529 0.394262 0.70393 0.722266 1 (uneven: a fit within a tolerance, not
the path's knots). Rows (profile CVs 0 and 1, x z; CVs 2 and 3 mirror them in y):
(5, 0) (5, 10); (7.040903, 1.088482) (8.096193, 11.087289); (13.216303, 3.264072) (16.551056, 12.830816);
(20.981611, 3.808292) (25.336701, 12.809613); (27.959518, 3.756255) (32.879016, 12.466206); (37.893022, 3.42775)
(43.388052, 11.783949); (48.579786, 2.223251) (54.097123, 10.581365); (63.519435, 1.591813) (68.165136, 10.425993);
(70.139655, 1.879885) (73.978667, 11.304555); (75, 3.5) (76.674147, 13.358866).
The end rows equal the default build's (the profile and the profile turned at the path's end). The knot rule: see
"How Alias adds the spans". Option restored (Rebuild off); objects deleted.

## Profile Orientation Slide to Target, a curve target (Alias 2027.1, 2026-12-15)
Alias' help (Profile Sweep): "The profile slides along an attached surface until it touches the selected Profile
Target. The profile rotates so that the profile frame remains tangent to the sliding surface." Options after choosing
Slide to Target: Profile target Surface (default, pref mo_profile_target 1) / Curve, Use profile point (off), Touch
line type None. Picks: profile set (Accept), rail path (Accept), "Select surfaces for profile orientation" (the
surface it slides on; Accept), "Select target curves" (Build).

Setup (mm): profile st_prof cubic (3000,0,0)..(3000,0,90) (CVs at z 0/30/60/90); path st_path cubic (3000,0,0) ..
(3600,0,0) (x uniform).
1. Flat plate z = 0 (x 2950..3650, y -100..300), target (3000,40,50) (3200,60,50) (3400,90,50) (3600,100,50):
   surface "profile", bicubic 4 x 4, knots [0,0,0,1,1,1] both ways; rows (x 3000/3200/3400/3600) at y 40/60/90/100,
   z 0/30/60/90: the profile translated in y so it meets the target at z 50 (the rows are the target's CVs, since
   the target's x is linear in its parameter).
2. Curved plate (rows y 0/100/200/300, z 0/0/30/90, i.e. z = y^2 / 1000), target (3000,60,60) (3200,90,70)
   (3400,120,80) (3600,150,90): bicubic 4 x 4:
   (3000 67.4834 4.5540) (3000 63.4707 34.2844) (3000 59.4581 64.0149) (3000 55.4455 93.7453)
   (3200 102.0534 9.1875) (3200 96.0195 38.6476) (3200 89.9856 68.1077) (3200 83.9516 97.5678)
   (3400 137.2197 17.6703) (3400 129.2266 46.6445) (3400 121.2334 75.6187) (3400 113.2402 104.5928)
   (3600 170.7785 29.1653) (3600 161.0818 57.5550) (3600 151.3851 85.9447) (3600 141.6884 114.3344)

Rule (exact): at a path station the profile, held in the frame (path tangent, surface tangent in the normal plane,
surface normal) it has at the start, stands on the sliding surface's section in the path's normal plane at the place
where the target's crossing with that plane lies on it (here: on the line along the surface normal; the end rows
within 5e-5 mm). The sections fitted as Profile's one-span rule: 6 even stations, least squares with the end sections
kept: max 0.0000 mm against Alias (interpolation at the 4 Greville stations: 0.0016 mm). Not compared: a surface
target, Use profile point, a path of several spans (Surfcore: interpolation at the Greville points, as Profile).

Surface target (Profile target Surface, the default), same profile, path and curved plate, the target a wall
y = 80 + (x - 3000) / 20 (bilinear, x 2900..3700, z -50..200); picks profile, path, plate, wall ("Select target
surfaces"). Alias' surface "profile#3", bicubic 4 x 4:
   (3000 80.0000 6.4000) (3000 75.2603 36.0232) (3000 70.5206 65.6464) (3000 65.7809 95.2697)
   (3200 90.0000 8.0000) (3200 84.6826 37.5308) (3200 79.3652 67.0616) (3200 74.0478 96.5924)
   (3400 100.0000 9.9000) (3400 94.1131 39.3223) (3400 88.2261 68.7446) (3400 82.3392 98.1669)
   (3600 110.0000 12.1000) (3600 103.5541 41.3993) (3600 97.1083 70.6987) (3600 90.6624 99.9980)
The profile leans back on the plate, so its foot is the first point to touch the wall: the foot row lies on the wall.
Surfcore (the profile slid from its place at the previous station to the first contact): within 0.00012 mm.

## Profile Orientation Rotate to Target, a curve target (Alias 2027.1, 2026-12-15)
Options: Profile orientation Rotate to Target also shows Profile target (Surface default / Curve) and Use profile
point. Picks: profile (Accept), path (Accept), "Select target curves" (Build); no sliding surface.
Same profile and path (no plate), target rt_target (3000,0,90) (3200,30,80) (3400,60,60) (3600,80,40). Alias'
surface "profile#4", bicubic 4 x 4, knots [0,0,0,1,1,1] both ways:
   (3000 0 0) (3000 0 30) (3000 0 60) (3000 0 90)
   (3200 0 0) (3200 10.2193 30.8671) (3200 20.4386 61.7342) (3200 30.6579 92.6012)
   (3400 0 0) (3400 23.5925 21.9039) (3400 47.1849 43.8077) (3400 70.7774 65.7116)
   (3600 0 0) (3600 26.8328 13.4164) (3600 53.6656 26.8328) (3600 80.4984 40.2492)
Rule: each section is the profile turned about the path until its line meets the target's crossing with the
normal plane (the end row: (80, 40) scaled to the profile's 90 mm); fitted on the path's one span as Profile's
sections (6 even stations, least squares, ends kept): max 0.0006 mm (4 stations 0.31, 5: 0.069, 7: 0.026, 8: 0.038).
Surfcore before (v0.360.0) fitted the tracks to the tolerance (16 spans): same shape, not Alias' layout.

## Profile Orientation Surface Normal, Guide Curve, 2nd Rail (Alias 2027.1, 2026-12-15)
Option windows: Surface Normal shows Frame travel and Transition type (Global); Guide Curve shows Profile scaling
(No Scaling), Frame travel, Transition type; 2nd Rail shows neither scaling nor frame travel. Picks: profile, path,
then "Select surfaces for profile orientation" / "Select target curves" (the guide) / "Select curves for second
rail". Same vertical 90 mm profile at x 3000. All results bicubic 4 x 4, one span as the path.
1. Surface Normal: path sn_path (3000,0,0) (3200,100,0) (3400,200,30) (3600,300,90) lying on the curved plate
   st2_slide (z = y^2 / 1000). Alias "profile#5":
   (3000 0 0) (3000 0 30) (3000 0 60) (3000 0 90)
   (3200 100 0) (3200 93.9195 30.0406) (3200 87.8391 60.0811) (3200 81.7586 90.1217)
   (3400 200 30) (3400 188.2652 58.0031) (3400 176.5305 86.0062) (3400 164.7957 114.0093)
   (3600 300 90) (3600 284.5651 115.7248) (3600 269.1303 141.4496) (3600 253.6954 167.1744)
   Rule: the frame (path tangent, surface normal made square to it) at each station, the profile held in it as at
   the start; sections fitted as Profile's: max 0.0001 mm (Surfcore's tolerance fit before: 11 spans).
2. Guide Curve: path st_path (straight along x), guide gc_guide (3000,0,100) (3200,40,100) (3400,80,80)
   (3600,100,50). Alias "profile#6":
   (3000 0 0) (3000 0 30) (3000 0 60) (3000 0 90)
   (3200 0 0) (3200 12.3668 30.1584) (3200 24.7335 60.3168) (3200 37.1003 90.4752)
   (3400 0 0) (3400 22.9284 21.9218) (3400 45.8568 43.8435) (3400 68.7853 65.7653)
   (3600 0 0) (3600 26.8328 13.4164) (3600 53.6656 26.8328) (3600 80.4984 40.2492)
   Rule: the profile turned toward the guide's crossing with the path's normal plane (the end row points at the
   guide's end (100, 50)); Surfcore's closest point on the guide was 0.32 mm off at the end. Fitted as Profile's:
   max 0.00036 mm.
3. 2nd Rail: path st_path, second rail r2_rail (3000,0,90) (3100,20,90) (3300,50,80) (3600,80,60) (CVs uneven in
   x). Alias "profile#7":
   (3000 0 0) (3000 0 30) (3000 0 60) (3000 0 90)
   (3200 0 0) (3166.6667 6.6667 30) (3133.3333 13.3333 60) (3100 20 90)
   (3400 0 0) (3366.6667 16.6667 26.6667) (3333.3333 33.3333 53.3333) (3300 50 80)
   (3600 0 0) (3600 26.6667 20) (3600 53.3333 40) (3600 80 60)
   Every CV row is the straight line between the path's and the rail's CVs: the profile is carried between the two
   rails at the same parameter, not held in the path's normal plane. Surfcore's two-rail Rail Surface
   (surface_rail2) gives exactly this (within the printed rounding).
4. Profile scaling (Guide Curve, same path and guide; the guide starts 100 mm from the path):
   Proportional Scaling, the straight profile ("profile#8"): every row is 0.9 x the guide's CV (the profile's tip
   on 90/100 of the way to the guide): (3200 0 0) (3200 12 30) (3200 24 60) (3200 36 90); (3400 .. 72 72);
   (3600 0 0) (3600 30 15) (3600 60 30) (3600 90 45). Surfcore exact.
   Nonproportional Scaling, a bowed profile np_prof (3000,0,0) (3000,30,30) (3000,30,60) (3000,0,90) ("profile#9"):
   (3000 0 0) (3000 30 30) (3000 30 60) (3000 0 90)
   (3200 0 0) (3200 42.1584 17.6332) (3200 54.1584 47.6332) (3200 36 90)
   (3400 0 0) (3400 45.9218 1.0716) (3400 69.9218 25.0716) (3400 72 72)
   (3600 0 0) (3600 43.4164 -11.8328) (3600 73.4164 3.1672) (3600 90 45)
   Scaled only toward the guide (the bow keeps its 30 mm): Surfcore within 0.00015 mm (Proportional would be 3.2 mm
   off here).

## Several profile sets, Transition type (Alias 2027.1, 2026-12-15)
Natural orientation; Accept after each profile set (Accept and Done buttons), Done, then the rail path, Build.
Transition type list: Global, Local, Limited, Linear; the window showed Global before it was ever changed, so Alias'
default is Global (pref mo_profile_transition_type 1 is then 1-based, as mo_profile_target 1 = Surface, the first
item). Path st_path (straight, cubic, one span, x 3000..3600). Every result bicubic 4 x 4, one span:
1. Profiles st_prof (90 mm at x 3000), tr_p2 (3300,0,0) (3300,10,15) (3300,10,30) (3300,0,40), tr_p3 (90 mm at
   x 3600), Global ("profile#10"): rows 2 and 3 equal: (3200 0 0) (3200 13.3333 10) (3200 13.3333 20)
   (3200 0 23.3333), (3400 ...) the same; ends the end profiles. Local (changed, Update): the same CVs.
2. tr_p2b the same bowed profile at x 3200, Global ("profile#11"): rows 2 and 3 (.. 0 0) (.. 15 7.5) (.. 15 15)
   (.. 0 15).
3. tr_p2b, and tr_p3b (3600,0,0)..(3600,0,60) at the end, Global ("profile#12"):
   (3200 0 0) (3200 15 9.1667) (3200 15 18.3333) (3200 0 20)
   (3400 0 0) (3400 15 5.8333) (3400 15 11.6667) (3400 0 10)
Rule (exact in all three): every CV is the quadratic in the path's parameter through the three profiles' CVs at
their places (t 0, 1/3 or 1/2, 1), raised to the cubic span (P1 = (Q0 + 2 Q1) / 3, P2 = (2 Q1 + Q2) / 3). With up to
degree + 1 profile sets on a one-span path the transition types cannot differ. Not compared: more sets than that, a
path of several spans (where Global / Local / Limited / Linear should matter), a curved path.

## Transition type on paths of several spans (Alias 2027.1, 2026-12-16)
Natural, Radial, straight cubic paths (CVs at the Greville points, so x is linear in the parameter). In every case the
surface keeps the path's degree and knots and interpolates, at the path's Greville points, sections whose CVs are a
function of the parameter through the profiles' CVs at their places t_i:
- Global: the one polynomial through all profiles (5 sets on 3 spans: 5e-7 mm; 8 uneven sets on 10 spans: 2e-8). With
  many sets it swings wildly (800 mm for 100 mm differences).
- Local: the quadratic spline through the profiles with its knots half way between the inner profiles (interior knots
  (t1 + t2) / 2 .. ; 5 and 8 sets, uneven: 2e-8).
- Linear: straight between neighbours (5 sets: 5e-7).
- Limited: one cubic per gap, no slope at the first and last set; some inner sets have no slope either, the others the
  slope that makes the curvature continuous there. With the right choice every result is exact (1e-7), but the choice
  is open:
  - profiles differing in one CV each (8, 7, 5 uneven, 5 even sets): no slope anywhere.
  - bumps of height 20 50 100 130 60 30 45 90 at t 0 .9 2.3 3.4 5.2 6.1 8 10: no slope at 50, 130, 30.
  - heights 10 25 45 80 95 120 150 160 at the same places: no slope at 25 and 45 (all others free).
  - 5 sets with CV heights (0 0 0) (60 0 100) (10 100 0) (90 100 0) (20 0 0), even: free only at the middle one.
  Zero slope where the shape turns back (130, 30) is plain; 50, 25 and 45 in a growing run are not explained.
5 sets on 3 spans: path x -400 .. 200, profiles at t 0 .75 1.5 2.25 3 (x, 0 100 200 300, z as in the last case); the
results are in dev/smoke_test.py (t_profile_transition_alias).

Surfcore v0.416.0: Global, Local and Linear as Alias; Limited with no slope where the profiles turn back and free
elsewhere, so a growing run differs from Alias' by up to 4 mm of 100 in the first gaps. Before: Global a natural spline,
Local Catmull-Rom, and a skin with its own spans. Not compared: Limited and Linear with 3 or 4 sets on a one-span path
(the same rule is used), sets that do not reach the path's ends, curved paths of several spans with sets.

## A rail curved in space: the Radial frame (Alias 2027.1, 2026-12-16)
Rail (-300,0,0) (-220,60,0) (-90,110,20) (60,60,50) (190,-40,40) (300,-20,0), knots 0 1 1.6 3; profile (-300,0,0)
(-290,-8,30) (-290,-8,60) (-300,0,90). The profile does not travel on the rotation-minimizing frame (that is up to
17.5 mm off): one side of the frame stays square to a fixed direction, the normal of the best-fit plane of 30 points
spaced evenly along the rail's length (found to 0.00014 degree). Frame at t: [T, up x T, T x (up x T)]. Sections at the
Greville points as before: every CV within 0.00009 mm. On a flat rail both frames are the same, so nothing changes there.

## Rebuild (Alias 2027.1, 2026-12-16)
The same part: Alias keeps the rail's knots and adds 0.976462, 1.128608, 1.801692; the surface is the exact sweep
interpolated at the Greville points of those knots (0.00009 mm), yet up to 0.98 mm away from the exact sweep between
them (measured with the tolerance at 0.1 mm). 1.801692 follows from the rule below (1.80166 computed) when the
highest peak, which lies on the profile's end, is passed over for the highest one inside; the other two are not explained.
Surfcore v0.422.0 adds 4 breaks there (one at 1.80098), halving added 8.

## How Alias adds the spans (Alias 2027.1, 2026-12-16; data profile_rebuild_2027.json)
Measured over the API with history: path and profile scaled step by step at a tolerance of 0.1 mm, the knots read at
every scale (7 pairs of path and profile, 225 builds, up to 13 spans). A break once found stays at its place at every larger
scale, so each step adds breaks to the ones before.
- **One span**: degree + 3 even sections, least squares of all CVs with the two end sections weighted 10, the end rows then
  put on the exact ends (the same fit as Curve Offset's). Path 2: 0.0050 mm before, now below 1e-5; Explicit U 5 and U 7:
  5e-7 mm.
- **More spans**: the exact sections interpolated at the Greville points of the knots.
- **A new break**: where the surface is farthest from the exact sweep (nearest distance, over the profile too), one at a time,
  placed so that a Greville point comes to that place (break = degree x u - the neighbouring knots, as in OFFSET_2027.md).
  Explicit control with Maximum spans does the same and stops at that number.
- **The tolerance** is compared with that distance, not with the gap at equal parameters: Alias' recorded Rebuild
  at 0.01 mm is 0.0077 mm away from the exact sweep, at equal parameters 0.0134 mm.

Surfcore v0.422.0 (surftools._refined_sections) against the 225 builds: the same number of spans in 187 (halving, before: 92),
every break within 0.0002 of the path in 87, 33 of them without any inner break (before: 17, none with inner breaks). Path C
agrees throughout, up to 7 spans. Peaks inside the profile go before those on its ends: that rests on one part, the rail
curved in space; without it the flat series gives 189 instead of 187, the space rail 6 added breaks instead of 4 (Alias 3).

Not found: **whether Alias goes to the peak or stays on its sample.** With Alias' own breaks put in one after the other, the
symmetric profile's breaks come 18 times from the peak (within 0.00005, once 0.0003) and 7 times from the sample itself
(u = k / 30 of the path: 0.9, 0.3667, 0.5, 0.8667, 0.7, 0.4, 0.3), up to 0.015 from the peak; 5 more fit neither (another
peak or another order). Neither the distance to the peak, the gain, the sign,
the curvature nor the side tells the two apart; a damped step does not either. Surfcore always takes the peak (on the
profile's end the sample); a later break then differs by up to 0.04 (in a few cases the order changes too). Also open: the
order of breaks from about the 7th on, and peaks on the profile's end on a path curved in space. Surfcore keeps
breaks 0.005 of the path apart; that is its own choice (Alias: 0.0007 once).
### Peak or sample, measured (2026-12-16, data profile_first_break_2027.json)
267 builds over the API, the first break only (its starting surface is known exactly), paths morphed into one another in small
steps. The mechanism, not the whole rule:
- Alias iterates from the sample towards the peak and **stops when the cosine between the distance vector and the tangent is
  at most 1e-6** (largest value at the end 1.04e-6; a sample that meets it already is not moved).
- The iteration is linear: every step leaves the same share q of the way to the peak, smoothly changing with the shape. Near
  the sample it reads off directly: q = 0.70 (path B-C at l 0.2), 0.56 .. 0.39 (D-B, l 0.755 .. 0.805), -0.04 (D-A, 0.091),
  -0.47 (D-A, 0.595). A true Newton step would leave nothing, so Alias' second derivative is off by a little (3e-7 to 7e-5 of
  a^2, but the peak's own curvature is that small too).
- On D-A the share reaches -1 at l = 0.038: the iteration no longer converges, and from there on Alias uses the sample. Just
  above it (0.0388, 0.04) it ends part of the way, as after a fixed number of steps.
- On D-B it falls back to the sample at l = 0.8056 although q is 0.39 there: a second reason, not found (the peak is then 0.0033 from
  the sample, a tenth of a sample step; elsewhere peaks 0.012 away are reached).

Not found: the wrong term, and with it when the iteration fails. Tried: Levenberg-Marquardt in four forms (start 1e-2 .. 1e-8,
factors 2 .. 10): 4 of 21 cases; the sweep's second derivative from finite differences (its 3rd to 6th derivatives, up to
three together): 47 .. 99 % off. Nothing was built from this: Surfcore goes to the peak. For Curve Offset the same mechanism would
explain why a Newton step of 0.42 of a sample is followed twice and 0.393 and 0.406 are not (the share, not the length of the
step, decides); this is a guess, not checked.

## The manipulators (Alias 2027.1, 2026-12-16)
Same rail, after Build. The first click on the rail only frees the new surface, the next one places a manipulator:
always the plain profile (scale 1, 0 degrees), whatever the sweep has there. The frame is the box around the profile's
copy; red square on its far side, two green ones beside, blue corners, the arc through its middle.
- Red scales along the line from the profile's start to its farthest point, seen along the rail (the help says the
  rail's curvature vector; measured on four profiles it is not that), green across it. The profile's part along the rail
  is not scaled. The farthest point is one of a few samples of the profile (its display points, it seems): exact when it
  is the profile's end; on a closed or hooked profile Surfcore takes the true farthest point, about half a degree off.
- The arc turns the profile right-handed about the rail's tangent, after the scales.
- Two manipulators: the copies' CVs are blended (not the angles), through both and through the rail's two ends, which take
  the outer manipulators' copies, by the Transition type as between profile sets. Global, Local, Linear and Limited exact
  (0.001 mm).
- A typed position moves the manipulator on the screen, but Update builds with the place that was clicked. Surfcore uses
  the typed position.

## Rotate to Target with a surface, Touch line type (Alias 2027.1, 2026-12-16)
Profile target offers Surface and Curve only. Touch line type: None (default), Free Curve.
Part: profile (-300,0,0) (-300,45,5) (-300,45,65) (-300,-20,70), rail (-300,0,0) (-100,40,0) (100,40,10) (300,0,20), wall
3 x 3 with CVs (x, y + e + z / 10, z), (x, y) = (-350,40) (-117,90) (117,95) (350,50), (z, e) = (-50,0) (20,6) (90,6)
(160,0). Alias' surface is 3 x 3 with one span; its end sections overlap the wall by 0.009 and 0.013 mm, so it stops
within its 0.01 mm tolerance. Surfcore touches exactly: CVs within 0.095 mm. Before v0.419.0 a profile not square to the
rail was turned as if it were (0.67 mm off here).
Free Curve adds the curve "touch", 3 / 1 span, through the contact points: (-306.3447,54.3547,16.2832)
(-99.8767,93.9995,18.8748) (106.7998,97.9145,21.1917) (311.9003,64.4841,32.7431). Surfcore's is up to 1.6 mm further along
the wall: at 0.01 mm overlap the place of the contact is that vague, and Surfcore's profile is tangent to the wall there.
A profile that can reach the wall only with its tip: Alias builds nothing and says nothing; Surfcore builds it.

## Chains, Single surface, paths of several spans, sets inside the path (Alias 2027.1, 2026-12-17)

All CVs in profile_rest_2027.json; the curves:
P (0,0,0) (0,50,50) (0,100,50) (0,150,0); R1 (0,0,0) (150,0,80) (300,0,80) (400,0,20); R2 (400,0,20) (500,0,-40) (650,0,-60) (800,0,0);
R3 (800,0,0) (900,0,100) (900,0,200) (800,0,300); W (0,0,0) (80,0,60) (250,60,40) (420,120,-30) (560,60,20) (700,0,0), 3 spans;
P2 (0,150,0) (0,200,-50) (0,250,-50) (0,300,0); guide of 8 .. 10 (0,0,150) (250,90,180) (500,150,120) (700,60,150); second rail S of 11
(0,150,0) (250,220,60) (500,260,40) (700,160,0); 12 a flat plate z -100; 13: P, P at x 350 with y, z halved, P at x 700; 14: P at x 100, P at x 300 with
z doubled, path R1; 15: (100,0,0) (120,50,50) (80,100,50) (130,150,0), path R1.

A. Chains
1. Two surfaces, 1 x 1 spans each, u knots 0 1 and 1 2. The second one's first row is the first one's last, exactly.
2. One surface, 2 x 1 spans, knots 0 1 2 (a single inner knot): its rows interpolate the exact sections at the Greville points 0, 1/3, 1, 5/3, 2 of the
   chain, so its edge leaves the path in between: 3.75 mm at t = 0.5 and 1.5 (on the path to 1e-6 at the Greville points).
3. Exactly the same two surfaces as 1.
4. Three surfaces of one span, knots 0 1, 1 2, 2 3: the default surface (4b in the file, 3 x 1 spans) cut at its knots (6e-8 mm), not built anew.
5. The range counts in the chain's PARAMETERS: 0.25 and 0.75 of 0 .. 2 = 0.5 and 1.5: two surfaces, knots 0.5 1 and 1 1.5, ends on R1 at 0.5 and on R2 at 0.5 exactly.
6. The corner is refused: with R2 picked, a click and a Shift+click on R3 both give "One or more curves were not connected end to end" and R3 is not taken. The
   file has P along R2 alone (400 mm away from P, its plane does not cross the path): the first row is P where it stands; the path is carried to it.
7. Chain Select takes both with one click. Two surfaces, one for each profile curve; v knots 0 0.5 and 0.5 1 (the chain's range is 0 .. 1).
B. Path W: 8, 9, 10, 12 have 3 x 1 spans and W's knots 0 1 2 3; 11 (2nd Rail) has 3 x 1 spans with the knots 0 1/3 2/3 1; its edges are W and S exactly (S with
   knots put in at 1/3 and 2/3).
   The menu order is No Scaling, Nonproportional Scaling, Proportional Scaling.
C. 13: Global, Local, Limited and Linear are in the file. Global and Local are identical with three sets. 14: one surface over the whole path, first and last row extrapolated.
D. 15 is in the file.

### The rules behind these numbers, and Surfcore since 2026-12-17 (smoke test "Profile rest Alias": all within 0.0004 mm)

- Guide Curve (8-10): as on the one-span path. Where the guide does not reach the path's normal plane (here at both ends of W), it is continued past its end
  by its own polynomial (exact; its end tangent alone: 1.1 mm off).
- 2nd Rail (11): path and rail get all knots of both. The profile is carried from CV to CV, not between points: at CV i, e = the line from the path's CV to the
  rail's. The profile's parts along e are scaled with the line's length, the parts across keep their size (so always "non-proportional") and turn with
  T = g (C[i] - C[i-1]) + (1 - g) (C[i+1] - C[i]), made square to e; C = the sum of the two CVs, g = the CV's Greville parameter (0 .. 1). Exact (1e-7).
- Profile sets (13, 14): every set starts at its end nearer to the path (the middle set of 13 is turned round), stands where the path crosses its plane, and is
  blended between the sets' parameters in the path's frame by the Transition type. Where the outer sets stand inside the path, its ends count as two more sets, the
  outer ones once more (so Global with two sets inside is the cubic through four). Exact.
- A profile that is not planar (15): its plane for the anchor is the one nearest to its points at 0, 1/3, 2/3 and 1 of its parameter. Exact. Not known for a
  profile of several spans (Surfcore: the same four points).
- Chains, Multiple surfaces (1, 5): the chain's frame goes through; every path curve gets its own fit (6 steps, end sections weighted 10). Then at a joint the
  surface leaves in the exact sweep's direction at as many points of the section as it has CVs, evenly spaced along the section's LENGTH (4 here, v 0.31298 on P):
  the CVs beside the joint move square to that direction. The inner CVs on the piece's other side move back by 0.7388 of it, in all four
  pieces (0.73866 .. 0.73883); least squares over the 6 steps would give 0.7574, over the whole span 0.75: the rule behind this number is not found. Within
  0.0002 mm with 0.7388. Tried: penalties on the direction in the fit itself (any weight; 4 to 12 points even in the parameter), a weight at the other
  steps, differences instead of the derivative, steps even in length, end weights 1 to 1000.
  Known only for cubic path curves of one span, with a path in one plane and a section symmetric in y (no motion along y could show).
  (Replaced by "The joint again" below: the points along the section and the two joints.)
- Single surface (2): the joints become single knots, interpolation at the Greville points. Exact.

Not recorded: chains with the other orientations or several sets (Surfcore: the same steps), Bezier surfaces with a profile of several spans (Surfcore cuts both
ways), 2nd Rail with a profile that does not run from rail to rail (Surfcore: as Rail Surface with two rails).

### The joint again (2026-12-17 night, request curves_13, profile_chain_2027.json)

Five more chains: a section that is not symmetric, one of two spans, three path curves, the path raised to degree 5, Rebuild on.
- The points along the section where the surface leaves the joint in the exact sweep's direction follow Alias' other fits: a profile of
  several spans has them at its Greville points and is interpolated there (the direction is exact at 1/6, 1/2 and 5/6); a one-span profile has
  them at degree + 3 even steps of its parameter, ends included, and the row of CVs is the least-squares fit through the corrected points
  (ends weighted 10, then exact). The old rule (4 points even in the section's length) was right only for the symmetric section it
  was measured on: 0.07 mm off for the other one.
- A piece between two joints: each row of CVs beside a joint follows its own joint, the rows do not act on each other (with 0.7388: 0.35 mm off).
- Path of degree 5: the same; the other rows move by least squares over degree + 3 even steps (0.0011 mm).
- Rebuild on: the same surfaces as off.
Largest difference from Alias: 0.0005 mm, 0.0013 (two spans), 0.0011 (degree 5), 0.0103 beside a joint between two others (the rows move by up to 2.4 mm
there), 0.0004 on curves_9. Still open: 0.7388 for cubic paths (least squares over 6 steps would be 0.7533; for degree 5 the plain least squares fits).

## How near a profile set must be to the path's end (Alias 2027.1, 2026-12-17)

Straight one-span paths, set A (a line, 90 mm) at the start, set B (bowed, 60 mm high) a distance d before the end; Natural, Radial, Global, Short edge tolerance 0.01. Height of the second CV in the four rows along the path:

| path (mm) | knots | d (mm) | rows | surface ends | B is |
|---|---|---|---|---|---|
| 600 | 0 1 | 0.1 | 0 20 40 60 | 0.1 early | at the end |
| 600 | 0 1 | 0.107 | 0 40.003567 60.003567 60 | path's end | inside |
| 600 | 0 1 | 0.115 | 0 40.003834 60.003834 60 | path's end | inside |
| 600 | 0 1 | 0.125 | 0 40.004168 60.004168 60 | path's end | inside |
| 600 | 0 1 | 0.15 | 0 40.005001 60.005001 60 | path's end | inside |
| 600 | 0 1 | 0.2 | 0 40.006669 60.006669 60 | path's end | inside |
| 600 | 0 1 | 0.3 | 0 40.010005 60.010005 60 | path's end | inside |
| 600 | 0 1 | 0.5 | 0 40.016681 60.016681 60 | path's end | inside |
| 600 | 0 1 | 1 | 0 40.033389 60.033389 60 | path's end | inside |
| 600 | 0 10 | 0.05 | 0 20 40 60 | 0.05 early | at the end |
| 600 | 0 10 | 0.115 | 0 40.003834 60.003834 60 | path's end | inside |
| 60 | 0 1 | 0.0115 | 0 20 40 60 | 0.0115 early | at the end |
| 60 | 0 1 | 0.025 | 0 20 40 60 | 0.025 early | at the end |
| 60 | 0 1 | 0.05 | 0 20 40 60 | 0.05 early | at the end |
| 60 | 0 1 | 0.1 | 0 40.033389 60.033389 60 | path's end | inside |

- The limit is a length, **0.1 mm** (between 0.1 and 0.107 on 600 mm, between 0.05 and 0.1 on 60 mm). It is not a part of the path (60 mm: d / L = 0.00083 at the end; 600 mm: 0.00018 inside) nor of the parameter (knots 0 10 the same).
  Exactly 0.1 fell on either side in the two paths, presumably by rounding.
- Inside: the path's end counts as a third set (B once more): the quadratic through A (0), B (1 - d / L) and B (1).
- At the end: two sets, straight between them, and the surface **stops at the set**, it is not carried to the path's end.
- Surfcore's 0.01 mm is too small: a set 0.05 mm before the end gives a surface up to 20 mm away from Alias'.
- Not looked at: whether the 0.1 mm hangs on an option or a construction tolerance; chains.

**At the path's start, and on curved paths: the same 0.1 mm** (07:50, six more). Set A (the line) near the start or set B near the end, square to the path, distance along the path; height of the second CV in the four rows:

| path | set | d (mm) | heights | surface | it is |
|---|---|---|---|---|---|
| straight, 600 | A at the start | 0.05 | 0 20 40 60 | starts at x 0.05 | at the start |
| straight, 600 | A at the start | 0.115 | 0 -0.003834 19.996166 60 | from the path's start | inside |
| C1 | B at the end | 0.09 | 0 20 40 60 | stops at the set (599.913794, 350.025856) | at the end |
| C1 | B at the end | 0.115 | 0 40.003672 60.003672 60 | to the path's end | inside |
| C2 | A at the start | 0.09 | 0 20 40 60 | starts at the set (0.078073, -49.955231) | at the start |
| C2 | A at the start | 0.115 | 0 -0.037732 19.962268 60 | from the path's start | inside |

C1 = (0, 0) (100, 60) (400, 60) (600, 0), C2 = (0, 0) (17, 10) (400, 60) (600, 0) (it starts slowly: 0.09 mm is t 0.00148), cubic, one span, moved up by 350, 550, -50, 150 mm. Inside at the start: A counts once more at the start, the quadratic through
A (0), A (t) and B (1), t = the set's parameter on the path (C2: 0.001883 gives -0.0377, as Alias). At the start / end the surface begins or stops at the set's point, but its
edge on the path is **not** the path's CVs cut there (that would be exact): C1 (0, 350) (99.971708, 409.991610) (399.936951, 409.998311) (599.913794, 350.025856), cut exactly (99.985633, 409.991380) (399.913804, 409.999999) between the same ends;
C2 (0.078073, -49.955231) (17.072104, -40.027378) (400.024506, 10.009013) (600, -50), cut exactly (18.135961, -39.851892) (400.296701, 9.910990). Alias' edge lies up to 0.0009 mm (C1) and 0.0143 mm (C2) off the path; how: next paragraph.

**How the edge gets its CVs** (found offline from the two curved cases): the path is not cut. The set is taken at the path's end but keeps its place in the path's frame there (up to 0.1 mm back along the tangent), and this offset is
interpolated along the path like the profile's CVs (two sets, Global: in full at the set, nothing at the other one), then the usual fit (6 even steps, end sections weighted 10). Both edges come out within 0.0000005 mm (5 or 7 steps: 0.0001 to 0.0025 off).
