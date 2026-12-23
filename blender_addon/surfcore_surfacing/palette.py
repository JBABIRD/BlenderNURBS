# SPDX-License-Identifier: GPL-3.0-or-later
"""The Surfacing sidebar laid out like Alias' tool palette.

Tabs (sub-panels) and their entries follow Alias 2027's palette (layouts/Menus.json,
"Palette" level), in Alias' order and with Alias' tool names. Tools that are not built yet
are shown greyed out in their Alias place. Object Edit entries that work on curves and on
surfaces (Attach, Detach, Insert, Extend, Close, Smooth) run the curve or the
surface version depending on what is picked, as in Alias.

Entry formats in the tables:
    ("Label", "operator.id", {props})            a button
    ("Label", None)                              not built yet (greyed)
    ("Label", {"CURVE": (op, props), "SURFACE": (op, props)})   picks the version by selection
    ("-",)                                       a separator (Alias' sub-groups)
"""
import json

import bpy

TOOL = "surfcore.use_tool"


def _t(label, tool):
    return (label, TOOL, {"tool": tool})


PICK = [
    ("Nothing", "surfcore.pick_nothing", {}),
    ("Object", "surfcore.pick_object", {}),
    ("Component", "surfcore.pick_component", {}),
    ("Template", "surfcore.pick_mode", {"mode": "TEMPLATE"}),
    ("Selection Set", "surfcore.selection_set", {}),
    ("Pick Reference", "surfcore.pick_reference", {}),
    ("-",),
    _t("Edit Point", "surfcore.edit_point_tool"),
    ("CV", "surfcore.pick_mode", {"mode": "CV"}),
    ("Hull", "surfcore.pick_mode", {"mode": "HULL"}),
    _t("Blend Point", "surfcore.blend_edit_tool"),
    ("Edge", "surfcore.pick_mode", {"mode": "EDGE"}),
    ("Face", "surfcore.pick_mode", {"mode": "FACE"}),
    ("Face Loop", "surfcore.pick_mode", {"mode": "FACE_LOOP"}),
    ("Subdiv", "surfcore.pick_mode", {"mode": "SUBDIV"}),
    ("Subdiv Edge Loop", "surfcore.subdiv_edge_loop", {}),
    ("Subdiv Loop From Edge", "surfcore.subdiv_loop_from_edge", {}),
    ("Curve on Surface", "surfcore.pick_cos", {}),
    ("Cloud", "surfcore.pick_mode", {"mode": "CLOUD"}),
    ("All Objects/Lights", "surfcore.pick_all", {}),
    ("Pick by Shader", "surfcore.pick_mode", {"mode": "SHADER"}),
    ("Pick by Layer", "surfcore.pick_mode", {"mode": "LAYER"}),
    ("Curves", "surfcore.pick_mode", {"mode": "CURVES"}),    # Alias' marking menu: Pick Curve
    ("Surfaces", "surfcore.pick_mode", {"mode": "SURFACES"}),  # Alias' marking menu: Pick Surface
    ("-",),
    ("Locator", "surfcore.pick_locator", {}),
    ("Pick Visible", "surfcore.pick_mode", {"mode": "VISIBLE"}),
    ("Pick Chain", "surfcore.pick_mode", {"mode": "CHAIN"}),
    ("Grow Current Selection", "surfcore.grow_shrink", {"grow": True}),
    ("Shrink Current Selection", "surfcore.grow_shrink", {"grow": False}),
]

TRANSFORM = [
    _t("Move", "surfcore.move_tool"),
    _t("Rotate", "surfcore.rotate_tool"),
    _t("Scale", "surfcore.scale_tool"),
    _t("Non-p Scale", "surfcore.scale_np_tool"),
    _t("Transform", "builtin.transform"),
    ("Transform CV", "surfcore.transform_cv", {}),
    ("-",),
    ("Soft Proportional Modification", "surfcore.soft_mod", {}),
    ("Proportional Mod", "surfcore.prop_mod", {}),
    ("Move CV Normal", "surfcore.move_cv_normal", {}),
    ("Rotational Scale", "surfcore.rotational_scale", {}),
    ("Set Pivot", "surfcore.move_pivot", {}),
    ("Center Pivot", "surfcore.center_pivot", {}),
    ("Set Local Axes", "surfcore.set_local_axes", {}),
    ("-",),
    ("Zero Transforms", "surfcore.zero_transforms", {}),
    _t("Place", "surfcore.place_tool"),
    ("Array", "surfcore.array_tool", {}),
    ("Path Array", "surfcore.path_array", {}),
    ("Surface Array", "surfcore.surface_array", {}),
]

CURVES = [
    _t("New CV Curve", "surfcore.cv_curve_tool"),
    _t("New Edit Point Curve", "surfcore.ep_curve_tool"),
    _t("New Sketch Curve", "surfcore.sketch_tool"),
    ("Curve Fillet", "surfcore.curve_fillet", {}),
    _t("Freeform Curve Blend", "surfcore.ffblend_tool"),
    _t("Circle", "surfcore.circle_tool"),
    _t("New Curve on Surface", "surfcore.cos_tool"),
    ("Text...", "surfcore.text", {}),
    ("Curve & COS Offset", "surfcore.curve_offset", {}),
]

KEYPOINT = [
    _t("Circular Arc", "surfcore.kcircle_tool"),
    _t("Ellipse", "surfcore.ellipse_tool"),
    _t("Rectangle", "surfcore.rect_tool"),
    ("-",),
    _t("Arc (three Point)", "surfcore.arc3_tool"),
    _t("Arc (two Point)", "surfcore.arc2_tool"),
    _t("Arc Tangent to Curve", "surfcore.arctan_tool"),
    _t("Concentric Arc", "surfcore.offpt_tool"),
    ("-",),
    _t("Line", "surfcore.line_tool"),
    _t("Polyline", "surfcore.polyline_tool"),
    _t("Parallel Line", "surfcore.lpar_tool"),
    _t("Line at Angle", "surfcore.langle_tool"),
    _t("Line Tangent to Curve", "surfcore.ltan_tool"),
    _t("Line Tangent From/to Curve", "surfcore.ltan2_tool"),
    _t("Line Perpendicular", "surfcore.lperp_tool"),
    ("-",),
    _t("Line-arc", "surfcore.linearc_tool"),
    ("Break Curve at Keypoint", "surfcore.curve_break_keypoint", {}),
    ("Join Curves", "surfcore.curve_join_keypoint", {}),
    _t("Drag Keypoints", "surfcore.drag_keypoints_tool"),
]

BLEND_CURVE = [
    ("Blend Curve Create", "surfcore.blend_curve", {}),
    _t("Blend Curve Edit", "surfcore.blend_edit_tool"),
    ("-",),
] + [(f"Blend Constraint {g}", "surfcore.blend_constraint_continuity", {"level": g})
     for g in ("G0", "G1", "G2", "G3", "G4")] + [("-",)] + [
    (f"Blend Curve Degree {d}", "surfcore.blend_curve_degree", {"degree": d}) for d in ("1", "2", "3", "5", "7")
] + [("-",),
     ("Blend Curve Shape Type Relaxed", "surfcore.blend_curve_shape", {"shape": "RELAXED"}),
     ("Blend Curve Shape Type Tight", "surfcore.blend_curve_shape", {"shape": "TIGHT"}),
     ("-",),
     ("Blend Curve Chord", "surfcore.blend_curve_knot_spacing", {"spacing": "CHORD"}),
     ("Blend Curve Uniform", "surfcore.blend_curve_knot_spacing", {"spacing": "UNIFORM"}),
     ("-",),
     ("Blend Constraint Dissociate", "surfcore.blend_constraint_dissociate", {}),
     ("Blend Pt Make Master", "surfcore.blend_pt_make_master", {}),
     ("Blend Curve Add Points", "surfcore.blend_curve_add_points", {}),
     ("Blend Constraint Interp Location", "surfcore.blend_constraint_type", {"kind": "LOCATION"}),
     ("Blend Constraint Interp Direction", "surfcore.blend_constraint_type", {"kind": "DIRECTION"}),
     ("Blend Constraint Directed", "surfcore.blend_constraint_type", {"kind": "DIRECTED"}),
     ("Blend Constraint Parallel", "surfcore.blend_constraint_type", {"kind": "PARALLEL"}),
     ("Blend Curve Planarize", "surfcore.blend_curve_planarize", {})]

