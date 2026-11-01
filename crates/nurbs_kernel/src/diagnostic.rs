// SPDX-License-Identifier: MIT
//! Endpoint measurements in mm/radians, with explicit oriented tangents.
use crate::{failed, invalid, Curve, Error};

#[derive(Clone, Copy, Debug)]
pub enum Endpoint {
    Start,
    End,
}

/// Thresholds are caller policy, not kernel accuracy tolerances.
/// speed_floor_mm is the minimum norm of dC/dt for normalized t in [0,1].
#[derive(Clone, Copy, Debug)]
pub struct Policy {
    pub speed_floor_mm: f64,
    pub gap_mm: Option<f64>,
    pub angle_rad: Option<f64>,
}

#[derive(Clone, Debug)]
pub struct Diagnostic {
    pub gap_mm: f64,
    pub angle_rad: Option<f64>,
    pub speed_a_mm: f64,
    pub speed_b_mm: f64,
    pub gap_pass: Option<bool>,
    pub tangent_pass: Option<bool>,
    pub singular: bool,
}

fn norm(v: [f64; 3]) -> f64 {
    v[0].hypot(v[1]).hypot(v[2])
}

fn endpoint(
    curve: &Curve,
    end: Endpoint,
    orientation: i8,
) -> Result<([f64; 3], [f64; 3], f64), Error> {
    if orientation != 1 && orientation != -1 {
        return Err(invalid("tangent orientation must be +1 or -1"));
    }
    let (a, b) = curve.domain();
    // At an open clamped endpoint the derivative is proportional to the first
    // (or last) control edge. Exact coincidence is analytically stationary,
    // regardless of rational weights; do not mistake quotient cancellation noise
    // for a tangent. This uses exact data equality, never an inferred tolerance.
    let points = curve.points_mm();
    let stationary = match end {
        Endpoint::Start => points[0] == points[1],
        Endpoint::End => points[points.len() - 2] == points[points.len() - 1],
    };
    let jet = curve.evaluate(
        match end {
            Endpoint::Start => a,
            Endpoint::End => b,
        },
        if stationary { 0 } else { 1 },
        None,
    )?;
    let derivative = if stationary {
        [0.0; 3]
    } else {
        jet.first
            .ok_or_else(|| failed("missing requested derivative"))?
    };
    let speed = norm(derivative) * (b - a);
    if !speed.is_finite() {
        return Err(failed("normalized endpoint speed overflow"));
    }
    let length = norm(derivative);
    let tangent = if length == 0.0 {
        [0.0; 3]
    } else {
        derivative.map(|x| x / length * f64::from(orientation))
    };
    Ok((jet.position_mm, tangent, speed))
}

/// Measures endpoints in a common mm document frame. No seam orientation inference.
/// Degenerate derivatives keep the gap but return singular with no angle/pass claim.
/// Missing thresholds give observations only; no whole-curve continuity claim.
pub fn endpoints(
    a: &Curve,
    a_end: Endpoint,
    a_orientation: i8,
    b: &Curve,
    b_end: Endpoint,
    b_orientation: i8,
    policy: Policy,
) -> Result<Diagnostic, Error> {
    if !policy.speed_floor_mm.is_finite()
        || policy.speed_floor_mm < 0.0
        || policy.gap_mm.is_some_and(|x| !x.is_finite() || x < 0.0)
        || policy
            .angle_rad
            .is_some_and(|x| !x.is_finite() || !(0.0..=std::f64::consts::PI).contains(&x))
    {
        return Err(invalid(
            "finite nonnegative mm/radian thresholds required; angle <= pi",
        ));
    }
    let (pa, ta, sa) = endpoint(a, a_end, a_orientation)?;
    let (pb, tb, sb) = endpoint(b, b_end, b_orientation)?;
    let gap = norm(std::array::from_fn(|i| pa[i] - pb[i]));
    if !gap.is_finite() {
        return Err(failed("endpoint gap overflow"));
    }
    let singular = sa <= policy.speed_floor_mm || sb <= policy.speed_floor_mm;
    let angle = if singular {
        None
    } else {
        let cross = [
            ta[1] * tb[2] - ta[2] * tb[1],
            ta[2] * tb[0] - ta[0] * tb[2],
            ta[0] * tb[1] - ta[1] * tb[0],
        ];
        Some(norm(cross).atan2(ta.iter().zip(tb).map(|(x, y)| x * y).sum()))
    };
    Ok(Diagnostic {
        gap_mm: gap,
        angle_rad: angle,
        speed_a_mm: sa,
        speed_b_mm: sb,
        gap_pass: policy.gap_mm.map(|x| gap <= x),
        tangent_pass: angle.zip(policy.angle_rad).map(|(x, limit)| x <= limit),
        singular,
    })
}
