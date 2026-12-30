# SPDX-License-Identifier: GPL-3.0-or-later
"""Alias-style prompt line in Blender's status bar (bottom of the window).

* Every palette tool that works on picked objects says what it does and what it needs
  ("Skin: surfaces through curves. Pick 2 or more curves in order (1 picked), Enter: build").
  Started from the palette, the tool waits until enough is picked, as in Alias. A tool that
  needs a fixed number runs as soon as they are picked; otherwise Enter (or Space) runs it.
  Esc cancels. When the right objects are already picked, the tool runs at once.
* While a curve tool is active, the status bar asks for the next point
  ("Arc (three Point): click the point on the arc (2 of 3)").
* The pick and transform tools show their mouse buttons.
"""
import contextlib
import json

from .nametable import objects_by_name
import bpy

from . import metadata

# operator -> (curves needed, surfaces needed, exact?, what the tool does, what to pick)
#   exact: the tool runs as soon as the numbers are reached (Alias continues by itself);
#   otherwise Enter/Space runs it.
NEEDS = {
    # Curves / Curve Edit
    "surfcore.curve_fillet": (2, 0, True, "an arc of a radius tangent to two curves", "pick two curves"),
    "surfcore.blend_curve": (2, 0, True, "a blend curve between two curves", "pick two curves near the ends to blend"),
    "surfcore.curve_offset": (1, 0, False, "a curve at a distance in the curve's plane", "pick one or more curves"),
    "surfcore.curve_duplicate": (None, 1, False, "free curves from curves, curves on surface, surface edges and isoparms",
                                 "pick curves, surfaces where the isoparm should be, or edges (Pick > Edge), Enter"),
    "surfcore.combine_curves": (2, 0, True, "one 3D curve from two planar curves drawn in two views",
                                "pick the two curves (plan and elevation, for instance)"),
    "surfcore.curve_rebuild": (1, 0, False, "fewer spans within the tolerance, or even knots (Alias Rebuild Curve)",
                              "pick one or more curves; Enter: rebuild (Match knots: then pick the curve whose "
                              "knots they take)"),
    "surfcore.curve_project_tangent": (1, 1, True, "the curve end tangent into the surface's tangent plane",
                                       "pick the curve, then the surface it ends on"),
    "surfcore.curve_planarize": (1, 0, False, "the CVs onto a plane (Lock Ends: the ends stay)",
                                 "pick one or more curves; Enter: planarize"),
    "surfcore.sort_sections": (1, 0, False, "section curves into the layers X/Y/Z_sections and "
                                "Other_sections", "pick the section curves; Enter: sort"),
    "surfcore.curve_section": (1, 0, False, "cut, split or slice curves where they cross a curve, a surface "
                                "or the construction plane", "pick the curves (Trim: on the part to keep), "
                                "then the curve or surface to section with; Enter: run"),
    "surfcore.curve_trim": (None, 2, False, "cut a curve where other curves, surfaces or the construction plane cross it, "
                                         "keep the picked part",
                            "pick the curves to trim (on the part to keep), Ctrl+click the cutting curves or "
                            "surfaces (without Ctrl: the first pick is trimmed by the others; none: the "
                            "construction plane); Enter: trim"),
    "surfcore.curve_fit": (1, 0, True, "a smooth curve along each picked curve (or through mesh vertices)",
                           "pick a curve, or a surface edge with Pick > Edge; then click the next one (several at once: pick them before the tool)"),
    "surfcore.curve_reverse": (1, 0, False, "reverse the direction", "pick one or more curves"),
    "surfcore.curve_join": (2, 0, False, "join curves end to end", "pick the curves to join"),
    "surfcore.curve_attach": (2, 0, False, "attach curves end to end", "pick the curves to attach"),
    "surfcore.break_inflections": (1, 0, False, "split curves where their bending changes side", "pick one or more curves"),
    "surfcore.curve_break": (1, 0, False, "split a curve in two (where a second picked curve crosses, if any)",
                             "pick the curve (and a crossing curve)"),
    "surfcore.curve_insert": (1, 0, False, "one more CV, same shape", "pick one or more curves"),
    "surfcore.curve_align": (2, 0, True, "the first curve's end meets the second (the master) with G0 to G3",
                             "pick the curve to change near its end, then the master"),
    "surfcore.curve_extend": (1, 0, False, "continue the curve at an end", "pick one or more curves"),
    "surfcore.curve_smooth": (1, 0, False, "relax the inner CVs", "pick one or more curves"),
    "surfcore.curve_close": (1, 0, False, "make the curve meet itself", "pick one or more curves"),
    # Surfaces
    "surfcore.symmetric_fillet": (0, 1, False, "a fillet against the mirror image across the symmetry plane",
                                  "pick the surface(s) running into the symmetry plane; Enter: build"),
    "surfcore.set_planar": (1, 0, False, "a trimmed plane bounded by closed planar curves",
                            "pick the boundary curves (outer and holes), or surface edges with Pick > Edge"),
    "surfcore.revolve": (1, 0, False, "the curve turned about an axis through its pivot", "pick the profile curve(s)"),
    "surfcore.skin": (2, 0, False, "surfaces through curves", "pick two curves for each surface (or surface edges with Pick > Edge); several at once with a box: one surface through all"),
    "surfcore.rail": (2, 0, False, "generation curve(s) swept along one or two rails",
                      "pick the generation curve, then one or two rails (curves, or surface edges with Pick > Edge)"),
    "surfcore.extrude": (1, 0, False, "the curve moved along a direction (Along Path: swept along the curve picked "
                                      "last)", "pick one or more curves (Along Path: the profiles, then the path)"),
    "surfcore.profile": (2, 0, False, "profile curve(s) swept along a chain of path curves",
                         "pick the profile curve(s), then the path curve(s)"),
    "surfcore.square": (4, 0, True, "a surface from four boundary curves", "pick the four boundary curves (or surface edges with Pick > Edge)"),
    "surfcore.multi_blend": (None, 3, False, "surfaces filling a hole (2 or more sides), tangent to the surfaces around it",
                             "pick the surfaces around the hole (3 or more), or its edges (2 or more: Pick > Edge, curves on surface, curves); "
                             "Enter"),
    "surfcore.fill_surface": (None, 1, False, "one smooth surface filling a hole, with G0, G1 or G2 at every edge",
                              "pick the edges round the hole (Pick > Edge; one trim edge brings its whole loop), curves inside it as guides; Enter"),
    "surfcore.profile_blend": (1, 2, False, "a blend between two surfaces shaped by profile curves",
                               "pick the two surfaces (or their edges with Pick > Edge) and one or more profile curves"),
    "surfcore.symmetric_fillet_line": (1, 1, False, "a fillet along a tangent line on one surface, matching a second surface",
                                       "pick the tangent line (curve on surface, or a surface edge with Pick > Edge) and the second surface"),
    "surfcore.panel_gap": (1, 0, False, "a gap along a curve on a surface, with fillets and flanges on both sides",
                           "pick the curve on the surface (and the surface)"),
    "surfcore.bridge_fillet": (0, 3, True, "a round tangent to three surfaces (its radius follows from them)",
                               "pick the first wall, the top, then the other wall"),
    "surfcore.blend_surface": (0, 2, True, "a blend between the closest edges of two surfaces", "pick the two surfaces (or two edges with Pick > Edge)"),
    "surfcore.flange": (1, 1, True, "a flange (with fillet) leaving a curve on a surface",
                        "pick the curve on the surface, then the surface"),
    "surfcore.accelerated_surface": (1, 0, False, "a surface leaving a curve on a surface (tangent / curvature "
                                                  "continuous), out to a length across it and a height above it",
                                     "pick the curve(s) on surface, or surface edges with Pick > Edge"),
    "surfcore.fillet_flange": (1, 0, False, "a fillet leaving a curve on a surface, turning over the sweep angle, "
                                            "then a straight flange (two surfaces)",
                               "pick the curve(s) on surface, or surface edges with Pick > Edge"),
    "surfcore.tube_flange": (1, 1, True, "a circular section around a curve on a surface, then a flange",
                             "pick the curve on the surface, then the surface (or surface edges with Pick > Edge)"),
    "surfcore.tube": (1, 0, False, "a tube (or groove) along a curve on a surface, with offset curves on the surface "
                                   "or the gap trimmed out", "pick the curve(s) on surface (and the surface)"),
    "surfcore.stitch_seam": (1, 0, False, "seams rolling into a curve on a surface, with bulges, grooves and "
                                          "stitches; the surface under the seam trimmed away",
                             "pick the curve(s) on surface (and neighbouring surfaces the strip reaches: Add Primary)"),
    "surfcore.draft": (1, 0, False, "a surface leaving curves or surface edges at a draft angle",
                       "pick curves, or surface edges with Pick > Edge"),
    "surfcore.ball_corner": (0, 4, True, "one surface in the corner of three fillets, its 4th edge on the primary "
                                         "surface, tangent to all; the fillets and the primary trimmed",
                             "pick the three fillets that meet in the corner, then the primary surface"),
    "surfcore.corner_blend": (0, 4, True, "one surface where three blends run into each other in a corner, its 4th "
                                          "edge on the base surface; the blends trimmed",
                              "pick the three blend surfaces, then the base surface (or four blend surfaces)"),
    "surfcore.corner_fill": (0, 3, True, "fill the hole between three blend surfaces", "pick the three blends"),
    "surfcore.surface_offset": (0, 1, False, "a surface at a distance along the normals", "pick one or more surfaces"),
    "surfcore.variable_offset": (0, 1, False, "an offset with its own distance at each corner", "pick one or more surfaces"),
    "surfcore.check": (0, 2, True, "gap, angle and curvature difference where two surfaces meet", "pick the two surfaces"),
    "surfcore.surface_checker": (0, 1, True, "a finished part checked against the limits of a phase", "click a surface of the part"),
    # Surface Edit
    "surfcore.project": (1, 1, False, "curves on surface by projection", "pick the curves, then the surfaces"),
    "surfcore.intersect": (0, 2, False, "curves on surface where surfaces cross",
                           "pick two or more surfaces (or surfaces and a construction plane)"),
    "surfcore.untrim": (0, 1, False, "back to the natural boundary", "pick trimmed surfaces"),
    "surfcore.shell_stitch": (0, 2, False, "group surfaces into a shell", "pick the surfaces of the shell"),
    "surfcore.planarize_hull": (0, 1, False, "every CV row made planar, its end CVs kept", "pick one or more surfaces"),
    "surfcore.surface_rebuild": (0, 1, False, "reduce spans, uniform rebuild or match knots (Rebuild Type)", "pick one or more surfaces (Match knots: the reference last)"),
    "surfcore.unify_normals": (0, 2, False, "connected surfaces facing as the first picked one", "pick the surfaces"),
    "surfcore.unify_object": (0, 1, True, "all surfaces of an object facing the same way, outside", "click one surface of the object"),
    "surfcore.reverse_visual": (0, 1, False, "show the surface from its other side (CVs, U and V stay)",
                                "pick one or more surfaces"),
    "surfcore.reverse_surface_uv": (0, 1, False, "reverse U or V, or exchange them", "pick one or more surfaces"),
    "surfcore.surface_reverse": (0, 1, False, "flip the surface normal", "pick one or more surfaces"),
    "surfcore.to_bezier": (0, 1, False, "one surface per span", "pick one or more surfaces"),
    # Object Edit (surface versions; the curve versions are listed above)
    "surfcore.surface_attach": (0, 2, True, "two surfaces that share an edge joined into one", "pick the two surfaces"),
    "surfcore.object_offset": (None, 1, False, "an offset copy with the original's degree and knots",
                               "pick curves or surfaces"),
    "surfcore.surface_detach": (0, 1, False, "split along an isoparm", "pick the surface"),
    "surfcore.surface_insert": (0, 1, False, "one more row of CVs, same shape", "pick one or more surfaces"),
    "surfcore.surface_extend": (0, 1, False, "continue the surface across an edge", "pick one or more surfaces"),
    "surfcore.surface_close": (0, 1, False, "make the surface meet itself", "pick one or more surfaces"),
    "surfcore.smooth_hull": (0, 1, False, "relax the inner CVs", "pick one or more surfaces"),
    "surfcore.mirror_display": (None, 1, False, "a live mirrored picture, no new surfaces (again: off)",
                                "pick the surfaces and curves (and a construction plane to mirror across)"),
    "surfcore.wheel_instances": (None, 1, False, "live copies round an axis, no new surfaces (again: off)",
                                 "pick the surfaces and curves (and a construction vector or point for the axis)"),
    "surfcore.make_real_surfaces": (None, 1, False, "real surfaces from Mirror Display and Wheel Instances",
                                    "pick the surfaces and curves shown with them"),
    "surfcore.duplicate_mirror": (0, 1, False, "mirrored copies across a world plane (Edit > Duplicate > Mirror)", "pick the curves or surfaces"),
    "surfcore.symmetric_modeling": (None, 1, True, "the object made symmetric in itself; its CVs then move in pairs",
                                    "pick a curve or a surface (another plane than the layer's: pick a construction plane first)"),
    "surfcore.symmetry_align": (None, 1, True, "the clicked edge onto the symmetry plane, tangent across it",
                                "pick a curve or a surface near the edge to align"),
    # Transform (arrays.py): None = any picked curves / surfaces count
    "surfcore.array_tool": (None, 1, False, "copies of the picked objects in a linear grid or in rings",
                            "pick the objects to copy"),
    "surfcore.path_array": (None, 2, False, "copies at equal distances along curves, turned with them",
                            "pick the objects to copy, then the path curve(s)"),
    "surfcore.surface_array": (None, 2, False, "copies in rows on surfaces, standing on the normal",
                               "pick the objects to copy, then the surface(s)"),
    # Evaluate / Locators
    "surfcore.deviation_map": (0, 1, False, "the distance to meshes or surfaces as a colour map on surfaces or meshes",
                               "pick the surfaces or meshes to colour, Enter (Accept); then the meshes or surfaces to measure to, Enter (Go)"),
    "surfcore.contact_analysis": (0, 1, False, "where a head (sphere) can touch the surfaces, and sharp places there",
                                  "pick the surfaces or meshes to examine"),
    "surfcore.dev_curve_curve": (2, 0, True, "min / max deviation between two curves",
                                 "pick the curve to measure from, then the other curve"),
    "surfcore.dev_curve_surface": (1, 1, True, "min / max deviation from a curve to a surface",
                                   "pick the curve, then the surface"),
    "surfcore.dev_surface_surface": (0, 2, True, "min / max deviation between two surfaces",
                                     "pick the surface to measure from, then the reference"),
    "surfcore.surface_continuity": (0, 2, False, "G0 / G1 / G2 along the edges where surfaces meet",
                                    "pick the surfaces; Enter: check"),
    "surfcore.highlights": (0, 1, False, "curves on surface along the highlight lines of lights",
                            "pick the surfaces (and a construction point, vector or plane for the light); Enter: go"),
    "surfcore.curvature_curves": (0, 1, False, "curves on surface along lines of constant curvature", "pick the surfaces; Enter: go"),
    "surfcore.contour": (0, 1, False, "curves on surface where a plane cuts surfaces",
                         "pick the surfaces (and a construction point, vector or plane for the plane); Enter: go"),
    "surfcore.horizon": (0, 1, False, "curves on surface along the horizon line seen from a point or a direction",
                         "pick the surfaces (and a construction point or vector to see them from); Enter: go"),
    "surfcore.isoangle_curves": (0, 1, False, "curves on surface where the normal makes the Angle with the Iso Angle vector",
                                 "pick the surfaces; Enter: go"),
    "surfcore.angular_deviation": (2, 0, False, "the angle between the surfaces along two edge sets, also across a gap",
                                   "pick two connected edge sets: edges (Pick > Edge) or curves on surface; Enter: check"),
    "surfcore.curve_continuity": (2, 0, False, "G0 / G1 / G2 where curve ends meet", "pick the curves; Enter: check"),
    "surfcore.gap_check": (1, 2, False, "gap and angle between the surfaces along a guide curve",
                           "pick the guide curve, then the surfaces on both sides; Enter: check"),
}
# tools that count any two picked objects (curve or surface)
ANY_TWO = {"surfcore.deviation": ("distance between two objects (max, mean)",
                                  "pick the first object, then the reference"),
           "surfcore.align": ("the first curve's end or surface's edge meets the second (the master), G0 to G3",
                              "pick the curve or surface to change (near its end), then the master (for a curve: a curve, a surface edge "
                              "or a surface)")}


