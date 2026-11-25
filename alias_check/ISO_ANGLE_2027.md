# Diagnostic Shade > Iso Angle: recorded in Alias 2027.0.1 (2026-11-25)

Test part `isophotes/isophotes.igs` (as for ISOPHOTES_2027.md: quarter cylinders R 100 mm along y, a sphere octant),
orthographic Top view at 3.676 screen px/mm; a pixel column x on a cylinder gives n . X = (x - 597) / 367.6.
Help (tool clip): "Displays highlights from a light source (single or multiple light beams). Use this shading
mode to help identify where the reflected light does not move smoothly."

## Window (Control Panel > Diagnostic Shade, shelf button "IsoAng")

L None; **MT (Map Type) Single** / Double / Multiple / Rainbow; Single: **Width 4.000**; the others: **Number of
Bands 2**; **Blur 0.010**; Transparency 0.000; Vector Control **(0, 0, 1)**, X / Y / Z, Update From Selection,
Show Manip; Curve Control: Create Curves, Delete Curves, Visual, Tolerance 0.010, Show Curves Only (prefs
`mo_isoangle_*`: width 4, decay 0.01, steps 2, vec 0 0 1). Every change asks "Visual State is applied to the
Environment ...": OK; the changes show once the vector is changed (with vector Z nothing changed on screen).

## Measured (vector X; everything depends on x = n . v and is mirrored about x = 0)

- **Single:** a white band on black, saturated for |x| <= Width / 180: half-widths 8, 16.3, 32.5 px for Width 4,
  8, 16 (0.0222, 0.0444, 0.0889). Outside it the white falls off as 0.76 exp(-(|x| - Width / 180) / (0.7 Blur))
  (Blur 0.01 and 0.1, both within a few grey levels). With vector Z a faint ridge (grey 118) shows where
  n . v -> 1, which looks like the texture wrapping; not reproduced.
- **Double** (N bands): stripe edges at |x| = k / N (N = 2: 0.5; 3: 1/3, 2/3; 4: 1/4, 1/2, 3/4), black at
  |x| = 1, then alternating white / black towards x = 0.
- **Multiple:** black, white, red, repeated; stripes 2 / (3 N) wide from |x| = 1 (N = 2: 1/3; 3: 2/9; 4: 1/6).
- **Rainbow:** red (255, 0, 0), orange (255, 127, 0), yellow (255, 255, 0), green (0, 255, 0), blue (0, 0, 255),
  indigo (75, 0, 130), violet (142, 0, 255) from |x| = 1 inwards; stripes 2 / (7 N) wide (N = 4: 1/14).
- So Number of Bands = colour cycles over x = -1 .. 1 (mirrored), each stripe 2 / (k N) wide for k colours.
- **Blur on stripes:** Double, 2 bands, Blur 0.1: the edge at x = 0.5 is a Gaussian blend with sigma 0.0137
  (0.137 Blur): grey 241, 203, 80, 20, 4 at x = 0.476, 0.49, 0.503, 0.517, 0.53.

## Surfcore 0.125.0

The same rules (isoangle.py): an emission material in Material Preview with the Standard view transform while
the shade is on. Blender's pixels on the same part and view: Single Width 8 band to |x| 0.044; Double 3,
Multiple 3, Rainbow 4 stripe colours equal to Alias' within 1 grey level away from the edges.

Not built: Transparency, the Layer (L) option, Update From Selection, Show Manip, Curve Control (iso-angle curves).
