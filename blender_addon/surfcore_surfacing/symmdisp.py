# SPDX-License-Identifier: GPL-3.0-or-later
"""Symmetry display of single objects: Mirror Display and Wheel Instances (live pictures of the picked surfaces and
curves, no new NURBS objects), and Make Real Surfaces.

Layer Symmetry (layersymm.py, Alias' Layers > Symmetry) shows the half of a whole layer. These tools extend it to the
picked objects and to copies round an axis (wheels, spokes, bolts). Alias has neither for single objects: its Symmetric
Modeling makes one object symmetric in itself (symmodel.py), its layer symmetry works on the layer. They share layer
symmetry's parts: the pictures live in the scene's "Surfcore Symmetry" collection, carry its key `sc_symm_of` (so no
pick, group, layer or export takes them) and go with Suspend Symmetry Display.

A picture is an unpickable object of its own with a Geometry Nodes modifier that reads the display child of its
original and draws it as instances (no mesh is copied per instance; the exact normals stay the mesh's, turned and
reflected by the instance transform). It is not a modifier on the display child itself: Blender would then pick the
original, box pick included, wherever its picture is drawn, and the tools that read the evaluated display (trim
regions, shell booleans) would meet the pictures as geometry. The node group reads the construction plane / vector /
point with Object Info nodes, so the picture follows them, the original's CVs, its trims and its material (diagnostic
shades too) without any Python.

    sc_symm_of    on the picture: its original's name
    sc_picture    on the picture (JSON): {"wheel": {"n", "angle", "axis", "through", "frame"}, "mirror": {"plane",
                  "through", "frame", "by"}}; "through": the construction object's kind (VECTOR, POINT, PLANE) or None,
                  "frame": its last 4 x 4 matrix (a deleted construction object leaves the picture where it was)
"""
import json
import math

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty
from mathutils import Matrix

from .cadio import PICTURED_KEY
from .layersymm import OF_KEY, PLANES, holder_of, make_holder

PIC_KEY = "sc_picture"
GROUP = "Surfcore Symmetry Display"
VERSION = 1
MAX_COPIES = 1000
AXES = [("X", "X", ""), ("Y", "Y", "Across the car: the wheel axis"), ("Z", "Z", "")]
SHOW = [("TOGGLE", "Toggle", "On; off when every picked object has it already"),
        ("ON", "On", "Show it (what is there already takes the options)"), ("OFF", "Off", "Remove it")]
# quaternions taking Z onto the axis, exact in float32 (a cyclic exchange of the axes)
QUAT = {"X": (0.5, 0.5, 0.5, 0.5), "Y": (0.5, -0.5, -0.5, -0.5), "Z": (1.0, 0.0, 0.0, 0.0)}
CYCLE = {"X": ((0, 0, 1), (1, 0, 0), (0, 1, 0)), "Y": ((0, 1, 0), (0, 0, 1), (1, 0, 0)),
         "Z": ((1, 0, 0), (0, 1, 0), (0, 0, 1))}                # the same as matrices (rows)


# --------------------------------------------------------------------------- the node group

_FRAME_SOCKETS = (("Object", 'NodeSocketObject'), ("W", 'NodeSocketFloat'), ("X", 'NodeSocketFloat'),
                  ("Y", 'NodeSocketFloat'), ("Z", 'NodeSocketFloat'), ("Turn", 'NodeSocketBool'))


