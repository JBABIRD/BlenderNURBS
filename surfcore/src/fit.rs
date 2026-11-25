// SPDX-License-Identifier: Apache-2.0
//! Curve construction from points: the maths behind Alias' New CV Curve and
//! New Edit Point Curve.
//!
//! * [`cv_curve`]: the clicked points are the control points; knots are clamped,
//!   either uniform (whole numbers 0, 1, 2, ...) or chord-length spaced.
//! * [`interpolate`]: the clicked points are edit points the curve passes
//!   through, at its knots. A degree-p curve through n points has n-1 spans and
//!   n+p-1 control points, so p-1 end conditions are needed. As in Alias (end
//!   tangents "Free"), the curve leaves each end along the tangent of the circle
//!   through the first (last) three edit points, with a derivative of one model
//!   unit per unit of chord length. Measured against Alias 2027: same CVs to the
//!   4 decimals Alias shows (degree 3, chord spacing). Higher degrees add zero
//!   higher derivatives at the ends (not yet checked against Alias).
//!   Degree 1 is the polyline itself.

use crate::basis::{basis_derivatives, find_span};
use crate::curve::NurbsCurve;
use crate::vec3::Vec3;
use crate::Error;

/// How parameters (and so knots) are spaced along the points.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Spacing {
    /// Whole numbers: 0, 1, 2, ...
    Uniform,
    /// Cumulative straight-line distance between the points, in model units.
    Chord,
    /// Cumulative square root of the distances (robust for very uneven spacing).
    Centripetal,
}

/// Parameters of the points, starting at 0.
pub fn parameters(points: &[Vec3], spacing: Spacing) -> Result<Vec<f64>, Error> {
    let mut t = vec![0.0; points.len()];
    for k in 1..points.len() {
        let d = points[k].distance(points[k - 1]);
        let step = match spacing {
            Spacing::Uniform => 1.0,
            Spacing::Chord => d,
            Spacing::Centripetal => d.sqrt(),
        };
        if spacing != Spacing::Uniform && !(step > 0.0) {
            return Err(Error::Invalid(format!("points {} and {} coincide", k - 1, k)));
        }
        t[k] = t[k - 1] + step;
    }
    Ok(t)
}

/// Curve whose control points are `points`. Progressive degree: with fewer than
/// degree+1 points the degree drops to points-1, as Alias shows a curve in progress.
pub fn cv_curve(points: &[Vec3], degree: usize, spacing: Spacing) -> Result<NurbsCurve, Error> {
    if points.len() < 2 {
        return Err(Error::Invalid("a curve needs at least 2 control points".into()));
    }
    if degree == 0 {
        return Err(Error::Invalid("degree must be at least 1".into()));
    }
    let n = points.len();
    let p = degree.min(n - 1);
    // Knot spans: n - p. Interior knots by averaging the point parameters (de Boor),
    // which for uniform spacing gives whole numbers.
    let spans = n - p;
    let interior: Vec<f64> = match spacing {
        Spacing::Uniform => (1..spans).map(|i| i as f64).collect(),
        _ => {
            let t = parameters(points, spacing)?;
            (1..spans).map(|j| t[j..j + p].iter().sum::<f64>() / p as f64).collect()
        }
    };
    let (a, b) = match spacing {
        Spacing::Uniform => (0.0, spans as f64),
        _ => {
            let t = parameters(points, spacing)?;
            (0.0, t[n - 1])
        }
    };
    let mut knots = vec![a; p + 1];
    knots.extend(interior);
    knots.extend(std::iter::repeat(b).take(p + 1));
    NurbsCurve::new(p, knots, points.to_vec(), None)
}

