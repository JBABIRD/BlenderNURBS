# SPDX-License-Identifier: GPL-3.0-or-later
"""Design Helper > Pendulum Test (user request 2026-12-30, Surfcore's own, no tool of Alias): the impactor of UN Regulation No. 42 (US: 49 CFR Part 581) in
contact with the car, straight and at the corners, front and rear, and how far it can go in before it touches each named part. Geometry only, no crash
simulation: the bumper is taken as giving way. The maths is in pendulum.py; reading, timer and drawing in designhelper.py (this is one of its TOOLS)."""
import math

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, PointerProperty
from mathutils import Matrix, Vector

from . import designhelper as dh
from . import pendulum as pe

KEY = "PENDULUM"
NAMES = {k: n for k, n, _d in dh.ROLES}
NAMES.update(OTHER="Not Named", SKIN="Outer Skin")
SOURCE = "UN R42, Annex 3 (1980); 49 CFR Part 581"
dh.COLOURS.update(impactor=(0.70, 0.82, 0.95), first=(0.35, 1.0, 0.45), touched=(1.0, 0.55, 0.15), hit=(1.0, 0.25, 0.20), corner_plane=(0.95, 0.80, 0.30))


def settings(scene=None):
    return getattr(scene or bpy.context.scene, "surfcore_pendulum", None)


def on(scene):
    s = settings(scene)
    return bool(s and s.on)


def off(scene):
    settings(scene).on = False


def reset(scene):
    dh.unset(settings(scene), VALUES)


def spans(_scene, _h):
    s = settings(_scene)
    far = pe.FURTHEST + 1400.0
    return far if s.front else -1.0, far if s.rear else -1.0


def heights(s, mm):
    return (s.height_us if s.rule == "US" else s.height) * mm


def options(scene, h):
    from .units import mm_per_unit
    s, mm = settings(scene), mm_per_unit(scene)
    L = lambda v: round(v * mm, 3)
    M = dh.frame(scene)
    now = h.attitude
    other = "LADEN" if now == "NORMAL" else "NORMAL"
    D = dh.frame(scene, other) @ np.linalg.inv(M)
    return {"ends": [e for e, a in ((1, s.front), (-1, s.rear)) if a], "sides": [k for k, a in ((0, s.straight), (-1, s.left), (1, s.right)) if a],
            "angle": dh.degrees(s.angle), "height": L(heights(s, 1.0)), "at": {"1": L(s.y_front), "-1": L(s.y_rear)}, "give": L(s.give), "now": now,
            "other": None if not s.both or np.allclose(D, np.eye(4), atol=1e-9) else [other, D.tolist()]}


def work(_scene, _h, parts, o):
    """The generator that ends with dict(tests, corners, notes)."""
    out = {"tests": [], "corners": {}, "notes": [], "named": any(p.role == "BUMPER" for p in parts)}
    if not parts:
        return out
    z = o["height"]
    states = [(o["now"], None)] + ([(o["other"][0], np.array(o["other"][1]))] if o["other"] else [])
    for n, (state, D) in enumerate(states):
        P = parts if D is None else [pe.turned(p, D) for p in parts]
        for end in o["ends"]:
            yield
            F = pe.field_of(P, end, (z, z))
            if not len(F.X):
                continue
            C = []
            for side in (-1, 1):
                C.append((yield from pe.car_corner.steps(P, end, side)))
            lo, hi = pe.limits(C[0][1], C[1][1])
            if n == 0:
                out["corners"][end] = (C, lo, hi)
            for side in o["sides"]:
                if side:
                    hit, _f = yield from pe.corner_place.steps(F, pe.Hit(end, side, o["angle"], height=z))
                    if hit is None:
                        continue
                else:
                    y = o["at"][str(end)]
                    hit = pe.Hit(end, at=min(max(y, lo), hi) if lo < hi else 0.0, height=z)
                t = yield from pe.test.steps(F, hit, out["named"])
                t["state"] = state
                if n == 0:
                    if t["first"].P is not None:
                        t["covered"] = yield from pe.reached.steps(F, hit, t["first"].g + o["give"])
                    t["other"] = None
                    t["role"] = F.parts[t["first"].part].role if t["first"].P is not None else ""
                    out["tests"].append(t)
                else:
                    for u in out["tests"]:
                        if u["hit"].end == end and u["hit"].side == side:
                            u["other"] = t
    _notes(out, parts, o)
    return out


