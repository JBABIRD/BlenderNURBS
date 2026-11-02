// SPDX-License-Identifier: MIT
//! Pointer constraints in f64 mm. Input matrix is captured world-BU -> OpenGL clip.
//! Axis: closest ray/line pair; planes: ray/plane through native primary pivot.
//! These interaction guards are separate from all frozen kernel tolerances.
use crate::{Draft, EditBase, Error};
const PARALLEL_GUARD: f64 = 1e-8;
const INVERSE_RESIDUAL: f64 = 1e-8;
const MAX_VIEW_CONDITION: f64 = 1e12;
type V = [f64; 3];
type M = [[f64; 4]; 4];
fn sub(a: V, b: V) -> V {
    std::array::from_fn(|i| a[i] - b[i])
}
fn dot(a: V, b: V) -> f64 {
    a.iter().zip(b).map(|(x, y)| x * y).sum()
}
fn cross(a: V, b: V) -> V {
    [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]
}
fn unit(v: V) -> Result<V, Error> {
    let norm = v[0].hypot(v[1]).hypot(v[2]);
    if !norm.is_finite() || norm == 0.0 {
        return Err(Error::Singular("degenerate view ray"));
    }
    Ok(v.map(|x| x / norm))
}
fn transform(m: M, p: [f64; 4]) -> [f64; 4] {
    std::array::from_fn(|i| (0..4).map(|j| m[i][j] * p[j]).sum())
}
fn inverse(m: M) -> Result<M, Error> {
    let mut a = [[0.0; 8]; 4];
    for i in 0..4 {
        for j in 0..4 {
            a[i][j] = m[i][j];
        }
        a[i][i + 4] = 1.0;
    }
    for c in 0..4 {
        let pivot = (c..4)
            .max_by(|i, j| a[*i][c].abs().total_cmp(&a[*j][c].abs()))
            .ok_or(Error::Singular("singular view matrix"))?;
        if a[pivot][c] == 0.0 {
            return Err(Error::Singular("singular view matrix"));
        }
        a.swap(c, pivot);
        let d = a[c][c];
        for x in &mut a[c] {
            *x /= d;
        }
        let pivot_row = a[c];
        for (r, row) in a.iter_mut().enumerate() {
            if r != c {
                let k = row[c];
                for (value, pivot_value) in row.iter_mut().zip(pivot_row) {
                    *value -= k * pivot_value;
                }
            }
        }
    }
    let result: M = std::array::from_fn(|i| std::array::from_fn(|j| a[i][j + 4]));
    if result.iter().flatten().any(|x| !x.is_finite()) {
        return Err(Error::Singular("view inverse outside finite range"));
    }
    // Two-sided residual guards catch admitted inverses with excessive cancellation.
    for (a, b) in [(m, result), (result, m)] {
        for (i, row) in a.iter().enumerate() {
            for (j, _) in b[0].iter().enumerate() {
                let v: f64 = row.iter().enumerate().map(|(k, x)| x * b[k][j]).sum();
                if !v.is_finite() || (v - f64::from(i == j)).abs() > INVERSE_RESIDUAL {
                    return Err(Error::Singular("ill-conditioned view inverse"));
                }
            }
        }
    }
    let norm = |matrix: M| {
        matrix
            .iter()
            .map(|row| row.iter().map(|x| x.abs()).sum::<f64>())
            .fold(0.0, f64::max)
    };
    if norm(m) * norm(result) > MAX_VIEW_CONDITION {
        return Err(Error::Singular(
            "captured view exceeds interaction conditioning limit",
        ));
    }
    Ok(result)
}
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Constraint {
    X,
    Y,
    Z,
    XY,
    XZ,
    YZ,
    View,
}
impl Constraint {
    pub fn parse(value: &str) -> Result<Self, Error> {
        match value {
            "X" => Ok(Self::X),
            "Y" => Ok(Self::Y),
            "Z" => Ok(Self::Z),
            "XY" => Ok(Self::XY),
            "XZ" => Ok(Self::XZ),
            "YZ" => Ok(Self::YZ),
            "VIEW" => Ok(Self::View),
            _ => Err(Error::Invalid("unknown pointer constraint")),
        }
    }
    fn mask(self) -> [bool; 3] {
        match self {
            Self::X => [true, false, false],
            Self::Y => [false, true, false],
            Self::Z => [false, false, true],
            Self::XY => [true, true, false],
            Self::XZ => [true, false, true],
            Self::YZ => [false, true, true],
            Self::View => [true; 3],
        }
    }
}
#[derive(Clone, Debug)]
pub struct PointerView {
    matrix: M,
    inverse: M,
    viewport: [f64; 2],
    mm_per_bu: f64,
}
impl PointerView {
    pub fn new(matrix: M, viewport: [f64; 2], mm_per_bu: f64) -> Result<Self, Error> {
        if matrix.iter().flatten().any(|x| !x.is_finite())
            || viewport.iter().any(|x| !x.is_finite() || *x <= 0.0)
            || !mm_per_bu.is_finite()
            || mm_per_bu <= 0.0
        {
            return Err(Error::Invalid(
                "finite view matrix, positive viewport and mm/BU scale required",
            ));
        }
        Ok(Self {
            matrix,
            inverse: inverse(matrix)?,
            viewport,
            mm_per_bu,
        })
    }
    fn unproject(&self, p: [f64; 2], z: f64) -> Result<V, Error> {
        if p.iter().any(|x| !x.is_finite()) {
            return Err(Error::Invalid("finite pointer pixels required"));
        }
        let clip = [
            2.0 * p[0] / self.viewport[0] - 1.0,
            2.0 * p[1] / self.viewport[1] - 1.0,
            z,
            1.0,
        ];
        let world = transform(self.inverse, clip);
        if world[3] == 0.0 || !world[3].is_finite() {
            return Err(Error::Singular("view ray at infinity"));
        }
        let mut point = [0.0; 3];
        for i in 0..3 {
            let bu = world[i] / world[3];
            point[i] = bu * self.mm_per_bu;
            if !point[i].is_finite()
                || (world[i] != 0.0 && bu == 0.0)
                || (bu != 0.0 && point[i] == 0.0)
            {
                return Err(Error::Range("unprojected ray over/underflows f64 range"));
            }
        }
        Ok(point)
    }
    fn ray(&self, p: [f64; 2]) -> Result<(V, V), Error> {
        let near = self.unproject(p, -1.0)?;
        let far = self.unproject(p, 1.0)?;
        Ok((near, unit(sub(far, near))?))
    }
    fn pivot_visible(&self, pivot: V) -> Result<(), Error> {
        if pivot
            .iter()
            .any(|x| *x != 0.0 && *x / self.mm_per_bu == 0.0)
        {
            return Err(Error::Range(
                "native pivot underflows captured display frame",
            ));
        }
        let p = transform(
            self.matrix,
            [
                pivot[0] / self.mm_per_bu,
                pivot[1] / self.mm_per_bu,
                pivot[2] / self.mm_per_bu,
                1.0,
            ],
        );
        if p.iter().any(|v| !v.is_finite())
            || p[3] <= 0.0
            || (0..3).any(|i| (p[i] / p[3]).abs() > 1.0)
        {
            return Err(Error::Singular(
                "primary pivot outside captured view clipping",
            ));
        }
        Ok(())
    }
    pub fn delta(
        &self,
        pivot: V,
        start: [f64; 2],
        current: [f64; 2],
        constraint: Constraint,
    ) -> Result<V, Error> {
        if pivot.iter().any(|x| !x.is_finite()) {
            return Err(Error::Invalid("finite native pivot required"));
        }
        self.pivot_visible(pivot)?;
        let first = self.ray(start)?;
        let last = self.ray(current)?;
        let mask = constraint.mask();
        let mut delta = [0.0; 3];
        if matches!(constraint, Constraint::X | Constraint::Y | Constraint::Z) {
            let axis = mask
                .iter()
                .position(|x| *x)
                .ok_or(Error::Invalid("axis required"))?;
            let mut direction = [0.0; 3];
            direction[axis] = 1.0;
            let parameter = |(origin, ray): (V, V)| -> Result<f64, Error> {
                let denominator = dot(cross(direction, ray), cross(direction, ray));
                if denominator <= PARALLEL_GUARD {
                    return Err(Error::Singular(
                        "view nearly parallel to move axis; change view or use numeric fields",
                    ));
                }
                let w = sub(origin, pivot);
                let b = dot(direction, ray);
                let s = (dot(direction, w) - b * dot(ray, w)) / denominator;
                if !s.is_finite() || b * s - dot(ray, w) < 0.0 {
                    return Err(Error::Singular("axis closest point outside forward ray"));
                }
                Ok(s)
            };
            delta[axis] = parameter(last)? - parameter(first)?;
        } else {
            let normal = match constraint {
                Constraint::XY => [0.0, 0.0, 1.0],
                Constraint::XZ => [0.0, 1.0, 0.0],
                Constraint::YZ => [1.0, 0.0, 0.0],
                _ => {
                    self.ray([self.viewport[0] / 2.0, self.viewport[1] / 2.0])?
                        .1
                }
            };
            let intersect = |(origin, ray): (V, V)| -> Result<V, Error> {
                let denominator = dot(ray, normal);
                if denominator.abs() <= PARALLEL_GUARD {
                    return Err(Error::Singular(
                        "view nearly parallel to move plane; change view or use numeric fields",
                    ));
                }
                let t = dot(sub(pivot, origin), normal) / denominator;
                if !t.is_finite() || t < 0.0 {
                    return Err(Error::Singular("constraint plane outside forward ray"));
                }
                Ok(std::array::from_fn(|i| origin[i] + t * ray[i]))
            };
            let difference = sub(intersect(last)?, intersect(first)?);
            for a in 0..3 {
                if mask[a] {
                    delta[a] = difference[a];
                }
            }
        }
        if delta.iter().any(|x| !x.is_finite()) {
            return Err(Error::Range("pointer movement outside f64 range"));
        }
        Ok(delta)
    }
}
impl EditBase {
    pub fn pointer(
        &self,
        view: &PointerView,
        start: [f64; 2],
        current: [f64; 2],
        constraint: Constraint,
    ) -> Result<(Draft, V), Error> {
        let pivot = Self::point(&self.document, &self.primary)?;
        let delta = view.delta(pivot, start, current, constraint)?;
        Ok((self.translate(delta, constraint.mask())?, delta))
    }
}