/// Curve of the given degree that passes through `points` (edit points) at its knots.
pub fn interpolate(points: &[Vec3], degree: usize, spacing: Spacing) -> Result<NurbsCurve, Error> {
    let n = points.len();
    if n < 2 {
        return Err(Error::Invalid("a curve needs at least 2 edit points".into()));
    }
    if degree == 0 {
        return Err(Error::Invalid("degree must be at least 1".into()));
    }
    let p = degree;
    let t = parameters(points, spacing)?;
    let mut knots = vec![t[0]; p + 1];
    knots.extend_from_slice(&t[1..n - 1]);
    knots.extend(std::iter::repeat(t[n - 1]).take(p + 1));
    let m = n + p - 1; // control points
    if p == 1 {
        return NurbsCurve::new(1, knots, points.to_vec(), None);
    }
    // Rows: n interpolation conditions + (p-1) end conditions.
    let mut rows: Vec<(Vec<f64>, Vec3)> = Vec::with_capacity(m);
    for k in 0..n {
        rows.push((basis_row(&knots, p, m, t[k], 0), points[k]));
    }
    // End tangents: circle through three edit points, derivative length = chord / parameter step.
    let speed_start = points[1].distance(points[0]) / (t[1] - t[0]);
    let speed_end = points[n - 1].distance(points[n - 2]) / (t[n - 1] - t[n - 2]);
    let tan_start = end_tangent(points[0], points[1], if n > 2 { Some(points[2]) } else { None });
    let tan_end = end_tangent(points[n - 1], points[n - 2], if n > 2 { Some(points[n - 3]) } else { None }) * -1.0;
    rows.push((basis_row(&knots, p, m, t[0], 1), tan_start * speed_start));
    if rows.len() < m {
        rows.push((basis_row(&knots, p, m, t[n - 1], 1), tan_end * speed_end));
    }
    // Degree 5 and 7: further derivatives vanish, alternately at start and end.
    let mut order = 2;
    let mut at_start = true;
    while rows.len() < m {
        let u = if at_start { t[0] } else { t[n - 1] };
        rows.push((basis_row(&knots, p, m, u, order), Vec3::new(0.0, 0.0, 0.0)));
        if !at_start {
            order += 1;
        }
        at_start = !at_start;
    }
    let cvs = solve(rows, m)?;
    NurbsCurve::new(p, knots, cvs, None)
}

/// Unit tangent at `a` of the circle through a, b, c (pointing towards b).
/// Straight when c is missing or the three points are collinear.
fn end_tangent(a: Vec3, b: Vec3, c: Option<Vec3>) -> Vec3 {
    let ab = b - a;
    let straight = ab / ab.norm();
    let Some(c) = c else { return straight };
    let ac = c - a;
    let nrm = ab.cross(ac);
    let nn = nrm.norm2();
    if nn <= 1e-24 * ab.norm2() * ac.norm2() {
        return straight;
    }
    // circumcentre relative to a
    let r = (nrm.cross(ab) * ac.norm2() + ac.cross(nrm) * ab.norm2()) / (2.0 * nn);
    let mut tan = nrm.cross(r * -1.0);
    tan = tan / tan.norm();
    if tan.dot(ab) < 0.0 {
        tan = tan * -1.0;
    }
    tan
}

/// Row of the collocation matrix: the `der`-th derivative of every basis function at u.
pub(crate) fn basis_row(knots: &[f64], p: usize, m: usize, u: f64, der: usize) -> Vec<f64> {
    let span = find_span(knots, p, m, u);
    let d = basis_derivatives(knots, p, span, u, der.min(p));
    let mut row = vec![0.0; m];
    if der <= p {
        for r in 0..=p {
            row[span - p + r] = d[der][r];
        }
    }
    row
}

/// Dense Gaussian elimination with partial pivoting (systems are small: one row per point).
pub(crate) fn solve(mut rows: Vec<(Vec<f64>, Vec3)>, m: usize) -> Result<Vec<Vec3>, Error> {
    for c in 0..m {
        let piv = (c..m)
            .max_by(|&a, &b| rows[a].0[c].abs().partial_cmp(&rows[b].0[c].abs()).unwrap())
            .unwrap();
        if rows[piv].0[c].abs() < 1e-14 {
            return Err(Error::Invalid("the points do not define a curve (singular system)".into()));
        }
        rows.swap(c, piv);
        let (pivot_row, pivot_rhs) = (rows[c].0.clone(), rows[c].1);
        for r in 0..m {
            if r == c {
                continue;
            }
            let f = rows[r].0[c] / pivot_row[c];
            if f != 0.0 {
                for k in c..m {
                    rows[r].0[k] -= f * pivot_row[k];
                }
                rows[r].1 = rows[r].1 - pivot_rhs * f;
            }
        }
    }
    Ok((0..m).map(|c| rows[c].1 / rows[c].0[c]).collect())
}
