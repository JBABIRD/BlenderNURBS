# SPDX-License-Identifier: GPL-3.0-or-later
"""Locators > Deviation > Deviation Table (Alias: also Windows > Information): the values at the samples of the picked deviation locator.

As Alias 2027.1 (alias_check/DEVIATION_TABLE_2027.md): a row for every sample with the point, the point it is measured to and the values; a
value within its band is marked (Gap G0 from 0.001 mm, Angle G1 from 0.1 degrees, Curvature G2 from 0.1), the largest and smallest of a column
say MAX and min; Clip to Band shows only the marked rows, Reset Band puts the bands back; Save writes a file (here .csv); a click on a row shows
the place in the model with a red arrow; the table follows the model.
Surfcore's own: sorting by a column, Look At (the views go to the place), and the samples of a Deviation Map while one is shown and no
deviation locator is picked.

Locators: Curve to Curve, Curve to Surface, Surface to Surface, Mesh to Surface, Object to Plane, Angular Deviation (measured again at
their samples), Gap Check, Surface Continuity, Curve Continuity (their samples are stored in the locator, key "table"; those made by
older versions have none).
"""
import csv
import json

import bpy
import numpy as np
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, FloatProperty, IntProperty, StringProperty
from mathutils import Vector

LOC_KEY = "sc_locator"
COLUMNS = ("g0", "g1", "g2")
TITLES = {"g0": "Gap G0", "g1": "Angle G1", "g2": "Curvature G2"}
UNITS = {"g0": "mm", "g1": "deg", "g2": ""}
BAND = {"g0": (0.001, 1.0e15), "g1": (0.1, 90.0), "g2": (0.1, 1.0)}        # as Alias' Reset Band (mm, degrees, a ratio)
WIDE = 620                         # from this width on the list shows the points too (X1 .. Z2)
MOST = 5000                        # rows in the list (Save writes all)
RED = (1.0, 0.1, 0.1, 1.0)
# what is shown: "name" the locator's, "raw" its data, "table" {"P": n x 3 in scene units, "Q": the closest points or None, "g0" ...}
STATE = {"handle": None, "name": "", "raw": None, "table": None, "filling": False, "ends": {}}


def _mm(scene):
    from .units import mm_per_unit
    return mm_per_unit(scene)


def is_deviation(ob):
    """A locator whose samples the table can show."""
    if ob is None or LOC_KEY not in ob:
        return False
    try:
        d = json.loads(ob[LOC_KEY])
    except ValueError:
        return False
    return d.get("kind") in ("DEVIATION", "CONTINUITY") and ("table" in d or bool(d.get("live")))


def stored(P, mm, Q=None, **columns):
    """The entry "table" of a locator that is not measured again: places in scene units, values in mm, degrees and as a ratio."""
    out = {"P": [[round(float(x), 9) for x in p] for p in P]}
    if Q is not None:
        out["Q"] = [[round(float(x), 9) for x in q] for q in Q]
    for k, v in columns.items():
        out[k] = [round(float(x) * (mm if k == "g0" else 1.0), 9) for x in v]
    return out


def table_of(context, ob):
    """The samples of a deviation locator, or why there are none (str)."""
    d = json.loads(ob[LOC_KEY])
    t = d.get("table")
    if t is not None:
        return {k: np.array(v, dtype=float) for k, v in t.items()}
    live, mm = d.get("live") or {}, _mm(context.scene)
    if live.get("tool") == "ANG":
        from .angdev import rows_of
        rows = rows_of(context, live)
        if isinstance(rows, str) or not rows:
            return rows or "nothing is measured"
        return {"P": np.array([r[0] for r in rows]), "Q": np.array([r[2] for r in rows]), "g1": np.array([r[3] for r in rows])}
    if live.get("tool") == "PLANE":
        from .diagnose import to_plane_samples
        res = to_plane_samples(context, live)
        if isinstance(res, str):
            return res
        P, Q, dist = res
    elif live.get("tool") in ("CC", "CS", "SS", "MS", "QS", "SM"):
        from .diagnose import measure
        res = measure(context, live)
        if isinstance(res, str):
            return res
        P, Q, dist = res[:3]
    else:
        return "this locator has no samples"
    return {"P": np.asarray(P, dtype=float), "Q": np.asarray(Q, dtype=float), "g0": np.asarray(dist, dtype=float) * mm}


