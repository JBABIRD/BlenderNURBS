# SPDX-License-Identifier: GPL-3.0-or-later
"""Transform CV after Alias 2027's help ("Transform CV", "Move CVs") and its option box (alias_check/TRANSFORM_2027.md).

A tool of its own with the control window's settings (scene.surfcore_tcv): a click picks by Pick Type (CV, Edge = a hull
edge, Edge Loop = a hull line, Face = a hull face), a drag transforms the picked CVs:
- Move XYZ: the world axes, buttons as the Move tool; the switches X Y Z lock an axis (off = locked);
- Move NUV: left along the surface normal, middle along U, right along V, each CV along its own direction;
- Move Slide: each picked CV shows an arrow along every hull leg; an arrow is dragged, every picked CV goes along its own leg;
- Move Project: the press is on a hull line, a construction vector or a plane; the CVs go onto it and move along it;
- Move Parallel: the same direction, without going onto it;
- Move View: in the view plane (left free, middle horizontal, right vertical), also in perspective views;
- Rotate, Scale, Non P Scale: about the object's pivot; Pivot: Set Pivot; Prop Mod: XYZ, NUV, Slide, Rotate
  and Non P Scale with Proportional Mod's weights (its falloffs and counts are set here too).
Mouse Sensitivity n: the CVs go 1 / n of the mouse's way. Step Size: a click beside the CVs, or an arrow key, moves by
the step towards it; Lock Step Size: no drags.

Compared with Alias 2027.1: Slide (every CV the same length, straight on past the next one), Project and Parallel (each CV to its nearest
point, the same length along the line), NUV's normal (the surface's at the point nearest to the CV; the mouse's
way to the right), Rotate and Scale, Step Size's clicks and arrow keys. Open: NUV along U and V (here the same length for every CV; Alias'
differ from CV to CV). From the help only: Prop Mod's Rotate and Non P Scale (round the primary CV, the angle and the factor's difference
to 1 times each CV's weight). Not there: typed lengths and percentages for Slide, Use Selection Sets, the puck (space bar), Prop Mod's Falloff
Type Dist.
"""
import json

import bmesh
import bpy
import gpu
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty, StringProperty
from . import viewmath as view3d_utils
from gpu_extras.batch import batch_for_shader
from mathutils import Matrix, Vector

from .units import real_length_property

TOOL = "surfcore.transform_cv_tool"
BUTTONS = ('LEFTMOUSE', 'MIDDLEMOUSE', 'RIGHTMOUSE')
TRANSFORMS = [("MOVE", "Move", "Move the picked CVs (Mode)"), ("ROTATE", "Rotate", "About the object's pivot"),
              ("SCALE", "Scale", "About the object's pivot"),
              ("SCALE_NP", "Non P Scale", "By different amounts along X, Y and Z, about the object's pivot"),
              ("PIVOT", "Pivot", "Move the pivots of the objects, the CVs stay (Set Pivot)"),
              ("PROP_MOD", "Prop Mod", "Move one primary CV, its neighbours follow with Proportional Mod's falloff")]
MODES = [("XYZ", "XYZ", "Along the world axes (mouse buttons as the Move tool)"),
         ("NUV", "NUV", "Along the surface normal (left), U (middle) and V (right)"),
         ("SLIDE", "Slide", "Along the hull: drag one of the arrows at the picked CVs"),
         ("PROJECT", "Project", "Press on a hull line, a construction vector or plane and drag: the CVs go onto it and "
                                "move along it"),
         ("PARALLEL", "Parallel", "Press on a hull line, a construction vector or plane and drag: the CVs move parallel to it"),
         ("VIEW", "View", "In the view plane: left free, middle horizontal, right vertical")]
PROP_MODES = MODES[:3] + [("ROTATE", "Rotate", "Turn the neighbours round the primary CV, less with the falloff"),
                          ("SCALE_NP", "Non P Scale", "Scale the neighbours from the primary CV, less with the falloff")]
PICK_TYPES = [("CV", "CV", "Single control points"), ("EDGE", "Edge", "The two control points of a hull edge"),
              ("EDGE_LOOP", "Edge Loop", "A whole hull line"), ("FACE", "Face", "The four control points of a hull face")]
ARROW_PX = (16.0, 52.0)         # Slide: an arrow from .. to, on screen from the CV
ARROW_HIT_PX = 9.0
_proxy = {"lines": []}          # Proxy Display: the hull before the last change, world points two by two
_handles = []


PROP_DEFAULTS = {"fall_u": 1.0, "fall_v": 1.0, "prec_u": 0, "prec_v": 0, "succ_u": 0, "succ_v": 0}


def prop_mod(scene):
    """Proportional Mod's settings (shared with the tool of that name)."""
    from .surfedit import PROP_MOD_KEY
    return {**PROP_DEFAULTS, **json.loads(scene.get(PROP_MOD_KEY) or "{}")}


def _shared(key, kind, **kw):
    """One of these settings as an option of Transform CV."""
    def get(self):
        return prop_mod(self.id_data)[key]

    def put(self, value):
        from .surfedit import PROP_MOD_KEY
        d = {"use": False, **prop_mod(self.id_data), key: value}
        if self.link and key.startswith("fall_"):                      # the chain link: both falloffs alike
            d["fall_u"] = d["fall_v"] = value
        self.id_data[PROP_MOD_KEY] = json.dumps(d)
    return kind(get=get, set=put, **kw)


