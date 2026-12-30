# SPDX-License-Identifier: GPL-3.0-or-later
"""Tool status for the status board (Data artifact "Surfcore Tool Status"): every palette entry (by palette
group) with its status from docs/alias-tool-catalogue.md, plus the foundations and diagnostic shades.
    python dev/board_data.py      -> dev/board_rows.json (not published; uploaded to the board after each release)"""
import json
import os
import re
from collections import Counter

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
OUT = os.path.join(ROOT, "dev", "board_rows.json")
src = open(ROOT + "/blender_addon/surfcore_surfacing/palette.py", encoding="utf-8").read()
ns = {"TOOL": "surfcore.use_tool"}
body = src[src.index("TOOL = "):src.index("# Alias command name")]
exec("def _t(label, tool):\n    return (label, TOOL, {'tool': tool})\n" + body, ns)
GROUPS = [("Pick", "PICK"), ("Transform", "TRANSFORM"), ("Curves", "CURVES"), ("Keypoint Curves", "KEYPOINT"),
          ("Blend Curves", "BLEND_CURVE"), ("Curve Edit", "CURVE_EDIT"), ("Object Edit", "OBJECT_EDIT"),
          ("Object Edit", "SYMMETRY_DISPLAY"),
          ("Surfaces", "SURFACES"), ("Surface Edit", "SURFACE_EDIT"), ("Subdivision", "SUBDIVISION"), ("Mesh", "MESH"),
          ("Construction", "CONSTRUCTION"), ("Locators", "LOCATORS"), ("Evaluate", "EVALUATE"),
          ("Qcheck", "QCHECK"), ("Design Helper", "DESIGN_HELPER"),
          ("Visualization", "VISUALIZATION")]

cat = open(ROOT + "/docs/alias-tool-catalogue.md", encoding="utf-8").read()
entries = []                     # (status, name part, full text) per status marker
for line in cat.splitlines():
    if not re.match(r"^\s*- \[[ xp~]\]", line):
        continue
    for m in re.finditer(r"\[([ xp~])\]\s*((?:(?!\[[ xp~]\]).)*)", line):
        text = m.group(2).strip()
        entries.append((m.group(1), text.split(":")[0].strip(), text))