def table_of_map(context):
    """The samples of the Deviation Map (signed, as the map), or None when none is shown."""
    from . import devmap
    scene = context.scene
    if not getattr(scene, "surfcore_devmap", False):
        return None
    P, d = [], []
    for n in devmap.sets(scene)[0]:
        ob = bpy.data.objects.get(n)
        if ob is None:
            continue
        v = np.asarray(devmap.distances(ob, scene), dtype=float)
        on = np.isfinite(v)
        P.append(np.asarray(devmap._points(ob), dtype=float)[on])
        d.append(v[on])
    if not P or not sum(map(len, d)):
        return None
    return {"P": np.vstack(P), "g0": np.concatenate(d) * _mm(scene)}


def picked_locator(context):
    act = context.view_layer.objects.active
    for o in ([act] if act is not None and act.select_get() else []) + list(context.selected_objects):
        if is_deviation(o):
            return o
    return None


# --------------------------------------------------------------------------- rows

def columns(table=None):
    t = STATE["table"] if table is None else table
    return [c for c in COLUMNS if t is not None and c in t]


def band(wm, col):
    return getattr(wm, f"surfcore_devtab_{col}_min"), getattr(wm, f"surfcore_devtab_{col}_max")


def marks(wm, table):
    """{column: mask of the samples whose value lies in the column's band} (a map's signed distances by their size)."""
    out = {}
    for c in columns(table):
        lo, hi = band(wm, c)
        v = np.abs(table[c])
        out[c] = (v >= lo * (1.0 - 1e-6)) & (v <= hi * (1.0 + 1e-6))      # (the fields hold single precision)
    return out


def in_band(wm, table):
    """A mask of the samples with a value in its band."""
    on = np.zeros(len(table["P"]), dtype=bool)
    for m in marks(wm, table).values():
        on |= m
    return on


def ends(table, col):
    """The samples with the largest and the smallest value of a column (by size); None twice where all are the same."""
    v = np.abs(table[col])
    return (int(np.argmax(v)), int(np.argmin(v))) if len(v) and np.ptp(v) > 1e-9 else (None, None)


def order(wm, table):
    """The rows to show: numbers of samples, sorted, with Clip to Band only those in the band."""
    idx = np.arange(len(table["P"]))
    if wm.surfcore_devtab_clip:
        idx = idx[in_band(wm, table)]
    col = wm.surfcore_devtab_sort.lower()
    if col in table:
        idx = idx[np.argsort(np.abs(table[col][idx]), kind="stable")]
    return idx[::-1] if wm.surfcore_devtab_reverse else idx


def fill(context):
    """The list anew from STATE["table"]; the sample that was picked stays picked."""
    wm = context.window_manager
    rows, old = wm.surfcore_devtab_rows, picked_sample(wm)
    STATE["filling"] = True
    try:
        rows.clear()
        t = STATE["table"]
        if t is None:
            return
        mark = marks(wm, t)
        STATE["ends"] = {c: ends(t, c) for c in mark}
        idx = order(wm, t)[:MOST]
        for i in idx:
            r = rows.add()
            r.sample = int(i)
            for c in mark:
                setattr(r, "mark_" + c, bool(mark[c][i]))
        wm.surfcore_devtab_index = int(np.nonzero(idx == old)[0][0]) if old is not None and old in idx else -1
    finally:
        STATE["filling"] = False


def picked_sample(wm):
    i = wm.surfcore_devtab_index
    return wm.surfcore_devtab_rows[i].sample if 0 <= i < len(wm.surfcore_devtab_rows) else None


def show(context, ob):
    """The table of a locator (None: of the Deviation Map). Returns a reason (str) when there is none."""
    wm = context.window_manager
    t = table_of(context, ob) if ob is not None else table_of_map(context)
    if t is None or isinstance(t, str):
        return t or "there is no deviation locator"
    if STATE["name"] != (ob.name if ob is not None else ""):
        wm.surfcore_devtab_index = -1
    STATE.update(name=ob.name if ob is not None else "", raw=ob[LOC_KEY] if ob is not None else None, table=t)
    if wm.surfcore_devtab_sort.lower() not in t:
        wm["surfcore_devtab_sort"] = 0
    fill(context)
    return None