class SurfcoreTransformCV(bpy.types.PropertyGroup):
    transform: EnumProperty(name="Transform", items=TRANSFORMS, default="MOVE")
    mode: EnumProperty(name="Mode", items=MODES, default="XYZ")
    pmod_mode: EnumProperty(name="Mode", items=PROP_MODES, default="XYZ")
    link: BoolProperty(name="Same Falloff", default=True, description="U and V falloff are changed together")
    fall_u: _shared("fall_u", FloatProperty, name="Falloff U", min=0.0, soft_max=10.0,
                    description="1: linear; 0: every counted CV moves like the primary one; higher: less")
    fall_v: _shared("fall_v", FloatProperty, name="Falloff V", min=0.0, soft_max=10.0, description="As Falloff U")
    prec_u: _shared("prec_u", IntProperty, name="Preceding U", min=0, soft_max=50, description="CVs that follow before the primary one")
    succ_u: _shared("succ_u", IntProperty, name="Succeeding U", min=0, soft_max=50, description="CVs that follow after the primary one")
    prec_v: _shared("prec_v", IntProperty, name="Preceding V", min=0, soft_max=50, description="CVs that follow before the primary one")
    succ_v: _shared("succ_v", IntProperty, name="Succeeding V", min=0, soft_max=50, description="CVs that follow after the primary one")
    pick_type: EnumProperty(name="Pick Type", items=PICK_TYPES, default="CV")
    use_x: BoolProperty(name="X", default=True, description="Off: no movement along X (Mode XYZ)")
    use_y: BoolProperty(name="Y", default=True, description="Off: no movement along Y (Mode XYZ)")
    use_z: BoolProperty(name="Z", default=True, description="Off: no movement along Z (Mode XYZ)")
    sensitivity: FloatProperty(name="Mouse Sensitivity", default=1.0, min=1.0, soft_max=100.0,
                               description="The mouse's way against the CVs' way: 1 = the same, 10 = a tenth (Alias' "
                                           "presets 1, 5, 10, 50)")
    use_step: BoolProperty(name="Step Size", default=False,
                           description="A click beside the CVs, or an arrow key, moves them by the step (drags are free)")
    step: real_length_property("step_m", 0.0001, name="Step Size", precision=4, description="How far a click or an arrow key moves the CVs")
    lock_step: BoolProperty(name="Lock Step Size", default=False, description="No drags: only clicks and arrow keys move")
    pickbox: IntProperty(name="Pickbox Size", default=4, min=1, max=32, description="Pixels round the mouse in which a CV "
                                                                                   "is picked")
    proxy: BoolProperty(name="Proxy Display", default=False, description="Show the hull before the last change in green")


def settings(context):
    return context.scene.surfcore_tcv


def mode_of(st):
    """The Mode that counts: Move's, Prop Mod's own, or None for the other transforms."""
    return {"MOVE": st.mode, "PROP_MOD": st.pmod_mode}.get(st.transform)


def moves(st):
    return mode_of(st) not in (None, "ROTATE", "SCALE_NP")


# --------------------------------------------------------------------------- the geometry (no window needed)

def legs(shape, index):
    """{(direction 0 = u / 1 = v, sign): the neighbour's index} of a CV in a hull of nu x nv (a curve: n x 1)."""
    nu, nv = shape
    i, j = divmod(index, nv)
    out = {}
    for axis, sign in ((0, -1), (0, 1), (1, -1), (1, 1)):
        a, b = (i + sign, j) if axis == 0 else (i, j + sign)
        if 0 <= a < nu and 0 <= b < nv:
            out[(axis, sign)] = a * nv + b
    return out


def leg_dir(pts, shape, index, way):
    """Unit direction of the hull leg `way` at a CV; where the hull ends there, the other leg goes on straight.
    None: no leg with a length along this direction."""
    ls = legs(shape, index)
    for w, s in ((way, 1.0), ((way[0], -way[1]), -1.0)):
        if w in ls:
            d = s * (np.asarray(pts[ls[w]], dtype=float) - np.asarray(pts[index], dtype=float))
            L = float(np.linalg.norm(d))
            if L > 1e-12:
                return d / L
    return None


def onto_line(P, a, d):
    """What takes each point of P to its nearest point on the line a + t d (d a unit vector)."""
    r = np.asarray(a, dtype=float) - np.asarray(P, dtype=float)
    return r - (r @ d)[:, None] * d


def onto_plane(P, o, n):
    """What takes each point of P to its nearest point on the plane through o with the unit normal n."""
    return ((np.asarray(o, dtype=float) - np.asarray(P, dtype=float)) @ n)[:, None] * n


# --------------------------------------------------------------------------- what is in the view

def _np(m):
    return np.array(m, dtype=np.float64)


def _shape(ob, n):
    """(nu, nv) of a cage with n vertices (a curve: (n, 1)), or None."""
    from . import is_surface, surf_def
    from .curves import is_sc_curve
    if is_surface(ob):
        d = surf_def(ob)
        return (d["nu"], d["nv"]) if d["nu"] * d["nv"] == n else None
    return (n, 1) if is_sc_curve(ob) else None


def _screen(region, rv3d, p):
    q = view3d_utils.location_3d_to_region_2d(region, rv3d, Vector(p))
    return None if q is None else np.array(q)


