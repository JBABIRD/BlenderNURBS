# SPDX-License-Identifier: GPL-3.0-or-later
"""Design Helper > Lamp Visibility (user request 2026-12-30, Surfcore's own, no tool of Alias): from which angles a lamp has to be seen (UN Regulation No. 48;
US: FMVSS 108), what hides it there, and where it has to stand. The lit surfaces are named on the objects (key "surfcore_lamp": kinds of lampview.KINDS,
separated by commas), so that they go with copies, names and undo. The maths is in lampview.py; reading, timer and drawing in designhelper.py."""
import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, PointerProperty, StringProperty

from . import designhelper as dh
from . import lampview as lv

KEY = "LAMPS"
LIT = "surfcore_lamp"
SOURCE = "UN R48, 07 series; 49 CFR 571.108 (S6.4.3 a)"
FAR = 1e9
dh.COLOURS.update(lamp_free=(0.25, 0.90, 0.40), lamp_partly=(1.0, 0.60, 0.10), lamp_hidden=(1.0, 0.15, 0.15), lamp_line=(0.95, 0.95, 0.70), hider=(1.0, 0.35, 0.55))
STATES = {lv.FREE: "lamp_free", lv.PARTLY: "lamp_partly", lv.HIDDEN: "lamp_hidden"}


def settings(scene=None):
    return getattr(scene or bpy.context.scene, "surfcore_lampview", None)


def on(scene):
    s = settings(scene)
    return bool(s and s.on)


def off(scene):
    settings(scene).on = False


def reset(scene):
    dh.unset(settings(scene), VALUES)


def spans(_scene, _h):
    return FAR, FAR                                                # (the car's widest place can be anywhere)


def kinds_of(ob):
    return [k for k in str(ob.get(LIT, "")).split(",") if k in lv.KINDS]


def options(scene, _h):
    s = settings(scene)
    from .units import mm_per_unit
    return {"rule": s.rule, "low": s.low, "marker": s.marker, "reserve": dh.degrees(s.reserve), "step": dh.degrees(s.step), "mirror": s.mirror,
            "draw": {"shown": s.shown, "size": round(s.size * mm_per_unit(scene), 3)}, "lit": {o.name: k for o in scene.objects.values() for k in [kinds_of(o)] if k}}


def _lamps(parts, lit, mirror):
    """{(kind, side): (triangles, numbers of the parts)}."""
    out = {}
    for i, p in enumerate(parts):
        for kind in lit.get(p.name, ()):
            X = p.P[p.T]
            y = X[:, :, 1].mean(1)
            if not lv.KINDS[kind].pair and p.lo[1] < -1.0 and p.hi[1] > 1.0:
                some = [(0, X)]
            elif p.lo[1] < -10.0 and p.hi[1] > 10.0:                # a strip over the whole car: one lamp on each side (5.7.2.4)
                some = [(-1, X[y < 0.0]), (1, X[y >= 0.0])]
            else:
                some = [(1 if y.mean() >= 0.0 else -1, X)]
            for side, T in some:
                q = out.setdefault((kind, side), ([], []))
                q[0].append(T)
                q[1].append(i)
    out = {k: (np.concatenate(a), b) for k, (a, b) in out.items()}
    if mirror:
        for (kind, side), (X, _b) in list(out.items()):
            if side and (kind, -side) not in out:
                out[kind, -side] = X * [1.0, -1.0, 1.0], []
    return dict(sorted(out.items(), key=lambda q: (list(lv.KINDS).index(q[0][0]), q[0][1])))


def title(kind, side):
    return lv.KINDS[kind].name + {-1: " Left", 1: " Right"}.get(side, "")