def _notes(out, parts, o):
    notes = out["notes"]
    if not out["named"]:
        notes.append("Name the bumper in Car Setup: it is taken as giving way. Until then only named parts are listed")
    if not any(pe.group(p)[0] == "LAMP" for p in parts):
        notes.append("Name the lamps in Car Setup to see how far the impactor is from them")
    for end in o["ends"]:
        where = "Front" if end > 0 else "Rear"
        c = out["corners"].get(end)
        if c is None:
            continue
        y = o["at"][str(end)]
        if 0 in o["sides"] and not (c[1] - 0.01 <= y <= c[2] + 0.01):
            notes.append(f"{where}: the impactor's ends stay between the corners: held at {min(max(y, c[1]), c[2]):.0f} mm (possible: {c[1]:.0f} to {c[2]:.0f})")
        if out["named"]:
            x0, x1 = min(p.lo[0] for p in parts), max(p.hi[0] for p in parts)
            B = [p for p in parts if p.role == "BUMPER" and (p.lo[0] < x0 + 900.0 if end > 0 else p.hi[0] > x1 - 900.0)]
            if B and not any(p.lo[2] <= o["height"] <= p.hi[2] for p in B):
                notes.append(f"{where}: the plane {o['height']:g} mm above the ground does not cut the bumper (UN R42, Annex 3, 2.3.5)")
    for t in out["tests"]:
        f = t["first"]
        if f.P is not None and out["named"] and (t["role"] != "BUMPER" or f.body != pe.CONTOUR):
            notes.append(f"{title(t)}: the first contact is not that of the impact contour on the bumper, but of the {pe.FACES[f.body]} on: {NAMES.get(t['role'] or 'OTHER')}")


def title(t):
    hit = t["hit"]
    where = "Front" if hit.end > 0 else "Rear"
    return f"{where} Corner {'Right' if hit.side > 0 else 'Left'}" if hit.side else f"{where} Straight, Y {hit.at:.0f}"


def name_of(g):
    return NAMES.get(g[0], g[0]) + ({-1: " Left", 1: " Right"}.get(g[1], ""))


