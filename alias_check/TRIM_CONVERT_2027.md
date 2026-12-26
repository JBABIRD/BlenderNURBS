# Trim Convert: recorded in Alias 2027.0.1 (2026-11-09)

Input: the floor of FILLET_2027.md (Skin c1 -> c2, degree 3 x 1, spans 1 x 1) after the G1
Circular radius-10 Surface Fillet trimmed it at the contact line x = 190 (an isoparm of the floor).

Alias defaults (dialog before the pick): 3D Trimming off, Extend off, U/V Degree 3, U/V Spans 5,
Switch U/V off, Keep Originals on, Auto Update off.

On the pick Alias converted at once and the dialog changed to U Degree 3, V Degree 1, U/V Spans 1:

| | Alias | Surfcore 0.18.4 | Surfcore 0.18.5 |
|---|---|---|---|
| degree | 3 x 1 | 3 x 3 | 3 x 1 |
| spans | 1 x 1 | 5 x 5 | 1 x 1 |
| CV box | (0,0,0) .. (190,300,30) | (0,0,0) .. (190,300,22.81) | (0,0,0) .. (190,300,30) |

So a trimmed region bounded by isoparms becomes the exact sub-surface with the original degrees
and spans. Regions that are not four-sided are not checked yet.

## Region not bounded by isoparms (2026-11-10)

Input: the wall of FILLET_2027.md (Skin c4 -> c3, planar, degree 3 x 1, spans 1 x 1) trimmed by
the fillet at its contact line. The contact line is not an isoparm: it follows the sloped floor
and ends at z = 10.43 (not 10: the floor's slope tilts the ball), an offset of a cubic.

| | Alias | Surfcore 0.18.8 (default) |
|---|---|---|
| degree | 3 x 1 | 3 x 1 |
| spans | 1 x 1 | 1 x 1 |
| CV box | (200,0,10.432) .. (200,300,100) | (200,0,10.4313) .. (200,300,100) |

So Alias always starts from the original's degrees and spans (the dialog shows them after the
pick) and does not add spans by itself, even though one cubic span misses the curved edge
(Surfcore measures 0.11 mm here; Alias has "Show Edge Deviations"). Surfcore reports the
largest deviation; option "Auto spans" adds spans only in the direction that needs them
(here 4 x 1, 0.0017 mm). With "Original structure" off the dialog values 3 x 3, 5 x 5 apply.

## Three-sided region (2026-11-10)

`roundtrip/tri.igs`: a plane (2000..2200 x 0..200, degree 3 x 1) trimmed to the triangle
(2000,0) (2000,200) (2200,0), exported by Surfcore as IGES 144 and imported into Alias.
Alias Trim Convert on it: prompt history "Trimmed region does not have 4 edges." /
"Trim convert failed." So Alias has no three-sided Trim Convert. Surfcore 0.19.6 does the same
(warning with Alias' text, nothing changed); the old "shrink to the region" is an option
(Shrink other regions, off). 0.19.6 also fixed the isoparm test, which took a triangle whose
corners lie on the domain boundary for an isoparm rectangle.

## How the surface is built: Alias 2027.1 (2026-12-26, trim_convert_2027.json)

31 made-up patches trimmed by one to four contact lines of small fillets (degrees 1 to 6, one to three spans, even and uneven knots, three rational ones), Trim Convert
with its default options. The rule (`convertfit.py`):

1. The four sides are parametrised evenly in the surface parameter they follow (B, T in u; Lf, R in v), and the inside is the Coons patch of the four sides in (u, v).
   So F(s, t) = S(uv(s, t)).
2. The result has the original's degrees and numbers of spans on even knots 0 .. 1 and is never rational. This also holds for a region bounded by isoparms on a surface
   with several spans: Alias fits it again, it does not cut out the exact piece (with one span the two are the same).
3. F is fitted by rows and columns: the ends keep their place, from degree 3 on also their tangent, what is left is least squares.
4. If one of the two degrees is below 3, only the borders keep their end tangents; the inner rows are plain least squares. (Found on two 2 x 3 patches, k0 and
   k3; the rational 2 x 3 patch i1 and the 3 x 2 patch k1 then met it.)

| largest distance of a CV from Alias' | before | now |
|---|---|---|
| median | 0.13 mm | 0.0001 mm |
| regions within 0.01 mm | 7 of 31 | 29 of 31 (i1, rational: 0.012 mm) |
| largest | 7.5 mm (an uneven isoparm cut: other knots), 2.7 mm (rational) | 0.09 mm (e4) |

Rules 1 to 3 were found on the first cases and then met the later ones; rule 4 rests on
four patches only: fitted, not proven.
Open: e4, bounded by four trims, is 0.09 mm off (a guess: small gaps between Alias' trim curves at the corners). Update with other degrees and spans uses the same fit in
Surfcore; that is not compared. The limits 0.015 and 0.15 mm in the smoke check are Surfcore's own.
"Auto spans" and Corner Blend's use (with a tolerance) keep the exact piece for isoparm regions.