def work(_scene, _h, parts, o):
    """The generator that ends with dict(lamps, notes)."""
    out = {"lamps": [], "notes": []}
    found = _lamps(parts, o["lit"], o["mirror"])
    if not found:
        out["notes"].append("Pick the lit surfaces of a lamp, choose its kind and press Set")
        return out
    body = [i for i, p in enumerate(parts) if p.role != "LENS" and len(p.T)]
    X, of = np.concatenate([parts[i].P[parts[i].T] for i in body]), np.concatenate([np.full(len(parts[i].T), i) for i in body])
    yield
    skin = [p for p in parts if p.role not in ("LAMP", "IGNORED") and p.name not in o["lit"]] or parts
    widest = {-1: -min(p.lo[1] for p in skin), 1: max(p.hi[1] for p in skin)}
    half = 0.5 * (widest[-1] + widest[1])
    x0, x1 = min(p.lo[0] for p in parts), max(p.hi[0] for p in parts)
    aims, lits = {}, {}
    for (kind, side), (T, _own) in found.items():
        k = lv.KINDS[kind]
        aims[kind, side] = lv.Aim(k.end, side or 1, -1 if 0.5 * (T[:, :, 0].min() + T[:, :, 0].max()) < 0.5 * (x0 + x1) else 1)
        lits[kind, side] = lv.Lit(T, aims[kind, side].axis)
        yield
    stops = [L.hi[2] for (kind, _s), L in lits.items() if kind == "STOP"]
    for (kind, side), (_T, own) in found.items():
        L, aim = lits[kind, side], aims[kind, side]
        c = L.centre(aim.axis)
        q = {"kind": kind, "side": side, "lit": L, "aim": aim, "centre": c, "view": None, "need": None, "field": None, "by": [], "hiders": np.zeros((0, 3, 3)), "category": None}
        q["place"] = lv.place(kind, o["rule"], L, c, widest[side or 1], lits.get((kind, -side)) if side else None, max(stops) if stops else None, half)
        a = lv.angles_of(kind, o["rule"], float(c[2]), o["low"], o["marker"], (kind, -side) in found if side else False)
        if a is not None:
            q["field"], q["need"] = a
            rows = np.flatnonzero(~np.isin(of, own))
            r = yield from lv.look.steps(L, X[rows], aim, *a, reserve=o["reserve"], step=o["step"])
            q["view"] = r
            hit = np.array(sorted(r["by"]), int)
            q["hiders"] = X[rows[hit]] if len(hit) else q["hiders"]
            names = {}
            for i in hit:
                n = parts[of[rows[i]]].name
                names[n] = max(names.get(n, 0), r["by"][int(i)])
            q["by"] = sorted(names, key=names.get, reverse=True)
        if kind == "FRONT_INDICATOR" and o["rule"] == "UN":
            near = [(lv.gap(L, lits[n, side]), n) for n in ("DIPPED", "FRONT_FOG") if (n, side) in lits]
            if near:
                d, n = min(near)
                q["category"] = f"{d:.0f} mm from the {lv.KINDS[n].name.lower()}: category {lv.category(d)} (6.5.3)"
        out["lamps"].append(q)
        yield
    if o["rule"] == "UN" and o["marker"] and not any(k == "SIDE_MARKER" for k, _s in found):
        out["notes"].append("With Side Markers: name the side marker, too; it must be seen 45\u00b0 to the car's end and 30\u00b0 to its middle")
    return out


def seen_ok(q):
    r = q["view"]
    return r is None or bool((r["states"][r["legal"]] == lv.FREE).all())


def passed(q):
    return seen_ok(q) and all(p[2] for p in q["place"])


def current(r, which):
    """The lamps shown: the one chosen, else the first that does not pass, else the first; "*": all."""
    L = r["lamps"]
    if which == "*":
        return L
    got = [q for q in L if f"{q['kind']}|{q['side']}" == which] or [q for q in L if not passed(q)] or L
    return got[:1]


def _outline(f, n=5.0):
    """The field's outline as (longitude, latitude)."""
    K = [(-f.into, f.up), (f.out, f.up), (f.out, -f.down), (-f.into_low, -f.down)]
    if f.into_low != f.into:
        K += [(-f.into_low, 0.0), (-f.into, 0.0)]
    K.append(K[0])
    out = [np.array(K[:1], float)]
    for a, b in zip(K[:-1], K[1:]):
        m = max(1, int(np.ceil(max(abs(a[0] - b[0]), abs(a[1] - b[1])) / n)))
        out.append(np.array(a) + np.linspace(0, 1, m + 1)[1:, None] * (np.array(b) - np.array(a, float)))
    return np.concatenate(out)


def _cells(v):
    """The limits of the pieces about the values v."""
    m = 0.5 * (v[1:] + v[:-1])
    return np.concatenate([[v[0]], m, [v[-1]]])