def _group():
    """The node group of the pictures: transform k = 1 .. n (1 + mirror) - 1 of the original's display: turned
    k mod n steps about the axis, the second n also mirrored."""
    for ng in bpy.data.node_groups:
        if ng.name.startswith(GROUP) and ng.library is None and ng.get("sc_version") == VERSION \
                and len(ng.nodes) == ng.get("sc_nodes"):
            return ng
    ng = bpy.data.node_groups.new(GROUP, 'GeometryNodeTree')
    ng.is_modifier = True
    face = ng.interface
    face.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    face.new_socket("Original", in_out='INPUT', socket_type='NodeSocketObject')
    face.new_socket("Number", in_out='INPUT', socket_type='NodeSocketInt')
    face.new_socket("Step", in_out='INPUT', socket_type='NodeSocketFloat')
    face.new_socket("Mirror", in_out='INPUT', socket_type='NodeSocketBool')
    for what in ("Axis", "Plane"):
        for name, kind in _FRAME_SOCKETS:
            face.new_socket(f"{what} {name}", in_out='INPUT', socket_type=kind)
    face.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')

    def node(kind, *inputs, **props):
        n = ng.nodes.new(kind)
        for k, v in props.items():
            setattr(n, k, v)
        socks = [s for s in n.inputs if s.enabled]
        for s, v in zip(socks, inputs):
            if isinstance(v, bpy.types.NodeSocket):
                ng.links.new(v, s)
            elif v is not None:
                s.default_value = v
        return next((s for s in n.outputs if s.enabled), None), n
    gi = ng.nodes.new('NodeGroupInput').outputs

    def integer(op, a, b):
        return node('FunctionNodeIntegerMath', a, b, operation=op)[0]

    def product(a, b):
        return node('FunctionNodeMatrixMultiply', a, b)[0]

    def frame(what):
        _m, info = node('GeometryNodeObjectInfo', gi[what + " Object"], transform_space='ORIGINAL')
        quat = node('FunctionNodeQuaternionToRotation', *(gi[f"{what} {c}"] for c in "WXYZ"))[0]
        rot = node('GeometryNodeSwitch', gi[what + " Turn"], quat, info.outputs["Rotation"], input_type='ROTATION')[0]
        F = node('FunctionNodeCombineTransform', info.outputs["Location"], rot)[0]
        return F, node('FunctionNodeInvertMatrix', F)[0]
    _m, orig = node('GeometryNodeObjectInfo', gi["Original"], False, transform_space='ORIGINAL')
    inst = node('GeometryNodeGeometryToInstance', orig.outputs["Geometry"])[0]
    total = integer('MULTIPLY', gi["Number"], integer('ADD', gi["Mirror"], 1))
    dup, dn = node('GeometryNodeDuplicateElements', inst, True, integer('SUBTRACT', total, 1), domain='INSTANCE')
    k = integer('ADD', dn.outputs["Duplicate Index"], 1)
    turn = node('ShaderNodeMath', integer('FLOORED_MODULO', k, gi["Number"]), gi["Step"], operation='MULTIPLY')[0]
    A, Ai = frame("Axis")
    R = node('FunctionNodeCombineTransform', None,
             node('FunctionNodeAxisAngleToRotation', (0.0, 0.0, 1.0), turn)[0])[0]
    M = product(product(product(A, R), Ai), orig.outputs["Transform"])
    P, Pi = frame("Plane")
    S = node('FunctionNodeCombineTransform', None, None, (1.0, 1.0, -1.0))[0]
    far = node('FunctionNodeCompare', k, gi["Number"], data_type='INT', operation='GREATER_EQUAL')[0]
    T = node('GeometryNodeSwitch', far, M, product(product(product(P, S), Pi), M), input_type='MATRIX')[0]
    out = node('GeometryNodeSetInstanceTransform', dup, True, T)[0]
    ng.links.new(out, ng.nodes.new('NodeGroupOutput').inputs[0])
    ng["sc_version"] = VERSION
    ng["sc_nodes"] = len(ng.nodes)
    return ng


def _sockets(mod):
    """Input name -> the modifier's value holder."""
    ins = mod.properties.inputs
    return {it.name: getattr(ins, it.identifier) for it in mod.node_group.interface.items_tree
            if it.item_type == 'SOCKET' and it.in_out == 'INPUT' and it.socket_type != 'NodeSocketGeometry'}


_idents = {}            # node group pointer -> {input name: identifier} (sync reads a few inputs per update)


def _input(mod, name):
    ng = mod.node_group
    ids = _idents.get(ng.as_pointer())
    if ids is None or ids.get("") != ng.session_uid:
        ids = {it.name: it.identifier for it in ng.interface.items_tree
               if it.item_type == 'SOCKET' and it.in_out == 'INPUT'}
        ids[""] = ng.session_uid
        _idents[ng.as_pointer()] = ids
    return getattr(mod.properties.inputs, ids[name])


# --------------------------------------------------------------------------- pictures

def is_picture(ob):
    return ob is not None and PIC_KEY in ob


