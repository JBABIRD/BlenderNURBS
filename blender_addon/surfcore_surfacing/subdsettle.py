# SPDX-License-Identifier: GPL-3.0-or-later
"""Settle Area / Take Back Area (Surfcore's own, no Alias tools): one model, part subdivision, part NURBS.

Settle Area turns the faces picked in Edit Mode (Object Mode: the whole mesh) into NURBS surfaces (subdsurf.py) and takes
them out of the subdivision display; the cage stays whole, so the rest keeps its shape and the two meet along the border.
With Link the surfaces follow the cage; without it they are free (CVs, trims ...). Take Back Area is the way back.

The faces carry the number of their area (face attribute "sc_settled", 0: subdivision). Blender hands it on when faces are cut,
inset or extruded, and through a Mirror, so an area lives through changes of the cage. A Geometry Nodes modifier right
behind the subdivision leaves them out; the surfaces know their area by the key `sc_settled`.
"""
import json

import bpy
import numpy as np
from bpy.props import BoolProperty, FloatProperty, IntProperty

from . import renames
from .subdsurf import MARKS, ROW, SETTLED_KEY, cages, convert_mesh, finish, modifier_of, selected_faces

GROUP = "Surfcore Settled Areas"


def _group(name=GROUP, attribute=MARKS):
    """The node group that leaves out the faces with the attribute (also for the outer row of NURBS to Subdiv)."""
    ng = bpy.data.node_groups.get(name)
    if ng is not None and ng.bl_idname == 'GeometryNodeTree' and ng.get("sc_version") == 1 and len(ng.links) == 4:
        return ng
    if ng is None or ng.bl_idname != 'GeometryNodeTree':
        ng = bpy.data.node_groups.new(name, 'GeometryNodeTree')
    ng.nodes.clear()                                            # (a broken one: built again)
    ng.interface.clear()
    ng.interface.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    ng.interface.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
    ng.is_modifier = True
    n = ng.nodes
    gi, go = n.new('NodeGroupInput'), n.new('NodeGroupOutput')
    at = n.new('GeometryNodeInputNamedAttribute')
    at.data_type = 'INT'
    at.inputs["Name"].default_value = attribute
    cmp = n.new('FunctionNodeCompare')
    cmp.data_type, cmp.operation = 'INT', 'GREATER_THAN'
    dele = n.new('GeometryNodeDeleteGeometry')
    dele.domain, dele.mode = 'FACE', 'ALL'
    on = lambda socks, name: next(s for s in socks if s.name == name and s.enabled)
    on(cmp.inputs, "B").default_value = 0
    ng.links.new(on(at.outputs, "Attribute"), on(cmp.inputs, "A"))
    ng.links.new(cmp.outputs[0], dele.inputs["Selection"])
    ng.links.new(gi.outputs[0], dele.inputs["Geometry"])
    ng.links.new(dele.outputs[0], go.inputs[0])
    ng["sc_version"] = 1
    return ng


def _filter(ob):
    return next((m for m in ob.modifiers if m.type == 'NODES' and m.node_group is not None and m.node_group.name.startswith(GROUP)), None)


def show_rest(ob):
    """The subdivision display without the settled areas: the modifier right behind the subdivision (added when missing, gone
    with the last area)."""
    m = _filter(ob)
    if not marks(ob).any():
        if m is not None:
            ob.modifiers.remove(m)
        a = ob.data.attributes.get(MARKS)
        if a is not None:
            ob.data.attributes.remove(a)
        return
    sub = modifier_of(ob)
    if sub is None:                                             # the rest is to be a subdivision surface too
        sub = ob.modifiers.new("Subdivision", 'SUBSURF')
        sub.levels = sub.render_levels = 2
        sub.boundary_smooth = 'PRESERVE_CORNERS'
    sub.quality = max(sub.quality, min(10, max(sub.levels, sub.render_levels)))      # below its level it is off at star points
    if m is None:
        m = ob.modifiers.new(GROUP, 'NODES')
        m.node_group = _group()
    names = [x.name for x in ob.modifiers]
    here, want = names.index(m.name), names.index(sub.name) + 1
    if here < want:                                             # (taking it out moves the subdivision up by one)
        want -= 1
    if here != want:
        ob.modifiers.move(here, want)


def marks(ob):
    """The area number of every face."""
    out = np.zeros(len(ob.data.polygons), dtype=np.int32)
    a = ob.data.attributes.get(MARKS)
    if a is not None and a.domain == 'FACE' and a.data_type == 'INT' and len(a.data) == len(out):
        a.data.foreach_get("value", out)
    return out


def keep_rows(ob, now, was):
    """The rows of faces Subdiv Align Surface put beyond a border (subdalign.py) belong to no area: they keep their marks."""
    a = ob.data.attributes.get(ROW)
    if a is not None and a.domain == 'FACE' and len(a.data) == len(now):
        row = np.zeros(len(now), dtype=np.int32)
        a.data.foreach_get("value", row)
        now[row > 0] = was[row > 0]
    return now