class Cage:
    """One cage in Edit Mode: its world CVs before the change, the picked ones (indices) with their weights."""

    def __init__(self, context, ob, st):
        self.ob, self.bm = ob, bmesh.from_edit_mesh(ob.data)
        self.bm.verts.ensure_lookup_table()
        self.M = _np(ob.matrix_world)
        loc = np.array([tuple(v.co) for v in self.bm.verts], dtype=np.float64).reshape(-1, 3)
        self.all = loc @ self.M[:3, :3].T + self.M[:3, 3]
        self.shape = _shape(ob, len(loc))
        self.idx = [v.index for v in self.bm.verts if v.select]
        self.weights = np.ones(len(self.idx))
        self.primary = self.idx[0] if self.idx else None
        if st.transform == "PROP_MOD" and len(self.idx) == 1 and self.shape:
            from .surfedit import prop_mod_targets
            tw = prop_mod_targets(ob, self.primary, prop_mod(context.scene))
            self.idx, self.weights = list(tw), np.array(list(tw.values()))

    @property
    def P(self):
        return self.all[self.idx]

    def put(self, W):
        Mi = np.linalg.inv(self.M)
        for i, c in zip(self.idx, W @ Mi[:3, :3].T + Mi[:3, 3]):
            self.bm.verts[i].co = c
        bmesh.update_edit_mesh(self.ob.data, loop_triangles=True, destructive=False)

    def hull(self):
        """The hull's edges, pairs of indices."""
        if not self.shape:
            return []
        return [(i, j) for i in range(len(self.all)) for (_a, sign), j in legs(self.shape, i).items() if sign > 0]


def cages(context, st):
    return [Cage(context, ob, st) for ob in context.objects_in_mode] if context.mode == 'EDIT_MESH' else []


def arrows(region, rv3d, st, cs):
    """[(cage, CV, way, start px, end px)] of Mode Slide: an arrow on each hull leg of the picked CVs (Prop Mod: of the
    primary CV)."""
    out = []
    for c in cs:
        if not c.shape or not c.idx:
            continue
        for i in [c.primary] if st.transform == "PROP_MOD" else c.idx:
            a = _screen(region, rv3d, c.all[i])
            for way, j in legs(c.shape, i).items():
                e = _screen(region, rv3d, c.all[j])
                if a is None or e is None or np.linalg.norm(e - a) < 1.0:
                    continue
                s = (e - a) / np.linalg.norm(e - a)
                out.append((c, i, way, a + s * ARROW_PX[0], a + s * ARROW_PX[1]))
    return out


def _seg_px(m, a, b):
    d = b - a
    t = min(1.0, max(0.0, float((m - a) @ d) / max(float(d @ d), 1e-12)))
    return float(np.linalg.norm(a + t * d - m))


def arrow_at(region, rv3d, st, mouse, cs):
    m, best, bd = np.array(mouse, dtype=float), None, ARROW_HIT_PX
    for a in arrows(region, rv3d, st, cs):
        d = _seg_px(m, a[3], a[4])
        if d < bd:
            best, bd = a, d
    return best


def guide_at(context, region, rv3d, mouse, cs, radius):
    """What Mode Project / Parallel follows under the mouse: ("line", point, unit direction) of a construction vector or a
    hull line, ("plane", point, unit normal) of a construction plane, or None. Lines go before planes."""
    from . import planeman, vecman
    from .picking import _inside
    m = np.array(mouse, dtype=float)
    best, bd = None, radius
    segs, planes = [], []
    for ob in context.visible_objects:
        kind = ob.get("sc_construction")
        if kind == "VECTOR":
            segs.append(tuple(_np(p) for p in vecman.ends(ob)))
        elif kind == "PLANE":
            planes.append(ob)
    for c in cs:
        segs += [(c.all[i], c.all[j]) for i, j in c.hull()]
    for a, b in segs:
        pa, pb, L = _screen(region, rv3d, a), _screen(region, rv3d, b), float(np.linalg.norm(b - a))
        if pa is None or pb is None or L < 1e-12:
            continue
        d = _seg_px(m, pa, pb)
        if d < bd:
            best, bd = ("line", a, (b - a) / L), d
    if best:
        return best
    for ob in planes:
        poly = [_screen(region, rv3d, p) for p in planeman.corners(ob)]
        if all(q is not None for q in poly) and _inside(tuple(m), [tuple(q) for q in poly]):
            return ("plane", _np(ob.matrix_world.translation), _np(ob.matrix_world.to_3x3().normalized().col[2]))
    return None


def picked_at(context, region, rv3d, mouse, st, cs):
    """(object, CV indices) under the mouse for the Pick Type (Prop Mod: single CVs), or None."""
    from .picking import PICK_RADIUS_PX, hull_face_at, hull_line_at
    kind = "CV" if st.transform == "PROP_MOD" else st.pick_type
    if kind == "EDGE_LOOP":
        return hull_line_at(context, mouse)
    if kind == "FACE":
        return hull_face_at(context, mouse)
    m, best = np.array(mouse, dtype=float), None
    bd = st.pickbox + 4.0 if kind == "CV" else PICK_RADIUS_PX            # + the half size of the CV's own mark
    for c in cs:
        px = [_screen(region, rv3d, p) for p in c.all]
        for ids in [(i, i) for i in range(len(px))] if kind == "CV" else c.hull():
            if px[ids[0]] is not None and px[ids[1]] is not None:
                d = _seg_px(m, px[ids[0]], px[ids[1]])
                if d < bd:
                    best, bd = (c.ob, sorted(set(ids))), d
    return best


