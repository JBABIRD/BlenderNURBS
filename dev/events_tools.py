# SPDX-License-Identifier: GPL-3.0-or-later
"""The palette's tools used as a person does it, with simulated input in a window of its own: the real palette button (drawn by palette.py in a
tab of its own), clicks on the inputs, the Tool Options window's own redo. The tools with their inputs are in dev/events_tools_list.py.

    python dev/run_checks.py --events dev/events_tools.py          (TOOLS="Skin,Rail Surface": only these; PART=1/4: a part of them;
                                                                    STEPS=esc,run,...: only these steps; UNITS=mm; ALL=1: also the lines that are ok; LOG=file: written while it runs)
For every tool:
    esc      started with nothing picked it waits; Enter with nothing picked says what is missing; a click on nothing changes nothing, a click picks,
             a click on nothing keeps the pick, Shift+click takes it off; Esc ends it and leaves everything as it was
    other    another tool started while it waits ends it
    run      a click on every input (and Enter): it runs and is the last operation
    options  every option in its window changed and set back, one after the other: it runs each time, leaves no old objects, and with the first
             values comes to the first result; the options named in the list must change the result; no option may do nothing unseen (listed)
    undo     Ctrl+Z gives the scene before the tool, Ctrl+Shift+Z the result again, and an option can be changed after that
    again    a second start with the inputs picked before: which options it begins with, and the same result with the same options
    go       the option box beside the button with the inputs picked, Go: the same as the button, with its own undo step
    query    Query Edit on the result changes nothing, an option changes it, the first value brings it back
    move     an input moved: the result follows; moved back: it is what it was
    box      the inputs picked with a box drag while it waits
    wrong    a mesh picked and Enter: a message, no traceback, nothing made
"""
import importlib
import json
import math
import os
import re
import sys
import time

import bpy
import numpy as np

sys.path.insert(0, os.path.join(TREE, "dev"))
import events_tools_list as cases  # noqa: E402

mods = {n: importlib.import_module(M + "." + n) for n in ("edges", "curveedit", "surfedit", "prompts", "palette", "picking", "floatopts", "history", "viewmath")}
ed, ce, prompts, palette, picking, fo = (mods[n] for n in ("edges", "curveedit", "prompts", "palette", "picking", "floatopts"))
OPTS = [x for x in os.environ.get("OPTS", "").split(",") if x]         # only these options
ALL = bool(os.environ.get("ALL"))
NOW = {"entry": None, "text": None, "redo": 0, "time": 0.0}
REPORTS = []                        # (operator, kind, text): what the tools said
ERRORS = []                         # tracebacks


def say(*text):
    """Printed (run_checks.py shows it at the end) and, with LOG=file, written there at once."""
    print(*text, flush=True)
    if os.environ.get("LOG"):
        with open(os.environ["LOG"], "a", encoding="utf-8") as f:
            print(*text, file=f)


class Tee:
    """Tracebacks go to the log and into ERRORS."""

    def __init__(self, f):
        self.f = f

    def write(self, s):
        if s.strip():
            ERRORS.append(s)
        return self.f.write(s)

    def __getattr__(self, n):
        return getattr(self.f, n)


class EVENTS_PT_tool(bpy.types.Panel):
    """The palette entry under test as palette.py draws it, at a place that is known"""
    bl_space_type, bl_region_type, bl_category, bl_label, bl_options = 'VIEW_3D', 'UI', "Events", "Events", {'HIDE_HEADER'}

    def draw(self, context):
        if NOW["entry"] is not None:
            self.layout.scale_y = 2.0
            palette.draw_entries(self.layout, context, [NOW["entry"]], 1)


def entry(label):
    for name in ("CURVES", "CURVE_EDIT", "KEYPOINT", "BLEND_CURVE", "OBJECT_EDIT", "SYMMETRY_DISPLAY", "SURFACES", "SURFACE_EDIT", "SUBDIVISION", "MESH",
                 "LOCATORS", "EVALUATE", "QCHECK", "DESIGN_HELPER", "TRANSFORM", "CONSTRUCTION", "VISUALIZATION", "PICK"):
        for e in getattr(palette, name):
            if e[0] == label:
                return name, e
    raise KeyError(label)


def op_class(idname):
    mod, fn = idname.split(".")
    return getattr(bpy.types, getattr(getattr(bpy.ops, mod), fn).get_rna_type().identifier)


def listen():
    """What the tools report and write into the status bar, the redos of the options window, the tracebacks."""
    sys.stderr = Tee(sys.stderr)
    get = bpy.types.Operator.__getattribute__

    def attribute(self, name):
        v = get(self, name)
        if name != "report":
            return v

        def report(kind, text):
            REPORTS.append((type(self).__name__, "".join(kind), text))
            v(kind, text)
        return report
    bpy.types.Operator.__getattribute__ = attribute
    set_status = prompts.set_status

    def status(context, text):
        NOW["text"] = text
        set_status(context, text)
    prompts.set_status = status
    redo = fo._redo

    def timed(wm):
        t = time.perf_counter()
        redo(wm)
        NOW["time"] = time.perf_counter() - t
        NOW["redo"] += 1
    fo._redo = timed
    if os.environ.get("TELL"):
        cca = prompts.ctrl_click_adds

        def told(context, event):
            r = cca(context, event)
            if event.type not in {'TIMER', 'MOUSEMOVE', 'TIMER_REPORT'} or r:
                print("event", event.type, event.value, event.mouse_x, event.mouse_y, r, flush=True)
            return r
        prompts.ctrl_click_adds = told


