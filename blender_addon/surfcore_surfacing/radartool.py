# SPDX-License-Identifier: GPL-3.0-or-later
"""Design Helper > Radar Area (user request 2026-12-30, Surfcore's own, no tool of Alias): areas of the skin at the car's corners that are good for a radar
behind them (lean, radius, no shut line), and whether a sensor's cone fits into one. An engineering requirement, no law. The maths is in radararea.py; reading,
timer and drawing in designhelper.py (this is one of its TOOLS)."""
import json

import bpy
import numpy as np
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty, StringProperty

from . import designhelper as dh
from . import radararea as ra

KEY = "RADAR"
MEMO = {"key": None, "corners": None}
MOST = 5                                                            # areas shown at each corner
dh.COLOURS.update(radar_good=(0.20, 0.85, 0.35), radar_upright=(1.0, 0.20, 0.15), radar_tight=(0.70, 0.30, 1.0), radar_line=(1.0, 0.85, 0.20), radar_area=(0.92, 1.0, 0.92),
                  radar_cone=(0.20, 0.80, 1.0), radar_bad=(1.0, 0.45, 0.10))


def settings(scene=None):
    return getattr(scene or bpy.context.scene, "surfcore_radar", None)


def on(scene):
    s = settings(scene)
    return bool(s and s.on)


def off(scene):
    settings(scene).on = False


def reset(scene):
    dh.unset(settings(scene), VALUES)


def _mm(scene):
    from .units import mm_per_unit
    return mm_per_unit(scene)


def spans(scene, _h):
    s, d = settings(scene), settings(scene).depth * _mm(scene) + 50.0
    return d if s.front else -1.0, d if s.rear else -1.0


def corner_name(end, side):
    return f"{'Front' if end > 0 else 'Rear'} {'Right' if side > 0 else 'Left'}"


def current(s):
    """The cone chosen, or None."""
    return s.cones[s.cone] if 0 <= s.cone < len(s.cones) else None


def given(c):
    """Does a cone have its opening angles?"""
    return c is not None and c.out + c.into > 1e-4 and c.up + c.down > 1e-4


def options(scene, _h):
    s, mm = settings(scene), _mm(scene)
    L, d = (lambda v: round(v * mm, 3)), dh.degrees
    lo, hi = sorted((d(s.angle_from), d(s.angle_to)))
    c = current(s)
    return {"ends": [e for e, a in ((1, s.front), (-1, s.rear)) if a], "sides": [e for e, a in ((-1, s.left), (1, s.right)) if a],
            "skin": {"lean": d(s.lean), "radius": L(s.radius), "low": L(s.low), "high": L(s.high), "depth": L(s.depth), "outer": L(s.outer), "pitch": max(1.0, L(s.pitch)), "bumper": s.bumper,
                     "angles": sorted({round(float(a), 3) for a in np.linspace(lo, hi, 3)})},
            "cone": {n: d(getattr(c, n)) for n in ("out", "into", "up", "down", "tilt")} | {n: L(getattr(c, n)) for n in ("width", "height", "gap")} if given(c) else None,
            "place": [s.place, s.chosen] + ([L(s.own_z), L(s.own_x)] if s.place == "OWN" else []), "facing": [s.facing, d(s.angle) if s.facing == "SET" else 0.0],
            "draw": {"map": s.map}}