def pick(cs, hit, how):
    """Change the picked CVs: how = REPLACE, TOGGLE or REMOVE; hit = (object, indices) or None."""
    ob, idx = hit if hit else (None, [])
    for c in cs:
        mine = idx if c.ob == ob else []
        if how == "REPLACE":
            for v in c.bm.verts:
                v.select_set(False)
        state = how == "REPLACE" or (how == "TOGGLE" and not all(c.bm.verts[i].select for i in mine))
        for i in mine:
            c.bm.verts[i].select_set(state)
        c.bm.select_flush_mode()
        bmesh.update_edit_mesh(c.ob.data, loop_triangles=False, destructive=False)


# --------------------------------------------------------------------------- one change

class Motion:
    """The change of the picked CVs for a mouse motion; made at the press (`mouse`). ValueError: what is missing."""

    def __init__(self, context, region, rv3d, st, button, mouse):
        self.context, self.region, self.rv3d, self.st, self.button = context, region, rv3d, st, button
        self.start = np.array(mouse, dtype=float)
        self.cages = [c for c in cages(context, st) if c.idx and abs(np.linalg.det(c.M[:3, :3])) > 0.0]     # (not scaled to 0)
        if not self.cages:
            raise ValueError("Pick control points first")
        self.mode = mode_of(st)
        self.flat = not rv3d.is_perspective or self.mode == "VIEW"
        R = _np(rv3d.view_matrix.to_3x3().transposed())
        self.view = (R[:, 0], R[:, 1])
        self.k = BUTTONS.index(button)
        P = np.vstack([c.all[[c.primary]] if st.transform == "PROP_MOD" else c.P for c in self.cages])
        px = [_screen(region, rv3d, p) for p in P]
        self.ref = P[int(np.argmin([np.inf if q is None else np.linalg.norm(q - self.start) for q in px]))]
        self.mean = P.mean(axis=0)                      # ref: the CV nearest to the press gives the scale on screen
        self.lock, self.info = {}, ""
        self.dirs = self.axis = self.base = self.plane = self.size = None
        if self.mode == "NUV":
            self._nuv()
        elif self.mode == "SLIDE":
            self._slide()
        elif self.mode in ("PROJECT", "PARALLEL"):
            self._guide(self.mode == "PROJECT")

    # ------------------------------------------------------- directions by mode
    def _own(self, c, fn):
        """fn(CV index) for each CV that moves; Prop Mod: every one goes along the primary CV's direction."""
        return np.array([fn(c.primary if self.st.transform == "PROP_MOD" else i) for i in c.idx], dtype=float)

    def _nuv(self):
        from . import is_surface
        from .surfedit import cv_frames
        self.cages = [c for c in self.cages if is_surface(c.ob) and c.shape]
        if not self.cages:
            raise ValueError("Mode NUV moves the CVs of surfaces")
        self.dirs = []
        for c in self.cages:
            R = c.M[:3, :3]
            D = self._own(c, lambda i, c=c: cv_frames(c.ob, [i], nearest=True)[self.k][0])
            D = D @ (np.linalg.inv(R) if self.k == 0 else R.T)          # a normal turns with the inverse transpose
            self.dirs.append(D / np.maximum(np.linalg.norm(D, axis=1), 1e-300)[:, None])
        near = [(float(np.linalg.norm(p - self.ref)), n, i) for n, c in enumerate(self.cages) for i, p in enumerate(c.P)]
        _d, n, i = min(near)
        self.ref, self.axis = self.cages[n].P[i], self.dirs[n][i]

    def _slide(self):
        hit = arrow_at(self.region, self.rv3d, self.st, self.start, self.cages)
        if hit is None:
            raise ValueError("Mode Slide: drag one of the arrows at the picked CVs")
        way = hit[2]

        def leg(c, i):
            d = leg_dir(c.all, c.shape, i, way) if c.shape else None
            return np.zeros(3) if d is None else d
        self.dirs = [self._own(c, lambda i, c=c: leg(c, i)) for c in self.cages]
        self.ref, self.axis = hit[0].all[hit[1]], leg(hit[0], hit[1])

    def _guide(self, onto):
        from .picking import PICK_RADIUS_PX
        g = guide_at(self.context, self.region, self.rv3d, self.start, cages(self.context, self.st), PICK_RADIUS_PX)
        if g is None:
            raise ValueError("Press on a hull line, a construction vector or a construction plane and drag")
        kind, a, d = g
        if onto:
            fn = onto_line if kind == "line" else onto_plane
            self.base = [fn(c.P, a, d) for c in self.cages]
            self.ref = self.ref + fn(self.ref[None], a, d)[0]
        if kind == "line":
            self.dirs, self.axis = self._all(d), d
        else:
            self.plane = d

    def _all(self, t):
        return [np.tile(t, (len(c.idx), 1)) for c in self.cages]

    # ------------------------------------------------------- lengths on screen
    def _pix(self):
        at = view3d_utils.region_2d_to_location_3d
        a, b = (at(self.region, self.rv3d, (x, 0), Vector(self.ref)) for x in (0.0, 100.0))
        return max((b - a).length / 100.0, 1e-12)

    def _on_screen(self, axis):
        """Pixels on screen per unit along `axis` at the reference CV, or None when it points at the viewer."""
        e = self._pix() * 50.0
        a, b = (_screen(self.region, self.rv3d, self.ref + s * e * axis) for s in (-1.0, 1.0))
        if a is None or b is None or np.linalg.norm(b - a) < 5.0:         # under 3 degrees to the view direction
            return None
        return (b - a) / (2.0 * e)

    def amount(self, axis, d):
        """The length along `axis` that follows a mouse motion of d pixels."""
        if self.mode == "NUV" and self.k == 0:
            return float(d[0]) * self._pix()             # the normal: the way to the right, wherever it points (Alias)
        s = self._on_screen(axis)
        return float(d[1]) * self._pix() if s is None else float(d @ s) / float(s @ s)

    def _ray(self, px):
        """Where the mouse ray meets the guide's plane direction through the reference CV, or None."""
        o = _np(view3d_utils.region_2d_to_origin_3d(self.region, self.rv3d, px))
        v = _np(view3d_utils.region_2d_to_vector_3d(self.region, self.rv3d, px))
        f = float(v @ self.plane)
        return None if abs(f) < 1e-3 else o + v * float((self.ref - o) @ self.plane) / f

    # ------------------------------------------------------- the change
    def _locked(self, t):
        st = self.st
        return t * np.array([st.use_x, st.use_y, st.use_z], dtype=float) if self.mode == "XYZ" else t

    def free(self, d):
        """Modes XYZ and View: the common movement for a mouse motion of d pixels."""
        if self.flat:
            x, y = self.view
            return self._locked(((d[0] if self.k != 2 else 0.0) * x + (d[1] if self.k != 1 else 0.0) * y) * self._pix())
        e = np.eye(3)[self.k]
        return self._locked(self.amount(e, d) * e)

    def put(self, shifts):
        for n, (c, t) in enumerate(zip(self.cages, shifts)):
            c.put(c.P + (t if self.base is None else t + self.base[n]) * c.weights[:, None])

    def step(self, length, click=None, key=None):
        """Move by one step: towards a click (pixels from the reference CV) or an arrow key ((+-1, 0) or (0, +-1))."""
        if self.plane is not None:
            raise ValueError("A step needs a line: press on a hull line or a construction vector")
        if key is not None:                              # the view's axis, in XYZ the world axis nearest to it; perspective: X, Y (Alias)
            e = self.view[0] if key[0] else self.view[1]
            if self.mode == "XYZ" and not self.flat:
                e = np.eye(3)[0 if key[0] else 1]
            elif self.mode == "XYZ":
                i = int(np.argmax(np.abs(e)))
                e = np.eye(3)[i] * (1.0 if e[i] >= 0 else -1.0)
            self.put(self._all(self._locked(e * length * (key[0] + key[1]))))
            return
        click = np.asarray(click, dtype=float)
        if self.dirs is not None:
            self.put([D * np.copysign(length, self.amount(self.axis, click)) for D in self.dirs])
            return
        t = self.free(click)
        L = float(np.linalg.norm(t))
        if L > 1e-300:
            self.put(self._all(t / L * length))

    def drag(self, mouse, alt=False, ctrl=False):
        st = self.st
        mouse = np.array(mouse, dtype=float)
        d = (mouse - self.start) / max(st.sensitivity, 1e-9)
        self.info = ""
        if not moves(st):
            self._turn(d)
            return
        if self.dirs is not None:
            a = self.amount(self.axis, d)
            self.info = f"{'Normal U V'.split()[self.k] if self.mode == 'NUV' else self.mode.title()}  {a:.4f}"
            self.put([D * a for D in self.dirs])
            return
        if self.plane is not None:
            a, b = self._ray(self.start), self._ray(self.start + d)
            if a is not None and b is not None:
                self.put(self._all(b - a))
            return
        t, what = self.free(d), ""
        if alt or ctrl:                                  # Alias' snapping, as the Move tool
            from .curves import snap
            from .picking import snapped_move
            names = {c.ob.name for c in self.cages}
            if alt and ctrl and "name" not in self.lock:
                snap(self.context, self.region, self.rv3d, tuple(self.start), True, True, exclude=names, lock=self.lock)
            q, what = snap(self.context, self.region, self.rv3d, tuple(mouse), alt, ctrl, exclude=names,
                           spacing=self.context.scene.surfcore_curve.grid_spacing, lock=self.lock)
            if what:
                t = self._locked(snapped_move(_np(q) - self.mean, self.flat, self.button, *self.view))
        self.info = (f"[{what} snap] " if what else "") + "Move  dx %.4f  dy %.4f  dz %.4f" % tuple(t)
        self.put(self._all(t))

    def _turn(self, d):
        """Rotate, Scale, Non P Scale of the picked CVs about their object's pivot (Prop Mod: about the primary CV, with the
        weights); buttons and amounts as the tools."""
        prop = self.st.transform == "PROP_MOD"
        kind, k = self.mode if prop else self.st.transform, self.k
        uniform = kind == "SCALE" and (not self.flat or k == 0)
        if kind != "ROTATE":
            from .picking import drag_way, scale_added
            if self.size is None:                       # Alias' amount goes with the object's size (picking.SCALE_RATE)
                from .picking import box_diagonal
                self.size = max(box_diagonal(c.ob) * float(np.median(np.linalg.norm(c.M[:3, :3], axis=0))) for c in self.cages)
            fx, fy = (max(1e-6, 1.0 + scale_added(x, self._pix(), self.size, not self.rv3d.is_perspective))
                      for x in ((drag_way(d),) * 2 if uniform else d))
        if kind == "ROTATE":
            def turn(w):
                return _np(Matrix.Rotation(np.radians(d[0] * 0.1) * w, 3, "XYZ"[k]))
            A = turn(1.0)
            self.info = "Rotate %s  %.3f deg" % ("XYZ"[k], d[0] * 0.1)
        else:
            if uniform:
                A = np.eye(3) * fx
            elif self.flat:
                x, y = self.view
                A = np.eye(3) + (k != 2) * (fx - 1.0) * np.outer(x, x) + (k != 1) * (fy - 1.0) * np.outer(y, y)
            else:
                A = np.eye(3)
                A[k, k] = fx
            self.info = "Scale  %.4f %.4f %.4f" % tuple(np.diag(A))
        for c in self.cages:
            if prop:
                o = c.all[c.primary]
                c.put(np.array([o + (turn(w) if kind == "ROTATE" else np.eye(3) + (A - np.eye(3)) * w) @ (p - o)
                                for p, w in zip(c.P, c.weights)]))
            else:
                c.put((c.P - c.M[:3, 3]) @ A.T + c.M[:3, 3])

    def restore(self):
        for c in self.cages:
            c.put(c.P)

    def keep_proxy(self):
        _proxy["lines"] = [tuple(c.all[i]) for c in self.cages for e in c.hull() for i in e] if self.st.proxy else []