# tools whose input is more than curves and surfaces by number: (enough picked?, what the tool does, what to pick); the
# test gets the numbers of picked curves, surfaces, meshes and construction points. Enter runs them (Alias' Go / Build)
ONE_PICK = {"surfcore.edit_comment", "surfcore.subdiv_align_curve", "surfcore.subdiv_align_surface"}       # of these the ones that go on with the first pick, without Enter (as Alias)
PICKS = {
    "surfcore.fit_scan": (lambda c, s, m, p: m >= 1 and (s >= 1 or p == 4), "a surface moved onto a scan, or several joined ones together",
                          "pick the surface (or several neighbours), then the scan mesh (or four construction points on the scan and the mesh)"),
    "surfcore.refit_surfaces": (lambda c, s, m, p: s >= 1 and m >= 1, "surfaces fitted to a scan again",
                                "pick the surfaces and the scan mesh"),
    "surfcore.combine_surfaces": (lambda c, s, m, p: s >= 2, "one surface from surfaces that meet edge to edge",
                                  "pick two or more surfaces"),
    "surfcore.shell_boolean": (lambda c, s, m, p: s >= 2, "shells subtracted, intersected or joined",
                               "pick a surface of each of the two shells"),
    "surfcore.mirror": (lambda c, s, m, p: c + s >= 1, "mirrored copies across a plane", "pick the surfaces and curves"),
    "surfcore.duplicate_object": (lambda c, s, m, p: c + s + m + p >= 1, "copies of the picked objects (Edit > Duplicate > Object)",
                                  "pick the objects to copy"),
    "surfcore.edit_comment": (lambda c, s, m, p: c + s + m + p >= 1, "a text kept with the picked object", "pick the object to comment"),
    "surfcore.shell_unstitch": (lambda c, s, m, p: s >= 1, "a shell taken apart into its surfaces",
                                "pick a surface of the shell"),
    "surfcore.feature_modifier": (lambda c, s, m, p: c + s >= 1, "deformed copies of the source objects placed from a source "
                                  "reference onto target references", "pick the source objects (curves, surfaces), Space; the "
                                  "source reference, Space; the target references, Space"),
    "surfcore.geometry_mapping": (lambda c, s, m, p: s >= 1 and c >= 1, "curves mapped onto a surface",
                                  "pick the surface and the curves to map onto it"),
    "surfcore.bevel": (lambda c, s, m, p: c >= 1, "a solid with bevelled edges from planar curves", "pick planar curves, or surface edges with Pick > Edge"),
    "surfcore.twist_rig": (lambda c, s, m, p: c >= 1 and c + s >= 2, "geometry twisted round an axis",
                           "pick the surfaces and curves to twist, then the axis curve"),
    "surfcore.bend_rig": (lambda c, s, m, p: c >= 1 and c + s >= 2, "geometry bent along a curve",
                          "pick the surfaces and curves to bend, then the bend curve"),
    "surfcore.conform_rig": (lambda c, s, m, p: s >= 1 and c + s >= 2, "flat geometry laid onto a surface",
                             "pick the surfaces and curves to conform, then the destination surface"),
    "surfcore.object_editor": (lambda c, s, m, p: c + s >= 1, "a curve or surface reshaped by dragging handles attached to it",
                               "click the curve or surface"),
    "surfcore.transformer_rig": (lambda c, s, m, p: c + s + m >= 1, "a rig whose modifiers change the targets",
                                 "pick the surfaces, curves and meshes to change (flexible targets)"),
    "surfcore.transformer_rig_flexible": (lambda c, s, m, p: c + s + m >= 1, "targets the rig changes", "pick surfaces, curves or meshes"),
    "surfcore.transformer_rig_rigid": (lambda c, s, m, p: c + s + m >= 1, "targets that move with the rig but keep their shape",
                                       "pick surfaces, curves or meshes"),
    "surfcore.transformer_rig_free_modifier": (lambda c, s, m, p: c + s + p >= 1, "modifiers: move them and the targets follow",
                                               "pick curves, surfaces or points (Show Pick Mask)"),
    "surfcore.transformer_rig_predefined_modifier": (lambda c, s, m, p: c + s + p >= 2, "pairs of shapes: the targets go from the first to the second",
                                                     "pick the origin, then the destination of each pair"),
    "surfcore.transformer_rig_constraint": (lambda c, s, m, p: c + s + p >= 1, "parts of the targets that must not change",
                                            "pick curves, surfaces, edges (Pick > Edge), points or isoparms (Show Pick Mask)"),
    "surfcore.transformer_rig_clamper": (lambda c, s, m, p: c + s + m + p >= 1, "regions that must not change",
                                         "click on geometry outside the region to change"),
    "surfcore.transformer_rig_remove": (lambda c, s, m, p: c + s + m + p >= 1, "parts taken out of the rig", "pick parts of the rig (edges with Pick > Edge or Show Pick Mask)"),
    "surfcore.lattice_rig": (lambda c, s, m, p: c + s >= 1, "geometry deformed by a lattice of points",
                             "pick the surfaces and curves to deform"),
    "surfcore.object_to_plane": (lambda c, s, m, p: c + s + m >= 1, "the distance of objects to a plane",
                                 "pick curves, surfaces or meshes (and a construction plane)"),
    "surfcore.curve_curvature": (lambda c, s, m, p: c >= 1, "curvature combs on curves", "pick curves"),
    "surfcore.mass_properties": (lambda c, s, m, p: c + s >= 1, "length, area, volume and centre of mass",
                                 "pick curves or surfaces"),
    "surfcore.dev_mesh_surface": (lambda c, s, m, p: m >= 1 and s >= 1, "the distance between a mesh and a surface",
                                  "pick the mesh and the surface"),
    "surfcore.nurbs_to_mesh": (lambda c, s, m, p: s >= 1, "meshes from surfaces", "pick surfaces"),
    "surfcore.mesh_smooth": (lambda c, s, m, p: m >= 1, "smoothed meshes", "pick one or more meshes"),
    "surfcore.mesh_reduce": (lambda c, s, m, p: m >= 1, "meshes with fewer triangles", "pick one or more meshes"),
    "surfcore.mesh_hole_fill": (lambda c, s, m, p: m >= 1, "holes of a mesh filled", "pick one or more meshes"),
    "surfcore.mesh_repair": (lambda c, s, m, p: m >= 1, "bad triangles and touching vertices cleaned up", "pick one or more meshes"),
    "surfcore.mesh_offset": (lambda c, s, m, p: m >= 1, "meshes at a distance", "pick one or more meshes"),
    "surfcore.mesh_stitch": (lambda c, s, m, p: m >= 1, "borders of meshes welded", "pick one or more meshes"),
    "surfcore.mesh_reverse": (lambda c, s, m, p: m >= 1, "the direction of meshes turned round", "pick one or more meshes"),
    "surfcore.mesh_boundaries": (lambda c, s, m, p: m >= 1, "curves along the borders of meshes", "pick one or more meshes"),
    "surfcore.mesh_weld_vertices": (lambda c, s, m, p: m >= 1, "vertices of a mesh at one place joined", "pick one or more meshes"),
    "surfcore.surface_from_subdiv": (lambda c, s, m, p: m >= 1, "NURBS surfaces from a subdivision mesh",
                                     "pick one or more meshes (or select faces in Edit Mode first)"),
    "surfcore.nurbs_to_subdiv": (lambda c, s, m, p: s >= 1, "a subdivision cage with the surfaces as its limit surface", "pick one or more surfaces"),
    "surfcore.subdiv_settle": (lambda c, s, m, p: m >= 1, "a part of a subdivision mesh as NURBS surfaces, the rest stays subdivision",
                               "select the faces in Edit Mode first, or pick the mesh to settle all of it"),
    "surfcore.subdiv_take_back": (lambda c, s, m, p: s + m >= 1, "a settled area as subdivision again",
                                  "pick a surface of the area, or the mesh (or select faces in Edit Mode first)"),
    "surfcore.subdiv_align_curve": (lambda c, s, m, p: m >= 1 and c >= 1, "the border of a subdivision mesh laid along a curve",
                                    "pick the mesh (its border edges in Edit Mode first, or the side next to the curve), then the curve"),
    "surfcore.subdiv_align_surface": (lambda c, s, m, p: m >= 1 and c + s >= 1, "the border of a subdivision mesh joined to a surface's edge",
                                      "pick the mesh (its border edges in Edit Mode first, or the side next to the surface), then the surface "
                                      "(or its edge: Pick > Edge)"),
    "surfcore.subdiv_to_mesh": (lambda c, s, m, p: m >= 1, "meshes from subdivision objects", "pick one or more meshes"),
    "surfcore.mesh_project_curve": (lambda c, s, m, p: c >= 1 and m >= 1, "curves projected onto a mesh along the view or a vector",
                                    "pick the curves or surface edges, the mesh and, if wanted, a vector"),
    "surfcore.mesh_project_normal": (lambda c, s, m, p: c >= 1 and m >= 1, "curves projected square onto meshes", "pick the curves and the meshes"),
    "surfcore.mesh_cut": (lambda c, s, m, p: c >= 1 and m >= 1, "a mesh cut along curves", "pick the mesh and the curves on it"),
    "surfcore.mesh_collar": (lambda c, s, m, p: m >= 1, "a surface along a mesh's border or a curve on it",
                             "pick the mesh, then click two points on a border or a curve on it (or pick whole curves, then the mesh)"),
    "surfcore.mesh_theoretical": (lambda c, s, m, p: m >= 1, "the theoretical edge of a rounded mesh",
                                  "pick the mesh, then click points along the rounded edge (or pick a curve along it, then the mesh)"),
    "surfcore.mesh_edge_reconstruct": (lambda c, s, m, p: c >= 1 and m >= 1, "the sharp edge of a rounded mesh as surfaces",
                                       "pick a curve along the rounded edge and the mesh"),
    "surfcore.cloud_to_mesh": (lambda c, s, m, p: m >= 1, "meshes from point clouds", "pick point clouds"),
    "surfcore.mesh_intersect": (lambda c, s, m, p: m >= 1 and m + s >= 2, "curves where meshes cross",
                                "pick two meshes, or meshes and surfaces"),
    "surfcore.mesh_positioning": (lambda c, s, m, p: m >= 1 and m + s >= 2, "a scan moved onto a mesh or surface",
                                  "pick the scanned mesh, then the destination meshes or surfaces"),
    "surfcore.disp_map_to_mesh": (lambda c, s, m, p: s >= 1, "meshes from displaced surfaces",
                                  "pick surfaces with a displacement map"),
}


