# SPDX-License-Identifier: GPL-3.0-or-later
"""The palette tab Design Helper (user request 2026-12-30, Surfcore's own, no tools of Alias): requirements of the regulations for a car's outside shown on
the model. The first group is the front: the lines of UN Regulation No. 127 (pedestrian safety), 04 series of amendments, Supplement 2 of 17 May 2025.

- Car Setup: once per scene (scene.surfcore_helper): which way the car faces, centre plane, ground (a height, or wheel centres and tyre radii), the
  attitude (height, pitch, roll; normal ride and laden), what belongs to the outer skin. It moves nothing. What an object is (bonnet, bumper, windscreen,
  not skin) stands on it as key "surfcore_part", so that it goes with copies, names and undo.
- Bonnet Side Line: the straight edge at 45 degrees (2.32), the same with the Car Setup Addition, each joined with the wrap around distance of 1000 mm to a
  border, and the border inside it (2.1, 2.16: 82.5 mm by a taut tape).
- Pedestrian Lines: leading edge, bumper lines and corners, wrap around distances, bonnet rear line, head impact areas.
The maths is in carlines.py, in millimetres in the car's frame. The lines are worked out from the displays and the surfaces themselves in a timer, a step
at a time (never in the depsgraph handler), kept in memory only and drawn over the view; the settings are in the file. Create Helper Curves makes curves of them."""
import hashlib
import json
import math
import time

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, PointerProperty

from . import carlines as cl
from .nametable import objects_by_name

ROLE = "surfcore_part"
SOURCE = "UN R127, 04 series, Supplement 2 (17 May 2025)"
AID = "A design aid, no proof of approval"
SLICE = 0.03                        # seconds of work in one go
PAUSE = 0.12                        # so long nothing has to change before a slow model is looked at again
ROLES = [("SKIN", "Outer Skin", "Part of the outer skin (needed with Skin: Named Parts only)"),
         ("BONNET", "Bonnet", "The bonnet: part of the outer skin"),
         ("BUMPER", "Bumper", "The bumper: the bumper lines, its corners and the start of the wrap around distance look at these surfaces only"),
         ("WINDSCREEN", "Windscreen", "The windscreen: needed for the bonnet rear line and the adult area; the side lines end at its lower corners"),
         ("GRILLE", "Grille", "The grille: Pendulum Test lists it"),
         ("TAILGATE", "Tailgate", "The tailgate or boot lid: Pendulum Test lists it"),
         ("LAMP", "Lamp", "A lamp: its lit surface, reflector or housing. Lamp Visibility names the lit surfaces it is given"),
         ("LENS", "Lens", "A lamp's clear cover: light goes through it (Lamp Visibility); Pendulum Test counts it as the lamp"),
         ("IGNORED", "Not Skin", "Left out: mirrors, tyres, wipers (the regulation ignores them), inner parts"),
         ("NONE", "Clear", "As any other surface again")]
COLOURS = {"legal": (0.10, 0.75, 1.0), "plus": (1.0, 0.55, 0.05), "in_legal": (0.25, 0.95, 0.45), "in_plus": (1.0, 0.30, 0.85), "ble": (1.0, 0.95, 0.25),
           "upper": (0.75, 0.55, 1.0), "lower": (0.60, 0.40, 0.95), "corner": (1.0, 0.25, 0.25), "wad": (0.92, 0.92, 0.92), "rear": (0.95, 0.75, 0.45), "wad_plus": (1.0, 0.70, 0.45),
           "CHILD": (0.25, 0.75, 1.0), "ADULT": (1.0, 0.75, 0.25), "setup": (0.55, 0.75, 0.95), "open": (1.0, 0.1, 0.1)}
STATE = {"handles": [], "cache": {}, "changed": set(), "check": True, "dirty": False, "since": 0.0, "work": None, "result": None, "key": None, "pieces": [],
         "took": 0.0, "first": None, "memo": {}, "made": {}, "maybe": False, "looks": False, "shown": None, "parts": 0, "batches": None, "lines": None, "parts_now": None,
         "tools": {}}
# Further tools of the tab, each a module of its own (they put themselves in): KEY, on(scene), spans(scene, h) -> (mm behind the car's front, mm ahead of its
# rear) that it looks at, options(scene, h) -> what its result depends on (for JSON; "draw": only the picture), work(scene, h, parts, o) -> a generator that ends with the result,
# shown(scene, h, o, r) -> what is drawn, as from `_lines` (all in the car's frame), draw_box(layout, context, h), reset(scene), off(scene)
TOOLS = []


def settings(scene=None):
    return getattr(scene or bpy.context.scene, "surfcore_helper", None)


def on(h):
    return bool(h and (h.side or h.ped or any(t.on(h.id_data) for t in TOOLS)))


def lines_on(h):
    """The lines of UN R127 (carlines.py) are on."""
    return h.side or h.ped


def tool_state(key):
    """What is kept of a further tool: result, shown, inverse (the car's frame -> the scene's)."""
    return STATE["tools"].setdefault(key, {})


def _redraw():
    wm = bpy.context.window_manager
    for win in wm.windows if wm else ():
        for a in win.screen.areas:
            if a.type == 'VIEW_3D':
                a.tag_redraw()


# --------------------------------------------------------------------------- Car Setup: the car's frame

AXES = {a + s: v for (a, i) in (("X", 0), ("Y", 1), ("Z", 2)) for s, v in (("P", np.eye(3)[i]), ("N", -np.eye(3)[i]))}
_AXIS_ITEMS = [(k, {"P": "+", "N": "-"}[k[1]] + k[0], "") for k in ("XN", "XP", "YN", "YP", "ZP", "ZN")]


def frame(scene=None, attitude=None):
    """The matrix (4 x 4) from the scene's space to the car's in mm: x to the rear, y to the side (the right one), z up from the ground. attitude: another than
    the one set (NORMAL, LADEN)."""
    from .units import mm_per_unit
    scene = scene or bpy.context.scene
    h, m = settings(scene), mm_per_unit(scene)
    up, ahead = AXES[h.up], AXES[h.front]
    if abs(up @ ahead) > 0.5:                                      # (the same axis twice)
        ahead = AXES["XN"] if abs(up[0]) < 0.5 else AXES["YN"]
    ex = -ahead
    ey = np.cross(up, ex)
    M = np.eye(4)
    M[:3, :3] = np.array([ex, ey, up]) * m
    M[1, 3] = -h.centre * m * ey.sum()                             # (given as the place on the scene's axis)
    pivot = 0.0
    if h.ground_from == "WHEELS":
        s = ex.sum()
        F, R = np.array([h.front_x * m * s, h.front_z * m]), np.array([h.rear_x * m * s, h.rear_z * m])
        d = R - F
        far = float(np.hypot(*d))
        if far > 1.0:
            tilt = math.atan2(d[1], d[0]) - math.asin(max(-1.0, min(1.0, (h.rear_r - h.front_r) * m / far)))
        else:
            tilt = 0.0
        c, sn = math.cos(tilt), math.sin(tilt)
        z0 = -sn * F[0] + c * F[1] - h.front_r * m
        G = np.eye(4)
        G[0, 0], G[0, 2], G[2, 0], G[2, 2], G[2, 3] = c, sn, -sn, c, -z0
        M = G @ M
        pivot = c * 0.5 * (F[0] + R[0]) + sn * 0.5 * (F[1] + R[1])
    else:
        M[2, 3] = -h.ground * m
    if (attitude or h.attitude) == "LADEN":
        dz, p, r = h.laden_height * m, h.laden_pitch, h.laden_roll
    else:
        dz, p, r = h.normal_height * m, h.normal_pitch, h.normal_roll
    c, s = math.cos(p), math.sin(p)                                # nose down: what lies ahead goes down
    A = np.array([[c, 0.0, -s, pivot - c * pivot], [0.0, 1.0, 0.0, 0.0], [s, 0.0, c, dz - s * pivot], [0.0, 0.0, 0.0, 1.0]])
    c, s = math.cos(r), math.sin(r)                                # the right side (y > 0) down
    B = np.array([[1.0, 0.0, 0.0, 0.0], [0.0, c, s, 0.0], [0.0, -s, c, 0.0], [0.0, 0.0, 0.0, 1.0]])
    return A @ B @ M


def moved(M, P):
    return np.asarray(P, float) @ M[:3, :3].T + M[:3, 3]


# --------------------------------------------------------------------------- the skin

class _Skin:
    """What is kept of one object between two looks: its display's points in scene space (float64), triangles, (u, v)."""
    __slots__ = ("mark", "P", "T", "uv", "S", "box")


def _points_of(ob, me):
    co = np.empty(3 * len(me.vertices), np.float32)
    me.vertices.foreach_get("co", co)
    M = np.array(ob.matrix_world)
    return co.reshape(-1, 3).astype(float) @ M[:3, :3].T + M[:3, 3]


def _corners_of(P):
    lo, hi = P.min(0), P.max(0)
    return np.array([[(lo, hi)[i >> j & 1][j] for j in range(3)] for i in range(8)])


