# Move in a perspective view: how far a drag goes (Alias 2027.1, 2026-12-28)

Recorded in a Perspective window of its own (angle of view 44, two cameras; removed afterwards), posted mouse messages, the object's translation read over the script interface:
`move_perspective_2027.json`, 20 drags with all three buttons. Every one follows the rule below within 0.001 mm (the ray's directions are read back to that precision).

**The rule**
1. The press holds a point: the ray through the mouse meets the **level plane (z) through the middle of the box of the picked object's CVs**. Not the pivot, not the surface under the mouse, not the construction plane:
   a surface 25 mm high was held at z = 12.5, a line lifted by 75.162 mm at that height.
2. When that plane is not in front of the viewer (a press above the horizon): the plane x = middle, and when that is not either, y = middle.
3. The axis (left X, middle Y, right Z) runs through the point held. The object moves by the way between the places of this line nearest to the ray of the press and to the ray of the mouse now.
- So the way does not depend on where the object stands sideways, but on where the press is: 100 pixels to the right along X gave 107.8 mm for a press high in the view and 61.4 mm low in it, 24 to 680 mm in a low view (680: pressed just under the horizon).
- The number of mouse steps plays no part (20 and 100 steps the same).
- In the Move tool a press on another object picks that one and moves it.

**Surfcore before (up to v0.489.0)**: the direction of the axis on the screen was taken over one whole scene unit at the pivot. In a millimetre scene with more than about a metre in view one unit is less than a pixel, and the drag then
followed only the vertical motion of the mouse, with every button; the same with the pivot behind the viewer (imported parts) or, in a metre scene, with the axis' next metre behind the viewer.

**Not measured**: picked CVs (Surfcore: the middle of their box), several objects at once (the box of all), groups. When the axis points at the viewer (within half a degree) Surfcore takes the vertical motion; a mouse led past the axis' vanishing point
holds the object where it was.