def work(_scene, _h, parts, o):
    """The generator that ends with dict(corners [dict(end, side, corner, areas, map, shares)], cone (from radararea.place) or None, area, notes)."""
    k, out = o["skin"], {"corners": [], "cone": None, "area": None, "notes": []}
    named = any(p.role == "BUMPER" for p in parts)
    only = k["bumper"] and named
    key = tuple(p.mark for p in parts), json.dumps([k, o["ends"], o["sides"]])
    if MEMO["key"] == key:
        out["corners"] = MEMO["corners"]
    else:
        for end in o["ends"]:
            P = dh.within(parts, *((k["depth"] + 50.0, -1.0) if end > 0 else (-1.0, k["depth"] + 50.0)))
            if not P:
                continue
            for side in o["sides"]:
                c = ra.Corner(P, end, side, k["low"], k["high"], k["depth"],
                              (lambda p: p.role == "BUMPER") if only else (lambda p: p.role not in ("LAMP", "LENS", "WINDSCREEN", "GRILLE", "IGNORED")), k["outer"])
                yield
                yield from c.find_edges()
                A, m = yield from ra.areas.steps(c, k["angles"], 0.0, k["pitch"], k["lean"], k["radius"])
                n = np.bincount(m.grade.ravel(), minlength=6) if m is not None else np.zeros(6, int)
                all_ = max(1, n[:ra.EDGE].sum())
                out["corners"].append({"end": end, "side": side, "corner": c, "areas": A, "map": m, "shares": (n[ra.UPRIGHT] / all_, n[ra.TIGHT] / all_, int(n[:ra.EDGE].sum()))})
        MEMO.update(key=key, corners=out["corners"])
    if k["bumper"] and not named:
        out["notes"].append("Name the bumper in Car Setup: a radar does not look through metal. Until then all of the skin is looked at")
    if any(p.uv is None and p.role != "IGNORED" for p in parts):
        out["notes"].append("Meshes: their lean is taken from the triangles, their radius is not looked at")
    got = chosen(out, o["place"][1])
    out["area"] = got
    if o["cone"] is None or got is None:
        return out
    c = o["cone"]
    cone = ra.Cone(*(c[n] for n in ("out", "into", "up", "down", "width", "height", "gap")))
    corner, area = got[0], got[1]
    if o["facing"][0] == "SET":
        angles = [o["facing"][1]]
    else:
        angles = np.unique(np.concatenate([np.linspace(min(k["angles"]), max(k["angles"]), 5)])).tolist()
    at = None
    if o["place"][0] == "OWN":
        m = corner["map"]
        x = m.P[..., 0] - (corner["corner"].far + corner["end"] * o["place"][3])
        d = np.where(m.hit, np.hypot(x, m.P[..., 2] - o["place"][2]), np.inf)
        i = np.unravel_index(np.argmin(d), d.shape)
        at = m.P[i]
        area = None
    out["cone"] = yield from ra.place.steps(corner["corner"], cone, angles, c["tilt"], min(2.0, k["pitch"]), k["lean"], k["radius"], area, at)
    out["cone"]["at"] = at
    return out


def chosen(r, which):
    """(corner, area, number) of the area chosen, else of the largest of all; or None."""
    L = [(c, a, i) for c in r["corners"] for i, a in enumerate(c["areas"][:MOST])]
    for c, a, i in L:
        if f"{c['end']}|{c['side']}|{i}" == which:
            return c, a, i
    if which.endswith("|*"):                                        # (a corner without a good area: for an own place)
        for c in r["corners"]:
            if f"{c['end']}|{c['side']}|*" == which:
                return c, None, -1
    return max(L, key=lambda q: q[1]["width"] * q[1]["height"]) if L else None


def judged(r):
    """The place that is shown of a cone: the user's own, else the best."""
    q = r["cone"]
    return None if q is None else q["own"] if q["at"] is not None else q["best"]


