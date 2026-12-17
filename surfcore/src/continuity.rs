// SPDX-License-Identifier: Apache-2.0
//! Continuity measurement between curves and between surface edges.
//!
//! These checks are the add-on's own reading. They are not independent proof:
//! the plan requires the same cases to pass Alias's Surface Continuity check.

use crate::curve::{CurveFrame, NurbsCurve};
use crate::surface::{Edge, NurbsSurface};
use crate::Vec3;

/// Continuity level, ordered: G0 < G1 < G2 < G3.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Level {
    /// Not even touching within tolerance.
    None,
    G0,
    G1,
    G2,
    G3,
}

impl Level {
    pub fn order(self) -> Option<usize> {
        match self {
            Level::None => None,
            Level::G0 => Some(0),
            Level::G1 => Some(1),
            Level::G2 => Some(2),
            Level::G3 => Some(3),
        }
    }
}

/// Tolerances for classifying a joint.
///
/// The defaults are placeholders. Set them to the values in your Alias
/// Construction Options before comparing results with Alias.
#[derive(Clone, Copy, Debug)]
pub struct Tolerances {
    /// Maximum position gap (model units, e.g. mm).
    pub position: f64,
    /// Maximum tangent / normal angle in degrees.
    pub tangent_deg: f64,
    /// Maximum relative curvature difference (0.005 = 0.5 %).
    pub curvature_rel: f64,
    /// Curvatures below this are treated as flat (1/model units).
    pub curvature_floor: f64,
    /// Maximum relative difference of curvature variation (G3).
    pub g3_rel: f64,
}

impl Default for Tolerances {
    fn default() -> Self {
        Tolerances { position: 0.001, tangent_deg: 0.01, curvature_rel: 0.005, curvature_floor: 1e-6, g3_rel: 0.01 }
    }
}

/// Which end of a curve takes part in a joint.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum End {
    Start,
    End,
}

#[derive(Clone, Copy, Debug)]
pub struct JointReport {
    pub position_gap: f64,
    pub tangent_angle_deg: f64,
    pub curvature_a: f64,
    pub curvature_b: f64,
    /// |K_a - K_b| / max(|K_a|, |K_b|) for the curvature vectors K.
    pub curvature_rel_diff: f64,
    pub dkappa_ds_a: f64,
    pub dkappa_ds_b: f64,
    pub g3_rel_diff: f64,
    pub torsion_a: f64,
    pub torsion_b: f64,
    pub level: Level,
}

fn end_param(c: &NurbsCurve, e: End) -> f64 {
    match e {
        End::Start => c.domain().0,
        End::End => c.domain().1,
    }
}

/// Frame with the tangent pointing *along the travel direction*: for curve `a`
/// travel runs into the joint, for curve `b` it runs away from it.
fn travel_frame(c: &NurbsCurve, e: End, into_joint: bool) -> CurveFrame {
    let mut f = c.frame(end_param(c, e));
    let forward = matches!((e, into_joint), (End::End, true) | (End::Start, false));
    if !forward {
        f.tangent = -f.tangent;
        f.d1 = -f.d1;
        f.dkappa_ds = -f.dkappa_ds;
        // curvature vector and torsion are independent of direction
    }
    f
}

fn rel(a: f64, b: f64, floor: f64) -> f64 {
    let m = a.abs().max(b.abs());
    if m <= floor {
        0.0
    } else {
        (a - b).abs() / m
    }
}

fn polygon_length(c: &NurbsCurve) -> f64 {
    c.points.windows(2).map(|w| w[0].distance(w[1])).sum()
}