LEVEL = {"x": "checked", "p": "tested", "~": "partial", " ": "missing"}
LOC = "Locators Distance, Angle, Radius, Closest Point"
DEV = "Curve to Curve / Curve to Surface / Surface to Surface deviation"
SHELL = "Planarize Hull, Reverse Surface Orientation"
DEVX = "Deviation locators Curve to Curve"
LOCX = "Locator values Distance, Angle, Radius"
XFORM = "Transform tools checked against Alias"
ALIAS = {
    "New Edit Point Curve": "New CV Curve and New Edit Point Curve", "New CV Curve": "New CV Curve and New Edit Point Curve",
    "Text...": "Text",
    "Project": "Project and Intersect", "Intersect": "Project and Intersect",
    "Shell Subtract": "Shell Subtract / Intersect / Union", "Shell Intersect": "Shell Subtract / Intersect / Union",
    "Shell Union": "Shell Subtract / Intersect / Union",
    "Reverse Visual Surface Orientation": "Reverse Surface Orientation", "Reverse Surface UV": "Reverse Surface Orientation",
    "Set Visual Surface Orientation": "Set Visual / Set Geometric Surface Orientation",
    "Set Geometric Surface Orientation": "Set Visual / Set Geometric Surface Orientation", "Attach": "Attach for curves", "Extend": "Extend for curves",
    "Transform CV": "Transform CV, compared", "Distance": LOCX, "Angle": LOCX, "Radius": LOCX, "Diameter": LOCX, "Arc Length": LOCX, "Closest Point": LOC,
    "Move Locator": LOC, "Annotate": LOC, "Curve to Curve": DEVX, "Curve to Surface": DEVX, "Surface to Surface": DEVX,
    "Surface Continuity": DEV, "Curve Continuity": DEV,
    "Highlights": "Highlights, Curvature, Contour, Horizon", "Curvature": "Highlights, Curvature, Contour, Horizon",
    "Gap Check": "Surface and Curve Continuity, Highlights",
    "Min/Max Curvature": "Min/Max Curvature and Mass Properties", "Mass Properties": "Min/Max Curvature and Mass Properties",
    "Point": "Construction", "Vector": "Construction", "Plane": "Construction", "Set Construction Plane": "Construction",
    "Toggle Construction Plane": "Construction", "Grid Preset": "Construction", "Pick Chain": "Pick Chain with Position",
    "Grow Current Selection": "Pick Chain with Position", "Shrink Current Selection": "Pick Chain with Position",
    "Transform": "Move, Rotate, Scale, Non-p Scale", "Mesh Merge": "Mesh Merge, Mesh Weld Vertices", "Mesh Weld Vertices": "Mesh Merge, Mesh Weld Vertices", "Blend Point": "Blend Curve Edit",
    **{f"Blend Constraint G{g}": "Blend Constraint G0 / G1 / G2 / G3 / G4" for g in range(5)},
    **{n: "Blend Curve Degree 1 / 2 / 3 / 5 / 7" for n in ["Blend Curve Degree 1", "Blend Curve Degree 2", "Blend Curve Degree 3", "Blend Curve Degree 5", "Blend Curve Degree 7", "Blend Curve Shape Type Relaxed", "Blend Curve Shape Type Tight", "Blend Curve Uniform"]},
    "Blend Pt Make Master": "Blend Curve Toolbox settings",
    **{n: "Blend Curve Toolbox, compared" for n in ["Blend Curve Planarize", "Blend Curve Chord", "Blend Curve Add Points",
                                                        "Blend Constraint Interp Location", "Blend Constraint Interp Direction", "Blend Constraint Directed",
                                                        "Blend Constraint Parallel"]},
    **{n: "Lattice Rig, Toggle" for n in ["Lattice Rig", "Toggle Lattice Engage State", "Split Lattice Edge"]},
    **{n: "Twist Rig / Bend Rig" for n in [                                              "Delete Lattice Edge", "Center Lattice Pivot", "Lattice Clear Selection", "Revert Lattice Rig", "Commit Lattice Rig",
                                              "Conform Rig"]},
    "Toggle Non Proportional View": "Set Non Proportional View",
    "Show Pick Mask": "Transformer Rig, Add Flexible Targets", "Align": "Align (G0", "Pick Visible": "Pick Mask", "Soft Proportional Modification": "Soft Proportional Modification", "Proportional Mod": XFORM,
    "Move CV Normal": XFORM, "Set Pivot": XFORM, "Center Pivot": XFORM, "Zero Transforms": XFORM,
}
PICK_MODES = {"Nothing", "Object", "Component", "Template", "CV", "Hull", "Edge", "Face", "Face Loop", "Curve on Surface", "Cloud",
              "All Objects/Lights", "Pick by Shader", "Pick by Layer", "Curves", "Surfaces", "Locator"}
NONE = set()


def items_of(name):
    name = re.sub(r"\([^)]*\)", lambda m: m.group(0) if re.match(r"\((three|two) Point\)", m.group(0)) else "", name)
    return [x.strip().rstrip(".").lower() for x in re.split(r",|\band\b", name) if x.strip()]


def find(label):
    if label in NONE:
        return None
    want = "Pick Mask" if label in PICK_MODES else ALIAS.get(label)
    low = label.lower()
    for st, name, full in entries:
        if want is not None:
            if name.startswith(want):
                return st, full
        elif low in items_of(name):
            return st, full
    if want is None:
        for st, name, full in entries:
            if re.search(r"(?<![\w-])" + re.escape(low) + r"(?![\w-])", name.lower()):
                return st, full
    return None


def detail(full):
    t = re.sub(r"\s+", " ", full).replace("`", "").strip()
    return (t[:277].rsplit(" ", 1)[0] + " ...") if len(t) > 280 else t


def version(full):
    """The latest version the tool's catalogue line names (when it last changed)."""
    vs = re.findall(r"\bv(\d+\.\d+\.\d+)", full)
    return max(vs, key=lambda s: tuple(map(int, s.split(".")))) if vs else ""


def alias_ref(full):
    m = re.search(r"alias_check/(\w+)\.md", full)
    if m:
        return m.group(1) + ".md"
    return "yes" if re.search(r"(?<![Nn]ot )(?<![Nn]ot yet )(checked|compared) (against|in|with) Alias", full) else ""


def row(group, name, status, full, built=True):
    return {"group": group, "tool": name, "status": status, "version": version(full),
            "alias_ref": alias_ref(full) if built else "", "detail": detail(full)}


