# Delete Locators: Alias 2027.1 (Learning Edition), 2026-12-12

Menu Delete > Delete Locators (LocatorDeleteAll), option box "Delete Locators Options":

| Option | Default (prefs) |
|---|---|
| Delete Active Locators | off (`mo_dellocators_active` 0) |
| Exclude Invisible Locators | on (`mo_dellocators_no_invisiable` 1) |
| Exclude Layer Reference States | on (`mo_dellocators_no_reference` 1) |

Ticking Delete Active Locators greys out the two Exclude options.

Test locators were annotation locators made with `AlAnnotationLocator.create`, then picked, unpicked or set
invisible over the API.

1. Defaults, run through `alias_api.execute("LocatorDeleteAll")`, with three locators (plain, picked, invisible):
   the plain and the picked one were deleted; the invisible one stayed.
2. Delete Active Locators on, run from the menu item, with four locators (picked, unpicked, invisible,
   invisible + picked): only the picked visible locator was deleted. The unpicked and the invisible ones stayed,
   and the invisible picked one stayed too, unpicked.
   (The same option run through `alias_api.execute` deleted nothing and unpicked everything: the command
   started from the API apparently drops the picks first. Use the menu for this test.)
3. Exclude Invisible Locators off (Delete Active Locators off): the hidden locators were deleted too.

Not tested: locators on a layer set to Reference (Exclude Layer Reference States).

Surfcore (v0.299.0): `surfcore.delete_locators` has the three options with these defaults. Hidden locators stay,
locators on Reference layers stay, and Delete Active Locators deletes only the picked visible ones.