def _enough(op, context):
    """PICKS' test on what is picked."""
    c, s = picked_counts(context)
    if op in EDGE_TOOLS:
        from .edges import picked
        c += len(picked(context.scene))
    m = p = 0
    for o in context.selected_objects:
        if o.get("sc_display") or any(k in o for k in ("sc_surface", "sc_curve")):
            continue
        m += o.type in {'MESH', 'POINTCLOUD'}
        p += o.get("sc_construction") == "POINT"
    return PICKS[op][0](c, s, m, p)


def picked_counts(context):
    from . import is_surface
    from .curves import is_sc_curve
    c = s = 0
    for o in context.selected_objects:
        if o.get("sc_display"):
            continue
        if is_surface(o):
            s += 1
        elif is_sc_curve(o):
            c += 1
    return c, s


def need_of(op):
    if op in NEEDS:
        return NEEDS[op]
    if op in ANY_TWO:
        what, pick = ANY_TWO[op]
        return (None, 2, True, what, pick)
    if op in PICKS:
        return (None, 1, op in ONE_PICK) + PICKS[op][1:]
    return None


EDGE_TOOLS = {"surfcore.draft", "surfcore.multi_blend", "surfcore.fill_surface", "surfcore.rail", "surfcore.curve_duplicate", "surfcore.square",
              "surfcore.mesh_project_curve", "surfcore.mesh_project_normal", "surfcore.skin", "surfcore.angular_deviation",
              "surfcore.fillet_flange", "surfcore.tube_flange", "surfcore.subdiv_align_surface",
              "surfcore.accelerated_surface", "surfcore.symmetric_fillet_line", "surfcore.set_planar", "surfcore.bevel", "surfcore.curve_fit",
              "surfcore.transformer_rig_constraint", "surfcore.transformer_rig_remove"}          # tools that also take picked surface edges as curves
EDGE_SIDES = {"surfcore.blend_surface", "surfcore.profile_blend"}       # tools that take a picked edge for its surface


def input_counts(op, context):
    """picked_counts with the picked edges, for the tools that take them."""
    c, s = picked_counts(context)
    if op in EDGE_TOOLS or op in EDGE_SIDES and s < 2:
        from .edges import picked
        n = len(picked(context.scene))
        if op == "surfcore.tube_flange":        # (an edge brings its surface)
            return c + n, s + n
        return (c + n, s) if op in EDGE_TOOLS else (c, s + n)
    return c, s


def _edge_masters(context):
    """Align with one curve picked: the surface edges picked with it (as its master)."""
    from .curveedit import picked_curves
    from .trimedge import picked_with
    cs = picked_curves(context)
    return len(picked_with(context, cs)[0]) if len(cs) == 1 and "sc_cos" not in cs[0] else 0


def satisfied(op, context):
    n = need_of(op)
    if n is None:
        return True, True
    if op == "surfcore.object_editor":     # Alias: it starts on the click on the curve or surface
        c, s = input_counts(op, context)
        return c + s >= 1, c + s == 1
    if op in PICKS:
        return _enough(op, context), op in ONE_PICK
    if op == "surfcore.surface_checker":
        try:                                   # Check Visible / All: nothing to pick
            if context.window_manager.operator_properties_last(op).scope in {"VISIBLE", "ALL"}:
                return True, True
        except (AttributeError, RuntimeError, TypeError):
            pass
    c, s = input_counts(op, context)
    if n[0] is None:                       # any two objects
        total = c + s + (_edge_masters(context) if op == "surfcore.align" and (c, s) == (1, 0) else 0)
        if op == "surfcore.multi_blend" and c == 2 and not s:
            return True, False                 # a hole with two sides: its two edges
        if op == "surfcore.curve_trim" and total == 1 and c == 1:
            try:                               # Trim Type Range: one curve is all it takes
                if context.window_manager.operator_properties_last(op).trim_type == "RANGE":
                    return True, True
            except (AttributeError, RuntimeError, TypeError):
                pass
            from .evaluate import cplane       # one curve: the construction plane cuts it
            return cplane(context.scene) is not None, False
        return total >= n[1], total == n[1]
    if op == "surfcore.curve_attach" and c == 1 and not s:
        try:                                   # Chain Select: one curve is all it takes (its chain is attached)
            if context.window_manager.operator_properties_last(op).chain_select:
                return True, False
        except (AttributeError, RuntimeError, TypeError):
            pass
    if op == "surfcore.intersect" and s == 1 and any(o.get("sc_construction") == "PLANE"
                                                     for o in context.selected_objects):
        return True, False                 # a surface and a construction plane
    ok = c >= n[0] and s >= n[1]
    return ok, ok and c == n[0] and s == n[1]


def prompt_text(label, op, context):
    n = need_of(op)
    if op == "surfcore.align" and waiting["tool"] == op:
        from .autoalign import prompt
        text = prompt(context)
        if text:
            return text
    if n is None:
        return label
    c, s = input_counts(op, context)
    if op in PICKS:
        have = "Enter/Space: run" if _enough(op, context) else f"{len([o for o in context.selected_objects if not o.get('sc_display')])} picked"
        from .rigmask import note
        return f"{label}: {n[3]}.   ► {n[4][0].upper() + n[4][1:]} ({have}){note(op)}   Esc: cancel"
    if n[0] is None:
        have = f"{c + s} picked"
    else:
        parts = []
        if n[0]:
            parts.append(f"{c} of {n[0]}{'' if n[2] else '+'} curve{'s' if n[0] != 1 else ''}")
        if n[1]:
            parts.append(f"{s} of {n[1]}{'' if n[2] else '+'} surface{'s' if n[1] != 1 else ''}")
        have = ", ".join(parts) + " picked"
    go = "" if n[2] else "   Enter/Space: run"
    return f"{label}: {n[3]}.   ► {n[4][0].upper() + n[4][1:]} ({have}){go}   Esc: cancel"