CURVE_EDIT = [
    ("Duplicate Curve", "surfcore.curve_duplicate", {}),
    ("Combine Curves", "surfcore.combine_curves", {}),
    ("Add Points", "surfcore.add_points", {}),
    ("Transform Curve", "surfcore.transform_curve", {}),
    ("Stretch", "surfcore.stretch", {}),
    ("-",),
    ("Break Curve at Inflections", "surfcore.break_inflections", {}),
    ("Rebuild Curve", "surfcore.curve_rebuild", {}),
    ("Project Tangent", "surfcore.curve_project_tangent", {}),
    ("Curve Planarize", "surfcore.curve_planarize", {}),
    ("Curve & COS Trim", "surfcore.curve_trim", {}),
    ("Curve Section", "surfcore.curve_section", {}),
    ("Fit Curve", "surfcore.curve_fit", {}),
    ("Sort Sections", "surfcore.sort_sections", {}),
    ("Reverse Curve", "surfcore.curve_reverse", {}),
]

OBJECT_EDIT = [
    ("Attach", {"CURVE": ("surfcore.curve_attach", {}), "SURFACE": ("surfcore.surface_attach", {})}),
    ("Detach", {"CURVE": ("surfcore.curve_break", {}), "SURFACE": ("surfcore.surface_detach", {})}),
    ("Insert", {"CURVE": ("surfcore.curve_insert", {}), "SURFACE": ("surfcore.surface_insert", {})}),
    ("Extend", {"CURVE": ("surfcore.curve_extend", {}), "SURFACE": ("surfcore.surface_extend", {})}),
    ("Extend Free", "surfcore.extend_free", {}),
    ("Symmetric Modeling", "surfcore.symmetric_modeling", {}),
    ("-",),
    ("Align", "surfcore.align", {}),
    ("Symmetry Plane Align", "surfcore.symmetry_align", {}),
    ("Offset", "surfcore.object_offset", {}),
    ("-",),
    ("Close", {"CURVE": ("surfcore.curve_close", {}), "SURFACE": ("surfcore.surface_close", {})}),
    ("Edit Comment", "surfcore.edit_comment", {}),
    ("Query Edit", "surfcore.query_edit", {}),
    ("Smooth", {"CURVE": ("surfcore.curve_smooth", {}), "SURFACE": ("surfcore.smooth_hull", {})}),
    ("Patch Precision", "surfcore.patch_precision", {}),
    ("Feature Modifier", "surfcore.feature_modifier", {}),
    ("-",),
    ("Transformer Rig", "surfcore.transformer_rig", {}),
    ("Add Flexible Targets", "surfcore.transformer_rig_flexible", {}),
    ("Add Rigid Targets", "surfcore.transformer_rig_rigid", {}),
    ("Add Free Modifiers", "surfcore.transformer_rig_free_modifier", {}),
    ("Add Predefined Modifiers", "surfcore.transformer_rig_predefined_modifier", {}),
    ("Add Constraints", "surfcore.transformer_rig_constraint", {}),
    ("Add Clampers", "surfcore.transformer_rig_clamper", {}),
    ("Remove From Rig", "surfcore.transformer_rig_remove", {}),
    ("Revert Transformer Rig", "surfcore.transformer_rig_revert", {}),
    ("Commit Transformer Rig", "surfcore.transformer_rig_commit", {}),
    ("Lattice Rig", "surfcore.lattice_rig", {}),
    ("Toggle Lattice Engage State", "surfcore.lattice_engage", {}),
    ("Split Lattice Edge", "surfcore.lattice_split", {}),
    ("Delete Lattice Edge", "surfcore.lattice_delete_edge", {}),
    ("Center Lattice Pivot", "surfcore.lattice_center_pivot", {}),
    ("Lattice Clear Selection", "surfcore.lattice_clear", {}),
    ("Revert Lattice Rig", "surfcore.lattice_revert", {}),
    ("Commit Lattice Rig", "surfcore.lattice_commit", {}),
    ("Twist Rig", "surfcore.twist_rig", {}),
    ("Bend Rig", "surfcore.bend_rig", {}),
    ("Conform Rig", "surfcore.conform_rig", {}),
    ("Object Editor", "surfcore.object_editor", {}),
]

# under the Layer Symmetry box (not in Alias' palette: its symmetry display works on whole layers)
SYMMETRY_DISPLAY = [
    ("Mirror Display", "surfcore.mirror_display", {}),
    ("Wheel Instances", "surfcore.wheel_instances", {}),
    ("Make Real Surfaces", "surfcore.make_real_surfaces", {}),
    ("Mirrored Copy", "surfcore.mirror", {}),
]

SURFACES = [
    ("Primitives", "MENU", "surfcore.primitive"),
    ("Set Planar", "surfcore.set_planar", {}),
    ("Bevel", "surfcore.bevel", {}),
    ("-",),
    ("Revolve", "surfcore.revolve", {}),
    ("Skin", "surfcore.skin", {}),
    ("Rail Surface", "surfcore.rail", {}),
    ("Extrude", "surfcore.extrude", {}),
    ("Profile", "surfcore.profile", {}),
    ("Square", "surfcore.square", {}),
    ("4 Point Surface", "surfcore.four_point_surface", {}),
    ("Multi Blend", "surfcore.multi_blend", {}),
    ("-",),
    ("Surface Fillet", "surfcore.surface_fillet", {}),
    ("Symmetric Fillet", "surfcore.symmetric_fillet_line", {}),
    ("Bridge Fillet", "surfcore.bridge_fillet", {}),
    ("Freeform Blend", "surfcore.blend_surface", {}),
    ("Profile Blend", "surfcore.profile_blend", {}),
    ("Fillet Flange", "surfcore.fillet_flange", {}),
    ("Tube Flange", "surfcore.tube_flange", {}),
    ("Tubular Offset", "surfcore.tube", {}),
    ("Panel Gap", "surfcore.panel_gap", {}),
    ("-",),
    ("Round", "surfcore.round", {}),
    ("Multi-Surface Draft", "surfcore.draft", {}),
    ("Combine Surfaces", "surfcore.combine_surfaces", {}),
    ("Ball Corner", "surfcore.ball_corner", {}),
    ("Corner Blend", "surfcore.corner_blend", {}),
    ("Stitch And Seam", "surfcore.stitch_seam", {}),
    ("Surface From Mesh", "surfcore.surface_from_mesh", {}),
    ("Surface From Subdiv", "surfcore.surface_from_subdiv", {}),
    ("Settle Area", "surfcore.subdiv_settle", {}),               # (these two are Surfcore's own)
    ("Take Back Area", "surfcore.subdiv_take_back", {}),
    ("-",),
    ("Surface Offset", "surfcore.surface_offset", {}),
    ("Variable Surface Offset", "surfcore.variable_offset", {}),
    ("Accelerated Surface", "surfcore.accelerated_surface", {}),
]

SURFACE_EDIT = [
    ("Project", "surfcore.project", {}),
    ("Intersect", "surfcore.intersect", {}),
    ("Geometry Mapping", "surfcore.geometry_mapping", {}),
    ("Trim Surface", "surfcore.trim", {}),
    ("Untrim", "surfcore.untrim", {}),
    ("Trim Convert", "surfcore.trim_convert", {}),
    ("-",),
    ("Shell Stitch", "surfcore.shell_stitch", {}),
    ("Shell Unstitch", "surfcore.shell_unstitch", {}),
    ("Shell Subtract", "surfcore.shell_boolean", {"op": "SUBTRACT"}),
    ("Shell Intersect", "surfcore.shell_boolean", {"op": "INTERSECT"}),
    ("Shell Union", "surfcore.shell_boolean", {"op": "UNION"}),
    ("-",),
    ("Planarize Hull", "surfcore.planarize_hull", {}),
    ("Rebuild Surface", "surfcore.surface_rebuild", {}),
    ("Fit Scan", "surfcore.fit_scan", {}),
    ("Refit Surfaces", "surfcore.refit_surfaces", {}),
    ("-",),
    ("Set Visual Surface Orientation", "surfcore.orient_normals", {"kind": "VISUAL"}),
    ("Set Geometric Surface Orientation", "surfcore.orient_normals", {"kind": "GEOMETRIC"}),
    ("Unify Surface Orientation", "surfcore.unify_normals", {}),
    ("Reverse Visual Surface Orientation", "surfcore.reverse_visual", {}),
    ("Reverse Surface UV", "surfcore.reverse_surface_uv", {}),
    ("-",),
    ("NURBS to Bezier", "surfcore.to_bezier", {}),
]