def shown(_scene, _h, o, r):
    lines, marks, labels, fills, thin = [], [], [], [], []
    R = o["draw"]["size"]
    now = current(r, o["draw"]["shown"])
    for q in now:
        c, aim, v = q["centre"], q["aim"], q["view"]
        name = title(q["kind"], q["side"])
        marks.append((c, "lamp_line"))
        if v is None:
            labels.append((c, name, "lamp_line", tuple(-aim.axis), None))
            continue
        at = lambda b, a: c + R * aim.way(b, a)
        B, A = _cells(v["b"]), _cells(v["a"])
        for legal, strong in ((True, 0.42), (False, 0.16)):
            for state, colour in STATES.items():
                i, j = np.nonzero((v["states"] == state) & (v["legal"] == legal))
                if len(i):
                    b0, b1, a0, a1 = B[i], B[i + 1], A[j], A[j + 1]
                    low = -q["field"].into_low - o["reserve"]        # (the step to the smaller angle inwards under the plane through the centre)
                    a0 = np.where((v["b"][i] < low - 1e-6) & (np.abs(v["a"][j]) < 1e-6), 0.0, a0)
                    b0 = np.where((v["a"][j] < -1e-6) & (b0 < low), low, b0)
                    P = [at(b0, a0), at(b1, a0), at(b1, a1), at(b0, a1)]
                    T = np.concatenate([np.stack([P[0], P[1], P[2]], 1), np.stack([P[0], P[2], P[3]], 1)])
                    fills.append((T, (*dh.COLOURS[colour], strong), (0.0, 0.0, 0.0)))
        f = q["field"]
        K = _outline(f)
        E = at(K[:, 0], K[:, 1])
        lines.append((f"Field {name}", "tool free", "lamp_line", [[E]]))
        rays = [(-f.into, f.up), (f.out, f.up), (f.out, -f.down), (-f.into_low, -f.down)]
        thin.append((np.array([p for b, a in rays for p in (c, at(b, a))]), "lamp_line"))
        H = np.array([at(b, 0.0) for b in np.linspace(-f.into, f.out, 25)])
        V = np.array([at(0.0, a) for a in np.linspace(-f.down, f.up, 9)])
        thin.append((np.concatenate([np.repeat(H, 2, 0)[1:-1], np.repeat(V, 2, 0)[1:-1]]), "lamp_line"))
        if len(q["hiders"]):
            fills.append((q["hiders"], (*dh.COLOURS["hider"], 0.65), tuple(1.5 * aim.axis)))
        up = (0.0, 0.0, 1.0)
        if len(now) > 2:                                                # (all lamps: only their names, the angles are in the box)
            labels.append((c, name, "lamp_line", up, None))
            continue
        labels += [(at(f.out, 0.0), f"{f.out:g}\u00b0", "lamp_line", tuple(aim.out), None), (at(-f.into, 0.5 * f.up), f"{f.into:g}\u00b0", "lamp_line", tuple(-aim.out), None),
                   (at(0.0, f.up), f"{f.up:g}\u00b0", "lamp_line", up, None), (c, name, "lamp_line", up, None), (at(0.0, -f.down), f"{f.down:g}\u00b0", "lamp_line", (0.0, 0.0, -1.0), None)]
    P = [q[0] for q in thin]
    return {"lines": lines, "marks": marks, "labels": labels, "open": [], "areas": {}, "fills": fills, "thin": thin, "points": np.concatenate(P) if P else np.zeros((0, 3))}


# --------------------------------------------------------------------------- the box

def _free_text(q):
    f, r = q["field"], q["view"]
    say = []
    for n, need, got, most in zip(("out", "in", "up", "down"), f.tuple(), r["free"], (120.0, 90.0, 80.0, 80.0)):
        far = got >= min(need + 30.0, most) - 1e-6
        say.append(f"{'over ' if far else ''}{got:.0f}\u00b0 {n} ({need:g})")
    return "Nothing in the way up to " + ", ".join(say) + ", sideways at its height, up and down straight ahead"