def shown(_scene, _h, o, r):
    lines, marks, labels, fills, thin = [], [], [], [], []
    for t in r["tests"]:
        hit, f = t["hit"], t["first"]
        if f.P is None:
            continue
        X, edges = pe.shape(hit, f.g + o["give"])
        fills.append((X, (*dh.COLOURS["impactor"], 0.16), (0.0, 0.0, 0.0)))
        thin.append((np.concatenate([np.repeat(E, 2, axis=0)[1:-1] for E in edges]), "impactor"))
        back = -1.5 * hit.w
        for soft, T in t["covered"].items():
            fills.append((T, (*dh.COLOURS["touched" if soft else "hit"], 0.75), back))
        marks.append((f.P, "first"))
        for d, g, q in t["rows"][:4]:
            c = "hit" if d < o["give"] else "touched"
            marks.append((q.P, c))
            labels.append((q.P, f"{name_of(g)} {d:.1f} mm", c, (0.0, 0.0, 1.0), None))
        # what can be made curves of: the foremost line and the contour's edges, where it stands
        lines.append((f"Impactor {title(t)}", "tool free", "impactor", [[E for E in edges[1:4]]]))
        top = edges[2][len(edges[2]) // 2]
        labels.append((top - 20.0 * hit.w, title(t), "impactor", tuple(-hit.w), None))
    z = o["height"]
    for _end, (C, _lo, _hi) in r["corners"].items():
        for c in C:
            thin.append((np.array([[c[0], c[1], z - 150.0], [c[0], c[1], z + 150.0]]), "corner_plane"))
    P = [q[0][::4] for q in thin]
    return {"lines": lines, "marks": marks, "labels": labels, "open": [], "areas": {}, "fills": fills, "thin": thin, "points": np.concatenate(P) if P else np.zeros((0, 3))}


# --------------------------------------------------------------------------- the box

def draw_box(b, context, h):
    s = settings(context.scene)
    dh._head(b, "Pendulum Test", "surfcore.pendulum_test")
    col = b.column(align=True)
    col.use_property_split = True
    col.prop(s, "rule")
    col.prop(s, "height_us" if s.rule == "US" else "height")
    row = b.row(align=True)
    row.prop(s, "front", toggle=True)
    row.prop(s, "rear", toggle=True)
    row = b.row(align=True)
    for n in ("left", "straight", "right"):
        row.prop(s, n, toggle=True)
    col = b.column(align=True)
    col.use_property_split = True
    if s.straight:
        for end, name in ((s.front, "FRONT"), (s.rear, "REAR")):
            if end:
                r = col.row(align=True)
                r.prop(s, "y_" + name.lower())
                r.operator("surfcore.pendulum_worst", text="", icon='VIEWZOOM').end = name
    if s.left or s.right:
        col.prop(s, "angle")
    col.prop(s, "give")
    col.prop(s, "both")
    st = dh.tool_state(KEY)
    r = st.get("result")
    if not r:
        return
    other = "laden" if h.attitude == "NORMAL" else "normal"
    for t in r["tests"]:
        c = b.column(align=True)
        c.label(text=title(t), icon='MOD_PHYSICS')
        if t["first"].P is None:
            c.label(text="touches nothing", icon='BLANK1')
            continue
        more = {g: d for d, g, _q in t["other"]["rows"]} if t["other"] else {}
        if not t["rows"]:
            c.label(text=f"no listed part within {pe.FURTHEST:g} mm", icon='BLANK1')
        for d, g, q in t["rows"][:6]:
            row = c.row()
            row.alert = d < s.give * _mm(context.scene) or (g[0] == "LAMP" and d < 0.05)
            text = f"{name_of(g)}: {d:.1f} mm" + (f" ({other} {more[g]:.1f})" if g in more else "") + f", {pe.FACES[q.body]}"
            row.label(text=text, icon='BLANK1')
    for n in r["notes"]:
        dh._wrapped(b, context, n)
    col = b.column(align=True)
    dh._wrapped(col, context, SOURCE)
    dh._wrapped(col, context, "Geometry only, no crash simulation: the bumper is taken as giving way")


def _mm(scene):
    from .units import mm_per_unit
    return mm_per_unit(scene)


# --------------------------------------------------------------------------- operators

class SURFCORE_OT_pendulum_test(bpy.types.Operator):
    """Pendulum Test: the impactor of UN R42 (US: Part 581) in contact with the front or rear, straight and at the corners, and how many millimetres it can
    go in before it touches lamps, bonnet, grille and tailgate. Name the parts in Car Setup. Geometry only, no crash simulation; a design aid,
    no proof of approval. Chosen again: off"""
    bl_idname = "surfcore.pendulum_test"
    bl_label = "Pendulum Test"
    bl_options = {'UNDO', 'INTERNAL'}

    def execute(self, context):
        s = settings(context.scene)
        s.on = not s.on
        dh._redraw()
        return {'FINISHED'}


class SURFCORE_OT_pendulum_worst(bpy.types.Operator):
    """Puts the straight impactor where it can go in the least before it touches a lamp, between the car's corners (US: at the worst height between 406.4 and
    508 mm, too)"""
    bl_idname = "surfcore.pendulum_worst"
    bl_label = "Worst Place"
    bl_options = {'UNDO', 'INTERNAL'}
    end: EnumProperty(items=[("FRONT", "Front", ""), ("REAR", "Rear", "")])

    def execute(self, context):
        scene = context.scene
        s, mm = settings(scene), _mm(scene)
        if not on(scene):
            return {'CANCELLED'}
        dh.update_now(scene)
        end = 1 if self.end == "FRONT" else -1
        r = dh.tool_state(KEY).get("result")
        if not r or end not in r["corners"]:
            self.report({'WARNING'}, "Pendulum Test: nothing to touch at this end")
            return {'CANCELLED'}
        parts = dh.within(dh.STATE["parts_now"], *spans(scene, None))
        us = pe.US if s.rule == "US" else None
        z = heights(s, mm)
        _c, lo, hi = r["corners"][end]
        got = pe.worst(pe.field_of(parts, end, us or (z, z)), pe.Hit(end, height=z), lo, hi, us)
        if got is None:
            some = any(pe.group(p)[0] == "LAMP" for p in parts)
            self.report({'INFO' if some else 'WARNING'}, f"Pendulum Test: wherever the straight impactor may stand (Y {lo:.0f} to {hi:.0f} mm), it reaches no lamp within "
                        f"{pe.FURTHEST:g} mm" if some else "Pendulum Test: name the lamps in Car Setup first")
            return {'CANCELLED'}
        d, hit = got
        setattr(s, "y_front" if end > 0 else "y_rear", hit.at / mm)
        if us:
            s.height_us = hit.height / mm
        self.report({'INFO'}, f"Pendulum Test: at Y {hit.at:.0f} mm" + (f", {hit.height:.0f} mm above the ground," if us else "") + f" a lamp is touched after {d:.1f} mm")
        return {'FINISHED'}


def _step():
    bpy.ops.ed.undo_push(message="Move Impactor")


class SURFCORE_GGT_pendulum(bpy.types.GizmoGroup):
    """The arrow that moves the straight impactor sideways."""
    bl_idname = "SURFCORE_GGT_pendulum"
    bl_label = "Pendulum Test"
    bl_space_type, bl_region_type = 'VIEW_3D', 'WINDOW'
    bl_options = {'3D', 'PERSISTENT', 'SHOW_MODAL_ALL'}

    @classmethod
    def poll(cls, context):
        s = settings(context.scene)
        return bool(s and s.on and s.straight and (s.front or s.rear))

    def setup(self, context):
        self.arrows, self.held = {}, False
        for end, n in ((1, "y_front"), (-1, "y_rear")):
            g = self.gizmos.new("GIZMO_GT_arrow_3d")
            # (looked up each time: an undo makes the scene and its settings anew, a kept property then crashes Blender)
            g.target_set_handler("offset", get=lambda n=n: getattr(settings(), n), set=lambda v, n=n: setattr(settings(), n, v))
            g.draw_style = 'BOX'
            g.color, g.color_highlight = dh.COLOURS["impactor"], (1.0, 1.0, 1.0)
            g.alpha = g.alpha_highlight = 0.9
            g.length = 0.6
            self.arrows[end] = g
        self.place(context)

    def place(self, context):
        s = settings(context.scene)
        st = dh.tool_state(KEY)
        r, inv = st.get("result"), st.get("inverse")
        for end, g in self.arrows.items():
            t = [t for t in (r["tests"] if r else []) if t["hit"].end == end and not t["hit"].side and t["first"].P is not None]
            g.hide = not t or not (s.front if end > 0 else s.rear)
            if g.hide:
                continue
            hit = t[0]["hit"]
            p = (t[0]["first"].g - 60.0) * hit.w + np.array([0.0, 0.0, hit.height + 680.0])      # above the plate
            p, y = dh.moved(inv, p[None])[0], inv[:3, :3] @ np.array([0.0, 1.0, 0.0])
            q = Vector((0.0, 0.0, 1.0)).rotation_difference(Vector(y).normalized())
            g.matrix_basis = Matrix.Translation(p) @ q.to_matrix().to_4x4()

    def refresh(self, context):
        self.place(context)

    def draw_prepare(self, context):
        self.place(context)
        held = any(g.is_modal for g in self.arrows.values())
        if self.held and not held:                                      # let go: a step for Ctrl+Z (a gizmo with a handler makes none)
            bpy.app.timers.register(_step, first_interval=0.0)
        self.held = held


# --------------------------------------------------------------------------- settings

_L, _S = dh._length, dh._switch
VALUES = ("rule", "height", "height_us", "angle", "give", "y_front", "y_rear", "both")


class SurfcorePendulum(bpy.types.PropertyGroup):
    on: BoolProperty(options={'HIDDEN'}, update=dh._changed)
    rule: EnumProperty(name="Rule", default="UN", update=dh._changed, items=[
        ("UN", "UN R42", "UN Regulation No. 42, Annex 3: the reference line 445 mm above the ground; straight 4 km/h, corner 2.5 km/h; unladen and laden"),
        ("US", "US Part 581", "49 CFR Part 581: the impact line anywhere from 406.4 to 508 mm (16 to 20 inches) above the ground, unladen; for cars, not for SUVs "
         "classed as multipurpose vehicles. The figures of its own block could not be read: the shape is that of UN R42")])
    height: _L("height", 0.445, "Height", "UN R42, Annex 3, 2.3.6: the reference line 445 mm above the ground", min=0.1, max=2.0)
    height_us: _L("height_us", 0.508, "Height", "49 CFR 581.7: 508 mm (20 inches), the other impacts anywhere from 406.4 mm (16 inches) up", min=0.4064, max=0.508)
    front: dh._switch("Front", "The impactor at the car's front")
    rear: dh._switch("Rear", "The impactor at the car's rear", False)
    straight: _S("Straight", "Along the car, plane A square to the centre plane (Annex 3, 2.7). It can stand anywhere, its ends between the car's corners")
    left: _S("Left Corner", "At the left corner: the first contact in the impactor's middle (Annex 3, 2.8)")
    right: _S("Right Corner", "At the right corner: the first contact in the impactor's middle (Annex 3, 2.8)")
    angle: FloatProperty(name="Corner Angle", description="UN R42, Annex 3, 2.8.3: plane A stands at 60\u00b0 to the centre plane, 5\u00b0 more or less allowed", default=math.radians(60.0),
                         min=math.radians(55.0), max=math.radians(65.0), subtype='ANGLE', update=dh._changed)
    y_front: _L("y_front", 0.0, "Front, Sideways", "Where the straight impactor's middle stands, from the centre plane, to the right. Also with the arrow in the view", min=-2.0, max=2.0)
    y_rear: _L("y_rear", 0.0, "Rear, Sideways", "Where the straight impactor's middle stands, from the centre plane, to the right. Also with the arrow in the view", min=-2.0, max=2.0)
    give: _L("give", 0.0, "Bumper Gives Way", "The impactor is shown pushed in by this much after the first contact; what it reaches is coloured: bumper orange, all others red. "
             "How far a real bumper gives way is not in the regulation: it comes from your own tests or the bumper's design", min=0.0, max=0.4)
    both: _S("Other Attitude, Too", "The list also gives the travel for the other attitude of Car Setup (normal / laden), when its values differ. UN R42 tests unladen and laden")


CLASSES = (SurfcorePendulum, SURFCORE_OT_pendulum_test, SURFCORE_OT_pendulum_worst, SURFCORE_GGT_pendulum)


def register():
    import sys
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.surfcore_pendulum = PointerProperty(type=SurfcorePendulum)
    me = sys.modules[__name__]
    if me not in dh.TOOLS:
        dh.TOOLS.append(me)


def unregister():
    import sys
    me = sys.modules[__name__]
    if me in dh.TOOLS:
        dh.TOOLS.remove(me)
    if hasattr(bpy.types.Scene, "surfcore_pendulum"):
        del bpy.types.Scene.surfcore_pendulum
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