MESH = [
    ("NURBS to Mesh", "surfcore.nurbs_to_mesh", {}),
    ("Cloud to Mesh", "surfcore.cloud_to_mesh", {}),
    ("Displacement Map to Mesh", "surfcore.disp_map_to_mesh", {}),
    ("Subdiv to Mesh", "surfcore.subdiv_to_mesh", {}),
    ("Mesh Subset", "surfcore.mesh_subset", {}),
    ("Mesh Merge", "surfcore.mesh_merge", {}),
    ("Mesh Cut", "surfcore.mesh_cut", {}),
    ("Mesh Project Curve", "surfcore.mesh_project_curve", {}),
    ("Mesh Project Normal", "surfcore.mesh_project_normal", {}),
    ("Mesh Intersect", "surfcore.mesh_intersect", {}),
    ("Mesh Extract Theoretical Intersection", "surfcore.mesh_theoretical", {}),
    ("Mesh Boundaries", "surfcore.mesh_boundaries", {}),
    ("Mesh Smooth", "surfcore.mesh_smooth", {}),
    ("Mesh Reduce", "surfcore.mesh_reduce", {}),
    ("Mesh Hole Fill", "surfcore.mesh_hole_fill", {}),
    ("Mesh Bridge", "surfcore.mesh_bridge", {}),
    ("Mesh Weld Vertices", "surfcore.mesh_weld_vertices", {}),
    ("Mesh Repair", "surfcore.mesh_repair", {}),
    ("Mesh Collar", "surfcore.mesh_collar", {}),
    ("Mesh Offset", "surfcore.mesh_offset", {}),
    ("Mesh Stitch", "surfcore.mesh_stitch", {}),
    ("Reverse Mesh Orientation", "surfcore.mesh_reverse", {}),
    ("Mesh Positioning", "surfcore.mesh_positioning", {}),
    ("Mesh Edge Reconstruct", "surfcore.mesh_edge_reconstruct", {}),
    ("Mesh Patch", "surfcore.mesh_patch", {}),
]

CONSTRUCTION = [
    _t("Point", "surfcore.cons_point_tool"),             # Alias 2027.1: click tools waiting for the points
    _t("Vector", "surfcore.cons_vector_tool"),
    _t("Plane", "surfcore.cons_plane_tool"),
    ("Set Construction Plane", "surfcore.set_cplane", {}),
    ("Toggle Construction Plane", "surfcore.toggle_cplane", {}),
    ("Grid Preset", "surfcore.grid_preset", {}),
]

LOCATORS = [
    _t("Move Locator", "surfcore.move_locator_tool"),
    _t("Annotate", "surfcore.loc_annotate_tool"),
    _t("Distance", "surfcore.loc_distance_tool"),
    _t("Angle", "surfcore.loc_angle_tool"),
    _t("Radius", "surfcore.loc_radius_tool"),
    _t("Diameter", "surfcore.loc_diameter_tool"),
    _t("Arc Length", "surfcore.loc_arclen_tool"),
    _t("Closest Point", "surfcore.loc_closest_tool"),
    _t("Deviation", "surfcore.loc_deviation_tool"),
    ("Curve to Curve", "surfcore.dev_curve_curve", {}),
    ("Surface to Surface", "surfcore.dev_surface_surface", {}),
    ("Curve to Surface", "surfcore.dev_curve_surface", {}),
    ("Mesh to Surface", "surfcore.dev_mesh_surface", {}),
    ("Object to Plane", "surfcore.object_to_plane", {}),
    ("Angular Deviation", "surfcore.angular_deviation", {}),
    ("Deviation Table", "surfcore.deviation_table", {}),
    ("-",),
    ("Curve Curvature", "surfcore.curve_curvature", {}),
    ("Gap Check", "surfcore.gap_check", {}),
]

EVALUATE = [
    ("Surface Continuity", "surfcore.surface_continuity", {}),
    ("Curve Continuity", "surfcore.curve_continuity", {}),
    ("Highlights", "surfcore.highlights", {}),
    ("Curvature", "surfcore.curvature_curves", {}),
    ("Contour", "surfcore.contour", {}),
    ("Horizon", "surfcore.horizon", {}),
    ("-",),
    ("Dynamic Section", "surfcore.dynamic_section", {}),
    ("Cross Section Editor", "surfcore.cross_section_editor", {}),
    ("Min/Max Curvature", "surfcore.minmax_curvature", {}),
    ("Mass Properties", "surfcore.mass_properties", {}),
    ("Check Model", "surfcore.check_model", {}),
    ("Deviation Map", "surfcore.deviation_map", {}),
    ("Contact Analysis", "surfcore.contact_analysis", {}),
    ("Dynamic Measurement", "surfcore.dynamic_measurement", {}),
    ("Visual Clip", "surfcore.visual_clip", {}),
]


# Alias command name (Menus.json) -> palette label, for marking menus
ALIAS_IDS = {
    "SoftMod": "Soft Proportional Modification", "PropMove": "Proportional Mod", "MoveCVNormal": "Move CV Normal",
    "ZeroTransforms": "Zero Transforms", "CurveFillet": "Curve Fillet", "FreeformCurve": "Freeform Curve Blend",
    "NewCurveOnSurf": "New Curve on Surface", "CurveOffsetTool": "Curve & COS Offset",
    "DE_ArcConcentric": "Concentric Arc", "DE_LineAtAngle": "Line at Angle",
    "DE_LineTangentFromTo": "Line Tangent From/to Curve", "DE_LineArc": "Line-arc", "DE_Break": "Break Curve at Keypoint",
    "DE_Join": "Join Curves", "BlendCurve": "Blend Curve Create", "RebuildCurve": "Rebuild Curve",
    "ProjectTangent": "Project Tangent", "CurvePlanar": "Curve Planarize", "CurveTrim": "Curve & COS Trim",
    "FitCurve": "Fit Curve", "ReverseCurve": "Reverse Curve", "Attach": "Attach", "Detach": "Detach",
    "Insert": "Insert", "ObjectSymmetric": "Symmetric Modeling", "Align": "Align",
    "SymAlign": "Symmetry Plane Align", "OffsetHistory": "Offset", "Close": "Close", "SmoothTool": "Smooth",
    "SetFace": "Set Planar", "Birail_I": "Rail Surface", "SurfaceFillet": "Surface Fillet",
    "AcceleratedSurface": "Accelerated Surface", "FreeformBlend": "Freeform Blend", "FilletFlange": "Fillet Flange", "TubeFlange": "Tube Flange",
    "TubularOffset": "Tubular Offset", "Round": "Round", "MSDraft": "Multi-Surface Draft",
    "BallCorner": "Ball Corner", "CornerBlend": "Corner Blend", "SurfaceOffsetTool": "Surface Offset",
    "ShellStitch": "Shell Stitch", "HullPlanarize": "Planarize Hull", "RebuildSurface": "Rebuild Surface",
    "UnifyNormals": "Unify Surface Orientation", "ReverseDirection": "Reverse Visual Surface Orientation",
    "ReverseUV": "Reverse Surface UV",
    "NurbsToBezierTool": "NURBS to Bezier", "MeshMerge": "Mesh Merge", "MeshCut": "Mesh Cut",
    "MeshMergeVertices": "Mesh Weld Vertices", "CreatePoint": "Point", "CreateLineSeg": "Vector",
    "CreatePlane": "Plane", "SetConstPlane": "Set Construction Plane", "Deviation": "Deviation",
    "MinMaxDevSrfSrf": "Surface to Surface", "MinMaxDevCrvSrf": "Curve to Surface", "GapCheck": "Gap Check",
    "SurfaceContinuity": "Surface Continuity", "CurveContinuity": "Curve Continuity", "Highlights": "Highlights",
    "Curvature": "Curvature", "DynamicCrossSection": "Dynamic Section", "ModelCheckCmd": "Check Model",
    "DeviationMap": "Deviation Map", "ContactAnalysis": "Contact Analysis", "Project": "Project", "Intersect": "Intersect", "Trim": "Trim Surface",
}
# tools added in v0.21-0.56 (names from Alias' Menus.json)
ALIAS_IDS["AddPoints"] = "Add Points"
ALIAS_IDS["EditComment"] = "Edit Comment"
ALIAS_IDS["Bevel"] = "Bevel"
ALIAS_IDS["BlendCurveEditTangent"] = "Blend Curve Edit"
for _g in ("G0", "G1", "G2", "G3", "G4"):
    ALIAS_IDS["BlendCurve" + _g] = "Blend Constraint " + _g
