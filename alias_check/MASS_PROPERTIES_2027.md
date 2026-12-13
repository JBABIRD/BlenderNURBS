<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Evaluate > Mass Properties in Alias 2027.1 (2026-12-13)

The Mass Properties Editor opens on the picked objects with these fields:
- Area, with Area Units (Square millimeters);
- Volume, with Volume Units (Cubic millimeters);
- Centroid (x, y, z);
- a Save To File button.

Test surfaces (mm, made over the API):
- **dome**: bicubic Bezier. CVs (2000 + 100 i, 100 j, z) for i, j = 0..3, z = 50 at the four middle CVs, else 0.
  Normal S_u x S_v = +z.
- **base**: bilinear plane at z = 0 over x 2000..2300, y 0..300. Normal -z, so with the dome it closes a solid.

| picked      | Area          | Volume       | Centroid                       |
|-------------|---------------|--------------|--------------------------------|
| dome        | 92212.2192    | 375000.0000  | (2150.0000, 150.0000, 14.5099) |
| dome + base | 182212.2192   | 1125000.0000 | (2150.0000, 150.0000, 9.0033)  |

Exact values, by Gauss quadrature on the NURBS:
- dome area 92212.7797. Alias is 0.56 mm^2 (6 ppm) short, as from a tessellation.
- solid under the dome: volume 1125000 and centroid z 9.0. Alias gives 9.0033.

## The rule (fits both)

- Volume: V = (1/3) int (S - c).N dA. This is the sum of the cones (tetrahedra of a tessellation) from c to the
  surfaces.
- Centroid: c + int (S - c)((S - c).N) dA / (4 V), i.e. the cones' centroids weighted by their volumes.
- c is the centre of the picked surfaces' CV bounding box, here (2150, 150, 25).

For a closed shell c drops out, and V and the centroid are the solid's. For the open dome:
- V = (3375000 - 25 * 90000) / 3 = 375000 (exact);
- centroid z = 14.5 (Alias 14.5099).

The surface's own bounding box (z 0..28.125) would give 703125, so c comes from the CVs.

Not examined:
- trimmed surfaces in Alias (Surfcore integrates over the trim);
- a shell with its normals inward (the sign of Volume);
- a flat set (no volume);
- curves picked together with surfaces;
- Save To File;
- other units.
