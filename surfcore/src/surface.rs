// SPDX-License-Identifier: Apache-2.0
//! Tensor-product NURBS surfaces.

use crate::basis::{basis_derivatives, bezier_knots, binomial, ders_basis_small, find_span, validate_knots, SMALL_DEGREE};
use crate::curve::NurbsCurve;
use crate::{Error, Vec3};

/// Control net stored row-major: `points[i * count_v + j]`, i along u, j along v.
#[derive(Clone, Debug, PartialEq)]
pub struct NurbsSurface {
    pub degree_u: usize,
    pub degree_v: usize,
    pub knots_u: Vec<f64>,
    pub knots_v: Vec<f64>,
    pub count_u: usize,
    pub count_v: usize,
    pub points: Vec<Vec3>,
    pub weights: Option<Vec<f64>>,
}

/// One of the four boundaries of a surface.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Edge {
    /// u = u_min
    U0,
    /// u = u_max
    U1,
    /// v = v_min
    V0,
    /// v = v_max
    V1,
}

/// First and second fundamental quantities at a point.
#[derive(Clone, Copy, Debug)]
pub struct SurfaceFrame {
    pub point: Vec3,
    pub su: Vec3,
    pub sv: Vec3,
    pub suu: Vec3,
    pub suv: Vec3,
    pub svv: Vec3,
    /// Unit normal su x sv (zero at degenerate points).
    pub normal: Vec3,
}

impl SurfaceFrame {
    /// Normal curvature in tangent direction `dir` (any length; projected onto the tangent plane).
    /// Sign follows `normal`: positive when the surface bends towards the normal.
    pub fn normal_curvature(&self, dir: Vec3) -> f64 {
        let (e, f, g) = (self.su.dot(self.su), self.su.dot(self.sv), self.sv.dot(self.sv));
        let (l, m, n) = (self.suu.dot(self.normal), self.suv.dot(self.normal), self.svv.dot(self.normal));
        // express dir = a su + b sv (least squares on the tangent plane)
        let (r1, r2) = (dir.dot(self.su), dir.dot(self.sv));
        let det = e * g - f * f;
        if det.abs() < 1e-300 {
            return 0.0;
        }
        let a = (g * r1 - f * r2) / det;
        let b = (e * r2 - f * r1) / det;
        let den = e * a * a + 2.0 * f * a * b + g * b * b;
        if den <= 0.0 {
            return 0.0;
        }
        (l * a * a + 2.0 * m * a * b + n * b * b) / den
    }

    /// Gaussian and mean curvature.
    pub fn gaussian_mean(&self) -> (f64, f64) {
        let (e, f, g) = (self.su.dot(self.su), self.su.dot(self.sv), self.sv.dot(self.sv));
        let (l, m, n) = (self.suu.dot(self.normal), self.suv.dot(self.normal), self.svv.dot(self.normal));
        let det = e * g - f * f;
        if det.abs() < 1e-300 {
            return (0.0, 0.0);
        }
        ((l * n - m * m) / det, (e * n - 2.0 * f * m + g * l) / (2.0 * det))
    }
}

/// Alias' Curvature Evaluation types (Diagnostic Shade).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CurvatureKind {
    /// Principal curvature of the larger magnitude, signed (Alias Princ. Max).
    PrincipalMax,
    /// Principal curvature of the smaller magnitude, signed (Princ. Min).
    PrincipalMin,
    Gaussian,
    Mean,
    /// Normal curvature along the u / v parameter direction (Crv U / Crv V).
    U,
    V,
    /// Normal curvature along the X / Y / Z axis projected onto the tangent plane (Crv X / Y / Z).
    Axis(usize),
}

