// SPDX-License-Identifier: MIT
//! Immutable rational curves in millimeters. No Python or Blender dependency.
//! Basis recurrence: Cox–de Boor; derivatives from the differentiated recurrence.
//! Rational derivatives follow W*C' = A' - W'*C and
//! W*C'' = A'' - 2*W'*C' - W''*C (The NURBS Book, Piegl/Tiller, 2nd ed., ch. 2–4).
#![forbid(unsafe_code)]

use std::fmt;
pub mod diagnostic;
mod serialization;
pub mod wire;

/// Public failure categories; absence of a value never denotes successful geometry.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Status {
    Invalid,
    Unsupported,
    Singular,
    Failed,
}

#[derive(Clone, Debug, PartialEq)]
pub struct Error {
    pub status: Status,
    pub message: &'static str,
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{:?}: {}", self.status, self.message)
    }
}
impl std::error::Error for Error {}

fn invalid(message: &'static str) -> Error {
    Error {
        status: Status::Invalid,
        message,
    }
}
fn unsupported(message: &'static str) -> Error {
    Error {
        status: Status::Unsupported,
        message,
    }
}
fn failed(message: &'static str) -> Error {
    Error {
        status: Status::Failed,
        message,
    }
}

// Exact IEEE-754 underflow checks, not adjustable numerical tolerances. Signed
// derivative cancellation is allowed; only nonzero operands rounding to zero fail.
fn product(a: f64, b: f64) -> Result<f64, Error> {
    let value = a * b;
    if !value.is_finite() || (a != 0.0 && b != 0.0 && value == 0.0) {
        Err(unsupported(
            "intermediate product outside f64 conditioning envelope",
        ))
    } else {
        Ok(value)
    }
}
fn quotient(a: f64, b: f64) -> Result<f64, Error> {
    let value = a / b;
    if !value.is_finite() || (a != 0.0 && value == 0.0) {
        Err(unsupported(
            "intermediate quotient outside f64 conditioning envelope",
        ))
    } else {
        Ok(value)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Side {
    Left,
    Right,
}

/// Finite successful jet: positions in mm; derivatives in mm per stored parameter^order.
/// Orders not requested are absent, not zero-filled success values.
#[derive(Clone, Debug)]
pub struct Jet {
    pub position_mm: [f64; 3],
    pub first: Option<[f64; 3]>,
    pub second: Option<[f64; 3]>,
}

/// Validated immutable open clamped, positive-weight curve of degree 1..=5.
/// Geometry contains no entity IDs: the domain layer owns identity/revision history.
#[derive(Clone, Debug)]
pub struct Curve {
    degree: usize,
    points_mm: Vec<[f64; 3]>,
    weights: Vec<f64>,
    knots: Vec<f64>,
}

impl Curve {
    /// Owns input data. Invalid shape/data is rejected before constructing a value.
    /// Finite valid unclamped/periodic representations are unsupported in M1.
    pub fn new(
        degree: usize,
        points_mm: Vec<[f64; 3]>,
        weights: Vec<f64>,
        knots: Vec<f64>,
        periodic: bool,
    ) -> Result<Self, Error> {
        let n = points_mm.len();
        if degree == 0 {
            return Err(invalid("degree must be positive"));
        }
        if degree > 5 {
            return Err(unsupported("M1 supports degrees 1 through 5"));
        }
        if n < degree + 1 || weights.len() != n || knots.len() != n + degree + 1 {
            return Err(invalid("control point, weight or full-knot count mismatch"));
        }
        if !points_mm.iter().flatten().all(|v| v.is_finite())
            || !knots.iter().all(|v| v.is_finite())
            || !weights.iter().all(|v| v.is_finite() && *v > 0.0)
        {
            return Err(invalid(
                "finite coordinates/knots and positive finite weights required",
            ));
        }
        if knots.windows(2).any(|w| w[0] > w[1]) || knots[degree] >= knots[n] {
            return Err(invalid(
                "knots must be nondecreasing with nonempty active domain",
            ));
        }
        let mut multiplicity = 1;
        for pair in knots.windows(2) {
            multiplicity = if pair[0] == pair[1] {
                multiplicity + 1
            } else {
                1
            };
            if multiplicity > degree + 1 {
                return Err(invalid("knot multiplicity exceeds degree+1"));
            }
        }
        if periodic {
            return Err(unsupported("periodic curves are outside M1"));
        }
        if knots[..=degree].iter().any(|v| *v != knots[degree])
            || knots[n..].iter().any(|v| *v != knots[n])
        {
            return Err(unsupported("only open clamped curves are supported"));
        }
        Ok(Self {
            degree,
            points_mm,
            weights,
            knots,
        })
    }

    pub fn degree(&self) -> usize {
        self.degree
    }
    pub fn points_mm(&self) -> &[[f64; 3]] {
        &self.points_mm
    }
    pub fn weights(&self) -> &[f64] {
        &self.weights
    }
    pub fn knots(&self) -> &[f64] {
        &self.knots
    }
    pub fn domain(&self) -> (f64, f64) {
        (self.knots[self.degree], self.knots[self.points_mm.len()])
    }

    /// Analytic jet, order 0..=2, exact left/right knot limits without epsilon offsets.
    /// At insufficient-continuity interior knots a side is required. Endpoints are inward.
    /// Rejects normalization collapse, underflowed weight ratios and nonfinite arithmetic;
    /// coordinate spacing must fit 1e-11 times the maximum displacement from P[0].
    /// Larger world offsets require a document local frame. This admission check
    /// uses the approved position budget and does not certify arbitrary conditioning.
    pub fn evaluate(&self, u: f64, order: usize, side: Option<Side>) -> Result<Jet, Error> {
        if order > 2 {
            return Err(unsupported("derivative orders above two are outside M1"));
        }
        let (a, b) = self.domain();
        if !u.is_finite() || u < a || u > b {
            return Err(invalid("parameter outside closed active domain"));
        }
        if (u == a && side == Some(Side::Left)) || (u == b && side == Some(Side::Right)) {
            return Err(invalid("outward endpoint limit is undefined"));
        }
        let multiplicity = self.knots.iter().filter(|v| **v == u).count();
        if u > a
            && u < b
            && multiplicity > 0
            && order + multiplicity > self.degree
            && side.is_none()
        {
            return Err(invalid(
                "explicit side required at insufficient-continuity knot",
            ));
        }
        let p = self.degree;
        let n = self.points_mm.len();
        let use_left = u == b || side == Some(Side::Left);
        let span = (p..n)
            .find(|i| {
                if use_left {
                    self.knots[*i] < u && u <= self.knots[*i + 1]
                } else {
                    self.knots[*i] <= u && u < self.knots[*i + 1]
                }
            })
            .ok_or_else(|| failed("no nonzero knot span for requested side"))?;
        let width = b - a;
        if !width.is_finite() {
            return Err(unsupported("domain width overflows f64"));
        }
        let t = (u - a) / width;
        let k: Vec<f64> = self.knots.iter().map(|v| (*v - a) / width).collect();
        if k.windows(2)
            .zip(self.knots.windows(2))
            .any(|(x, y)| y[0] < y[1] && x[0] >= x[1])
            || !k.iter().all(|v| v.is_finite())
        {
            return Err(unsupported("knot normalization loses distinct spans"));
        }
        if u > self.knots[span] && u < self.knots[span + 1] && !(k[span] < t && t < k[span + 1]) {
            return Err(unsupported(
                "parameter normalization loses interior location",
            ));
        }
        // For each degree retain value, first and second derivatives of every basis.
        let mut basis = vec![[0.0; 3]; k.len() - 1];
        basis[span][0] = 1.0;
        for d in 1..=p {
            let mut next = vec![[0.0; 3]; basis.len() - 1];
            for i in 0..next.len() {
                let dl = k[i + d] - k[i];
                let dr = k[i + d + 1] - k[i + 1];
                if dl > 0.0 {
                    next[i][0] += (t - k[i]) / dl * basis[i][0];
                    next[i][1] += d as f64 / dl * basis[i][0];
                    next[i][2] += d as f64 / dl * basis[i][1];
                }
                if dr > 0.0 {
                    next[i][0] += (k[i + d + 1] - t) / dr * basis[i + 1][0];
                    next[i][1] -= d as f64 / dr * basis[i + 1][0];
                    next[i][2] -= d as f64 / dr * basis[i + 1][1];
                }
            }
            basis = next;
        }
        let origin = self.points_mm[0];
        let mut length = 0.0_f64;
        for point in &self.points_mm {
            for (x, o) in point.iter().zip(origin) {
                let difference = (*x - o).abs();
                if !difference.is_finite() {
                    return Err(unsupported(
                        "control extent overflows; use a local document frame",
                    ));
                }
                length = length.max(difference);
            }
        }
        if length > 0.0 {
            let budget = 1e-11 * length; // Existing M1 normalized position acceptance budget.
            for x in self.points_mm.iter().flatten() {
                let spacing = (x.next_up() - x).max(x - x.next_down());
                if !spacing.is_finite() || spacing > budget {
                    return Err(unsupported("f64 coordinate spacing exceeds M1 position budget; use a local document frame"));
                }
            }
        }
        let local: Vec<[f64; 3]> = self
            .points_mm
            .iter()
            .map(|p| {
                let mut row = [0.0; 3];
                if length > 0.0 {
                    for i in 0..3 {
                        row[i] = quotient(p[i] - origin[i], length)?;
                    }
                }
                Ok(row)
            })
            .collect::<Result<_, Error>>()?;
        // Only the p+1 controls in this span contribute. Inactive discontinuous
        // pieces must not force benign active weights into the subnormal range.
        let support = span - p..=span;
        let scale = support.clone().map(|i| self.weights[i]).fold(0.0, f64::max);
        let mut h = [[0.0; 4]; 3];
        for i in support {
            let values = &basis[i];
            let weight = self.weights[i] / scale;
            if !weight.is_normal() {
                return Err(unsupported(
                    "active weight normalization underflows or is subnormal",
                ));
            }
            for j in 0..=order {
                let coefficient = product(values[j], weight)?;
                if coefficient != 0.0 && coefficient.is_subnormal() {
                    return Err(unsupported("active homogeneous coefficient is subnormal"));
                }
                for (axis, coordinate) in local[i].iter().enumerate() {
                    h[j][axis] += product(coefficient, *coordinate)?;
                }
                h[j][3] += coefficient;
            }
        }
        if h[0][3] <= 0.0 || !h.iter().flatten().all(|v| v.is_finite()) {
            return Err(failed(
                "unsafe homogeneous denominator or nonfinite arithmetic",
            ));
        }
        let mut result = [[0.0; 3]; 3];
        for axis in 0..3 {
            result[0][axis] = quotient(h[0][axis], h[0][3])?;
            if order >= 1 {
                result[1][axis] =
                    quotient(h[1][axis] - product(h[1][3], result[0][axis])?, h[0][3])?;
            }
            if order == 2 {
                result[2][axis] = quotient(
                    h[2][axis]
                        - product(2.0 * h[1][3], result[1][axis])?
                        - product(h[2][3], result[0][axis])?,
                    h[0][3],
                )?;
            }
        }
        for (derivative, row) in result.iter_mut().enumerate().take(order + 1).skip(1) {
            for value in row {
                for _ in 0..derivative {
                    *value = quotient(*value, width)?;
                }
            }
        }
        for axis in 0..3 {
            result[0][axis] = origin[axis] + product(length, result[0][axis])?;
            for row in result.iter_mut().take(order + 1).skip(1) {
                row[axis] = product(length, row[axis])?;
            }
        }
        if !result.iter().flatten().all(|v| v.is_finite()) {
            return Err(failed("nonfinite rational jet"));
        }
        Ok(Jet {
            position_mm: result[0],
            first: (order >= 1).then_some(result[1]),
            second: (order == 2).then_some(result[2]),
        })
    }
}
