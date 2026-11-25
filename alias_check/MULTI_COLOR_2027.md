# Diagnostic Shade > Multi Color (Show Orientation): recorded in Alias 2027.0.1 (2026-11-26)

Control Panel > Diagnostic Shade, shelf button "MulCol". Shader Settings: L None, Show Orientation **M Off** /
Geometric / Visual, Color (grey), Specularity 0.100, Transparency 0.000, Light Intensity 0.700, H Fast, Link Light
to Camera on, Reflections off. The surfaces are shaded in their own (shader) colour.

Show Orientation Geometric on `isophotes/isophotes.igs` (Top view): the cylinders whose normals point inwards
(`cyl_in_*`) and the sphere octant (normals inwards) are dark red, the outward cylinders stay grey: the side of a
surface seen against its normals is red. Red against grey at the same places (n . x -0.9 .. 0.9): (91, 30, 30) /
123, (129, 43, 43) / 175, (149, 52, 52) / 201, (174, 74, 74) / 228: the front's shading times about
(0.75, 0.27, 0.27). Visual uses Alias' visual orientation flag (Reverse Visual Surface Orientation); Surfcore turns
surfaces round instead, so Visual = Geometric there.

Surfcore 0.127.0 (orientation.py): Evaluate > Show Orientation, every surface in its colour and its back in
(0.75, 0.27, 0.27) x the front (as linear light 0.523, 0.06, 0.06); checked on the same part in Blender (the
inward cylinders and the octant red). Not built: Specularity / Light Intensity / Highlight quality / Reflections
(Blender's Material Preview lighting is used).

## Random Color (shelf button "RanCol")

Shader Settings: L None, **Color Saturation 0.8000**, Specularity 0.100, Transparency 0.000, Light Intensity 0.700,
Link Light to Camera on. Every surface gets a colour of its own (on the test part: red, light green, green, brown,
yellow), lit from the camera side. Surfcore 0.128.0: a colour per surface from a hash of its name (hue), the
saturation from Color Saturation, value 0.9; Alias' own random colours are not reproduced.

## Light Tunnel (shelf button "LTunne"), not built yet

Shader Settings: L None, Show Tunnel on, Color white, Transparency 0.000, Intensity 1.000, Number of Bands 10,
Band Width 0.200, Band Fringe 0.000, Center Tunnel, Show Manip. On the test part in the Top view only a smooth
gradient showed (no band reached the parts); the tunnel's place, size and axis are still to be found.