def set_status(context, text):
    ws = getattr(context, "workspace", None) or context.window.workspace
    try:
        ws.status_text_set(text)
    except (AttributeError, RuntimeError):
        pass
    _shown["text"] = None if text is None else "palette"


_session = {"id": 0}
waiting = {"tool": None}     # bl_idname of the tool waiting for picks (None when none waits)
ctrl_picked = set()          # names picked with Ctrl+click while the current tool waits (Curve & COS Trim:
                             # the cutters, as Alias' Ctrl-picked intersecting objects)


# ---------------------------------------------------------------------------- one tool at a time, as in Alias
# Choosing a tool (palette, marking menu, option box, Pick > Nothing ...) ends the tool that is still running:
# its waiting for picks, its step in the view (Mesh Subset's triangle picking, Trim's regions ...), its
# manipulators. Tools that run modally register themselves with `running`; `new_tool` stops them at once
# (their modal then sees `stopped` and returns without touching the status bar the new tool has written).

_running = []                # (operator, stop(context)) of the modal tools running now
_internal = [0]              # > 0: an operator started by a tool itself (a step's own operator), not a new tool


def running(op, stop):
    """The modal tool op runs until Esc or until another tool is chosen; stop(context) then ends it (overlays,
    status, temporary objects). Call in its invoke, after the start."""
    _running.append((op, stop))


def stopped(op):
    """True when another tool was chosen since op started and its stop has run: its modal returns {'CANCELLED'}
    at once (without clearing the status bar, which is the new tool's now)."""
    return getattr(op, "_sc_stopped", False)


class internal:
    """with internal(): operators started inside it belong to the running tool (not a new tool)."""

    def __enter__(self):
        _internal[0] += 1

    def __exit__(self, *exc):
        _internal[0] -= 1
        return False


def new_tool(context):
    """A tool was chosen: the running ones end, as in Alias (one active tool)."""
    _session["id"] += 1
    _keep_options(context)
    waiting["tool"] = None
    ctrl_picked.clear()
    stops, _running[:] = list(_running), []
    live = set()                            # the modal operators running now (the others ended by themselves)
    for win in context.window_manager.windows:
        live |= {m.as_pointer() for m in win.modal_operators}
    for op, stop in reversed(stops):
        try:
            if op.as_pointer() not in live:
                continue
            op._sc_stopped = True
            stop(context)
        except ReferenceError:              # the operator is gone already
            pass
        except Exception as e:              # noqa: BLE001  (one tool's cleanup must not keep the next from starting)
            print(f"Surfcore: ending {getattr(type(op), 'bl_idname', op)}: {e}")
    try:
        from .curves import finish
        finish(context)                     # a curve being drawn ends, as with use_tool
    except Exception as e:                  # noqa: BLE001
        print(f"Surfcore: ending the curve tool: {e}")
    set_status(context, None)
    for win in context.window_manager.windows:      # the views and the floating options window (a step's control)
        for area in win.screen.areas:
            area.tag_redraw()


NOT_TOOLS = {"surfcore.toggle_cplane", "surfcore.visual_clip", "surfcore.mirror_display",   # display switches
             "surfcore.set_nonproportional", "surfcore.toggle_nonproportional",             # (the view a waiting tool's inputs are picked in)
             "surfcore.histviz_graph",      # (a window; chosen again it closes)
             "surfcore.shader_library", "surfcore.shader_editor", "surfcore.variants",      # (windows too)
             "surfcore.transformer_rig_pick_mask", "surfcore.transformer_rig_pick_mask_set"}                                      # (what the waiting tool picks)


def starts_tool(cls):
    """Make a palette / marking menu operator end the running tool when the user starts it (not when the options
    window re-runs it, nor when a tool starts it itself inside `internal`). Applied after registration: a class
    with an invoke gets it wrapped, one without has its execute wrapped (Blender decides at registration whether
    an operator has an invoke, so none can be added now)."""
    if cls.__dict__.get("_sc_starts_tool"):
        return
    from . import repeattool
    if hasattr(cls, "invoke"):
        orig = cls.invoke

        def invoke(self, context, event):
            if not _internal[0]:
                new_tool(context)
                repeattool.note(self)
            return orig(self, context, event)
        invoke.__doc__ = orig.__doc__
        cls.invoke = invoke
    else:
        orig = cls.execute

        def execute(self, context):
            if not _internal[0] and self.options.is_invoke and not self.options.is_repeat:
                new_tool(context)
                repeattool.note(self)
            return orig(self, context)
        execute.__doc__ = orig.__doc__
        cls.execute = execute
    if "modal" in cls.__dict__ and cls.bl_idname in repeattool.table():       # a tool with its own step in the view: done, its picks are old ones
        step = cls.modal

        def modal(self, context, event):
            r = step(self, context, event)
            if 'FINISHED' in r:
                from .surftools import note_new
                note_new()
            return r
        cls.modal = modal
    cls._sc_starts_tool = True


def hook_tools():
    """starts_tool for every operator of the palette and the marking menus (after all classes are registered)."""
    from . import mmenus, palette
    ops = set()

    def walk(x):
        if isinstance(x, str):
            if x.startswith("surfcore.") and x.count(".") == 1:
                ops.add(x)
        elif isinstance(x, dict):
            for k, v in x.items():
                walk(k)
                walk(v)
        elif isinstance(x, (list, tuple, set, frozenset)):
            for v in x:
                walk(v)
    for mod in (palette, mmenus):
        for k, v in vars(mod).items():
            if k.isupper():
                walk(v)
    # the Pick palette's modes and selection helpers pick a waiting tool's inputs (Pick > Edge for Duplicate Curve,
    # Square ...): they keep the tool; Pick > Nothing ends it (as Alias), and so do the tools there (Edit Point ...)
    picking = {e[1] for e in palette.PICK if len(e) > 1} - {"surfcore.pick_nothing", palette.TOOL}
    n = 0
    for idn in sorted(ops - NOT_TOOLS - picking):
        mod, fn = idn.split(".")
        try:
            rna = getattr(getattr(bpy.ops, mod), fn).get_rna_type()
        except (AttributeError, KeyError):
            continue                        # a workspace tool's id, not an operator
        cls = getattr(bpy.types, rna.identifier, None)
        if cls is not None and (hasattr(cls, "execute") or hasattr(cls, "invoke")):
            starts_tool(cls)
            n += 1
    return n


class SURFCORE_OT_palette_tool(bpy.types.Operator):
    """Run a palette tool the Alias way: show what it needs at the bottom, wait for the picks"""
    bl_idname = "surfcore.palette_tool"
    bl_label = "Palette Tool"

    label: bpy.props.StringProperty()
    op: bpy.props.StringProperty()
    props: bpy.props.StringProperty(default="{}")

    @classmethod
    def description(cls, context, properties):
        op = properties.op
        try:
            mod, fn = op.split(".")
            doc = getattr(getattr(bpy.ops, mod), fn).get_rna_type().description
        except (AttributeError, ValueError):
            doc = ""
        n = need_of(op)
        need = f"\n\nInput: {n[4]}." if n else ""
        from .tips import named
        return named(properties.label, doc) + need

    def _target(self, context):
        if self.op == "surfcore.alias_dispatch":
            from .palette import OBJECT_EDIT, _picked_kind
            kind = _picked_kind(context) or "SURFACE"
            name = json.loads(self.props).get("name")
            for e in OBJECT_EDIT:
                if e[0] == name and isinstance(e[1], dict) and e[1].get(kind):
                    return e[1][kind]
            return None
        return self.op, json.loads(self.props)

    def _prompt(self, context, op):
        if self.op == "surfcore.alias_dispatch":
            from .palette import _picked_kind
            if _picked_kind(context) is None:
                return f"{self.label}:   ► Pick curves or surfaces   Esc: cancel"
        return prompt_text(self.label, op, context)

    def _run(self, context):
        set_status(context, None)
        t = self._target(context)
        if t is None:
            self.report({'INFO'}, f"{self.label}: not available for this pick yet")
            return {'CANCELLED'}
        op, props = t
        mod, fn = op.split(".")
        try:                                      # (True: the last operation, with an undo step and its options window)
            getattr(getattr(bpy.ops, mod), fn)('INVOKE_DEFAULT', True, **props)
        except RuntimeError as e:
            self.report({'WARNING'}, str(e).splitlines()[-1])
            return {'CANCELLED'}
        return {'FINISHED'}

    def invoke(self, context, event):
        new_tool(context)                         # a palette button: the running tool ends (Alias)
        if self.op == "surfcore.alias_dispatch":
            from .repeattool import note_entry
            note_entry(self.label)
        t = self._target(context)
        op = t[0] if t else self.op
        self.real_op = op
        ok, _exact = satisfied(op, context)
        if ok:                                    # the right objects are already picked
            return self._run(context)
        _session["id"] += 1
        self.sid = _session["id"]
        set_status(context, self._prompt(context, op))
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        if self.sid != _session["id"]:            # another palette tool was chosen
            return {'CANCELLED'}
        if event.type == 'ESC' and event.value == 'PRESS':
            set_status(context, None)
            return {'CANCELLED'}
        if ctrl_click_adds(context, event):
            set_status(context, self._prompt(context, self.real_op))
            return {'RUNNING_MODAL'}
        t = self._target(context)
        op = t[0] if t else self.real_op
        ok, exact = satisfied(op, context)
        if event.type in {'RET', 'NUMPAD_ENTER', 'SPACE'} and event.value == 'PRESS':
            if ok:
                return self._run(context)
            self.report({'INFO'}, self._prompt(context, op).split("   Esc")[0])
            return {'RUNNING_MODAL'}
        n = need_of(op)
        released = event.value == 'RELEASE' or (_box_pick[0] and event.type == 'MOUSEMOVE')
        if released and _box_pick[0]:
            _box_done(context)
        if ok and exact and n is not None and n[2] and released:
            return self._run(context)            # fixed number reached: go on, as Alias does
        set_status(context, self._prompt(context, op))
        return {'PASS_THROUGH'}


# ---------------------------------------------------------------------------- the tools themselves wait for picks

_box_pick = [False, set()]   # a box pick ran (it eats the mouse release, so the next mouse move counts as it),
                             # and what was picked before it


