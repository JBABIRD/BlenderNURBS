# Group / Ungroup / Delete Null Nodes (Alias 2027.1, 2026-12-12)

Run over the API with `alias_api.execute("Group")`, `("Ungroup")`, `("DelNullNodes")` on the pick list (Alias' menu
functions; option defaults: Group mo_group_compensate 1, mo_group_under 1; Ungroup mo_ungroup_compensate 1,
mo_ungroup_method 1502; Delete Null Nodes mo_delnull_cluster 0). Test objects: bilinear 1 x 1 cm plates.

## Group
- Two top-level plates: a new top-level group named `node` (the next ones `node#2`, `node#3` ... while the name is
  taken), translation and pivots at the origin, the plates in it unchanged. Afterwards nothing is picked.
- Three plates: the same, nothing picked.
- One plate: a new group `node` (or `node#N`) holding it, and that group is picked.
- A group (moved 10 cm) and a plate: a new group `node#2` holding both; the moved group keeps its translation.
- A plate inside a group (picked through the API, as the Object Lister could) together with a top-level plate: no new
  group; the top-level plate went into the other plate's group. Not modelled in Surfcore (its Pick Object picks the
  outermost group).

## Ungroup
- Outer group holding a group and a plate: the outer group is deleted, its members go up one level (to the top),
  the inner group keeps its translation. Nothing picked afterwards.
- A group translated by 10 cm: deleted, its plates go to the top level; the group's transform is baked into their
  CVs (x 3 -> 13 cm), their translation stays 0 (world position unchanged).

## Delete Null Nodes
- Asks "Delete null nodes?" (Confirm, Yes / No) before doing anything.
- Yes: every empty group in the scene goes, whatever is picked: a lone empty group, a group holding only an empty
  group (both), and an empty group inside a group that also holds a plate (the outer group stays).

The confirm dialogs blocked the API call; they were answered through UI Automation (Yes), without the mouse. The test
objects were deleted.

Surfcore v0.295.0 names and picks so, and asks before Delete Null Nodes (smoke test "Group / Ungroup picks and names as Alias"). Ungroup keeps the members' world position through their object transforms (Alias bakes it into the CVs; the geometry is the same).
