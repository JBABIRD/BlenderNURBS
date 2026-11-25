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
