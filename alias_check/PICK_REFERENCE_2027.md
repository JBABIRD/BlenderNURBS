# Pick Reference in Alias 2027.1 (recorded 2026-12-17)

Two small wire files as references. ref_one.wire: group r_grp with surfaces r_s1, r_s2 on layer RL2; curve r_c1 and surface r_s3 on DefaultLayer. ref_two.wire: surface r_s4, curve r_c2 on RL2. One alternative alt1 with both files. A real curve lies between them.

## Option box
Pick Level: Alternative, File, Layer, Object, **Component** (as it stood; the stored default is level 1). Curves, Surfaces, Shells, Meshes: all on; **greyed unless the level is Component**.

## What a click on r_s2 picks
| Level | picked | marked in the Reference Manager |
|---|---|---|
| Component | r_s2 alone | nothing |
| Object | r_s1 and r_s2 (the whole group, its root) | nothing |
| Layer | all objects of r_s2's layer in THAT file (r_s1, r_s2; not r_c1, r_s3) | the layer's row |
| File | everything in ref_one.wire | the file's row |
| Alternative | everything in both files | alt1 |

- Pick Component box over r_s2, r_c1 and the real curve: r_s2 and r_c1, never the real curve. Pick Object, box and click: only the real curve, never a reference. So the two kinds exclude each other.
- Picks of references stay when Pick Object or Move is started afterwards. Pick Nothing drops them.
- A file that also belongs to an alternative counts twice (once as file, once inside the alternative): a click at Component, Layer or File then opens a small list with two equal names (`r_s2` / `r_s2`, with check marks when picked; `RL2` / `RL2`; the file's path twice),
  and a box over two objects reads "4 picked objects". I would not copy that.
- **Move on picked references does nothing**, without a message (dragged 100 px with the left button).
- References are drawn dashed, blue; picked ones green.
- Before a file is in an alternative the Alternative level was not tried (the option box had not opened in that run).

## Reference files
- File > Reference Manager (References on the left: file, its layers, objects; Alternatives on the right), plus button > "Import As Reference" (wire, step, iges, obj ...). Without a reference directory Alias asks each time: "Reference Directory not specified. Add a Reference Directory using the Reference Manager File menu, or use source directory."
  (Use Source / Cancel). It writes a `.wref` beside the source.
- References are not in the DAG and not in the layer bar; they have layers of their own.
- When the source file changes, the reference is "stale": an orange sign on its row until Update.
- API: `import_reference` gives None as long as no reference directory is set; `UpdateAllReferences` opens the same question and blocks the call until it is answered.

Not looked at: shells and meshes, switching single types off, Promote Geometry.