# --------------------------------------------------------------------------- the operators

def _owners(context):
    from . import is_surface
    from .curves import is_sc_curve
    from .picking import owner
    obs = [owner(x) for x in context.selected_objects]
    return [o for o in obs if o is not None and (is_surface(o) or is_sc_curve(o))]


class SURFCORE_OT_transform_cv(bpy.types.Operator):
    """Transform CV (Alias): pick control points and drag them; Transform, Mode and Pick Type say how. Started with curves
    or surfaces picked, it shows their controls"""
    bl_idname = "surfcore.transform_cv"
    bl_label = "Transform CV"
    bl_options = {'REGISTER', 'UNDO'}

    transform: EnumProperty(name="Transform", items=TRANSFORMS, default="MOVE", options={'HIDDEN', 'SKIP_SAVE'})
    mode: EnumProperty(name="Mode", items=MODES, default="XYZ", options={'HIDDEN', 'SKIP_SAVE'})

    def _tool(self, name):
        try:
            bpy.ops.wm.tool_set_by_id(name=name)
        except (RuntimeError, TypeError) as e:                       # no 3D view
            self.report({'WARNING'}, str(e).strip().splitlines()[-1])

    def execute(self, context):
        st = settings(context)
        for key in ("transform", "mode"):
            if self.properties.is_property_set(key):
                name = "pmod_mode" if key == "mode" and st.transform == "PROP_MOD" else key
                if getattr(self, key) in st.bl_rna.properties[name].enum_items:
                    setattr(st, name, getattr(self, key))
        if st.transform == "PIVOT":
            return self._pivot(context)
        if context.mode != 'EDIT_MESH':
            from . import controls_on
            if context.mode == 'OBJECT' and any(not controls_on(o) for o in _owners(context)):
                bpy.ops.surfcore.controls(show=True, scope="ACTIVE")
            bpy.ops.surfcore.pick_mode(mode="CV")
            if context.mode != 'EDIT_MESH':
                self.report({'INFO'}, "Transform CV: pick curves or surfaces first")
                return {'CANCELLED'}
        self._tool(TOOL)
        return {'FINISHED'}

    def _pivot(self, context):
        """Pivot: Set Pivot's Move on the objects of the picked CVs (in Object Mode: CVs have no pivot of their own)."""
        if context.mode != 'OBJECT':
            names = {c.ob.name for c in cages(context, settings(context)) if c.idx} or {o.name for o in context.objects_in_mode}
            bpy.ops.object.mode_set(mode='OBJECT')
            for o in context.view_layer.objects:
                o.select_set(o.name in names)
            from . import remember_selection
            remember_selection(context.view_layer)
        context.scene.surfcore_pick_mode = "OBJECT"
        context.scene.tool_settings.use_transform_data_origin = True
        settings(context).transform = "MOVE"             # the next start transforms CVs again
        self._tool("surfcore.move_tool")
        self.report({'INFO'}, "Pivot: Move takes the pivots of the picked objects (Set Pivot is on)")
        return {'FINISHED'}

    def draw(self, context):
        draw_settings(self.layout, context)