for _d in ("1", "2", "3", "5", "7"):
    ALIAS_IDS["BlendCurveDegree" + _d] = "Blend Curve Degree " + _d
ALIAS_IDS["BlendCurveShapeTypeRelaxed"] = "Blend Curve Shape Type Relaxed"
ALIAS_IDS["BlendCurveShapeTypeTight"] = "Blend Curve Shape Type Tight"
ALIAS_IDS["BlendCurvePlanarize"] = "Blend Curve Planarize"
ALIAS_IDS["BlendCurveChord"] = "Blend Curve Chord"
ALIAS_IDS["BlendCurveUniform"] = "Blend Curve Uniform"
ALIAS_IDS["BlendCurvePtDissociate"] = "Blend Constraint Dissociate"
ALIAS_IDS["BreakAtInflections"] = "Break Curve at Inflections"
ALIAS_IDS["Circle"] = "Circle"
ALIAS_IDS["CombineCurves"] = "Combine Curves"
ALIAS_IDS["CombineSurfs"] = "Combine Surfaces"
ALIAS_IDS["CurveSection"] = "Curve Section"
ALIAS_IDS["DE_Arc"] = "Arc (three Point)"
ALIAS_IDS["DE_ArcTangent"] = "Arc Tangent to Curve"
ALIAS_IDS["DE_ArcTwoPoint"] = "Arc (two Point)"
ALIAS_IDS["DE_CurveCV"] = "New CV Curve"
ALIAS_IDS["DE_CurveEditPoint"] = "New Edit Point Curve"
ALIAS_IDS["DE_CurveSketch"] = "New Sketch Curve"
ALIAS_IDS["DE_DragKeypoint"] = "Drag Keypoints"
ALIAS_IDS["DE_Line"] = "Line"
ALIAS_IDS["DE_LineParallel"] = "Parallel Line"
ALIAS_IDS["DE_LinePerpendicular"] = "Line Perpendicular"
ALIAS_IDS["DE_LinePoly"] = "Polyline"
ALIAS_IDS["DE_LineTangentTo"] = "Line Tangent to Curve"
ALIAS_IDS["DE_Rectangle"] = "Rectangle"
ALIAS_IDS["DuplicateCurve"] = "Duplicate Curve"
ALIAS_IDS["Ellipse"] = "Ellipse"
ALIAS_IDS["Extrude"] = "Extrude"
ALIAS_IDS["GeometryMapping"] = "Geometry Mapping"
ALIAS_IDS["GridPreset"] = "Grid Preset"
ALIAS_IDS["GrowSelection"] = "Grow Current Selection"
ALIAS_IDS["LocatorAngle"] = "Angle"
ALIAS_IDS["LocatorAnnotate"] = "Annotate"
ALIAS_IDS["LocatorClosestPoint"] = "Closest Point"
ALIAS_IDS["LocatorDist"] = "Distance"
ALIAS_IDS["LocatorMove"] = "Move Locator"
ALIAS_IDS["LocatorRadius"] = "Radius"
ALIAS_IDS["LocatorDiameter"] = "Diameter"
ALIAS_IDS["ArcLength"] = "Arc Length"
ALIAS_IDS["MassProperties14"] = "Mass Properties"
ALIAS_IDS["MeshBoundaries"] = "Mesh Boundaries"
ALIAS_IDS["MeshBridge"] = "Mesh Bridge"
ALIAS_IDS["MeshPatch"] = "Mesh Patch"
ALIAS_IDS["MeshCollar"] = "Mesh Collar"
ALIAS_IDS["MeshAlignment"] = "Mesh Positioning"
ALIAS_IDS["MeshFeatureCurves"] = "Mesh Extract Theoretical Intersection"
ALIAS_IDS["MeshSharpen"] = "Mesh Edge Reconstruct"
ALIAS_IDS["SubdivToMesh"] = "Subdiv to Mesh"
ALIAS_IDS["DispMapToMesh"] = "Displacement Map to Mesh"
ALIAS_IDS["Subdiv"] = "Subdiv"
ALIAS_IDS["SubdivEdgeLoop"] = "Subdiv Edge Loop"
ALIAS_IDS["SubdivEdgeToLoop"] = "Subdiv Loop From Edge"
ALIAS_IDS["MeshHoleFill"] = "Mesh Hole Fill"
ALIAS_IDS["MeshIntersect"] = "Mesh Intersect"
ALIAS_IDS["MeshOffset"] = "Mesh Offset"
ALIAS_IDS["MeshProjectCurve"] = "Mesh Project Curve"
ALIAS_IDS["MeshProjectNormal"] = "Mesh Project Normal"
ALIAS_IDS["CloudToMesh"] = "Cloud to Mesh"
ALIAS_IDS["MeshReduce"] = "Mesh Reduce"
ALIAS_IDS["MeshRepair"] = "Mesh Repair"
ALIAS_IDS["MeshReverseNormals"] = "Reverse Mesh Orientation"
ALIAS_IDS["MeasureToPlane"] = "Object to Plane"
ALIAS_IDS["AngularDeviation"] = "Angular Deviation"
ALIAS_IDS["DeviationTable"] = "Deviation Table"
ALIAS_IDS["CrossSectionManager"] = "Cross Section Editor"
ALIAS_IDS["Contour"] = "Contour"
ALIAS_IDS["Horizon"] = "Horizon"
ALIAS_IDS["TwistRig"] = "Twist Rig"
ALIAS_IDS["TransformerRig"] = "Transformer Rig"
ALIAS_IDS["TransformerRigFlexible"] = "Add Flexible Targets"
ALIAS_IDS["TransformerRigRigid"] = "Add Rigid Targets"
ALIAS_IDS["TransformerRigFreeModifier"] = "Add Free Modifiers"
ALIAS_IDS["TransformerRigPreDefinedModifier"] = "Add Predefined Modifiers"
ALIAS_IDS["TransformerRigConstraint"] = "Add Constraints"
ALIAS_IDS["TransformerRigClamper"] = "Add Clampers"
ALIAS_IDS["TransformerRigRemoveFromRig"] = "Remove From Rig"
ALIAS_IDS["TransformerRigRevert"] = "Revert Transformer Rig"
ALIAS_IDS["TransformerRigCommit"] = "Commit Transformer Rig"
ALIAS_IDS["LatticeRig"] = "Lattice Rig"
ALIAS_IDS["LatticeRigToggleEngage"] = "Toggle Lattice Engage State"
ALIAS_IDS["LatticeRigSplitEdge"] = "Split Lattice Edge"
ALIAS_IDS["LatticeRigSimplify"] = "Delete Lattice Edge"
ALIAS_IDS["LatticeRigCenterPivot"] = "Center Lattice Pivot"
ALIAS_IDS["LatticeRigClearSelection"] = "Lattice Clear Selection"
ALIAS_IDS["LatticeRigRevert"] = "Revert Lattice Rig"
ALIAS_IDS["LatticeRigCommit"] = "Commit Lattice Rig"
ALIAS_IDS["BendRig"] = "Bend Rig"
ALIAS_IDS["ConformRig"] = "Conform Rig"
ALIAS_IDS["MinMaxDevMeshSrf"] = "Mesh to Surface"
ALIAS_IDS["VisualClip"] = "Visual Clip"
ALIAS_IDS["PatchPrecision"] = "Patch Precision"
ALIAS_IDS["FeatureModifier"] = "Feature Modifier"
ALIAS_IDS["CurveCurvature"] = "Curve Curvature"
ALIAS_IDS["DynamicMeasurement"] = "Dynamic Measurement"
ALIAS_IDS["OrientVisualNormals"] = "Set Visual Surface Orientation"
ALIAS_IDS["OrientGeometricNormals"] = "Set Geometric Surface Orientation"
ALIAS_IDS["MeshSmooth"] = "Mesh Smooth"
ALIAS_IDS["MeshStitch"] = "Mesh Stitch"
ALIAS_IDS["MeshSubset"] = "Mesh Subset"
ALIAS_IDS["MinMaxCurvature"] = "Min/Max Curvature"
ALIAS_IDS["MinMaxDeviation"] = "Curve to Curve"
ALIAS_IDS["NewFitScan"] = "Fit Scan"
ALIAS_IDS["RefitSurfaces"] = "Refit Surfaces"
ALIAS_IDS["NurbsToMesh"] = "NURBS to Mesh"
ALIAS_IDS["PickVisible"] = "Pick Visible"
ALIAS_IDS["PlaceTool"] = "Place"
ALIAS_IDS["ArrayTool"] = "Array"
ALIAS_IDS["PathArray"] = "Path Array"
ALIAS_IDS["SurfaceArray"] = "Surface Array"
ALIAS_IDS["Profile"] = "Profile"
ALIAS_IDS["Revolve"] = "Revolve"
ALIAS_IDS["SelectionSet"] = "Selection Set"
ALIAS_IDS["RotationalScale"] = "Rotational Scale"
ALIAS_IDS["MultiBlend"] = "Multi Blend"
ALIAS_IDS["BlendPoint"] = "Blend Point"
ALIAS_IDS["EditPoint"] = "Edit Point"
ALIAS_IDS["Locator"] = "Locator"
ALIAS_IDS["CurveOnSurf"] = "Curve on Surface"
ALIAS_IDS["BridgeFillet"] = "Bridge Fillet"
ALIAS_IDS["PanelGap"] = "Panel Gap"
ALIAS_IDS["ProfileBlend"] = "Profile Blend"
ALIAS_IDS["ShellSubtract"] = "Shell Subtract"
ALIAS_IDS["ShellIntersect"] = "Shell Intersect"
ALIAS_IDS["ShellUnion"] = "Shell Union"
ALIAS_IDS["SetLocalAxes"] = "Set Local Axes"
ALIAS_IDS["ShellUnStitch"] = "Shell Unstitch"
ALIAS_IDS["ShrinkSelection"] = "Shrink Current Selection"
ALIAS_IDS["SkinTool"] = "Skin"
ALIAS_IDS["SortSections"] = "Sort Sections"
ALIAS_IDS["Square"] = "Square"
ALIAS_IDS["Stretch"] = "Stretch"
ALIAS_IDS["SurfaceChain"] = "Pick Chain"
ALIAS_IDS["SurfaceFromMesh"] = "Surface From Mesh"
ALIAS_IDS["SubdivToNurbs"] = "Surface From Subdiv"
ALIAS_IDS["SymmetricFillet"] = "Symmetric Fillet"
ALIAS_IDS["Text"] = "Text..."
ALIAS_IDS["ToggleCP"] = "Toggle Construction Plane"
ALIAS_IDS["TransformCurve"] = "Transform Curve"
ALIAS_IDS["TrimConvert"] = "Trim Convert"
ALIAS_IDS["Untrim"] = "Untrim"
ALIAS_IDS["VariableSurfaceOffset"] = "Variable Surface Offset"
PRIMITIVE_IDS = {"Sphere": "SPHERE", "Torus": "TORUS", "Cylinder": "CYLINDER", "Cone": "CONE", "Cube": "CUBE",
                 "Plane": "PLANE"}