def _modifier(pic):
    m = pic.modifiers.get(GROUP)
    return m if m is not None and m.type == 'NODES' and m.node_group is not None else None


def source_display(pic):
    """The display child a picture shows."""
    m = _modifier(pic)
    return _input(m, "Original").value if m is not None else None


def original_of(pic):
    d = source_display(pic)
    return d.parent if d is not None and d.parent is not None else bpy.data.objects.get(pic.get(OF_KEY, ""))


def spec_of(pic):
    try:
        return json.loads(pic[PIC_KEY])
    except (KeyError, ValueError, TypeError):
        return {}


def pictures(scene):
    """{original's session uid: picture} of the scene."""
    h = holder_of(scene)
    out = {}
    for pic in (h.objects if h is not None else ()):
        if is_picture(pic):
            o = original_of(pic)
            if o is not None:
                out[o.session_uid] = pic
    return out


def _floats(ob):
    return [float(x) for row in ob.matrix_world for x in row]


def step_of(n, angle):
    """The turn from one copy to the next, degrees: a full circle is shared by the n copies, else the last copy
    stands at the angle."""
    if n < 2:
        return 0.0
    return angle / n if abs(angle) >= 360.0 - 1e-6 else angle / (n - 1)


def show(context, ob, spec, axis_ob=None, plane_ob=None, pic=None):
    """Make (or change) the picture of the surface or curve `ob` after `spec` (module docstring)."""
    from . import display_child
    scene = context.scene
    disp = display_child(ob)
    if disp is None:
        raise ValueError(f"{ob.name} has no display")
    if pic is None:
        me = bpy.data.meshes.get(GROUP)
        if me is None or len(me.vertices):
            me = bpy.data.meshes.new(GROUP)
        pic = bpy.data.objects.new(ob.name + " symmetry", me)
        pic.modifiers.new(GROUP, 'NODES').node_group = _group()
        pic[OF_KEY] = ob.name
        pic[PIC_KEY] = "{}"
        make_holder(scene).objects.link(pic)
        pic.hide_select = True
    w, m = spec.get("wheel"), spec.get("mirror")
    s = _sockets(_modifier(pic))
    s["Original"].value = disp
    _shade_in_mesh(disp)
    s["Number"].value = w["n"] if w else 1
    s["Step"].value = math.radians(step_of(w["n"], w["angle"])) if w else 0.0
    s["Mirror"].value = bool(m)
    for what, d, key, frame_ob in (("Axis", w, "axis", axis_ob), ("Plane", m, "plane", plane_ob)):
        s[what + " Object"].value = frame_ob if d and d["through"] else None
        s[what + " Turn"].value = bool(d) and d["through"] in ("VECTOR", "PLANE")
        for c, q in zip("WXYZ", QUAT[d[key] if d else "Z"]):
            s[f"{what} {c}"].value = q
        if d and d["through"]:
            d["frame"] = _floats(frame_ob)
    pic[PIC_KEY] = json.dumps(spec)
    pic.hide_viewport = bool(getattr(scene, "surfcore_symm_suspend", False)) or not ob.visible_get()
    pic.update_tag()
    return pic


def _shade_in_mesh(disp):
    """The node group shows the mesh of a display: a diagnostic shade on it has to be in the mesh, not on the object."""
    from .cadio import show_material
    disp[PICTURED_KEY] = True
    if disp.type == 'MESH' and len(disp.material_slots) and disp.material_slots[0].material is not None:
        show_material(disp, disp.material_slots[0].material)


def frame_objects(pic):
    """(axis object, plane object) of a picture, None where it has a world axis / plane."""
    m = _modifier(pic)
    return (None, None) if m is None else (_input(m, "Axis Object").value, _input(m, "Plane Object").value)


def remove(pics):
    """Remove pictures (all at once: one removal walks the whole file)."""
    gone = set(pics)
    for pic in pics:                # and the stand-ins for deleted construction objects (_keep_frames)
        gone.update(e for e in frame_objects(pic) if e is not None and e.get(OF_KEY))
    colls = {c for p in pics for c in p.users_collection}
    bpy.data.batch_remove(gone)
    for c in colls:
        if not c.objects and not c.children:
            bpy.data.collections.remove(c)


