// SPDX-License-Identifier: Apache-2.0
//! `surfcore`: NURBS core for an Alias-style Class-A surfacing add-on for Blender.
//!
//! Scope of this first version:
//! - B-spline basis functions and their derivatives (`basis`)
//! - NURBS curves and surfaces: evaluation, derivatives, curvature, knot insertion,
//!   reorientation, tessellation (`curve`, `surface`)
//! - Continuity measurement G0-G3 for curve joints and G0-G2 along surface edges (`continuity`)
//! - Align: match a slave curve/surface to a master with G0-G3 (`align`)
//! - IGES 5.3 export of curves (entity 126) and surfaces (entity 128) for checking in Alias (`iges`)
//!
//! The crate has no dependencies. Python bindings (PyO3/maturin) live in a
//! separate crate so this one builds anywhere.

pub mod adjacency;
pub mod align;
pub mod align_alias;
pub mod analytic;
pub mod align_face;
pub mod arc;
pub mod build;
pub mod basis;
mod blend_forms;
mod blend_forms_deg;
pub mod continuity;
pub mod curve;
pub mod curve_alias_fit;
pub mod curve_passes;
pub mod dense;
pub mod diagnose;
pub mod degree;
pub mod fit;
pub mod fillet_flow;
pub mod fillet_sections;
pub mod fillet_sets;
pub mod hollows;
pub mod iges;
pub mod iges_params;
pub mod iges_read;
pub mod meshops;
pub mod occlusion;
pub mod ops;
mod cdt;
pub mod par;
pub mod shell_topology;
pub mod sides;
pub mod step_read;
pub mod step_write;
pub mod stitch_caps;
pub mod stored;
pub mod surface;
pub mod surfcheck;
pub mod surfaces;
pub mod trimmesh;
pub mod vec3;
pub mod visible;
pub mod wallside;

pub use align::{align_curve, align_surface, blend_curve, blend_curve_degree, blend_curve_shaped, blend_surface, blend_surface_arc, TangentLaw, AlignOptions, AlignResult};
pub use continuity::{curve_joint, surface_edge, EdgeReport, End, JointReport, Level, Tolerances};
pub use curve::NurbsCurve;
pub use fit::{cv_curve, interpolate, Spacing};
pub use degree::{curve_with_degree, surface_with_degree};
pub use arc::{arc_three_points, bridge_arc, bridge_arc_degree, fillet_arc, circle_open, circle_periodic, circle_through, ellipse_periodic};
pub use surface::{Edge, NurbsSurface};
pub use vec3::Vec3;

#[derive(Debug, Clone, PartialEq)]
pub enum Error {
    /// Input geometry or options are not valid for the requested operation.
    Invalid(String),
}

impl std::fmt::Display for Error {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Error::Invalid(m) => write!(f, "{m}"),
        }
    }
}

impl std::error::Error for Error {}