ALL_TABLES = ()       # filled below


def alias_command(alias_id):
    """(label, operator, props) for an Alias command name, or None."""
    if alias_id in PRIMITIVE_IDS:
        return (alias_id, "surfcore.primitive", {"kind": PRIMITIVE_IDS[alias_id]})
    label = ALIAS_IDS.get(alias_id)
    if label is None:
        return None
    for table in ALL_TABLES:
        for e in table:
            if e[0] != label or len(e) < 2 or e[1] is None or e[1] == "MENU":
                continue
            if isinstance(e[1], dict):
                return (label, "surfcore.alias_dispatch", {"name": label})
            return (label, e[1], e[2])
    return None


class SURFCORE_OT_alias_dispatch(bpy.types.Operator):
    """Run the curve or the surface version of an Object Edit tool, depending on what is picked"""
    bl_idname = "surfcore.alias_dispatch"
    bl_label = "Alias Tool"
    name: bpy.props.StringProperty()

    def execute(self, context):
        kind = _picked_kind(context) or "SURFACE"
        for e in OBJECT_EDIT:
            if e[0] == self.name and isinstance(e[1], dict):
                pick = e[1].get(kind)
                if pick is None:
                    self.report({'INFO'}, f"{self.name}: not available for {kind.lower()}s yet")
                    return {'CANCELLED'}
                op, props = pick
                mod, fn = op.split(".")
                return getattr(getattr(bpy.ops, mod), fn)('INVOKE_DEFAULT', **props)
        return {'CANCELLED'}


def _picked_kind(context):
    from . import is_surface
    from .curves import is_sc_curve
    kinds = set()
    for o in context.selected_objects:
        if o.get("sc_display"):
            continue
        if is_surface(o):
            kinds.add("SURFACE")
        elif is_sc_curve(o):
            kinds.add("CURVE")
    return "SURFACE" if "SURFACE" in kinds else ("CURVE" if "CURVE" in kinds else None)


