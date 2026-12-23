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
1. **Surface From Subdiv.** Picked faces, or the whole object. Quads are gathered into the largest rectangular grids, one degree 3 surface each;
   creases and borders as sharp edges; star points filled. History: a change of the cage moves the surfaces.
   Done when: exact areas within 0.001 mm of the limit surface, neighbours G2, star points G1 within 0.1 degree and the tolerance.
2. **Settle an area.** The picked faces become NURBS and disappear from the subdivision display; the cage stays, so an area can be taken back.
   Link on: the NURBS follow the cage. Link off: free for CV editing.
3. **Subdiv Align Curve / Surface.** The border of the subdivision part follows a NURBS edge with G0, G1 or G2 (its outer three rows of cage vertices
   decide this). This joins the two worlds: change the NURBS and the cage beside it follows.
4. **NURBS to Subdiv.** The way back: exact for uniform cubic surfaces, else a fit with its deviation shown. Trimmed surfaces need a new cage (later).
5. **Lighter surfaces.** Several converted patches as one surface with few spans and a higher degree, with the deviation shown (built on Combine Surfaces and
   Refit Surfaces).
6. **Out.** Converted surfaces stitched as one shell for STEP and IGES, no gaps at the star points.

Order: 1, 2, 3 make the workflow usable; 4 to 6 complete it.

## Star points, measured (2026-12-23)
A cage with 50 mm edges on three shapes (bulge, saddle, wavy), one patch per quad round the star point, all fitted together to the exact limit surface
with their tangent planes held at the seams. Largest gap square to the surface (mm) / angle between neighbouring patches (degrees):

| edges at the point | degree 3 | degree 5 | degree 6 | degree 6, cage subdivided twice |
|---|---|---|---|---|
| 3 | 0.016 / 0.15 | 0.001 / 0.008 | 0.001 / 0.008 | 0.000 / 0.003 |
| 5 | 0.055 / 0.68 | 0.007 / 0.16 | 0.003 / 0.041 | 0.000 / 0.008 |
| 6 | 0.126 / 3.0 | 0.020 / 0.99 | 0.007 / 0.26 | 0.001 / 0.053 |

So single-span patches of degree 6 keep the 0.1 degree with 3 and 5 edges without any subdividing; 6 edges need two subdivisions. Not measured yet:
the seam to the exact surfaces outside, star points next to each other, creases ending at a star point, curvature (the subdivision surface itself has no
continuous curvature there).

## Later
Automatic proposals for areas that are ready; trims carried back to the cage; sculpt detail as a displacement on NURBS.
