# SPDX-License-Identifier: GPL-3.0-or-later
"""Qcheck > Surface Checker (Surfcore's own, user request 2026-12-30, not in Alias): the last check of a finished part against the limits of a phase
(Concept, Development, Class A, Final Release or one of the user's own): passed or not passed, and every fault with its place.

One click on a surface checks the object it sits in: the group (grouping.inner_group, never the whole imported file), or where it is in none every visible
surface joined to it over shared edges. Picked, visible and all surfaces as well. Check Model (Alias' tool) stays as it is.

What is measured is in the core (surfcheck.rs), what it means for a phase in surfacerules.py. The panel sits at the top of the sidebar while there is a
result; another phase or limit is judged at once from the same measurements. Nothing in the model is changed: accepted findings are kept as a value of the
scene (ACCEPT), the user's phases in the add-on's preferences. Compared here are the surfaces' real lengths in mm, whatever the scene's units are."""
import json
import sys
import time

import bpy
import numpy as np
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty, PointerProperty,
                       StringProperty)

from . import checkmodel
from . import surfacerules as rules

ACCEPT = "surfcore_surface_accept"          # on the scene: the findings the user accepts
MOST = 3000                                 # rows in the list
STATE = {"part": None, "before": None, "phase": None, "findings": [], "fixed": None, "edges": 0, "seconds": 0.0, "scope": "OBJECT", "picks": [],
         "title": "", "date": "", "uids": {}, "rows": [], "hl": [], "active": None, "marks": None, "areas": None, "h_view": None, "h_pixel": None}
SCOPES = [("OBJECT", "Object", "The group the picked surface sits in; in no group: every visible surface joined to it"),
          ("PICKED", "Picked", "The picked surfaces"), ("VISIBLE", "Visible", "Every visible surface"), ("ALL", "All", "Every surface of the scene")]
ADVICE = 'COLORSET_04_VEC'                    # a recommendation in the list: a blue mark
SIDES = 5.0                                 # seconds spent at most (and the last part's) on which side of a wall is the outside
LABELS = 40                                 # inversions with their depth written beside them
_loading = [False]


def _mm(context):
    from .units import mm_per_unit
    return mm_per_unit(context.scene)


# --------------------------------------------------------------------------- the phases

def _prefs():
    a = bpy.context.preferences.addons.get(__package__)
    return a.preferences if a is not None else None


def _kept():
    """What is kept in the preferences: {"phases": {name: phase}, "last": name}."""
    p = _prefs()
    try:
        d = json.loads(p.surface_phases) if p is not None and p.surface_phases else {}
        return {"phases": {n: rules.clean(x) for n, x in d.get("phases", {}).items()}, "last": str(d.get("last", rules.DEFAULT))}
    except (ValueError, TypeError, AttributeError):
        return {"phases": {}, "last": rules.DEFAULT}


def _keep(kept):
    p = _prefs()
    if p is not None:
        p.surface_phases = json.dumps(kept)
        bpy.context.preferences.is_dirty = True


def phases():
    """{name: phase}: the four of the add-on (as the user saved them), then the user's own."""
    out = rules.defaults()
    out.update(_kept()["phases"])
    return out


def current(wm=None):
    """The limits as they stand in the panel."""
    r = (wm or bpy.context.window_manager).surfcore_surface_rules
    return {"checks": {k: {"mode": getattr(r, k + "_mode"), "limit": round(float(getattr(r, k + "_limit")), 6) if rules.UNIT[k] else 0.0} for k in rules.KEYS},
            "design": round(r.design, 6), "search": round(r.search, 6), "flat": round(r.flat, 6), "lake": round(r.lake, 6), "recess": round(r.recess, 6)}


def load_phase(wm, name, keep=True):
    ph = phases()
    if name not in ph:
        name = rules.DEFAULT
    r, p = wm.surfcore_surface_rules, ph[name]
    _loading[0] = True
    try:
        for k in rules.KEYS:
            c = p["checks"][k]
            setattr(r, k + "_mode", c["mode"])
            if rules.UNIT[k]:
                setattr(r, k + "_limit", int(c["limit"]) if k in rules.WHOLE else c["limit"])
        r.design, r.search, r.flat, r.lake, r.recess, r.name_ = p["design"], p["search"], p["flat"], p["lake"], p["recess"], name
    finally:
        _loading[0] = False
    if keep and _kept()["last"] != name:
        _keep({**_kept(), "last": name})


def ready(wm):
    """The rules hold a phase (a new Blender has none loaded yet)."""
    if not wm.surfcore_surface_rules.name_:
        load_phase(wm, _kept()["last"], keep=False)


def changed(wm):
    """The limits in the panel are not those of the phase."""
    r = wm.surfcore_surface_rules
    p = phases().get(r.name_)
    return p is None or rules.clean(current(wm)) != rules.clean({**p, "checks": {k: {**c, "limit": round(c["limit"], 6) if rules.UNIT[k] else 0.0}
                                                                               for k, c in p["checks"].items()}})


def phase_name(wm):
    return wm.surfcore_surface_rules.name_ + (" (changed)" if changed(wm) else "")


def _rule_changed(_self, context):
    if not _loading[0] and STATE["part"] is not None:
        judge(context)


def _areas_changed(_self, context):
    STATE["areas"] = None
    checkmodel._redraw(context)


def _show_changed(_self, context):
    if not _loading[0]:
        fill(context)


# --------------------------------------------------------------------------- which surfaces

def _surfaces(obs):
    from . import is_surface
    out = {}
    for o in obs:
        if o.get("sc_display") and o.parent is not None:
            o = o.parent
        if is_surface(o):
            out[o] = True
    return list(out)


def _joined(context, picks, seen, search):
    """The surfaces of `seen` that hang together with `picks` over shared edges."""
    ck, at = _sc().SurfaceChecker(checkmodel.CORNER_DEG), []
    mm = _mm(context)
    for o in seen:
        try:
            ck.add(*_face(o, mm))
            at.append(o)
        except (ValueError, TypeError, KeyError, OverflowError):
            continue
    ck.prepare()
    links = {}
    for a, b, _s, _i in ck.edges(search, rules.SAME, []):
        links.setdefault(a, []).append(b)
        links.setdefault(b, []).append(a)
    todo = [i for i, o in enumerate(at) if o in picks]
    got = set(todo)
    while todo:
        for j in links.get(todo.pop(), ()):
            if j not in got:
                got.add(j)
                todo.append(j)
    return [o for i, o in enumerate(at) if i in got or o in picks]