# ---------------------------------------------------------------------------- what is there, and what differs

SKIP_KEYS = {"sc_tool", "sc_own_name", "sc_controls", "sc_name", "sc_input", "_RNA_UI", "sc_report", "sc_fillet_check", "surfcore_built_from"}


def _num(v):
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return v
    if hasattr(v, "to_dict"):
        v = v.to_dict()
    if hasattr(v, "to_list"):
        v = v.to_list()
    return v


def picture():
    """Everything a tool can leave: places, CVs, keys, the display that is seen, visibility, layers."""
    bpy.context.view_layer.update()
    out = {}
    for o in bpy.context.scene.objects:
        d = {"type": o.type, "hidden": o.hide_get() or o.hide_viewport, "layers": sorted(c.name for c in o.users_collection),
             "parent": o.parent.name if o.parent else "", "place": [x for r in o.matrix_world for x in r]}
        for key in o.keys():
            if key not in SKIP_KEYS:
                d[key] = _num(o[key])
        if o.type == 'MESH' and len(o.data.vertices):
            co = np.empty(3 * len(o.data.vertices))
            o.data.vertices.foreach_get("co", co)
            co = co.reshape(-1, 3)
            d["seen"] = [len(co)] + [float(x) for x in np.concatenate([co.min(0), co.max(0), co.mean(0)])]
        # (the names of display meshes are free: what they belong to counts)
        out[o.parent.name + " display" if o.get("sc_display") and o.parent is not None else o.name] = d
    return out


def shown(name):
    """Is the object (or the one whose display that is) to be seen?"""
    o = bpy.data.objects.get(name.removesuffix(" display")) or bpy.data.objects.get(name)
    return o is not None and not o.hide_get()


def _far(a, b, tol):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted((set(a) | set(b)) - {"group", "run", "batch", "on"}):        # (numbers drawn anew at every run; what a curve on surface was checked with)
            if k not in a or k not in b:
                return f".{k} {'gone' if k not in b else 'new'}"
            r = _far(a[k], b[k], tol)
            if r:
                return f".{k}{r}"
        return ""
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        if len(a) != len(b):
            return f" length {len(a)} / {len(b)}"
        for i, (x, y) in enumerate(zip(a, b)):
            r = _far(x, y, tol)
            if r:
                return f"[{i}]{r}"
        return ""
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return "" if abs(a - b) <= tol * max(1.0, abs(a) * 1e-3) or a != a and b != b else f" {a:.9g} / {b:.9g}"
    return "" if a == b else f" {str(a)[:60]} / {str(b)[:60]}"


def differs(a, b, tol):
    """'' when both pictures are the same, else where they are not (the first few)."""
    out = [f"{n} {'gone' if n not in b else 'new'}" for n in sorted(set(a) ^ set(b))]
    for n in sorted(set(a) & set(b)):
        r = _far(a[n], b[n], tol)
        if r:
            out.append(n + r)
    return "; ".join(out[:4]) + (f" (+{len(out) - 4})" if len(out) > 4 else "")


def finite(pic):
    def walk(v):
        if isinstance(v, dict):
            return all(map(walk, v.values()))
        if isinstance(v, (list, tuple)):
            return all(map(walk, v))
        return not isinstance(v, float) or math.isfinite(v)
    return all(walk(d) for d in pic.values())


def other_values(op, name, k):
    """Values to try for an option: (value, ...). k: mm in scene units."""
    p = op.properties.bl_rna.properties[name]
    v = getattr(op.properties, name)
    if p.type == 'ENUM':
        ids = [e.identifier for e in p.enum_items]
        if p.is_enum_flag:
            return [{i for i in ids if i not in v} or {ids[0]}]
        return [i for i in ids if i != v][:6]
    if p.type == 'BOOLEAN':
        return [tuple(not x for x in v)] if p.is_array else [not v]
    if p.type == 'INT' and not p.is_array:
        return [x for x in (v + 1, v - 1) if p.soft_min <= x <= p.soft_max][:1]
    if p.type == 'FLOAT':
        def step(x):
            if p.unit == 'LENGTH':
                y = x * 1.3 if abs(x) > 1e-9 else 2 * k
            elif p.unit == 'ROTATION':
                y = x + 0.12
            else:
                y = x * 1.25 if abs(x) > 1e-9 else 0.2
            if y > p.hard_max or y > p.soft_max >= x:
                y = x * 0.7 if x else p.soft_max / 2
            return max(p.hard_min, y)
        return [tuple(step(x) for x in v)] if p.is_array else [step(v)]
    return []


def plain(v):
    if isinstance(v, set):
        return tuple(sorted(v))
    return tuple(v) if hasattr(v, "__len__") and not isinstance(v, str) else v


# ---------------------------------------------------------------------------- the run