def _read(ob, disp, surface):
    from . import meshcore
    from .curveval import UV_ATTR
    s = _Skin()
    me = disp.data
    s.P = _points_of(disp, me)
    s.mark = _mark(ob, s.P, surface)
    s.box = _corners_of(s.P)
    s.T = meshcore.triangles(me)[0]
    s.uv = s.S = None
    if surface:
        a = me.attributes.get(UV_ATTR)
        if a is not None and len(a.data) == len(me.vertices):
            uv = np.empty(2 * len(me.vertices), np.float32)
            a.data.foreach_get("vector", uv)
            s.uv = uv.reshape(-1, 2).astype(float)
            s.S = (ob["sc_surface"], _cvs(ob), ob.get("sc_trim"))   # (made a surface of only where a line runs)
    return s


def _cvs(ob):
    from . import _mat, cage_array
    m = _mat(ob)
    return cage_array(ob) @ m[:3, :3].T + m[:3, 3]


def _mark(ob, P, surface):
    h = hashlib.blake2b(P.tobytes(), digest_size=8)
    if surface:
        h.update(_cvs(ob).tobytes())
        h.update(str(ob.get("sc_trim", "")).encode())
    return h.digest()


def _part(s, M, role, name, mirror):
    """An object's Part in the car's frame; mirror: on the other side of the centre plane."""
    F = np.diag([1.0, -1.0, 1.0, 1.0]) @ M if mirror else M
    P = moved(F, s.P)
    if s.S is None:
        return cl.Part(P, s.T, role=role, name=name)
    keep = {}

    def surface():
        if not keep:
            d = json.loads(s.S[0])
            keep["S"] = (d["du"], d["dv"], d["ku"], d["kv"], d["nu"], d["nv"], list(map(tuple, moved(F, s.S[1]).tolist())), d.get("w"))
            ku, kv = d["ku"], d["kv"]
            keep["box"] = ku[d["du"]], ku[-d["du"] - 1], kv[d["dv"]], kv[-d["dv"] - 1]
            keep["loops"] = [[q[:2] for q in lp] for lp in json.loads(s.S[2])["loops"]] if s.S[2] else None
        return keep

    def frames(uv):
        from . import sc
        k = surface()
        b = k["box"]
        w = np.stack([np.clip(uv[:, 0], b[0], b[1]), np.clip(uv[:, 1], b[2], b[3])], axis=1)
        R = np.frombuffer(sc.surface_frames_each(k["S"], w.tobytes()), dtype=float).reshape(-1, 9).copy()
        return R[:, :3], R[:, 3:6], R[:, 6:9]

    def inside(uv):
        from .trimshow import _inside_many
        k = surface()
        b = k["box"]
        e, f = 1e-9 * (b[1] - b[0]), 1e-9 * (b[3] - b[2])
        ok = (uv[:, 0] >= b[0] - e) & (uv[:, 0] <= b[1] + e) & (uv[:, 1] >= b[2] - f) & (uv[:, 1] <= b[3] + f)
        if k["loops"]:
            i = np.flatnonzero(ok)
            ok[i] = _inside_many(uv[i], k["loops"])
        return ok

    def curvature(uv):
        """The principal curvature of the larger size."""
        from . import sc
        k = surface()
        b = k["box"]
        w = np.stack([np.clip(uv[:, 0], b[0], b[1]), np.clip(uv[:, 1], b[2], b[3])], axis=1)
        return np.frombuffer(sc.surface_curvatures([(k["S"], w.tobytes())], "PMAX")[0], dtype=float)
    p = cl.Part(P, s.T, s.uv, frames, inside, role, name, lambda: surface()["box"])
    p.curvature = curvature
    return p


def skin_objects(scene, h, obs=None):
    """[(object, display or the mesh itself, is it a surface, role)] of what belongs to the outer skin (obs: of these objects)."""
    from . import display_child
    from .devmap import plain_mesh
    out = []
    named = h.skin == "NAMED"
    for ob in scene.objects.values() if obs is None else obs:
        if ob.type != 'MESH':
            continue
        role = ob.get(ROLE, "")
        if role == "IGNORED" or (named and not role) or "sc_display" in ob:
            continue
        if "sc_surface" in ob:
            if ob.visible_get():
                d = display_child(ob)
                if d is not None and d.type == 'MESH' and len(d.data.polygons):
                    out.append((ob, d, True, role))
        elif len(ob.data.polygons) and plain_mesh(ob) and not any(k in ob for k in ("sc_symm_of", "sc_locator", "sc_construction", "sc_lattice")) and ob.visible_get():
            out.append((ob, ob, False, role))
    return out


def _seek(scene, h):
    """skin_objects, a few hundred objects at a time: a generator."""
    obs, out = scene.objects.values(), []
    for i in range(0, len(obs), 1000):
        with objects_by_name():
            out += skin_objects(scene, h, obs[i:i + 1000])
        yield
    return out


def _box(d):
    M = np.array(d.matrix_world)
    return np.array(d.bound_box) @ M[:3, :3].T + M[:3, 3]


def _rows(scene, h, M, front, rear):
    """A generator that ends with the skin's objects within `front` mm of the car's front and `rear` mm of its rear."""
    cache, changed = STATE["cache"], STATE["changed"]
    if STATE["check"]:
        STATE["check"] = False
        for s in cache.values():
            s.box = None
    rows, B = (yield from _seek(scene, h)), []
    STATE["shown"] = _who(rows)
    changed.intersection_update([r[0].name for r in rows])
    if not rows:
        return []
    for ob, d, _s, _r in rows:
        s = cache.get(ob.session_uid)
        B.append(s.box if s is not None and s.box is not None and ob.name not in changed else _box(d))
        if len(B) % 500 == 0:
            yield
    x = moved(M, np.array(B))[:, :, 0]
    a, b = x.min(1), x.max(1)
    return [rows[i] for i in np.flatnonzero((a < a.min() + front) | (b > b.max() - rear))]


def within(parts, front, rear):
    """The Parts within `front` mm of the car's front and `rear` mm of its rear."""
    if not parts:
        return []
    a, b = min(p.lo[0] for p in parts), max(p.hi[0] for p in parts)
    return [p for p in parts if p.lo[0] < a + front or p.hi[0] > b - rear]


def gather(scene, h, front, rear=-1.0):
    """A generator that ends with the Parts within `front` mm of the car's front and `rear` mm of its rear, from what is kept where nothing changed."""
    M = frame(scene)
    cache, changed = STATE["cache"], STATE["changed"]
    rows = yield from _rows(scene, h, M, front, rear)
    if not rows:
        cache.clear()
        return []
    yield
    t = time.perf_counter()
    for ob, d, surface, _role in rows:                              # what is new or changed
        uid = ob.session_uid
        got = cache.get(uid)
        if got is not None and ob.name not in changed and (got.box is not None or got.mark == _mark(ob, _points_of(d, d.data), surface)):
            if got.box is not None:
                continue
            got.box = _corners_of(got.P)
        else:
            changed.discard(ob.name)
            cache[uid] = _read(ob, d, surface)
        if time.perf_counter() - t > SLICE:
            yield
            t = time.perf_counter()
    parts, seen = [], set()
    place, made, now = np.round(M, 9).tobytes(), STATE["made"], {}

    def part(got, uid, role, name, mirror):
        """The Part, the one of the last time when nothing about it changed."""
        q = uid, got.mark, place, role, mirror
        p = made.get(q)
        if p is None:
            p = _part(got, M, role, name, mirror)
            p.mark = hashlib.blake2b(repr(q).encode(), digest_size=12).digest()
        now[q] = p
        return p
    for ob, _d, _surface, role in rows:
        uid = ob.session_uid
        seen.add(uid)
        got = cache[uid]
        parts.append(part(got, uid, role, ob.name, False))
        if len(parts) % 300 == 0:
            yield
    for uid in [u for u in cache if u not in seen]:
        del cache[uid]
    lo, hi = min(p.lo[1] for p in parts), max(p.hi[1] for p in parts)
    if h.half and (lo > -50.0 or hi < 50.0):
        parts += [part(cache[ob.session_uid], ob.session_uid, role, ob.name, True) for ob, _d, _s, role in rows]
    STATE["made"] = now
    return parts


# --------------------------------------------------------------------------- the calculation, a step at a time

def degrees(radians):
    """An angle setting (stored in single precision) in degrees."""
    return round(math.degrees(radians), 5)


def kinds(h):
    """[(key, degrees from the vertical, how much higher the car stands in mm, name)] of the side lines and their borders, the regulation's first. With the
    additions OUT: the area inside larger (the edge steeper, the car higher), IN: smaller."""
    a, p, up = degrees(h.angle), degrees(h.addition), tolerance(h)
    out = [("LEGAL", a, 0.0, f"{a:g}\u00b0")]
    if p > 1e-6 or up > 0.0:
        text = f"{a:g}" + (f"+{p:g}" if p > 1e-6 else "") + "\u00b0" + (f" +{up:g} mm" if up else "")
        if h.direction in ("OUT", "BOTH"):                         # (from the horizontal the edge then stands at angle + addition)
            out.append(("OUT", a - p, up, text))
        if h.direction in ("IN", "BOTH"):
            out.append(("IN", a + p, -up, text + " inwards"))
    return [(k, round(x, 5), z, n) for k, x, z, n in out]