def transforms(pic):
    """The world transforms (4 x 4, doubles) taking the original to each of its pictures, the first being a copy
    (not the original itself)."""
    spec = spec_of(pic)
    axis_ob, plane_ob = frame_objects(pic)

    def frame(d, key, ob):
        F = np.eye(4)
        F[:3, :3] = CYCLE[d[key]]
        if d["through"] and ob is not None:
            M = ob.matrix_world
            if d["through"] != "POINT":
                F[:3, :3] = np.array(M.to_quaternion().to_matrix())
            F[:3, 3] = M.translation
        return F
    out = [np.eye(4)]
    w, m = spec.get("wheel"), spec.get("mirror")
    if w:
        F = frame(w, "axis", axis_ob)
        for k in range(1, w["n"]):
            a = math.radians(k * step_of(w["n"], w["angle"]))
            R = np.eye(4)
            R[:2, :2] = ((math.cos(a), -math.sin(a)), (math.sin(a), math.cos(a)))
            out.append(F @ R @ np.linalg.inv(F))
    if m:
        F = frame(m, "plane", plane_ob)
        S = F @ np.diag([1.0, 1.0, -1.0, 1.0]) @ np.linalg.inv(F)
        out += [S @ T for T in out]
    return out[1:]


# --------------------------------------------------------------------------- following the originals

_seen = {"objects": -1}


def sync(scene, view_layer):
    """After a depsgraph update (cheap without pictures): a picture is shown while its original is (hidden with H, by
    its layer), goes with a deleted original, keeps its place when the construction object is deleted."""
    h = holder_of(scene)
    if h is None:
        return
    suspend = bool(getattr(scene, "surfcore_symm_suspend", False))
    n = len(view_layer.objects)
    recount, _seen["objects"] = n != _seen["objects"], n
    for pic in list(h.objects):
        if not is_picture(pic):
            continue
        m = _modifier(pic)
        disp = _input(m, "Original").value if m is not None else None
        if m is None or disp is None or disp.parent is None:    # the display was made anew, or the original is gone
            from . import display_child
            ob = bpy.data.objects.get(pic.get(OF_KEY, ""))
            disp = display_child(ob) if m is not None and ob is not None else None
            if disp is None:
                _drop_later(pic)
                continue
            _input(m, "Original").value = disp
        if PICTURED_KEY not in disp:
            _shade_in_mesh(disp)
        if pic.get(OF_KEY) != disp.parent.name:
            pic[OF_KEY] = disp.parent.name
        seen = disp.visible_get(view_layer=view_layer)
        if not seen and (recount or not pic.hide_viewport) and scene not in disp.users_scene:
            _drop_later(pic)                                    # deleted: only the picture still holds the display
            continue
        if pic.hide_viewport != (suspend or not seen):
            pic.hide_viewport = suspend or not seen
        if '"through": "' in pic[PIC_KEY]:
            _keep_frames(pic, m, h)


def _keep_frames(pic, m, holder):
    spec, changed = spec_of(pic), False
    for what, d in (("Axis", spec.get("wheel")), ("Plane", spec.get("mirror"))):
        if not d or not d["through"]:
            continue
        sock = _input(m, what + " Object")
        if sock.value is None:                # deleted: an empty in its last place stands in for it
            e = bpy.data.objects.new(f"{pic.name} {what.lower()}", None)
            e[OF_KEY] = pic[OF_KEY]
            e.hide_select = True
            e.empty_display_size = 0.0
            holder.objects.link(e)
            e.matrix_world = Matrix([d["frame"][i:i + 4] for i in (0, 4, 8, 12)])
            sock.value = e
        elif _floats(sock.value) != d["frame"]:
            d["frame"] = _floats(sock.value)
            changed = True
    if changed:
        pic[PIC_KEY] = json.dumps(spec)


_drop = []


def _drop_later(pic):
    """Remove a picture whose original is gone; outside the depsgraph update that noticed it."""
    if not pic.hide_viewport:
        pic.hide_viewport = True
    if pic.name not in _drop:
        _drop.append(pic.name)
    if not bpy.app.timers.is_registered(purge):
        bpy.app.timers.register(purge, first_interval=0.0)