class SURFCORE_OT_transform_cv_drag(bpy.types.Operator):
    """Click: pick by Pick Type (Shift or Ctrl adds), with Step Size a click beside the CVs moves by the step; drag: transform
    the picked CVs"""
    bl_idname = "surfcore.transform_cv_drag"
    bl_label = "Transform CV"
    bl_options = {'REGISTER', 'UNDO', 'BLOCKING'}

    button: EnumProperty(items=[(b, b, "") for b in BUTTONS], default='LEFTMOUSE', options={'HIDDEN'})

    def invoke(self, context, event):
        if context.area is None or context.area.type != 'VIEW_3D' or context.region_data is None or context.mode != 'EDIT_MESH':
            return {'PASS_THROUGH'}
        if settings(context).transform == "PIVOT":       # chosen in the tool's settings
            return bpy.ops.surfcore.transform_cv()
        self.start = (event.mouse_region_x, event.mouse_region_y)
        self.add = event.shift or event.ctrl
        self.motion = None
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _begin(self, context):
        try:
            self.motion = Motion(context, context.region, context.region_data, settings(context), self.button, self.start)
        except ValueError as e:
            self.report({'INFO'}, f"Transform CV: {e}")
            return False
        self.motion.keep_proxy()
        return True

    def click(self, context):
        st, region, rv3d = settings(context), context.region, context.region_data
        cs = cages(context, st)
        hit = picked_at(context, region, rv3d, self.start, st, cs)
        if st.use_step and moves(st) and not self.add and any(c.idx for c in cs) and self._steps(context, st, cs, hit):
            if not self._begin(context):
                return {'CANCELLED'}
            at = _screen(region, rv3d, self.motion.ref)
            try:
                self.motion.step(st.step, click=np.array(self.start, dtype=float) - (0.0 if at is None else at))
            except ValueError as e:
                self.report({'INFO'}, f"Transform CV: {e}")
                return {'CANCELLED'}
            return {'FINISHED'}
        how = {"LEFTMOUSE": "TOGGLE" if self.add else "REPLACE", "MIDDLEMOUSE": "TOGGLE", "RIGHTMOUSE": "REMOVE"}[self.button]
        if hit is None and how != "REPLACE":
            return {'CANCELLED'}
        pick(cs, hit, how)
        return {'FINISHED'}

    def _steps(self, context, st, cs, hit):
        """Is the click a step (and not a pick)? On an arrow in Slide; on a guide away from the CVs in Project / Parallel;
        beside everything that can be picked in the other modes."""
        region, rv3d = context.region, context.region_data
        mode = mode_of(st)
        if mode == "SLIDE":
            return arrow_at(region, rv3d, st, self.start, cs) is not None
        if mode in ("PROJECT", "PARALLEL"):
            from .picking import PICK_RADIUS_PX
            return (hit is None or st.pick_type != "CV") and guide_at(context, region, rv3d, self.start, cs,
                                                                     PICK_RADIUS_PX) is not None
        return hit is None

    def modal(self, context, event):
        st = settings(context)
        if event.type == 'MOUSEMOVE':
            pos = (event.mouse_region_x, event.mouse_region_y)
            if self.motion is None:
                if abs(pos[0] - self.start[0]) + abs(pos[1] - self.start[1]) < context.preferences.inputs.drag_threshold_mouse:
                    return {'RUNNING_MODAL'}
                if st.use_step and st.lock_step and moves(st):
                    self.report({'INFO'}, "Transform CV: Lock Step Size is on; click or use the arrow keys")
                    return {'CANCELLED'}
                if not self._begin(context):
                    return {'CANCELLED'}
            self.motion.drag(pos, event.alt, event.ctrl)
            context.area.header_text_set("Transform CV: " + self.motion.info)
            return {'RUNNING_MODAL'}
        if event.type == self.button and event.value == 'RELEASE':
            context.area.header_text_set(None)
            return self.click(context) if self.motion is None else {'FINISHED'}
        if event.type == 'ESC' and event.value == 'PRESS':
            context.area.header_text_set(None)
            if self.motion is not None:
                self.motion.restore()
            return {'CANCELLED'}
        return {'RUNNING_MODAL'}


