// SPDX-License-Identifier: Apache-2.0
//! NURBS curves: evaluation, derivatives, curvature, knot insertion, combs.

use crate::basis::{basis_derivatives, bezier_knots, binomial, find_span, validate_knots};
use crate::{Error, Vec3};

#[derive(Clone, Debug, PartialEq)]
pub struct NurbsCurve {
    pub degree: usize,
    pub knots: Vec<f64>,
    pub points: Vec<Vec3>,
    /// `None` = polynomial (all weights 1).
    pub weights: Option<Vec<f64>>,
}

/// Differential geometry of a curve at one parameter.
#[derive(Clone, Copy, Debug)]
pub struct CurveFrame {
    pub point: Vec3,
    /// First derivative with respect to the curve parameter.
    pub d1: Vec3,
    pub tangent: Vec3,
    /// Curvature (1/radius), >= 0.
    pub curvature: f64,
    /// Curvature vector = curvature * principal normal (zero on straight parts).
    pub curvature_vector: Vec3,
    /// Torsion (0 when curvature vanishes).
    pub torsion: f64,
    /// Derivative of curvature with respect to arc length, in the direction of increasing parameter.
    pub dkappa_ds: f64,
}

impl NurbsCurve {
    pub fn new(degree: usize, knots: Vec<f64>, points: Vec<Vec3>, weights: Option<Vec<f64>>) -> Result<Self, Error> {
        validate_knots(&knots, degree, points.len())?;
        if points.iter().any(|p| !(p.x.is_finite() && p.y.is_finite() && p.z.is_finite())) {
            return Err(Error::Invalid("control points must be finite".into()));
        }
        if let Some(w) = &weights {
            if w.len() != points.len() {
                return Err(Error::Invalid("one weight per control point required".into()));
            }
            if w.iter().any(|&x| !(x > 0.0 && x.is_finite())) {
                return Err(Error::Invalid("weights must be positive and finite".into()));
            }
        }
        Ok(NurbsCurve { degree, knots, points, weights })
    }

    /// Single-span polynomial Bezier curve on [0, 1]; degree = points - 1.
    pub fn bezier(points: Vec<Vec3>) -> Result<Self, Error> {
        if points.len() < 2 {
            return Err(Error::Invalid("a Bezier curve needs at least 2 points".into()));
        }
        let p = points.len() - 1;
        NurbsCurve::new(p, bezier_knots(p), points, None)
    }

    pub fn is_rational(&self) -> bool {
        match &self.weights {
            None => false,
            Some(w) => w.iter().any(|&x| (x - 1.0).abs() > 1e-12),
        }
    }

    pub fn weight(&self, i: usize) -> f64 {
        self.weights.as_ref().map_or(1.0, |w| w[i])
    }

    pub fn domain(&self) -> (f64, f64) {
        (self.knots[self.degree], self.knots[self.points.len()])
    }

    /// Number of non-empty knot spans.
    pub fn span_count(&self) -> usize {
        let (a, b) = (self.degree, self.points.len());
        (a..b).filter(|&i| self.knots[i + 1] > self.knots[i]).count()
    }

    /// Point and derivatives C^(k)(u), k = 0..=nder.
    pub fn derivatives(&self, u: f64, nder: usize) -> Vec<Vec3> {
        let p = self.degree;
        let n = self.points.len();
        let span = find_span(&self.knots, p, n, u);
        let nd = basis_derivatives(&self.knots, p, span, u, nder);
        let mut a = vec![Vec3::ZERO; nder + 1]; // weighted point derivatives
        let mut w = vec![0.0; nder + 1];
        for k in 0..=nder {
            for r in 0..=p {
                let i = span - p + r;
                let wi = self.weight(i);
                a[k] += self.points[i] * (nd[k][r] * wi);
                w[k] += nd[k][r] * wi;
            }
        }
        rational_curve_derivatives(&a, &w)
    }

    pub fn point(&self, u: f64) -> Vec3 {
        self.derivatives(u, 0)[0]
    }

    /// Curvature, torsion and curvature variation at `u`.
    pub fn frame(&self, u: f64) -> CurveFrame {
        let d = self.derivatives(u, 3);
        frame_from_derivatives(d[0], d[1], d[2], d[3])
    }

    /// Same curve with the parameter direction reversed (domain mapped onto itself).
    pub fn reversed(&self) -> NurbsCurve {
        let (a, b) = (self.knots[0], *self.knots.last().unwrap());
        let knots: Vec<f64> = self.knots.iter().rev().map(|&k| a + b - k).collect();
        let points: Vec<Vec3> = self.points.iter().rev().copied().collect();
        let weights = self.weights.as_ref().map(|w| w.iter().rev().copied().collect());
        NurbsCurve { degree: self.degree, knots, points, weights }
    }