def _box_done(context):
    """After a box pick: what it added counts as the latest picks (pick order, e.g. Align's master)."""
    _box_pick[0] = False
    from .rigmask import allows
    out = [o for o in context.selected_objects if o.name not in _box_pick[1]
           and not allows(o.parent if o.get("sc_display") and o.parent is not None else o)]
    if out:                                         # Transformer Rig's Show Pick Mask leaves these types out
        from . import remember_selection
        for o in out:
            o.select_set(False)
        remember_selection(context.view_layer)
    new = [o for o in context.selected_objects if o.name not in _box_pick[1] and not o.get("sc_display")]
    if new:
        from .surftools import note_picked
        note_picked(new)
        act = context.view_layer.objects.active
        if act is None or not act.select_get():         # (Blender's box leaves it as it was; tools take it as the last pick)
            context.view_layer.objects.active = new[-1]


_UI_REGIONS = {'UI', 'TOOLS', 'HEADER', 'TOOL_HEADER', 'HUD', 'ASSET_SHELF', 'ASSET_SHELF_HEADER', 'FOOTER'}


covered = []                 # functions (region, x, y): a window drawn over the view lies there (histgraph.covers)


def _viewport_at(context, event):
    """(window, area, region) of the 3D viewport under the mouse, or None when the mouse is over
    something else (also the sidebar, toolbar, headers and the windows drawn over the viewport)."""
    win = context.window
    for area in win.screen.areas:
        if area.type != 'VIEW_3D':
            continue
        if not (area.x <= event.mouse_x < area.x + area.width and area.y <= event.mouse_y < area.y + area.height):
            continue
        for r in area.regions:
            if r.type in _UI_REGIONS and r.width > 1 and r.height > 1 and                     r.x <= event.mouse_x < r.x + r.width and r.y <= event.mouse_y < r.y + r.height:
                return None
        for region in area.regions:
            if region.type == 'WINDOW' and region.x <= event.mouse_x < region.x + region.width                     and region.y <= event.mouse_y < region.y + region.height:
                if any(f(region, event.mouse_x - region.x, event.mouse_y - region.y) for f in covered):
                    return None
                return win, area, region
    return None



def view_under_mouse(context, event):
    """((region, region_3d), mouse in that region) of the 3D viewport under the mouse, or None. Modal tools use it
    instead of context.region: started from a palette button, their context region is the sidebar."""
    vp = _viewport_at(context, event)
    if vp is None:
        return None
    _win, _area, region = vp
    return (region, region.data), (event.mouse_x - region.x, event.mouse_y - region.y)      # (Four Panes: each has its own view)


def sidebar_width(area, region):
    """How much of a view the sidebar takes at its right (of the Four Panes only those it lies over)."""
    sp, out = area.spaces.active, 0
    for r in area.regions:
        if r.type == 'UI' and r.width > 1 and sp.show_region_ui and not (getattr(sp, "region_quadviews", None) and r.x >= region.x + region.width):
            out += r.width
    return out


def drag_pane(drag, region):
    """The window region a drag goes on in: the one it began in, also when the mouse runs on into another of the Four Panes or another view
    (drag: the dict a tool keeps about it)."""
    return drag.setdefault("pane", region)


def _keep_extra_drop(name):
    from .surftools import _keep_extra
    _keep_extra.pop(name, None)


def _redraw_views(context):
    for win in context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


def ctrl_click_adds(context, event):
    """While a tool waits for picks, clicks pick its inputs the Alias way, whatever Blender tool is
    active: a click (or Ctrl+click) on an object adds it as the next input, Shift+click toggles it,
    a click on empty space keeps the picks, and a box drag adds what it touches. True when the
    event was used (the caller then consumes it)."""
    if event.type != 'LEFTMOUSE' or event.alt or context.mode != 'OBJECT':
        return False
    if event.value not in {'PRESS', 'CLICK', 'CLICK_DRAG'}:
        return False
    at = _viewport_at(context, event)
    if at is None:
        return False
    win, area, region = at
    if event.value == 'CLICK_DRAG':                 # box pick: add (Blender's box would replace the picks)
        with context.temp_override(window=win, area=area, region=region):
            try:
                _box_pick[1] = {o.name for o in context.selected_objects}
                if context.scene.surfcore_pick_mode == "EDGE":
                    with internal():                # (every edge it touches, as Alias 2027.1)
                        bpy.ops.surfcore.edge_box('INVOKE_DEFAULT', remove=event.shift)
                else:
                    bpy.ops.view3d.select_box('INVOKE_DEFAULT', mode='SUB' if event.shift else 'ADD')
                _box_pick[0] = True
            except RuntimeError:
                return False
        return True
    if event.value == 'CLICK':
        return True                                 # the pick happened on PRESS; no Blender click (it would replace)
    from .picking import apply_pick, pick_object_at
    mouse = (event.mouse_x - region.x, event.mouse_y - region.y)
    if context.scene.surfcore_pick_mode == "EDGE":
        from .edges import edge_at, edge_key, note_place, picked, set_picked
        with context.temp_override(window=win, area=area, region=region):
            e = edge_at(bpy.context, mouse)
        cur = picked(context.scene)
        if e is not None:
            if waiting["tool"] == "surfcore.align":     # (the Attach Point)
                with context.temp_override(window=win, area=area, region=region):
                    note_place(bpy.context, e, mouse)
            if e not in cur:
                set_picked(context.scene, cur + [e])
            elif event.shift:
                set_picked(context.scene, [x for x in cur if x != e])
            else:                                       # (left from an earlier tool: picked again)
                from .surftools import NEW, _pick_order, note_keys
                if edge_key(e) not in _pick_order[_pick_order.index(NEW) + 1 if NEW in _pick_order else 0:]:
                    note_keys([edge_key(e)])
            return True
        return False                                # empty space: let a box drag start
    with context.temp_override(window=win, area=area, region=region):
        c = bpy.context
        from .rigmask import edge_under
        e = edge_under(c, mouse)                    # Transformer Rig's Show Pick Mask: isoparms and trim edges
        if e is not None:
            from .edges import picked, set_picked
            cur = picked(c.scene)
            if e not in cur:
                set_picked(c.scene, cur + [e])
            elif event.shift:
                set_picked(c.scene, [x for x in cur if x != e])
            return True
        ob = pick_object_at(c, mouse, c.scene.surfcore_pick_mode if c.scene.surfcore_pick_mode not in ("CHAIN", "BSIDE") else "OBJECT")
        if ob is None:
            return False                            # empty space: a drag starts a box; the click is swallowed above
        if event.shift and ob.select_get() and waiting["tool"] == "surfcore.curve_trim" \
                and ob.name not in ctrl_picked and not event.ctrl:
            from .surftools import toggle_keep_point          # Alias: Shift+click drops another keep indicator
            if toggle_keep_point(c, ob, mouse):
                _redraw_views(c)
                return True
            apply_pick(c, [ob], "REMOVE")
            _keep_extra_drop(ob.name)
        elif event.shift and ob.select_get():
            apply_pick(c, [ob], "REMOVE")
            ctrl_picked.discard(ob.name)
        else:
            from .surftools import note_pick_point
            note_pick_point(c, ob, mouse)               # (before the pick, see SURFCORE_OT_pick_click)
            apply_pick(c, [ob], "ADD")
            if event.ctrl:
                ctrl_picked.add(ob.name)
            else:
                ctrl_picked.discard(ob.name)
    return True


def _picked_inputs(context):
    """The picked curves and surfaces, in pick order (display meshes map to their owner)."""
    from .surftools import _pick_order
    obs = list(dict.fromkeys(o.parent if o.get("sc_display") and o.parent is not None else o for o in context.selected_objects))
    order = {n: i for i, n in enumerate(_pick_order)}
    obs.sort(key=lambda o: order.get(o.name, -1))
    act = context.view_layer.objects.active
    if act in obs:                              # the active object goes last (e.g. Align's master)
        obs.remove(act)
        obs.append(act)
    return obs


@objects_by_name()
def _repick(context, obs):
    from . import remember_selection
    from .surftools import note_picked
    for o in context.selected_objects:
        o.select_set(False)
    for o in obs:
        o.select_set(True)
        from . import display_child
        ch = display_child(o)
        if ch is not None:
            ch.select_set(True)
    note_picked(obs)
    context.view_layer.objects.active = obs[-1]
    remember_selection(context.view_layer)


def not_finite(op):
    """The names of a tool's number options that hold nan or inf (from a script or an expression typed into the field): they would make
    the geometry nan and its CVs would be lost."""
    out = []
    for p in op.properties.bl_rna.properties:
        if p.type == 'FLOAT':
            v = getattr(op, p.identifier)
            if not all(abs(x) < 1e38 for x in (v if p.is_array else (v,))):      # (Blender keeps inf as the largest float)
                out.append(p.name or p.identifier)
    return out


def _edges_again(self, context):
    """The picked edges of a tool's first run, picked again: the undo took them away like the selection (found 2026-12-25: every option
    changed after edges had been picked while the tool waited did nothing)."""
    from .edges import picked, set_picked
    from .surftools import note_keys
    kept = json.loads(self.sc_input_edges) if self.sc_input_edges else {"edges": [], "order": []}
    edges = [tuple(e) for e in kept["edges"]]
    if edges and self.sc_inputs == "[]":                # (what was selected before the tool is no input)
        for o in context.selected_objects:
            o.select_set(False)
        from . import remember_selection
        remember_selection(context.view_layer)
    if picked(context.scene) != edges:
        set_picked(context.scene, edges)
    note_keys(kept["order"])


_reruns = [0]                # how often a tool was run again with other options (its undo took the picks of a waiting tool away)


def _remember_inputs(cls):
    """The options window at the bottom left re-runs the tool after an undo, and the undo also
    restores the selection from before the picks. So the tool keeps the names of its inputs (and its edges)
    and picks them again itself when it is re-run with changed options."""
    ann = dict(cls.__dict__.get("__annotations__", {}))
    ann["sc_inputs"] = bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})
    ann["sc_input_edges"] = bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})
    cls.__annotations__ = ann
    orig = cls.execute

    def execute(self, context):
        with objects_by_name(changes=True):       # the tool's inputs, what is built from them: one name table
            return run(self, context)

    def run(self, context):
        bad = not_finite(self)
        if bad:
            self.report({'WARNING'}, f"{self.bl_label}: {', '.join(bad)}: not a finite number")
            return {'CANCELLED'}
        if context.mode != 'OBJECT':          # edit-mode tools work on the picked CVs
            return orig(self, context)
        from .surftools import note_new, ordered
        # after the options window's undo the objects' matrix_world can be stale (identity) until
        # the depsgraph runs; curves have their origin at the first CV, so world coordinates
        # read from them would be wrong
        context.view_layer.update()
        if self.sc_inputs:
            _reruns[0] += 1
            obs = [bpy.data.objects.get(n) for n in json.loads(self.sc_inputs)]
            obs = [o for o in obs if o is not None]
            if obs:
                _repick(context, obs)
            _edges_again(self, context)
        else:
            from .edges import picked
            self.sc_inputs = json.dumps([o.name for o in _picked_inputs(context)])
            edges = picked(context.scene)
            self.sc_input_edges = json.dumps({"edges": edges, "order": ordered(_pick_keys(context))}) if edges else ""
        from .shaderlib import for_new_geometry
        from .switchhist import keeps_versions
        with for_new_geometry(context, cls.bl_idname), keeps_versions(context, self):
            r = orig(self, context)
        if 'FINISHED' in r:                   # edges that stay picked are no input of the next tool beside newly picked curves
            note_new()
        return r

    execute.__doc__ = orig.__doc__
    cls.execute = execute


