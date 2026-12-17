<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Pick > Subdiv Edge Loop and Subdiv Loop From Edge in Alias 2027.1 (2026-12-17)

Four cages made over the API, cells of 30 mm (subdiv_loops_2027.json): a box with 3 x 3 x 3 faces per side, the same with one face extruded, an open sheet with a hole, an open sheet with two triangles.
Subdiv Loop From Edge was run on every single edge (108 + 116 + 31 + 32 = 287) and the picked edges read back.

## Which edges belong to the loop (all 287 exact)
From both ends of the edge, go on at a vertex as long as:
- **inner edge**: the vertex does not lie on a border and has exactly **4 edges**: straight on, to the edge that shares no face with the last one;
- **border edge**: the vertex has exactly **3 edges** (two on the border, one going in): along the border.
Everything else ends the loop: a vertex with 3 edges inside (the box's corners), with 5 (the foot of an extruded face), a border vertex reached from inside, the corner of an open sheet (2 edges), the corner of a hole (4
edges, two of them on the border). A loop that comes back to its start is closed. So a border is NOT picked all the way round, only from corner to corner (4 or 3 edges on the 4 x 3 sheet; each side of a one-cell hole by itself).
Examples on the box: an edge of the ring at z 30 mm: all 12 edges round the box; an edge on the box's own edge: the 3 edges between two corners. Triangles at a vertex do not matter, only the number of edges: vertices (1, 1) and (2, 2) of
the sheet with triangles have 5 edges and end the loop.

## Subdiv Loop From Edge
Works at once on the picked edges, also on several (each gets its loop; running it again changes nothing). Nothing picked: "Cannot select loop(s)." It only adds; nothing is unpicked.

## Subdiv Edge Loop (clicks)
- Prompt "Use mouse to pick / unpick: [Left Toggle ] [Middle Add ] [Right Unpick ]". No option window. It stays on.
- Left click on an edge: its loop is picked and what was picked before STAYS (no Shift needed). A second left click on the same loop unpicks it.
- **Left toggles edge by edge**: with two edges of a three-edge loop picked, a click on one of them leaves exactly the third picked.
- Middle adds the loop, right unpicks the loop of the clicked edge (also when another edge of it was clicked before). Other loops keep their edges.
- A box drag picks the loops of the edges it touches (box over the middle of one edge: its whole loop).
- Where edges of two objects overlap on the screen a small list asks ("sdA.e173", "sl_D.e27"). Only cage edges count, not the curves of the smooth surface.
- It works on all visible subdivision objects without picking one first.

Not looked at: creased edges, faces with five or more sides, more than one subdivision object in one loop run.