def set_marks(ob, values):
    a = ob.data.attributes.get(MARKS)
    if a is not None and (a.domain != 'FACE' or a.data_type != 'INT'):
        ob.data.attributes.remove(a)
        a = None
    if a is None:
        a = ob.data.attributes.new(MARKS, 'INT', 'FACE')
    a.data.foreach_set("value", np.asarray(values, dtype=np.int32))
    ob.data.update()


def area_of(s):
    """(mesh, number) of the area a surface belongs to, or None (also for a copy of such a surface: no part of the area)."""
    try:
        d = json.loads(s[SETTLED_KEY]) if SETTLED_KEY in s else None
    except ValueError:
        return None
    return (d["mesh"], d["id"]) if d and not d.get("copy") else None


def _uncovered(o, number, obs, source):
    """The faces of an area that lie under none of its surfaces `obs` (some of them were not copied). source: the mesh it is a copy of."""
    from .subdsurf import _middle, result
    from .surftools import surface_world
    from .units import to_units
    there = len(surfaces_of(source, number)) if source in bpy.data.objects else None
    if there == len(obs):
        return []
    spec = next((json.loads(s["sc_build"]) for s in obs if linked(s)), None)
    free = spec is None
    if free:                                                    # (without Link: with Settle Area's own options)
        spec = {"meshes": [o.name], "mark": number, "tolerance": to_units(1e-5), "angle": 0.1, "levels": 3}
    try:
        r, _key = result(spec)
        old = np.array([_middle(surface_world(s.name)[6]) for s in obs])
    except (ValueError, KeyError):
        return []
    if len(r["surfaces"]) <= len(obs):
        return []
    new = np.array([_middle(s[4]) for s in r["surfaces"]])
    D = np.linalg.norm(old[:, None] - new[None], axis=2)
    size = np.array([np.linalg.norm(np.ptp(np.asarray(s[4]).reshape(-1, 3), axis=0)) for s in r["surfaces"]])
    if free and there is None and (D.min(axis=1) > 0.01 * size[D.argmin(axis=1)]).any():
        return []                                               # (from another file and changed by hand: not known what is missing)
    left = set(range(len(obs))), set(range(len(new)))
    for x in np.argsort(D, axis=None, kind="stable"):
        i, j = divmod(int(x), len(new))
        if i in left[0] and j in left[1]:
            left[0].discard(i)
            left[1].discard(j)
    return sorted({f for j in left[1] for f in r["faces"][j]})


def copied(batch, sources):
    """Blender copied these objects (Shift+D, Separate, paste ...; renames.py has put the new names into them; sources: {name: that of the
    original}): a mesh keeps the areas whose surfaces came along, the other faces are subdivision there (else holes without surfaces), also
    those of an area of which only some surfaces came; a surface without its mesh is no part of an area."""
    names = {o.name for o in batch}
    for s in batch:
        a = area_of(s)
        if a is not None and a[0] not in names:
            s[SETTLED_KEY] = json.dumps({"mesh": a[0], "id": a[1], "copy": 1})
    for o in batch:
        if o.type != 'MESH' or "sc_surface" in o or not (marks(o).any() or _filter(o) is not None):
            continue
        have = [a[1] for a in map(area_of, batch) if a is not None and a[0] == o.name]
        if any(x.data == o.data for x in bpy.data.objects if x != o):       # (Alt+D: the marks are the other one's too)
            if not have and _filter(o) is not None:
                o.modifiers.remove(_filter(o))
            continue
        m = marks(o)
        m[~np.isin(m, have)] = 0
        for a in np.unique(m[m > 0]).tolist():
            m[_uncovered(o, a, [s for s in batch if area_of(s) == (o.name, a)], sources.get(o.name))] = 0
        set_marks(o, m)
        show_rest(o)


def sharing(o):
    """Another object with the same mesh that has areas of its own: the faces' numbers are the mesh's, one object's change would leave
    the other with holes or doubled faces."""
    return next((x for x in bpy.data.objects if x != o and x.data == o.data and (_filter(x) is not None or surfaces_of(x.name))), None)


def surfaces_of(name, number=None):
    return [o for o in bpy.data.objects if SETTLED_KEY in o and (area_of(o) or ("", 0))[0] == name
            and number in (None, area_of(o)[1])]


def linked(s):
    return "sc_build" in s and '"SUBDNURBS"' in s["sc_build"]


def _next_number(ob):
    return 1 + max([int(marks(ob).max(initial=0))] + [area_of(s)[1] for s in surfaces_of(ob.name)])


def _delete(obs):
    for s in obs:
        for c in list(s.children):
            bpy.data.objects.remove(c, do_unlink=True)
        bpy.data.objects.remove(s, do_unlink=True)