def shown(_scene, _h, o, r):
    lines, marks, labels, fills, thin, pts = [], [], [], [], [], []
    k = o["skin"]
    q = judged(r)
    strong = 0.30 if q is not None else 0.55
    for c in r["corners"]:
        m, name = c["map"], corner_name(c["end"], c["side"])
        if m is None:
            continue
        way = 1.5 * m.beam.d
        if o["draw"]["map"]:
            for codes, colour in (((ra.UP, ra.DOWN), "radar_good"), ((ra.UPRIGHT,), "radar_upright"), ((ra.TIGHT,), "radar_tight")):
                fills.append((ra.quads(m, np.isin(m.grade, codes)), (*dh.COLOURS[colour], strong), tuple(way)))
        ok = (m.grade != ra.NONE) & (m.grade != ra.EDGE)
        for v in (k["lean"], -k["lean"]):
            S = [F for F in ra.level(m, m.lean, v, ok) if len(F) > 3]
            if S:
                lines.append((f"Lean {v:+g} {name}", "tool", "radar_line", [S]))
                F = max(S, key=len)
                labels.append((F[len(F) // 2], f"{v:+g}\u00b0", "radar_line", (0.0, 0.0, 1.0 if v > 0 else -1.0), None))
        for i, a in enumerate(c["areas"][:MOST]):
            n, (i0, i1, j0, j1) = a["map"], a["rect"]
            P = n.P
            F = np.concatenate([P[i0:i1 + 1, j0], P[i1, j0:j1 + 1], P[i0:i1 + 1, j1][::-1], P[i0, j0:j1 + 1][::-1]])
            F = F[np.append(True, np.linalg.norm(np.diff(F, axis=0), axis=1) > 1e-9)]
            lines.append((f"Radar Area {name} {i + 1}", "tool", "radar_area", [[F]]))
            labels.append((a["centre"], f"{i + 1}: {a['width']:.0f} x {a['height']:.0f}", "radar_area", None, None))
    if q is not None:
        m, (i, j), cone = q["map"], q["place"], q["cone"]
        P, b = m.P[i, j], m.beam
        S = P - cone.gap * b.d
        foot = ra.outline(m, cone, i, j)
        name = "radar_cone" if q["ok"] else "radar_bad"
        lines.append(("Radar Cone", "tool", name, [foot]))
        good = m.grade == (ra.UP if q["way"] > 0 else ra.DOWN)
        fills.append((ra.quads(m, q["foot"] & ~good), (*dh.COLOURS["radar_bad"], 0.8), tuple(2.5 * b.d)))
        fills.append((ra.quads(m, q["foot"] & good), (*dh.COLOURS["radar_cone"], 0.45), tuple(2.5 * b.d)))
        marks.append((P, name))
        t = cone.gap + 60.0
        far, near = cone.limits(np.array(t)), cone.limits(np.array(0.0))
        ring = lambda q_, s: np.array([S + s * b.d + x * b.w + y * b.h for x, y in ((q_[0], q_[2]), (q_[0], -q_[3]), (-q_[1], -q_[3]), (-q_[1], q_[2]))])
        A, B = ring(near, 0.0), ring(far, t)
        for R in (A, B):
            thin.append((np.array([p for n in range(4) for p in (R[n], R[(n + 1) % 4])]), name))
        thin.append((np.array([p for n in range(4) for p in (A[n], B[n])]), name))
        labels.append((P + (cone.limits(np.array(cone.gap))[2] + 10.0) * b.h, "big enough" if q["ok"] else "too small" if q["middle"] else "not good here", name, (0.0, 0.0, 1.0), None))
        for at, text in ((q["lean_at"], f"lean {abs(q['lean']):.1f}\u00b0"), (q["radius_at"], f"R {q['radius']:.0f}")):
            if at is not None:
                marks.append((at, "radar_line"))
                labels.append((at, text, "radar_line", None, None))
    for _n, _g, _c, S in lines:
        pts += [F for G in S for F in G]
    return {"lines": lines, "marks": marks, "labels": labels, "open": [], "areas": {}, "fills": fills, "thin": thin, "points": np.concatenate(pts) if pts else np.zeros((0, 3))}


# --------------------------------------------------------------------------- the box

def _sides(spare):
    """In words: the room, or what is missing."""
    names = ("outwards", "inwards", "above", "below")
    less = [f"{-v:.0f} mm missing {n}" for v, n in zip(spare, names) if v < 0]
    return "Too small: " + ", ".join(less) if less else "Big enough: " + ", ".join(f"{v:.0f} mm spare {n}" for v, n in zip(spare, names))


def verdict(r):
    """What is said about the cone: [(text, good or not or None)]."""
    q, c = judged(r), r["cone"]
    if q is None:
        return [("The cone goes through no good place", False)] if c is not None else []
    out = [(_sides(q["spare"]) if q["middle"] else "Not good here: the skin is not good where the middle of the beam goes through it", q["ok"])]
    if q["through"]:
        out.append((f"The skin turns through vertical in the area: {q['band']:.0f} mm in height are too upright. No place that holds both sides can pass", False))
    if not q["ok"] and q["edges"]:
        out.append(("A shut line or edge lies in the area", False))
    if not q["ok"] and q["holes"]:
        out.append(("The cone goes past the skin that may be used", False))
    m = q["map"]
    P = q["at"]
    out.append((f"Sensor turned {m.beam.angle:.0f}\u00b0, {P[2]:.0f} mm above the ground, {abs(P[0] - m.corner.far):.0f} mm behind the car's {'front' if m.beam.end > 0 else 'rear'}", None))
    if c["at"] is not None and not q["ok"]:
        if c["free"] is not None:
            D = c["free"][1] - c["at"]
            w = float(D @ m.beam.w)
            how = [f"{abs(D[2]):.0f} mm {'higher' if D[2] > 0 else 'lower'}"] if abs(D[2]) > 1.0 else []
            how += [f"{abs(w):.0f} mm further {'outwards' if w > 0 else 'inwards'}"] if abs(w) > 1.0 else []
            out.append((f"It fits {' and '.join(how) or 'here'}, turned {c['free'][2]:.0f}\u00b0", True))
        else:
            out.append(("It fits nowhere near here", False))
    if c["deep"] is not None:
        out.append((f"Fits up to {'more than ' if c['deep'] >= 299.5 else ''}{c['deep']:.0f} mm behind the skin", None))
    elif c["best"] is not None:
        out.append(("The opening is too large for the area at any distance", False))
    out.append((f"Least lean {abs(q['lean']):.1f}\u00b0, smallest radius {q['radius']:.0f} mm", None))
    return out


def draw_box(b, context, h):
    s = settings(context.scene)
    dh._head(b, "Radar Area", "surfcore.radar_area")
    row = b.row(align=True)
    for n in ("front", "rear", "left", "right"):
        row.prop(s, n, toggle=True)
    col = b.column(align=True)
    col.use_property_split = True
    for n in ("lean", "radius", "low", "high", "depth", "outer"):
        col.prop(s, n)
    r = col.row(align=True)
    r.prop(s, "angle_from", text="Sensor Turned")
    r.prop(s, "angle_to", text="")
    col.prop(s, "pitch")
    col.prop(s, "bumper")
    col.prop(s, "map")
    got = dh.tool_state(KEY).get("result")
    if got:
        now = got["area"]
        for c in got["corners"]:
            col = b.column(align=True)
            col.label(text=corner_name(c["end"], c["side"]))
            if not c["areas"]:
                up, tight, n = c["shares"]
                dh._wrapped(col, context, f"No good area: {100 * up:.0f} % too upright, {100 * tight:.0f} % too tight" if n else "No skin here")
                if n:
                    col.operator("surfcore.radar_choose", text="Own Place Here", depress=now is not None and now[0] is c).which = f"{c['end']}|{c['side']}|*"
            for i, a in enumerate(c["areas"][:MOST]):
                it = now is not None and now[1] is a
                col.operator("surfcore.radar_choose", text=f"{i + 1}: {a['width']:.0f} x {a['height']:.0f} mm", depress=it).which = f"{c['end']}|{c['side']}|{i}"
                if it:
                    dh._wrapped(col, context, f"{a['low']:.0f} to {a['high']:.0f} mm above the ground, square {a['square']:.0f}, leaning {'up' if a['way'] > 0 else 'down'} by at least "
                                              f"{a['lean']:.1f}\u00b0, smallest radius {a['radius']:.0f} mm, seen at {a['angle']:.0f}\u00b0")
    b.label(text="Sensor")
    col = b.column(align=True)
    for i, c in enumerate(s.cones):
        row = col.row(align=True)
        row.operator("surfcore.radar_cone", text="", icon='RADIOBUT_ON' if i == s.cone else 'RADIOBUT_OFF').do = f"USE {i}"
        row.prop(c, "name", text="")
        row.operator("surfcore.radar_cone", text="", icon='X').do = f"REMOVE {i}"
    col.operator("surfcore.radar_cone", text="Add Sensor", icon='ADD').do = "ADD"
    c = current(s)
    if c is not None:
        col = b.column(align=True)
        col.use_property_split = True
        for n in ("out", "into", "up", "down", "width", "height", "gap", "tilt"):
            col.prop(c, n)
        col.prop(s, "facing")
        if s.facing == "SET":
            col.prop(s, "angle")
        col.prop(s, "place")
        if s.place == "OWN":
            col.prop(s, "own_z")
            col.prop(s, "own_x")
            col.operator("surfcore.radar_place")
        col.prop(s, "check_angle")
        col.prop(s, "check_near")
    if not given(c):
        b.label(text="Cone not given: areas only", icon='INFO')
    elif got:
        col = b.column(align=True)
        for text, good in verdict(got):
            col.alert = good is False
            dh._wrapped(col, context, text)
            col = b.column(align=True)
        q = judged(got)
        if q is not None:
            for use, bad, text in ((s.check_angle, q["angle"] > dh.degrees(s.most_angle), f"Beam against the skin's normal: at most {q['angle']:.0f}\u00b0"),
                                   (s.check_near, q["nearest"] < s.least_near * _mm(context.scene), f"Sensor's face to the skin: at least {q['nearest']:.0f} mm")):
                row = b.row()
                row.alert = use and bad
                row.label(text=text, icon='BLANK1' if not use else 'ERROR' if bad else 'CHECKMARK')
            dh._wrapped(b, context, f"For information: skin against the sensor's face in plan view {q['plan']:.0f}\u00b0, least lean along the beam {q['beam_lean']:.1f}\u00b0")
    if got:
        for n in got["notes"]:
            dh._wrapped(b, context, n)
    b.label(text="Engineering requirement, no law")


# --------------------------------------------------------------------------- operators

class SURFCORE_OT_radar_area(bpy.types.Operator):
    """Radar Area: where the skin at the car's corners is good for a radar behind it: leaning at least 5 degrees from the vertical, no radius under 250 mm, no
    shut line inside; largest area first. With a sensor's opening angles: is the area big enough, where does it sit best. An engineering requirement, no
    law; a design aid, no proof of approval. Chosen again: off"""
    bl_idname = "surfcore.radar_area"
    bl_label = "Radar Area"
    bl_options = {'UNDO', 'INTERNAL'}

    def execute(self, context):
        s = settings(context.scene)
        s.on = not s.on
        dh._redraw()
        return {'FINISHED'}


class SURFCORE_OT_radar_choose(bpy.types.Operator):
    """The sensor is looked at in this area"""
    bl_idname = "surfcore.radar_choose"
    bl_label = "Choose Area"
    bl_options = {'INTERNAL'}
    which: StringProperty()

    def execute(self, context):
        s = settings(context.scene)
        s.chosen = self.which
        if self.which.endswith("*"):
            s.place = "OWN"
        return {'FINISHED'}


class SURFCORE_OT_radar_cone(bpy.types.Operator):
    """Sensors are kept by name in the file, each with its opening angles and size"""
    bl_idname = "surfcore.radar_cone"
    bl_label = "Sensor"
    bl_options = {'UNDO', 'INTERNAL'}
    do: StringProperty()

    @classmethod
    def description(cls, _context, properties):
        return {"A": "Another sensor. Its opening angles start empty: they come from the sensor's data sheet", "U": "Look at this sensor", "R": "Remove this sensor"}[properties.do[:1]]

    def execute(self, context):
        s = settings(context.scene)
        what, _x, i = self.do.partition(" ")
        if what == "ADD":
            names = {c.name for c in s.cones}
            c = s.cones.add()
            c.name = next(f"Sensor {n}" for n in range(1, len(names) + 2) if f"Sensor {n}" not in names)
            s.cone = len(s.cones) - 1
        elif what == "USE":
            s.cone = int(i)
        elif int(i) < len(s.cones):
            s.cones.remove(int(i))
            s.cone = max(0, min(s.cone - (s.cone > int(i)), len(s.cones) - 1))
        dh.look_again()
        dh._redraw()
        return {'FINISHED'}


class SURFCORE_OT_radar_place(bpy.types.Operator):
    """Click on the skin where the middle of the sensor's beam goes through it. Esc: as it was"""
    bl_idname = "surfcore.radar_place"
    bl_label = "Click on the Skin"
    bl_options = {'UNDO', 'INTERNAL'}

    def invoke(self, context, _event):
        from . import prompts
        if context.window is None:
            return {'CANCELLED'}
        self.end(context, False)
        prompts.running(self, self.end)
        context.window.cursor_modal_set('CROSSHAIR')
        context.workspace.status_text_set("Radar Area: click on the skin where the sensor looks through it. Esc: as it was")
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def end(self, context, status=True):
        if status and context.window is not None:
            context.window.cursor_modal_restore()
            context.workspace.status_text_set(None)

    def modal(self, context, event):
        from . import prompts
        if prompts.stopped(self):
            return {'CANCELLED'}
        if event.type in ('ESC', 'RIGHTMOUSE') and event.value == 'PRESS':
            self.end(context)
            return {'CANCELLED'}
        if event.type != 'LEFTMOUSE' or event.value != 'PRESS' or event.alt:
            return {'PASS_THROUGH'}
        got = prompts._viewport_at(context, event)
        if got is None:
            return {'PASS_THROUGH'}
        from . import viewmath
        from .borders import scene_ray_cast
        _win, _area, region = got
        at = event.mouse_x - region.x, event.mouse_y - region.y
        o, d = viewmath.region_2d_to_origin_3d(region, region.data, at), viewmath.region_2d_to_vector_3d(region, region.data, at)
        hit = scene_ray_cast(context, context.evaluated_depsgraph_get(), o, d)
        if not hit[0]:
            return {'RUNNING_MODAL'}
        self.end(context)
        return {'FINISHED'} if put(context, hit[1]) else {'CANCELLED'}


def put(context, point):
    """The own place at a point of the scene."""
    s, mm = settings(context.scene), _mm(context.scene)
    r = dh.tool_state(KEY).get("result")
    if not r or not r["corners"]:
        return False
    p = dh.moved(dh.frame(context.scene), np.array(point, float)[None])[0]
    c = min(r["corners"], key=lambda q: (abs(p[0] - q["corner"].far) + (1e6 if p[1] * q["side"] < 0 else 0.0)))
    s.chosen = f"{c['end']}|{c['side']}|" + ("0" if c["areas"] else "*")
    s.place = "OWN"
    s.own_z, s.own_x = p[2] / mm, abs(p[0] - c["corner"].far) / mm
    dh._redraw()
    return True


# --------------------------------------------------------------------------- settings

_L, _S = dh._length, dh._switch
NOT = "0: not given"


def _open(label, way):
    return FloatProperty(name=label, description=f"The sensor's opening angle {way} from its axis, from its data sheet. {NOT}", default=0.0, min=0.0, max=np.radians(85.0), subtype='ANGLE',
                         update=dh._changed)


class SurfcoreRadarCone(bpy.types.PropertyGroup):
    """A sensor: its opening from the axis on each side, the size of its face, where it sits. name: the property all groups of a collection have."""
    out: _open("Opening Outwards", "outwards (away from the car's middle)")
    into: _open("Inwards", "inwards")
    up: _open("Up", "upwards")
    down: _open("Down", "downwards")
    width: _L("width", 0.0, "Face Width", "The sensor's radiating face, sideways; the opening begins at its edges", min=0.0, max=0.5)
    height: _L("height", 0.0, "Face Height", "The sensor's radiating face, upright", min=0.0, max=0.5)
    gap: _L("gap", 0.0, "Behind the Skin", "From the middle of the sensor's face to the skin, along its axis", min=0.0, max=1.0)
    tilt: FloatProperty(name="Tilt Up", description="The sensor's axis tilted up (negative: down) from the horizontal", default=0.0, min=np.radians(-30.0), max=np.radians(30.0), subtype='ANGLE',
                        update=dh._changed)


VALUES = ("lean", "radius", "low", "high", "depth", "outer", "angle_from", "angle_to", "pitch", "bumper", "facing", "angle", "check_angle", "check_near", "most_angle", "least_near")


class SurfcoreRadar(bpy.types.PropertyGroup):
    on: BoolProperty(options={'HIDDEN'}, update=dh._changed)
    front: _S("Front", "The front corners")
    rear: _S("Rear", "The rear corners")
    left: _S("Left", "The left side")
    right: _S("Right", "The right side")
    lean: FloatProperty(name="Lean at Least", description="How far the skin has to lean from the vertical, up or down, one way all over the area, so that the beam is not thrown straight back "
                        "into the sensor. Measured on the skin itself (between its normal and the horizontal), however it is turned in plan view", default=np.radians(5.0), min=0.0,
                        max=np.radians(45.0), subtype='ANGLE', update=dh._changed)
    radius: _L("radius", 0.25, "Radius at Least", "The smallest radius of curvature the skin may have anywhere in the area", min=0.0, max=10.0)
    low: _L("low", 0.3, "From", "Areas are looked for from this height above the ground. Start value of Surfcore's, no requirement", min=0.0, max=3.0)
    high: _L("high", 1.0, "To", "Areas are looked for up to this height above the ground. Start value of Surfcore's, no requirement", min=0.0, max=3.0)
    depth: _L("depth", 0.9, "Behind Front / Rear", "Areas are looked for up to this far behind the car's front (ahead of its rear). Start value of Surfcore's, no requirement", min=0.05, max=3.0)
    outer: _L("outer", 0.4, "From the Centre", "Areas are looked for from this distance from the car's centre plane outwards: the sensors sit at the corners. Start value of Surfcore's, "
              "no requirement", min=0.0, max=3.0)
    angle_from: FloatProperty(name="From", description="How far the sensor's own face is turned outwards from the direction of travel (rear: from the car's rear). It says where the beam goes through "
                              "the skin and how large an area looks from there; the skin may be turned any other way", default=np.radians(45.0), min=0.0, max=np.radians(90.0), subtype='ANGLE',
                              update=dh._changed)
    angle_to: FloatProperty(name="To", description="The sensor's face may be turned up to this far outwards", default=np.radians(55.0), min=0.0, max=np.radians(90.0), subtype='ANGLE', update=dh._changed)
    pitch: _L("pitch", 0.004, "Step", "From one place of the skin looked at to the next; sizes come out up to three steps smaller than "
              "they are, never larger. Lean and radius are exact at every place (a sensor is looked at with 2 mm)",
              min=0.001, max=0.02)
    bumper: _S("Bumper Only", "Only parts named Bumper in Car Setup: a radar does not look through metal. Off: all of the skin but lamps, grille and windscreen")
    map: _S("Colours", "The skin coloured: green good, red too upright, violet radius too small")
    chosen: StringProperty(options={'HIDDEN'}, update=dh._changed)
    cones: CollectionProperty(type=SurfcoreRadarCone)
    cone: IntProperty(options={'HIDDEN'}, update=dh._changed)
    facing: EnumProperty(name="Turned", default="RANGE", update=dh._changed, items=[("RANGE", "Best in the Range", "The angle in the range above at which the sensor has the most room"),
                                                                                  ("SET", "Set", "This angle only")])
    angle: FloatProperty(name="Angle", description="How far the sensor's face is turned outwards", default=np.radians(50.0), min=0.0, max=np.radians(90.0), subtype='ANGLE', update=dh._changed)
    place: EnumProperty(name="Place", default="AREA", update=dh._changed, items=[("AREA", "Best in the Area", "Where the sensor has the most room in the area chosen above"),
                                                                               ("OWN", "Own Place", "Where you put it; when it does not fit there, the nearest place where it does is named")])
    own_z: _L("own_z", 0.5, "Height", "Where the sensor's axis goes through the skin, above the ground", min=0.0, max=3.0)
    own_x: _L("own_x", 0.2, "Behind Front / Rear", "Where the sensor's axis goes through the skin, behind the car's front (ahead of its rear)", min=0.0, max=3.0)
    check_angle: _S("Check the Beam's Angle", "The beam may meet the skin at most 80\u00b0 from its normal anywhere in the cone (published excerpts of a sensor's manual). Off: only reported", False)
    check_near: _S("Check the Distance", "The sensor's face has to be at least 3 mm behind the skin (published excerpts of a sensor's manual). Off: only reported", False)
    most_angle: FloatProperty(name="At Most", default=np.radians(80.0), min=0.0, max=np.radians(90.0), subtype='ANGLE', update=dh._changed)
    least_near: _L("least_near", 0.003, "At Least", "From the sensor's face to the skin", min=0.0, max=0.1)


CLASSES = (SurfcoreRadarCone, SurfcoreRadar, SURFCORE_OT_radar_area, SURFCORE_OT_radar_choose, SURFCORE_OT_radar_cone, SURFCORE_OT_radar_place)


def register():
    import sys
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.surfcore_radar = PointerProperty(type=SurfcoreRadar)
    me = sys.modules[__name__]
    if me not in dh.TOOLS:
        dh.TOOLS.append(me)


def unregister():
    import sys
    me = sys.modules[__name__]
    if me in dh.TOOLS:
        dh.TOOLS.remove(me)
    MEMO.update(key=None, corners=None)
    if hasattr(bpy.types.Scene, "surfcore_radar"):
        del bpy.types.Scene.surfcore_radar
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
