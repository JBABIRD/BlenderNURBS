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