def follow(context):
    """After a change in the scene: the table of the locator picked now, or the same one measured again."""
    wm = context.window_manager
    if not getattr(wm, "surfcore_devtab_shown", False) or STATE["filling"]:
        return
    ob = next((o for o in context.selected_objects if o.name != STATE["name"] and is_deviation(o)), None) \
        or bpy.data.objects.get(STATE["name"])
    if ob is not None and LOC_KEY in ob:
        if (ob.name, ob[LOC_KEY]) != (STATE["name"], STATE["raw"]):
            why = show(context, ob)
            if why:
                STATE.update(name=ob.name, raw=ob[LOC_KEY], table=None)
                fill(context)
    elif STATE["name"]:                              # the locator was deleted
        STATE.update(name="", raw=None, table=None)
        fill(context)


def rows_text(wm):
    """The rows as shown (all of them, not only those the list has room for): [[...]] with a heading."""
    t, mm = STATE["table"], _mm(bpy.context.scene)
    cols = columns(t)
    out = [["Sample", "X mm", "Y mm", "Z mm"] + (["Closest X mm", "Closest Y mm", "Closest Z mm"] if "Q" in t else [])
           + [f"{TITLES[c]} {UNITS[c]}".strip() for c in cols]]
    for i in order(wm, t):
        out.append([int(i) + 1, *(round(float(x) * mm, 6) for x in t["P"][i]), *(round(float(x) * mm, 6) for x in t["Q"][i])] if "Q" in t
                   else [int(i) + 1, *(round(float(x) * mm, 6) for x in t["P"][i])])
        out[-1] += [round(float(t[c][i]), 9) for c in cols]
    return out


# --------------------------------------------------------------------------- operators

class SURFCORE_OT_deviation_table(bpy.types.Operator):
    """Deviation Table: the values at the samples of the picked deviation or continuity locator (or of the Deviation Map shown); a click
    on a row shows the place. Opens and closes the table"""
    bl_idname = "surfcore.deviation_table"
    bl_label = "Deviation Table"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        wm = context.window_manager
        ob = picked_locator(context)
        if wm.surfcore_devtab_shown and (ob is None or ob.name == STATE["name"]):
            close(context)
            return {'FINISHED'}
        if ob is None and table_of_map(context) is None:     # nothing picked: the only deviation locator there is
            every = [o for o in context.visible_objects if is_deviation(o)]
            ob = every[0] if len(every) == 1 else None
            if ob is None:
                self.report({'INFO'}, "Deviation Table: " + ("pick one of the deviation locators" if every else "there is no deviation locator"))
                return {'CANCELLED'}
        why = show(context, ob)
        if why:
            self.report({'INFO'}, f"Deviation Table: {why}")
            return {'CANCELLED'}
        wm.surfcore_devtab_shown = True
        _redraw()
        return {'FINISHED'}


def close(context):
    context.window_manager.surfcore_devtab_shown = False
    STATE.update(name="", raw=None, table=None)
    fill(context)
    _redraw()


class SURFCORE_OT_deviation_table_band(bpy.types.Operator):
    """Reset Band: the bands back to Alias' defaults"""
    bl_idname = "surfcore.deviation_table_band"
    bl_label = "Reset Band"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        wm = context.window_manager
        for c, (lo, hi) in BAND.items():
            setattr(wm, f"surfcore_devtab_{c}_min", lo)
            setattr(wm, f"surfcore_devtab_{c}_max", hi)
        return {'FINISHED'}


class SURFCORE_OT_deviation_table_look(bpy.types.Operator):
    """Look At: the views go to the place of the selected row"""
    bl_idname = "surfcore.deviation_table_look"
    bl_label = "Look At"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        from .visualclip import _views
        i = picked_sample(context.window_manager)
        if i is None or STATE["table"] is None:
            self.report({'INFO'}, "Deviation Table: click on a row first")
            return {'CANCELLED'}
        for area, rv3d in _views():
            rv3d.view_location = STATE["table"]["P"][i]
            area.tag_redraw()
        return {'FINISHED'}