rows, unmatched = [], []
RENAME = {"Options window at the bottom left changes the result": "Options window re-runs the tool",
          "Import / export on a par with the separate Surfcore IGES add-on": "Parity with the IGES add-on",
          "Controls ON/OFF for curves and surfaces": "Controls ON/OFF",
          "Trimmed surfaces in our own IGES export": "Trimmed IGES export",
          "Prompt line in the status bar": "Status-bar prompts"}
CORE = ["Snapping as in Alias", "Typed points", "Prompt line in the status bar", "Options window at the bottom left",
        "Option boxes", "Controls ON/OFF", "Box pick follows the pick mode", "IGES import", "Structured IGES import",
        "Import / export on a par", "Surfcore Exchange", "STEP export", "STEP import", "Trimmed surfaces in our own IGES export",
        "Units", "Speed on large models", "Degree under the mouse", "Security"]
for c in CORE:
    for st, name, full in entries:
        if name.startswith(c):
            short = re.split(r",| in v\d| \(", name)[0].rstrip(". ")
            short = RENAME.get(short, short)
            rows.append(row("Foundations", short, LEVEL[st], full))
            break
for gname, var in GROUPS:
    for e in ns[var]:
        if e[0] == "-":
            continue
        label = e[0]
        built = not (len(e) >= 2 and e[1] is None)
        hit = find(label)
        if not built:
            rows.append(row(gname, label, "missing", "Shown greyed out in the palette: not built yet.", False))
        elif hit is None:
            unmatched.append(label)
            rows.append(row(gname, label, "untracked", "Built and on the palette; no entry in the tool catalogue yet."))
        else:
            rows.append(row(gname, label, LEVEL[hit[0]], hit[1]))
    if gname == "Evaluate":
        for st, name, full in entries:
            if name.startswith("Diagnostic Shade > "):
                rows.append(row(gname, re.sub(r"\s*\(.*", "", name).split(" > ")[-1], LEVEL[st], full))

# Alias' menu commands (Delete, Windows menus: not on the palette)
MENUS = [("Menus", "Duplicate Object"), ("Menus", "Delete Construction History"), ("Menus", "Delete Construction Metadata"), ("Menus", "Clean Up"),
         ("Menus", "Information Window"), ("Menus", "History Visualizer")]
for gname, label in MENUS:
    hit = find(label)
    if hit is None:
        unmatched.append(label)
        rows.append(row(gname, label, "untracked", "Built (Alias menu command); no entry in the tool catalogue yet."))
    else:
        rows.append(row(gname, label, LEVEL[hit[0]], hit[1]))

rows.insert(len([r for r in rows if r["group"] == "Foundations"]), {
    "group": "Foundations", "tool": "Floating Tool Options", "status": "checked", "version": "0.122.0", "alias_ref": "",
    "detail": "The options of the last Surfcore tool float in a compact window of their own; changing one re-runs the "
              "tool; Trim Control shows there while Trim Surface runs. UI-tested on Surface Offset, Align, Rebuild "
              "Surface and Trim Surface. v0.490.0: compared with Alias 2027.1 (alias_check/TOOL_WINDOWS_2027.md): opens at the start of the tools "
              "with a control window, options count while a tool waits. Different: Move and Pick Object keep the last tool's options, Esc ends "
              "the tool, no Update / Undo All / Next (differences accepted by the user, 2026-12-28)."})
rows.insert(len([r for r in rows if r["group"] == "Foundations"]), {
    "group": "Foundations", "tool": "Palette icons and groups", "status": "checked", "version": "0.121.0", "alias_ref": "",
    "detail": "A line icon for every palette tool and tab, each of Alias' sub-groups in a box, Palette columns setting. "
              "Smoke test: every entry has its icon. v0.490.0: compared with Alias 2027.1 (alias_check/PALETTE_2027.md): order and sub-groups as "
              "Alias; Surfcore shows all members of a sub-group, its icons are its own."})
keys = [(r["group"], r["tool"]) for r in rows]
assert len(keys) == len(set(keys)), [k for k in keys if keys.count(k) > 1]
json.dump(rows, open(OUT, "w", encoding="utf-8"), ensure_ascii=False)
print(Counter(r["status"] for r in rows), len(rows), "alias refs", sum(1 for r in rows if r["alias_ref"]))
print("unmatched:", unmatched)

import runpy                                        # the GitHub board (docs/tool_status.md, docs/status/*.svg)
runpy.run_path(os.path.join(ROOT, "dev", "board_docs.py"), run_name="__main__")