def tolerance(h):
    from .units import mm_per_unit
    return round(h.height_tolerance * mm_per_unit(h.id_data), 3)


def _inner_kinds(h):
    K = [q[0] for q in kinds(h)]
    return ([] if not h.inner or not h.side else K[1:] or K) + (K[:1] if h.side and h.inner_legal and (len(K) > 1 or not h.inner) else [])


def _area_kind(h):
    K = [q[0] for q in kinds(h)]
    return K[1] if h.area_sides == "ADDITION" and len(K) > 1 else K[0]


def options(scene, h):
    from .units import mm_per_unit
    mm = mm_per_unit(scene)
    L = lambda n: round(getattr(h, n) * mm, 3)
    want = set()
    if h.ped:
        want = {k for k, n in (("BLE", "ble"), ("UPPER", "upper"), ("LOWER", "lower"), ("CORNERS", "corners"), ("WAD", "wad"), ("REAR", "rear"),
                               ("CHILD", "child"), ("ADULT", "adult")) if getattr(h, n)}
    wads = tuple(sorted({L(f"wad{i}") for i in range(1, 5) if getattr(h, f"use_wad{i}")}))
    d = degrees
    return dict(cl.LEGAL, kinds=kinds(h), height=tolerance(h), side=h.side, border=h.side and h.border, inner=_inner_kinds(h), area_of=_area_kind(h),
                want=want, step=max(L("spacing"), 1.0),
                reach=L("reach"), edge=L("edge"), wad_front=L("wad_front"), inside=L("inside"), ble_angle=d(h.ble_angle), ble_second=d(h.ble_second),
                ble_edge=L("ble_edge"), ble_height=L("ble_height"), upper_angle=d(h.upper_angle), lower_angle=d(h.lower_angle), bumper_edge=L("bumper_edge"),
                corner_angle=d(h.corner_angle), gauge=L("gauge"), wads=wads, sphere=L("sphere"), child=(1000.0, 1700.0), adult=(1700.0, L("adult_end")))


def _key(parts, o):
    """What a result was made from: its Parts (their marks hold the car's frame, too) and the options."""
    return tuple(p.mark for p in parts), json.dumps({k: sorted(v) if isinstance(v, set) else v for k, v in o.items()}, sort_keys=True)


def _work(scene):
    """The generator that ends with the results stored."""
    h = settings(scene)
    t0, some = time.perf_counter(), False
    o = options(scene, h) if lines_on(h) else None
    spans = {} if o is None else {None: (cl.looked_at(o), -1.0)}
    for t in TOOLS:
        if t.on(scene):
            spans[t.KEY] = t.spans(scene, h)
    if not spans:
        return
    parts = yield from gather(scene, h, max(q[0] for q in spans.values()), max(q[1] for q in spans.values()))
    STATE["parts"] = len(parts)
    inv = np.linalg.inv(frame(scene))
    yield
    if o is None:
        STATE.update(result=None, key=None, lines=None, batches=None)
    else:
        P = within(parts, *spans[None])
        key = _key(P, o)
        if key != STATE["key"]:
            res = yield from cl.calculate(P, dict(o, memo=STATE["memo"]))
            STATE["memo"] = res.pop("memo", {})
            STATE["result"], STATE["key"], some = res, key, True
            STATE["lines"], STATE["batches"] = _lines(h, o, res), None
    STATE["inverse"], STATE["parts_now"] = inv, parts
    for t in TOOLS:
        st = tool_state(t.KEY)
        if t.KEY not in spans:
            st.clear()
            continue
        P, q = within(parts, *spans[t.KEY]), t.options(scene, h)
        draw = q.get("draw")
        key = _key(P, {k: v for k, v in q.items() if k != "draw"})
        if key != st.get("key") or draw != st.get("draw"):
            yield
            r = st["result"] if key == st.get("key") else (yield from t.work(scene, h, P, q))
            st.update(key=key, draw=draw, result=r, shown=t.shown(scene, h, q, r), inverse=inv, batches=None)
            some = True
            _redraw()
    if some:
        STATE["took"] = time.perf_counter() - t0