/// Continuity where curve `a` (at `end_a`) meets curve `b` (at `end_b`).
pub fn curve_joint(a: &NurbsCurve, end_a: End, b: &NurbsCurve, end_b: End, tol: &Tolerances) -> JointReport {
    let fa = travel_frame(a, end_a, true);
    let fb = travel_frame(b, end_b, false);
    let gap = fa.point.distance(fb.point);
    let angle = fa.tangent.angle_deg(fb.tangent);
    let kmax = fa.curvature.max(fb.curvature);
    let curvature_rel_diff = if kmax <= tol.curvature_floor {
        0.0
    } else {
        (fa.curvature_vector - fb.curvature_vector).norm() / kmax
    };
    // a change of curvature or a torsion that turns less than 1e-6 rad over the shorter curve is the rounding of the CVs, not shape
    // (a straight joint was G3 or G2 by chance)
    let size = polygon_length(a).min(polygon_length(b));
    let per_length = if size > 0.0 { 1e-6 / size } else { 0.0 };
    // dkappa/ds has units 1/L^2; compare against kappa^2 as a natural scale as well
    let g3_scale = fa.dkappa_ds.abs().max(fb.dkappa_ds.abs()).max(kmax * kmax);
    let g3_floor = (tol.curvature_floor * tol.curvature_floor).max(if size > 0.0 { per_length / size } else { 0.0 });
    let g3_rel_diff = if g3_scale <= g3_floor {
        0.0
    } else {
        (fa.dkappa_ds - fb.dkappa_ds).abs() / g3_scale
    };
    let torsion_ok = kmax <= tol.curvature_floor || rel(fa.torsion, fb.torsion, per_length.max(1e-9)) <= tol.g3_rel;

    let mut level = Level::None;
    if gap <= tol.position {
        level = Level::G0;
        if angle <= tol.tangent_deg {
            level = Level::G1;
            if curvature_rel_diff <= tol.curvature_rel {
                level = Level::G2;
                if g3_rel_diff <= tol.g3_rel && torsion_ok {
                    level = Level::G3;
                }
            }
        }
    }
    JointReport {
        position_gap: gap,
        tangent_angle_deg: angle,
        curvature_a: fa.curvature,
        curvature_b: fb.curvature,
        curvature_rel_diff,
        dkappa_ds_a: fa.dkappa_ds,
        dkappa_ds_b: fb.dkappa_ds,
        g3_rel_diff,
        torsion_a: fa.torsion,
        torsion_b: fb.torsion,
        level,
    }
}

#[derive(Clone, Copy, Debug)]
pub struct EdgeSample {
    pub point: Vec3,
    pub position_gap: f64,
    pub normal_angle_deg: f64,
    /// Normal curvature across the boundary on each side (sign follows surface a's normal).
    pub cross_curvature_a: f64,
    pub cross_curvature_b: f64,
    pub curvature_rel_diff: f64,
}

#[derive(Clone, Debug)]
pub struct EdgeReport {
    pub samples: Vec<EdgeSample>,
    pub max_position_gap: f64,
    pub max_normal_angle_deg: f64,
    pub max_curvature_rel_diff: f64,
    /// True when the two surfaces' normals point to opposite sides.
    pub normals_opposed: bool,
    /// Worst level over all samples (surface checks go up to G2).
    pub level: Level,
}