impl SurfaceFrame {
    /// The curvature of `kind` here (sign: positive when the surface bends towards `normal`, su x sv).
    pub fn curvature(&self, kind: CurvatureKind) -> f64 {
        let (k, h) = self.gaussian_mean();
        match kind {
            CurvatureKind::Gaussian => k,
            CurvatureKind::Mean => h,
            CurvatureKind::PrincipalMax | CurvatureKind::PrincipalMin => {
                let d = (h * h - k).max(0.0).sqrt();
                let (a, b) = (h + d, h - d);
                let big = if a.abs() >= b.abs() { a } else { b };
                let small = if a.abs() >= b.abs() { b } else { a };
                if kind == CurvatureKind::PrincipalMax { big } else { small }
            }
            CurvatureKind::U => self.normal_curvature(self.su),
            CurvatureKind::V => self.normal_curvature(self.sv),
            CurvatureKind::Axis(i) => {
                let a = [Vec3::new(1.0, 0.0, 0.0), Vec3::new(0.0, 1.0, 0.0), Vec3::new(0.0, 0.0, 1.0)][i.min(2)];
                let t = a - self.normal * a.dot(self.normal);
                if t.norm() < 1e-9 { 0.0 } else { self.normal_curvature(t) }
            }
        }
    }
}

/// The derivatives span no plane: a collapsed edge (the pole of a sphere or cone) or parallel directions.
fn collapsed(su: Vec3, sv: Vec3) -> bool {
    su.cross(sv).norm() <= 1e-9 * (su.norm2() + sv.norm2())
}

/// So near a collapsed edge that the curvature there is mostly rounding (the rule of measure._curvatures).
fn thin(su: Vec3, sv: Vec3) -> bool {
    su.cross(sv).norm() < 1e-8 * (su.norm2() + sv.norm2())
}

impl NurbsSurface {
    #[allow(clippy::too_many_arguments)]
    pub fn new(
        degree_u: usize,
        degree_v: usize,
        knots_u: Vec<f64>,
        knots_v: Vec<f64>,
        count_u: usize,
        count_v: usize,
        points: Vec<Vec3>,
        weights: Option<Vec<f64>>,
    ) -> Result<Self, Error> {
        validate_knots(&knots_u, degree_u, count_u)?;
        validate_knots(&knots_v, degree_v, count_v)?;
        if points.len() != count_u * count_v {
            return Err(Error::Invalid("control net size mismatch".into()));
        }
        if points.iter().any(|p| !(p.x.is_finite() && p.y.is_finite() && p.z.is_finite())) {
            return Err(Error::Invalid("control points must be finite".into()));
        }
        if let Some(w) = &weights {
            if w.len() != points.len() || w.iter().any(|&x| !(x > 0.0 && x.is_finite())) {
                return Err(Error::Invalid("weights must match the net and be positive".into()));
            }
        }
        Ok(NurbsSurface { degree_u, degree_v, knots_u, knots_v, count_u, count_v, points, weights })
    }

    /// Single-patch polynomial Bezier surface from a `count_u x count_v` net.
    pub fn bezier(count_u: usize, count_v: usize, points: Vec<Vec3>) -> Result<Self, Error> {
        if count_u < 2 || count_v < 2 {
            return Err(Error::Invalid("a Bezier surface needs at least 2x2 points".into()));
        }
        NurbsSurface::new(
            count_u - 1,
            count_v - 1,
            bezier_knots(count_u - 1),
            bezier_knots(count_v - 1),
            count_u,
            count_v,
            points,
            None,
        )
    }

    pub fn idx(&self, i: usize, j: usize) -> usize {
        i * self.count_v + j
    }

    pub fn cp(&self, i: usize, j: usize) -> Vec3 {
        self.points[self.idx(i, j)]
    }

    pub fn weight(&self, i: usize, j: usize) -> f64 {
        self.weights.as_ref().map_or(1.0, |w| w[self.idx(i, j)])
    }

    pub fn is_rational(&self) -> bool {
        self.weights.as_ref().is_some_and(|w| w.iter().any(|&x| (x - 1.0).abs() > 1e-12))
    }

    /// The curvature of many surfaces, each at its own (u, v) points, on all cores.
    pub fn curvatures(faces: &[(NurbsSurface, Vec<(f64, f64)>)], kind: CurvatureKind) -> Vec<Vec<f64>> {
        crate::par::map(faces, 8, |(s, uvs)| s.curvature_at(uvs, kind))
    }

    /// The curvature at (u, v) points (held inside the domain).
    pub fn curvature_at(&self, uvs: &[(f64, f64)], kind: CurvatureKind) -> Vec<f64> {
        let ((u0, u1), (v0, v1)) = (self.domain_u(), self.domain_v());
        uvs.iter().map(|&(u, v)| self.frame_in(u.clamp(u0, u1), v.clamp(v0, v1)).curvature(kind)).collect()
    }

