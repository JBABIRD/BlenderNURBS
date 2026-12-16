# Diagnostic Shade > Multi Color (Show Orientation): recorded in Alias 2027.0.1 (2026-11-26)

Control Panel > Diagnostic Shade, shelf button "MulCol". Shader Settings: L None, Show Orientation **M Off** /
Geometric / Visual, Color (grey), Specularity 0.100, Transparency 0.000, Light Intensity 0.700, H Fast, Link Light
to Camera on, Reflections off. The surfaces are shaded in their own (shader) colour.

Show Orientation Geometric on `isophotes/isophotes.igs` (Top view): the cylinders whose normals point inwards
(`cyl_in_*`) and the sphere octant (normals inwards) are dark red, the outward cylinders stay grey: the side of a
surface seen against its normals is red. Red against grey at the same places (n . x -0.9 .. 0.9): (91, 30, 30) /
123, (129, 43, 43) / 175, (149, 52, 52) / 201, (174, 74, 74) / 228: the front's shading times about
(0.75, 0.27, 0.27). Visual goes by the visual orientation (ORIENTATION_2027.md) and shows the back in yellow, the front's
shading times (1.25, 1.25, 0) (2027.1, 2026-12-16; in Surfcore since v0.424.0).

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

Second look (2026-11-26):
- Alias' preferences (alias_ref/ui/DefaultPrefs.json, `mo_diag_shade_light_tunnel_*`): radius 100, length 1000,
  translation (0, 0, 0), rotation (0, 0, 0), band colour (255, 255, 255), visible 1.
- With Show Tunnel on, the Top view draws the tunnel as a translucent green band along world **X**, centred on the
  x axis. Measured against a plane 0..100 mm in y (5.6 px/mm): half-width 352 px = **62.86 mm** (+-0.2), not the
  radius 100 of the preferences; unexplained.
- Show Manip shows a move/rotate/scale manipulator at the tunnel's centre ("Use the manipulator to place and resize
  the tunnel"). Center Tunnel with a plane 80 x 100 mm picked moved the centre to the plane's centre (40, 50) and
  kept the size. With nothing picked, the manipulator did not show again, so whether the tunnel went back to the
  origin is not known.
- No bands showed on any surface: on the isophotes part (opened as a stage of its own), the perspective view stayed
  plain grey and the Top view showed a smooth white-to-black gradient. Every change asks "Visual State is applied to
  the Environment which is not currently set as the 'Background Source' environment. Edits will not be visible"; for
  this shader that seems to hold (the first stage carries the environment). Setting the background source is
  the next thing to try.