def draw_box(b, context, _h):
    s = settings(context.scene)
    dh._head(b, "Lamp Visibility", "surfcore.lamp_visibility")
    col = b.column(align=True)
    col.use_property_split = True
    col.prop(s, "rule")
    col.prop(s, "kind")
    row = b.row(align=True)
    row.operator("surfcore.lamp_kind", text="Set Picked").clear = False
    row.operator("surfcore.lamp_kind", text="Take Away").clear = True
    col = b.column(align=True)
    if s.rule == "UN":
        col.prop(s, "marker")
    col.prop(s, "low")
    col.prop(s, "mirror")
    col = b.column(align=True)
    col.use_property_split = True
    for n in ("reserve", "step", "size"):
        col.prop(s, n)
    r = dh.tool_state(KEY).get("result")
    if not r:
        return
    now = current(r, s.shown)
    c = b.column(align=True)
    for q in r["lamps"]:
        row = c.row(align=True)
        ok = passed(q)
        row.alert = not ok
        row.label(text=title(q["kind"], q["side"]), icon='CHECKMARK' if ok else 'ERROR')
        row.operator("surfcore.lamp_show", text="", icon='HIDE_OFF' if q in now else 'HIDE_ON', emboss=False).which = f"{q['kind']}|{q['side']}"
    if len(r["lamps"]) > 1:
        c.operator("surfcore.lamp_show", text="Show All" if s.shown != "*" else "Show One").which = "*" if s.shown != "*" else ""
    for q in now if s.shown != "*" else ():
        c = b.column(align=True)
        c.label(text=f"{title(q['kind'], q['side'])} ({lv.KINDS[q['kind']].para})")
        v = q["view"]
        if v is None:
            c.label(text="US: no angles for this lamp here")
        else:
            n, m = int((v["states"][v["legal"]] != lv.FREE).sum()), int(v["legal"].sum())
            row = c.row()
            row.alert = n > 0
            least = float(np.nanmin(np.where(v["legal"], v["area"], np.nan)))
            row.label(text=("Seen from every direction" if not n else f"Hidden in {n} of {m} directions"), icon='ERROR' if n else 'CHECKMARK')
            if q["need"]:
                c.label(text=f"Least area seen {least / 100.0:.1f} cm\u00b2, {q['need'] / 100.0:g} needed")
            elif n and not (v["states"][v["legal"]] == lv.HIDDEN).any():
                dh._wrapped(c, context, "Only partly hidden: allowed with proof that the light values are still met (UN R48, 5.28.3)")
            dh._wrapped(c, context, _free_text(q))
            if q["by"]:
                dh._wrapped(c, context, "Hidden by: " + ", ".join(q["by"][:4]) + (f" and {len(q['by']) - 4} more" if len(q["by"]) > 4 else ""))
        for text, value, ok, want in q["place"]:
            row = c.row()
            row.alert = not ok
            row.label(text=f"{text}: {value:.0f} mm", icon='CHECKMARK' if ok else 'ERROR')
            dh._wrapped(c, context, want) if not ok else None
        if q["category"]:
            dh._wrapped(c, context, q["category"])
    for n in r["notes"]:
        dh._wrapped(b, context, n)
    dh._wrapped(b, context, SOURCE)


# --------------------------------------------------------------------------- operators

class SURFCORE_OT_lamp_visibility(bpy.types.Operator):
    """Lamp Visibility: the angles a lamp has to be seen from (UN R48; US: FMVSS 108), what of the body hides it there, and its height and distance from the
    car's side. Pick the lit surfaces, choose the kind of lamp, press Set Picked. A design aid, no proof of approval. Chosen again: off"""
    bl_idname = "surfcore.lamp_visibility"
    bl_label = "Lamp Visibility"
    bl_options = {'UNDO', 'INTERNAL'}

    def execute(self, context):
        s = settings(context.scene)
        s.on = not s.on
        dh._redraw()
        return {'FINISHED'}


class SURFCORE_OT_lamp_kind(bpy.types.Operator):
    """The picked surfaces are the lit surface (UN R48: apparent surface) of this kind of lamp. A surface can be lit by several kinds, e.g. tail and stop.
    Left and right are found by themselves"""
    bl_idname = "surfcore.lamp_kind"
    bl_label = "Lit Surfaces"
    bl_options = {'UNDO', 'INTERNAL'}
    clear: BoolProperty(options={'SKIP_SAVE'})

    @classmethod
    def description(cls, _context, properties):
        return "The picked surfaces are no longer this kind of lamp" if properties.clear else cls.__doc__

    def execute(self, context):
        obs = [o.parent if o.get("sc_display") and o.parent is not None else o for o in context.selected_objects if o.type == 'MESH']
        obs = {o.name: o for o in obs}
        kind = settings(context.scene).kind
        if not obs:
            self.report({'INFO'}, "Lamp Visibility: pick the lit surfaces of the lamp first")
            return {'CANCELLED'}
        for o in obs.values():
            have = [k for k in kinds_of(o) if k != kind]
            if not self.clear:
                have.append(kind)
                if dh.ROLE not in o:
                    o[dh.ROLE] = "LAMP"
            if have:
                o[LIT] = ",".join(have)
            elif LIT in o:
                del o[LIT]
                if o.get(dh.ROLE) == "LAMP":
                    del o[dh.ROLE]
        settings(context.scene).shown = ""
        dh.look_again()
        self.report({'INFO'}, f"Lamp Visibility: {len(obs)} object(s) {'no longer' if self.clear else 'are'} {lv.KINDS[kind].name}")
        return {'FINISHED'}