def prepare(cls):
    """Prepare a tool for registration: the Alias start (_prepare), then real-length defaults
    for its length options (units.real_lengths, which must wrap the final invoke/execute)."""
    from .units import real_lengths
    from . import checks, history
    return _options_box(real_lengths(_prepare(history.wrap(checks.wrap(metadata.wrap(cls))))))


# ---------------------------------------------------------------------------- option box (palette circle)

_skip_saved = {}      # (bl_idname, option) -> value, for visible SKIP_SAVE options; used once at the next start


def option_names(op_idname):
    """Names of the visible, editable options of a prepared tool (what its option box shows)."""
    try:
        mod, fn = op_idname.split(".")
        props = getattr(getattr(bpy.ops, mod), fn).get_rna_type().properties
    except (AttributeError, ValueError):
        return []
    if "sc_options_only" not in props:
        return []
    return [p.identifier for p in props
            if p.identifier not in {"rna_type", "sc_options_only"} and not p.is_hidden
            and not p.is_readonly and p.type != 'POINTER']


def _later(start):
    bpy.app.timers.register(start, first_interval=0.01)


def _options_go(self, context, idn):
    """OK in the option box: remember the values for later starts, then start the tool."""
    from . import units
    mod, fn = idn.split(".")
    props = getattr(getattr(bpy.ops, mod), fn).get_rna_type().properties
    last = context.window_manager.operator_properties_last(idn)
    lengths = getattr(type(self), "_sc_length_defaults", {})
    kw = {}
    for p in props:
        name = p.identifier
        if name in {"rna_type", "sc_options_only", "sc_inputs", "sc_input_edges"} or p.is_hidden or p.is_readonly \
                or p.type == 'POINTER':
            continue
        v = getattr(self, name)
        if p.type == 'ENUM' and p.is_enum_flag:
            v = set(v)
        elif getattr(v, "__len__", None) and not isinstance(v, str):
            v = tuple(v)
        kw[name] = v
        if name in lengths:
            units.remember_length(idn, name, v, context.scene)
        elif p.is_skip_save:
            _skip_saved[(idn, name)] = v
        elif last is not None:
            try:
                setattr(last, name, v)
            except (AttributeError, TypeError, ValueError):
                pass

    def start():
        """From a timer: started inside the box's own run, a tool with its inputs picked before got no undo step and no options window (2026-12-27)."""
        from .history import _view_override
        over = _view_override(bpy.context)
        try:
            with over if over is not None else contextlib.nullcontext():
                getattr(getattr(bpy.ops, mod), fn)('INVOKE_DEFAULT', True, **kw)
        except RuntimeError as e:
            print(f"Surfcore: {idn}:", str(e).strip().splitlines()[-1])
    _later(start)
    return {'CANCELLED'}          # the started tool is the last operation, not this box


def _options_box(cls):
    """Add the option box: started with sc_options_only (palette circle), the tool shows its options
    in a dialog first; OK stores them and starts the tool (which then waits for picks as usual)."""
    if not hasattr(cls, "execute") or not getattr(cls, "bl_idname", "").startswith("surfcore."):
        return cls
    from . import units
    ann = dict(cls.__dict__.get("__annotations__", {}))
    ann["sc_options_only"] = bpy.props.BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'})
    cls.__annotations__ = ann
    idname = cls.bl_idname
    orig_invoke = getattr(cls, "invoke", None)
    orig_execute = cls.execute

    def invoke(self, context, event):
        if self.sc_options_only:
            from .floatopts import reopen
            reopen(idname)
            units.apply_memory(self, context, idname)
            return context.window_manager.invoke_props_dialog(
                self, width=320, title=f"{self.bl_label} Options", confirm_text="Go")
        for (idn, name), v in list(_skip_saved.items()):       # a value chosen in the option box
            if idn == idname and not self.properties.is_property_set(name):
                setattr(self, name, v)
                del _skip_saved[(idn, name)]
        if idname in metadata.TOOLS:        # Create Metadata: a picked object made by this tool lends its settings
            metadata.load(self, context, idname)
        if orig_invoke is not None:
            return orig_invoke(self, context, event)
        return self.execute(context)

    def execute(self, context):
        if self.sc_options_only:
            return _options_go(self, context, idname)
        return orig_execute(self, context)

    invoke.__doc__ = getattr(orig_invoke, "__doc__", None)
    execute.__doc__ = orig_execute.__doc__
    cls.invoke = invoke
    cls.execute = execute
    return cls


def _pick_keys(context):
    """The picked inputs in pick order: object names and picked edges ("surface|edge")."""
    from .edges import edge_key, picked
    from .surftools import _pick_order
    keys = [o.name for o in _picked_inputs(context)] + [edge_key(e) for e in picked(context.scene)]
    order = {k: i for i, k in enumerate(_pick_order)}
    return sorted(keys, key=lambda k: order.get(k, -1))


def _not_itself(op, context, event, slots):
    """Change Inputs: what the tool is building cannot be its input; a click goes past it (an input curve usually lies on the
    edge of the surface that is built from it, and the click took the surface). Returns ctrl_click_adds' result."""
    import json
    from . import picking
    from .history import family
    ob = bpy.data.objects.get(json.loads(op.sc_reopen)["ob"]) if getattr(op, "sc_reopen", "") else None
    own = [o for o in (family(ob) if ob is not None else ()) if o.name not in slots]
    picking.out_of_reach.update(o.session_uid for o in own)
    try:
        used = ctrl_click_adds(context, event)
    finally:
        picking.out_of_reach.clear()
    own = [o for o in own if o.select_get()]
    if own:
        picking.apply_pick(context, own, "REMOVE")
    return used


def _past_surfaces(context, event):
    """ctrl_click_adds for a tool that takes curves only: a click goes past the surfaces (its last one often lies on the curve)."""
    from . import is_surface, picking
    if event.value != 'PRESS' or context.scene.surfcore_pick_mode == "EDGE":
        return ctrl_click_adds(context, event)
    picking.out_of_reach.update(o.session_uid for o in bpy.data.objects if is_surface(o))
    try:
        return ctrl_click_adds(context, event)
    finally:
        picking.out_of_reach.clear()


def _one_for_one(context, need, slots):
    """Change Inputs, a tool that takes a fixed number: a new pick beyond it replaces the first of its kind that was there
    (un-pick another with Shift+click to replace that one)."""
    from . import is_surface
    if need[0] is None or not need[2]:
        return
    keys = _pick_keys(context)
    for kind, most in ((lambda o: not is_surface(o), need[0]), (is_surface, need[1])):
        mine = [k for k in keys if k in bpy.data.objects and kind(bpy.data.objects[k])]
        old = [k for k in mine if k in slots]
        while len(mine) > most and old:
            k = old.pop(0)
            mine.remove(k)
            from .picking import apply_pick
            apply_pick(context, [bpy.data.objects[k]], "REMOVE")


def _in_slots(context, slots):
    """Change Inputs: each new pick takes the place of the input it replaces in the pick order (a path stays the path)."""
    from .surftools import note_keys
    now = _pick_keys(context)
    new = [k for k in now if k not in slots]
    out = []
    for k in slots:
        if k in now:
            out.append(k)
        elif new:
            out.append(new.pop(0))
    out += new
    note_keys(out)
    last = next((k for k in reversed(out) if k in bpy.data.objects), None)
    if last is not None:
        context.view_layer.objects.active = bpy.data.objects[last]


def _second_step(op, context):
    """Start a tool's second pick step when it has one (op.sc_then_pick returns its prompt; Alias asks for one more
    input after Go, e.g. Rebuild Curve > Match knots' reference curve): the objects picked so far are the first
    input, the next picked object (op.sc_second_picked accepts it) runs the tool. False: no second step."""
    then = getattr(op, "sc_then_pick", None)
    text = then(context) if then is not None else None
    if not text:
        return False
    op._sc_first = {((o.parent or o) if o.get("sc_display") else o).name for o in context.selected_objects}
    op._sc_then = text
    set_status(context, f"{op.bl_label}: {text}.   Esc: cancel")
    return True


def _drop_stale(context):
    """What an earlier run of the tool took (picked again by an undo or by its options window) is no input of the next one."""
    from .edges import edge_key, picked, set_picked
    from .picking import apply_pick
    from .surftools import NEW, _pick_order, picked_inputs
    order = {k: i for i, k in enumerate(_pick_order)}
    anew = order.get(NEW, -1)
    old = [bpy.data.objects[it[1]] for it in picked_inputs(context) if it[0] == "C" and order.get(it[1], -1) < anew]
    if old:
        apply_pick(context, old, "REMOVE")
    edges = picked(context.scene)
    keep = [e for e in edges if order.get(edge_key(e), -1) >= anew]
    if len(keep) < len(edges):
        set_picked(context.scene, keep)


def _hold_picks(op, context):
    """A tool that waits again: what an earlier run took is unpicked; its own picks are picked again after an option of that run was changed
    (the options window goes back to before the picks). Ctrl+Z takes them away."""
    from .edges import picked, set_picked
    from .picking import apply_pick
    from .surftools import note_keys
    _drop_stale(context)
    now = _pick_keys(context)
    if op._sc_reruns != _reruns[0]:
        op._sc_reruns = _reruns[0]
        obs = [bpy.data.objects[n] for n in op._sc_held if n not in now and n in bpy.data.objects and n in context.view_layer.objects]
        edges = [tuple(n.rsplit("|", 1)) for n in op._sc_held if n not in now and "|" in n and n not in bpy.data.objects]
        edges = [e for e in edges if e[0] in bpy.data.objects]
        if obs:
            apply_pick(context, obs, "ADD")
        if edges:
            set_picked(context.scene, picked(context.scene) + edges)
        if obs or edges:
            note_keys([n for n in op._sc_held if n in {o.name for o in obs} or tuple(n.rsplit("|", 1)) in edges or n in now])
            _redraw_views(context)
        now = _pick_keys(context)
    from . import is_surface
    op._sc_held = [n for n in now if n not in bpy.data.objects or not is_surface(bpy.data.objects[n])]


def _lend_options(op, context, again):
    """The options a tool that waits will run with are written where the Tool Options window shows them (as Alias' control window: open from the
    start of the tool, before the picks)."""
    waiting["again"], waiting["lent"] = again, {}
    last = context.window_manager.operator_properties_last(op.bl_idname)
    if last is None:
        return
    for p in op.properties.bl_rna.properties:
        n = p.identifier
        if n == "rna_type" or p.is_hidden or p.is_readonly or p.type in {'POINTER', 'COLLECTION'}:
            continue
        try:
            setattr(last, n, _value(op, n))
            waiting["lent"][n] = _value(last, n)
        except (AttributeError, TypeError, ValueError):
            pass