def _lines(h, o, r):
    """What is drawn and made curves of: [(name, group, colour, pieces, closed ends)], marks [(point, colour, text)], labels [(point, text, colour, which way
    beside it, the line's direction there)]."""
    lines, marks, labels, opens = [], [], [], []
    w, ins = o["wad_front"], o["inside"]

    def label(P, text, colour, at=0.5, beside=(-1.0, 0.0, 0.0)):
        """beside: which way from the line the text stands (car's frame)."""
        if len(P):
            F = max(P, key=len)
            i = min(len(F) - 1, int(at * len(F)))
            t = F[min(len(F) - 1, i + 3)] - F[max(0, i - 3)]
            labels.append((F[i], text, colour, beside, t / max(np.linalg.norm(t), 1e-9)))
    out = lambda S, sign=1.0: (0.0, sign * math.copysign(1.0, max(S, key=len)[0][1]) if S else sign, 0.0)
    if h.side:
        for i, (a, _deg, _up, name) in reversed(list(enumerate(o["kinds"]))):
            c = "legal" if i == 0 else "plus"
            B = r["borders"].get(a)
            left, right = r["sides"].get(a, ([], []))
            if B is not None:
                left, right = B["left"], B["right"]
                if i == 0:
                    label(B["front"], f"{w:g} from the ground", c, 0.5, (1.0, 0.0, 0.0) if len(o["kinds"]) > 1 and tolerance(h) else (-1.0, 0.0, 0.0))
                elif tolerance(h):
                    label(B["front"], f"{w:g}, car {abs(_up):g} {'higher' if _up > 0 else 'lower'}", c, 0.3)
                lines.append((f"Border {name}", "border", c, [left, B["front"], right]))
                marks += [(p, c) for p in B["corners"] if p is not None]
                opens += [(g[0], g[1]) for g in B["open"] if g is not None]
            else:
                lines.append((f"Side Line {name}", "side", c, [left, right]))
            for S in (left, right):
                label(S, name, c, 0.3 + 0.35 * i, out(S))
            I = r["inner"].get(a)
            if I is not None:
                k = "in_legal" if i == 0 else "in_plus"
                lines.append((f"Inside {ins:g} {name}", "inner", k, [I["left"], I["front"], I["right"]]))
                marks += [(p, k) for p in I["corners"] if p is not None]
                opens += [(g[0], g[1]) for g in I["open"] if g is not None and g[2] > 0.5]
                for S in (I["left"], I["right"]):
                    label(S, f"{name}, {ins:g} inside", k, 0.4 + 0.3 * (i == 0), out(S, -1.0))
    if h.ped:
        for key, name, c in (("ble", "Leading Edge", "ble"), ("upper", "Upper Bumper Line", "upper"), ("lower", "Lower Bumper Line", "lower"), ("rear", "Bonnet Rear Line", "rear")):
            if r[key] and (key != "ble" or h.ble):
                lines.append((name, key, c, [r[key]]))
                label(r[key], name, c, {"upper": 0.2, "rear": 0.3}.get(key, 0.35), (1.0 if key == "rear" else -1.0, 0.0, 0.0))
        if h.wad:
            for x, F in sorted(r["wads"].items()):
                if F and not (x == w and r["borders"]):             # (else it is part of the border)
                    lines.append((f"Wrap Around {x:g}", "wad", "wad", [F]))
                    label(F, f"WAD {x:g}", "wad", 0.6)
            for x, F in sorted(r["wads_moved"].items()):
                if F and not (x == w and "OUT" in r["borders"]):
                    t = f"car {tolerance(h):g} {'higher' if x <= w else 'lower'}"
                    lines.append((f"Wrap Around {x:g} {t}", "wad", "wad_plus", [F]))
                    label(F, f"WAD {x:g}, {t}", "wad_plus", 0.25, (1.0, 0.0, 0.0) if x > w else (-1.0, 0.0, 0.0))
        if h.ble and r["ble_higher"]:
            lines.append((f"Leading Edge car {tolerance(h):g} higher", "ble", "wad_plus", [r["ble_higher"]]))
        for _s, p in r["corners"]:
            marks.append((p, "corner"))
            labels.append((p, "corner of bumper", "corner", (0.0, math.copysign(1.0, p[1]), 0.0), None))
        if h.ble:
            marks += [(p, "ble") for p in r["ble_corners"] if p is not None]
        for k in ("CHILD", "ADULT"):
            T = r["areas"].get(k)
            if T is not None and len(T):
                labels.append((T[len(T) // 3].mean(0), k.lower() + " head area", k, None, None))
    L = [np.concatenate([F, 0.5 * (F[1:] + F[:-1])]) for _n, _g, _c, groups, *_r in lines for G in groups for F in G if len(F)]
    return {"lines": lines, "marks": marks, "labels": labels, "open": opens, "areas": r["areas"], "points": np.concatenate(L) if L else np.zeros((0, 3))}


def _who(rows):
    return [(ob.session_uid, role) for ob, _d, _s, role in rows]


def _look(scene, h):
    """The generator that finds out whether other objects than before belong to the skin (after a click, when only this may have changed)."""
    if _who((yield from _seek(scene, h))) != STATE["shown"]:
        STATE["dirty"] = True


def _start(scene):
    STATE["dirty"] = STATE["maybe"] = STATE["looks"] = False
    STATE["work"] = _work(scene)


def _tick():
    scene = bpy.context.scene
    h = settings(scene)
    if not on(h):
        STATE["work"], STATE["dirty"] = None, False
        return None
    try:
        if STATE["work"] is None:
            if STATE["maybe"] and not STATE["dirty"]:               # (a click in a large model must not cost a look at everything)
                STATE["maybe"], STATE["looks"], STATE["work"] = False, True, _look(scene, h)
            elif not STATE["dirty"]:
                return None
            elif STATE["took"] > 0.3 and time.perf_counter() - STATE["since"] < PAUSE:       # (a slow model: when nothing moved for a moment)
                return 0.05
            else:
                _start(scene)
        until = time.perf_counter() + SLICE
        while time.perf_counter() < until:
            next(STATE["work"])
    except StopIteration:
        STATE["work"], looked, STATE["looks"] = None, STATE["looks"], False
        if not looked:
            _redraw()
    except ReferenceError:                                          # (objects gone meanwhile)
        STATE["work"], STATE["dirty"], STATE["check"] = None, True, True
    except Exception as e:
        STATE["work"] = None
        print(f"surfcore: design helper: {e!r}")
        STATE["error"] = repr(e)
    return 0.0 if STATE["work"] is not None or STATE["dirty"] or STATE["maybe"] else None


def look_again(everything=False):
    """The lines are worked out again soon (everything: each object is looked at, not only those reported as changed)."""
    if everything:
        STATE["check"] = True
    STATE["dirty"], STATE["since"] = True, time.perf_counter()
    if not bpy.app.timers.is_registered(_tick):
        bpy.app.timers.register(_tick, first_interval=0.02)


def update_now(scene=None):
    """All of it at once (scripts, Create Helper Curves). Returns the result of the lines (of a further tool: tool_state(KEY)["result"])."""
    scene = scene or bpy.context.scene
    if not on(settings(scene)):
        return None
    if STATE["work"] is None or STATE["dirty"] or STATE["looks"]:
        _start(scene)
    for _ in STATE["work"]:
        pass
    STATE["work"] = None
    return STATE["result"]


def changed(scene, names, depsgraph):
    """From the depsgraph handler: names of changed surfaces and meshes; also when something was hidden, shown or deleted."""
    if not on(settings(scene)) or not (names or depsgraph.id_type_updated('COLLECTION') or depsgraph.id_type_updated('SCENE')):
        return
    if names:
        STATE["changed"].update(names)
        look_again()
    else:
        STATE["maybe"] = True
        if not bpy.app.timers.is_registered(_tick):
            bpy.app.timers.register(_tick, first_interval=0.1)


def forget():
    """After an undo or with another file: everything may be different."""
    STATE["check"], STATE["work"] = True, None                      # (it may hold objects that are gone)
    if on(settings()):
        look_again(True)


# --------------------------------------------------------------------------- drawing

def _shape(M, P):
    return moved(M, P).astype(np.float32)


def _batches(got, inv):
    """What the graphics card draws, made once after each calculation. Of `got`: lines, areas, open; fills [(triangles, (r, g, b, a), moved by (mm, car's
    frame))], thin [(pairs of points, colour)] (lines that lie on nothing)."""
    from gpu_extras.batch import batch_for_shader
    import gpu
    line, flat = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR'), gpu.shader.from_builtin('UNIFORM_COLOR')
    up = np.array([0.0, 0.0, 1.0])

    def lifted(P):                                                  # (1 mm towards the outside: not in the skin's own depth)
        a = np.array([0.0, 0.0, 1.0]) - 0.6 * np.array([1.0, 0.0, 0.0])
        O = np.repeat(a[None], len(P), axis=0)
        O[:, 1] = np.clip(P[:, 1] / 700.0, -1.0, 1.0)
        return P + O / np.linalg.norm(O, axis=1)[:, None]
    out = {"lines": [], "areas": [], "open": None, "fills": [], "thin": []}
    for _name, group, colour, pieces in got["lines"]:
        seg = [np.repeat(lifted(F), 2, axis=0)[1:-1] for S in pieces for F in S if len(F) > 1]
        if seg:
            out["lines"].append((colour, 3.0 if group in ("border", "side", "inner") else 2.0,
                                 batch_for_shader(line, 'LINES', {"pos": _shape(inv, np.concatenate(seg))})))
    for T, colour, way in got.get("fills", ()):
        if len(T):
            out["fills"].append((colour, batch_for_shader(flat, 'TRIS', {"pos": _shape(inv, T.reshape(-1, 3) + np.asarray(way, float))})))
    for Q, colour in got.get("thin", ()):
        if len(Q):
            out["thin"].append((colour, batch_for_shader(line, 'LINES', {"pos": _shape(inv, Q)})))
    for k, T in got["areas"].items():
        if len(T):
            out["areas"].append((k, batch_for_shader(flat, 'TRIS', {"pos": _shape(inv, T.reshape(-1, 3) + 4.0 * up)})))
    if got["open"]:
        out["open"] = batch_for_shader(line, 'LINES', {"pos": _shape(inv, np.array([p for g in got["open"] for p in g]))})
    return out


class _Lines:
    """The lines of UN R127 as one of the states below."""

    def get(self, k, other=None):
        return STATE["lines"] if k == "shown" else STATE.get(k, other)

    def __getitem__(self, k):
        return self.get(k)

    def __setitem__(self, k, v):
        STATE[k] = v


def _drawn(h):
    """What there is to draw: [state with shown, inverse, batches]."""
    out = [_Lines()] if lines_on(h) and STATE["lines"] else []
    return out + [st for t in TOOLS if t.on(h.id_data) for st in [tool_state(t.KEY)] if st.get("shown")]


def _setup_lines(scene):
    """Ground, centre plane and arrow in scene space: (triangles of the ground, lines)."""
    M = frame(scene)
    inv = np.linalg.inv(M)
    x0, x1, w, top = -400.0, 3000.0, 1100.0, 1400.0
    if on(settings(scene)) and STATE.get("parts_now"):
        x0 = min(p.lo[0] for p in STATE["parts_now"]) - 400.0
        x1 = x0 + 3400.0
    G = [(x0, -w, 0), (x1, -w, 0), (x1, w, 0), (x0, w, 0)]
    C = [(x0, 0, 0), (x1, 0, 0), (x1, 0, top), (x0, 0, top)]
    grid = [((x, -w, 0), (x, w, 0)) for x in np.arange(math.ceil(x0 / 500) * 500, x1, 500.0)] + [((x0, y, 0), (x1, y, 0)) for y in (-1000, -500, 0, 500, 1000)]
    ring = [(q[i], q[(i + 1) % 4]) for q in (G, C) for i in range(4)]
    a = x0 - 100.0
    arrow = [((x0 + 300, 0, 0), (a - 250, 0, 0)), ((a - 250, 0, 0), (a - 120, 90, 0)), ((a - 250, 0, 0), (a - 120, -90, 0))]
    tri = [G[0], G[1], G[2], G[0], G[2], G[3]]
    P = lambda L: _shape(inv, np.array(L, float).reshape(-1, 3))
    return P(tri), P(grid), P(ring), P(arrow), moved(inv, [[a - 260, 0, 0]])[0]


def _draw():
    scene = bpy.context.scene
    h = settings(scene)
    if h is None or not (h.show_setup or on(h)):
        return
    import gpu
    from gpu_extras.batch import batch_for_shader
    line, flat = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR'), gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')
    size = gpu.state.viewport_get()[2:]
    try:
        if h.show_setup:
            tri, grid, ring, arrow, _p = _setup_lines(scene)
            c = COLOURS["setup"]
            gpu.state.depth_test_set('LESS_EQUAL')
            flat.bind()
            flat.uniform_float("color", (*c, 0.08))
            batch_for_shader(flat, 'TRIS', {"pos": tri}).draw(flat)
            line.bind()
            line.uniform_float("viewportSize", size)
            for P, w, a in ((grid, 1.0, 0.25), (ring, 1.0, 0.6), (arrow, 3.0, 0.95)):
                line.uniform_float("lineWidth", w)
                line.uniform_float("color", (*c, a))
                batch_for_shader(line, 'LINES', {"pos": P}).draw(line)
        for st in _drawn(h):
            if st.get("batches") is None:
                st["batches"] = _batches(st["shown"], st["inverse"])
            b = st["batches"]
            gpu.state.depth_test_set('LESS_EQUAL')
            flat.bind()
            for k, batch in b["areas"]:
                flat.uniform_float("color", (*COLOURS[k], 0.22))
                batch.draw(flat)
            for colour, batch in b["fills"]:
                flat.uniform_float("color", colour)
                batch.draw(flat)
            line.bind()
            line.uniform_float("viewportSize", size)
            for test, alpha in (('NONE', 0.25), ('LESS_EQUAL', 1.0)):          # what the body hides: faint
                gpu.state.depth_test_set(test)
                for colour, w, batch in b["lines"]:
                    line.uniform_float("lineWidth", w)
                    line.uniform_float("color", (*COLOURS[colour], alpha))
                    batch.draw(line)
                line.uniform_float("lineWidth", 1.0)
                for colour, batch in b["thin"]:
                    line.uniform_float("color", (*COLOURS[colour], alpha))
                    batch.draw(line)
            gpu.state.depth_test_set('NONE')
            if b["open"] is not None:
                line.uniform_float("lineWidth", 2.0)
                line.uniform_float("color", (*COLOURS["open"], 1.0))
                b["open"].draw(line)
    except Exception as e:                                          # never break drawing
        print(f"surfcore: design helper: {e!r}")
    finally:
        gpu.state.depth_test_set('NONE')
        gpu.state.blend_set('NONE')


def beside(q, way, w, tall, far, points, used):
    """(x, y) of a text w wide and tall high: on the side `way` (unit; None: anywhere near) of the pixel q, `far` away or a little further, clear of the
    lines (their points as pixels) and of the texts before it (used: [(x, y, w)])."""
    if way is None:
        x, y = q[0] - 0.5 * w, q[1] - 0.5 * tall
        tries = [(0.0, 0.5 * i * tall * j) for i in range(9) for j in ((1, -1) if i else (1,))]
    else:
        x = q[0] + way[0] * far - (0.0 if way[0] > 0.35 else w if way[0] < -0.35 else 0.5 * w)
        y = q[1] + way[1] * far - (0.0 if way[1] > 0.35 else tall if way[1] < -0.35 else 0.5 * tall)
        # (a little further away, or along the line)
        tries = [(0.4 * tall * (i * way[0] - 2.0 * j * way[1]), 0.4 * tall * (i * way[1] + 2.0 * j * way[0])) for j in (0, 1, -1, 2, -2, 4, -4, 8, -8, 12, -12, 16, -16) for i in range(4)]
        up = 1.0 if way[1] > -0.35 else -1.0                         # (many texts at one place: above each other)
        tries += [(0.0, 1.6 * tall * i * up) for i in (1, 2, 3, 4, 5, 6)]
    least, best, pad = None, (x, y), 0.3 * tall
    for a, b in tries:
        u, v = x + a, y + b
        n = 1000 * sum(abs(v - f) < 1.5 * tall and u < e + g + 4 and e < u + w + 4 for e, f, g in used)
        n += int(((points > (u - pad, v - pad)) & (points < (u + w + pad, v + tall + pad))).all(1).sum()) if len(points) else 0
        if least is None or n < least:
            least, best = n, (u, v)
        if not n:
            break
    return best


def _draw_text():
    scene, region = bpy.context.scene, bpy.context.region
    h, rv = settings(scene), getattr(bpy.context, "region_data", None)
    if h is None or rv is None or not (h.show_setup or on(h)):
        return
    import blf
    from . import dots, viewmath
    ui = bpy.context.preferences.system.ui_scale
    text = []
    if h.show_setup:
        text.append((_setup_lines(scene)[4], "front", "setup", None, None))
    for st in _drawn(h):
        got, inv = st["shown"], st["inverse"]
        if got["marks"]:
            at = [(viewmath.location_3d_to_region_2d(region, rv, moved(inv, p[None])[0]), c) for p, c in got["marks"]]
            at = [(q, c) for q, c in at if q is not None]
            dots.draw([(q[0], q[1], 0.0) for q, _c in at], 8.0 * ui, colors=[(*COLOURS[c], 1.0) for _q, c in at])
        if h.labels:
            text += [(*moved(inv, p[None]), t, c, *(None if e is None else inv[:3, :3] @ e for e in (d, a))) for p, t, c, d, a in got["labels"]]
    blf.size(0, 12 * ui)
    blf.enable(0, blf.SHADOW)
    blf.shadow(0, 6, 0.0, 0.0, 0.0, 0.85)                           # (6: a dark edge round the letters)
    blf.shadow_offset(0, 0, 0)
    used, tall, points = [], blf.dimensions(0, "Ag0")[1], np.zeros((0, 2))
    P = [moved(st["inverse"], st["shown"]["points"]) for st in _drawn(h)] if len(text) > 1 else []
    if sum(map(len, P)):
        P = np.concatenate(P)
        X = np.concatenate([P, np.ones((len(P), 1))], axis=1) @ viewmath.projection(region, rv).T
        X = X[X[:, 3] > 1e-9]
        points = (X[:, :2] / X[:, 3:] * 0.5 + 0.5) * (region.width, region.height)
    for p, t, c, d, a in text:
        q = viewmath.location_3d_to_region_2d(region, rv, p)
        if q is None:
            continue
        w, way = blf.dimensions(0, t)[0], None
        if d is not None:
            seen = []
            for e in (d, a):                                        # (20 mm to that side and along the line, as seen in this view)
                v = viewmath.location_3d_to_region_2d(region, rv, p + 20.0 * e) if e is not None else None
                v = np.array([v[0] - q[0], v[1] - q[1]]) if v is not None else np.zeros(2)
                seen.append(v / np.hypot(*v) if np.hypot(*v) > 1e-3 else None)
            way = seen[0]
            if way is not None and seen[1] is not None:             # square to the line
                u = np.array([-seen[1][1], seen[1][0]])
                if abs(u @ way) > 0.05:
                    way = u * math.copysign(1.0, u @ way)
            if way is None:                                         # (seen along it)
                way = np.array([0.0, 1.0])
        x, y = beside(q, way, w, tall, 11.0 * ui, points, used)
        used.append((x, y, w))
        blf.color(0, *COLOURS[c], 1.0)
        blf.position(0, round(x), round(y), 0)
        blf.draw(0, t)
    blf.disable(0, blf.SHADOW)


# --------------------------------------------------------------------------- curves

def _smooth_runs(P, most=8.0):
    """A polyline taken apart at its corners (degrees between neighbouring segments)."""
    D = np.diff(P, axis=0)
    D /= np.maximum(np.linalg.norm(D, axis=1), 1e-12)[:, None]
    bend = np.degrees(np.arccos(np.clip((D[:-1] * D[1:]).sum(1), -1.0, 1.0)))
    at = [0] + [i + 1 for i in np.flatnonzero(bend > most)] + [len(P) - 1]
    return [P[a:b + 1] for a, b in zip(at[:-1], at[1:]) if b > a]


def fitted(P, tol):
    """A curve of degree 3 through a run's ends, within tol of its points (as few spans as that takes): (curve, largest distance)."""
    from . import sc
    if len(P) < 5:
        t = np.append(0.0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1)))
        s = np.linspace(0.0, t[-1], 7)
        P = np.stack([np.interp(s, t, P[:, i]) for i in range(3)], axis=1)
    pts = [tuple(p) for p in P.tolist()]
    n, best = 1, None
    while n <= max(1, len(P) - 4):
        try:
            c = sc.curve_fit(pts, 3, n)
        except (ValueError, RuntimeError):
            break
        far = max(np.linalg.norm(np.array(q) - p) for (_u, q), p in zip(sc.curve_closest_many(c, pts), P))
        if best is None or far < best[1]:
            best = c, far
        if far <= tol:
            break
        n = n + max(1, n // 2)
    return best


def off_skin(parts, crv, samples=33):
    """The largest distance of a curve (car's frame, mm) from the skin."""
    from . import sc
    P = np.array([sc.curve_eval(crv, float(t), 0)[0] for t in np.linspace(crv[1][0], crv[1][-1], samples)])
    skin, far = cl.Skin(parts), 0.0
    for p in P:
        for reach in (3.0, 30.0, 300.0):
            tri = skin.box(p - reach, p + reach)
            if len(tri[1]):
                d = float(np.linalg.norm(cl.nearest_on(parts, tri, p, reach) - p))
                if d <= reach:
                    break
        else:
            d = 300.0
        far = max(far, d)
    return far


def make_curves(context, tol=0.05, what=("border", "side", "inner", "ble", "upper", "lower", "rear", "wad", "tool")):
    """The lines as curves in a group for each connected line: [(group's name, curve objects, off the skin in mm; None: it does not lie on it)]."""
    from .cadshare import _parent, new_group
    from .curveedit import new_curve
    from .grouping import alias_name
    scene = context.scene
    if not on(settings(scene)):
        return []
    update_now(scene)
    inv, parts, out = STATE["inverse"], STATE["parts_now"], []
    for name, group, _c, sets in [q for st in _drawn(settings(scene)) for q in st["shown"]["lines"]]:
        # (a further tool's lines: "tool", those that lie on nothing: "tool free")
        if group.split()[0] not in what:
            continue
        runs = [R for S in sets for F in S if len(F) > 1 for R in _smooth_runs(F)]
        made, far = [], 0.0
        for R in runs:
            if np.linalg.norm(np.diff(R, axis=0), axis=1).sum() < 0.5:
                continue
            got_c = fitted(R, tol)
            if got_c is None:
                continue
            c = got_c[0]
            cv = np.array(c[2], float)
            cv[0], cv[-1] = R[0], R[-1]                              # (exactly the same corner points on both curves)
            c = c[0], c[1], [tuple(p) for p in cv.tolist()], c[3]
            far = max(far, off_skin(parts, c)) if group != "tool free" else None
            made.append((c[0], c[1], [tuple(p) for p in moved(inv, cv).tolist()], c[3]))
        if made:
            g = new_group(context, alias_name(name))
            obs = []
            for c in made:
                ob = new_curve(context, alias_name(name.lower().replace(" ", "_")), c)
                _parent(ob, g)
                obs.append(ob)
            out.append((g.name, obs, far))
    return out


# --------------------------------------------------------------------------- operators

class SURFCORE_OT_car_setup(bpy.types.Operator):
    """Car Setup: which way the car faces, its centre plane, the ground and the attitude, and which surfaces are bonnet, bumper, windscreen, lamps ...
    The other tools of Design Helper read it. Opens and closes its box; it moves nothing"""
    bl_idname = "surfcore.car_setup"
    bl_label = "Car Setup"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        h = settings(context.scene)
        h.open_setup = not h.open_setup
        h.show_setup = h.open_setup
        _redraw()
        return {'FINISHED'}


class SURFCORE_OT_bonnet_side_line(bpy.types.Operator):
    """Bonnet Side Line: where a straight edge of 700 mm at 45 degrees touches both sides of the front (UN R127, 2.32), the same with the Car Setup
    Addition of 2 degrees, joined with the line 1000 mm from the ground to one border, and the border 82.5 mm inside. The lines follow the model.
    Chosen again: off"""
    bl_idname = "surfcore.bonnet_side_line"
    bl_label = "Bonnet Side Line"
    bl_options = {'UNDO', 'INTERNAL'}

    def execute(self, context):
        h = settings(context.scene)
        h.side = not h.side
        _redraw()
        return {'FINISHED'}


class SURFCORE_OT_pedestrian_lines(bpy.types.Operator):
    """Pedestrian Lines: the other lines of UN R127 on the front, each to be switched: bonnet leading edge, bumper lines and corners, wrap around distances,
    bonnet rear line, head impact areas. The lines follow the model. Chosen again: off"""
    bl_idname = "surfcore.pedestrian_lines"
    bl_label = "Pedestrian Lines"
    bl_options = {'UNDO', 'INTERNAL'}

    def execute(self, context):
        h = settings(context.scene)
        h.ped = not h.ped
        _redraw()
        return {'FINISHED'}


class SURFCORE_OT_helper_curves(bpy.types.Operator):
    """Create Helper Curves: the lines shown by the tools of Design Helper as curves, one group for each line; those of a border share their corner
    points. For trimming, projecting and aligning"""
    bl_idname = "surfcore.helper_curves"
    bl_label = "Create Helper Curves"
    bl_options = {'REGISTER', 'UNDO'}
    border: BoolProperty(name="Border", default=True, description="The side lines, joined with the line 1000 mm from the ground")
    inner: BoolProperty(name="Border Inside", default=True, description="The border inside it (82.5 mm)")
    others: BoolProperty(name="Pedestrian Lines", default=True, description="Leading edge, bumper lines, wrap around distances, bonnet rear line")
    tools: BoolProperty(name="Other Tools", default=True, description="The lines of the other tools of Design Helper that are on")
    tolerance: FloatProperty(name="Tolerance", default=0.00005, min=1e-7, unit='LENGTH', precision=4, description="How far the curves may lie from the points of the lines")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        from .curveedit import _select
        from .units import mm_per_unit
        if not on(settings(context.scene)):
            self.report({'WARNING'}, "Create Helper Curves: switch a tool of Design Helper on first")
            return {'CANCELLED'}
        what = (("border", "side") if self.border else ()) + (("inner",) if self.inner else ()) + (("ble", "upper", "lower", "rear", "wad") if self.others else ()) + (
            ("tool",) if self.tools else ())
        made = make_curves(context, self.tolerance * mm_per_unit(context.scene), what)
        if not made:
            self.report({'WARNING'}, "Create Helper Curves: no lines found on the model")
            return {'CANCELLED'}
        _select(context, [o for _n, obs, _f in made for o in obs])
        lying = [(n, f) for n, _o, f in made if f is not None]
        self.report({'INFO'}, f"Create Helper Curves: {sum(len(m[1]) for m in made)} curves in {len(made)} groups" + ("" if not lying else
                              f", at most {max(f for _n, f in lying):.3f} mm off the skin ({', '.join(f'{n} {f:.3f}' for n, f in lying)})"))
        return {'FINISHED'}


class SURFCORE_OT_helper_remove(bpy.types.Operator):
    """Remove Helpers: every display of Design Helper off in one go; the values and the parts named in Car Setup stay"""
    bl_idname = "surfcore.helper_remove"
    bl_label = "Remove Helpers"
    bl_options = {'UNDO', 'INTERNAL'}

    def execute(self, context):
        h = settings(context.scene)
        h.side = h.ped = h.show_setup = h.open_setup = False
        for t in TOOLS:
            t.off(context.scene)
        STATE["tools"].clear()
        STATE.update(lines=None, result=None, key=None, batches=None, parts_now=None, memo={}, made={})
        STATE["cache"].clear()
        _redraw()
        return {'FINISHED'}


def unset(group, names, prefix="h_"):
    """These settings as they come."""
    for n in names:
        if prefix + n in group:                                     # (a length: units.real_length_property)
            del group[prefix + n]
        group.property_unset(n)


class SURFCORE_OT_helper_reset(bpy.types.Operator):
    """Every value of the tools that are on back to that of the regulation or, where there is none, to the start value; the Car Setup Addition to 2 degrees outwards"""
    bl_idname = "surfcore.helper_reset"
    bl_label = "Reset to Legal Values"
    bl_options = {'UNDO', 'INTERNAL'}

    def execute(self, context):
        h = settings(context.scene)
        if lines_on(h):
            unset(h, VALUES)
        for t in TOOLS:
            if t.on(context.scene):
                t.reset(context.scene)
        look_again()
        _redraw()
        return {'FINISHED'}


class SURFCORE_OT_car_part(bpy.types.Operator):
    """Says what the picked surfaces are"""
    bl_idname = "surfcore.car_part"
    bl_label = "Car Part"
    bl_options = {'UNDO', 'INTERNAL'}
    role: EnumProperty(items=ROLES)

    @classmethod
    def description(cls, _context, properties):
        return "The picked surfaces: " + next(d for k, _n, d in ROLES if k == properties.role)

    def execute(self, context):
        obs = [o.parent if o.get("sc_display") and o.parent is not None else o for o in context.selected_objects if o.type == 'MESH']
        obs = {o.name: o for o in obs}
        if not obs:
            self.report({'INFO'}, "Car Setup: pick surfaces first")
            return {'CANCELLED'}
        for o in obs.values():
            if self.role == "NONE":
                if ROLE in o:
                    del o[ROLE]
            else:
                o[ROLE] = self.role
        look_again()
        self.report({'INFO'}, f"Car Setup: {len(obs)} object(s): " + next(n for k, n, _d in ROLES if k == self.role))
        return {'FINISHED'}


class SURFCORE_OT_car_ground(bpy.types.Operator):
    """The ground at the lowest place of the picked objects (the tyres), in the car's direction up"""
    bl_idname = "surfcore.car_ground"
    bl_label = "Ground Under Picked"
    bl_options = {'UNDO', 'INTERNAL'}

    def execute(self, context):
        h = settings(context.scene)
        up, low = AXES[h.up], []
        for o in context.selected_objects:
            if o.type == 'MESH' and len(o.data.vertices):
                low.append((_points_of(o, o.data) @ up).min())
        if not low:
            self.report({'INFO'}, "Car Setup: pick the tyres first")
            return {'CANCELLED'}
        h.ground_from, h.ground = "HEIGHT", float(min(low))
        return {'FINISHED'}


# --------------------------------------------------------------------------- the boxes in the sidebar

def _roles_count(scene):
    n = {}
    for o in scene.objects.values():
        r = o.get(ROLE)
        if r:
            n[r] = n.get(r, 0) + 1
    return n


def draw_control(layout, context):
    """The boxes of Design Helper at the top of the sidebar, while the tools are on."""
    h = settings(context.scene)
    if h is None:
        return
    if h.open_setup:
        _draw_setup(layout.box(), context, h)
    if h.side:
        _draw_side(layout.box(), h)
    if h.ped:
        _draw_ped(layout.box(), h)
    for t in TOOLS:
        if t.on(context.scene):
            t.draw_box(layout.box(), context, h)
    if on(h):
        b = layout.box().column(align=True)
        b.prop(h, "labels")
        if lines_on(h):
            b.prop(h, "spacing")
        b.operator("surfcore.helper_curves")
        b.operator("surfcore.helper_reset")
        b.operator("surfcore.helper_remove")
        if lines_on(h):
            b.label(text=SOURCE)
        b.label(text=AID)
        r = STATE["result"] if lines_on(h) else None
        if r:
            for n in r["notes"]:
                _wrapped(b, context, n)
            if h.side and (h.inner or h.inner_legal) and r.get("front_by"):
                _wrapped(b, context, f"front inside: {r['front_by']} is the more rearward one")


def _wrapped(col, context, text):
    """A text over as many lines as the sidebar needs."""
    from .palette import text_width
    w = max(120.0, (context.region.width if context.region else 280) / context.preferences.system.ui_scale - 88.0)      # (the box, the tabs and the icon)
    row = ""
    icon = 'INFO'
    for word in text.split():
        if row and text_width(row + " " + word) > w:
            col.label(text=row, icon=icon)
            row, icon = word, 'BLANK1'
        else:
            row = (row + " " + word).strip()
    col.label(text=row, icon=icon)


def _head(b, text, op):
    row = b.row()
    row.label(text=text, icon='AUTO')
    row.operator(op, text="", icon='X', emboss=False)


def _draw_setup(b, context, h):
    _head(b, "Car Setup", "surfcore.car_setup")
    b.prop(h, "show_setup")
    col = b.column(align=True)
    col.use_property_split = True
    col.prop(h, "front")
    col.prop(h, "up")
    col.prop(h, "centre")
    col.prop(h, "half")
    col = b.column(align=True)
    col.use_property_split = True
    col.prop(h, "ground_from")
    if h.ground_from == "HEIGHT":
        col.prop(h, "ground")
        col.operator("surfcore.car_ground")
    else:
        for n in ("front_x", "front_z", "front_r", "rear_x", "rear_z", "rear_r"):
            col.prop(h, n)
    col = b.column(align=True)
    col.use_property_split = True
    col.prop(h, "attitude")
    a = "laden" if h.attitude == "LADEN" else "normal"
    for n in ("height", "pitch", "roll"):
        col.prop(h, f"{a}_{n}")
    col = b.column(align=True)
    col.use_property_split = True
    col.prop(h, "skin")
    col.prop(h, "reach")
    col.use_property_split = False
    col.label(text="The picked surfaces are:")
    grid = col.grid_flow(columns=2, align=True)
    n = _roles_count(context.scene)
    for k, name, _d in ROLES:
        grid.operator("surfcore.car_part", text=name + (f" ({n[k]})" if n.get(k) else "")).role = k


def _draw_side(b, h):
    _head(b, "Bonnet Side Line", "surfcore.bonnet_side_line")
    col = b.column(align=True)
    col.use_property_split = True
    for n in ("angle", "addition", "direction", "height_tolerance", "edge"):
        col.prop(h, n)
    col.prop(h, "border")
    r = col.row()
    r.active = h.border or h.inner or h.inner_legal
    r.prop(h, "wad_front")
    col.prop(h, "inner")
    col.prop(h, "inner_legal")
    r = col.row()
    r.active = h.inner or h.inner_legal
    r.prop(h, "inside")


def _draw_ped(b, h):
    _head(b, "Pedestrian Lines", "surfcore.pedestrian_lines")
    if not h.side:
        col = b.column(align=True)
        col.use_property_split = True
        col.prop(h, "addition")
        col.prop(h, "height_tolerance")
    for name, values in (("ble", ("ble_angle", "ble_second", "ble_edge", "ble_height")), ("upper", ("upper_angle", "bumper_edge")), ("lower", ("lower_angle",)),
                         ("corners", ("corner_angle", "gauge")), ("wad", ()), ("rear", ("sphere",)), ("child", ()), ("adult", ("adult_end",))):
        b.prop(h, name)
        if not getattr(h, name):
            continue
        col = b.column(align=True)
        col.use_property_split = True
        for v in values:
            col.prop(h, v)
        if name == "wad":
            for i in range(1, 5):
                row = col.row(align=True)
                row.use_property_split = False
                row.prop(h, f"use_wad{i}", text="")
                row.prop(h, f"wad{i}", text="")
    if h.side and (h.child or h.adult):
        b.prop(h, "area_sides", expand=False)


# --------------------------------------------------------------------------- settings

def _changed(_self, _context):
    look_again()
    _redraw()


def _length(name, metres, label, text, **kw):
    from .units import real_length_property
    kw.setdefault("precision", 4)                                   # (0.445 m, not 0.44)
    return real_length_property("h_" + name, metres, name=label, description=text, update=_changed, **kw)


def _angle(degrees, label, text, lo=0.0, hi=89.0):
    return FloatProperty(name=label, description=text, default=math.radians(degrees), min=math.radians(lo), max=math.radians(hi), subtype='ANGLE', update=_changed)


def _switch(label, text, default=True):
    return BoolProperty(name=label, description=text, default=default, update=_changed)


ANGLES = ("angle", "addition", "direction", "area_sides", "ble_angle", "ble_second", "upper_angle", "lower_angle", "corner_angle", "use_wad1", "use_wad2", "use_wad3", "use_wad4")
VALUES = ANGLES + ("height_tolerance", "edge", "wad_front", "inside", "ble_edge", "ble_height", "bumper_edge", "gauge", "sphere", "adult_end", "wad1", "wad2", "wad3", "wad4")


class SurfcoreHelper(bpy.types.PropertyGroup):
    open_setup: BoolProperty(options={'HIDDEN'})
    show_setup: BoolProperty(name="Show Ground and Centre Plane", description="Ground, centre plane and an arrow to the front in the view")
    front: EnumProperty(name="Front Towards", items=_AXIS_ITEMS, default="XN", update=_changed, description="Which way the car drives. Most car data: -X")
    up: EnumProperty(name="Up", items=_AXIS_ITEMS, default="ZP", update=_changed, description="Which way is up")
    centre: _length("centre", 0.0, "Centre Plane", "Where the car's centre plane lies on the axis across the car (Y = 0 in most car data)")
    half: _switch("Mirror a Half Model", "When all surfaces lie on one side of the centre plane, the other half is taken as its mirror image")
    ground_from: EnumProperty(name="Ground", default="HEIGHT", update=_changed, items=[
        ("HEIGHT", "Height", "The ground at a height"),
        ("WHEELS", "Wheels", "The ground under the wheels: their centres and the radii of the loaded tyres; it can slope against the model")])
    ground: _length("ground", 0.0, "Ground Height", "Where the ground lies on the axis up, before the attitude")
    front_x: _length("front_x", 0.0, "Front Wheel Along", "The front wheel centre on the axis along the car")
    front_z: _length("front_z", 0.3, "Front Wheel Height", "The front wheel centre on the axis up")
    front_r: _length("front_r", 0.32, "Front Tyre Radius", "From the wheel centre to the ground, under load", min=0.0)
    rear_x: _length("rear_x", 2.7, "Rear Wheel Along", "The rear wheel centre on the axis along the car")
    rear_z: _length("rear_z", 0.3, "Rear Wheel Height", "The rear wheel centre on the axis up")
    rear_r: _length("rear_r", 0.32, "Rear Tyre Radius", "From the wheel centre to the ground, under load", min=0.0)
    attitude: EnumProperty(name="Attitude", default="NORMAL", update=_changed, items=[
        ("NORMAL", "Normal Ride", "UN R127 measures in the normal ride attitude: mass in running order, driver, a passenger in front, as at 40 km/h"),
        ("LADEN", "Laden", "The loaded car")])
    normal_height: _length("normal_height", 0.0, "Height", "The car this much higher above the ground than in the data (negative: lower). Every line follows")
    normal_pitch: _angle(0.0, "Pitch", "The nose down by this angle (negative: up), about the ground at the scene's origin, with Wheels between the axles", -10.0, 10.0)
    normal_roll: _angle(0.0, "Roll", "The right side down by this angle (negative: the left)", -10.0, 10.0)
    laden_height: _length("laden_height", 0.0, "Height", "The loaded car this much higher above the ground than in the data (negative: lower). Every line follows")
    laden_pitch: _angle(0.0, "Pitch", "The nose down by this angle (negative: up), about the ground at the scene's origin, with Wheels between the axles", -10.0, 10.0)
    laden_roll: _angle(0.0, "Roll", "The right side down by this angle (negative: the left)", -10.0, 10.0)
    skin: EnumProperty(name="Skin", default="VISIBLE", update=_changed, items=[
        ("VISIBLE", "All Visible", "Every visible surface and mesh, but those named Not Skin"),
        ("NAMED", "Named Parts", "Only the visible ones named below")])
    reach: _length("reach", 1.5, "Sides Looked At", "How far behind the car's front the side lines go; with a windscreen named they end at its lower corners", min=0.05, max=5.0)
    labels: BoolProperty(name="Labels", default=True, description="The names at the lines")
    spacing: _length("spacing", 0.01, "Section Spacing", "From one place the gauges are put to the next. Smaller: finer, slower", min=0.001, max=0.1)
    # Bonnet Side Line
    side: BoolProperty(options={'HIDDEN'}, update=_changed)
    angle: _angle(45.0, "Angle", "UN R127, 2.32: 45\u00b0. How far the straight edge leans inwards from the vertical", 5.0, 85.0)
    addition: _angle(2.0, "Car Setup Addition", "Not in the regulation. The real car never stands exactly as in the data (ride height, load, roll): the line is shown for "
                     "an edge leaning this much more or less, too. 0: only the regulation's line. Side lines only: the front line stays where it is", 0.0, 30.0)
    height_tolerance: _length("height_tolerance", 0.0, "Ride Height Tolerance", "Not in the regulation. The real car can stand this much higher or lower than in the data. "
                              "What is measured from the ground is shown a second time so that the area gets larger: the line 1000 mm from the ground for a car standing "
                              "higher (it lies further forward), the wrap around distances 1700 and more for one standing lower (further to the rear). The bonnet "
                              "leading edge follows with the car higher; it only moves where an end of the straight edge touches. The side lines do not depend on the "
                              "height; the bumper lines and corners have no safe direction and stay at the nominal height. 0: only the regulation's lines", min=0.0, max=0.3)
    direction: EnumProperty(name="Addition", default="OUT", update=_changed, items=[
        ("OUT", "Outwards", "The straight edge stands steeper (47\u00b0 from the horizontal instead of 45\u00b0): on both sides the line moves outwards over the wing, away "
                            "from the middle of the car, and the area inside gets larger. When the real car stands rolled by up to this angle, one of its side "
                            "lines moves out and the other in: both stay inside this one. The front line can still lie further forward on the side that stands higher (measured "
                            "on a made-up car: up to 19 mm at 2\u00b0); Ride Height Tolerance makes room for that"),
        ("IN", "Inwards", "The straight edge lies flatter (43\u00b0 from the horizontal): on both sides the line moves up and towards the middle, the area inside gets smaller"),
        ("BOTH", "Both", "A line each way: the side lines of a car rolled by up to this angle lie in the band between them")])
    edge: _length("edge", 0.7, "Straight Edge", "UN R127, 2.32: 700 mm. It is held with its middle at the place where it touches; what is further away does not stop it", min=0.01)
    border: _switch("Border", "The side lines are joined with the line 1000 mm from the ground (wrap around distance) across the front and cut where they meet")
    wad_front: _length("wad_front", 1.0, "From the Ground", "UN R127, 2.43: 1000 mm, by a taut tape from the ground below the bumper's front over the front", min=0.1)
    inner: _switch("Border Inside", "The border of the head impact area: the side lines moved inwards, in front the more rearward one of the line above and the line this "
                   "far behind the bonnet leading edge (UN R127, 2.1 and 2.16)")
    inner_legal: _switch("Also Inside the 45\u00b0 Line", "The border inside for the regulation's own line without the addition, too", False)
    inside: _length("inside", 0.0825, "Inside Offset", "UN R127, 2.1 and 2.16: 82.5 mm, by a taut tape along the outer surface, square to the line", min=0.0)
    # Pedestrian Lines
    ped: BoolProperty(options={'HIDDEN'}, update=_changed)
    ble: _switch("Bonnet Leading Edge", "UN R127, 2.7: where a straight edge of 1000 mm leaning 50\u00b0 to the rear touches, its lower end 600 mm above the ground")
    ble_angle: _angle(50.0, "Angle", "UN R127, 2.7: 50\u00b0 to the rear from the vertical", 5.0, 85.0)
    ble_second: _angle(40.0, "Steep Bonnet", "UN R127, 2.7: 40\u00b0 where the edge lies on the bonnet in more than one place", 5.0, 85.0)
    ble_edge: _length("ble_edge", 1.0, "Straight Edge", "UN R127, 2.7: 1000 mm", min=0.01)
    ble_height: _length("ble_height", 0.6, "Lower End", "UN R127, 2.7: 600 mm above the ground", min=0.0)
    upper: _switch("Upper Bumper Line", "UN R127, 2.38: the uppermost place where a straight edge of 700 mm touches the bumper, standing on the ground and leaning 20\u00b0 to the rear")
    upper_angle: _angle(20.0, "Angle", "UN R127, 2.38: 20\u00b0 to the rear from the vertical", 0.0, 80.0)
    bumper_edge: _length("bumper_edge", 0.7, "Straight Edge", "UN R127, 2.26 and 2.38: 700 mm, for both bumper lines", min=0.01)
    lower: _switch("Lower Bumper Line", "UN R127, 2.26: the lowermost place where a straight edge of 700 mm touches the bumper, standing on the ground and leaning 25\u00b0 to the front")
    lower_angle: _angle(25.0, "Angle", "UN R127, 2.26: 25\u00b0 to the front from the vertical", 0.0, 80.0)
    corners: _switch("Corners of Bumper", "UN R127, 2.17: the outermost place a flat upright gauge at 60\u00b0 to the centre plane touches with its vertical centre line")
    corner_angle: _angle(60.0, "Angle", "UN R127, 2.17: 60\u00b0 to the centre plane", 5.0, 85.0)
    gauge: _length("gauge", 0.236, "Gauge", "UN R127, figure 5B: 236 x 236 mm", min=0.01)
    wad: _switch("Wrap Around Distances", "UN R127, 2.43: by a taut tape from the ground, vertically below the bumper's front face, over the front")
    use_wad1: _switch("1000", "Show this one")
    use_wad2: _switch("1700", "Show this one")
    use_wad3: _switch("2100", "Show this one")
    use_wad4: _switch("2500", "Show this one")
    wad1: _length("wad1", 1.0, "WAD", "1000 mm: the front of the child area", min=0.1)
    wad2: _length("wad2", 1.7, "WAD", "1700 mm: between the child and the adult area", min=0.1)
    wad3: _length("wad3", 2.1, "WAD", "2100 mm: the rear of the adult area in the transitional rules and in older series", min=0.1)
    wad4: _length("wad4", 2.5, "WAD", "2500 mm: the rear of the adult area", min=0.1)
    rear: _switch("Bonnet Rear Line", "UN R127, 2.8: where a sphere of 165 mm touches the front structure while it lies against the windscreen. Needs the windscreen named")
    sphere: _length("sphere", 0.165, "Sphere", "UN R127, 2.8: 165 mm in diameter", min=0.01)
    child: _switch("Child Head Area", "UN R127, 2.16: from 1000 mm (or 82.5 mm behind the leading edge) to 1700 mm (or 82.5 mm ahead of the bonnet rear line), 82.5 mm inside the side lines")
    adult: _switch("Adult Head Area", "UN R127, 2.1: from 1700 mm (or 82.5 mm behind the leading edge) to 2500 mm (or 82.5 mm ahead of the bonnet rear line), 82.5 mm inside the side "
                   "lines. Needs the windscreen named")
    area_sides: EnumProperty(name="Sides", default="ADDITION", update=_changed, items=[
        ("ADDITION", "With Addition", "The areas end at the border inside of the line with the Car Setup Addition (while Bonnet Side Line is on)"),
        ("LEGAL", "45\u00b0 Only", "The areas end at the border inside of the regulation's own line")])
    adult_end: _length("adult_end", 2.5, "Up To", "UN R127, 2.1: 2500 mm (2100 mm in the transitional rules)", min=0.1)


CLASSES = (SurfcoreHelper, SURFCORE_OT_car_setup, SURFCORE_OT_bonnet_side_line, SURFCORE_OT_pedestrian_lines, SURFCORE_OT_helper_remove,
           SURFCORE_OT_helper_reset, SURFCORE_OT_car_part, SURFCORE_OT_car_ground)


@bpy.app.handlers.persistent
def _on_load(*_):
    STATE["cache"].clear()
    STATE["changed"].clear()
    STATE.update(work=None, dirty=False, result=None, key=None, lines=None, batches=None, parts_now=None, took=0.0, memo={}, made={}, maybe=False, shown=None)
    STATE["tools"].clear()
    forget()


def register():
    from .units import real_lengths
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.utils.register_class(real_lengths(SURFCORE_OT_helper_curves))
    bpy.types.Scene.surfcore_helper = PointerProperty(type=SurfcoreHelper)
    STATE["lines"] = STATE["parts_now"] = None
    add = bpy.types.SpaceView3D.draw_handler_add
    STATE["handles"] = [add(_draw, (), 'WINDOW', 'POST_VIEW'), add(_draw_text, (), 'WINDOW', 'POST_PIXEL')]
    bpy.app.handlers.load_post.append(_on_load)


def unregister():
    if _on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load)
    if bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
    for hd in STATE["handles"]:
        bpy.types.SpaceView3D.draw_handler_remove(hd, 'WINDOW')
    STATE.update(handles=[], work=None, result=None, key=None, lines=None, batches=None, parts_now=None)
    STATE["cache"].clear()
    STATE["tools"].clear()
    if hasattr(bpy.types.Scene, "surfcore_helper"):
        del bpy.types.Scene.surfcore_helper
    bpy.utils.unregister_class(SURFCORE_OT_helper_curves)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