class SURFCORE_OT_deviation_table_save(bpy.types.Operator):
    """Save: the rows as shown (sorted, with Clip to Band only those in the band) into a .csv file for a spreadsheet"""
    bl_idname = "surfcore.deviation_table_save"
    bl_label = "Save"
    bl_options = {'INTERNAL'}
    filepath: StringProperty(subtype='FILE_PATH')
    filter_glob: StringProperty(default="*.csv", options={'HIDDEN'})
    check_existing: BoolProperty(default=True, options={'HIDDEN'})

    def invoke(self, context, event):
        if not self.filepath:
            self.filepath = "deviation_table.csv"
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        if STATE["table"] is None:
            self.report({'INFO'}, "Deviation Table: there is nothing to save")
            return {'CANCELLED'}
        path = bpy.path.ensure_ext(bpy.path.abspath(self.filepath), ".csv")
        rows = rows_text(context.window_manager)
        try:
            with open(path, "w", encoding="utf-8", newline="") as f:
                csv.writer(f).writerows(rows)
        except OSError as e:
            self.report({'ERROR'}, f"Deviation Table: {e}")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Deviation Table: {len(rows) - 1} rows written to {path}")
        return {'FINISHED'}


# --------------------------------------------------------------------------- the window

class SurfcoreDevtabRow(bpy.types.PropertyGroup):
    sample: IntProperty()
    mark_g0: BoolProperty()
    mark_g1: BoolProperty()
    mark_g2: BoolProperty()


class SURFCORE_UL_devtab_rows(bpy.types.UIList):
    def draw_item(self, context, layout, _data, item, _icon, _active_data, _active_prop, _index=0):
        t = STATE["table"]
        if t is None or item.sample >= len(t["P"]):
            return
        i, row = item.sample, layout.row(align=True)
        row.label(text=str(i + 1))
        if context.region.width >= WIDE:
            for q in ("P", "Q"):
                for x in t[q][i] if q in t else ():
                    row.label(text=f"{float(x) * _mm(context.scene):.3f}")
        for c in columns(t):
            big, small = STATE["ends"].get(c, (None, None))
            cell = row.row(align=True)
            cell.alert = getattr(item, "mark_" + c)
            cell.label(text=f"{t[c][i]:.4f}" + (" MAX" if i == big else " min" if i == small else ""))


_SORTS = [("SAMPLE", "Sample", "In the order of the samples"), ("G0", "Gap", "By the size of the gap"),
          ("G1", "Tangent", "By the angle"), ("G2", "Curvature", "By the curvature difference")]


def _refill(_self, context):
    if not STATE["filling"]:
        fill(context)
        _redraw()


def _picked(_self, _context):
    _redraw()


def _redraw():
    for win in bpy.context.window_manager.windows:
        for a in win.screen.areas:
            if a.type in {'VIEW_3D', 'TEXT_EDITOR'}:
                a.tag_redraw()


def draw_control(layout, context):
    """The Deviation Table, at the top of the Surfacing sidebar while it is open."""
    wm = context.window_manager
    if not getattr(wm, "surfcore_devtab_shown", False):
        return
    b, t = layout.box(), STATE["table"]
    head = b.row()
    head.label(text="Deviation Table", icon='SPREADSHEET')
    head.operator("surfcore.deviation_table", text="", icon='X', emboss=False)
    if t is None:
        b.label(text="Pick a deviation locator")
        return
    cols = columns(t)
    b.label(text=f"{STATE['name'] or 'Deviation Map'}: {len(t['P'])} samples")
    row = b.row(align=True)
    row.prop(wm, "surfcore_devtab_sort", text="")
    row.prop(wm, "surfcore_devtab_reverse", text="", icon='SORT_DESC' if wm.surfcore_devtab_reverse else 'SORT_ASC')
    row = b.row(align=True)
    row.label(text="Sample")
    if context.region.width >= WIDE:
        for h in ("X1", "Y1", "Z1") + (("X2", "Y2", "Z2") if "Q" in t else ()):
            row.label(text=h)
    for c in cols:
        row.label(text=f"{TITLES[c]} {UNITS[c]}")
    b.template_list("SURFCORE_UL_devtab_rows", "", wm, "surfcore_devtab_rows", wm, "surfcore_devtab_index", rows=8)
    if len(wm.surfcore_devtab_rows) == MOST:
        b.label(text=f"The first {MOST} rows (Save writes all)")
    col = b.column(align=True)
    for c in cols:
        col.label(text=f"{TITLES[c]} Band" + (f" ({UNITS[c]})" if UNITS[c] else ""))
        row = col.row(align=True)
        row.prop(wm, f"surfcore_devtab_{c}_min", text="Min")
        row.prop(wm, f"surfcore_devtab_{c}_max", text="Max")
    row = b.row(align=True)
    row.prop(wm, "surfcore_devtab_clip", toggle=True)
    row.operator("surfcore.deviation_table_band")
    row = b.row(align=True)
    row.operator("surfcore.deviation_table_look")
    row.operator("surfcore.deviation_table_save")