def _value(owner, name):
    v = getattr(owner, name)
    return tuple(v) if getattr(v, "__len__", None) and not isinstance(v, (str, set)) else set(v) if isinstance(v, set) else v


def _keep_options(context):
    """What was changed in the window while the tool waited, {name: value}; remembered for its next start, with or without a run."""
    from .floatopts import _idname
    from .units import remember_length
    idn, lent = waiting["tool"], waiting.get("lent")
    waiting["lent"] = None
    last = context.window_manager.operator_properties_last(idn) if idn and lent else None
    if last is None:
        return {}
    out = {n: v for n, v in ((n, _value(last, n)) for n in lent) if v != lent[n]}
    for n in set(out) & set(getattr(bpy.types.Operator.bl_rna_get_subclass_py(_idname(idn)), "_sc_length_defaults", {})):
        remember_length(idn, n, out[n], context.scene)
    return out


def _take_options(op, context):
    """What was changed in the window while the tool waited, for this run."""
    for n, v in _keep_options(context).items():
        setattr(op, n, v)


def _newest_options(op, context):
    """A tool that waits again takes the options its last run ended with (they were changed in the options window since)."""
    from .units import apply_memory
    last = context.window_manager.operator_properties_last(op.bl_idname)
    lengths = getattr(type(op), "_sc_length_defaults", {})
    for p in op.properties.bl_rna.properties:
        n = p.identifier
        if n == "rna_type" or p.is_readonly or p.type in {'POINTER', 'COLLECTION'}:
            continue
        if n in lengths:
            op.properties.property_unset(n)
        elif last is not None and not p.is_hidden and not p.is_skip_save:
            v = getattr(last, n)
            setattr(op, n, tuple(v) if getattr(v, "__len__", None) and not isinstance(v, (str, set)) else v)
    if lengths:
        apply_memory(op, context, op.bl_idname)


def _wait_again(idn):
    """Alias keeps some tools running after they built (Skin: every two clicks another surface): the tool is started again and waits,
    unless another one was chosen meanwhile. Its last run stays the last operation, with its options window."""
    sid = _session["id"]

    def start():
        if _session["id"] != sid or waiting["tool"]:
            return
        from .history import _view_override
        over = _view_override(bpy.context)
        if over is None:
            return
        mod, fn = idn.split(".")
        try:
            with over, internal():
                getattr(getattr(bpy.ops, mod), fn)('INVOKE_DEFAULT', True, sc_next=True)
        except RuntimeError as e:
            print(f"Surfcore: {idn}:", str(e).strip().splitlines()[-1])
    _later(start)


def _prepare(cls):
    """Give a tool the Alias start: show what it needs in the status bar and wait for the picks.

    The tool itself runs (not a wrapper), so Blender records it as the last operation and shows
    its options in the "Adjust Last Operation" window at the bottom left, where they can be
    changed afterwards. Call before bpy.utils.register_class(cls)."""
    idn = getattr(cls, "bl_idname", "")
    n = need_of(idn)
    if "invoke" in cls.__dict__ or "modal" in cls.__dict__:   # tools with their own start (Trim) keep it
        return cls
    if 'UNDO' in getattr(cls, "bl_options", set()) and hasattr(cls, "execute"):
        _remember_inputs(cls)                 # every tool with an options window
    if n is None:
        return cls
    doc = (cls.__doc__ or cls.bl_label or "").strip()
    cls.bl_description = f"{doc}\n\nInput: {n[4]}."
    ann = dict(cls.__dict__.get("__annotations__", {}))
    ann["sc_repick"] = bpy.props.BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'})     # Query Edit > Change Inputs
    cls.__annotations__ = ann

    edit_ok = getattr(cls, "sc_edit_mode", False)     # the tool also works on CVs / hulls picked in Edit Mode

    def poll(c, context):
        return context.mode == 'OBJECT' or (edit_ok and context.mode == 'EDIT_MESH')

    def invoke(self, context, event):
        if edit_ok and context.mode == 'EDIT_MESH':  # the CVs / hulls are picked already: no waiting
            return self.execute(context)
        ctrl_picked.clear()                     # Ctrl picks count only while this tool waits
        from .surftools import _keep_extra
        _keep_extra.clear()
        again = getattr(self, "sc_next", False)
        self._sc_took = False                   # a click or a box added an input
        self._sc_held, self._sc_reruns = [], _reruns[0]
        if hasattr(self, "sc_begin"):           # (Align: Auto Detect starts with the click)
            self.sc_begin(context)
        ok = not again and satisfied(idn, context)[0]
        self._sc_first = None
        self._sc_slots = _pick_keys(context) if self.sc_repick else None      # the inputs there are, waiting for others
        if ok and not self.sc_repick:           # the right objects are already picked
            if not _second_step(self, context):
                return self.execute(context)
        _session["id"] += 1
        self._sc_sid = _session["id"]
        waiting["tool"] = idn
        _lend_options(self, context, again)
        if self._sc_first is None:
            set_status(context, prompt_text(self.bl_label, idn, context))
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        r = _modal(self, context, event)
        if 'RUNNING_MODAL' not in r and 'PASS_THROUGH' not in r and waiting["tool"] == idn and self._sc_sid == _session["id"]:
            _keep_options(context)
            waiting["tool"] = None
            if idn.startswith("surfcore.transformer_rig"):
                from .rigmask import forget
                forget(context)
            _redraw_views(context)
        return r

    def _modal(self, context, event):
        if getattr(self, "_sc_sid", None) != _session["id"]:    # another tool was started
            return {'CANCELLED'}
        if hasattr(self, "sc_step"):            # (Align: a result is shown, the event is its own)
            r = self.sc_step(context, event)
            if r is not None:
                return r
        if event.type == 'ESC' and event.value == 'PRESS':
            set_status(context, None)
            return {'CANCELLED'}
        first = getattr(self, "_sc_first", None)
        if first is not None:                   # the second step: the next picked object completes the input
            handled = ctrl_click_adds(context, event)
            if handled:                         # the pick is made: Blender's own select must not run too
                _redraw_views(context)          # (it replaced the selection with the display child, 2026-12-13)
            if _box_pick[0] and (event.value == 'RELEASE' or event.type == 'MOUSEMOVE'):
                _box_done(context)              # a box drag adds its objects, as in the first step
            take = getattr(self, "sc_second_take", None)     # a second set (Alias: Accept, the set, Go)
            if take is None:
                for o in context.selected_objects:
                    o = (o.parent or o) if o.get("sc_display") else o
                    if o.name not in first and self.sc_second_picked(context, o):
                        set_status(context, None)
                        _take_options(self, context)
                        return self.execute(context)
            if event.type in {'RET', 'NUMPAD_ENTER', 'SPACE'} and event.value == 'PRESS':
                if take is not None:
                    obs = []
                    for o in context.selected_objects:
                        o = (o.parent or o) if o.get("sc_display") else o
                        if o.name not in first and o not in obs:
                            obs.append(o)
                    if take(context, obs):
                        set_status(context, None)
                        _take_options(self, context)
                        return self.execute(context)
                self.report({'INFO'}, f"{self.bl_label}: {self._sc_then}")
                return {'RUNNING_MODAL'}
            return {'RUNNING_MODAL'} if handled else {'PASS_THROUGH'}
        slots, click = self._sc_slots, event.type == 'LEFTMOUSE'
        pairs = slots is None and hasattr(self, "sc_pairs") and self.sc_pairs()       # (Skin: the second click builds)
        if getattr(self, "sc_next", False):
            _hold_picks(self, context)
        had = set(_pick_keys(context)) if pairs and click else ()
        if _not_itself(self, context, event, slots) if slots is not None and click else \
                _past_surfaces(context, event) if click and hasattr(self, "sc_pairs") else ctrl_click_adds(context, event):
            if slots is not None:
                _one_for_one(context, n, self._sc_slots)
            if pairs and set(_pick_keys(context)) - had:
                self._sc_took = True
            r = self.sc_clicked(context, event) if hasattr(self, "sc_clicked") else None
            if r is not None:
                return r
            set_status(context, prompt_text(self.bl_label, idn, context))
            _redraw_views(context)
            return {'RUNNING_MODAL'}
        ok, exact = satisfied(idn, context)
        if self._sc_slots is not None and set(_pick_keys(context)) == set(self._sc_slots):
            exact = False                       # still the old inputs
        released = event.value == 'RELEASE' or (_box_pick[0] and event.type == 'MOUSEMOVE')
        if released and _box_pick[0]:
            _box_done(context)
            self._sc_took = pairs
            ok, exact = satisfied(idn, context)
        both = pairs and released and self._sc_took and ok
        if released:
            self._sc_took = False
        ready = both or (event.type in {'RET', 'NUMPAD_ENTER', 'SPACE'} and event.value == 'PRESS') or \
                (n[2] and exact and released)   # fixed number picked: go on, as Alias does
        if ready:
            if not ok:
                self.report({'INFO'}, prompt_text(self.bl_label, idn, context).split("   Esc")[0])
                return {'RUNNING_MODAL'}
            if self._sc_slots is not None:
                _in_slots(context, self._sc_slots)
            if _second_step(self, context):     # Alias: after Go the tool asks for one more input
                return {'RUNNING_MODAL'}
            set_status(context, None)
            if getattr(self, "sc_next", False):
                _newest_options(self, context)
            _take_options(self, context)
            if hasattr(self, "sc_ready"):
                self.sc_ready(context)
            r = self.execute(context)
            if pairs and 'FINISHED' in r:
                _wait_again(idn)
            return r
        set_status(context, prompt_text(self.bl_label, idn, context))
        return {'PASS_THROUGH'}

    cls.poll = classmethod(poll)
    cls.invoke = invoke
    cls.modal = modal
    return cls


# ---------------------------------------------------------------------------- curve tools and pick/transform