def surfaces_for(context, scope, picks, search=0.5):
    """(surfaces, what they are called, how many hidden ones were left out)"""
    from .grouping import inner_group
    if scope == "ALL":
        obs = _surfaces(context.scene.objects)
        return obs, "all surfaces", 0
    if scope == "VISIBLE":
        return _surfaces(o for o in context.view_layer.objects if o.visible_get()), "visible surfaces", 0
    picks = _surfaces(picks)
    if scope == "PICKED" or not picks:
        return picks, picks[0].name if len(picks) == 1 else "picked surfaces", 0
    groups, alone = {}, []
    for o in picks:
        g = inner_group(o)
        if g is None:
            alone.append(o)
        else:
            groups[g] = True
    out, hidden = {}, 0
    if groups:
        def inside(o):
            p = o.parent
            while p is not None:
                if p in groups:
                    return True
                p = p.parent
            return False
        for o in _surfaces(context.view_layer.objects):
            if inside(o):
                if o.visible_get():
                    out[o] = True
                else:
                    hidden += 1
    if alone:
        rest = [o for o in _surfaces(o for o in context.view_layer.objects if o.visible_get()) if o not in out]
        out.update(dict.fromkeys(_joined(context, alone, rest, search)))
    names = [g.name for g in groups]
    title = names[0] if len(names) == 1 and not alone else alone[0].name + " and what it is joined to" if len(alone) == 1 and not names else \
        f"{len(names) + len(alone)} objects"
    return list(out), title, hidden


# --------------------------------------------------------------------------- the check

def _sc():
    from . import sc
    return sc


def _face(ob, mm):
    from .diagnose import face_of
    S, loops = face_of(ob)
    return (*S[:6], [(p[0] * mm, p[1] * mm, p[2] * mm) for p in S[6]], S[7]), loops


def _esc():
    """Esc was pressed in this Blender since the last call (it does not get to the tool while the tool works)."""
    if sys.platform != "win32" or bpy.app.background:
        return False
    import ctypes
    import os
    u = ctypes.windll.user32
    pid = ctypes.c_ulong()
    u.GetWindowThreadProcessId(ctypes.c_void_p(u.GetForegroundWindow()), ctypes.byref(pid))
    key = u.GetAsyncKeyState(0x1B)                          # (down now, or a short press between two calls)
    return pid.value == os.getpid() and bool(key & 0x8001)


def _b_side(context, part, picks, phase):
    """Inversions on the B side of a part with a wall thickness are none: the B side is hollow wherever the outside bulges. Where a wall lies behind one,
    Pick B-Side tells the two sides apart; the side that was clicked is the outside, else (or with both picked) the
    one that bulges more on the whole. What is not told apart within SIDES seconds stays in the list."""
    from . import bside
    at = {n: i for i, n in enumerate(part.names)}
    left = {part.names[h["on"][0]] for h in part.lakes if h["wall"] and h["on"] and rules.counted(h, phase) and not rules.designed(h, phase)}
    t0 = time.perf_counter()
    starts = [o.name for o in _surfaces(picks) if o.name in at]
    clicked, seen, back = set(starts), set(), set()
    for name in starts + sorted(left):
        if not left or time.perf_counter() - t0 > SIDES:
            break
        if name in seen or (name not in left and name not in clicked):
            continue
        seen.add(name)
        try:
            got, _w = bside.find(context, bpy.data.objects[name])
        except (ValueError, TypeError, KeyError, IndexError, RuntimeError) as e:
            print(f"surfcore: surface checker: sides of {name}: {e!r}")
            continue
        if got.problem or not got.other:
            left.discard(name)
            continue
        one, two = ([n for n in side if n in at] for side in (got.picked, got.other))
        bend = [sum(part.bend[at[n]] for n in side) for side in (one, two)]
        picked = [bool(clicked & set(side)) for side in (one, two)]
        back |= set(two if picked[0] > picked[1] or picked[0] == picked[1] and bend[0] <= bend[1] else one)
        left -= set(one) | set(two)
    for h in part.lakes:
        h["behind"] = sum(part.names[i] in back for i in h["on"]) > 0.5 * len(h["on"])


def run(context, scope, picks, again=False):
    """Check; the result goes into the panel. Returns the message, None when there is nothing to check, False when it was stopped with Esc."""
    from .visual import opposite
    t0 = time.perf_counter()
    wm = context.window_manager
    ready(wm)
    phase = current(wm)
    obs, title, hidden = surfaces_for(context, scope, picks, phase["search"])
    if not obs:
        return None
    mm = _mm(context)
    faces, part = [], rules.Part([o.name for o in obs])
    part.other = wm.surfcore_surface_outside == "OTHER"
    show = len(obs) > 200 and not bpy.app.background
    if show:
        wm.progress_begin(0, 1000)
        _esc()                                              # (a press from before does not count)
    try:
        for i, o in enumerate(obs):
            try:
                faces.append(_face(o, mm))
            except (ValueError, TypeError, KeyError, OverflowError):
                faces.append((None, None))
            if show and i % 128 == 127:
                wm.progress_update(int(350 * i / len(obs)))
                if _esc():
                    return False
        for at in rules.measuring(part, faces, [opposite(o) for o in obs], phase, checkmodel, _sc().SurfaceChecker):
            if show:
                wm.progress_update(int(350 + 650 * at))
                if _esc():
                    return False
        if any(h["wall"] for h in part.lakes):
            _b_side(context, part, phase=phase, picks=picks if scope in ("OBJECT", "PICKED") else [])
    finally:
        if show:
            wm.progress_end()
    STATE.update(before=STATE["part"] if again else None, part=part, scope=scope, picks=[o.name for o in _surfaces(picks)], title=title,
                 date=time.strftime("%Y-%m-%d %H:%M"), uids={o.name: o.session_uid for o in obs}, mm=mm)
    judge(context)
    STATE["seconds"] = time.perf_counter() - t0
    wm.surfcore_surface_shown = True
    return rules.verdict(STATE["findings"], phase_name(wm), len(part.names)) + f" ({len(part.names)} surfaces, {STATE['seconds']:.1f} s" + \
        (f", {hidden} hidden ones left out" if hidden else "") + ")"


def _accepted(scene):
    try:
        return [{**a, "anchor": np.array(a["anchor"], dtype=float)} for a in json.loads(scene.get(ACCEPT, "[]"))]
    except (ValueError, KeyError, TypeError):
        return []


def judge(context):
    """What the measurements mean for the phase in the panel."""
    part, phase = STATE["part"], current(context.window_manager)
    found, STATE["edges"] = rules.judge(part, phase)
    for f, i in zip(found, rules.pairs(_accepted(context.scene), found)):
        f["accepted"] = i is not None
    STATE["fixed"] = rules.compare(rules.judge(STATE["before"], phase)[0], found) if STATE["before"] is not None else None
    STATE["findings"], STATE["phase"] = found, phase
    part.behind = sum(h["behind"] and rules.counted(h, phase) for h in part.lakes)
    fill(context)