def _shrunk(ob, before, spare=(), asked=()):
    """After faces left their areas: areas without faces lose their linked surfaces, the others are built again. before: the
    marks from then; asked: areas looked at in any case (their faces may be gone from the cage). Returns (surfaces deleted, free surfaces left lying there)."""
    now, gone, free, again = marks(ob), 0, [], False
    for a in sorted({*np.unique(before[(before > 0) & (before != now)]).tolist(), *asked}):
        if a in spare:
            continue
        mine = surfaces_of(ob.name, a)
        tied = [s for s in mine if linked(s)]
        if (now == a).any():
            again |= bool(tied)
            free += [s.name for s in mine if not linked(s)]
            continue
        free += [s.name for s in mine if not linked(s)]
        gone += len(tied)
        _delete(tied)
    if again:
        from .surftools import update_builds_using
        n = len(bpy.data.objects)
        bpy.context.view_layer.update()
        update_builds_using([ob.name])
        gone += max(0, (n - len(bpy.data.objects)) // 2)
    return gone, free


class SURFCORE_OT_subdiv_settle(bpy.types.Operator):
    """Settle Area: the faces selected in Edit Mode become NURBS surfaces and leave the subdivision display; the rest stays
    subdivision, and the cage stays whole. Object Mode: the whole mesh. Surfcore's own tool"""
    bl_idname = "surfcore.subdiv_settle"
    bl_label = "Settle Area"
    bl_options = {'REGISTER', 'UNDO'}
    sc_edit_mode = True
    link: BoolProperty(name="Link", default=True, description="The surfaces follow the cage; off: they are free, for work on "
                                                              "their CVs")
    tolerance: FloatProperty(name="Tolerance", default=0.00001, min=1e-9, unit='LENGTH', precision=5,
                             description="Star points: largest distance from the subdivision surface (0.01 mm)")
    angle: FloatProperty(name="Tangent Angle", default=0.1, min=0.001, max=5.0, precision=3,
                         description="Star points: largest angle between neighbouring surfaces, in degrees")
    levels: IntProperty(name="Subdivide", default=3, min=0, max=5,
                        description="How often the faces at a star point may be subdivided to keep the tolerances")
    META_KEEP = ("mark",)
    mark: IntProperty(default=0, options={'HIDDEN', 'SKIP_SAVE'})       # Query Edit: the area with this number, as it is marked

    def draw(self, context):
        for p in ("link", "tolerance", "angle", "levels"):
            self.layout.prop(self, p)

    def execute(self, context):
        obs = cages(context)
        if not obs:
            self.report({'WARNING'}, "Settle Area: pick a mesh first, or select faces of it in Edit Mode")
            return {'CANCELLED'}
        if context.mode == 'EDIT_MESH':
            picked = selected_faces(obs)
            if not picked:
                self.report({'WARNING'}, "Settle Area: select the faces of the area")
                return {'CANCELLED'}
            bpy.ops.object.mode_set(mode='OBJECT')
            _picked.clear()
            _picked.update(picked)
            self.mark = 0
            return self.execute(context)                        # (as from Object Mode: with the tool's record on the surfaces)
        picked = dict(_picked)
        _picked.clear()
        made, notes, warn, free = [], [], False, []
        for o in [x for x in obs if not picked or x.name in picked]:
            other = sharing(o)
            if other is not None:
                self.report({'WARNING'}, f"Settle Area: {o.name} shares its mesh with {other.name}, which has settled areas: "
                                         "Object > Relations > Make Single User > Object & Data first")
                continue
            was = marks(o)
            if was.any() and _filter(o) is None and not surfaces_of(o.name):
                was[:] = 0                                      # (numbers that came with the mesh from another object)
            if self.mark and (was == self.mark).any() and not picked:
                a = self.mark
            else:
                a, now = _next_number(o), was.copy()
                now[picked.get(o.name, slice(None))] = a
                keep_rows(o, now, was)
                if len(obs) == 1 or len(picked) == 1:
                    self.mark = a
                set_marks(o, now)
            show_rest(o)
            o[renames.OWN] = o.name                             # (so that a copy by Blender is known for one)
            context.view_layer.update()
            try:
                new, text, bad = convert_mesh(self, context, o, {"mark": a}, self.link)
            except ValueError as e:
                self.report({'WARNING'}, f"Settle Area: {o.name}: {e}")
                set_marks(o, was)
                show_rest(o)
                continue
            for s in new:
                s[SETTLED_KEY] = json.dumps({"mesh": o.name, "id": a})
            free += _shrunk(o, was, (a,))[1]
            made += new
            notes.append(text)
            warn |= bad
        if not made:
            return {'CANCELLED'}
        if free:
            warn = True
            notes.append(f"{len(free)} free surface(s) of an area settled before still lie there: {', '.join(free[:3])}")
        finish(context, made)
        self.report({'WARNING'} if warn else {'INFO'}, f"Settle Area: {len(made)} surfaces, " + "; ".join(notes))
        return {'FINISHED'}


_picked = {}            # {mesh: faces} from Edit Mode, for the run in Object Mode right behind it


class SURFCORE_OT_subdiv_take_back(bpy.types.Operator):
    """Take Back Area: settled faces become subdivision again. Pick surfaces of the area (all of the area comes back), the mesh
    (everything), or select faces in Edit Mode. Linked surfaces are deleted. Surfcore's own tool"""
    bl_idname = "surfcore.subdiv_take_back"
    bl_label = "Take Back Area"
    bl_options = {'REGISTER', 'UNDO'}
    sc_edit_mode = True
    delete_free: BoolProperty(name="Delete Free Surfaces", default=False,
                              description="Surfaces without a link to the cage are deleted as well: work on their CVs is lost")

    def execute(self, context):
        todo, asked = {}, {}                                    # {mesh: the faces' new marks}, {mesh: areas taken back whole}
        if context.mode == 'EDIT_MESH':
            picked = selected_faces(cages(context))
            bpy.ops.object.mode_set(mode='OBJECT')              # (in Edit Mode the faces' attributes cannot be read)
            for n, f in picked.items():
                m = marks(bpy.data.objects[n])
                if m[f].any():
                    m[f] = 0
                    todo[n] = m
            if not todo:
                bpy.ops.object.mode_set(mode='EDIT')
                self.report({'WARNING'}, "Take Back Area: none of the selected faces is settled")
                return {'CANCELLED'}
        else:
            for s in context.selected_objects:
                s = (s.parent or s) if s.get("sc_display") else s
                a = area_of(s)
                o = bpy.data.objects.get(a[0]) if a else None
                if o is not None and o.type == 'MESH':
                    m = todo.setdefault(o.name, marks(o))
                    m[m == a[1]] = 0
                    asked.setdefault(o.name, set()).add(a[1])
            for o in cages(context):
                if o.select_get() and (marks(o).any() or _filter(o) is not None):
                    todo[o.name] = np.zeros(len(o.data.polygons), dtype=np.int32)
                    asked[o.name] = {area_of(s)[1] for s in surfaces_of(o.name)}
            if not todo:
                self.report({'WARNING'}, "Take Back Area: pick a surface of a settled area, or the mesh")
                return {'CANCELLED'}
        for n in list(todo):                                    # (the areas of another object with the same mesh stay)
            other = sharing(bpy.data.objects[n])
            if other is not None:
                del todo[n]
                self.report({'WARNING'}, f"Take Back Area: {n} shares its mesh with {other.name}, which has settled areas: pick that one, or "
                                         "Object > Relations > Make Single User > Object & Data first")
        if not todo:
            return {'CANCELLED'}
        faces = gone = 0
        free = []
        for n, now in todo.items():
            o = bpy.data.objects[n]
            was = marks(o)
            keep_rows(o, now, was)
            faces += int((was != now).sum())
            set_marks(o, now)
            g, f = _shrunk(o, was, asked=asked.get(n, ()))
            if self.delete_free:
                whole = [s for s in f if not (now == area_of(bpy.data.objects[s])[1]).any()]
                _delete([bpy.data.objects[s] for s in whole])
                g, f = g + len(whole), [s for s in f if s not in whole]
            show_rest(o)
            gone, free = gone + g, free + f
        finish(context, [bpy.data.objects[n] for n in todo])
        text = f"Take Back Area: {faces} faces are subdivision again, {gone} surfaces deleted"
        if free:
            text += f"; {len(free)} free surface(s) stay: {', '.join(free[:3])}"
        self.report({'WARNING'} if free else {'INFO'}, text)
        return {'FINISHED'}


def _edit_menu(self, context):
    """Edit Mode's right-click menu (faces)."""
    if not context.tool_settings.mesh_select_mode[2]:
        return
    lay = self.layout
    lay.separator()
    for op, icon in (("subdiv_settle", 'SURFACE_NSURFACE'), ("subdiv_take_back", 'MOD_SUBSURF'), ("surface_from_subdiv", 'SURFACE_DATA')):
        lay.operator_context = 'INVOKE_DEFAULT'
        lay.operator("surfcore." + op, icon=icon)


CLASSES = (SURFCORE_OT_subdiv_settle, SURFCORE_OT_subdiv_take_back)


def register():
    from .prompts import prepare
    for c in CLASSES:
        bpy.utils.register_class(prepare(c))
    bpy.types.VIEW3D_MT_edit_mesh_context_menu.append(_edit_menu)


def unregister():
    bpy.types.VIEW3D_MT_edit_mesh_context_menu.remove(_edit_menu)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