    /// Insert knot `u` `times` times. The shape is unchanged.
    pub fn insert_knot(&self, u: f64, times: usize) -> Result<NurbsCurve, Error> {
        let (lo, hi) = self.domain();
        if !(u > lo && u < hi) {
            return Err(Error::Invalid("knot must lie strictly inside the domain".into()));
        }
        let mult = self.knots.iter().filter(|&&k| k == u).count();
        if mult + times > self.degree {
            return Err(Error::Invalid("knot multiplicity would exceed the degree".into()));
        }
        let mut c = self.clone();
        for _ in 0..times {
            c = c.insert_once(u);
        }
        Ok(c)
    }

    fn insert_once(&self, u: f64) -> NurbsCurve {
        let p = self.degree;
        let n = self.points.len();
        let k = find_span(&self.knots, p, n, u);
        // homogeneous control points
        let hw: Vec<(Vec3, f64)> = (0..n).map(|i| (self.points[i] * self.weight(i), self.weight(i))).collect();
        let mut out: Vec<(Vec3, f64)> = Vec::with_capacity(n + 1);
        for i in 0..=n {
            if i + p <= k {
                out.push(hw[i]);
            } else if i > k {
                out.push(hw[i - 1]);
            } else {
                let alpha = (u - self.knots[i]) / (self.knots[i + p] - self.knots[i]);
                let (p1, w1) = hw[i];
                let (p0, w0) = hw[i - 1];
                out.push((p1 * alpha + p0 * (1.0 - alpha), alpha * w1 + (1.0 - alpha) * w0));
            }
        }
        let mut knots = self.knots.clone();
        knots.insert(k + 1, u);
        let points = out.iter().map(|&(pw, w)| pw / w).collect();
        let weights = self.weights.as_ref().map(|_| out.iter().map(|&(_, w)| w).collect());
        NurbsCurve { degree: p, knots, points, weights }
    }

    /// Curvature comb: (curve point, comb tip) pairs. The tip is offset by
    /// `-scale * curvature_vector`, i.e. on the convex side, as Alias draws it.
    pub fn curvature_comb(&self, samples_per_span: usize, scale: f64) -> Vec<(Vec3, Vec3)> {
        self.sample_params(samples_per_span)
            .into_iter()
            .map(|u| {
                let f = self.frame(u);
                (f.point, f.point - f.curvature_vector * scale)
            })
            .collect()
    }

    /// Parameters spread evenly within every non-empty span, including all span ends.
    pub fn sample_params(&self, samples_per_span: usize) -> Vec<f64> {
        let m = samples_per_span.max(1);
        let mut out = Vec::new();
        for i in self.degree..self.points.len() {
            let (a, b) = (self.knots[i], self.knots[i + 1]);
            if b <= a {
                continue;
            }
            for j in 0..m {
                out.push(a + (b - a) * j as f64 / m as f64);
            }
        }
        out.push(self.domain().1);
        out
    }

    /// Polyline for display.
    pub fn polyline(&self, samples_per_span: usize) -> Vec<Vec3> {
        self.sample_params(samples_per_span).into_iter().map(|u| self.point(u)).collect()
    }

    /// Parameter of the closest point to `target` (global sampling + Newton refinement).
    pub fn closest_param(&self, target: Vec3) -> f64 {
        let params = self.sample_params(32);
        let mut best = params[0];
        let mut best_d = f64::INFINITY;
        for &u in &params {
            let d = self.point(u).distance(target);
            if d < best_d {
                best_d = d;
                best = u;
            }
        }
        self.closest_param_near(target, best)
    }

    /// Closest parameter to `target` by Newton iteration from `start` (a local minimum).
    pub fn closest_param_near(&self, target: Vec3, start: f64) -> f64 {
        let (lo, hi) = self.domain();
        let mut u = start.clamp(lo, hi);
        for _ in 0..30 {
            let d = self.derivatives(u, 2);
            let diff = d[0] - target;
            let f = diff.dot(d[1]);
            let df = d[1].norm2() + diff.dot(d[2]);
            if df.abs() < 1e-300 {
                break;
            }
            let step = f / df;
            let nu = (u - step).clamp(lo, hi);
            if (nu - u).abs() < 1e-15 * (hi - lo).max(1.0) {
                u = nu;
                break;
            }
            u = nu;
        }
        u
    }
}

/// Turn homogeneous derivatives (A^(k), w^(k)) into Cartesian derivatives.
pub(crate) fn rational_curve_derivatives(a: &[Vec3], w: &[f64]) -> Vec<Vec3> {
    let n = a.len();
    let mut c = vec![Vec3::ZERO; n];
    for k in 0..n {
        let mut v = a[k];
        for i in 1..=k {
            v -= c[k - i] * (binomial(k, i) * w[i]);
        }
        c[k] = v / w[0];
    }
    c
}