    pub fn domain_u(&self) -> (f64, f64) {
        (self.knots_u[self.degree_u], self.knots_u[self.count_u])
    }

    pub fn domain_v(&self) -> (f64, f64) {
        (self.knots_v[self.degree_v], self.knots_v[self.count_v])
    }

    /// Mixed partial derivatives: `out[k][l]` = d^(k+l) S / du^k dv^l for k + l <= d.
    pub fn derivatives(&self, u: f64, v: f64, d: usize) -> Vec<Vec<Vec3>> {
        if d <= 2 && self.degree_u <= SMALL_DEGREE && self.degree_v <= SMALL_DEGREE {
            let s = self.derivs2(u, v, d);
            return (0..=d).map(|k| (0..=d).map(|l| if k + l <= d { s[k][l] } else { Vec3::ZERO }).collect()).collect();
        }
        let (p, q) = (self.degree_u, self.degree_v);
        let su = find_span(&self.knots_u, p, self.count_u, u);
        let sv = find_span(&self.knots_v, q, self.count_v, v);
        let nu = basis_derivatives(&self.knots_u, p, su, u, d);
        let nv = basis_derivatives(&self.knots_v, q, sv, v, d);
        let mut a = vec![vec![Vec3::ZERO; d + 1]; d + 1];
        let mut w = vec![vec![0.0; d + 1]; d + 1];
        for k in 0..=d {
            for l in 0..=(d - k) {
                for r in 0..=p {
                    let i = su - p + r;
                    for s in 0..=q {
                        let j = sv - q + s;
                        let b = nu[k][r] * nv[l][s];
                        if b == 0.0 {
                            continue;
                        }
                        let wij = self.weight(i, j);
                        a[k][l] += self.cp(i, j) * (b * wij);
                        w[k][l] += b * wij;
                    }
                }
            }
        }
        // rational correction
        let mut s = vec![vec![Vec3::ZERO; d + 1]; d + 1];
        for k in 0..=d {
            for l in 0..=(d - k) {
                let mut val = a[k][l];
                for j in 1..=l {
                    val -= s[k][l - j] * (binomial(l, j) * w[0][j]);
                }
                for i in 1..=k {
                    val -= s[k - i][l] * (binomial(k, i) * w[i][0]);
                    let mut inner = Vec3::ZERO;
                    for j in 1..=l {
                        inner += s[k - i][l - j] * (binomial(l, j) * w[i][j]);
                    }
                    val -= inner * binomial(k, i);
                }
                s[k][l] = val / w[0][0];
            }
        }
        s
    }

    pub fn point(&self, u: f64, v: f64) -> Vec3 {
        if self.degree_u <= SMALL_DEGREE && self.degree_v <= SMALL_DEGREE {
            return self.derivs2(u, v, 0)[0][0];
        }
        self.derivatives(u, v, 0)[0][0]
    }

    /// Point and partial derivatives up to order `d` (at most 2), `s[k][l]` = d^(k+l) S / du^k dv^l for
    /// k + l <= d, without allocating (degrees up to SMALL_DEGREE; importing projects millions of points).
    pub fn derivs2(&self, u: f64, v: f64, d: usize) -> [[Vec3; 3]; 3] {
        let d = d.min(2);
        let (p, q) = (self.degree_u, self.degree_v);
        let su = find_span(&self.knots_u, p, self.count_u, u);
        let sv = find_span(&self.knots_v, q, self.count_v, v);
        let mut nu = [[0.0; SMALL_DEGREE + 1]; 3];
        let mut nv = [[0.0; SMALL_DEGREE + 1]; 3];
        ders_basis_small(&self.knots_u, p, su, u, d, &mut nu);
        ders_basis_small(&self.knots_v, q, sv, v, d, &mut nv);
        let mut a = [[Vec3::ZERO; 3]; 3];
        let mut w = [[0.0f64; 3]; 3];
        let rational = self.weights.is_some();
        for r in 0..=p {
            let i = su - p + r;
            for s_ in 0..=q {
                let j = sv - q + s_;
                let wij = if rational { self.weight(i, j) } else { 1.0 };
                let pw = self.cp(i, j) * wij;
                for k in 0..=d {
                    let bu = nu[k][r];
                    if bu == 0.0 {
                        continue;
                    }
                    for l in 0..=(d - k) {
                        let b = bu * nv[l][s_];
                        if b == 0.0 {
                            continue;
                        }
                        a[k][l] += pw * b;
                        w[k][l] += b * wij;
                    }
                }
            }
        }
        let mut s = [[Vec3::ZERO; 3]; 3];
        if !rational {
            for k in 0..=d {
                for l in 0..=(d - k) {
                    s[k][l] = a[k][l];
                }
            }
            return s;
        }
        for k in 0..=d {
            for l in 0..=(d - k) {
                let mut val = a[k][l];
                for j in 1..=l {
                    val -= s[k][l - j] * (binomial(l, j) * w[0][j]);
                }
                for i in 1..=k {
                    val -= s[k - i][l] * (binomial(k, i) * w[i][0]);
                    let mut inner = Vec3::ZERO;
                    for j in 1..=l {
                        inner += s[k - i][l - j] * (binomial(l, j) * w[i][j]);
                    }
                    val -= inner * binomial(k, i);
                }
                s[k][l] = val / w[0][0];
            }
        }
        s
    }