def arrow(region, rv3d, p, size=34.0):
    """The red arrow at a place: (tip, tail, two barbs) in the region, or None behind the view."""
    from .viewmath import location_3d_to_region_2d
    q = location_3d_to_region_2d(region, rv3d, Vector(p))
    if q is None:
        return None
    tail = q + Vector((size, size))
    return q, tail, q + Vector((size * 0.45, size * 0.1)), q + Vector((size * 0.1, size * 0.45))


def _draw():
    ctx = bpy.context
    t, region, rv3d = STATE["table"], ctx.region, ctx.region_data
    i = picked_sample(ctx.window_manager) if t is not None and ctx.window_manager.surfcore_devtab_shown else None
    if i is None or rv3d is None or i >= len(t["P"]):
        return
    A = arrow(region, rv3d, t["P"][i])
    if A is None:
        return
    import gpu
    from gpu_extras.batch import batch_for_shader
    sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    sh.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
    sh.uniform_float("lineWidth", 3.0)
    sh.uniform_float("color", RED)
    tip, tail, a, b = ((v.x, v.y, 0.0) for v in A)
    batch_for_shader(sh, 'LINES', {"pos": [tail, tip, tip, a, tip, b]}).draw(sh)


CLASSES = (SurfcoreDevtabRow, SURFCORE_UL_devtab_rows, SURFCORE_OT_deviation_table, SURFCORE_OT_deviation_table_band,
           SURFCORE_OT_deviation_table_look, SURFCORE_OT_deviation_table_save)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    W = bpy.types.WindowManager
    W.surfcore_devtab_rows = CollectionProperty(type=SurfcoreDevtabRow)
    W.surfcore_devtab_index = IntProperty(default=-1, update=_picked)
    W.surfcore_devtab_shown = BoolProperty(default=False)
    W.surfcore_devtab_sort = EnumProperty(name="Sort", items=_SORTS, update=_refill, description="The rows' order")
    W.surfcore_devtab_reverse = BoolProperty(name="Reverse", default=False, update=_refill, description="The largest first")
    W.surfcore_devtab_clip = BoolProperty(name="Clip to Band", default=False, update=_refill, description="Only the values within the bands")
    for c, (lo, hi) in BAND.items():
        for end, v in (("min", lo), ("max", hi)):
            setattr(W, f"surfcore_devtab_{c}_{end}", FloatProperty(
                name=f"{TITLES[c]} Band {end.title()}", default=v, min=0.0, precision=4, update=_refill,
                description=f"{UNITS[c] or 'ratio'}; the values within the band are marked; Alias: from {lo:g}"))
    STATE["handle"] = bpy.types.SpaceView3D.draw_handler_add(_draw, (), 'WINDOW', 'POST_PIXEL')


def unregister():
    if STATE["handle"] is not None:
        bpy.types.SpaceView3D.draw_handler_remove(STATE["handle"], 'WINDOW')
    STATE.update(handle=None, name="", raw=None, table=None)
    W = bpy.types.WindowManager
    for p in ("rows", "index", "shown", "sort", "reverse", "clip", *(f"{c}_{e}" for c in BAND for e in ("min", "max"))):
        if hasattr(W, "surfcore_devtab_" + p):
            delattr(W, "surfcore_devtab_" + p)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