/// Curvature quantities from parametric derivatives r', r'', r'''.
pub fn frame_from_derivatives(point: Vec3, d1: Vec3, d2: Vec3, d3: Vec3) -> CurveFrame {
    let speed = d1.norm();
    if speed < 1e-300 {
        return CurveFrame {
            point,
            d1,
            tangent: Vec3::ZERO,
            curvature: 0.0,
            curvature_vector: Vec3::ZERO,
            torsion: 0.0,
            dkappa_ds: 0.0,
        };
    }
    let tangent = d1 / speed;
    let a = d1.cross(d2);
    let an = a.norm();
    let kappa = an / speed.powi(3);
    let curvature_vector = a.cross(d1) / speed.powi(4);
    // d|a|/dt with a' = r' x r'''
    let a_dot = d1.cross(d3);
    let an_dot = if an > 0.0 { a.dot(a_dot) / an } else { a_dot.norm() };
    let speed_dot = d1.dot(d2) / speed;
    let dkappa_dt = (an_dot * speed.powi(3) - an * 3.0 * speed.powi(2) * speed_dot) / speed.powi(6);
    let torsion = if an > 1e-300 { a.dot(d3) / (an * an) } else { 0.0 };
    CurveFrame {
        point,
        d1,
        tangent,
        curvature: kappa,
        curvature_vector,
        torsion,
        dkappa_ds: dkappa_dt / speed,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn quarter_circle(r: f64) -> NurbsCurve {
        let s = std::f64::consts::FRAC_1_SQRT_2;
        NurbsCurve::new(
            2,
            bezier_knots(2),
            vec![Vec3::new(r, 0.0, 0.0), Vec3::new(r, r, 0.0), Vec3::new(0.0, r, 0.0)],
            Some(vec![1.0, s, 1.0]),
        )
        .unwrap()
    }

    #[test]
    fn rational_circle_has_constant_curvature() {
        let c = quarter_circle(5.0);
        for t in [0.0, 0.2, 0.5, 0.8, 1.0] {
            let f = c.frame(t);
            assert!((f.point.norm() - 5.0).abs() < 1e-12);
            assert!((f.curvature - 0.2).abs() < 1e-10, "kappa {}", f.curvature);
            assert!(f.dkappa_ds.abs() < 1e-8, "dk/ds {}", f.dkappa_ds);
            // curvature vector points to the centre
            assert!((f.curvature_vector + f.point / 25.0).norm() < 1e-10);
        }
    }

    #[test]
    fn derivatives_match_finite_differences() {
        let c = NurbsCurve::new(
            3,
            vec![0.0, 0.0, 0.0, 0.0, 0.4, 1.0, 1.0, 1.0, 1.0],
            vec![
                Vec3::new(0.0, 0.0, 0.0),
                Vec3::new(1.0, 2.0, 0.5),
                Vec3::new(3.0, 2.5, -0.5),
                Vec3::new(4.0, 0.5, 1.0),
                Vec3::new(6.0, 1.0, 0.0),
            ],
            Some(vec![1.0, 0.7, 1.4, 0.9, 1.0]),
        )
        .unwrap();
        let h = 1e-5;
        for u in [0.1, 0.3, 0.55, 0.8] {
            let d = c.derivatives(u, 3);
            let p = c.derivatives(u + h, 2);
            let m = c.derivatives(u - h, 2);
            for k in 1..=3 {
                let fd = (p[k - 1] - m[k - 1]) / (2.0 * h);
                let err = (fd - d[k]).norm() / d[k].norm().max(1.0);
                assert!(err < 1e-5, "u={u} k={k} err={err}");
            }
        }
    }

    #[test]
    fn knot_insertion_preserves_shape() {
        let c = NurbsCurve::new(
            3,
            vec![0.0, 0.0, 0.0, 0.0, 0.5, 1.0, 1.0, 1.0, 1.0],
            vec![
                Vec3::new(0.0, 0.0, 0.0),
                Vec3::new(1.0, 2.0, 0.0),
                Vec3::new(2.0, -1.0, 1.0),
                Vec3::new(3.0, 1.0, 0.0),
                Vec3::new(4.0, 0.0, 0.0),
            ],
            Some(vec![1.0, 2.0, 0.5, 1.0, 1.0]),
        )
        .unwrap();
        let c2 = c.insert_knot(0.3, 2).unwrap();
        assert_eq!(c2.points.len(), 7);
        for i in 0..=50 {
            let u = i as f64 / 50.0;
            assert!(c.point(u).distance(c2.point(u)) < 1e-12);
        }
    }

    #[test]
    fn reversed_traces_same_points() {
        let c = quarter_circle(2.0);
        let r = c.reversed();
        for t in [0.0, 0.3, 1.0] {
            assert!(c.point(t).distance(r.point(1.0 - t)) < 1e-12);
        }
    }

    #[test]
    fn closest_point_on_circle() {
        let c = quarter_circle(1.0);
        let target = Vec3::new(2.0, 2.0, 0.0);
        let u = c.closest_param(target);
        let p = c.point(u);
        let s = std::f64::consts::FRAC_1_SQRT_2;
        assert!(p.distance(Vec3::new(s, s, 0.0)) < 1e-9);
    }
}