CURVE_STEPS = {
    "LINE": ["start point", "end point"],
    "ARC3": ["start point", "a point on the arc", "end point"],
    "RECT": ["first corner", "opposite corner"],
    "KCIRC": ["centre", "a point on the circle"],
    "CIRCLE": ["centre", "a point on the circle (radius)"],
    "ELLIPSE": ["centre", "end of the major axis"],
    "ARC2": ["start point", "end point", "centre"],
    "ARCTAN": ["the curve where the arc starts", "end point"],
    "LTAN": ["start point", "the curve to touch"],
    "LPERP": ["start point", "the curve"],
    "LPAR": ["the curve to be parallel to", "start point", "end point"],
    "LANGLE": ["the curve to make the line at an angle to", "end point (the angle to the curve's tangent is set in the tool settings)"],
    "LTAN2": ["the first curve", "the second curve"],
    "OFFPT": ["the arc to make the arc concentric to", "start point of the concentric arc", "end point of the concentric arc"],
}
OPEN_ENDED = {"CV": "CV", "EP": "edit point", "POLY": "corner", "LINEARC": "corner"}
TITLES = {"CV": "New CV Curve", "EP": "New Edit Point Curve", "LINE": "Line", "POLY": "Polyline",
          "ARC3": "Arc (three Point)", "RECT": "Rectangle", "KCIRC": "Circular Arc", "CIRCLE": "Circle",
          "ELLIPSE": "Ellipse", "ARC2": "Arc (two Point)", "ARCTAN": "Arc Tangent to Curve",
          "LTAN": "Line Tangent to Curve", "LPERP": "Line Perpendicular", "LPAR": "Parallel Line",
          "LANGLE": "Line at Angle", "LTAN2": "Line Tangent From/to Curve", "OFFPT": "Concentric Arc",
          "LINEARC": "Line-arc"}
SNAP_HINT = "   Alt: grid  Ctrl: point  Ctrl+Alt: curve  Tab: type"
BSIDE_PROMPT = "Pick B-Side: click any surface of the side of a part that is to go; Ctrl+click adds, right click removes"
OTHER_TOOLS = {
    "surfcore.edit_point_tool": "Edit Point: click to pick / unpick edit points (squares; Shift+drag: a box), drag to move the picked "
                                "ones; the others stay   Alt: grid  Ctrl: point  Ctrl+Alt: curve  Tab: type",
    "surfcore.drag_keypoints_tool": "Drag Keypoints: pick and drag a keypoint (circles), or pick one and type "
                                    "its position (Tab)   Alt: grid  Ctrl: point  Ctrl+Alt: curve",
    "surfcore.sketch_tool": "New Sketch Curve: drag to draw a curve; on release it is fitted "
                            "(tool settings: degree, tolerance, maximum spans)",
    "surfcore.pick_tool": "Pick: click picks, Ctrl+click adds, drag a box; Alt+Shift+C / O: controls on / off",
    "surfcore.move_tool": "Move: drag with LMB (X) / MMB (Y) / RMB (Z); ortho views: LMB free, MMB horizontal, "
                          "RMB vertical   Alt: grid  Ctrl: point  Ctrl+Alt: curve snap  Shift while dragging: finer",
    "surfcore.rotate_tool": "Rotate: drag with LMB (X) / MMB (Y) / RMB (Z) around the pivot   Shift while dragging: finer",
    "surfcore.scale_tool": "Scale: drag left = uniform about the pivot; in an orthographic view middle = horizontal, right = vertical   Shift while dragging: finer",
    "surfcore.transform_cv_tool": "Transform CV: click CVs to pick (Shift adds), drag to transform them as the tool settings say "
                                 "(Transform, Mode, Pick Type)   Alt: grid  Ctrl: point  Ctrl+Alt: curve  Tab: type",
    "surfcore.scale_np_tool": "Non-p Scale: drag with LMB (X) / MMB (Y) / RMB (Z)   Shift while dragging: finer",
}


def _tool_kind(idname):
    from . import curves
    for name in dir(curves):
        cls = getattr(curves, name)
        if not name.startswith("SURFCORE_TL_"):
            continue
        if getattr(cls, "bl_idname", None) == idname:
            km = getattr(cls, "bl_keymap", ())
            for item in km:
                for k, v in (item[2] or {}).get("properties", []):
                    if k == "kind":
                        return v
    return {"surfcore.cv_curve_tool": "CV", "surfcore.ep_curve_tool": "EP"}.get(idname)


def curve_prompt(context, kind):
    from .curves import ADD_KEY, INPUT_KEY, build_kind, building
    ob = building(context)
    n = 0
    if ob is not None and build_kind(ob) == kind:
        n = len(ob[INPUT_KEY]) // 3
    if kind == "ADD":
        if not n:
            return "Add Points: click the curve to add CVs to"
        added = n - json.loads(ob[ADD_KEY])["n0"]
        return (f"Add Points ({ob.name}): click new CV {added + 1}, it continues the nearer end   "
                f"Enter: done   Backspace: remove last" + SNAP_HINT)
    title = TITLES.get(kind, kind)
    if kind == "LINEARC":                     # Alias: start point, then the ends of lines and arcs in turn
        what = "the start point" if n == 0 else ("the end of the line" if n % 2 else "the end of the arc")
        return (f"{title}: click {what}   Enter: finish the curve   Backspace: remove last" + SNAP_HINT)
    if kind in OPEN_ENDED:
        return (f"{title}: click {OPEN_ENDED[kind]} {n + 1}   Enter: finish the curve   "
                f"Backspace: remove last" + SNAP_HINT)
    steps = CURVE_STEPS.get(kind, [])
    if not steps:
        return title
    if n >= len(steps):
        n = 0                                  # the curve is complete: the next click starts a new one
    return f"{title}: click {steps[n]} ({n + 1} of {len(steps)})" + SNAP_HINT


def draw_typed(op, label=None):
    """The dialog of a typed input (the operator's `text`): its field takes the keys at once, as Alias' prompt line."""
    op.layout.activate_init = True
    if label:
        op.layout.prop(op, "text", text=label)
    else:
        op.layout.prop(op, "text")


_shown = {"text": None}


def _update_status():
    """Timer: the status bar follows the active Surfcore tool."""
    try:
        wm = bpy.context.window_manager
        for win in wm.windows:
            ws = win.workspace
            if _shown["text"] == "palette":       # a palette tool is waiting for picks
                continue
            tool = ws.tools.from_space_view3d_mode(bpy.context.mode if bpy.context.mode else 'OBJECT', create=False)
            idname = tool.idname if tool else ""
            seen = _shown.setdefault("tools", {})
            prev = seen.get(win.as_pointer())
            if idname != prev:
                seen[win.as_pointer()] = idname
                if prev is not None and idname == "surfcore.cons_vector_tool":
                    from . import vecman
                    vecman.finish(win.scene)                    # Alias: a start waits for a new origin
                if prev is not None and idname == "surfcore.cons_plane_tool":
                    from . import planeman
                    win.scene.surfcore_plane_mode = "VIEW"      # Alias: each start of Plane shows View again
                    planeman.finish(win.scene)                  # and waits for a new plane
                    from . import construct
                    construct.quiet_image_gizmo(bpy.context)
            text = None
            kind = _tool_kind(idname) if idname.startswith("surfcore.") else None
            if kind:
                with bpy.context.temp_override(window=win):
                    text = curve_prompt(bpy.context, kind)
            elif idname == "surfcore.pick_tool" and win.scene.surfcore_pick_mode == "BSIDE":
                text = BSIDE_PROMPT
            elif idname in OTHER_TOOLS:
                text = OTHER_TOOLS[idname]
            else:
                from . import handles
                if idname in handles.TOOL_IDS.values():
                    with bpy.context.temp_override(window=win):
                        text = handles.prompt(bpy.context, idname)
                elif idname.startswith("surfcore.loc_"):
                    from . import measure
                    with bpy.context.temp_override(window=win):
                        text = measure.prompt(bpy.context, idname)
                elif idname.startswith("surfcore.cons_"):
                    from . import construct
                    with bpy.context.temp_override(window=win):
                        text = construct.prompt(bpy.context, idname)
                elif idname == "surfcore.place_tool":
                    from . import place
                    with bpy.context.temp_override(window=win):
                        text = place.prompt(bpy.context)
                elif idname == "surfcore.ffblend_tool":
                    from . import blendedit
                    with bpy.context.temp_override(window=win):
                        text = blendedit.ff_prompt(bpy.context)
                elif idname == "surfcore.blend_edit_tool":
                    from . import blendedit
                    with bpy.context.temp_override(window=win):
                        text = blendedit.prompt(bpy.context)
                elif idname == "surfcore.cos_tool":
                    from . import cos
                    with bpy.context.temp_override(window=win):
                        text = cos.prompt(bpy.context)
            if bpy.context.mode == 'OBJECT':
                from .repeattool import hint
                with bpy.context.temp_override(window=win):
                    again = hint(bpy.context)
                text = "   ".join(t for t in (text, again) if t) or None
            if text != _shown["text"]:
                from .meshselect import STEP
                if STEP["op"] is None:         # a picking step on a mesh shows its own prompt
                    with bpy.context.temp_override(window=win):
                        ws.status_text_set(text)
                _shown["text"] = text
    except (AttributeError, ReferenceError, RuntimeError):
        pass
    return 0.25


def _draw_keep_points():
    """Curve & COS Trim while it waits: a small diamond at each keep indicator of the picked curves (the main one
    white, the Shift+click ones green)."""
    if waiting["tool"] != "surfcore.curve_trim":
        return
    try:
        import gpu
        from . import viewmath as view3d_utils
        from gpu_extras.batch import batch_for_shader
        from .surftools import _keep_extra, _pick_where
        context = bpy.context
        region, rv3d = context.region, context.region_data
        if region is None or rv3d is None:
            return
        shader = gpu.shader.from_builtin('UNIFORM_COLOR')
        gpu.state.line_width_set(2.0)
        for o in context.selected_objects:
            pts = ([(_pick_where[o.name], (1.0, 1.0, 1.0, 1.0))] if o.name in _pick_where else []) + \
                  [(q, (0.3, 0.9, 0.6, 1.0)) for q in _keep_extra.get(o.name, [])]
            for q, col in pts:
                s = view3d_utils.location_3d_to_region_2d(region, rv3d, q)
                if s is None:
                    continue
                r = 6.0
                d = [(s.x - r, s.y), (s.x, s.y + r), (s.x, s.y + r), (s.x + r, s.y), (s.x + r, s.y), (s.x, s.y - r),
                     (s.x, s.y - r), (s.x - r, s.y)]
                shader.uniform_float("color", col)
                batch_for_shader(shader, 'LINES', {"pos": d}).draw(shader)
        gpu.state.line_width_set(1.0)
    except (AttributeError, ReferenceError, RuntimeError, KeyError):
        pass


_keep_handle = [None]


def register():
    bpy.utils.register_class(SURFCORE_OT_palette_tool)
    _keep_handle[0] = bpy.types.SpaceView3D.draw_handler_add(_draw_keep_points, (), 'WINDOW', 'POST_PIXEL')
    if not bpy.app.timers.is_registered(_update_status):
        bpy.app.timers.register(_update_status, first_interval=0.5, persistent=True)


def unregister():
    from . import autoalign
    autoalign.forget()
    if _keep_handle[0] is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_keep_handle[0], 'WINDOW')
        _keep_handle[0] = None
    if bpy.app.timers.is_registered(_update_status):
        bpy.app.timers.unregister(_update_status)
    bpy.utils.unregister_class(SURFCORE_OT_palette_tool)