    pub fn frame(&self, u: f64, v: f64) -> SurfaceFrame {
        let d = self.derivatives(u, v, 2);
        let n = d[1][0].cross(d[0][1]).normalized(1e-300).unwrap_or(Vec3::ZERO);
        SurfaceFrame { point: d[0][0], su: d[1][0], sv: d[0][1], suu: d[2][0], suv: d[1][1], svv: d[0][2], normal: n }
    }

    /// Point and unit normal. On a collapsed edge (the pole of a sphere or cone) or where the two directions are
    /// parallel the cross product is only rounding noise: there the normal a millionth of the range further in.
    pub fn point_normal(&self, u: f64, v: f64) -> (Vec3, Vec3) {
        let d = self.derivatives(u, v, 1);
        (d[0][0], self.unit_normal(u, v, d[1][0], d[0][1]))
    }

    /// The unit normal at (u, v) from the derivatives there (see `point_normal` for collapsed edges).
    pub fn unit_normal(&self, u: f64, v: f64, su: Vec3, sv: Vec3) -> Vec3 {
        let mut c = su.cross(sv);
        if collapsed(su, sv) {
            let (a, b) = self.further_in(u, v, 1e-6);
            let e = self.derivatives(a, b, 1);
            let n = e[1][0].cross(e[0][1]);
            if n.norm() > 1e-13 * (e[1][0].norm2() + e[0][1].norm2()) {
                c = n;
            }
        }
        c.normalized(1e-300).unwrap_or(Vec3::ZERO)
    }

    /// The frame at (u, v); on a collapsed edge, where no curvature can be read, the one a ten-thousandth of the range
    /// further in (with the point itself).
    ///
    /// Curvature needs a wider test than the normal: within about 1e-8 of a collapsed edge (|S_u x S_v| below
    /// 1e-8 (|S_u|^2 + |S_v|^2), the rule of measure._curvatures) the second fundamental form is mostly rounding (a sphere
    /// R 50 gave Gaussian -6400 1/m^2 there). And a point a float rounding away from a collapsed edge (the display's (u, v)
    /// are single precision: 0.1 is 0.10000000149) is read on that edge. Elsewhere the frame is the plain one, bit for bit.
    pub fn frame_in(&self, u: f64, v: f64) -> SurfaceFrame {
        let f = self.frame(u, v);
        let (u, v, e) = match self.on_near_edge(u, v) {
            Some((a, b)) => {
                let g = self.frame(a, b);
                if thin(g.su, g.sv) { (a, b, g) } else { (u, v, f) }
            }
            None => (u, v, f),
        };
        if !thin(e.su, e.sv) {
            return f;
        }
        let (a, b) = self.further_in(u, v, 1e-4);
        let g = self.frame(a, b);
        if thin(g.su, g.sv) { f } else { SurfaceFrame { point: f.point, ..g } }
    }