def _icon(f):
    return 'CHECKMARK' if f["accepted"] else ADVICE if rules.advice(f) else 'INFO' if f["mode"] == "INFO" else 'ERROR'


def fill(context):
    """The list and the marks of the checks that are shown."""
    wm = context.window_manager
    r, coll = wm.surfcore_surface_rules, wm.surfcore_surface_rows
    on = {k: k == "unread" or getattr(r, k + "_show") for k in rules.TITLE}
    STATE["rows"] = [i for i, f in enumerate(STATE["findings"]) if on[f["check"]]]
    STATE.update(hl=[], active=None, marks=None, areas=None)
    coll.clear()
    for i in STATE["rows"][:MOST]:
        f, it = STATE["findings"][i], coll.add()
        it.at = i
        it.text = rules.TITLE[f["check"]].split(" (")[0] + (f"  {f['text']}" if f["text"] else "")
        it.names = " / ".join(f["names"])
        it.word, it.value = rules.brief(f)
        it.tip = rules.tells(f)
        it.icon_ = _icon(f)
        it.new = f["state"] == "NEW"
    _loading[0] = True
    try:
        wm.surfcore_surface_index = -1
    finally:
        _loading[0] = False
    checkmodel._redraw(context)


def clear(context):
    wm = context.window_manager
    STATE.update(part=None, before=None, findings=[], fixed=None, rows=[], hl=[], active=None, marks=None, areas=None, uids={}, picks=[])
    wm.surfcore_surface_rows.clear()
    wm.surfcore_surface_shown = False
    checkmodel._redraw(context)


# --------------------------------------------------------------------------- one finding

def _object(name):
    """The surface of a finding, also when it got another name since."""
    ob, uid = bpy.data.objects.get(name), STATE["uids"].get(name)
    if ob is not None and (uid is None or ob.session_uid == uid or uid not in {o.session_uid for o in bpy.data.objects}):
        return ob
    return next((o for o in bpy.data.objects if o.session_uid == uid), None)


def _views(context):
    """The 3D view to move: the one the panel is in, else the largest."""
    if context.area is not None and context.area.type == 'VIEW_3D':
        return [context.area]
    areas = [a for w in context.window_manager.windows for a in w.screen.areas if a.type == 'VIEW_3D']
    return sorted(areas, key=lambda a: -a.width * a.height)[:1]


def look_at(context, f):
    """The view on a finding, from the same side as before."""
    mm = STATE["mm"]
    if f["lines"]:
        P = np.concatenate(f["lines"])
        size = min(1.5 * float(np.linalg.norm(np.ptp(P, axis=0))), 300.0)
    elif f["check"] in ("edge", "trim", "fold", "net"):
        size = max(40.0 * f["size"], 40.0)
    else:
        P = np.array(STATE["hl"], dtype=float).reshape(-1, 3) * mm
        size = 1.5 * float(np.linalg.norm(np.ptp(P, axis=0))) if len(P) else 100.0
    for a in _views(context):
        sp = a.spaces.active
        for rv in [sp.region_3d, *(sp.region_quadviews or ())]:
            if rv is None:
                continue
            near = 4.0 * sp.clip_start if rv.view_perspective != 'ORTHO' else 0.0       # (nearer the part would be cut away)
            rv.view_location = tuple(float(c) / mm for c in f["at"])
            rv.view_distance = max(size, 10.0) / mm if near == 0.0 else max(max(size, 10.0) / mm, near)
            if rv.view_perspective == 'CAMERA':
                rv.view_perspective = 'PERSP'
        a.tag_redraw()


def show(context, i, pick=True, zoom=True):
    """Pick the surfaces of finding `i`, look at the place, mark it."""
    from .prompts import _repick
    f = STATE["findings"][i]
    obs = [o for o in map(_object, f["names"]) if o is not None and o.name in context.view_layer.objects]
    STATE["active"], STATE["hl"] = i, []
    for o in obs:
        try:
            STATE["hl"] += checkmodel._outline(o)
        except (ValueError, TypeError, KeyError) as e:
            print(f"surfcore: surface checker: {o.name}: {e!r}")
    seen = [o for o in obs if o.visible_get()]
    if pick and seen and context.mode == 'OBJECT':
        _repick(context, seen)
    if zoom and f["check"] != "unread":
        look_at(context, f)
    checkmodel._redraw(context)
    return obs


def _index_changed(_self, context):
    wm = context.window_manager
    i = wm.surfcore_surface_index
    if not _loading[0] and 0 <= i < len(wm.surfcore_surface_rows):
        show(context, wm.surfcore_surface_rows[i].at, wm.surfcore_surface_pick, wm.surfcore_surface_zoom)


# --------------------------------------------------------------------------- operators

class SURFCORE_OT_surface_checker(bpy.types.Operator):
    """Surface Checker: check a finished part against the limits of a phase: G0 to G3, flipped, folded and duplicated surfaces, mini edges, inversions"""
    bl_idname = "surfcore.surface_checker"
    bl_label = "Surface Checker"
    bl_options = {'REGISTER', 'UNDO'}
    scope: EnumProperty(name="Check", items=SCOPES, default="OBJECT")

    def draw(self, context):
        L = self.layout
        L.use_property_split = True
        L.use_property_decorate = False
        L.prop(self, "scope")
        ready(context.window_manager)
        row = L.row()
        row.label(text="Phase")
        row.menu("SURFCORE_MT_surface_phase", text=phase_name(context.window_manager))

    def execute(self, context):
        from .prompts import _picked_inputs
        say = run(context, self.scope, _picked_inputs(context))
        if not say:
            self.report({'INFO'}, "Surface Checker: stopped" if say is False else "Surface Checker: no surfaces to check"
                        + (", pick one of the part" if self.scope in ("OBJECT", "PICKED") else ""))
            return {'CANCELLED'}
        self.report({'WARNING' if rules.faults(STATE["findings"]) else 'INFO'}, f"Surface Checker: {say}")
        return {'FINISHED'}


