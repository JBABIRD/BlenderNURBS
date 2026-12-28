# New Sketch Curve (Alias 2027.1, 2026-12-16)

`DE_CurveSketch`, prompt "Sketch a curve."; drag with the left button. Options (New Sketch Curve Options): Curve Degree 1 / 2 / 3 /
5 / 7 (3), Tolerance 3.0, Maximum Spans 2, Pivot Position Origin / Curve Center / First CV (default) / Bounding Box Center / Last CV.

Strokes driven with the mouse, one point every 30 ms, Top view (0.874 mm per pixel), curves read over the API; the same stroke
gives the same curve each time.

## Pivot Position
Quarter-circle stroke, CVs (-480.953,-128.716) (-345.134,-138.966) (-255.238,-247.211) (-223.239,-313.175) (-218.749,-390.920), knot 0.5448014:
- Curve Center: pivot (-295.19373, -205.27646): half way along the curve's length.
- Bounding Box Center: (-349.85081, -259.81764).
- Rotate and scale pivot are the same point. The default, First CV, and Origin / Last CV were not read (taken by name).
New CV Curve, New Edit Point Curve and Blend Curve have the same option in Alias' preferences (mo_newcrv_cvs_pivot, _eps_pivot, _blend_pivot).

## The fit
| stroke (points) | options | result |
|---|---|---|
| 2 or 3 points | default | no curve |
| 4 points | default | 1 span, interpolates the points at chord-length parameters (0.01 mm, the sampling used) |
| 5 points (zigzag) | default | 1 span, 1.07 mm off; parameters of the nearest points 0.174 0.368 0.706 (chord 0.301 0.487 0.740) |
| 6, 7, 8 points | default | 2 spans, 30 / 65 / 77 mm off; knot 0.559 / 0.503 / 0.541 |
| quarter circle (31) | default | 2 spans, 1.8 mm off, knot 0.5448 |
| S (41) | default | 2 spans, 5.7 mm off, knot 0.5514 |
| three waves (61) | default | 2 spans, 84 mm off, knot 0.5 |
| quarter circle, S, waves | Maximum Spans 8 | 4, 6, 8 spans; some knots half way between their neighbours |
| all | Tolerance 500, 1 span | no curve: the tolerance also seems to thin the stroke |

Tried and ruled out: least squares at chord-length, centripetal or uniform parameters (also weighted, or thinned by the tolerance), with
Newton or nearest-point corrections of the parameters from the chord start (passes 16 mm beside the 5-point curve), least squares for any parameters
(5 points: 0.09 mm off at best with the default options, 0.87 mm with Tolerance 50 and one span). Not followed further: the iteration is Alias' own.

As Alias since 2026-12-16: no curve from 2 or 3 points, 4 points interpolated at chord-length parameters (smoke test "Sketch").
Surfcore fitted longer strokes by least squares with the fewest uniform spans within the tolerance until v0.433; now: the end of this file.

### The raw strokes tried offline (2026-12-16 night, `sketch_2027.json`)
- Stroke E (5 points, one span): the differences stroke point - curve at the points' chord-length parameters are exact multiples (1e-5) of
  one vector, so the fit is linear in the points at chord-length parameters, keeps the ends and reproduces cubics. It is not plain least
  squares: as weighted least squares the three inner points would count 0.8137 : 1 : 0.7936.
- Quarter circle (31 points, one span): 1.65 mm from plain least squares at chord-length parameters, nearer to the stroke in the middle, farther
  near the ends. The weights of stroke E as a function of the parameter (0.41 + 0.59 x 4u(1-u)) do not give it.
- Stroke B, one span: not from chord-length parameters (340 mm off), so the parameters were changed there.
- Ruled out on both one-span strokes: least squares over every symmetric choice of the 31 points, weights by the chords' lengths, a dense
  fit of the interpolating spline (not-a-knot, natural, pchip, Akima) or of the polyline, repeated nearest-point parameters (moves the other way).
- Largest distance of a stroke point from the curve, Alias / Surfcore (defaults): A 118 / 40 mm, B 66 / 47, C 5.0 / 2.9, D 15 / 18, E 104 / 0.1 (2.4 mm
  per pixel). Surfcore's curve mostly stays nearer to the stroke; Alias' stays smoother on zigzags.

## Raw data (2026-12-16, night)
`sketch_2027.json`: five strokes (A - E, 5 to 31 points, in mm) with the resulting degree, knots and CVs, defaults and Tolerance 0.5 - 30, Maximum Spans 1 - 8,
Curve Degree 1 and 5 (19 cases), for a fit to be tried without Alias. Stroke B: Tolerance 0.5, 1 and 10 give the same curve, 3 and 5 another, 30 a third;
Maximum Spans 3, 4 and 8 the same three spans, the knot added half way between the 2-span knot and the end.

## Found offline on the 21 fits (2026-12-17)
- **One span:** least squares of all four CVs at chord-length parameters, the end CVs free too, and only then the end CVs put on the stroke's ends. Stroke E: the CVs to 7e-5 mm.
- **The tolerance thins the stroke first.** Quarter circle C, one span: of all 32768 symmetric choices of its 31 points exactly one gives Alias' CVs, to 4e-5 mm (the next misses by 0.004): points
  0 1 5 7 10 12 14 16 18 20 23 25 29 30. One rule keeps just these, with any limit from 2.40 to 3.05 mm, so with the Tolerance of 3: going along the stroke, point i stays when the step i .. i+1 leaves the
  direction of the step after the last point kept by more than the tolerance (measured square to that direction). With Tolerance 500 fewer than 4 points stay: no curve, as recorded.
  Checked on one thinned stroke only; on the others (tolerances 0.5 to 30) the rule drops nothing, so they do not test it. Also possible on this stroke: a limit on the angle between 3.7 and 4.8 degrees.