# Alias' short names (those under its palette icons), for buttons too narrow for the whole name; the last eight are Surfcore's own
SHORT = {
    "Edit Comment": "edcmt", "Component": "comp", "Template": "tmpl", "Selection Set": "selset", "Pick Reference": "ref", "Edit Point": "edit", "Blend Point": "blend",
    "Face Loop": "facel", "Subdiv Edge Loop": "sel", "Subdiv Loop From Edge": "slfe", "Curve on Surface": "cos", "All Objects/Lights": "all",
    "Pick by Shader": "byshdr", "Pick by Layer": "bylyr", "Surfaces": "rmsrf", "Pick Visible": "vis", "Pick Chain": "chain",
    "Grow Current Selection": "grow", "Shrink Current Selection": "shrink", "Non-p Scale": "np scl", "Transform": "transfrm",
    "Transform CV": "xfrmcv", "Soft Proportional Modification": "sfmod", "Proportional Mod": "p mod", "Move CV Normal": "cvnorm",
    "Rotational Scale": "rot scl", "Set Pivot": "pivot", "Center Pivot": "cn pvt", "Set Local Axes": "lcl axs", "Zero Transforms": "zero",
    "Path Array": "ptharr", "Surface Array": "srfarr", "New CV Curve": "cv crv", "New Edit Point Curve": "ep crv", "New Sketch Curve": "sk crv",
    "Curve Fillet": "crvfil", "Freeform Curve Blend": "ffcbln", "New Curve on Surface": "nw cos", "Curve & COS Offset": "crvoff",
    "Circular Arc": "circ", "Rectangle": "rect", "Arc (three Point)": "arc3pt", "Arc (two Point)": "arc2pt", "Arc Tangent to Curve": "arc tan",
    "Concentric Arc": "arc con", "Polyline": "poly", "Parallel Line": "para", "Line at Angle": "ang", "Line Tangent to Curve": "lntan",
    "Line Tangent From/to Curve": "lntanf", "Line Perpendicular": "lnperp", "Line-arc": "arc", "Break Curve at Keypoint": "break",
    "Join Curves": "join", "Drag Keypoints": "drag", "Blend Curve Create": "new", "Blend Curve Edit": "edit",
    "Blend Curve Shape Type Relaxed": "relax", "Blend Curve Shape Type Tight": "tight", "Blend Curve Chord": "chord",
    "Blend Curve Uniform": "uniform", "Blend Constraint Dissociate": "detach", "Blend Pt Make Master": "mk mstr", "Blend Curve Add Points": "pt add",
    "Blend Constraint Interp Location": "pt loc", "Blend Constraint Interp Direction": "pt xyz", "Blend Constraint Directed": "pt ray",
    "Blend Constraint Parallel": "parallel", "Blend Curve Planarize": "planariz", "Duplicate Curve": "dupl", "Combine Curves": "cbcrv",
    "Add Points": "addpts", "Transform Curve": "xfcrv", "Break Curve at Inflections": "brk inf", "Rebuild Curve": "rebcrv",
    "Project Tangent": "prjtan", "Curve Planarize": "crvplnr", "Curve & COS Trim": "crvtrm", "Curve Section": "crvsct", "Fit Curve": "fit crv",
    "Sort Sections": "srtsct", "Reverse Curve": "revcrv", "Symmetric Modeling": "symm", "Symmetry Plane Align": "symaln", "Query Edit": "qryed",
    "Patch Precision": "ptprec", "Feature Modifier": "ftmod", "Object Editor": "objed", "Lattice Rig": "lattice", "Toggle Lattice Engage State": "engage", "Split Lattice Edge": "split",
    "Delete Lattice Edge": "delete", "Center Lattice Pivot": "pivot", "Lattice Clear Selection": "clear", "Twist Rig": "twist", "Bend Rig": "bend", "Conform Rig": "cnfrm", "Set Planar": "planar", "Rail Surface": "rail",
    "Multi Blend": "mtblnd", "Surface Fillet": "srfillet", "Symmetric Fillet": "symflt", "Bridge Fillet": "brgflt", "Freeform Blend": "ffblnd",
    "Profile Blend": "prfblnd", "Fillet Flange": "filflan", "Tube Flange": "tbflan", "Tubular Offset": "tuboff", "Panel Gap": "pnlgap",
    "Multi-Surface Draft": "msdrft", "Combine Surfaces": "cmbsrf", "Ball Corner": "ballcrn", "Corner Blend": "crnblnd", "Stitch And Seam": "stnsm",
    "Surface From Mesh": "srfmsh", "Surface From Subdiv": "srfsub", "Settle Area": "settle", "Take Back Area": "tkback",
    "Surface Offset": "srfoff", "Variable Surface Offset": "varoff", "Accelerated Surface": "accsrf",
    "Intersect": "isect", "Geometry Mapping": "gomap", "Trim Surface": "trim", "Trim Convert": "trmcvt", "Shell Stitch": "stch",
    "Shell Unstitch": "unstch", "Shell Subtract": "sh sub", "Shell Intersect": "sh int", "Shell Union": "sh un", "Planarize Hull": "plhull",
    "Rebuild Surface": "rebsrf", "Fit Scan": "fitscn", "Refit Surfaces": "refsrf", "Set Visual Surface Orientation": "visnrm",
    "Set Geometric Surface Orientation": "geonrm", "Unify Surface Orientation": "unifor", "Reverse Visual Surface Orientation": "revor",
    "Reverse Surface UV": "revuv", "NURBS to Bezier": "ntb", "NURBS to Mesh": "nrbtm", "Cloud to Mesh": "cldtm", "Displacement Map to Mesh": "dsptm",
    "Subdiv to Mesh": "subdtm", "Mesh Subset": "msbset", "Mesh Merge": "mmerg", "Mesh Cut": "mcut", "Mesh Project Curve": "mpjcrv",
    "Mesh Project Normal": "mpjnrm", "Mesh Intersect": "misct", "Mesh Extract Theoretical Intersection": "mtheor", "Mesh Boundaries": "mbndr",
    "Mesh Smooth": "msmth", "Mesh Reduce": "mredu", "Mesh Hole Fill": "mhole", "Mesh Bridge": "mbridg", "Mesh Weld Vertices": "mweld",
    "Mesh Repair": "mrepr", "Mesh Collar": "mcoll", "Mesh Offset": "moff", "Mesh Stitch": "mstch", "Reverse Mesh Orientation": "revmsh",
    "Mesh Positioning": "mpos", "Mesh Edge Reconstruct": "medge", "Mesh Patch": "mptch", "Set Construction Plane": "set cp",
    "Toggle Construction Plane": "tg cp", "Grid Preset": "preset", "Move Locator": "mvloc", "Annotate": "annot", "Distance": "dist",
    "Diameter": "diam", "Arc Length": "arc", "Closest Point": "cls pt", "Deviation": "dev", "Curve to Curve": "crvcrv",
    "Surface to Surface": "srfsrf", "Curve to Surface": "crvsrf", "Mesh to Surface": "mshsrf", "Object to Plane": "objpln", "Angular Deviation": "angdev", "Deviation Table": "dvtbl",
    "Curve Curvature": "crvcvtr", "Gap Check": "gapchk", "Surface Continuity": "srfcon", "Curve Continuity": "crvcon", "Highlights": "highlt",
    "Curvature": "crvatr", "Contour": "contur", "Horizon": "hrzon", "Dynamic Section": "dynsec", "Cross Section Editor": "xsedit", "Min/Max Curvature": "mxcrv", "Mass Properties": "mass", "Check Model": "ckmod",
    "Deviation Map": "dvmap", "Contact Analysis": "cntct", "Dynamic Measurement": "dynms", "Visual Clip": "visclip", "Extend Free": "extfree", "Revert Lattice Rig": "revert",
    "Commit Lattice Rig": "commit", "Mirror Display": "mirdsp", "Wheel Instances": "wheel", "Make Real Surfaces": "mkreal", "Mirrored Copy": "mircpy",
    "4 Point Surface": "4ptsrf", "Transformer Rig": "xfrig", "Add Flexible Targets": "flex", "Add Rigid Targets": "rigid",
    "Add Free Modifiers": "freemod", "Add Predefined Modifiers": "predef", "Add Constraints": "constr", "Add Clampers": "clamp",
    "Remove From Rig": "remove", "Revert Transformer Rig": "trrevert", "Commit Transformer Rig": "trcommit",
}
SHORT.update({f"Blend Constraint G{_g}": f"pt G{_g}" for _g in range(5)})
SHORT.update({f"Blend Curve Degree {_d}": f"deg {_d}" for _d in (1, 2, 3, 5, 7)})
_widths = {}


def text_width(text):
    """The width of a text on a button, in pixels at UI scale 1."""
    import blf
    prefs = bpy.context.preferences
    key = (text, prefs.ui_styles[0].widget.points, prefs.system.ui_scale)
    if key not in _widths:
        blf.size(0, key[1] * key[2])
        _widths[key] = blf.dimensions(0, text)[0] / key[2]
    return _widths[key]


def shown(label, room):
    """The whole name where it fits into `room` (pixels at UI scale 1), else Alias' short one (the tooltip gives the whole name)."""
    return label if room is None or text_width(label) <= room else SHORT.get(label, label)


def _room(context, columns):
    """The space for the text of a palette button without option box (measured in Blender 5.2: sidebar of 280 px)."""
    region = getattr(context, "region", None)
    if region is None or region.width < 2:
        return None
    w = region.width / context.preferences.system.ui_scale
    return (w - 68.0 - 13.4 * (columns - 1)) / columns - 23.3


OPTION_BOX = 17.4      # its width
_options_cache = {}


def _has_options(op, props):
    """True when the tool has options the entry does not fix itself (Alias: it has an option box)."""
    key = (op, tuple(sorted(props)))
    if key not in _options_cache:
        from .prompts import option_names
        _options_cache[key] = any(n not in props for n in option_names(op))
    return _options_cache[key]


def draw_entries(layout, context, entries, columns=None):
    """The entries of a palette tab; each of Alias' sub-groups (between separators) in its own box."""
    from .icons import icon
    if columns is None:
        try:
            columns = context.preferences.addons[__package__].preferences.palette_columns
        except (KeyError, AttributeError):
            columns = 2
    grid = None
    kind = None
    nothing_picked = False
    room = _room(context, columns)
    for e in entries:
        if e[0] == "-" or grid is None:
            if grid is not None:
                layout.separator(factor=0.4)
            grid = layout.box().grid_flow(columns=columns, even_columns=True, align=True)
            if e[0] == "-":
                continue
        label = e[0]
        ic = icon(label)
        if len(e) == 3 and e[1] == "MENU":
            grid.menu("SURFCORE_MT_palette_enum", text=shown(label, room), icon_value=ic)
            continue
        target = e[1]
        dispatch = False
        if isinstance(target, dict):              # curve or surface version, chosen by the selection
            if kind is None:
                picked = _picked_kind(context)
                kind = picked or "SURFACE"
                nothing_picked = picked is None
            # nothing picked yet: the button waits for the picks and then starts the curve or the
            # surface version (as Alias' tool, which takes either)
            dispatch = nothing_picked and len(target) > 1
            pick = target.get(kind) or (next(iter(target.values())) if dispatch else None)
            if pick is None:
                row = grid.row()
                row.enabled = False
                row.label(text=shown(label, room), icon_value=ic)
                continue
            op, props = pick
        elif target is None:                      # not built yet
            row = grid.row()
            row.enabled = False
            row.label(text=shown(label, room), icon_value=ic)
            continue
        else:
            op, props = target, e[2]
        if _has_options(op, props):
            row = grid.row(align=True)
            text = shown(label, None if room is None else room - OPTION_BOX)
            if dispatch:
                b = row.operator("surfcore.palette_tool", text=text, icon_value=ic)
                b.op, b.label, b.props = "surfcore.alias_dispatch", label, json.dumps({"name": label})
            else:
                b = row.operator(op, text=text, icon_value=ic)
                for k, v in props.items():
                    setattr(b, k, v)
            sub = row.row(align=True)
            sub.ui_units_x = 1.3
            ob = sub.operator(op, text="", icon='RADIOBUT_OFF')      # option box, as Alias' palette
            for k, v in props.items():
                setattr(ob, k, v)
            ob.sc_options_only = True
        elif dispatch:
            b = grid.operator("surfcore.palette_tool", text=shown(label, room), icon_value=ic)
            b.op, b.label, b.props = "surfcore.alias_dispatch", label, json.dumps({"name": label})
        else:
            b = grid.operator(op, text=shown(label, room), icon_value=ic)
            for k, v in props.items():
                setattr(b, k, v)