class SURFCORE_OT_surface_check_again(bpy.types.Operator):
    """Check the same surfaces again after corrections: what is fixed and what is new"""
    bl_idname = "surfcore.surface_check_again"
    bl_label = "Check Again"

    @classmethod
    def poll(cls, context):
        return STATE["part"] is not None and context.mode == 'OBJECT'

    def execute(self, context):
        context.view_layer.update()
        picks = [o for o in map(_object, STATE["picks"]) if o is not None]
        if not picks and STATE["scope"] in ("OBJECT", "PICKED"):        # (the picked one was deleted: any other of them)
            picks = [o for o in map(_object, STATE["part"].names) if o is not None and o.name in context.view_layer.objects]
            picks = picks if STATE["scope"] == "PICKED" else picks[:1]
        say = run(context, STATE["scope"], picks, again=True)
        if not say:
            self.report({'INFO'}, "Surface Checker: stopped, the result before stays" if say is False else "Surface Checker: the surfaces are gone")
            return {'CANCELLED'}
        self.report({'WARNING' if rules.faults(STATE["findings"]) else 'INFO'}, f"Surface Checker: {say}; {_since()}")
        return {'FINISHED'}


def _since():
    return f"{len(STATE['fixed'])} fixed, {sum(f['state'] == 'NEW' for f in STATE['findings'])} new" if STATE["fixed"] is not None else ""


class SURFCORE_OT_surface_finding(bpy.types.Operator):
    """The finding of the list"""
    bl_idname = "surfcore.surface_finding"
    bl_label = "Finding"
    bl_options = {'INTERNAL'}
    what: EnumProperty(items=[("SHOW", "Show", "Pick its surfaces and look at the place again"),
                              ("ACCEPT", "Accept", "Accept this finding: it no longer counts, also in later checks of this file. Again: it counts"),
                              ("NEXT", "Next", "The next finding"), ("PREVIOUS", "Previous", "The finding before")])

    @classmethod
    def description(cls, _context, props):
        return cls.bl_rna.properties["what"].enum_items[props.what].description

    def execute(self, context):
        wm = context.window_manager
        n, i = len(wm.surfcore_surface_rows), wm.surfcore_surface_index
        if self.what in ("NEXT", "PREVIOUS"):
            if n:
                wm.surfcore_surface_index = (i + (1 if self.what == "NEXT" else -1)) % n if i >= 0 else 0
            return {'FINISHED'}
        if not 0 <= i < n:
            self.report({'INFO'}, "Surface Checker: choose a finding in the list")
            return {'CANCELLED'}
        f = STATE["findings"][wm.surfcore_surface_rows[i].at]
        if self.what == "SHOW":
            show(context, wm.surfcore_surface_rows[i].at, True, True)
            return {'FINISHED'}
        if f["check"] == "unread" or f["check"] in rules.NOTED:
            self.report({'INFO'}, "Surface Checker: only faults can be accepted")
            return {'CANCELLED'}
        kept = _accepted(context.scene)
        if f["accepted"]:
            at = rules.pairs(kept, [f])[0]
            kept = [a for k, a in enumerate(kept) if k != at]
        else:
            kept.append(f)
        context.scene[ACCEPT] = json.dumps([{"check": a["check"], "names": a["names"], "anchor": [float(c) for c in a["anchor"]], "size": float(a["size"])}
                                            for a in kept])
        f["accepted"] = not f["accepted"]
        wm.surfcore_surface_rows[i].icon_ = _icon(f)
        wm.surfcore_surface_rows[i].tip = rules.tells(f)
        STATE["marks"] = STATE["areas"] = None
        checkmodel._redraw(context)
        return {'FINISHED'}


class SURFCORE_OT_surface_check_close(bpy.types.Operator):
    """Close the Surface Checker (the marks in the view go too)"""
    bl_idname = "surfcore.surface_check_close"
    bl_label = "Close"

    def execute(self, context):
        clear(context)
        return {'FINISHED'}


class SURFCORE_OT_surface_check_report(bpy.types.Operator):
    """Write a report: a page for the browser with summary, findings and limits, a text, or a table (CSV)"""
    bl_idname = "surfcore.surface_check_report"
    bl_label = "Write Report"
    filepath: StringProperty(subtype='FILE_PATH')
    kind: EnumProperty(name="Report", items=[("HTML", "HTML", "A page for the browser"), ("TXT", "Text", "Plain text"), ("CSV", "CSV", "A table: one line per finding")])
    filter_glob: StringProperty(default="*.html;*.txt;*.csv", options={'HIDDEN'})

    @classmethod
    def poll(cls, _context):
        return STATE["part"] is not None

    def invoke(self, context, _event):
        if not self.filepath:
            self.filepath = "surface_check.html"
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def check(self, _context):
        path = _ending(self.filepath, "." + self.kind.lower(), (".html", ".txt", ".csv"))
        changed_, self.filepath = path != self.filepath, path
        return changed_

    def execute(self, context):
        path = _ending(bpy.path.abspath(self.filepath), "." + self.kind.lower(), (".html", ".txt", ".csv"))
        text = report_text(context.window_manager, self.kind)
        try:
            with open(path, "w", encoding="utf-8-sig" if self.kind == "CSV" else "utf-8", newline="\n") as f:
                f.write(text)
        except OSError as e:
            self.report({'WARNING'}, f"Surface Checker: the report cannot be written: {e.strerror}")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Surface Checker: report written to {path}")
        return {'FINISHED'}


def _ending(path, want, known):
    for k in known:
        if path.lower().endswith(k):
            path = path[:-len(k)]
    return path + want


def report_text(wm, kind):
    info = {"name": phase_name(wm), "title": STATE["title"], "date": STATE["date"], "surfaces": len(STATE["part"].names), "edges": STATE["edges"]}
    return rules.report(kind, info, STATE["phase"], STATE["findings"], STATE["fixed"])


class SURFCORE_OT_surface_phase(bpy.types.Operator):
    """The phase the part is checked for"""
    bl_idname = "surfcore.surface_phase"
    bl_label = "Phase"
    bl_options = {'INTERNAL'}
    name: StringProperty(options={'SKIP_SAVE'})

    def execute(self, context):
        load_phase(context.window_manager, self.name)
        if STATE["part"] is not None:
            judge(context)
        checkmodel._redraw(context)
        return {'FINISHED'}


class SURFCORE_OT_surface_phase_save(bpy.types.Operator):
    """Save the limits in the panel as a phase (another name: a phase of your own)"""
    bl_idname = "surfcore.surface_phase_save"
    bl_label = "Save Phase"
    name: StringProperty(name="Name", options={'SKIP_SAVE'})

    def invoke(self, context, _event):
        self.name = self.name or context.window_manager.surfcore_surface_rules.name_
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        name = self.name.strip()[:60]
        if not name:
            self.report({'INFO'}, "Surface Checker: the phase needs a name")
            return {'CANCELLED'}
        kept = _kept()
        kept["phases"][name] = current(context.window_manager)
        kept["last"] = name
        _keep(kept)
        context.window_manager.surfcore_surface_rules.name_ = name
        checkmodel._redraw(context)
        self.report({'INFO'}, f"Surface Checker: phase {name} saved")
        return {'FINISHED'}