def purge():
    """Remove the pictures of deleted originals (timer)."""
    gone = []
    for name in _drop:
        pic = bpy.data.objects.get(name)
        if not is_picture(pic):
            continue
        d = source_display(pic)
        if d is None or d.parent is None or not d.users_scene:    # (an undo may have brought the original back)
            gone.append(pic)
    _drop.clear()
    if gone:
        remove(gone)
    return None


def any_shown(scene):
    """Does the scene show a picture or a symmetric layer's half?"""
    h = holder_of(scene)
    return h is not None and any(not o.hide_viewport for o in h.objects)


def picture_hit(hob, matrix):
    """Did a ray meet a picture (its object, or a symmetric layer's half showing the object `hob` at `matrix`)?
    Returns (True / False, the display child shown by the picture or None)."""
    ob = hob.original if hasattr(hob, "original") and hob.original is not None else hob
    if is_picture(ob):
        return True, source_display(ob)
    if matrix != ob.matrix_world:
        for c in bpy.data.collections:
            if not c.name.startswith("Surfcore Symmetry"):
                continue
            for e in c.objects:
                if e.get(OF_KEY) and e.instance_collection is not None and not e.hide_viewport:
                    off = e.matrix_world @ ob.matrix_world - matrix
                    if max(abs(x) for row in off for x in row) <= 1e-5 * max(1.0, matrix.translation.length):
                        return True, ob if ob.type == 'MESH' else None
    return False, None


# --------------------------------------------------------------------------- real objects

def make_real(context, obs):
    """Ordinary surfaces and curves in place of the pictures of `obs`; the pictures go. The copies carry the
    original's trims, material and layers. A mirrored surface has its U reversed, its trims with it, so that its
    normal is the mirrored one (as Symmetric Modeling and Create Symmetric Geometry make it) and is named
    <name>_symmetric; a turned one keeps the parametrisation and is named <name>#2, #3 ... as Alias' copies."""
    from . import is_surface, rebuild_display, to_local
    from .arrays import _transform_input_points, duplicate
    from .curveedit import replace_curve, world
    from .importing import TRIM_KEY
    from . import symmodel
    from .degree_ui import write_surface
    from .surfedit import _alias_copy_name, reverse_u, sworld
    pics = pictures(context.scene)
    made, done = [], []
    for o in obs:
        pic = pics.get(o.session_uid)
        if pic is None:
            continue
        plane = symmodel.plane_of(o)
        for T in transforms(pic):
            flip = np.linalg.det(T[:3, :3]) < 0.0
            cp = duplicate(o)
            cp.name = o.name + "_symmetric" if flip and not spec_of(pic).get("wheel") else _alias_copy_name(o.name)
            g = sworld(o) if is_surface(o) else world(o)
            i = 6 if is_surface(o) else 2
            pts = np.asarray(g[i], dtype=np.float64) @ T[:3, :3].T + T[:3, 3]
            g = (*g[:i], [tuple(map(float, p)) for p in pts], *g[i + 1:])
            if not is_surface(o):
                _transform_input_points(cp, T)
                replace_curve(cp, g)
            else:
                if flip:
                    top = g[2][0] + g[2][-1]               # (as reverse_u turns the knots)
                    g = reverse_u(g)
                    if TRIM_KEY in cp:
                        trim = json.loads(cp[TRIM_KEY])
                        trim["loops"] = [[(top - p[0], p[1]) for p in reversed(lp)] for lp in trim["loops"]]
                        cp[TRIM_KEY] = json.dumps(trim)
                write_surface(cp, (*g[:6], to_local(cp, g[6]), g[7]))       # (new: nothing is built from it yet)
                rebuild_display(cp)
            symmodel.carry(cp, T, plane, flip and is_surface(o))
            made.append(cp)
        done.append(pic)
    if done:
        remove(done)
    return made


# --------------------------------------------------------------------------- operators

def _originals(context):
    from .curveedit import picked_curves
    from .surfedit import picked_surfaces
    return picked_surfaces(context) + picked_curves(context)


def _picked_construction(context, kinds):
    return next((o for o in reversed(context.selected_objects) if o.get("sc_construction") in kinds), None)