    /// (u, v) moved onto the domain's edge when it lies within a single-precision rounding of it (None when not near one).
    fn on_near_edge(&self, u: f64, v: f64) -> Option<(f64, f64)> {
        let snap = |t: f64, (t0, t1): (f64, f64)| {
            let tol = 1e-6 * ((t1 - t0).abs() + t0.abs().max(t1.abs()));
            if (t - t0).abs() <= tol && t != t0 {
                Some(t0)
            } else if (t - t1).abs() <= tol && t != t1 {
                Some(t1)
            } else {
                None
            }
        };
        match (snap(u, self.domain_u()), snap(v, self.domain_v())) {
            (None, None) => None,
            (a, b) => Some((a.unwrap_or(u), b.unwrap_or(v))),
        }
    }

    fn further_in(&self, u: f64, v: f64, part: f64) -> (f64, f64) {
        let ((u0, u1), (v0, v1)) = (self.domain_u(), self.domain_v());
        (u + part * (0.5 * (u0 + u1) - u), v + part * (0.5 * (v0 + v1) - v))
    }

    /// Swap the u and v directions (normal flips).
    pub fn transposed(&self) -> NurbsSurface {
        let mut pts = Vec::with_capacity(self.points.len());
        let mut ws = self.weights.as_ref().map(|_| Vec::with_capacity(self.points.len()));
        for j in 0..self.count_v {
            for i in 0..self.count_u {
                pts.push(self.cp(i, j));
                if let Some(w) = ws.as_mut() {
                    w.push(self.weight(i, j));
                }
            }
        }
        NurbsSurface {
            degree_u: self.degree_v,
            degree_v: self.degree_u,
            knots_u: self.knots_v.clone(),
            knots_v: self.knots_u.clone(),
            count_u: self.count_v,
            count_v: self.count_u,
            points: pts,
            weights: ws,
        }
    }

    /// Reverse the u direction (normal flips).
    pub fn reversed_u(&self) -> NurbsSurface {
        let (a, b) = (self.knots_u[0], *self.knots_u.last().unwrap());
        let mut out = self.clone();
        out.knots_u = self.knots_u.iter().rev().map(|&k| a + b - k).collect();
        for i in 0..self.count_u {
            for j in 0..self.count_v {
                let src = self.idx(self.count_u - 1 - i, j);
                out.points[self.idx(i, j)] = self.points[src];
                if let (Some(w), Some(sw)) = (out.weights.as_mut(), self.weights.as_ref()) {
                    w[self.idx(i, j)] = sw[src];
                }
            }
        }
        out
    }

    /// Reverse the v direction (normal flips).
    pub fn reversed_v(&self) -> NurbsSurface {
        self.transposed().reversed_u().transposed()
    }

    /// Reorient so that `edge` becomes the V1 edge (v = v_max). Returns the
    /// reoriented surface; the boundary's u direction follows the original edge
    /// direction (increasing u or v of the original).
    pub fn with_edge_at_v1(&self, edge: Edge) -> NurbsSurface {
        match edge {
            Edge::V1 => self.clone(),
            Edge::V0 => self.reversed_v(),
            Edge::U1 => self.transposed(),
            Edge::U0 => self.transposed().reversed_v(),
        }
    }

    /// Reorient so that `edge` becomes the V0 edge (v = v_min).
    pub fn with_edge_at_v0(&self, edge: Edge) -> NurbsSurface {
        match edge {
            Edge::V0 => self.clone(),
            Edge::V1 => self.reversed_v(),
            Edge::U0 => self.transposed(),
            Edge::U1 => self.transposed().reversed_v(),
        }
    }

    /// Inverse of `with_edge_at_v1` (restores the original orientation).
    pub fn undo_edge_at_v1(&self, edge: Edge) -> NurbsSurface {
        match edge {
            Edge::V1 => self.clone(),
            Edge::V0 => self.reversed_v(),
            Edge::U1 => self.transposed(),
            Edge::U0 => self.reversed_v().transposed(),
        }
    }

    /// Inverse of `with_edge_at_v0`.
    pub fn undo_edge_at_v0(&self, edge: Edge) -> NurbsSurface {
        match edge {
            Edge::V0 => self.clone(),
            Edge::V1 => self.reversed_v(),
            Edge::U0 => self.transposed(),
            Edge::U1 => self.reversed_v().transposed(),
        }
    }