class SURFCORE_MT_palette_enum(bpy.types.Menu):
    """The kinds of a palette menu entry (Primitives)"""
    bl_label = "Primitives"

    def draw(self, context):
        self.layout.operator_enum("surfcore.primitive", "kind")


class _Tab:
    """A tab of the palette: a collapsible group drawn by SURFCORE_PT_palette (a layout panel, so that opening one
    tab can close the others, which Blender's registered panels do not allow)."""
    entries = ()
    tab = ""
    bl_label = ""
    open_default = False
    children = ()                       # tool boxes inside the tab (Curves: Keypoint, Blend Curve)

    def __init__(self, layout):
        self.layout = layout

    def draw(self, context):
        draw_entries(self.layout, context, self.entries)


class TabPick(_Tab):
    bl_label = "Pick"
    tab = "pick"
    open_default = True
    entries = PICK

    def draw(self, context):
        from . import importing
        sc_ = context.scene
        self.layout.prop(sc_, "surfcore_pick_mode", text="")
        draw_entries(self.layout, context, self.entries)
        if sc_.surfcore_pick_mode == "CHAIN":
            importing.draw_chain_settings(self.layout, sc_)


class TabTransform(_Tab):
    bl_label = "Transform"
    tab = "transform"
    entries = TRANSFORM


class TabCurves(_Tab):
    bl_label = "Curves"
    tab = "curves"
    entries = CURVES


class TabKeypoint(_Tab):
    bl_label = "Keypoint Curve Toolbox"
    tab = "keypoint"
    entries = KEYPOINT


class TabBlendCurve(_Tab):
    bl_label = "Blend Curve Toolbox"
    tab = "blend_curve"
    entries = BLEND_CURVE


class TabCurveEdit(_Tab):
    bl_label = "Curve Edit"
    tab = "curve_edit"
    entries = CURVE_EDIT


class TabObjectEdit(_Tab):
    bl_label = "Object Edit"
    tab = "object_edit"
    entries = OBJECT_EDIT

    def draw(self, context):
        draw_entries(self.layout, context, self.entries)
        self.layout.separator(factor=0.4)
        from .layersymm import draw_box
        draw_box(self.layout, context)
        draw_entries(self.layout, context, SYMMETRY_DISPLAY)
        from .groups import draw_box as _groups_box
        _groups_box(self.layout, context)
        from .menutools import draw_box as _menu_box
        _menu_box(self.layout, context)


class TabSurfaces(_Tab):
    bl_label = "Surfaces"
    tab = "surfaces"
    entries = SURFACES


class TabSurfaceEdit(_Tab):
    bl_label = "Surface Edit"
    tab = "surface_edit"
    entries = SURFACE_EDIT


class TabMesh(_Tab):
    bl_label = "Mesh"
    tab = "mesh"
    entries = MESH


class TabConstruction(_Tab):
    bl_label = "Construction"
    tab = "construction"
    entries = CONSTRUCTION


class TabLocators(_Tab):
    bl_label = "Locators"
    tab = "locators"
    entries = LOCATORS


class TabEvaluate(_Tab):
    bl_label = "Evaluate"
    tab = "evaluate"
    entries = EVALUATE

    def draw(self, context):
        sc_ = context.scene
        from .icons import icon
        draw_entries(self.layout, context, self.entries)
        self.layout.separator(factor=0.4)
        col = self.layout.box().column(align=True)
        col.prop(sc_, "surfcore_zebra", icon_value=icon("Zebra stripes"))
        if sc_.surfcore_zebra:
            box = col.box()
            box.prop(sc_, "surfcore_zebra_type")
            if sc_.surfcore_zebra_type.startswith("BW"):
                row = box.row(align=True)
                row.prop(sc_, "surfcore_zebra_color1", text="")
                row.prop(sc_, "surfcore_zebra_color2", text="")
                box.prop(sc_, "surfcore_zebra_thickness")
            box.prop(sc_, "surfcore_zebra_repeats")
            box.prop(sc_, "surfcore_zebra_ambient")
            box.prop(sc_, "surfcore_zebra_diffuse")
            box.prop(sc_, "surfcore_zebra_transp")
            box.prop(sc_, "surfcore_zebra_lock")
            box.prop(sc_, "surfcore_zebra_link_light")
        col.prop(sc_, "surfcore_curv_eval", icon_value=icon("Curvature Evaluation"))
        if sc_.surfcore_curv_eval:
            box = col.box()
            box.prop(sc_, "surfcore_curv_type")
            box.prop(sc_, "surfcore_curv_scale")
            limit = {"PMAX": "min", "PMIN": "max"}.get(sc_.surfcore_curv_type)          # (Alias: each for its own type only)
            if limit:
                row = box.row(align=True)
                row.prop(sc_, f"surfcore_curv_{limit}_on")
                sub = row.row(align=True)
                sub.active = getattr(sc_, f"surfcore_curv_{limit}_on")
                sub.prop(sc_, f"surfcore_curv_{limit}_radius", text="")
            box.prop(sc_, "surfcore_curv_ramp")
            sub = box.row()
            sub.active = not (limit and getattr(sc_, f"surfcore_curv_{limit}_on"))
            sub.prop(sc_, "surfcore_curv_bands")
            box.prop(sc_, "surfcore_eval_transp")
        col.prop(sc_, "surfcore_draft_eval", icon_value=icon("Draft Angle"))
        if sc_.surfcore_draft_eval:
            box = col.box()
            box.prop(sc_, "surfcore_draft_pos_on")
            sub = box.column(align=True)
            sub.active = sc_.surfcore_draft_pos_on
            sub.prop(sc_, "surfcore_draft_pos_angle")
            sub.prop(sc_, "surfcore_draft_pos_tol")
            box.prop(sc_, "surfcore_draft_neg_on")
            sub = box.column(align=True)
            sub.active = sc_.surfcore_draft_neg_on
            sub.prop(sc_, "surfcore_draft_neg_angle")
            sub.prop(sc_, "surfcore_draft_neg_tol")
            box.prop(sc_, "surfcore_draft_vector", text="")
            row = box.row(align=True)
            for ax in ("X", "Y", "Z", "VIEW"):
                row.operator("surfcore.draft_vector", text=ax.title() if ax == "VIEW" else ax).axis = ax
            box.operator("surfcore.draft_vector", text="Update From Selection").axis = "SELECTION"
            box.prop(sc_, "surfcore_eval_transp")
            box.operator("surfcore.draft_curves")
        col.prop(sc_, "surfcore_iso_eval", icon_value=icon("Isophotes"))
        if sc_.surfcore_iso_eval:
            box = col.box()
            row = box.row(align=True)
            row.prop(sc_, "surfcore_iso_base", text="")
            row.prop(sc_, "surfcore_iso_stripe", text="")
            box.prop(sc_, "surfcore_iso_count")
            box.prop(sc_, "surfcore_iso_thickness")
            box.prop(sc_, "surfcore_iso_sharpness")
            box.prop(sc_, "surfcore_iso_camera")
            sub = box.column(align=True)
            sub.active = not sc_.surfcore_iso_camera
            sub.prop(sc_, "surfcore_iso_vector", text="")
            row = sub.row(align=True)
            for ax in ("X", "Y", "Z"):
                row.operator("surfcore.iso_vector", text=ax).axis = ax
        col.prop(sc_, "surfcore_isoang_eval", icon_value=icon("Iso Angle"))
        if sc_.surfcore_isoang_eval:
            box = col.box()
            box.prop(sc_, "surfcore_isoang_type")
            if sc_.surfcore_isoang_type == "SINGLE":
                box.prop(sc_, "surfcore_isoang_width")
            else:
                box.prop(sc_, "surfcore_isoang_bands")
            box.prop(sc_, "surfcore_isoang_blur")
            box.prop(sc_, "surfcore_isoang_transp")
            sub = box.column(align=True)
            sub.prop(sc_, "surfcore_isoang_vector", text="")
            row = sub.row(align=True)
            for ax in ("X", "Y", "Z"):
                row.operator("surfcore.isoang_vector", text=ax).axis = ax
            sub.operator("surfcore.isoang_vector", text="Update From Selection").axis = "SELECTION"
            box.operator("surfcore.isoangle_curves")
        col.prop(sc_, "surfcore_tunnel", icon_value=icon("Light Tunnel"))
        if sc_.surfcore_tunnel:
            box = col.box()
            box.prop(sc_, "surfcore_tunnel_bands")
            box.prop(sc_, "surfcore_tunnel_width")
            box.prop(sc_, "surfcore_tunnel_fringe")
            box.prop(sc_, "surfcore_tunnel_intensity")
            box.prop(sc_, "surfcore_tunnel_color")
            box.prop(sc_, "surfcore_tunnel_transp")
            box.prop(sc_, "surfcore_tunnel_radius")
            box.prop(sc_, "surfcore_tunnel_length")
            box.row().prop(sc_, "surfcore_tunnel_axis", expand=True)
            box.prop(sc_, "surfcore_tunnel_centre", text="")
            box.operator("surfcore.center_tunnel")
        col.prop(sc_, "surfcore_usertex", icon_value=icon("User Defined Texture"))
        if sc_.surfcore_usertex:
            box = col.box()
            box.prop(sc_, "surfcore_usertex_source")
            if sc_.surfcore_usertex_source == "IMAGE":
                box.template_ID(sc_, "surfcore_usertex_image", open="image.open")
            box.prop(sc_, "surfcore_usertex_ambient")
            box.prop(sc_, "surfcore_usertex_diffuse")
            box.prop(sc_, "surfcore_usertex_transp")
            box.prop(sc_, "surfcore_usertex_repeats")
            box.prop(sc_, "surfcore_usertex_lock")
            box.prop(sc_, "surfcore_usertex_link_light")
        col.prop(sc_, "surfcore_boxmode", icon_value=icon("Box Mode"))
        if sc_.surfcore_boxmode:
            box = col.box()
            from .boxmode import draw_settings as _box_settings
            _box_settings(box, sc_)
        col.prop(sc_, "surfcore_orient", icon_value=icon("Show Orientation"))
        if sc_.surfcore_orient:
            col.box().prop(sc_, "surfcore_orient_mode", expand=True)
        col.prop(sc_, "surfcore_random_color", icon_value=icon("Random Color"))
        if sc_.surfcore_random_color:
            col.box().prop(sc_, "surfcore_random_saturation")
        col.prop(sc_, "surfcore_clay", icon_value=icon("Clay w/ AO"))
        if sc_.surfcore_clay:
            box = col.box()
            from .clayshade import draw_settings as _clay_settings
            _clay_settings(box, sc_)
        col.prop(sc_, "surfcore_combs", icon_value=icon("Curvature combs"))
        if sc_.surfcore_combs:
            col.prop(sc_, "surfcore_comb_dir", text="")
            col.prop(sc_, "surfcore_comb_count")
            col.prop(sc_, "surfcore_comb_scale")
            col.prop(sc_, "surfcore_comb_samples")
        if sc_.surfcore_vclip:
            from .visualclip import draw_box as _vclip_box
            _vclip_box(self.layout, context)