def _toggle(op, context, part, build):
    """On: `build(old spec, old axis object, old plane object)` gives each picked object's (spec, axis, plane);
    off: the spec without `part` (a mirror that Wheel Instances added goes with the wheel). Returns (on, objects)."""
    obs = _originals(context)
    pics = pictures(context.scene)
    specs = {o.name: spec_of(pics[o.session_uid]) for o in obs if o.session_uid in pics}
    on = op.show == "ON" or (op.show == "TOGGLE" and not all(specs.get(o.name, {}).get(part) for o in obs))
    done, gone = [], []
    for o in obs:
        pic, spec = pics.get(o.session_uid), specs.get(o.name, {})
        axis_ob, plane_ob = frame_objects(pic) if pic is not None else (None, None)
        if on:
            spec, axis_ob, plane_ob = build(spec, axis_ob, plane_ob)
        else:
            if not spec.pop(part, None):
                continue
            if part == "wheel" and (spec.get("mirror") or {}).get("by") == "wheel":
                spec.pop("mirror")
            if not spec:
                gone.append(pic)
                done.append(o)
                continue
        show(context, o, spec, axis_ob, plane_ob, pic)
        done.append(o)
    if gone:
        remove(gone)
    return on, done


def _mirror_spec(op, plane_ob, plane, by):
    return {"plane": plane, "through": "PLANE" if plane_ob is not None else None, "by": by}


_USE_PLANE = dict(name="Use Picked Construction Plane", default=True,
                  description="With a construction plane among the picks: mirrored across that plane, and the picture "
                              "follows when it moves; off: across the world plane")


class SURFCORE_OT_mirror_display(bpy.types.Operator):
    """Mirror Display: a live mirrored picture of the picked surfaces and curves, as Layer Symmetry but for single
    objects (no new surfaces; not pickable, not exported). Run again on the same objects: off"""
    bl_idname = "surfcore.mirror_display"
    bl_label = "Mirror Display"
    bl_options = {'REGISTER', 'UNDO'}
    show: EnumProperty(name="Display", items=SHOW, default="TOGGLE", options={'SKIP_SAVE'})
    plane: EnumProperty(name="Plane", items=PLANES, default="Y", description="Layer Symmetry's planes (Y = 0: Alias' "
                                                                             "default)")
    use_plane: BoolProperty(**_USE_PLANE)

    def draw(self, context):
        lay = self.layout
        lay.row().prop(self, "show", expand=True)
        p = _picked_construction(context, ("PLANE",))
        if p is not None:
            lay.prop(self, "use_plane", text=f"Construction Plane {p.name}")
        row = lay.row()
        row.active = p is None or not self.use_plane
        row.prop(self, "plane")

    def execute(self, context):
        p = _picked_construction(context, ("PLANE",)) if self.use_plane else None
        if not _originals(context):
            self.report({'INFO'}, "Mirror Display: pick surfaces or curves (and a construction plane to mirror across)")
            return {'CANCELLED'}
        try:
            on, done = _toggle(self, context, "mirror", lambda spec, a, _old: (
                dict(spec, mirror=_mirror_spec(self, p, self.plane, "mirror")), a, p))
        except ValueError as e:
            self.report({'WARNING'}, f"Mirror Display: {e}")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Mirror Display {'on' if on else 'off'}: {len(done)} object(s)"
                    + (f", across {p.name if p is not None else self.plane + ' = 0'}" if on else ""))
        return {'FINISHED'}