class SURFCORE_OT_surface_phase_restore(bpy.types.Operator):
    """Take back the user's limits: one of the four phases gets the add-on's starting values again, a phase of your own is deleted"""
    bl_idname = "surfcore.surface_phase_restore"
    bl_label = "Restore Default"

    def execute(self, context):
        wm = context.window_manager
        name, kept = wm.surfcore_surface_rules.name_, _kept()
        kept["phases"].pop(name, None)
        _keep(kept)
        load_phase(wm, name if name in rules.NAMES else rules.DEFAULT)
        if STATE["part"] is not None:
            judge(context)
        self.report({'INFO'}, f"Surface Checker: {name}: starting values" if name in rules.NAMES else f"Surface Checker: phase {name} deleted")
        checkmodel._redraw(context)
        return {'FINISHED'}


class SURFCORE_OT_surface_phase_export(bpy.types.Operator):
    """Write all phases with their limits to a file (JSON), for other computers and colleagues"""
    bl_idname = "surfcore.surface_phase_export"
    bl_label = "Export Phases"
    filepath: StringProperty(subtype='FILE_PATH')
    filter_glob: StringProperty(default="*.json", options={'HIDDEN'})

    def invoke(self, context, _event):
        if not self.filepath:
            self.filepath = "surface_checker_phases.json"
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, _context):
        path = _ending(bpy.path.abspath(self.filepath), ".json", (".json",))
        try:
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(rules.phases_text(phases()))
        except OSError as e:
            self.report({'WARNING'}, f"Surface Checker: the phases cannot be written: {e.strerror}")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Surface Checker: phases written to {path}")
        return {'FINISHED'}


