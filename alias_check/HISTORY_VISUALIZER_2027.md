# History Visualizer in Alias 2027.1 (2026-12-22, read from its window)

Scene: a Transformer Rig with one target, two constraints and a free modifier (four planes).

- Window: icon bar with H (construction history), a bin, All / Picked / By Layer, Search, Filter, Settings, More. It opened on All.
- Graph: input geometry on the left, each with icon and name; one tool node ("Dynamic Shape ...") with a row per input and a caret
  under it; the output on the right ("df_plane": the deformed copy, prefix df_). Curved lines with an arrow in the middle.
- Search opens a text field under the icon bar.
- Filter: Show All (a dash when partly on), Inputs, Outputs, All Commands, then each command in the graph (Dynamic Shape Modeling),
  Errors (off, everything else on).
- Settings: Fit Window, Reset, Compress Outputs, Collapse All, Expand All, View Options, Pan With MMB, Hide Window on Replace.
- View Options, section "Selected, By Layer, and Apply Filter": Fit Window on, Node Tree Transparency 0.4.
- More: Suspend Global, Suspend Selected, Resume Global, Resume Selected, Replace Selected Inputs, Create New Preset, Assign Preset,
  Set Preset Directories, Pick Inputs, Pick Outputs, Query Edit, Revert History, Delete Selected History.

Surfcore: the same entries in More; Search and Filter apart and the start on All since v0.460.0. Not built: free nodes with lines,
Pan With MMB, Node Tree Transparency (Blender dims or does not dim), Hide Window on Replace.
