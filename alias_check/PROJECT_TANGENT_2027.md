# Project Tangent: recorded in Alias 2027.1 (2026-12-07; UI run, results read over the Alias MCP)

Curve Edit > Project Tangent. Window "Project Tangent Adjustment": Transform Control Tangent (or Curvature),
Region Control (greyed; "4 CVs" after the picks), Tangent Align Normal (or U, V), Reverse button; Tangent
Adjustment Parameter / Scale / Rotation X / Y / Z before the picks, then Scale 1, Rotation 0, Tangent Angle 0;
Tangent Stats (Position, Vector = the end derivative, mm). Buttons Undo All, Next.

Prompts: "Select curve or surface boundary to modify; the pick location is used to resolve multiple
intersections." then "Select first intersecting curve which defines tangent plane or intersecting surface." (a
surface is picked on its edge or isoparm lines, not inside), then "Select a handle to adjust or select another
curve to modify." The result appears at once; only the second CV from the end moves.

Test 1, flat plane z = 0 (degree 1, 100 x 100 mm), cubic Bezier (-20,-30,30) (0,10,40) (25,40,20) (40,60,0) ending
on it: the third CV became (20.790627, 34.387503, 0): the end tangent (15,20,-20) projected into the plane,
(15,20,0), with its length kept (32.0156 mm). Same as Surfcore.

Test 2, surface curved along x only (after the Alias restart): degree 2 x 1, CVs x = 0 / 50 / 100 with
z = 0 / 40 / 0, y = 0 / 100; cubic (-20,-30,59.2) (0,10,69.2) (25,40,39.2) (40,60,19.2) ending on it at u = 0.4.
Alias: third CV (24.086013, 32.336636, 16.653762), i.e. the tangent (15,20,-20) projected into the tangent plane
at the end, length kept (32.015621; normal component 8e-8). Same as Surfcore.

Test 3, doubly curved degree 2 x 2 Bezier, CVs (50i, 50j, Z[i][j]), Z = [[0,10,0],[20,40,10],[0,30,20]] mm, the
cubic (-20,-30,47.664) (0,10,57.664) (25,40,37.664) (40,60,17.664) ending on it at (u, v) = (0.4, 0.6): three
runs gave three different results, none in the tangent plane at the end; they are not usable. Tangent Angle was
84.4998 in the window: a click had landed on the tool's angle handle (the green arc that appears once the
surface is picked), and the value is REMEMBERED by the tool (Undo All and a new start keep it). The last run
also showed Tangent Stats Position (0, 100, 0), a surface corner, not the curve end. Tangent Angle set back to 0
afterwards. Still to measure, on a fresh start with the window open and all handles at 0: a doubly curved
surface.

Window fields after the picks: Scale, Rotation, Tangent Angle, and the Reverse button; what each does was not
measured.

An earlier attempt was cut short: deleting a test curve over the API while the tool still held it crashed Alias
(Emergency Save; the stage was saved and reopened).