class SURFCORE_OT_surface_phase_import(bpy.types.Operator):
    """Read phases with their limits from a file (JSON); phases of the same name are replaced"""
    bl_idname = "surfcore.surface_phase_import"
    bl_label = "Import Phases"
    filepath: StringProperty(subtype='FILE_PATH')
    filter_glob: StringProperty(default="*.json", options={'HIDDEN'})

    def invoke(self, context, _event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        try:
            with open(bpy.path.abspath(self.filepath), encoding="utf-8-sig") as f:
                new = rules.phases_read(f.read(2_000_000))
        except (OSError, ValueError) as e:
            self.report({'WARNING'}, f"Surface Checker: {e}")
            return {'CANCELLED'}
        kept = _kept()
        kept["phases"].update(new)
        _keep(kept)
        wm = context.window_manager
        load_phase(wm, wm.surfcore_surface_rules.name_ or rules.DEFAULT)
        if STATE["part"] is not None:
            judge(context)
        checkmodel._redraw(context)
        self.report({'INFO'}, f"Surface Checker: {len(new)} phase{'s' if len(new) != 1 else ''} read: {', '.join(new)}")
        return {'FINISHED'}


# --------------------------------------------------------------------------- the panel

class SURFCORE_MT_surface_phase(bpy.types.Menu):
    bl_label = "Phase"

    def draw(self, context):
        for i, n in enumerate(phases()):
            if i == len(rules.NAMES):
                self.layout.separator()
            self.layout.operator("surfcore.surface_phase", text=n).name = n


class SurfcoreSurfaceRow(bpy.types.PropertyGroup):
    at: IntProperty()
    text: StringProperty()
    names: StringProperty()
    word: StringProperty()
    value: StringProperty()
    tip: StringProperty()
    icon_: StringProperty()
    new: BoolProperty()


class SURFCORE_UL_surface_findings(bpy.types.UIList):
    def draw_item(self, context, layout, _data, item, _icon, _active_data, _active_propname, _index=0):
        # check and value whole at the usual width of the sidebar, the names get the rest (all of what a wider one has more)
        wide = max(1.0, context.region.width / (20.0 * context.preferences.system.ui_scale) - 2.0)
        one, two = min(0.42, 4.9 / wide), min(0.33, 3.7 / wide)
        row = layout.split(factor=one, align=True)
        row.label(text=item.word, icon='ADD' if item.new and item.icon_ == 'ERROR' else item.icon_ or 'ERROR')
        row = row.split(factor=two / (1.0 - one), align=True)
        row.label(text=item.value)
        row.label(text=item.names)

    def draw_filter(self, _context, layout):
        layout.prop(self, "filter_name", text="", icon='VIEWZOOM')

    def filter_items(self, _context, data, propname):
        items, q = getattr(data, propname), self.filter_name.lower()
        return [self.bitflag_filter_item if q in (i.text + " " + i.names).lower() else 0 for i in items] if q else [], []


def _rules_class():
    """The limits in the panel: a mode, a limit, a colour and a switch for the marks per check."""
    ann = {"name_": StringProperty()}
    modes = [("ON", "Check", "A finding counts: the part does not pass"), ("INFO", "Report Only", "Findings are listed, the part can pass"), ("OFF", "Off", "Not checked")]
    for k, title, unit, colour, tells in rules.CHECKS:
        ann[k + "_show"] = BoolProperty(name=title, default=k not in rules.NOTED, update=_show_changed, description=f"Show in the list and in the view: {tells}")
        ann[k + "_colour"] = FloatVectorProperty(name=title, subtype='COLOR', size=3, min=0.0, max=1.0, default=colour, update=_show_changed,
                                                 description="Colour of the marks")
        if k not in rules.KEYS:
            continue
        ann[k + "_mode"] = EnumProperty(name=title, items=modes, default="ON", update=_rule_changed, description=tells)
        if k in rules.WHOLE:
            ann[k + "_limit"] = IntProperty(name=title, default=1, min=0, max=10000, update=_rule_changed, description=tells)
        elif unit:
            ann[k + "_limit"] = FloatProperty(name=f"{title} ({unit})", default=1.0, min=0.0, soft_max=100.0, precision=3 if unit != "%" else 1,
                                              update=_rule_changed, description=tells)
    ann["design"] = FloatProperty(name="Design Edges from (deg)", default=5.0, min=0.0, max=180.0, precision=1, update=_rule_changed,
                                  description="Edges sharper than this over more than half their length are meant to be sharp: listed apart, no fault")
    ann["search"] = FloatProperty(name="Look for Gaps up to (mm)", default=0.5, min=0.001, soft_max=5.0, precision=2, update=_rule_changed,
                                  description="Surfaces whose edges are farther apart are no neighbours: the edge is a free border of the part. Used by the next check")
    ann["flat"] = FloatProperty(name="Flat from Radius (m)", default=100.0, min=0.001, soft_max=1000.0, precision=0, update=_rule_changed,
                                description="Curvatures that differ by less than that of this radius count as equal (G2, G3)")
    ann["lake"] = FloatProperty(name="Smallest Inversion (mm)", default=10.0, min=0.0, soft_max=200.0, precision=1, update=_rule_changed,
                                description="Inversions whose longer side is shorter than this are not listed")
    ann["recess"] = FloatProperty(name="Designed Hollows from (mm)", default=3.0, min=0.0, soft_max=50.0, precision=2, update=_rule_changed,
                                  description="Deeper hollows are meant to be there (number plate, handle cup, scoop): listed apart, no inversion")
    return type("SurfcoreSurfaceRules", (bpy.types.PropertyGroup,), {"__annotations__": ann, "__module__": __name__})


SurfcoreSurfaceRules = _rules_class()


def draw_control(layout, context):
    """The Surface Checker, at the top of the Surfacing sidebar while there is a result."""
    wm = context.window_manager
    if not getattr(wm, "surfcore_surface_shown", False) or STATE["part"] is None:
        return
    r, found = wm.surfcore_surface_rules, STATE["findings"]
    bad = rules.faults(found)
    box = layout.box()
    head = box.row()
    head.label(text="Surface Checker", icon='VIEWZOOM')
    head.operator("surfcore.surface_check_close", text="", icon='X', emboss=False)
    say = box.box().column(align=True)
    say.alert = bool(bad)
    say.label(text=rules.verdict(found, phase_name(wm), len(STATE["part"].names), short=True), icon='CANCEL' if bad else 'CHECKMARK')
    if rules.advices(found):
        row = say.row()
        row.alert = False
        row.label(text=rules.advices(found) + ": Inversions", icon=ADVICE)
    col = box.column(align=True)
    done = sum(f["accepted"] for f in found)
    col.label(text=f"{STATE['title']}: {len(STATE['part'].names)} surfaces, {STATE['edges']} edges, " + (f"{done} accepted" if done else f"{STATE['seconds']:.1f} s"))
    if STATE["fixed"] is not None:
        col.label(text=f"Since the last check: {_since()}")
    row = box.row(align=True)
    row.menu("SURFCORE_MT_surface_phase", text=phase_name(wm))
    row.operator("surfcore.surface_check_again", icon='FILE_REFRESH')
    if STATE["part"].used != rules.used_of(STATE["phase"]):
        box.label(text="Check Again to use the changed limits", icon='INFO')
    # a line per check; those without findings folded away
    num = rules.counts(found)
    asked = [c for c in rules.CHECKS if not (c[0] in rules.KEYS and STATE["phase"]["checks"][c[0]]["mode"] == "OFF")]
    none = [c for c in asked if not num.get(c[0]) and c[0] != "unread" and c[0] not in rules.NOTED]
    col = box.column(align=True)
    if none:
        row = col.row(align=True)
        row.alignment = 'LEFT'
        row.prop(wm, "surfcore_surface_clean", text=f"{len(none)} of {len(asked) - sum(c[0] == 'unread' or c[0] in rules.NOTED for c in asked)} checks without findings",
                 icon='DISCLOSURE_TRI_DOWN' if wm.surfcore_surface_clean else 'DISCLOSURE_TRI_RIGHT', emboss=False)
    for k, title, *_x in asked:
        n = num.get(k)
        if not n and not wm.surfcore_surface_clean:
            continue
        row = col.row(align=True)
        c = row.row(align=True)
        c.ui_units_x = 0.8
        c.prop(r, k + "_colour", text="")
        row.prop(r, k + "_show", text="", icon='HIDE_OFF' if getattr(r, k + "_show") else 'HIDE_ON', emboss=False)
        row.label(text=title)
        a, b, _done = n or (0, 0, 0)
        e = row.row()
        e.alignment = 'RIGHT'
        e.alert = bool(a)
        e.label(text=str(b) if k in rules.NOTED else f"{b} recommendation{'s' if b != 1 else ''}" if k == "inv" and b else str(a) + (f" + {b} noted" if a else "") if b and a else f"{b} noted" if b else str(a))
    box.template_list("SURFCORE_UL_surface_findings", "", wm, "surfcore_surface_rows", wm, "surfcore_surface_index", rows=7, item_dyntip_propname="tip")
    if len(STATE["rows"]) > MOST:
        box.label(text=f"The worst {MOST} of {len(STATE['rows'])}", icon='INFO')
    i = STATE["active"]
    row = box.row(align=True)
    row.operator("surfcore.surface_finding", text="", icon='TRIA_UP').what = "PREVIOUS"
    row.operator("surfcore.surface_finding", text="", icon='TRIA_DOWN').what = "NEXT"
    row.operator("surfcore.surface_finding", text="Show").what = "SHOW"
    on = i is not None and i < len(found) and found[i]["accepted"]
    row.operator("surfcore.surface_finding", text="Accept", depress=on).what = "ACCEPT"
    if i is not None and i < len(found):
        f = found[i]
        col = box.column(align=True)
        lim = rules.shown(f["check"], f["limit"])
        text = f"{'Inversion' if f['check'] == 'inv' else rules.TITLE[f['check']]}: {f['text']}" + (f", limit {lim}" if lim else "")
        for line in text.split(", ") if "fill" in f else (text,):       # (an inversion tells more than one line holds)
            col.label(text=line)
        for n in f["names"][:4]:
            col.label(text=n, icon='SURFACE_DATA')
    row = box.row(align=True)
    row.prop(wm, "surfcore_surface_pick", toggle=True)
    row.prop(wm, "surfcore_surface_zoom", toggle=True)
    row.prop(wm, "surfcore_surface_marks", toggle=True)
    if STATE["phase"]["checks"]["inv"]["mode"] != "OFF":
        _draw_inversions(box, wm)
    box.operator("surfcore.surface_check_report", icon='FILE_TEXT')
    row = box.row()
    row.prop(wm, "surfcore_surface_edit", icon='DISCLOSURE_TRI_DOWN' if wm.surfcore_surface_edit else 'DISCLOSURE_TRI_RIGHT', emboss=False)
    if wm.surfcore_surface_edit:
        _draw_limits(box, r)


def _draw_inversions(box, wm):
    part = STATE["part"]
    col = box.column(align=True)
    row = col.row(align=True)
    row.prop(wm, "surfcore_surface_hollow", toggle=True)
    row.prop(wm, "surfcore_surface_outside", text="")
    if part.other != (wm.surfcore_surface_outside == "OTHER"):
        col.label(text="Check Again to look from the other side", icon='INFO')
        return
    if part.hollow > 0.5:
        col.label(text=f"Hollow all over ({100.0 * part.hollow:.0f} %): seen from the inside?", icon='ERROR')
        col.label(text="Unify Object Normals, or choose the other side")
    if len(part.shown) > 0.2 * len(part.names):
        col.label(text=f"{len(part.shown)} normals point the other way: outside not sure", icon='ERROR')
        col.label(text="Unify Object Normals first")
    if part.behind:
        col.label(text=f"{part.behind} on the B side left out", icon='INFO')


def _draw_limits(box, r):
    for name, keys in (("Edges between Surfaces", ("g0", "g1", "g2", "g3")), ("Surfaces", ("inv", "flipped", "fold", "net", "dup", "edge", "sliver", "trim", "degen")),
                       ("CV Layout", rules.QUALITY)):
        col = box.column(align=True)
        col.label(text=name)
        for k in keys:
            row = col.split(factor=0.62, align=True)
            left = row.split(factor=0.5, align=True)
            left.label(text=rules.TITLE[k] + (f" {rules.UNIT[k]}" if rules.UNIT[k] in ("mm", "deg", "%") else ""))
            left.prop(r, k + "_mode", text="")
            v = row.row(align=True)
            v.enabled = getattr(r, k + "_mode") != "OFF"
            if rules.UNIT[k]:
                v.prop(r, k + "_limit", text="")
            else:
                v.label(text="none")
    col = box.column(align=True)
    col.prop(r, "lake")
    col.prop(r, "recess")
    col.prop(r, "design")
    col.prop(r, "search")
    col.prop(r, "flat")
    row = box.row(align=True)
    row.operator("surfcore.surface_phase_save", text="Save")
    row.operator("surfcore.surface_phase_restore", text="Restore Default" if r.name_ in rules.NAMES else "Delete")
    row = box.row(align=True)
    row.operator("surfcore.surface_phase_import", text="Import")
    row.operator("surfcore.surface_phase_export", text="Export")
    box.label(text="Starting values: rules of thumb, no standard")


# --------------------------------------------------------------------------- the marks in the view

def marks(wm):
    """{check: (line ends, points)} in scene units for the findings that are shown."""
    r, mm, out = wm.surfcore_surface_rules, STATE["mm"], {}
    for i in STATE["rows"]:
        f = STATE["findings"][i]
        if f["accepted"] or f["check"] == "unread":
            continue
        lines, points = out.setdefault(f["check"], ([], []))
        for P in f["lines"]:
            Q = (P / mm).astype(np.float32)
            lines.append(np.stack([Q[:-1], Q[1:]], axis=1).reshape(-1, 3))
        if f["check"] != "design":
            points.append(f["at"] / mm)
    return {k: (tuple(getattr(r, k + "_colour")), np.concatenate(ln) if ln else np.zeros((0, 3), np.float32), p) for k, (ln, p) in out.items()}


def _areas(wm):
    """[(corners in scene units, colours)] of the areas drawn over the surfaces: the hollow map (a valley light, stronger the less it is bulged along; a bowl
    strong), then the inversions that are shown."""
    r, mm, out = wm.surfcore_surface_rules, STATE["mm"], []
    m = STATE["part"].map
    hollow = wm.surfcore_surface_hollow and len(m)
    if hollow:
        t = m[:, 3:4]
        light, strong = np.array([0.45, 0.85, 1.0]), np.array(r.inv_colour)
        c = np.where(t >= 0.0, np.r_[strong, 0.75], np.concatenate([np.broadcast_to(light, (len(t), 3)), np.where(t < -1.0, 0.0, 0.22 + 0.4 * np.maximum(1.0 + t, 0.0) ** 1.5)], axis=1))
        out.append(((m[:, :3] / mm).astype(np.float32), c.astype(np.float32)))
    if wm.surfcore_surface_marks and not hollow:            # (the map has them, too)
        for i in STATE["rows"]:
            f = STATE["findings"][i]
            if not f["accepted"] and len(f.get("fill", ())):
                P = (f["fill"] / mm).astype(np.float32)
                out.append((P, np.broadcast_to(np.float32([*getattr(r, f["check"] + "_colour"), 0.55]), (len(P), 4))))
    return out


def _draw_areas(wm):
    import gpu
    from gpu_extras.batch import batch_for_shader
    from mathutils import Matrix
    if STATE["areas"] is None:
        found = _areas(wm)                                  # (the buffer is read row by row whatever the array's order says)
        STATE["areas"] = batch_for_shader(gpu.shader.from_builtin('SMOOTH_COLOR'), 'TRIS', {
            "pos": np.ascontiguousarray(np.concatenate([a for a, _c in found])),
            "color": np.ascontiguousarray(np.concatenate([c for _a, c in found]))}) if found else False
    if not STATE["areas"]:
        return
    rv = bpy.context.region_data
    gpu.state.depth_test_set('LESS_EQUAL')
    gpu.state.blend_set('ALPHA')
    gpu.state.face_culling_set('BACK')                      # (from outside only: the B side does not shine through)
    gpu.matrix.push()
    try:
        # a hair nearer to the eye than the surfaces, at the same place of the picture
        near = Matrix.Scale(0.997, 4) if rv is None or rv.is_perspective else Matrix.Translation((0.0, 0.0, 0.003 * rv.view_distance))
        gpu.matrix.load_matrix(near @ gpu.matrix.get_model_view_matrix())
        STATE["areas"].draw(gpu.shader.from_builtin('SMOOTH_COLOR'))
    finally:
        gpu.matrix.pop()
        gpu.state.face_culling_set('NONE')
        gpu.state.depth_test_set('NONE')
        gpu.state.blend_set('NONE')


def _draw_view():
    wm = bpy.context.window_manager
    if STATE["part"] is None:
        return
    _draw_areas(wm)
    if not wm.surfcore_surface_marks:
        return
    import gpu
    from gpu_extras.batch import batch_for_shader
    from . import dots
    sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    if STATE["marks"] is None:
        STATE["marks"] = [(k, c, batch_for_shader(sh, 'LINES', {"pos": ln}) if len(ln) else None, p) for k, (c, ln, p) in marks(wm).items()]
        STATE["marks"].sort(key=lambda m: m[0] != "design")
    gpu.state.depth_test_set('NONE')
    gpu.state.blend_set('ALPHA')

    def lines(batch, colour, width):
        sh.bind()
        sh.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
        sh.uniform_float("lineWidth", width)
        sh.uniform_float("color", colour)
        batch.draw(sh)
    if STATE["hl"]:
        lines(batch_for_shader(sh, 'LINES', {"pos": STATE["hl"]}), checkmodel.HIGHLIGHT, 1.5)
    for k, colour, batch, points in STATE["marks"]:
        if batch is not None:
            lines(batch, (*colour, 1.0), 1.5 if k == "design" else 4.0)
        dots.draw(points, 9.0, color=(*colour, 1.0))
    i = STATE["active"]
    if i is not None and i < len(STATE["findings"]):
        f = STATE["findings"][i]
        if f["check"] != "unread":
            dots.draw([f["at"] / STATE["mm"]], 15.0, color=(1.0, 1.0, 1.0, 1.0))
            dots.draw([f["at"] / STATE["mm"]], 10.0, color=(*getattr(wm.surfcore_surface_rules, f["check"] + "_colour"), 1.0))
    gpu.state.blend_set('NONE')


def _draw_depths(wm):
    """The depth beside the lowest point of the inversions that are shown."""
    import blf
    from .viewmath import location_3d_to_region_2d
    region, rv3d = bpy.context.region, bpy.context.region_data
    if STATE["part"] is None or not wm.surfcore_surface_marks or region is None or rv3d is None:
        return
    found = [i for i in STATE["rows"] if STATE["findings"][i]["check"] == "inv" and not STATE["findings"][i]["accepted"] and i != STATE["active"]]
    blf.size(0, 13)
    blf.enable(0, blf.SHADOW)
    blf.shadow(0, 5, 0.0, 0.0, 0.0, 1.0)
    blf.color(0, 1.0, 1.0, 1.0, 1.0)
    for i in found[:LABELS]:
        f = STATE["findings"][i]
        q = location_3d_to_region_2d(region, rv3d, tuple(f["at"] / STATE["mm"]))
        if q is not None:
            blf.position(0, q.x + 10, q.y + 8, 0)
            blf.draw(0, rules.brief(f)[1])
    blf.disable(0, blf.SHADOW)


def _draw_pixel():
    i, wm = STATE["active"], bpy.context.window_manager
    _draw_depths(wm)
    if STATE["part"] is None or i is None or i >= len(STATE["findings"]) or not wm.surfcore_surface_marks:
        return
    import blf
    from .viewmath import location_3d_to_region_2d
    region, rv3d, f = bpy.context.region, bpy.context.region_data, STATE["findings"][i]
    if region is None or rv3d is None or f["check"] == "unread":
        return
    q = location_3d_to_region_2d(region, rv3d, tuple(f["at"] / STATE["mm"]))
    if q is None:
        return
    lim = rules.shown(f["check"], f["limit"])
    text = " ".join(rules.brief(f)) if f["check"] in ("inv", "recess") else f"{rules.TITLE[f['check']]}  {f['text']}" + (f"  (limit {lim})" if lim else "")
    blf.size(0, 15)
    blf.enable(0, blf.SHADOW)
    blf.shadow(0, 5, 0.0, 0.0, 0.0, 1.0)
    blf.color(0, 1.0, 1.0, 1.0, 1.0)
    blf.position(0, q.x + 14, q.y + 12, 0)
    blf.draw(0, text)
    blf.disable(0, blf.SHADOW)


@bpy.app.handlers.persistent
def _on_load(_path):
    clear(bpy.context)


CLASSES = (SurfcoreSurfaceRules, SurfcoreSurfaceRow, SURFCORE_UL_surface_findings, SURFCORE_MT_surface_phase, SURFCORE_OT_surface_check_again,
           SURFCORE_OT_surface_finding, SURFCORE_OT_surface_check_close, SURFCORE_OT_surface_check_report, SURFCORE_OT_surface_phase,
           SURFCORE_OT_surface_phase_save, SURFCORE_OT_surface_phase_restore, SURFCORE_OT_surface_phase_export, SURFCORE_OT_surface_phase_import)
_PROPS = ("surfcore_surface_rules", "surfcore_surface_rows", "surfcore_surface_index", "surfcore_surface_shown", "surfcore_surface_pick",
          "surfcore_surface_zoom", "surfcore_surface_marks", "surfcore_surface_edit", "surfcore_surface_clean", "surfcore_surface_hollow", "surfcore_surface_outside")


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.utils.register_class(prepare(SURFCORE_OT_surface_checker))
    W = bpy.types.WindowManager
    W.surfcore_surface_rules = PointerProperty(type=SurfcoreSurfaceRules)
    W.surfcore_surface_rows = CollectionProperty(type=SurfcoreSurfaceRow)
    W.surfcore_surface_index = IntProperty(name="Finding", default=-1, update=_index_changed)
    W.surfcore_surface_shown = BoolProperty(default=False)
    W.surfcore_surface_pick = BoolProperty(name="Pick", default=True, description="A click on a finding picks its surfaces")
    W.surfcore_surface_zoom = BoolProperty(name="Zoom", default=True, description="A click on a finding moves the view to the place")
    W.surfcore_surface_marks = BoolProperty(name="Marks", default=True, description="Show the marks in the view", update=lambda _s, c: checkmodel._redraw(c))
    W.surfcore_surface_hollow = BoolProperty(name="Hollow Map", default=False, update=_areas_changed, description="Show where the outside of the skin is hollow: in one "
                                             "direction light (a valley), stronger the closer it is to becoming a lake, in every direction strong")
    W.surfcore_surface_outside = EnumProperty(name="Outside", default="NORMALS", update=lambda _s, c: checkmodel._redraw(c), description="Which side of the skin the "
                                              "inversions are looked for on", items=[
        ("NORMALS", "Outside: by Normals", "The side most of the surfaces' normals point to, as they are shown"),
        ("OTHER", "Outside: Other Side", "The side the normals do not point to")])
    W.surfcore_surface_clean = BoolProperty(name="Checks without Findings", default=False, description="List the checks that found nothing, too")
    W.surfcore_surface_edit = BoolProperty(name="Limits of the Phase", default=False, description="Every check and its limit; save, restore, import, export")
    STATE["h_view"] = bpy.types.SpaceView3D.draw_handler_add(_draw_view, (), 'WINDOW', 'POST_VIEW')
    STATE["h_pixel"] = bpy.types.SpaceView3D.draw_handler_add(_draw_pixel, (), 'WINDOW', 'POST_PIXEL')
    bpy.app.handlers.load_post.append(_on_load)


def unregister():
    for h in [h for h in bpy.app.handlers.load_post if getattr(h, "__module__", "") == __name__]:
        bpy.app.handlers.load_post.remove(h)
    for k in ("h_view", "h_pixel"):
        if STATE[k] is not None:
            bpy.types.SpaceView3D.draw_handler_remove(STATE[k], 'WINDOW')
            STATE[k] = None
    for p in _PROPS:
        if hasattr(bpy.types.WindowManager, p):
            delattr(bpy.types.WindowManager, p)
    bpy.utils.unregister_class(SURFCORE_OT_surface_checker)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