class TabSettings(_Tab):
    bl_label = "Settings"
    tab = "settings"

    def draw(self, context):
        sc_ = context.scene
        col = self.layout.column(align=True)
        col.operator("surfcore.mm_scene", icon='DRIVER_DISTANCE')
        p = context.preferences.addons[__package__].preferences
        row = self.layout.row(align=True)
        row.prop(p, "float_options")
        row.operator("surfcore.float_options", text="", icon='WINDOW')
        self.layout.prop(p, "palette_columns")
        col = self.layout.column(align=True)
        col.label(text="Mouse Button Mapping (Shift+Alt + mouse)")
        col.row(align=True).prop(p, "navigate", expand=True)
        col.prop(p, "dolly")
        col = self.layout.column(align=True)
        col.label(text="Tolerances")
        col.prop(sc_, "surfcore_tol_position")
        col.prop(sc_, "surfcore_tol_angle")
        col.prop(sc_, "surfcore_tol_curv")
        col = self.layout.column(align=True)
        col.label(text="Shift+Ctrl + mouse button: marking menus")
        col.operator("surfcore.mm_reload", icon='FILE_REFRESH')
        from .mmedit import draw_editor
        draw_editor(self.layout, context)
        col.operator("surfcore.unlink", icon='UNLINKED')
        self.layout.prop(sc_, "surfcore_isoparms")
        from .isoparms import draw_display_row
        draw_display_row(self.layout, context)
        from .history import draw_box as _history_box
        _history_box(self.layout, context)
        col.operator("surfcore.add_patch", icon='SURFACE_NSURFACE')


ALL_TABLES = (PICK, TRANSFORM, CURVES, KEYPOINT, BLEND_CURVE, CURVE_EDIT, OBJECT_EDIT, SYMMETRY_DISPLAY,
              SURFACES, SURFACE_EDIT,
              MESH, CONSTRUCTION, LOCATORS, EVALUATE)

TabCurves.children = (TabKeypoint, TabBlendCurve)

# Alias' palette order
TABS = (TabPick, TabTransform, TabCurves, TabCurveEdit, TabObjectEdit, TabSurfaces, TabSurfaceEdit, TabMesh,
        TabConstruction, TabLocators, TabEvaluate, TabSettings)
_ALL_TABS = TABS + (TabKeypoint, TabBlendCurve)
_TOP = tuple(t.tab for t in TABS)


def _close_others(tab):
    """One tab open at a time (user request 2026-12-10): opening a tab closes the others."""
    pg = bpy.context.window_manager.surfcore_palette
    for t in _TOP:
        if t != tab and getattr(pg, t):
            setattr(pg, t, False)
    _last_open[:] = [tab]
    for w in bpy.context.window_manager.windows:
        for a in w.screen.areas:
            if a.type == 'VIEW_3D':
                a.tag_redraw()


def _on_toggle(tab):
    def update(self, context):
        if tab in _TOP and getattr(self, tab):
            _close_others(tab)
    return update


_last_open = []


class SURFCORE_PG_palette(bpy.types.PropertyGroup):
    """Which palette tabs are open"""


SURFCORE_PG_palette.__annotations__ = {
    t.tab: bpy.props.BoolProperty(name=t.bl_label, default=t.open_default, update=_on_toggle(t.tab))
    for t in _ALL_TABS}


class SURFCORE_PT_palette(bpy.types.Panel):
    """Alias' palette: its tabs as collapsible groups, one open at a time"""
    bl_label = "Palette"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Surfacing"
    bl_parent_id = "SURFCORE_PT_panel"
    bl_options = {'HIDE_HEADER'}

    def draw(self, context):
        from .icons import icon
        pg = context.window_manager.surfcore_palette
        opened = [t for t in _TOP if getattr(pg, t)]
        if len(opened) > 1:
            # Blender may set the open state without calling the property's update (e.g. a drag over several
            # headers): keep the newest and close the others after this redraw (no writes while drawing)
            new = [t for t in opened if t not in _last_open]
            keep = new[-1] if new else opened[0]
            bpy.app.timers.register(lambda: _close_others(keep), first_interval=0.0)
        elif opened:
            _last_open[:] = opened
        for t in TABS:
            self._tab(context, self.layout, pg, t, icon)

    def _tab(self, context, layout, pg, t, icon):
        header, body = layout.panel_prop(pg, t.tab)
        header.label(text=t.bl_label, icon_value=icon("tab_" + t.tab))
        if body is None:
            return
        t(body).draw(context)
        for c in t.children:
            self._tab(context, body, pg, c, icon)


CLASSES = (SURFCORE_OT_alias_dispatch, SURFCORE_MT_palette_enum, SURFCORE_PG_palette, SURFCORE_PT_palette)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.WindowManager.surfcore_palette = bpy.props.PointerProperty(type=SURFCORE_PG_palette)


def unregister():
    if hasattr(bpy.types.WindowManager, "surfcore_palette"):
        del bpy.types.WindowManager.surfcore_palette
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