    /// Boundary curve along `edge`, parameterised along the original u (for V edges) or v (for U edges).
    pub fn edge_curve(&self, edge: Edge) -> NurbsCurve {
        let (fixed_u, at_max) = match edge {
            Edge::U0 => (true, false),
            Edge::U1 => (true, true),
            Edge::V0 => (false, false),
            Edge::V1 => (false, true),
        };
        // Boundary rows of a clamped net are exact; for unclamped knots, evaluate
        // the iso-curve by blending rows with the basis at the boundary parameter.
        if fixed_u {
            let u = if at_max { self.domain_u().1 } else { self.domain_u().0 };
            let span = find_span(&self.knots_u, self.degree_u, self.count_u, u);
            let nb = basis_derivatives(&self.knots_u, self.degree_u, span, u, 0);
            let mut pts = vec![Vec3::ZERO; self.count_v];
            let mut ws = vec![0.0; self.count_v];
            for (j, (pt, wt)) in pts.iter_mut().zip(ws.iter_mut()).enumerate() {
                for r in 0..=self.degree_u {
                    let i = span - self.degree_u + r;
                    let w = self.weight(i, j);
                    *pt += self.cp(i, j) * (nb[0][r] * w);
                    *wt += nb[0][r] * w;
                }
            }
            let points = pts.iter().zip(&ws).map(|(&p, &w)| p / w).collect();
            let weights = if self.weights.is_some() { Some(ws) } else { None };
            NurbsCurve { degree: self.degree_v, knots: self.knots_v.clone(), points, weights }
        } else {
            let t = self.transposed();
            t.edge_curve(if at_max { Edge::U1 } else { Edge::U0 })
        }
    }

    /// (u, v) parameters of boundary parameter `t` (in the edge curve's domain) on `edge`.
    pub fn edge_uv(&self, edge: Edge, t: f64) -> (f64, f64) {
        let (u0, u1) = self.domain_u();
        let (v0, v1) = self.domain_v();
        match edge {
            Edge::U0 => (u0, t),
            Edge::U1 => (u1, t),
            Edge::V0 => (t, v0),
            Edge::V1 => (t, v1),
        }
    }