def steps():
    from mathutils import Quaternion, Vector
    vm = mods["viewmath"]
    listen()
    bpy.utils.register_class(EVENTS_PT_tool)
    win = bpy.context.window_manager.windows[0]
    wm = bpy.context.window_manager
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    side = next(r for r in area.regions if r.type == 'UI')
    sp = area.spaces.active
    sp.show_region_ui = True
    if os.environ.get("UNITS") == "mm":
        bpy.context.scene.unit_settings.scale_length = 0.001
        sp.clip_start, sp.clip_end = 1.0, 100000.0
    k = 0.001 / bpy.context.scene.unit_settings.scale_length
    tol = 2e-4 * k
    rows, count, home = [], [0, 0], {x.name for x in bpy.data.collections}
    want_tools = [t.strip() for t in os.environ.get("TOOLS", "").split(",") if t.strip()]
    want_steps = [t.strip() for t in os.environ.get("STEPS", "").split(",") if t.strip()]
    todo = [c for c in cases.CASES if not want_tools or c["tool"] in want_tools or c.get("name") in want_tools]
    if os.environ.get("PART"):
        i, n = map(int, os.environ["PART"].split("/"))
        todo = todo[i - 1::n]
    yield 1.0
    with bpy.context.temp_override(window=win, area=area, region=region):
        side.active_panel_category = "Events"
        bpy.ops.surfcore.use_tool(tool="surfcore.pick_tool")
    yield 0.5

    def ui(op, *a, **kw):
        with bpy.context.temp_override(window=win, area=area, region=region):
            return op(*a, **kw)

    def send(kind, value, m, **mods_):
        win.event_simulate(type=kind, value=value, x=int(round(m[0])), y=int(round(m[1])), **mods_)

    def key(name, **mods_):
        m = free_spot()
        for v in ('PRESS', 'RELEASE'):
            send(name, v, m, **mods_)
            yield 0.08
        yield 0.15

    def click(m, **mods_):
        tell(m)
        send('MOUSEMOVE', 'NOTHING', m, **mods_)
        yield 0.06
        send('LEFTMOUSE', 'PRESS', m, **mods_)
        yield 0.05
        send('LEFTMOUSE', 'RELEASE', m, **mods_)
        yield 0.25

    def box(a, b, **mods_):
        send('MOUSEMOVE', 'NOTHING', a, **mods_)
        yield 0.1
        send('LEFTMOUSE', 'PRESS', a, **mods_)
        yield 0.05
        for i in range(1, 7):
            send('MOUSEMOVE', 'NOTHING', (a[0] + (b[0] - a[0]) * i / 6, a[1] + (b[1] - a[1]) * i / 6), **mods_)
            yield 0.05
        send('LEFTMOUSE', 'RELEASE', b, **mods_)
        yield 0.3
        send('MOUSEMOVE', 'NOTHING', (b[0] + 2, b[1]), **mods_)
        yield 0.3

    def limits():
        return region.x + 70, region.x + region.width - side.width - 10, region.y + 40, region.y + region.height - 60

    def free_spot():
        """A place in the view with nothing under it."""
        x0, x1, y0, y1 = limits()
        with bpy.context.temp_override(window=win, area=area, region=region):
            for fx, fy in ((0.02, 0.02), (0.98, 0.02), (0.02, 0.98), (0.98, 0.98), (0.5, 0.01), (0.5, 0.99)):
                m = (x0 + (x1 - x0) * fx, y0 + (y1 - y0) * fy)
                r = (m[0] - region.x, m[1] - region.y)
                if picking.pick_object_at(bpy.context, r, "OBJECT") is None and ed.edge_at(bpy.context, r) is None:
                    return m
        raise RuntimeError("no free place in the view")

    def px(p):
        q = vm.location_3d_to_region_2d(region, region.data, Vector(p))
        return None if q is None else (q.x + region.x, q.y + region.y)

    def spot(what, t=None):
        """Where to click to pick `what` ("name" or "name|edge"); t: near this part of a curve or edge (0 to 1), or (u, v) of a surface."""
        x0, x1, y0, y1 = limits()
        name, _, edge = what.partition("|")
        ob = bpy.data.objects[name]
        if edge:
            S = root.surface_tuple(ob, world=True)
            pts = [tuple(p) for p in cases.edge_points(sc, S, edge)]
        elif root.is_surface(ob):
            S = root.surface_tuple(ob, world=True)
            u, v = t or (0.5, 0.5)
            grid = sorted(((a, b) for a in np.linspace(0.04, 0.96, 24) for b in np.linspace(0.04, 0.96, 24)), key=lambda q: math.hypot(q[0] - u, q[1] - v))
            pts, t = sc.surface_eval(S, [cases.in_knots(S, *q) for q in grid])[0], None
        else:
            ch = root.display_child(ob) or ob
            pts = [tuple(ch.matrix_world @ v.co) for v in ch.data.vertices]
            pts = [tuple(np.array(a) + (np.array(b) - np.array(a)) * f) for a, b in zip(pts, pts[1:]) for f in (0.0, 0.25, 0.5, 0.75)] + pts[-1:]
        if t is not None:
            pts = sorted(pts, key=lambda p, n={tuple(p): i for i, p in enumerate(pts)}: abs(n[tuple(p)] / max(1, len(pts) - 1) - t))
        elif edge or not root.is_surface(ob):
            pts = sorted(pts, key=lambda p, n={tuple(p): i for i, p in enumerate(pts)}: abs(n[tuple(p)] / max(1, len(pts) - 1) - 0.5))
        with bpy.context.temp_override(window=win, area=area, region=region):
            for p in pts:
                m = px(p)
                if m is None or not (x0 <= m[0] <= x1 and y0 <= m[1] <= y1):
                    continue
                r = (m[0] - region.x, m[1] - region.y)
                got = ed.edge_at(bpy.context, r) if edge else picking.pick_object_at(bpy.context, r, "OBJECT")
                if got is not None and (tuple(got) == (name, edge) if edge else got.name == name):
                    return m
        raise RuntimeError(f"{what} cannot be clicked in this view")

    def tell(m):
        """For a click that did not do what it should: what is there."""
        if not os.environ.get("TELL"):
            return
        r = (m[0] - region.x, m[1] - region.y)
        with bpy.context.temp_override(window=win, area=area, region=region):
            got = picking.pick_object_at(bpy.context, r, "OBJECT")
        print("tell", m, got and got.name, [m_.bl_idname for m_ in win.modal_operators], len(wm.windows), prompts.waiting["tool"], bpy.context.mode,
              bpy.context.scene.surfcore_pick_mode, picked())

    def picked():
        out = {o.name for o in bpy.context.selected_objects if not o.get("sc_display")}
        return out | {a + "|" + b for a, b in ed.picked(bpy.context.scene)}

    def unpick():
        bpy.context.view_layer.update()
        for o in bpy.context.view_layer.objects:
            o.select_set(False)
        bpy.context.view_layer.objects.active = None
        ed.set_picked(bpy.context.scene, [])
        root.remember_selection(bpy.context.view_layer)

    def last():
        ops = wm.operators
        return ops[-1] if len(ops) else None

    def idle(most=8.0, least=0.3):
        """Until no tool runs any more and the options window has nothing to do."""
        yield least
        t = time.time()
        while time.time() - t < most:
            if (prompts.waiting["tool"] is None and (fo._st["snap"] is not None or last() is None)):
                break
            yield 0.1
        yield 0.15

    def press(label, options=False):
        """The palette button (or its option box)."""
        NOW["entry"] = entry(label)[1]
        side.tag_redraw()
        yield 0.25
        s = bpy.context.preferences.system.ui_scale
        m = (side.x + side.width * (0.803 if options else 0.4), side.y + side.height - 30 * s)
        NOW["at"] = m
        send('MOUSEMOVE', 'NOTHING', m)
        yield 0.08
        send('LEFTMOUSE', 'PRESS', m)
        yield 0.06
        send('LEFTMOUSE', 'RELEASE', m)
        yield 0.35

    def said_now():
        return [text[:80] for _n, _k, text in REPORTS][-2:]

    def change(name, value):
        """An option changed in the options window; its own timer runs the tool again. (seconds, ran?)"""
        op, n = last(), NOW["redo"]
        setattr(op.properties, name, set(value) if isinstance(value, tuple) and op.properties.bl_rna.properties[name].type == 'ENUM' else value)
        if plain(getattr(op.properties, name)) == dict(fo._st["snap"][1]).get(name) if fo._st["snap"] else False:
            NOW["ran"] = None                       # (the value is not taken: an update of the tool set it back)
            return
        t = time.time()
        while NOW["redo"] == n and time.time() - t < 6:
            yield 0.05
        NOW["ran"] = NOW["redo"] > n
        if os.environ.get("TELL"):
            print("change", name, value, "now", getattr(last().properties, name), "ran", NOW["ran"], round(time.time() - t, 2), said_now(), flush=True)
        yield 0.12

    def step_of(op):
        ui(op)
        yield 0.45

    for c in todo:
        label, name = c["tool"], c.get("name") or c["tool"]
        marks, fails = {}, 0
        tab, e = entry(label)
        idname = c.get("op") or (e[1] if isinstance(e[1], str) else e[1][c["kind"]][0])
        rna = op_class(idname).bl_rna.identifier
        t_start = time.time()

        def ok(step, good, what, got=""):
            nonlocal fails
            known = c.get("known", {}).get(what)
            count[not good] += 1
            marks[step] = marks.get(step, True) and bool(good)
            if not good:
                fails += 1
                say(f"FAIL {name} [{step}]: {what}  {got}{'  KNOWN: ' + known if known else ''}")
            elif ALL:
                say(f"ok   {name} [{step}]: {what}")

        def note(step, what):
            say(f"note {name} [{step}]: {what}")

        def clean(step, what):
            """No traceback since the last look."""
            text = "".join(ERRORS)
            ERRORS.clear()
            ok(step, "Traceback" not in text and "Error" not in text, what + ": no traceback", text.strip().splitlines()[-1:] if text else "")
            if "Traceback" in text and os.environ.get("TELL"):
                print(text, flush=True)

        def said(rest=False):
            """What the tools reported since the last look."""
            out = [f"{kind}: {text}" for _n, kind, text in REPORTS]
            ok("options", not any(x.startswith("ERROR") for x in out), "no error window over the view", out[-1:])
            REPORTS.clear()
            return out

        def scene():
            """A new scene with the inputs, seen from the front above, nothing picked, one undo step."""
            if bpy.context.mode != 'OBJECT':
                ui(bpy.ops.object.mode_set, mode='OBJECT')
            unpick()
            for o in list(bpy.data.objects):
                bpy.data.objects.remove(o)
            for col in [x for x in bpy.data.collections if x.name not in home]:
                bpy.data.collections.remove(col)
            bpy.context.view_layer.update()
            for data in (bpy.data.meshes, bpy.data.curves):
                for x in [x for x in data if not x.users]:
                    data.remove(x)
            bpy.context.scene.surfcore_pick_mode = "OBJECT"
            c["make"](cases.Maker(bpy, root, sc, ce, mods["surfedit"], k))
            root.remember_selection(bpy.context.view_layer)
            unpick()
            bpy.context.view_layer.update()
            pts = [o.matrix_world @ Vector(q) for o in bpy.context.scene.objects if o.type == 'MESH' for q in o.bound_box]
            pts = np.array([tuple(p) for p in pts])
            rv = region.data
            rv.view_perspective = 'ORTHO'
            rv.view_rotation = Quaternion(c.get("view", (0.88, 0.42, 0.08, 0.17))).normalized()
            mid = (pts.min(0) + pts.max(0)) / 2
            x0, x1, _y0, _y1 = limits()
            size = float(np.linalg.norm(pts.max(0) - pts.min(0)))
            rv.view_distance = c.get("zoom", 1.25) * size * region.width / max(1.0, x1 - x0) * 1.1
            off = ((region.x + region.width / 2) - (x0 + x1) / 2) / region.width        # (the middle of what the sidebar leaves free)
            rv.view_location = Vector(mid) + rv.view_rotation @ Vector((off * rv.view_distance * 1.44, 0, 0))
            rv.update()
            sp.shading.type = 'SOLID'

        def fresh():
            scene()
            yield 0.35
            if c.get("mode"):
                bpy.context.scene.surfcore_pick_mode = c["mode"]
            for x, v in c.get("set", {}).items():
                setattr(bpy.context.window_manager.operator_properties_last(idname), x, v)
            ui(bpy.ops.ed.undo_push, message="before " + name)
            if c.get("handles"):                        # (the rigs' handles take every press in the view until Esc)
                yield from key('ESC')
            REPORTS.clear()
            yield 0.15

        def pick_all(points=None):
            """The clicks on the inputs, in order; "ENTER" between them."""
            for p in points or c["picks"]:
                if p == "ENTER":
                    yield from key('RET')
                    continue
                if p in ("EDGE", "OBJECT"):
                    bpy.context.scene.surfcore_pick_mode = p
                    continue
                what, t = p if isinstance(p, tuple) else (p, None)
                yield from click(spot(what, t), ctrl=what in c.get("ctrl", ()))
            if c.get("enter", False):
                yield from key('RET')

        def run():
            """The tool from its button with clicks. The names it made."""
            had = set(picture())
            yield from press(label)
            yield from pick_all()
            yield from idle()
            NOW["new"] = set(picture()) - had

        def made():
            return NOW["new"]

        def do(step):
            return (not want_steps or step in want_steps) and step not in c.get("skip", ())
        first = [p for p in c["picks"] if p not in ("ENTER", "EDGE", "OBJECT")]
        first = [p if isinstance(p, tuple) else (p, None) for p in first]
        try:
            # ------------------------------------------------------------ esc
            yield from fresh()
            before = picture()
            ERRORS.clear()
            if do("esc"):
                yield from press(label)
                waits = prompts._shown["text"] == "palette" or prompts.waiting["tool"] is not None or any(m.bl_idname == rna for m in win.modal_operators)
                ok("esc", waits, "waits for picks", (prompts.waiting["tool"], said()))
                ok("esc", bool(NOW["text"]), "says what to pick")
                REPORTS.clear()
                yield from key('RET')
                ok("esc", bool(REPORTS), "Enter with nothing picked says something", (free_spot(), win.modal_operators.keys()))
                still = prompts._shown["text"] == "palette" or prompts.waiting["tool"] is not None or any(m.bl_idname == rna for m in win.modal_operators)
                ok("esc", still, "Enter with nothing picked: it goes on waiting", said())
                yield from click(free_spot())
                ok("esc", not picked(), "a click on nothing picks nothing", picked())
                if len(first) > 1 or c.get("enter"):
                    yield from click(spot(*first[0]))
                    ok("esc", picked() == {first[0][0]}, "a click picks the input", picked())
                    yield from click(free_spot())
                    ok("esc", picked() == {first[0][0]}, "a click on nothing keeps the pick", picked())
                    yield from click(spot(*first[0]), shift=True)
                    ok("esc", not picked(), "Shift+click takes it off", picked())
                    yield from click(spot(*first[0]))
                yield from key('ESC')
                yield 0.2
                ok("esc", prompts.waiting["tool"] is None and NOW["text"] is None and not any(m.bl_idname == rna for m in win.modal_operators),
                   "Esc ends it", (prompts.waiting["tool"], NOW["text"]))
                d = differs(before, picture(), tol)
                ok("esc", not d, "Esc leaves everything as it was", d)
                clean("esc", "waiting and Esc")
            # ------------------------------------------------------------ another tool
            if do("other"):
                unpick()
                yield from press(label)
                if len(first) > 1 or c.get("enter"):
                    yield from click(spot(*first[0]))
                other = "Curve Fillet" if label != "Curve Fillet" else "Skin"
                unpick()
                yield from press(other)
                o2 = entry(other)[1][1]
                late = 0.0                                  # (the tool that was left goes from Blender's list with its next event: under load that takes a moment)
                while late < 2.0 and any(m.bl_idname == rna for m in win.modal_operators):
                    late += 0.1
                    yield 0.1
                if late:
                    print(f"     {label} left the list {late:.1f} s later")
                ok("other", prompts.waiting["tool"] == o2 and not any(m.bl_idname == rna for m in win.modal_operators), f"{other} started: it ends",
                   (prompts.waiting["tool"], [m.bl_idname for m in win.modal_operators]))
                yield from key('ESC')
                d = differs(before, picture(), tol)
                ok("other", not d and prompts.waiting["tool"] is None, "nothing is left of either", d)
                clean("other", "another tool")
            # ------------------------------------------------------------ run
            yield from fresh()
            before = picture()
            yield from run()
            op = last()
            after = picture()
            good = op is not None and op.bl_idname == rna
            told = said()
            ok("run", good, "is the last operation after its picks", (op and op.bl_idname, prompts.waiting["tool"], picked(), told[-2:]))
            clean("run", "run")
            if not good:
                if differs(before, after, tol):         # (it did run, but not as an operation of its own)
                    yield from step_of(bpy.ops.ed.undo)
                    d = differs(before, picture(), tol)
                    ok("undo", not d, "Ctrl+Z takes it back", d)
                yield from key('ESC')
                raise StopIteration
            n = len([x for x in made() if x in bpy.data.objects])
            lo = c.get("new", 1)
            ok("run", n == lo if isinstance(lo, int) else n >= lo[0], f"makes {lo} objects", (sorted(x for x in made() if x in bpy.data.objects), told[-2:]))
            ok("run", bool(differs(before, after, tol)) or c.get("still"), "something changed", told[-2:])
            ok("run", finite(after), "all numbers finite")
            names = fo._visible(op)
            ok("run", fo.current(wm)[1] or not names, "its options can be changed")
            start = {x: plain(getattr(op.properties, x)) for x in names}
            # ------------------------------------------------------------ options
            did, same = {}, []
            if do("options"):
                for x in names:
                    if x in c.get("leave", ()) or OPTS and x not in OPTS:
                        continue
                    for v in other_values(last(), x, k):
                        yield from change(x, v)
                        if NOW["ran"] is None:
                            continue
                        now = picture()
                        text = said()
                        op = last()
                        what = f"{x} = {v if not isinstance(v, float) else round(v, 5)}"
                        ok("options", NOW["ran"] and op.bl_idname == rna, what + ": runs again", (op and op.bl_idname, text[-2:]))
                        if op is None or op.bl_idname != rna:
                            raise StopIteration
                        ok("options", finite(now), what + ": all numbers finite")
                        if NOW["time"] > 3:
                            note("options", f"{what}: {NOW['time']:.1f} s")
                        d = differs(after, now, tol)
                        did.setdefault(x, []).append(bool(d))
                        lost = [y for y in before if y not in now]
                        ok("options", not lost or c.get("eats"), what + ": the inputs are there", lost)
                        if made() and not differs(before, now, tol):
                            ok("options", bool(text), what + ": nothing made, and it says why", text[-2:])
                            note("options", f"{what}: makes nothing: {text[-1:]}")
                        elif not d:
                            same.append(what)
                        clean("options", what)
                    if plain(getattr(last().properties, x)) != start[x]:
                        yield from change(x, start[x])
                    d = differs(after, picture(), tol)
                    ok("options", not d, f"{x} set back: the first result", d)
                    said()
                for x, v, *alone in c.get("change", ()):       # (a third value: it need not change anything by itself)
                    if isinstance(v, str) and v.endswith("mm"):
                        v = float(v[:-2]) * k
                    yield from change(x, v)
                    d = differs(after, picture(), tol)
                    ok("options", d or alone, f"{x} = {v} changes the result", said()[-2:])
                if same:
                    note("options", "changed nothing alone: " + ", ".join(same))
                clean("options", "options")
            changed = picture()
            end = {x: plain(getattr(last().properties, x)) for x in names}
            # ------------------------------------------------------------ undo, redo
            if do("undo"):
                yield from step_of(bpy.ops.ed.undo)
                d = differs(before, picture(), tol)
                ok("undo", not d, "Ctrl+Z takes it back", d)
                yield from step_of(bpy.ops.ed.redo)
                d = differs(changed, picture(), tol)
                ok("undo", not d, "Ctrl+Shift+Z brings the result back", d)
                if d and os.environ.get("TELL"):
                    print("tell", sorted(changed), sorted(picture()))
                op, live = fo.current(wm)
                if op is not None and live and op.bl_idname == rna and c.get("change"):
                    yield 0.3
                    x, v = c["change"][-1][:2]
                    yield from change(x, start[x])
                    ok("undo", NOW["ran"] and bool(differs(changed, picture(), tol)) and len(picture()) == len(after), "an option changed after that", len(picture()))
                    yield from change(x, end[x])
                    d = differs(changed, picture(), tol)
                    ok("undo", not d, "and set back", d)
                clean("undo", "undo and redo")
            # ------------------------------------------------------------ a second start, the inputs picked before
            if do("again"):
                yield from fresh()
                yield from pick_before(c, first, click, spot)
                yield from press(label)
                if c.get("enter_again"):
                    yield from key('RET')
                yield from idle()
                op = last()
                good = op is not None and op.bl_idname == rna
                ok("again", good, "started with its inputs picked it runs at once", (op and op.bl_idname, prompts.waiting["tool"], said()[-2:]))
                if good:
                    begin = {x: plain(getattr(op.properties, x)) for x in names}
                    kept = [x for x in names if _far(begin[x], end[x], 1e-7) and x not in c.get("placed", ())]
                    saved = [x for x in kept if op.properties.bl_rna.properties[x].is_skip_save]
                    if kept:
                        note("again", f"begins with other options than the last run: {[(x, end[x], begin[x]) for x in kept]}; not remembered on purpose: {saved}")
                    ok("again", all(x in saved for x in kept), "the options of the last run are kept", [x for x in kept if x not in saved])
                    if not kept and not c.get("free_again"):
                        d = differs(changed, picture(), tol)
                        ok("again", not d, "and gives the same result", d)
                    d = differs({}, {}, tol)
                else:
                    yield from key('ESC')
                clean("again", "second start")
            else:
                yield from fresh()
                yield from run()
            result = picture()
            mine = [x for x in c.get("result", ()) if x in bpy.data.objects] or \
                [x for x in result if x not in before and x in bpy.data.objects]
            # ------------------------------------------------------------ the option box
            if do("go") and palette._has_options(idname, e[2] if len(e) > 2 else {}):
                keep = result
                yield from fresh()
                yield from pick_before(c, first, click, spot)
                yield from press(label, options=True)
                yield 0.3
                if os.environ.get("SHOT"):
                    ui(bpy.ops.screen.screenshot, filepath=os.path.join(os.environ["SHOT"], f"go_{name}.png"))
                for v in ('PRESS', 'RELEASE'):          # (Go is the button Enter presses)
                    send('RET', v, NOW["at"])
                    yield 0.1
                yield 0.5
                if c.get("enter_again") or prompts.waiting["tool"]:
                    yield from key('RET')
                yield from idle()
                op = last()
                had = picture()
                ok("go", op is not None and op.bl_idname == rna and bool(differs(before, had, tol)) or c.get("still"), "Go in the option box runs it",
                   (op and op.bl_idname, prompts.waiting["tool"], said()[-2:]))
                yield from step_of(bpy.ops.ed.undo)
                d = differs(before, picture(), tol)
                ok("go", not d, "Ctrl+Z takes that back", d)
                yield from key('ESC')
                clean("go", "option box")
                yield from fresh()
                yield from pick_before(c, first, click, spot)
                yield from press(label)
                if c.get("enter_again"):
                    yield from key('RET')
                yield from idle()
                d = differs(keep, picture(), tol)
                if d:
                    note("go", f"the options begin otherwise after the option box: {d}")
                result = picture()
                mine = [x for x in result if x not in before and x in bpy.data.objects] or mine
            # ------------------------------------------------------------ an input moved
            if do("move") and mine:
                src = c.get("move") or first[0][0].partition("|")[0]
                ob = bpy.data.objects[src]
                ui(bpy.ops.ed.undo_push, message="moving")
                was = ob.location.copy()
                crv = ce.world(ob) if c.get("bend") else None
                if crv:                             # (its ends stay: what has to touch goes on touching)
                    ce.replace_curve(ob, (*crv[:2], [(p[0], p[1], p[2] + 5 * k * (0 < i < len(crv[2]) - 1)) for i, p in enumerate(crv[2])], crv[3]))
                else:
                    ob.location = was + Vector((3 * k, 4 * k, 5 * k))
                yield 0.5
                now = picture()
                d = [x for x in mine if x in now and _far({a: b for a, b in result[x].items() if a != "sc_build"}, {a: b for a, b in now[x].items() if a != "sc_build"}, tol)]
                ok("move", bool(d) or c.get("no_history"), f"{src} moved: the result follows", mine)
                ob = bpy.data.objects[src]
                if crv:
                    ce.replace_curve(ob, crv)
                else:
                    ob.location = was
                yield 0.5
                d = differs(result, picture(), 5 * tol)
                ok("move", not d, "moved back: as it was", d)
                said()
                clean("move", "an input moved")
            # ------------------------------------------------------------ Query Edit
            if do("query") and mine:
                unpick()
                ob = bpy.data.objects[mine[0]]
                can = mods["history"].has_tool(ob)
                if not can:
                    note("query", f"{mine[0]}: Query Edit does not open the tool")
                    marks["query"] = None
                else:
                    ob.select_set(True)
                    bpy.context.view_layer.objects.active = ob
                    root.remember_selection(bpy.context.view_layer)
                    ui(bpy.ops.ed.undo_push, message="before Query Edit")
                    result = picture()
                    yield from press("Query Edit")
                    yield from idle(least=0.8)
                    op = last()
                    good = op is not None and op.bl_idname in (rna, c.get("query_op"))
                    ok("query", good, "Query Edit opens the tool", (op and op.bl_idname, said()[-2:]))
                    if good:
                        d = differs(result, picture(), 5 * tol)
                        ok("query", not d, "opening it changes nothing", d)
                        opened = {x: plain(getattr(op.properties, x)) for x in names if x in op.properties.bl_rna.properties}
                        for x, _v in [y[:2] for y in c.get("change", ()) if len(y) == 2]:
                            v = start[x] if _far(start[x], opened.get(x), 1e-7) else (_v if not (isinstance(_v, str) and _v.endswith("mm")) else float(_v[:-2]) * k)
                            yield from change(x, v)
                            now = picture()
                            ok("query", NOW["ran"] and bool(differs(result, now, tol)), f"{x} = {v}: changes the result", said()[-2:])
                            other = sorted(y for y in set(now) ^ set(result) if y in result or shown(y))        # (lines that are gone are hidden)
                            ok("query", not other or c.get("free_query"), f"{x} = {v}: no other objects", other)
                            yield from change(x, opened[x])
                            d = differs(result, picture(), 5 * tol)
                            ok("query", not d, f"{x} set back: as it was", d)
                        yield from step_of(bpy.ops.ed.undo)
                        d = differs(result, picture(), 5 * tol)
                        ok("query", not d, "undone: as it was", d)
                    clean("query", "Query Edit")
            # ------------------------------------------------------------ box drag
            if do("box"):
                yield from fresh()
                had = set(picture())
                yield from press(label)
                x0, x1, y0, y1 = limits()
                yield from box((x0 + 60, y0 + 20), (x1 - 40, y1 - 10))
                if c.get("enter") or prompts.waiting["tool"] and not c.get("goes_on"):       # (goes_on: it built and waits for the next inputs)
                    names_in = picked()
                    ok("box", {p for p, _t in first} <= names_in, "a box drag picks the inputs", names_in)
                    yield from key('RET')
                yield from idle()
                op = last()
                ok("box", op is not None and op.bl_idname == rna and (len(set(picture()) - had) > 0 or not made()), "it runs with them",
                   (op and op.bl_idname, prompts.waiting["tool"], said()[-2:]))
                yield from key('ESC')
                clean("box", "box drag")
            # ------------------------------------------------------------ wrong picks
            if do("wrong"):
                yield from fresh()
                wrongs = c.get("wrong") or [["Lump"]]
                for w in wrongs:
                    if "Lump" in w and "Lump" not in bpy.data.objects:
                        me = bpy.data.meshes.new("Lump")
                        me.from_pydata([(0, 0, 900 * k), (10 * k, 0, 900 * k), (0, 10 * k, 900 * k)], [], [(0, 1, 2)])
                        bpy.context.scene.collection.objects.link(bpy.data.objects.new("Lump", me))
                    unpick()
                    for x in w:
                        o = bpy.data.objects[x]
                        o.select_set(True)
                        bpy.context.view_layer.objects.active = o
                    root.remember_selection(bpy.context.view_layer)
                    ui(bpy.ops.ed.undo_push, message="wrong picks")
                    bef = picture()
                    REPORTS.clear()
                    yield from press(label)
                    yield from key('RET')
                    text = said()
                    ok("wrong", bool(text), f"{w} picked: it says something")
                    if text and ALL:
                        note("wrong", f"{w}: {text[-1][:200]}")
                    yield from key('ESC')
                    yield 0.2
                    d = differs(bef, picture(), tol)
                    ok("wrong", not d or c.get("wrong_makes"), f"{w} picked: nothing made", d)
                    clean("wrong", f"{w} picked")
        except StopIteration:
            pass
        except Exception as ex:             # noqa: BLE001  (the next tool shall run)
            import traceback
            traceback.print_exc(file=sys.stdout)
            ok("harness", False, f"stopped: {type(ex).__name__}: {ex}")
            yield from key('ESC')
        ERRORS.clear()
        prompts.new_tool(bpy.context) if prompts.waiting["tool"] else None
        rows.append((name, dict(marks), fails))
        say(f"TOOL {name:34} " + " ".join(f"{s}:{'-' if s not in marks else '?' if marks[s] is None else 'ok' if marks[s] else 'FAIL'}" for s in
                                             ("esc", "other", "run", "options", "undo", "again", "go", "query", "move", "box", "wrong"))
              + f"   {time.time() - t_start:.0f} s")
        yield 0.1
    say(f"{len(rows)} tools, {sum(1 for r in rows if not r[2])} without a failure")
    say(f"{count[0]} passed, {count[1]} failed")
    sys.stderr = sys.stderr.f


def pick_before(c, first, click, spot):
    """The inputs picked before the tool is started: a click, then Ctrl+clicks."""
    space = next(x for x in bpy.context.window.screen.areas if x.type == 'VIEW_3D').spaces.active
    space.show_region_hud = False               # (Adjust Last Operation of the last run can lie over the inputs)
    yield 0.2
    for i, (what, t) in enumerate(first):
        if "|" in what:
            bpy.context.scene.surfcore_pick_mode = "EDGE"
        yield from click(spot(what, t), ctrl=bool(i))
    if os.environ.get("SHOT"):
        with bpy.context.temp_override(window=bpy.context.window_manager.windows[0]):
            bpy.ops.screen.screenshot(filepath=os.path.join(os.environ["SHOT"], "before.png"))