KEYS = {"LEFT_ARROW": (-1, 0), "RIGHT_ARROW": (1, 0), "UP_ARROW": (0, 1), "DOWN_ARROW": (0, -1)}


class SURFCORE_OT_transform_cv_step(bpy.types.Operator):
    """Step Size: move the picked CVs by the step towards the arrow key (Modes XYZ and View)"""
    bl_idname = "surfcore.transform_cv_step"
    bl_label = "Transform CV Step"
    bl_options = {'REGISTER', 'UNDO'}

    key: StringProperty(default="RIGHT_ARROW", options={'HIDDEN'})

    def invoke(self, context, event):
        st = settings(context)
        return self.execute(context) if st.use_step and moves(st) else {'PASS_THROUGH'}

    def execute(self, context):
        st = settings(context)
        if context.region_data is None or mode_of(st) not in ("XYZ", "VIEW"):
            self.report({'INFO'}, "Transform CV: the arrow keys move in the modes XYZ and View")
            return {'CANCELLED'}
        try:
            m = Motion(context, context.region, context.region_data, st, 'LEFTMOUSE', (0, 0))
        except ValueError as e:
            self.report({'INFO'}, f"Transform CV: {e}")
            return {'CANCELLED'}
        m.keep_proxy()
        m.step(st.step, key=KEYS[self.key])
        return {'FINISHED'}


class SURFCORE_OT_transform_cv_type(bpy.types.Operator):
    """Type the amounts for the chosen Transform (as the Move, Rotate and Scale tools' Tab)"""
    bl_idname = "surfcore.transform_cv_type"
    bl_label = "Enter Amounts"

    def invoke(self, context, event):
        t = settings(context).transform
        return bpy.ops.surfcore.type_transform('INVOKE_DEFAULT', kind=t if t in ("ROTATE", "SCALE", "SCALE_NP") else "MOVE")


# --------------------------------------------------------------------------- the tool