class SURFCORE_OT_lamp_show(bpy.types.Operator):
    """Shows this lamp's field of angles in the view"""
    bl_idname = "surfcore.lamp_show"
    bl_label = "Show Lamp"
    bl_options = {'INTERNAL'}
    which: StringProperty()

    def execute(self, context):
        settings(context.scene).shown = self.which
        return {'FINISHED'}


# --------------------------------------------------------------------------- settings

def _what(k):
    text = f"UN R48, {k.para}: " + (f"{k.out:g}\u00b0 outwards, {k.into:g}\u00b0 inwards" if k.out != k.into else f"{k.out:g}\u00b0 to both sides")
    return text + f", {k.up:g}\u00b0 up, {k.down:g}\u00b0 down" + (f"; {k.height[0]:g} to {k.height[1]:g} mm above the ground" if k.height else "")


VALUES = ("rule", "low", "marker", "reserve", "step", "size", "mirror")


class SurfcoreLampView(bpy.types.PropertyGroup):
    on: BoolProperty(options={'HIDDEN'}, update=dh._changed)
    shown: StringProperty(options={'HIDDEN'}, update=dh._changed)
    rule: EnumProperty(name="Rule", default="UN", update=dh._changed, items=[
        ("UN", "UN R48", "UN Regulation No. 48, 07 series: no obstacle inside the angles of geometric visibility, for no part of the lit surface, seen from infinity (5.28.1)"),
        ("US", "US FMVSS 108", "49 CFR 571.108, S6.4.3 (a): at least 1250 mm\u00b2 of indicator, stop, tail and parking lamps seen 45\u00b0 to both sides, 15\u00b0 up and down; height of the "
         "lamp's centre by Table I-a. The other way, light values over a pattern (S6.4.3 (b)), is not checked")])
    kind: EnumProperty(name="Lamp", default="FRONT_INDICATOR", items=[(n, k.name, _what(k)) for n, k in lv.KINDS.items()], description="What the picked surfaces are")
    low: dh._switch("Smaller Angles Below 750 mm", "UN R48: a lamp whose centre lies below 750 mm may be seen 5\u00b0 instead of 15\u00b0 (10\u00b0) downwards, and inwards 20\u00b0 instead of 45\u00b0 under "
                    "the plane through its centre. Off: the full angles")
    marker: dh._switch("With Side Markers", "UN R48, 6.5.5.2, 6.9.5.2, 6.10.5.2: on cars with side marker lamps the indicators and position lamps need only 45\u00b0 outwards, and 12.5 cm\u00b2 "
                       "of them seen are enough", False)
    reserve: FloatProperty(name="Reserve", description="Not in the regulation: every angle this much larger, shown fainter. What is hidden only there does not count as a fault",
                           default=0.0, min=0.0, max=np.radians(20.0), subtype='ANGLE', update=dh._changed)
    step: FloatProperty(name="Step", description="From one direction looked at to the next; the limits are always looked at", default=np.radians(5.0), min=np.radians(1.0),
                        max=np.radians(15.0), subtype='ANGLE', update=dh._changed)
    size: dh._length("size", 0.35, "Size", "How large the field of angles is drawn", min=0.05, max=5.0)
    mirror: dh._switch("Mirror to the Other Side", "A lamp named on one side only is looked at on the other side, too, as its mirror image", False)


CLASSES = (SurfcoreLampView, SURFCORE_OT_lamp_visibility, SURFCORE_OT_lamp_kind, SURFCORE_OT_lamp_show)


def register():
    import sys
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.surfcore_lampview = PointerProperty(type=SurfcoreLampView)
    me = sys.modules[__name__]
    if me not in dh.TOOLS:
        dh.TOOLS.append(me)


def unregister():
    import sys
    me = sys.modules[__name__]
    if me in dh.TOOLS:
        dh.TOOLS.remove(me)
    if hasattr(bpy.types.Scene, "surfcore_lampview"):
        del bpy.types.Scene.surfcore_lampview
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
