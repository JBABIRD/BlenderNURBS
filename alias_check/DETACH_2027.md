<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Object Edit > Attach > Detach for curves, Alias 2027.1 (2026-12-08)

Option box: Keep Originals (off). Prompt after picking the curve: "Move selected locator. Use shift key to add a new
locator. Right click to remove locator. Click GO to detach."

Test: the curve of INSERT_2027.md after its insert (knots 0 0 0 0.5 1 2 2 2, 3 spans, range 0..2), clicked near
u = 1.5, Go. Result (split at u = 1.512926):
- `ins_crv#2` (the start piece): knots 0 0 0 0.75 1.5 2.269389 2.269389 2.269389, CVs (0,0,0) (15,12.5,2.5)
  (40,15,3.75) (70.258516, 0.816321, -0.032315) (90.517032, 13.123038, -2.564629) (102.12502, 14.993292, -2.83484);
- `ins_crv` (the original name, the end piece): knots 0 0 0 0.730611 0.730611 0.730611, CVs (102.12502, 14.993292,
  -2.83484) (113.147961, 16.769285, -3.091432) (125.387774, 14.612226, -2.435371) (140,0,0).

Both pieces are the curve exactly (7.7e-7 mm). Their knots are the original's scaled from the range 2 to 3 (the
span count) and each piece starts at 0. One case: whether Alias always scales the range to the span count is not
confirmed.

Surfcore v0.190.0: Break / Detach gives these knots (before: each piece kept its part of 0..1). The names differ:
Surfcore keeps the original name on the start piece and names the end piece "... part"; Alias keeps it on the end
piece and calls the start piece "#2".
