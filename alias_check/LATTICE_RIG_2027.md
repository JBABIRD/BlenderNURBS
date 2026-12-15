<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Lattice Rig in Alias 2027.1 (2026-12-15)

Palette Object Edit > Dynamic Shape Modeling > Transformer Rig flyout > Lattice Rig. Toolbox: Lattice, engage,
split, delete, pivot, clear, revert, commit, pick mask. Prompt after Accept Targets: "Use manips to translate
selected vertices." with Translate / Scale buttons; typed values are not taken (Rel mode, "0 0 10" did nothing).

Target `twist_strip` (degree 3 x 1, 2 x 1 spans, 5 x 2 CVs, x 0 .. 100 mm, y -10 / 10, z 0):
- After Accept Targets: a lattice box of 2 x 2 x 2 points round it; `df_twist_strip` unchanged (3 x 1, 2 x 1).
- The four points at the x = 100 end box-picked in a perspective view and dragged up on their Z arrow while
  disengaged: the strip did not change.
- engage: the strip became degree 3 x 3 with 2 x 1 spans (5 x 4 CVs), its shape unchanged (the moved lattice
  is the rest state).
- Two lattice points dragged up again while engaged: the strip's CVs moved by -0.10 .. +0.39 mm in z,
  symmetric in y, largest at x = 25 and none at x = 100. Not interpreted: the lattice is not in Alias' DAG, so
  its points' positions could not be read.
