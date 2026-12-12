# Object to Plane: Alias 2027.1 (Learning Edition), 2026-12-12

Palette: Locators > Deviation flyout > Object to Plane ([MeasureToPlane]). Run with the option defaults.

## Workflow

1. The prompt reads "Select a plane OR select a curve, surface, or mesh."
2. After the object is clicked: "Select a plane." The plane is a construction plane; it was clicked on its frame.
3. The "Object to Plane Deviation Control" window opens with:
   - Pick: All / Curves / Surfaces / Meshes. This filters what a click picks.
   - Show Min., Show Max., Show Mean, Show Comb: all on.
   - Undo All and Next.
4. After Next the prompt is "Select a curve, surface, or mesh." The plane is kept.
5. The result is an AlMinmaxLocator ("MinMax_Deviation", found with `alias_api.first_locator()`). Its
   minimum_distance and maximum_distance are in cm. The labels read "min=0.0", "mean=6.6364" and the max.

## Results (plane z = 0)

| Object | min | max | mean |
|---|---|---|---|
| Cubic line, 1 span, z 3 .. 13 | 3.0 | 13.0 | 8.0 |
| Cubic line, 1 span, z -5 .. 15 (crosses the plane) | 0.0 (API 9.6e-12 cm) | 15 | 6.6364 |
| The same line with 2 spans (Greville CVs, linear in t) | 0.0 | 15 | 6.6364 |
| Bilinear surface, z -5 .. 15 along u | (hidden) | 15 | 6.6364 |

- Distances are unsigned.
- Min and max are exact: 0 where the curve crosses the plane.
- The mean is the average of 11 points evenly spaced in the parameter: (5+3+1+1+3+5+7+9+11+13+15) / 11 = 6.6364.
  The dense average would be 6.25. The count does not depend on the spans.
- On the surface the comb teeth stand every 10 mm along u (11 across), so the surface uses 11 points per direction.

Surfcore before v0.300: the mean of 50 samples per span (6.25 on the crossing line). Its min comes from the samples: a
sample may miss the crossing.
Done in v0.300.0: an exact min / max for curves (the crossing gives 0), and the mean over 11 points per direction (curves:
11 in t; surfaces: 11 x 11 in u, v, inside the trim).
Not compared: meshes, trimmed surfaces, a tilted plane.

Alias crashed at the cleanup afterwards (see the memory note); nothing of the user's was open.