/// Continuity along the shared boundary of surface `a` (edge `edge_a`) and
/// surface `b` (edge `edge_b`), sampled at `samples` points along a's edge.
/// Points on b are found by closest-point projection onto b's edge curve.
pub fn surface_edge(a: &NurbsSurface, edge_a: Edge, b: &NurbsSurface, edge_b: Edge, samples: usize, tol: &Tolerances) -> EdgeReport {
    let ca = a.edge_curve(edge_a);
    let cb = b.edge_curve(edge_b);
    let (t0, t1) = ca.domain();
    let n = samples.max(2);
    let mut out = Vec::with_capacity(n);
    let mut opposed_votes = 0i32;
    for k in 0..n {
        let t = t0 + (t1 - t0) * k as f64 / (n - 1) as f64;
        let (ua, va) = a.edge_uv(edge_a, t);
        let fa = a.frame(ua, va);
        let tb = cb.closest_param(fa.point);
        let (ub, vb) = b.edge_uv(edge_b, tb);
        let fb = b.frame(ub, vb);
        let gap = fa.point.distance(fb.point);
        let dot = fa.normal.dot(fb.normal);
        if dot < 0.0 {
            opposed_votes += 1;
        } else {
            opposed_votes -= 1;
        }
        let angle = fa.normal.angle_deg(if dot < 0.0 { -fb.normal } else { fb.normal });
        // cross-boundary direction: in a's tangent plane, perpendicular to the edge
        let edge_dir = ca.derivatives(t, 1)[1];
        let cross_dir = fa.normal.cross(edge_dir);
        let ka = fa.normal_curvature(cross_dir);
        // project the same direction into b's tangent plane
        let cross_b = cross_dir - fb.normal * cross_dir.dot(fb.normal);
        let mut kb = fb.normal_curvature(cross_b);
        if dot < 0.0 {
            kb = -kb;
        }
        let crel = rel(ka, kb, tol.curvature_floor);
        out.push(EdgeSample {
            point: fa.point,
            position_gap: gap,
            normal_angle_deg: angle,
            cross_curvature_a: ka,
            cross_curvature_b: kb,
            curvature_rel_diff: crel,
        });
    }
    let max_gap = out.iter().map(|s| s.position_gap).fold(0.0, f64::max);
    let max_angle = out.iter().map(|s| s.normal_angle_deg).fold(0.0, f64::max);
    let max_crel = out.iter().map(|s| s.curvature_rel_diff).fold(0.0, f64::max);
    let mut level = Level::None;
    if max_gap <= tol.position {
        level = Level::G0;
        if max_angle <= tol.tangent_deg {
            level = Level::G1;
            if max_crel <= tol.curvature_rel {
                level = Level::G2;
            }
        }
    }
    EdgeReport {
        samples: out,
        max_position_gap: max_gap,
        max_normal_angle_deg: max_angle,
        max_curvature_rel_diff: max_crel,
        normals_opposed: opposed_votes > 0,
        level,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn detects_g1_but_not_g2() {
        // Two cubic Beziers meeting at the origin with a shared tangent but different curvature.
        let a = NurbsCurve::bezier(vec![
            Vec3::new(-3.0, 1.0, 0.0),
            Vec3::new(-2.0, 0.0, 0.0),
            Vec3::new(-1.0, 0.0, 0.0),
            Vec3::new(0.0, 0.0, 0.0),
        ])
        .unwrap();
        let b = NurbsCurve::bezier(vec![
            Vec3::new(0.0, 0.0, 0.0),
            Vec3::new(1.0, 0.0, 0.0),
            Vec3::new(2.0, 0.5, 0.0),
            Vec3::new(3.0, 2.0, 0.0),
        ])
        .unwrap();
        let r = curve_joint(&a, End::End, &b, End::Start, &Tolerances::default());
        assert_eq!(r.level, Level::G1);
        // swapping ends of b (joint at b's end) must give the same verdict
        let r2 = curve_joint(&a, End::End, &b.reversed(), End::End, &Tolerances::default());
        assert_eq!(r2.level, Level::G1);
        assert!((r.tangent_angle_deg - r2.tangent_angle_deg).abs() < 1e-9);
    }

    #[test]
    fn straight_joints_are_g3_whatever_the_rounding() {
        // collinear CVs at places that are no round numbers: the change of curvature is rounding only (metres)
        for i in 0..200 {
            let (x, y) = (0.0137 * i as f64, 0.0071 * i as f64);
            let d = Vec3::new((0.1 * i as f64).cos(), (0.1 * i as f64).sin(), 0.3);
            let at = |s: f64| Vec3::new(x, y, 0.0) + d * s;
            let a = NurbsCurve::bezier(vec![at(0.0), at(0.06)]).unwrap();
            let end = at(0.13) + Vec3::new(0.02, -0.01, 0.03);
            let b = NurbsCurve::bezier(vec![at(0.06), at(0.0667), at(0.0811), at(0.0973), at(0.113), end]).unwrap();
            assert_eq!(curve_joint(&a, End::End, &b, End::Start, &Tolerances::default()).level, Level::G3, "{i}");
        }
        // a real change of curvature stays G2, small as it is
        let a = NurbsCurve::bezier(vec![Vec3::new(-0.06, 0.0, 0.0), Vec3::ZERO]).unwrap();
        let b = NurbsCurve::bezier(vec![Vec3::ZERO, Vec3::new(0.02, 0.0, 0.0), Vec3::new(0.04, 0.0, 0.0), Vec3::new(0.06, 1e-5, 0.0)]).unwrap();
        assert_eq!(curve_joint(&a, End::End, &b, End::Start, &Tolerances::default()).level, Level::G2);
    }

    #[test]
    fn detects_kink() {
        let a = NurbsCurve::bezier(vec![Vec3::new(-1.0, 0.0, 0.0), Vec3::new(0.0, 0.0, 0.0)]).unwrap();
        let b = NurbsCurve::bezier(vec![Vec3::new(0.0, 0.0, 0.0), Vec3::new(1.0, 1.0, 0.0)]).unwrap();
        let r = curve_joint(&a, End::End, &b, End::Start, &Tolerances::default());
        assert_eq!(r.level, Level::G0);
        assert!((r.tangent_angle_deg - 45.0).abs() < 1e-9);
    }
}
