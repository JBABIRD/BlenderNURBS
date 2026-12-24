# Hybrid modelling: subdivision and NURBS in one model (plan, 2026-12-23)

Goal: start fast with a subdivision cage and all of Blender's tools, turn the areas that are settled into NURBS, go on there with
Surfcore's tools (trims, fillets, flanges, panel gaps, STEP), and keep the rest as subdivision, joined without a visible seam.

## Why it works
Blender's Subdivision Surface modifier makes Catmull-Clark surfaces. Where every vertex of a quad has four edges, that surface **is** a uniform
cubic B-spline surface, and the cage vertices are its CVs. Checked in Blender 5.2.3 (random 7 x 7 cage, 1,296 points, Use Limit
Surface): 0.000002 units between the two, single precision. So the conversion there is exact, not a fit, and neighbours meet with G2.

Not exact, in three places:
- Star points (a vertex with 3, 5 or more edges): the surface near them is no single NURBS surface. Subdividing the cage first makes the area
  small; what stays is filled with patches that meet G1 and lie within a tolerance (to be measured).
- Triangles and n-gons: one subdivision turns them into quads and star points.
- Creases: a full crease is a sharp edge between two surfaces (exact); partial ones become exact after a few subdivisions.

Looks smooth is not Class A: a cage of many small faces gives many spans. Main surfaces need a lighter surface afterwards (step 5).

## What Blender gives
Everything that changes the cage works in front of the conversion: loop cuts, bevel, inset, extrude, bridge, knife, proportional editing,
sculpting, snapping and retopology on a scan, and modifiers before the Subdivision Surface (Mirror, Shrinkwrap, Array, Geometry Nodes).
Boolean and Remesh work too, but leave many star points.

## Alias' tools for it (names and places kept)
Surface From Subdiv (SubdivToNurbs), NURBS to Subdiv, Subdiv Align Curve, Subdiv Align Surface, Subdiv Retopo, Crease / Uncrease.
Alias' own subdivision objects are not Blender's; results are compared where Alias takes the same cage (Import > Subdiv).

## Steps
1. **Surface From Subdiv.** (Built 2026-12-23, see below.) Picked faces, or the whole object. Quads are gathered into the largest rectangular grids, one degree 3 surface each;
   creases and borders as sharp edges; star points filled. History: a change of the cage moves the surfaces.
   Done when: exact areas within 0.001 mm of the limit surface, neighbours G2, star points G1 within 0.1 degree and the tolerance.
2. **Settle an area.** (Built 2026-12-23, see below.) The picked faces become NURBS and disappear from the subdivision display; the cage stays, so an area can be taken back.
   Link on: the NURBS follow the cage. Link off: free for CV editing.
3. **Subdiv Align Curve / Surface.** (Built 2026-12-24, notes/a5_subdiv_align.md; G2 needs a hidden row of faces beyond the border.) The border of the subdivision part follows a NURBS edge with G0, G1 or G2 (its outer three rows of cage vertices
   decide this). This joins the two worlds: change the NURBS and the cage beside it follows.
4. **NURBS to Subdiv.** (Built 2026-12-24, notes/b5_nurbs_to_subdiv.md.) The way back: exact for uniform cubic surfaces, else a fit with its deviation shown. Trimmed surfaces need a new cage (later).
5. **Lighter surfaces.** (Built 2026-12-24 in Combine Surfaces, notes/c5_light_and_out.md.) Several converted patches as one surface with few spans and a higher degree, with the deviation shown (built on Combine Surfaces and
   Refit Surfaces).
6. **Out.** (Built 2026-12-24, notes/c5_light_and_out.md.) Converted surfaces stitched as one shell for STEP and IGES, no gaps at the star points.

Order: 1, 2, 3 make the workflow usable; 4 to 6 complete it.

## Star points, measured (2026-12-23)
A cage with 50 mm edges on three shapes (bulge, saddle, wavy), one patch per quad round the star point, all fitted together to the exact limit surface
with their tangent planes held at the seams. Largest gap square to the surface (mm) / angle between neighbouring patches (degrees):