class SURFCORE_OT_wheel_instances(bpy.types.Operator):
    """Wheel Instances: the picked surfaces and curves shown repeated round an axis (spokes, bolts, tyre blocks), as
    live pictures (no new surfaces; not pickable, not exported), if wanted also on the other side of the car. The axis:
    X, Y or Z through the origin or a picked construction point, or a picked construction vector. Run again on the same
    objects: off"""
    bl_idname = "surfcore.wheel_instances"
    bl_label = "Wheel Instances"
    bl_options = {'REGISTER', 'UNDO'}
    show: EnumProperty(name="Display", items=SHOW, default="TOGGLE", options={'SKIP_SAVE'})
    number: IntProperty(name="Number", default=5, min=1, soft_max=60, max=MAX_COPIES,
                        description="Copies round the axis, the original counted")
    angle: FloatProperty(name="Angle", default=360.0, min=-360.0, max=360.0,
                         description="Total angle in degrees (right-handed about the axis): 360 shares the full "
                                     "circle, else the last copy stands at the angle")
    axis: EnumProperty(name="Axis", items=AXES, default="Y")
    use_axis: BoolProperty(name="Use Picked Construction Vector / Point", default=True,
                           description="With a construction vector among the picks: round that vector; with a "
                                       "construction point: round the Axis through it. The copies follow when it moves")
    mirror: BoolProperty(name="Other Side", default=False,
                         description="Also the mirror image of all copies: the wheel on the other side of the car")
    plane: EnumProperty(name="Plane", items=PLANES, default="Y", description="Other Side: mirrored across this plane")
    use_plane: BoolProperty(**_USE_PLANE)

    def draw(self, context):
        lay = self.layout
        lay.row().prop(self, "show", expand=True)
        col = lay.column(align=True)
        col.prop(self, "number")
        col.prop(self, "angle")
        a = _picked_construction(context, ("VECTOR", "POINT"))
        if a is not None:
            lay.prop(self, "use_axis", text=f"{'Round' if a['sc_construction'] == 'VECTOR' else 'Through'} {a.name}")
        row = lay.row()
        row.active = a is None or not self.use_axis or a["sc_construction"] == "POINT"
        row.prop(self, "axis", expand=True)
        lay.prop(self, "mirror")
        if self.mirror:
            p = _picked_construction(context, ("PLANE",))
            if p is not None:
                lay.prop(self, "use_plane", text=f"Construction Plane {p.name}")
            row = lay.row()
            row.active = p is None or not self.use_plane
            row.prop(self, "plane")

    def execute(self, context):
        a = _picked_construction(context, ("VECTOR", "POINT")) if self.use_axis else None
        p = _picked_construction(context, ("PLANE",)) if self.use_plane else None
        if not _originals(context):
            self.report({'INFO'}, "Wheel Instances: pick surfaces or curves (and a construction vector or point for "
                                  "the axis)")
            return {'CANCELLED'}
        wheel = {"n": self.number, "angle": self.angle, "axis": self.axis,
                 "through": a["sc_construction"] if a is not None else None}

        def build(spec, _old, plane_ob):
            spec = dict(spec, wheel=dict(wheel))
            if self.mirror:
                spec["mirror"], plane_ob = _mirror_spec(self, p, self.plane, "wheel"), p
            elif (spec.get("mirror") or {}).get("by") == "wheel":
                del spec["mirror"]
            return spec, a, plane_ob
        try:
            on, done = _toggle(self, context, "wheel", build)
        except ValueError as e:
            self.report({'WARNING'}, f"Wheel Instances: {e}")
            return {'CANCELLED'}
        where = "" if not on else (f", {self.number} round " + (a.name if a is not None and wheel["through"] == "VECTOR"
                                   else self.axis + (f" through {a.name}" if a is not None else "")))
        self.report({'INFO'}, f"Wheel Instances {'on' if on else 'off'}: {len(done)} object(s){where}"
                              + (", both sides" if on and self.mirror else ""))
        return {'FINISHED'}


class SURFCORE_OT_make_real_surfaces(bpy.types.Operator):
    """Make Real Surfaces: ordinary surfaces (trims kept) and curves in place of the picked objects' Mirror Display and
    Wheel Instances, as Create Symmetric Geometry does for a symmetric layer"""
    bl_idname = "surfcore.make_real_surfaces"
    bl_label = "Make Real Surfaces"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from .surfedit import _select
        obs = _originals(context)
        made = make_real(context, obs)
        if not made:
            self.report({'INFO'}, "Make Real Surfaces: pick surfaces or curves shown with Mirror Display or Wheel "
                                  "Instances")
            return {'CANCELLED'}
        _select(context, made)
        self.report({'INFO'}, f"Make Real Surfaces: {len(made)} object(s) made, their pictures removed")
        return {'FINISHED'}


CLASSES = (SURFCORE_OT_mirror_display, SURFCORE_OT_wheel_instances, SURFCORE_OT_make_real_surfaces)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))


def unregister():
    if bpy.app.timers.is_registered(purge):
        bpy.app.timers.unregister(purge)
    _drop.clear()
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
