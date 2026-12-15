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
match: 4 .. 29 samples, arc-length and chord samples, Chebyshev and mid-point samples, interpolation at any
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
  uneven and close together like Curve Offset's splits (OFFSET_2027.md, rule not found).

Surfcore v0.240.0: Explicit control with these options (surftools._profile_explicit): the profile's degree changed as
above (one-span profiles; several spans: curve_change_degree), the U degree + 3 section fit; more spans by halving
within the position tolerance (Alias' breaks not reproduced). Not compared: several path or profile curves, a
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
The end rows equal the default build's (the profile and the profile turned at the path's end). The knot rule is
not found. Option restored (Rebuild off); objects deleted.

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