def draw_settings(layout, context, header=False):
    """The control window's options; those that the help gives to other Transforms or Modes only are left out."""
    st = settings(context)
    prop, mode = st.transform == "PROP_MOD", mode_of(st)
    col = layout.row() if header else layout.column()
    col.prop(st, "transform")
    if mode is not None:
        col.prop(st, "pmod_mode" if prop else "mode")
    if prop:
        row = col.row(align=True)
        row.prop(st, "fall_u")
        row.prop(st, "link", text="", icon='LINKED' if st.link else 'UNLINKED')
        row.prop(st, "fall_v")
        for a, b in (("prec_u", "succ_u"), ("prec_v", "succ_v")):
            row = col.row(align=True)
            row.prop(st, a)
            row.prop(st, b)
    elif st.transform != "PIVOT":
        col.prop(st, "pick_type")
    if st.transform == "PIVOT":                  # the Move tool takes over (Set Pivot)
        col.operator("surfcore.transform_cv", text="Move the Pivots")
        return
    if mode == "XYZ":
        row = col.row(align=True)
        for key in ("use_x", "use_y", "use_z"):
            row.prop(st, key, toggle=True)
    col.prop(st, "sensitivity")
    if moves(st):
        col.prop(st, "use_step")
        if st.use_step:
            col.prop(st, "step")
            col.prop(st, "lock_step")
    if prop or st.pick_type == "CV":
        col.prop(st, "pickbox")
    col.prop(st, "proxy")


class SURFCORE_TL_transform_cv(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'EDIT_MESH'
    bl_idname = TOOL
    bl_label = "Transform CV"
    bl_description = ("Click control points to pick them (Shift adds), drag to transform them as the settings say: Transform, "
                      "Mode (XYZ, NUV, Slide, Project, Parallel, View), Pick Type, Mouse Sensitivity, Step Size")
    bl_icon = "ops.transform.vertex_slide"
    bl_widget = None
    bl_keymap = tuple(
        [("surfcore.transform_cv_drag", {"type": b, "value": 'PRESS', **m}, {"properties": [("button", b)]})
         for b in BUTTONS for m in ({}, {"shift": True}, {"alt": True}, {"ctrl": True}, {"ctrl": True, "alt": True})
         if b == 'LEFTMOUSE' or m != {"shift": True}]
        + [("surfcore.transform_cv_step", {"type": key, "value": 'PRESS'}, {"properties": [("key", key)]}) for key in KEYS]
        + [("surfcore.transform_cv_type", {"type": 'TAB', "value": 'PRESS'}, None)])

    @staticmethod
    def draw_settings(context, layout, tool):
        draw_settings(layout, context, context.region is not None and context.region.type in {'HEADER', 'TOOL_HEADER'})


def _active(context):
    tool = context.workspace.tools.from_space_view3d_mode(context.mode, create=False)
    return tool is not None and tool.idname == TOOL


def _draw_lines(pts, colour, width):
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')
    gpu.state.line_width_set(width)
    shader.uniform_float("color", colour)
    batch_for_shader(shader, 'LINES', {"pos": pts}).draw(shader)
    gpu.state.line_width_set(1.0)
    gpu.state.blend_set('NONE')


def _draw_arrows():
    ctx = bpy.context
    try:
        if ctx.mode != 'EDIT_MESH' or ctx.region_data is None or not _active(ctx):
            return
        st = settings(ctx)
        if mode_of(st) != "SLIDE":
            return
        pts = []
        for _c, _i, _way, a, b in arrows(ctx.region, ctx.region_data, st, cages(ctx, st)):
            s = (b - a) / np.linalg.norm(b - a)
            n = np.array([-s[1], s[0]])
            pts += [a, b, b, b - 9 * s + 5 * n, b, b - 9 * s - 5 * n]
    except (ReferenceError, KeyError, ValueError, AttributeError):
        return
    if pts:
        _draw_lines([tuple(p) for p in pts], (0.3, 0.6, 1.0, 1.0), 2.0)


def _draw_proxy():
    ctx = bpy.context
    try:
        if not _proxy["lines"] or ctx.mode != 'EDIT_MESH' or not settings(ctx).proxy or not _active(ctx):
            return
    except (ReferenceError, AttributeError):
        return
    _draw_lines(_proxy["lines"], (0.2, 0.85, 0.3, 1.0), 1.0)


CLASSES = (SurfcoreTransformCV, SURFCORE_OT_transform_cv, SURFCORE_OT_transform_cv_drag, SURFCORE_OT_transform_cv_step,
           SURFCORE_OT_transform_cv_type)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.surfcore_tcv = PointerProperty(type=SurfcoreTransformCV)
    bpy.utils.register_tool(SURFCORE_TL_transform_cv, separator=False, group=False)
    _handles.append(bpy.types.SpaceView3D.draw_handler_add(_draw_arrows, (), 'WINDOW', 'POST_PIXEL'))
    _handles.append(bpy.types.SpaceView3D.draw_handler_add(_draw_proxy, (), 'WINDOW', 'POST_VIEW'))


def unregister():
    for h in _handles:
        bpy.types.SpaceView3D.draw_handler_remove(h, 'WINDOW')
    _handles.clear()
    _proxy["lines"] = []
    try:
        bpy.utils.unregister_tool(SURFCORE_TL_transform_cv)
    except (RuntimeError, ValueError):
        pass
    if hasattr(bpy.types.Scene, "surfcore_tcv"):
        del bpy.types.Scene.surfcore_tcv
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