- **Spans = points left / 3, rounded down, Maximum Spans at most:** right in all 21 (5 points 1; 6 and 7 points 2; 9 points 3, also with Maximum Spans 4 and 8; 14 points 4, also with 8), and in the table above for 4 to 8 points.
- **Open: two and more spans, and stroke B with one span.** Ruled out:
  - Fit Curve's fitter on the stroke as polyline, on the interpolating spline or on the one-span fit (stages A, B, blocks; 1 and 2 spans): 16 mm (C, one span) to some 100 mm off.
  - D (6 points, 5 CVs) is not the least-squares fit of its 6 points for any increasing parameters found by a search from many starts, ends free or fixed, knot as recorded, at 0.5 or free (best: the normal equations miss by 1.5 to 4 mm);
    degree 5 (7 points, 7 CVs) does not pass through the points, as every least-squares fit at different parameters would.
  - B, one span: no choice of its points and no weights at chord-length parameters; not on the way of Newton, Gauss-Newton or nearest-point corrections (steps times 0.25 to 3, starts from lengths to the power 0 to 2 and Foley's) nor their end.
  - Smooth strokes are changed too: C with 2 spans is 5 mm off the stroke where the least-squares fit is 0.4 mm off; C and D have nearly the same knot (0.5448, 0.5442), and all curves of two and more spans run about twice as fast at
    the ends as in the middle.
Surfcore since v0.434.0: the thinning, the number of spans and the one-span fit; two and more spans by least squares with uniform knots as before.
Over the 21 fits: spans as Alias 14 before, 21 now; largest distance from Alias' curve, mean 53 before, 44 mm now (the strokes are about 1.1 m long); two curves exact (before none).

## Dense strokes (2026-12-17, `sketch_dense_2027.json`)
- Half circle of radius 100 in 1 mm and in 5 mm steps: 2 spans, knot exactly 0.5, CVs within 0.07 mm of each other. Plain least squares of all points at chord-length parameters (Surfcore): CVs within 0.5 mm of Alias', the stroke at most 1 mm from Alias' curve.
- S of 300 x 40 mm in 2 mm steps, point-symmetric: Alias' result is not symmetric (knot 0.4897832) and up to 3.02 mm off the stroke; its second and third CV lie 14 and 24 mm from the least squares fit's. Steps shorter than the tolerance do not empty the stroke, so the thinning found
  on 40 mm steps is not the whole rule.
- Ruled out on the S: seven ways to thin the stroke (strip, step, cone, next point, chord, distance, Douglas-Peucker) at 3, 1.5 and 0.3 mm with chord-length parameters, ends kept or free: all 23 to 26 mm off. Closest-point passes from the chord start
  (1 to 400) move away from Alias' curve. Against the arc length its parameters run ahead by up to 0.035 in the first half, so they were changed by something else. Open.

## The knots of 2 and more spans, found (2026-12-24, offline from the recordings above)

Alias does not fit by least squares there. It picks spans + degree points X of the stroke (ends included) as control polygon, and:

- **Knots, exact** (1e-8, no constants): w_0 = 0, w_i = w_(i-1) + sqrt|X_i - X_(i-1)|, scaled to 0..1; each inner knot is the mean of `degree` consecutive inner w. Picks
  (by trying every subset): D 0 2 3 4 5; A 0 2 3 5 6; B with tolerance 3 and 5 0 2 4 6 8, with 0.5, 1 and 10 0 2 5 6 8; C 0 10 18 25 30, 3 spans also 5, 4 spans also 5 and 14; A with degree 1
  0 3 6; the dense stroke s2 0 34 60 128 156 (6e-8, one hit in 600,000). Not so in h1, h5, B with tolerance 30, A with degree 5: the knot is 0.5 there;
  B with 3, 4, 8 spans: the knot of 2 spans and halves after it. Probably too few points were left and spans were halved.
- **CVs, close, not exact:** the CVs start at X; again and again each inner CV moves by a share of (nearest place on the stroke - point of the curve nearest to the CV). Every move
  recorded on the zigzags is square to one leg of the stroke (4e-6). Share 0.5, ten times: within 0.7 to 8 mm of Alias' CVs on 600 mm strokes (before: 65 to 325 mm), but 42 mm on C and
  nothing for degree 1.
- **Which points it picks: not found.** Leaving out points near the chord of their neighbours, with a limit that grows from pass to pass, gives 7 of 8 sets with tuned numbers and the wrong
  ones on dense strokes.

Not built: with the points picked wrongly the curve gets worse on dense strokes, the usual case by hand (h1 0.26 -> 10 mm, h5 0.21 -> 8, s2 2 -> 6).
What would tell: 5 points at degree 2 with 2 spans (two inner CVs only); one 9-point zigzag at tolerances 0.5 to 30 in mixed order.

## Some 560 more strokes (2026-12-25, `sketch_spans_2027.json`: the last 95)

- **Number of spans, found:** go along the stroke; a point counts when the next one lies more than about 2.5 x Tolerance beside the line of the first step after the last point counted (2.5 to 2.7
  fit alike). Points counted (ends included) / 3, rounded down, Maximum Spans at most. 116 of 119 recorded fits (the rule of 2026-12-17: 94). **Built in v0.470.0.**
- **Which points are kept, short strokes (6 to 14 points, 439 cases):** 432 right with passes over the list in which every second inner point is tested and dropped when its height over the
  chord of its two neighbours is below a limit: first at about 29 x Tolerance (1.05^69) until nothing changes, used if degree + 1 points stay, else all points again from Tolerance; then the limit grows
  by 5 % per pass until spans + degree points are left. Fewer left than wanted: the longest spans are halved.
- **Longer strokes: not that rule.** Of 47 strokes of 8 to 45 points (degree 1, where the knots name the points directly) it gives 17. The kept points are not always among those counted for the spans.
  No single way of thinning (nine tried, each at every limit) gives more than 18 of the 47.
- **Not built, on purpose:** with that rule and the CVs' moves of 2026-12-24 the curve is no nearer to Alias' than the least-squares fit: where it gives a curve, mean 19 mm against 17 on strokes as drawn by hand
  (6 strokes), 77 against 74 on rough ones (21).

## The fit, found (2026-12-28, offline from the recordings above; built: `sketchfit.py`)

**Every limit counts in one length u = Tolerance x the size of a screen pixel in mm** (2.4150943 in the 21 fits and the 95 strokes, 0.272094 in the dense ones). In these units the constants are round numbers,
and the dense strokes follow the same rule as the coarse ones. So a stroke is thinned by what the hand did on the screen, whatever the zoom. Only these two zooms were recorded then; a third one (0.567322) follows below.

1. **Thinning** (corrected with the blind strokes, below). A point costs the largest distance, from the line through its two neighbours, of all the stroke's points between these, those gone before too. The cheapest goes first, of equal ones
   (within 0.001 of the limit) the first, until none costs less than 0.5 u. T = what is left.
2. **Spans** = points of T / 3, rounded down, Maximum Spans at most: 115 of the 117 strokes the rule takes.
3. **First CVs X**, spans + degree wanted. A sweep looks at every second inner point and drops it when it lies nearer to its neighbours' line than the limit. Three sweeps over T with 12 u; when degree + 1 or more
   stay, on from there, else again from T with the limit u. The limit grows by 5 % a sweep until no more than wanted are left.
4. **Knots** as found on 2026-12-24 (square roots of the distances of X, means of `degree` inner values).
5. **CVs moved,** four times, all at once: from the place of the curve nearest to the CV to the nearest place of the thinned stroke, 0.58 of the way, divided by the CV's basis value there.
6. **Least squares** at the nearest places of the curve, up to 12 rounds, stopped when the largest distance grows; only when T has at least n + 7 (up to 4 CVs: 2 n) points (n = number of CVs).
7. One span: least squares at chord-length parameters; when that is more than u off and T is long enough, steps 3 to 6.
8. Fewer X than wanted, and only as long as the curve is more than u off T (third blind test): the knot span with the largest sum of squared distances from T is halved, a CV put in the middle of its longest hull leg, three moves (until the blind test: the longest span).
9. Before steps 3 to 6: least squares of T at chord-length parameters with uniform knots is the curve where T has at least 9 points a span and it stays within u of T (a description, see the second blind test).

State before the blind test. Distance of the curves from Alias' (70 strokes with recorded CVs; before = v0.489.0, least squares at uniform knots; `python dev/test_sketchfit.py --list`):

| | strokes | largest distance, mean | mean distance | within 0.05 mm | farther off than before |
|---|---|---|---|---|---|
| Alias' default options (degree 3, tolerance 3, 2 spans) | 15 | 44.98 -> 0.05 mm | 16.57 -> 0.02 | 1 -> 12 | none |
| other options | 55 | 47.34 -> 17.62 | 17.80 -> 6.03 | 0 -> 27 | 8 |

**How far to trust it.** The steps were found with all strokes in view, so there is no stroke that is new to the whole rule. Only the constants could be tested by halves: chosen from 405 sets on a random half of
the strokes (A, B, C kept together with their variants) and tried on the other, 200 times: 56.0 % within 0.05 mm on the half they were chosen on, 53.4 % on the other. A growth of 3 % does as well as 5 % (39 of 70 both).

**Open:**
- **Step 8, halved spans** (27 strokes, all with other options): only one of them within 0.05 mm, most a few mm off, the worst 190. Six of the eight strokes that are farther off than before are of this kind (strokes 9, 25, 37, 38, 44, 46).
- The other two, stroke 16 and B with tolerance 30: Alias picks other points.
- **Half circles** (h1, h5): Alias takes least squares with the knot 0.5 there, the steps above would be 2.8 and 5.8 mm off (mean 1.1 and 2.5). Surfcore leaves strokes that turn more than 135 degrees to one side only to its older fit
  (0.05 mm mean distance). That limit is Surfcore's own and rests on these two strokes.
- Where the rule leaves too few points (a stroke nearly straight), the older fit is used too.

With a simulated mouse (`dev/events_sketch_curve.py`, orthographic view): stroke B drawn pixel by pixel in Alias' zoom gives Alias' CVs within 0.0002 mm; the same way of the mouse zoomed in ten times gives the same curve ten times smaller.
Whether Alias does that at a zoom of its own is concluded from the two recorded zooms, and perspective views were not recorded.

Dense strokes as by hand, made up (399 random ones, 150 to 900 pixels long, steps of 2 to 12 pixels with 0.4 pixels of jitter, 2 to 8 spans; no Alias result to compare): the curve lies 2.6 pixels off the stroke in the median (least squares 5.8), in 95 of 100
within 48 (47); on 27 of them it is more than twice as far off as least squares and over 10 pixels. Alias' recorded curves leave the stroke too (A by 118 mm = 49 pixels), but whether it does so on just these is not known. Worth recording: ten slow, dense strokes with two or three bends.

## Blind test and what it corrected (2026-12-28, `sketch_blind_2027.json`)

Twelve dense strokes (227 to 393 points, a third zoom of 0.567322 mm per pixel, orthographic view) recorded after the rule above was built. Largest distance of the curves in mm; "blind" is the rule as it was, "now" the corrected one.
The corrections were found with these strokes in view: **"now" is no blind result.**

| stroke | least squares | blind | now | inner knots, Alias / now |
|---|---|---|---|---|
| S wide | 14.15 | 1.02 | 1.02 | 0.4888 / same |
| three bends | 24.78 | 18.50 | 0.000 | 0.4997 / same |
| gentle sweep | 0.79 | 0.90 | 0.53 | 0.4936 / 0.5 |
| nearly straight | 0.56 | 0.27 | 0.38 | none (1 span) / 0.4975 |
| half circle | 0.38 | 0.89 | 0.000 | 0.5 / same |
| hook | 7.46 | 31.41 | 0.000 | 0.4952 / same |
| down | 19.61 | 0.000 | 0.000 | 0.4921 / same |
| shallow S | 3.66 | 0.12 | 0.007 | 0.5082 / same |
| S, tolerance 1 | 9.27 | 0.11 | 0.11 | 0.4507 / same |
| three bends, tolerance 1 | 27.16 | 0.22 | 0.003 | 0.5098 / same |
| three bends, 4 spans | 8.25 | 6.55 | 0.000 | 0.3227 0.4913 0.6849 / same |
| S, 4 spans | 5.28 | 5.70 | 2.74 | 0.3593 0.4609 0.5624 / same |

**The points Alias picks**, read from its knots (all choices out of T tried; the knots agree within 1.2e-7): S wide 0 85 124 265 328; three bends 0 89 208 303 381; gentle sweep 0 66 115 180 247; hook 0 93 182 304 360; down 0 88 162 204 312;
shallow S 0 57 140 192 248; S tolerance 1 0 58 96 236 319; three bends tolerance 1 0 80 182 307 356; three bends 4 spans 0 52 93 224 262 355 392; S 4 spans 0 46 101 150 218 291 (three spans, the middle one halved).

**The fault was the thinning, not the sweeps.** The old rule measured only the point itself; on a dense stroke the points gone before lie farther off. With all of them counted, steps 3 and 4 give Alias' points on 9 of the 10 strokes (6 before).
About 505 forms and settings of the thinning were tried on the ten strokes and 117 older ones together (70 by their knots, 47 by the points kept at degree 1), so one that fits by luck is possible; for this one speak that it adds
no number that had to be tuned (the margin for equal costs works from 1e-5 to 2e-3 u; the limit 0.5 u is the old one, 0.49 and 0.51 are both worse) and that the older strokes do not suffer (105 of 117 right with it, 104 without; where a span was halved only the knots before that count).
Without the margin S wide and S 4 spans get other points: strokes on whole pixels have many equal costs.

**Halved spans** (step 8): Alias does not halve the longest span (stroke 46: 0.5, then 0.25, then 0.375). The largest sum of squared distances gives Alias' knots on 17 of 26 strokes of this kind (the longest 13). About 2000 settings (16 measures) were
tried; the best had 18, so the exact measure is not found.

**Half circles**: three of three (h1, h5, half circle) are least squares of T, CVs within 0.0002, 0.0002 and 0.021 mm. The limit of 135 degrees used here was wrong (second blind test).

All 72 older curves: 41 within 0.05 mm (39 of 70 before, h1 and h5 now follow the rule), largest distance 13.85 -> 12.31 mm in the mean, farther off than least squares 8 -> 4 (B tolerance 30, strokes 16, 25, 44).

**Open:**
- Gentle sweep: Alias starts again from T there (step 3, second branch), our three sweeps leave four points and go on. A fourth sweep would give Alias' points, but then strokes 7 and 8 and four of degree 1 get wrong ones. One stroke is not enough for a rule.
- Nearly straight: 1 span in Alias, 2 here. The only recorded stroke that stays within 1.2 u of a straight line.
- Knots right, CVs not quite: S wide 1.02 mm, S tolerance 1 0.11 mm, also strokes 1, 4, 22, 35, 40. The twelve rounds and their stop hold (16 of 25 curves with CVs within 0.02 mm, three bends stopped after 4, with 4 spans after 8);
  the difference comes from the four moves (step 5) or their input. Ten ways to find the nearest place and 120 variants of the moves changed nothing.

**No fall back to least squares.** A guard for curves that leave the stroke much farther than least squares does was measured on the 79 curves of two and more spans: Alias itself is more than twice as far off as least squares on 12 of them, Surfcore on 11.
Falling back over 2 times takes 10 of 11 strokes farther from Alias (0.71 -> 10.66 u in the mean), over 3 times 6 of 7. The hook was a wrong pick, not a case for a guard.

## Second blind test (2026-12-28, `sketch_blind2_2027.json`)

Sixteen more dense strokes (0.5673 and 1.23 mm per pixel) and the smoke check's S twice (2.42 mm per pixel; not blind). Largest distance of the curves in mm: "blind" is the rule as corrected after the first set, before these were looked at;
"now" was changed with them in view and is **no blind result**. Blind, the inner knots were Alias' on 13 of the 16.

| stroke | least squares of the whole stroke | blind | now |
|---|---|---|---|
| nearly straight 1 | 0.31 | 0.16 | 0.16 |
| nearly straight 2 | 2.29 | 0.71 | 0.000 |
| nearly straight 3 | 0.41 | 1.33 | 0.000 |
| sweep up | 3.76 | 0.000 | 0.000 |
| sweep flat | 1.58 | 0.000 | 0.000 |
| sweep back | 7.23 | 0.06 | 0.06 |
| sweep steep | 3.47 | 0.09 | 0.09 |
| hook 2 | 11.81 | 0.08 | 0.08 |
| three bends 2 | 17.43 | 0.03 | 0.03 |
| half circle 2 (turned 20 degrees) | 14.18 | 14.33 | 0.000 |
| three quarter turn | 56.80 | 57.35 | 0.000 |
| S 2 | 48.73 | 0.000 | 0.000 |
| long S | 24.68 | 0.000 | 0.000 |
| four bends, 4 spans | 38.51 | 2.18 | 2.18 |
| wave, 5 spans | 23.37 | 0.000 | 0.000 |
| bow and hook, 6 spans | 13.39 | 0.003 | 0.003 |
| check S, every pixel (not blind) | 22.11 | 19.89 | 0.000 |
| check S, 2 mm steps (not blind) | 10.92 | 13.41 | 0.000 |

**When Alias takes least squares** (step 9). Four recorded curves are least squares of T with uniform knots: h1, h5, half circle, nearly straight 3. Neither the turn nor level ends set them apart. Two numbers do:

| | points of T | least squares off T |
|---|---|---|
| least squares in Alias: nearly straight 3, half circle, h5, h1 | 18, 20, 25, 26 | 0.75, 0.87, 0.93, 0.93 u |
| the rule, too far off: gentle sweep, half circle 2 | 23, 25 | 1.18, 1.32 u |
| the rule, too few points: nearly straight 1, C, check S | 16, 14, 10 | 0.87, 0.09, 0.69 u |

All have 5 CVs and 2 spans. The limit of one u is the tolerance itself. The limit in points lies between 17 and 18 for 2 spans; for more spans nothing is recorded that would show it (no recorded curve of 3 and more spans has over 4.7 points a span
and holds the tolerance), so the narrowest form tried is used: 9 points a span. 3.5 points a CV or 2 n + 7 would separate the recordings as well. On the 146 strokes of two and more spans it takes these four and no other.
**It describes the recordings; Alias' own condition may be another.**

**When the curve is refitted** (step 6). With 5 CVs Alias does it from 12 points of T on (stroke 6), not with 10 or 11 (check S, nearly straight 2); with 6 from 12 to 14, with 7 from 14, with 8 at 15: n + 7. The "or 2 n" of the first version was wrong for 5 CVs.
Only for 3 and 4 CVs (A degree 1 with 7 points, B spans 1 with 9) it has to begin earlier; one recording each.

**Open:**
- **Half circles drawn small** (since recorded: "check half circle", third blind test, Alias does it too): 83 pixels wide only 10 points stay, so no least squares; the curve then lies 1.5 to 2.6 u off the stroke (10 to 19 mm at 2.415 mm per pixel; least squares 0.1 to 0.4 u). Alias' check S, with as many points, is 2.0 and
  3.0 u off.
- Four bends, 4 spans: Alias keeps point 322 where our T has 318 (0 104 196 322 442 485 gives its knots within 1.2e-7, no other choice near it within 1e-5). A detail of the thinning; the margin for equal costs does not change it.
- Hook 2, sweep back, three bends 2: knots right, 0.03 to 0.08 mm left. Nearly straight 1 and sweep steep (a halved span): 0.16 and 0.09 mm.
- From the first set: S wide 1.02, gentle sweep 0.53, nearly straight 0.38 (1 span in Alias), S with 4 spans 2.74, S tolerance 1 0.11 mm.

## Third blind test (2026-12-28, `sketch_blind3_2027.json`)

Twelve orthographic strokes (one at two zooms) and the smoke check's half circle twice (not blind) at 0.312 and 2.415 mm per pixel, four strokes of which Alias makes no curve, and three in the Perspective window.
Largest distance of the curves in mm: "blind" is the rule before these strokes were looked at; "now" was changed with them in view and is **no blind result**.

| stroke | blind | now |
|---|---|---|
| half circle, 150 pixels | 7.00 | 0.10 |
| quarter circle | 4.85 | 0.010 |
| small hook | 1.46 | 1.46 |
| small bow, at 2.415 / 0.312 mm per pixel | 0.18 / 0.023 | same |
| half circle turned, 500 pixels | 0.021 | same |
| three bends, 4 spans | 0.035 | same |
| S, 4 spans | 0.011 | same |
| small S; spiral bow, 4 spans; late bend; shallow S; arch | 0.000 | 0.000 |
| check half circle, 1 mm / 5 mm steps (not blind) | 0.38 / 0.000 | same |
| perspective S | 16.19 | 0.000 |
| perspective bow | 5.10 | 0.000 |
| perspective three bends | 311.5 | 11.25 |

**When Alias takes one span** (step 8). Quarter circle and half circle of 150 pixels have T for four spans, but the sweeps leave four points, and the curve of these four, moved as in step 5, is only 0.70 and 0.54 u off T: it is kept, refitted (step 6),
and no span is halved (the CVs are still 0.63 and 0.67 mm from Alias', mostly along the curve). It is not the least-squares curve of T (3.2 and 5.7 mm off Alias'). In all other recordings where a span is halved the curve is still over u off after the moves (1.20 u at least; measured before the refit, which often brings it under u: stroke 47 0.68).
One exception, stroke 13: the rule stops at 3 spans, Alias has 4; its curve is not met before the last halving either. Nothing else changed: spans as Alias on 161 of 164 strokes (159 before).
"Nearly straight" of the first set (1 span in Alias) is another case: our sweeps leave five points there, Alias' curve is that of four (0, 41, 118, 228; found by trying all; within 0.03 mm of its CVs after three or four moves and one or two refits). E has T for one span only.

**Perspective.** The stroke lies on the construction plane. Thinned on the screen (1.5 pixels at tolerance 3; the points Alias picks are in T for all limits between 0.7 and 1.55), then everything on the plane in mm: picks, knots, moves, the 12 refits.
Alias' points: S 0 87 175 247 269, bow 0 55 87 137 180, three bends 0 95 192 280 340 (knots within 2e-9). S and bow end exactly at the twelfth refit. Thinned on the plane at a mean pixel size nothing fits.

*The limit of the picking.* With u in mm (tolerance x size of a pixel) these ranges give Alias' points: S from 10.9, bow 11.55 to 19.15, three bends from 5.15. In pixels in place of 3: S from 3.76, bow 5.14 to 7.86, three bends from 1.3. The sizes tried for 3 pixels, in mm (S, bow, three bends):
way on the plane over way on the screen 7.6, 6.3, 9.6; chord over chord 6.5, 6.1, 7.5; middle 7.4, 5.8, 9.1; mean 7.5, 6.4, 9.4; largest step 10.6, 9.4, 14.1; the largest size of a pixel in any direction 12.7, 9.8, 17.2; a pixel at the point looked at
6.2 (width) or 10.8 (as if the angle of view were the height's). None is large enough for the bow. So Surfcore took twice the first one (1.83 to 3.05 times would do; 2.5 times since the fourth set, below): **a description, not Alias' rule** (the rule: "The size of a pixel in perspective", at the end). In orthographic views the factor is 1 (12 u is sharp there).
Another reading: with the plain size the bow gives Alias' points when the sweeps start again from T (step 3, second branch), as on "gentle sweep"; the S does not.

Drawn with a simulated mouse in Blender with Alias' camera the bow's CVs lie 3.4 mm from Alias' (a pixel is 2 to 3 mm there, the ends lie 2.2 mm off).

**No curve.** Four strokes nearly straight (55 to 126 points, 100 to 400 pixels; three points left in T) give no curve in Alias. Surfcore makes one with its own fit: a difference on purpose (a curve is more use than none).

**Open:**
- The size of a pixel Alias uses for the picking in perspective (above; two more views in the fourth set; found since, see the end of this file).
- Perspective three bends 11.2 mm (3 to 5 mm per pixel): points and knot right; closest at the fourth refit, where the rule stops as well. As with S wide the rest arises before the refits.
- Small hook 1.46 and the check's half circle 0.38 mm (0.6 and 0.16 pixels): a halved span; where Alias puts the new CV there is not found.

## Fourth blind test: two more perspective views (2026-12-28, `sketch_blind4_2027.json`)

View A near with a wide angle (75 degrees), view B flat (the camera 450 mm over the plane, 44 degrees). Largest distance of the curves in mm; "blind" is the rule with the factor 2, "now" (factor 2.5) was changed with the strokes in view and is **no blind result**.

| stroke | Alias' knot | blind | now |
|---|---|---|---|
| A, S | 0.5 | 17.43 | same |
| A, bow | 0.5 | 4.71 | same |
| A, three bends | 0.5656 | 0.67 | same |
| A, half circle | 0.5 | 11.06 | 0.95 |
| A, bow, tolerance 1 | 0.5313 | 0.27 | same |
| B, S | 0.5 | 95.48 | same |
| B, bow | 0.5821 | 0.001 | same |
| B, three bends | 0.4507 | 8.27 | same |
| B, almost round | 0.4740 | 0.000 | same |

**What Alias most likely did where the knot is 0.5.** A bow: least squares over T with the uniform knot (0.000 mm). The three others: the sweeps leave four points and the span is halved, as in orthographic views. With these points and the best of the three legs for the new CV the curves are
0.10 mm (A S; points 0 110 196 303), 0.95 (A half circle; 0 85 169 246) and 3.34 (B S; 0 190 243 285) from Alias'. In all three the sweeps give these points for some limit; the leg was chosen with Alias' curve in view.
Thinning on the screen at half the tolerance gives a T from which this works on all 12 perspective strokes; with 0.35, 0.7 or 1.0 times the tolerance nearly none.

**The size of a pixel (mm) that each stroke allows**, u = tolerance x this size, the distances measured on the plane:

| view | strokes | all of them |
|---|---|---|
| third set | S from 3.67, bow 3.85 to 6.40, three bends from 1.73 | 3.85 to 6.40 |
| A | S from 4.63, bow from 4.72 (least squares; four points alone from 2.18), three bends 2.83 to 14.5, half circle from 4.16, bow at tolerance 1 1.27 to 5.08 | 4.72 to 5.08 |
| B | S 1.95 to 2.70, bow 1.60 to 6.02, three bends from 1.98, almost round 1.48 to 15.2 | 1.98 to 2.70 |

So one size for each view explains every decision in it, the least squares of A bow too. No single size fits all three views. A pixel at the point looked at is 2.07, 1.32 and 1.08 mm: 1.9 to 3.1, 3.6 to 3.9 and 1.8 to 2.5 times that.

*Tried and not in all ranges:* 89 sizes taken from the stroke (a pixel at its start, end, middle, nearest and farthest point, mean, median; along x, y, the stroke, in the largest and smallest direction, by area; its box, chord, length; its depth with and without the lens),
each with a free factor; best: the pixel at the stroke's nearest depth, 22 % short. And 305 sizes taken from the view (at the point looked at, at 45 places of the window, along the axes of space, with and without the plane's tilt, the camera's height and distance).
Two of these fit, with 5 and 8 % to spare: the pixel at the point looked at over the squared cosine of the camera's elevation (x 1.95), and the distance times the squared pixel angle (x 5580). With three ranges and 305 forms one or two fit by chance; the first grows without limit for a view from above. Neither is built.
Heights measured on the screen in pixels do not give the points of B S and B almost round at any limit, and leave no common limit for the others (A S from 2.58, B bow up to 2.05 times the tolerance).

**Built:** only the factor of the mean pixel, 2 to 2.5: it gives Alias' points on nine strokes from 2.19 to 2.97 (A half circle needs 2.19). A S would need 3.56, B S 1.06 at most; A bow is least squares at 3.46 times the mean pixel's u, which Surfcore does not take (one stroke; a limit for it would be fitted to that stroke).

**Which leg gets the new CV (proposal; decided in the fifth blind set, below).** Step 7 puts it in the middle of the span's longest leg. The leg nearest to the point of the stroke that lies farthest from the curve in that span fits better: of 21 recorded cases with one halving (3 in perspective, one stroke recorded at three settings)
it is the right leg in 18, the longest leg in 15. Three other forms were tried (nearest by parameter 18, between the CVs' places on the curve 18, by the knots' means 16). It is wrong on B S, S 4 spans (3.10 for 2.74 mm) and nearly straight 3 (not used there).
Over the 117 orthographic curves: 13 nearer (stroke 44: 99.5 to 8.3 mm, degree 5: 46.6 to 3.1, stroke 14: 16.2 to 1.7), 6 farther (stroke 42: 55 to 69, stroke 9: 16.5 to 19.0, stroke 46: 4.6 to 7.5, stroke 37: 1.8 to 3.1, S 4 spans, stroke 41 by 0.003), mean of the largest distances 7.65 to 5.45 mm.

## The size of a pixel in perspective, found (2026-12-28, `sketch_size_2027.json`)

**Alias takes for one pixel: distance from the eye to the point looked at x tan(angle of view) / height of the window in pixels**, wherever the stroke lies on the plane. (The true size at the point looked at is
2 x distance x tan(angle / 2) / width.) u = tolerance x this size; every limit in mm of the steps above (picks, least squares within u, halving) uses it. Only the thinning is done on the screen, at half the tolerance in pixels.

*The experiment.* One zigzag of 8 points, drawn in 16 to 44 sizes in steps of 1 to 10 % (angle 100: 16 %). Alias' knot is near 0.53 only while the size s (mm a unit) lies in a window of 0.533 to 0.645 x tolerance x pixel, measured in the orthographic view at tolerance 6 and 10.52.
Then one thing changed at a time, the camera straight above the plane, 3000 mm away (there every place of the window has the same true size, 0.46 to 2.08 mm):

| view | true size of a pixel | formula | s / (3 x formula) with the knot near 0.53 |
|---|---|---|---|
| angle 20 | 0.461 | 0.826 | 0.534 to 0.621 |
| angle 44 | 1.055 | 2.191 | 0.563 to 0.618 |
| angle 75 | 2.004 | 8.469 | 0.531 to 0.640 |
| angle 44, looks at a point half as far away (the same picture) | 1.055 | 1.096 | 0.548 to 0.638 |
| angle 44, looks at a point twice as far away (the same picture) | 1.055 | 4.383 | 0.535 to 0.635 |
| angle 44, window 1597 x 1322 in place of 2297 x 1322 | 1.307 | 2.191 | 0.542 to 0.642 |
| angle 44, window 2297 x 992 | 1.055 | 2.920 | 0.540 to 0.644 |
| angle 100 (tangent below zero) | 2.075 | - | no curve from any of 16 strokes |

Two rows show the same picture on the screen and get limits four times apart, so the point looked at counts, not the stroke's place. Angle 75 against the orthographic view with the same u (tolerance 10.52): of five changes of the knot along 30 sizes three came at the same size, two one step of 1.3 % apart. The formula was read off the angles 20, 44 and 75 and then met the distances and windows without a change. In a window narrower than 1.4035 x its height (Alias' film, 0.4 x 0.285 inch) the angle of view goes over that width, not over the window's.

*The twelve older strokes* (elevations 8 to 43 degrees), nothing fitted to them: Alias' knot on 11 of 12 (the factor of the fourth set: 9). The size is 4.29 mm for the third set (allowed 3.85 to 6.40), 2.25 for view B (1.98 to 2.70) and 5.56 for view A, where the bow at tolerance 1 allows 5.08 at most:
the one stroke that is still wrong. Of the two formulas that fitted by chance in the fourth set the one with the elevation is refuted (a view from above would have no limit).

**Built:** `sketchfit.perspective_size`; Blender's view distance is the distance to the point looked at, the angle of view comes from the view's own projection. Differences on purpose: from 90 degrees on (Alias: no curve) plain least squares of the thinned stroke; through a camera, which has no
point it looks at, the depth of the stroke's middle; in a view stretched by Set Non Proportional View (not in Alias) twice the mean pixel.
**What this means for the user:** as in Alias the same stroke gives another curve when the view turns about a nearer or farther point, or when the window has another height.

## Fifth blind set (2026-12-28, `sketch_blind5_2027.json`)

*Perspective:* three new views (30, 60 and 50 degrees; looking at a point 400 mm above, 300 mm below and on the plane), 15 strokes through random points, the first five of each view that lie on the plane; the rule was committed before. Largest distance of the curves in mm. "Blind" is that rule;
"now" has the leg chosen as below (that choice was not blind for these strokes).

| stroke | least squares | blind | now | | stroke | least squares | blind | now |
|---|---|---|---|---|---|---|---|---|
| C 1 | 63.3 | 0.000 | same | | D 4 | 18.3 | 17.41 | 0.000 |
| C 2 | 86.7 | 77.85 | same | | D 5 | 36.4 | 4.20 | same |
| C 3 | 29.8 | 0.000 | same | | E 1 | 92.1 | 0.000 | same |
| C 4 | 34.1 | 0.23 | same | | E 2 | 53.3 | 29.53 | 0.91 |
| C 5 | 23.2 | 1.43 | same | | E 3 | 144.5 | 0.28 | same |
| D 1 | 49.3 | 0.10 | same | | E 4 | 15.9 | 0.000 | same |
| D 2 | 24.7 | 15.42 | 0.44 | | E 5 | 19.2 | 0.14 | same |
| D 3 | 10.8 | 0.000 | same | | | | | |

Alias' knot on 14 of 15 (not D 5). Within 1 mm: blind 9, now 12, least squares none.

*Which leg gets the new CV* (orthographic, tolerance 3, 2 spans, strokes that need one halving by our rule):
- First 24. The longest leg against the leg nearest to the farthest point of the thinned stroke: on the 16 strokes where they differ the second is nearer to Alias on 14; within 1.2 mm 11 against none. On the 8 where they agree 3 are within 1 mm.
- Looked at afterwards: taking the farthest point of the **whole** stroke, not of the thinned one, gives the right leg on 27 of 29 (these and the perspective ones; 310 forms tried, two alike best). As with the thinning, the points gone before count.
- So 16 more strokes were recorded for it, blind: whole stroke within 1.6 mm on 12, thinned stroke on 7, longest leg on none. On the 10 where whole and thinned differ: 6 whole, 1 thinned, 3 neither. **Built: the whole stroke's farthest point** (`sketchfit._leg`).

Over the 117 older orthographic curves (not blind) the largest distance goes from 12.30 to 8.71 mm in the mean of the first 72; 12 strokes nearer by more than 0.1 mm, 5 farther (stroke 42 55 to 69, stroke 9 16.5 to 19.0, stroke 46 4.6 to 7.5, stroke 37 1.8 to 3.1, S 4 spans 2.74 to 3.10, all with other options than the default).

**Open:**
- C 2 (a hairpin, 78 mm), perspective three bends (11.2), view B three bends (8.3): Alias' points and knot, but other CVs after the moves. View B S (50 mm), ortho 38, late 269 and late 502 (50 to 108 mm): none of the three legs. In all 7 of the 55 strokes of this set are more than 10 mm off.
- D 5: other points picked.
- Few, far apart points (the zigzag): Alias goes to and fro between two sets of points as the size grows by some percent (the ladder at tolerance 6), our rule does not. So the sweeps are not quite Alias' there. Not followed up: it would change orthographic results.
- The span that is halved with 3 and more spans: the whole stroke in place of the thinned one gives 41 against 40 of 51 strokes; no reason to change it.
- Tolerances other than 3 in perspective: one stroke only (wrong). Angles between 75 and 90 degrees, near and far clipping: not recorded.

## One measure for all that follows a halving (2026-12-28, offline from the recordings above; built: `sketchfit.py`)

The user wanted the remaining differences improved. Three lines of this section were corrected by later recordings: see "Worse after a halving". Each step was given Alias' value in turn until the curve came out to the last digit. 16 of the 184 strokes were put aside before that. "Same CVs" below: every CV within 0.02 u, u = tolerance x size of a pixel.

**The measure:** the distances of the curve's places (12 a CV) from the **thinned** stroke. Until now the stroke's points were measured from the curve. All of this goes by it:

| step | rule | evidence |
|---|---|---|
| which span is halved, which hull leg gets the new CV | the span of the farthest place, and its leg nearest to that place | 51 of 51 strokes whose leg is certain (before: 48) |
| the hull is smoothed first: every inner CV 1 / 26 of the way to the middle of its neighbours, once | when the largest distance is over 4 u | plain up to 3.99, smoothed from 4.04 |
| a CV is not moved in a round | when its place lies farther from the stroke than 10 x the root mean square before the halving (**corrected later:** 9.63 x the largest distance) | moved up to 9.55, refused from 10.22 |
| no least squares at the end | when a CV was refused in the last round (**corrected later:** not a rule of its own) | ortho 38, late 269 |

Four more steps:
- The foot of a move is taken on the line of the nearest leg, also beyond the leg's ends; of two equally near legs the first (76 to 91 of the 168 strokes not put aside, none lost).
- After a halving the least-squares curve is kept only if its largest distance is smaller than before (kept up to 0.966 of it, refused from 1.003; **corrected later:** the largest distance of the first fit counts). Without a halving it is always kept.
- If fewer points are picked than wanted but the tolerance holds, three more moves follow (two strokes only, half circle 150 px and quarter circle: both have Alias' CVs with it, neither without).
- Equal costs in the thinning are told on whole screen pixels, so the tool passes the screen points in orthographic views too.

**Result** (largest distance of the curves):

| strokes | same CVs before | now | over 1.1 mm before | now | over 10 mm before | now |
|---|---|---|---|---|---|---|
| all 184 | 76 | 149 | 43 | 16 | 19 | 9 |
| 40 orthographic with a halved span | 3 | 34 | 12 | 2 | 6 | 1 |
| 27 in perspective | 10 | 21 | 7 | 4 | 4 | 2 |
| the 16 put aside | 2 | 11 | 4 | 2 | 2 | 1 |

None of the 76 is lost. The 16 are not a clean blind test: they come from sets the older rule was built on, and two of them (ortho 5, late 118) were looked at while the foot and the smoothing were sought. Some 160 forms were tried, 112 of them for the order of equal points; what is built was taken for exact agreement, not for a better mean.

Farther off than before are seven strokes, none with default options: with Maximum Spans 4 to 30 stroke 14 (1.7 to 4.1 mm), 25 (118 to 265), 28 (59 to 76), 37 (3.1 to 3.5), 38 (1.05 to 1.14) and four bends (2.2 to 19.8), and the bow in view A at tolerance 1 (10.2 to 10.8).

**Open:**
- *Equally cheap points in the thinning.* On whole pixels many points cost exactly the same, and which goes first can change the curve: ortho 19 by 13.7 mm, view B three bends 8.3, four bends 19.8. In 42 of the strokes not put aside this decides. "The first" is right in 31; the best of 112 ways to round (formula, single or double precision, first or last, origin) in 34; a true rule would give 42. With another order 15 more of all strokes have Alias' CVs. It may be nothing but rounding in Alias (it is: see "Equally cheap points").
- *Not explained:* view B S (49 mm; the new CV on the next leg gives 3 u), ortho 2 (5.5 mm, the same), view C 5 (1.4 mm), sweep back (0.1 mm).
- *Other points picked:* B tol 30, bow at tolerance 1, gentle sweep (0.5 mm), strokes 16, 25, 28, 37, 42 with many spans. The strokes of few, far apart points belong here and were not followed up.

**To record next** (done, sections below; `notes/sketch13_phase2.json`, with the rule's curves written down before): 20 orthographic strokes with a halved span, 8 in two new perspective views, 8 more there at tolerances 1, 6 and 10, 8 halved twice and more (Maximum Spans 5), 3 with a largest distance of 3.85 to 4.15 u and 2 with a refused move. Then, to isolate a step:
1. Ortho 19 and four bends, drawn at five places of the window (moved by 0 / 0, 1 / 0, 0 / 1, 37 / 0, -53 / 29 pixels). If Alias' own curve changes, the order of equal points is rounding and cannot be matched; if not, it is a rule.
2. View B S, ortho 2 and view C 5, drawn again with only the points our thinning leaves. The same curve as before: the thinning is right and the fault comes later.
3. Ortho 2 with the tolerance in steps of 5 % around the size where the halving starts, to see the curve just before and just after it.

## Sixth blind set (2026-12-28, `sketch_blind6_2027.json`)

49 strokes, recorded after the rule (commit ba21d2b) and its curves (commit dd3a878) were committed. As they came:

| strokes | same CVs | largest distance of the curves |
|---|---|---|
| orthographic, one halving | 17 of 20 | 7.2 mm |
| perspective, two new views, tolerance 3 | 5 of 8 | 223 mm |
| perspective, tolerance 1, 6, 10 | 6 of 8 | 312 mm |
| Maximum Spans 5 | 3 of 8 | 1.6 mm |
| largest distance near 4 u | 2 of 3 | 2.4 mm |
| a refused move | 1 of 2 | 135 mm |
| all | **34 of 49** | |

Alias' knots in all but one (perspective, tolerance 10: persp tol 7510). The large ones have one cause: the halving left the curve worse than it was.

## Equally cheap points: rounding inside Alias (2026-12-28, `sketch_rules_2027.json`, groups "place" and "nudged")

Six strokes were drawn at up to five places of the window, mirrored, with x and y swapped, and backwards. The place, the mirror and the swap change nothing. Backwards, four of them (ortho 19, 7047, 7071, small bow) keep the other one of two equally cheap points, although both cost exactly the same on whole pixels.

One formula says which: cost = |v - (v . w') w'| with w' = w x (1 / |w|), in 64 bit, compared exactly, the first of equal ones. w = the line of the two neighbours, v = the point from the earlier neighbour. The order comes from the last digit of the division, not from the geometry.
- 50 of 52 deciding pairs (the next best of about 140 forms: 38 of 52; 386 forms of queues and heaps: no better than chance).
- Test: 97 strokes with one point moved by a pixel, its answers written down before the recording was read: **97 of 97** right; "the first of equal ones" 2 of 97.

**Built** (`sketchfit.cost`, commit b0af370). It is Alias' rounding, not geometry, and it decides nothing but which of equally cheap points goes first. No free number.
- *The same on every computer:* every product, sum, quotient and root is rounded on its own, in Python's own arithmetic and one plain numpy step at a time. No matrix product, einsum, norm, hypot or `sum()`: those may join two steps into one rounding (fused multiply-add, usual on Apple's arm64) or correct it. `dev/test_sketchfit.py` compares 4000 made-up points with exact fractions rounded step by step: 0 differ; joined steps would change 1144. (Not run on a Mac: run that test there to be sure.)
- *Scale and place:* it works on the stroke's whole screen pixels, as Alias does, so the scene's unit scale and the place in space or in the window play no part. All recorded strokes in metres and 12 m away: the same curve to 1e-9 of the tolerance. The smoke test draws five of them elsewhere in the window and 48 m away.
- A stroke given in space only (from a script, or in a view set with Set Non Proportional View) has no whole pixels: there costs within 0.1 % count as equal and the first goes, as before.
- Strokes with Alias' CVs: 230 -> 256 of the 281 of all sets up to the seventh blind one, 8 -> 46 of the 46 drawn at several places. One is lost: check S, 2 mm steps (0.1 mm off).

## Worse after a halving (2026-12-28, `sketch_rules_2027.json`; built: `sketchfit.py`, commit 468ea7f)

Everything after a halving goes by one number: `before`, the largest distance of the curve's places from the thinned stroke just before that halving.

| step | rule | the recordings leave open | evidence |
|---|---|---|---|
| a CV is not moved in a round | when its whole move (the step divided by the CV's share) is over 9.63 x `before` | 9.600 to 9.656 | 166 of 166 decisions; next best of 264 measures 164 |
| moves after the next halving | 6 instead of 3 when this one left the curve over 1.2 x as far off | 1.183 to 1.21 | |
| no further halving | when this one left it over 1.5 x as far off | 1.49 to 1.52 | needed by 15 strokes, wrong for none |
| least squares at the end | kept only when the first fit's largest distance is below `before` | - | 121 of 121 strokes; next best of 178 measures 115 |

Refuted by strokes drawn for it, and not built: least squares dropped by how much the halving made worse (9209, 9249, 9079 against 9095, 9472, 9598); an own rule for more than five CVs (10 of 14 wrong); a refused CV that stays refused; 9.65 x the root mean square; no least squares after a refused move.

**Result**, strokes with Alias' CVs (within 0.02 u), older code (ba21d2b) -> this one:

| strokes | number | before | now |
|---|---|---|---|
| all sets before the sixth | 184 | 149 | 152 |
| sixth blind set (used to find the rule) | 49 | 34 | 41 |
| strokes drawn to find the rule | 72 | - | 63 |
| **seventh blind set (after the code was frozen)** | 48 | 36 | **37** |

No stroke lost its CVs. Farther off than before are four, all with other options than the default: view A bow at tolerance 1 (10.2 mm in the older rule, 10.8, now 23.3) and, with Maximum Spans 3, 9095 (0.3 -> 0.5 mm), 11009 (3.0 -> 44.4) and 10256 (1.9 -> 30.9).

## Seventh blind set (2026-12-28, `sketch_blind7_2027.json`)

Recorded after the code (468ea7f) and its curves (45b7293) were committed. The first strokes by number of a list of made-up ones, none picked by its result. As they came:

| strokes | same CVs | within 0.1 / 1.1 / 10 mm | largest distance | without those the rounding decides |
|---|---|---|---|---|
| default options, orthographic | 14 of 20 | 14 / 17 / 19 | 12.5 mm | 14 of 15 |
| Maximum Spans 4 | 9 of 10 | 9 / 9 / 10 | 4.0 mm | 8 of 8 |
| a halved span, default options | 8 of 10 | 8 / 9 / 10 | 3.3 mm | 8 of 10 |
| perspective | 6 of 8 | 6 / 6 / 7 | 10.8 mm | 6 of 7 |
| all | **37 of 48** | 37 / 41 / 46 | 12.5 mm | 36 of 40 |

Alias' number of spans in all 48. The code before gives 36 of 48 with the same mean distance (0.9 mm): the new rule changes one stroke of this set. It matters for rare strokes, there by much (sixth set: mean 14.5 -> 0.5 mm, up to 312 mm before). In everyday strokes the order of equally cheap points was what was left: with it built, 44 of the 48.

Missed without equal points: 20001 (1.6 mm, no halving), 23006 (3.3), 23025 (0.9), perspective 22005 (10.8).

## Drawn again with only the points that stay (`sketch_rules_2027.json`, "thinned")

Ortho 2, view B S and view C 5 were drawn with only the points our thinning leaves.
- Ortho 2: Alias makes the same curve as from the whole stroke. The thinning is right, the fault comes later.
- View B S: another curve (knot 0.669, not 0.5), and that one we have to 0.0001 u. View C 5: another curve too (knot 0.664, not 0.693), ours 0.46 u off. So here points that are gone still count, or Alias keeps others than we do. When points are left out, those that stay are thinned once more (23 -> 22, 14 -> 12), so this does not tell the two apart. Not solved. (Both perspective: in the file under "thinned_perspective".)

Not done: ortho 2 with the tolerance in small steps.

## Zigzags (`sketch_rules_2027.json`, "zigzag"; predicted in `notes/sketch13_zigzag.json`)

The new rule lets a zigzag run through the middle of its corners, and `dev/stress_curves.py` called that too far off. Alias does the same:

| zigzag, pixels (Maximum Spans 25) | off the stroke: Alias | before | now | spans Alias / ours | distance from Alias' curve before / now |
|---|---|---|---|---|---|
| 12 x 12 | 29.0 mm | 17.6 | 29.0 | 6 / 6 | 20.0 / 0.00 |
| 20 x 20 | 47.6 | 37.6 | 46.6 | 5 / 6 | 43.5 / 18.4 |
| 40 x 40 | 95.2 | 61.0 | 96.5 | 5 / 6 | 57.4 / 35.2 |
| 12 x 24 | 58.0 | 40.1 | 58.0 | 5 / 6 | 60.9 / 0.12 |
| 30 x 10 | 19.4 | 19.4 | 19.4 | 6 / 6 | 0.00 / 0.00 |

Three have a span more than Alias: why Alias stops there is not known. The stress check now allows a zigzag its own height.

## Eighth blind set: the final code (2026-12-28, `sketch_blind8_2027.json`)

Recorded after the code (b0af370) and its curves (eb995e4) were committed. Strokes as drawn by a hand, default options, the first ones by number; the perspective ones under a camera no recording had before. As they came:

| strokes | same CVs | within 0.1 / 1 / 5 mm | median | largest distance |
|---|---|---|---|---|
| orthographic | 19 of 20 | 19 / 19 / 20 | 0.0 mm | 2.1 mm |
| perspective | 7 of 8 | 7 / 7 / 7 | 0.0 mm | 59.3 mm |
| all | **26 of 28** | 26 / 26 / 27 | 0.0 mm | 59.3 mm |

The same strokes with the code before the equal points were built, and with that before the rule for worse halvings: 23 of 28 each, largest 79 and 349 mm. The two missed (30012, view H 31008) have a halved span each. No rule was sought after this set.

## What is left (with the final code; largest distance of the curves in mm)

- Default options: view H 31008 (59), view B S (49), persp 7501 (12.6), view F 22005 (10.8), ortho 2 (5.5), 23006 (3.3), 30012 (2.1), 20001 (1.6), view C 5 (1.2), 23025 (0.9), gentle sweep (0.5), nearly straight (0.4), sweep back, ortho 25 and check S in 2 mm steps (0.1 each).
- Three spans: 9095 (0.5), 9361 (1.2), 10124 (0.8), 11876 (0.2), 11009 (44), 10256 (31), 11114 (11), 12078 (2.6). Four and more: strokes 13 (0.02), 16 (107), 21 (0.7), 25 (133), 28 (76), 35 (0.1), 38 (0.03), 42 (68), 8019 (2.1), 7002 (1.4); zigzags 20 x 20 (18), 40 x 40 (35), 12 x 24 (0.1).
- Other tolerances: B tol 30 (75), view A bow at tolerance 1 (23), persp tol 7510 (5.2).

Most of those with default options have a halved span: what Alias does right after a halving is still not known in every case. Four bends, and stroke 14 and 37, farther off after the section "One measure", are exact now.