    /// Regular grid tessellation for display: vertices, normals and quads (as index quadruples).
    pub fn tessellate(&self, steps_u: usize, steps_v: usize) -> (Vec<Vec3>, Vec<Vec3>, Vec<[u32; 4]>) {
        let (su, sv) = (steps_u.max(1), steps_v.max(1));
        let (u0, u1) = self.domain_u();
        let (v0, v1) = self.domain_v();
        let mut verts = Vec::with_capacity((su + 1) * (sv + 1));
        let mut normals = Vec::with_capacity(verts.capacity());
        // the basis functions (and first derivatives) of each row and column once, not per point
        let (p, q) = (self.degree_u, self.degree_v);
        let rows: Vec<(f64, usize, Vec<Vec<f64>>)> = (0..=su)
            .map(|i| {
                let u = u0 + (u1 - u0) * i as f64 / su as f64;
                let k = find_span(&self.knots_u, p, self.count_u, u);
                (u, k, basis_derivatives(&self.knots_u, p, k, u, 1))
            })
            .collect();
        let cols: Vec<(f64, usize, Vec<Vec<f64>>)> = (0..=sv)
            .map(|j| {
                let v = v0 + (v1 - v0) * j as f64 / sv as f64;
                let k = find_span(&self.knots_v, q, self.count_v, v);
                (v, k, basis_derivatives(&self.knots_v, q, k, v, 1))
            })
            .collect();
        for (u, ku, nu) in &rows {
            for (v, kv, nv) in &cols {
                // homogeneous sums: A (point), Au, Av and the weights w, wu, wv
                let (mut a, mut au, mut av) = (Vec3::ZERO, Vec3::ZERO, Vec3::ZERO);
                let (mut w, mut wu, mut wv) = (0.0, 0.0, 0.0);
                for r in 0..=p {
                    let i = ku - p + r;
                    for c in 0..=q {
                        let j = kv - q + c;
                        let wij = self.weight(i, j);
                        let pw = self.cp(i, j) * wij;
                        let (b, bu, bv) = (nu[0][r] * nv[0][c], nu[1][r] * nv[0][c], nu[0][r] * nv[1][c]);
                        a += pw * b;
                        au += pw * bu;
                        av += pw * bv;
                        w += wij * b;
                        wu += wij * bu;
                        wv += wij * bv;
                    }
                }
                let s0 = a / w;
                let su_ = (au - s0 * wu) / w;
                let sv_ = (av - s0 * wv) / w;
                verts.push(s0);
                normals.push(self.unit_normal(*u, *v, su_, sv_));
            }
        }
        let mut quads = Vec::with_capacity(su * sv);
        let row = (sv + 1) as u32;
        for i in 0..su as u32 {
            for j in 0..sv as u32 {
                let a = i * row + j;
                quads.push([a, a + row, a + row + 1, a + 1]);
            }
        }
        (verts, normals, quads)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The grid tessellation (bases per row / column) equals point-by-point evaluation.
    #[test]
    fn tessellate_matches_derivatives() {
        let cyl = quarter_cylinder(3.0, 2.0);
        let mut pts = vec![];
        for i in 0..5 {
            for j in 0..4 {
                pts.push(Vec3::new(i as f64, j as f64, ((i * 7 + j * 3) % 5) as f64 * 0.3));
            }
        }
        let multi = NurbsSurface::new(3, 2, vec![0.0, 0.0, 0.0, 0.0, 0.4, 1.0, 1.0, 1.0, 1.0], vec![0.0, 0.0, 0.0, 0.5, 1.0, 1.0, 1.0],
                                      5, 4, pts, None).unwrap();
        for s in [&cyl, &multi] {
            let (v, n, _) = s.tessellate(7, 5);
            let (u0, u1) = s.domain_u();
            let (v0, v1) = s.domain_v();
            for i in 0..=7 {
                for j in 0..=5 {
                    let u = u0 + (u1 - u0) * i as f64 / 7.0;
                    let w = v0 + (v1 - v0) * j as f64 / 5.0;
                    let d = s.derivatives(u, w, 1);
                    let nn = d[1][0].cross(d[0][1]).normalized(1e-300).unwrap();
                    assert!(v[i * 6 + j].distance(d[0][0]) < 1e-12);
                    assert!(n[i * 6 + j].distance(nn) < 1e-10);
                }
            }
        }
    }

    /// Quarter cylinder of radius r, height h: rational quadratic in u, linear in v.
    pub(crate) fn quarter_cylinder(r: f64, h: f64) -> NurbsSurface {
        let s = std::f64::consts::FRAC_1_SQRT_2;
        let ring = [Vec3::new(r, 0.0, 0.0), Vec3::new(r, r, 0.0), Vec3::new(0.0, r, 0.0)];
        let mut pts = vec![];
        let mut ws = vec![];
        for (i, p) in ring.iter().enumerate() {
            for j in 0..2 {
                pts.push(*p + Vec3::new(0.0, 0.0, h * j as f64));
                ws.push(if i == 1 { s } else { 1.0 });
            }
        }
        NurbsSurface::new(2, 1, bezier_knots(2), bezier_knots(1), 3, 2, pts, Some(ws)).unwrap()
    }

    /// An eighth of a sphere of radius r: the edge v = 1 is collapsed to its pole.
    fn octant(r: f64) -> NurbsSurface {
        let s = std::f64::consts::FRAC_1_SQRT_2;
        let (ring, prof, w) = ([(1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], [(1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], [1.0, s, 1.0]);
        let (mut pts, mut ws) = (vec![], vec![]);
        for (i, c) in ring.iter().enumerate() {
            for (j, p) in prof.iter().enumerate() {
                pts.push(Vec3::new(c.0 * p.0, c.1 * p.0, p.1) * r);
                ws.push(w[i] * w[j]);
            }
        }
        NurbsSurface::new(2, 2, bezier_knots(2), bezier_knots(2), 3, 3, pts, Some(ws)).unwrap()
    }

    /// At a pole the normal and the curvature are those of the surface round it: a display shaded with the noise of
    /// su x sv there had a dark spot.
    #[test]
    fn the_pole_of_a_sphere_has_a_normal_and_a_curvature() {
        let s = octant(50.0);
        let (v, n, _) = s.tessellate(8, 8);
        for (p, n) in v.iter().zip(&n) {
            assert!((n.dot(*p / 50.0) - 1.0).abs() < 1e-9, "{p:?} {n:?}");
        }
        let grid = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)];
        let (p, n, ..) = crate::trimmesh::finish(&s, (0.0, 1.0, 0.0, 1.0), &[grid.to_vec()], 4, (1.0, 1.0), &grid, &[[0, 1, 2], [0, 2, 3]]);
        assert!(p.len() == 4 && p.iter().zip(&n).all(|(p, n)| (n.dot(*p / 50.0) - 1.0).abs() < 1e-9), "{n:?}");
        for u in [0.0, 0.3, 1.0] {
            let (k, h) = s.frame_in(u, 1.0).gaussian_mean();
            assert!((k - 4e-4).abs() < 1e-9 && (h.abs() - 0.02).abs() < 1e-7, "{k} {h}");
        }
    }

    #[test]
    fn cylinder_normal_curvatures() {
        let c = quarter_cylinder(4.0, 3.0);
        for (u, v) in [(0.0, 0.0), (0.3, 0.5), (1.0, 1.0)] {
            let f = c.frame(u, v);
            assert!((Vec3::new(f.point.x, f.point.y, 0.0).norm() - 4.0).abs() < 1e-12);
            let around = f.normal_curvature(f.su).abs();
            let along = f.normal_curvature(f.sv).abs();
            assert!((around - 0.25).abs() < 1e-10, "around {around}");
            assert!(along < 1e-12);
            let (k, h) = f.gaussian_mean();
            assert!(k.abs() < 1e-12);
            assert!((h.abs() - 0.125).abs() < 1e-10);
        }
    }

    #[test]
    fn surface_derivatives_match_finite_differences() {
        let mut pts = vec![];
        let mut ws = vec![];
        for i in 0..4 {
            for j in 0..3 {
                let (x, y) = (i as f64, j as f64);
                pts.push(Vec3::new(x, y, (x * 0.7).sin() + 0.3 * y * y));
                ws.push(1.0 + 0.2 * ((i + 2 * j) % 3) as f64);
            }
        }
        let s = NurbsSurface::new(3, 2, bezier_knots(3), bezier_knots(2), 4, 3, pts, Some(ws)).unwrap();
        let h = 1e-5;
        for (u, v) in [(0.2, 0.3), (0.6, 0.8), (0.9, 0.1)] {
            let d = s.derivatives(u, v, 2);
            let du = (s.derivatives(u + h, v, 1)[0][0] - s.derivatives(u - h, v, 1)[0][0]) / (2.0 * h);
            let dv = (s.derivatives(u, v + h, 1)[0][0] - s.derivatives(u, v - h, 1)[0][0]) / (2.0 * h);
            let duv = (s.derivatives(u, v + h, 1)[1][0] - s.derivatives(u, v - h, 1)[1][0]) / (2.0 * h);
            let duu = (s.derivatives(u + h, v, 1)[1][0] - s.derivatives(u - h, v, 1)[1][0]) / (2.0 * h);
            assert!((du - d[1][0]).norm() < 1e-6);
            assert!((dv - d[0][1]).norm() < 1e-6);
            assert!((duv - d[1][1]).norm() < 1e-5);
            assert!((duu - d[2][0]).norm() < 1e-5);
        }
    }

    #[test]
    fn reorientation_round_trips() {
        let c = quarter_cylinder(2.0, 1.0);
        for e in [Edge::U0, Edge::U1, Edge::V0, Edge::V1] {
            assert_eq!(c.with_edge_at_v1(e).undo_edge_at_v1(e), c);
            assert_eq!(c.with_edge_at_v0(e).undo_edge_at_v0(e), c);
            // the chosen edge really is at v = v_max / v_min
            let a = c.with_edge_at_v1(e).edge_curve(Edge::V1);
            let b = c.edge_curve(e);
            let pa = a.point(a.domain().0);
            assert!(b.closest_param(pa).is_finite());
            assert!(b.point(b.closest_param(pa)).distance(pa) < 1e-12);
        }
    }

    #[test]
    fn edge_curve_matches_surface_boundary() {
        let c = quarter_cylinder(3.0, 2.0);
        let e = c.edge_curve(Edge::V1);
        for t in [0.0, 0.4, 1.0] {
            assert!(e.point(t).distance(c.point(t, 1.0)) < 1e-12);
        }
        let e = c.edge_curve(Edge::U0);
        for t in [0.0, 0.4, 1.0] {
            assert!(e.point(t).distance(c.point(0.0, t)) < 1e-12);
        }
    }
}