| edges at the point | degree 3 | degree 5 | degree 6 | degree 6, cage subdivided twice |
|---|---|---|---|---|
| 3 | 0.016 / 0.15 | 0.001 / 0.008 | 0.001 / 0.008 | 0.000 / 0.003 |
| 5 | 0.055 / 0.68 | 0.007 / 0.16 | 0.003 / 0.041 | 0.000 / 0.008 |
| 6 | 0.126 / 3.0 | 0.020 / 0.99 | 0.007 / 0.26 | 0.001 / 0.053 |

(The tool uses degree 7 and takes the exact surfaces' position, first and second derivative over at the patches' outer edges: see the next section.)

So single-span patches of degree 6 keep the 0.1 degree with 3 and 5 edges without any subdividing; 6 edges need two subdivisions. Not measured yet:
the seam to the exact surfaces outside, star points next to each other, creases ending at a star point, curvature (the subdivision surface itself has no
continuous curvature there).

## Surface From Subdiv as built (2026-12-23)

Since 2026-12-24 new runs give one surface per face, as Alias 2027.1 (alias_check/SURFACE_FROM_SUBDIV_2027.md); the largest rectangles described
here are the option One Surface per Face switched off, and what Settle Area makes.
`subdnurbs.py` (numpy only, `dev/test_subdnurbs.py`) and `subdsurf.py` (the tool). Not compared with Alias yet.

- Away from star points: exact, degree 3 x 3, the largest rectangles first; checked against Blender's modifier on eight cages: 0.0000008 units at most.
  Blender's Quality 3 (its default) is itself off the limit near star points (up to 0.014 on a sphere of radius 1 with 16-sided poles); from
  Quality 8 on both agree within 0.000005. To see the display and the NURBS lie on each other, raise Quality.
- Star points: one 7 x 7 patch per face. Outer edges G2 to the exact surfaces (three rows of CVs taken over). With 50 mm edges, gap (mm) / angle
  (degrees) without subdividing: 3 edges 0.0005 / 0.012, 5 edges 0.0021 / 0.031, 6 edges 0.0043 / 0.093, 8 edges 0.0065 / 0.78 (subdivided once
  0.0026 / 0.19), 12 edges 0.016 / 2.6. Over the limits, the faces at the point are subdivided again (up to 3 times).
- Star points next to each other are solved together; creases (full, partial, running out), sharp and round borders, triangles and n-gons work.
- A point inside with only two edges has no clean corner: the tool names how many there are, they should be dissolved.
- Triangulated meshes give many small surfaces (a sphere of 80 triangles: 600): this is for quad cages.
- History: the same faces, the same surfaces (0.1 s for a cage of 96 faces); other faces: the surfaces are matched by nearness.
  While the mesh is in Edit Mode the surfaces wait; they follow when it is left.

## Settle Area and Take Back Area as built (2026-12-23)
`subdsettle.py`; Surfcore's own tools, in the palette under Surface From Subdiv and in Edit Mode's right-click menu.

- The faces carry the number of their area (face attribute `sc_settled`). Blender hands it on when faces are cut or inset, and through a Mirror.
  A Geometry Nodes modifier right behind the subdivision leaves them out of the display. Without a subdivision modifier one is added.
- Checked on a cube of 96 faces, 100 mm: the open border of the subdivision display lies within 0.008 mm of the surfaces, two areas side by side share
  their edges within 0.000001 mm. Patches at a star point are always solved with all its faces, also when only some are settled.
- The modifier's Quality is raised to its display level: measured with star points of 3 to 8 edges, a level above Quality is off by up to
  0.029 at radius 2, a level up to Quality by 0.0000003. The surfaces are no better or worse for it, only the display.
- Settling faces again that belong to an area takes them out of the old one. Areas without faces lose their linked surfaces.
- Open: a copy of the mesh keeps the marks but not the surfaces (Take Back Area on the copy fills it again); no update while in Edit Mode.

## Later
Automatic proposals for areas that are ready; trims carried back to the cage; sculpt detail as a displacement on NURBS.
