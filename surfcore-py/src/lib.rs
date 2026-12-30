// SPDX-License-Identifier: Apache-2.0
//! Python bindings for surfcore. Plain tuples and lists only, so the Blender
//! side needs no extra packages.
//!
//! Surface tuple: (degree_u, degree_v, knots_u, knots_v, count_u, count_v, points, weights)
//!   points: list of (x, y, z), row-major (index i * count_v + j, i along u)
//!   weights: list of floats or None
//! Curve tuple: (degree, knots, points, weights)
//! Edges: "U0", "U1", "V0", "V1". Ends: "start", "end". Levels: "G0".."G3".

mod meshops_py;
mod surfcheck_py;

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyBytes;
use surfcore::{AlignOptions, Edge, End, Level, NurbsCurve, NurbsSurface, Tolerances, Vec3};

type P3 = [f64; 3];
type SurfT = (usize, usize, Vec<f64>, Vec<f64>, usize, usize, Vec<P3>, Option<Vec<f64>>);
type CurveT = (usize, Vec<f64>, Vec<P3>, Option<Vec<f64>>);

fn err(e: surfcore::Error) -> PyErr {
    PyValueError::new_err(e.to_string())
}

fn to_surface(t: SurfT) -> PyResult<NurbsSurface> {
    let (du, dv, ku, kv, nu, nv, pts, w) = t;
    NurbsSurface::new(du, dv, ku, kv, nu, nv, pts.into_iter().map(Vec3::from_array).collect(), w).map_err(err)
}

fn from_surface(s: &NurbsSurface) -> SurfT {
    (
        s.degree_u,
        s.degree_v,
        s.knots_u.clone(),
        s.knots_v.clone(),
        s.count_u,
        s.count_v,
        s.points.iter().map(|p| p.to_array()).collect(),
        s.weights.clone(),
    )
}

fn to_curve(t: CurveT) -> PyResult<NurbsCurve> {
    let (d, k, pts, w) = t;
    NurbsCurve::new(d, k, pts.into_iter().map(Vec3::from_array).collect(), w).map_err(err)
}

fn from_curve(c: &NurbsCurve) -> CurveT {
    (c.degree, c.knots.clone(), c.points.iter().map(|p| p.to_array()).collect(), c.weights.clone())
}

fn edge(s: &str) -> PyResult<Edge> {
    match s.to_ascii_uppercase().as_str() {
        "U0" => Ok(Edge::U0),
        "U1" => Ok(Edge::U1),
        "V0" => Ok(Edge::V0),
        "V1" => Ok(Edge::V1),
        _ => Err(PyValueError::new_err("edge must be U0, U1, V0 or V1")),
    }
}

fn end(s: &str) -> PyResult<End> {
    match s.to_ascii_lowercase().as_str() {
        "start" => Ok(End::Start),
        "end" => Ok(End::End),
        _ => Err(PyValueError::new_err("end must be 'start' or 'end'")),
    }
}

fn level(s: &str) -> PyResult<Level> {
    match s.to_ascii_uppercase().as_str() {
        "G0" => Ok(Level::G0),
        "G1" => Ok(Level::G1),
        "G2" => Ok(Level::G2),
        "G3" => Ok(Level::G3),
        _ => Err(PyValueError::new_err("level must be G0, G1, G2 or G3")),
    }
}

fn level_str(l: Level) -> &'static str {
    match l {
        Level::None => "none",
        Level::G0 => "G0",
        Level::G1 => "G1",
        Level::G2 => "G2",
        Level::G3 => "G3",
    }
}

fn tolerances(position: f64, tangent_deg: f64, curvature_rel: f64) -> Tolerances {
    Tolerances { position, tangent_deg, curvature_rel, ..Tolerances::default() }
}

/// Library version.
#[pyfunction]
fn version() -> &'static str {
    env!("CARGO_PKG_VERSION")
}

/// Bezier surface tuple from a count_u x count_v net (row-major points).
#[pyfunction]
fn bezier_surface(count_u: usize, count_v: usize, points: Vec<P3>) -> PyResult<SurfT> {
    let s = NurbsSurface::bezier(count_u, count_v, points.into_iter().map(Vec3::from_array).collect()).map_err(err)?;
    Ok(from_surface(&s))
}

/// Tessellate: returns (vertices, normals) on a (steps_u+1) x (steps_v+1) grid, row-major.
#[pyfunction]
fn tessellate(surface: SurfT, steps_u: usize, steps_v: usize) -> PyResult<(Vec<P3>, Vec<P3>)> {
    let s = to_surface(surface)?;
    let (v, n, _) = s.tessellate(steps_u, steps_v);
    Ok((v.iter().map(|p| p.to_array()).collect(), n.iter().map(|p| p.to_array()).collect()))
}

/// Curvature at (u, v) points (Alias Curvature Evaluation): kind "PMAX", "PMIN", "GAUSS", "MEAN", "U", "V",
/// "X", "Y", "Z". Signed: positive where the surface bends towards its normal (du x dv).
#[pyfunction]
fn surface_curvature(surface: SurfT, uvs: Vec<(f64, f64)>, kind: &str) -> PyResult<Vec<f64>> {
    Ok(to_surface(surface)?.curvature_at(&uvs, curvature_kind(kind)?))
}

/// surface_curvature of many surfaces on all cores: faces = [(surface, (u, v) points as float64 bytes)]; float64 bytes each.
#[pyfunction]
fn surface_curvatures<'py>(py: Python<'py>, faces: Vec<(SurfT, Bound<'py, PyBytes>)>, kind: &str) -> PyResult<Vec<Bound<'py, PyBytes>>> {
    let k = curvature_kind(kind)?;
    let mut v = Vec::with_capacity(faces.len());
    for (s, b) in faces {
        let f = |b: &[u8]| f64::from_le_bytes(b.try_into().unwrap());
        v.push((to_surface(s)?, b.as_bytes().chunks_exact(16).map(|c| (f(&c[..8]), f(&c[8..]))).collect()));
    }
    let out = py.detach(|| surfcore::surface::NurbsSurface::curvatures(&v, k));
    Ok(out.iter().map(|x| raw_bytes(py, x)).collect())
}

fn curvature_kind(kind: &str) -> PyResult<surfcore::surface::CurvatureKind> {
    use surfcore::surface::CurvatureKind as K;
    Ok(match kind {
        "PMAX" => K::PrincipalMax,
        "PMIN" => K::PrincipalMin,
        "GAUSS" => K::Gaussian,
        "MEAN" => K::Mean,
        "U" => K::U,
        "V" => K::V,
        "X" => K::Axis(0),
        "Y" => K::Axis(1),
        "Z" => K::Axis(2),
        _ => return Err(PyValueError::new_err("kind: PMAX, PMIN, GAUSS, MEAN, U, V, X, Y or Z")),
    })
}

/// Align `slave` to `master` across the given edges. Returns (new_slave, (b1, b2, b3), far_end_affected).
#[pyfunction]
#[pyo3(signature = (master, master_edge, slave, slave_edge, continuity="G2", tangent_scale=1.0))]
fn align_surface(master: SurfT, master_edge: &str, slave: SurfT, slave_edge: &str, continuity: &str, tangent_scale: f64) -> PyResult<(SurfT, (f64, f64, f64), bool)> {
    let m = to_surface(master)?;
    let s = to_surface(slave)?;
    let opts = AlignOptions { continuity: level(continuity)?, tangent_scale, ..Default::default() };
    let r = surfcore::align_surface(&m, edge(master_edge)?, &s, edge(slave_edge)?, &opts).map_err(err)?;
    Ok((from_surface(&r.result), (r.betas[0], r.betas[1], r.betas[2]), r.far_end_affected))
}

/// Object Edit > Align with Alias' rule and options (align_alias.rs). `data`: the (u, v) polyline of a trim edge or a
/// curve on surface of the master instead of `master_edge` ("TRIM"), with the master's trim loops. Returns (new slave,
/// betas, far end affected, contact (u, v) polyline, gap).
#[pyfunction]
#[pyo3(signature = (master, master_edge, slave, slave_edge, continuity="G0", tangent_scale=1.0, influence=0.0, tangent_balance=false,
                    partial=false, lock_position=false, blend_rows=0, blend_factor=1.0, skew_start=false, skew_end=false, vector=None,
                    refine_tol=0.0, data=Vec::new(), trims=Vec::new(), planes=false, cubic=false, steps=0.0))]
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
fn align_alias(master: SurfT, master_edge: &str, slave: SurfT, slave_edge: &str, continuity: &str, tangent_scale: f64, influence: f64,
               tangent_balance: bool, partial: bool, lock_position: bool, blend_rows: usize, blend_factor: f64, skew_start: bool,
               skew_end: bool, vector: Option<P3>, refine_tol: f64, data: Vec<(f64, f64)>, trims: Loops, planes: bool, cubic: bool, steps: f64)
               -> PyResult<(SurfT, (f64, f64, f64), bool, Vec<(f64, f64)>, f64)> {
    let (m, s) = (to_surface(master)?, to_surface(slave)?);
    let o = surfcore::align_alias::AliasAlign {
        continuity: level(continuity)?,
        tangent_scale,
        influence,
        planes,
        cubic,
        steps: if steps > 0.0 { Some(steps) } else { None },
        tangent_balance,
        partial,
        lock_position,
        blend_rows,
        blend_factor,
        skew: (skew_start, skew_end),
        vector: vector.map(v3),
        refine_tol: if refine_tol > 0.0 { Some(refine_tol) } else { None },
    };
    let (r, contact, gap) = if master_edge == "TRIM" {
        let f = surfcore::align_face::align_surface_to_trim(&m, &data, &trims, &s, edge(slave_edge)?, &o).map_err(err)?;
        (f.align, f.contact, f.gap)
    } else {
        (surfcore::align_alias::align_surface_alias(&m, edge(master_edge)?, &s, edge(slave_edge)?, &o).map_err(err)?, Vec::new(), 0.0)
    };
    Ok((from_surface(&r.result), (r.betas[0], r.betas[1], r.betas[2]), r.far_end_affected, contact, gap))
}

/// Align the slave's edge to a curve on `master` (Alias Align to a trimmed edge, or Alignment Type
/// Project): kind "TRIM" (data = the trim edge's (u, v) polyline), "PROJECT" (vector = direction) or
/// "NORMAL". `trims`: the master's trim loops (which side it continues on). refine_tol > 0 adds spans to
/// the slave along the edge until it follows the curve (Explicit Control off). Returns (new slave, betas,
/// far end affected, contact (u, v) polyline, gap).
#[pyfunction]
#[pyo3(signature = (master, kind, slave, slave_edge, continuity="G0", tangent_scale=1.0, data=Vec::new(), vector=[0.0, 0.0, -1.0], trims=Vec::new(), refine_tol=0.0))]
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
fn align_surface_face(master: SurfT, kind: &str, slave: SurfT, slave_edge: &str, continuity: &str, tangent_scale: f64,
                      data: Vec<(f64, f64)>, vector: P3, trims: Loops, refine_tol: f64)
                      -> PyResult<(SurfT, (f64, f64, f64), bool, Vec<(f64, f64)>, f64)> {
    use surfcore::align_face::{align_surface_to_face, FaceTarget};
    let m = to_surface(master)?;
    let s = to_surface(slave)?;
    let target = match kind {
        "TRIM" => FaceTarget::Trim(data),
        "NORMAL" => FaceTarget::Normal,
        _ => FaceTarget::Project(v3(vector)),
    };
    let opts = AlignOptions { continuity: level(continuity)?, tangent_scale, ..Default::default() };
    let tol = if refine_tol > 0.0 { Some(refine_tol) } else { None };
    let r = align_surface_to_face(&m, &target, &trims, &s, edge(slave_edge)?, &opts, tol).map_err(err)?;
    let b = r.align.betas;
    Ok((from_surface(&r.align.result), (b[0], b[1], b[2]), r.align.far_end_affected, r.contact, r.gap))
}

/// Continuity of the slave's edge with the master surface it lies on: (gap, normal angle deg, relative curvature diff).
#[pyfunction]
#[pyo3(signature = (slave, slave_edge, master, samples=40))]
fn face_edge_continuity(slave: SurfT, slave_edge: &str, master: SurfT, samples: usize) -> PyResult<(f64, f64, f64)> {
    Ok(surfcore::align_face::face_edge_continuity(&to_surface(slave)?, edge(slave_edge)?, &to_surface(master)?, samples))
}

/// Continuity along a shared edge: (level, max_gap, max_normal_angle_deg, max_curvature_rel_diff).
#[pyfunction]
#[pyo3(signature = (a, edge_a, b, edge_b, samples=50, position=0.001, tangent_deg=0.01, curvature_rel=0.005))]
#[allow(clippy::too_many_arguments)]
fn surface_continuity(a: SurfT, edge_a: &str, b: SurfT, edge_b: &str, samples: usize, position: f64, tangent_deg: f64, curvature_rel: f64) -> PyResult<(String, f64, f64, f64)> {
    let sa = to_surface(a)?;
    let sb = to_surface(b)?;
    let r = surfcore::surface_edge(&sa, edge(edge_a)?, &sb, edge(edge_b)?, samples, &tolerances(position, tangent_deg, curvature_rel));
    Ok((level_str(r.level).to_string(), r.max_position_gap, r.max_normal_angle_deg, r.max_curvature_rel_diff))
}

/// Align curve `slave` (at slave_end) to `master` (at master_end). Returns (new_curve, betas, far_end_affected).
#[pyfunction]
#[pyo3(signature = (master, master_end, slave, slave_end, continuity="G2", tangent_scale=1.0))]
fn align_curve(master: CurveT, master_end: &str, slave: CurveT, slave_end: &str, continuity: &str, tangent_scale: f64) -> PyResult<(CurveT, (f64, f64, f64), bool)> {
    let m = to_curve(master)?;
    let s = to_curve(slave)?;
    let opts = AlignOptions { continuity: level(continuity)?, tangent_scale, ..Default::default() };
    let r = surfcore::align_curve(&m, end(master_end)?, &s, end(slave_end)?, &opts).map_err(err)?;
    Ok((from_curve(&r.result), (r.betas[0], r.betas[1], r.betas[2]), r.far_end_affected))
}

/// Blend curve between curve `a` (at end_a) and curve `b` (at end_b). Returns a curve tuple.
#[pyfunction]
#[pyo3(signature = (a, end_a, b, end_b, level_a="G2", level_b="G2", tangent_scale_a=1.0, tangent_scale_b=1.0, tight=false, degree=0))]
#[allow(clippy::too_many_arguments)]
fn blend_curve(a: CurveT, end_a: &str, b: CurveT, end_b: &str, level_a: &str, level_b: &str, tangent_scale_a: f64, tangent_scale_b: f64, tight: bool, degree: usize) -> PyResult<CurveT> {
    let ca = to_curve(a)?;
    let cb = to_curve(b)?;
    let c = surfcore::blend_curve_degree(&ca, end(end_a)?, &cb, end(end_b)?, level(level_a)?, level(level_b)?, tangent_scale_a, tangent_scale_b, tight, degree).map_err(err)?;
    Ok(from_curve(&c))
}

/// Blend surface between edge_a of `a` and edge_b of `b`. Returns a surface tuple (v = 0 at a, v = 1 at b).
#[pyfunction]
#[pyo3(signature = (a, edge_a, b, edge_b, level_a="G2", level_b="G2", tangent_scale_a=1.0, tangent_scale_b=1.0, law="CHORD"))]
#[allow(clippy::too_many_arguments)]
fn blend_surface(a: SurfT, edge_a: &str, b: SurfT, edge_b: &str, level_a: &str, level_b: &str, tangent_scale_a: f64, tangent_scale_b: f64, law: &str) -> PyResult<SurfT> {
    let sa = to_surface(a)?;
    let sb = to_surface(b)?;
    let s = surfcore::blend_surface_arc(&sa, edge(edge_a)?, &sb, edge(edge_b)?, level(level_a)?, level(level_b)?, tangent_scale_a, tangent_scale_b, match law {
        "ALIAS" => surfcore::TangentLaw::Alias,
        "ALIAS_ALONG" => surfcore::TangentLaw::AliasAlong,
        _ => surfcore::TangentLaw::Chord,
    }).map_err(err)?;
    Ok(from_surface(&s))
}

/// Continuity where curve a (at end_a) meets curve b (at end_b): (level, gap, tangent_angle_deg, curvature_rel_diff).
#[pyfunction]
#[pyo3(signature = (a, end_a, b, end_b, position=0.001, tangent_deg=0.01, curvature_rel=0.005))]
#[allow(clippy::too_many_arguments)]
fn curve_continuity(a: CurveT, end_a: &str, b: CurveT, end_b: &str, position: f64, tangent_deg: f64, curvature_rel: f64) -> PyResult<(String, f64, f64, f64)> {
    let ca = to_curve(a)?;
    let cb = to_curve(b)?;
    let r = surfcore::curve_joint(&ca, end(end_a)?, &cb, end(end_b)?, &tolerances(position, tangent_deg, curvature_rel));
    Ok((level_str(r.level).to_string(), r.position_gap, r.tangent_angle_deg, r.curvature_rel_diff))
}

/// Curvature comb of a curve: list of (point, tip).
#[pyfunction]
#[pyo3(signature = (curve, samples_per_span=32, scale=1.0))]
fn curvature_comb(curve: CurveT, samples_per_span: usize, scale: f64) -> PyResult<Vec<(P3, P3)>> {
    let c = to_curve(curve)?;
    Ok(c.curvature_comb(samples_per_span, scale).into_iter().map(|(p, t)| (p.to_array(), t.to_array())).collect())
}

/// Curvature combs of iso-curves. `direction` "v": curves running along v at
/// `count` evenly spaced u values (combs across V0/V1 edges); "u": the other way.
/// Returns one list of (point, tip) pairs per iso-curve; tips sit on the convex side.
#[pyfunction]
#[pyo3(signature = (surface, direction="v", count=9, samples=40, scale=1.0))]
fn iso_combs(surface: SurfT, direction: &str, count: usize, samples: usize, scale: f64) -> PyResult<Vec<Vec<(P3, P3)>>> {
    let s = to_surface(surface)?;
    let along_v = match direction {
        "v" | "V" => true,
        "u" | "U" => false,
        _ => return Err(PyValueError::new_err("direction must be 'u' or 'v'")),
    };
    let (u0, u1) = s.domain_u();
    let (v0, v1) = s.domain_v();
    let n = count.max(1);
    let m = samples.max(2);
    let mut out = Vec::with_capacity(n);
    for a in 0..n {
        let f = if n == 1 { 0.5 } else { a as f64 / (n - 1) as f64 };
        let mut line = Vec::with_capacity(m);
        for b in 0..m {
            let g = b as f64 / (m - 1) as f64;
            let (u, v) = if along_v { (u0 + (u1 - u0) * f, v0 + (v1 - v0) * g) } else { (u0 + (u1 - u0) * g, v0 + (v1 - v0) * f) };
            let d = s.derivatives(u, v, 2);
            let (d1, d2) = if along_v { (d[0][1], d[0][2]) } else { (d[1][0], d[2][0]) };
            let fr = surfcore::curve::frame_from_derivatives(d[0][0], d1, d2, Vec3::ZERO);
            line.push((fr.point.to_array(), (fr.point - fr.curvature_vector * scale).to_array()));
        }
        out.push(line);
    }
    Ok(out)
}

/// Write surfaces to an IGES file for checking in Alias. `items`: list of (label, surface).
#[pyfunction]
fn write_iges_surfaces(path: &str, items: Vec<(String, SurfT)>) -> PyResult<()> {
    let surfaces: Vec<(String, NurbsSurface)> = items.into_iter().map(|(l, s)| Ok((l, to_surface(s)?))).collect::<PyResult<_>>()?;
    let ents: Vec<surfcore::iges::Entity> = surfaces.iter().map(|(l, s)| surfcore::iges::Entity::Surface(s, l.as_str())).collect();
    let txt = surfcore::iges::write_iges(&ents, &surfcore::iges::IgesOptions { file_name: path.to_string(), ..Default::default() });
    std::fs::write(path, txt).map_err(|e| PyValueError::new_err(e.to_string()))
}

fn spacing(s: &str) -> PyResult<surfcore::Spacing> {
    match s {
        "uniform" | "UNIFORM" => Ok(surfcore::Spacing::Uniform),
        "chord" | "CHORD" => Ok(surfcore::Spacing::Chord),
        "centripetal" | "CENTRIPETAL" => Ok(surfcore::Spacing::Centripetal),
        _ => Err(PyValueError::new_err("spacing must be 'uniform', 'chord' or 'centripetal'")),
    }
}

/// New CV Curve: the points are the control points (progressive degree below degree+1 points).
#[pyfunction]
#[pyo3(signature = (points, degree=3, spacing="uniform"))]
fn curve_from_cvs(points: Vec<P3>, degree: usize, spacing: &str) -> PyResult<CurveT> {
    let p: Vec<Vec3> = points.into_iter().map(Vec3::from_array).collect();
    Ok(from_curve(&surfcore::cv_curve(&p, degree, self::spacing(spacing)?).map_err(err)?))
}

/// New Edit Point Curve: a curve through the points, as Alias builds it.
#[pyfunction]
#[pyo3(signature = (points, degree=3, spacing="chord"))]
fn curve_interpolate(points: Vec<P3>, degree: usize, spacing: &str) -> PyResult<CurveT> {
    let p: Vec<Vec3> = points.into_iter().map(Vec3::from_array).collect();
    Ok(from_curve(&surfcore::interpolate(&p, degree, self::spacing(spacing)?).map_err(err)?))
}

/// Points along the curve for display: `samples_per_span` per knot span.
#[pyfunction]
#[pyo3(signature = (curve, samples_per_span=24))]
fn curve_polyline(curve: CurveT, samples_per_span: usize) -> PyResult<Vec<P3>> {
    let c = to_curve(curve)?;
    Ok(c.polyline(samples_per_span.max(1)).into_iter().map(|p| p.to_array()).collect())
}

/// Closest point on the curve: (parameter, point).
#[pyfunction]
fn curve_closest(curve: CurveT, point: P3) -> PyResult<(f64, P3)> {
    let c = to_curve(curve)?;
    let u = c.closest_param(Vec3::from_array(point));
    Ok((u, c.point(u).to_array()))
}

/// Point and derivatives at u: list of nder+1 vectors.
#[pyfunction]
#[pyo3(signature = (curve, u, nder=1))]
fn curve_eval(curve: CurveT, u: f64, nder: usize) -> PyResult<Vec<P3>> {
    let c = to_curve(curve)?;
    Ok(c.derivatives(u, nder).into_iter().map(|p| p.to_array()).collect())
}

/// curve_eval at many parameters (float64 bytes): float64 x 3 bytes for each of the nder + 1 vectors of each.
#[pyfunction]
fn curve_eval_each<'py>(py: Python<'py>, curve: CurveT, us: &[u8], nder: usize) -> PyResult<Bound<'py, PyBytes>> {
    if us.len() % 8 != 0 {
        return Err(PyValueError::new_err("us: f64 each"));
    }
    let c = to_curve(curve)?;
    let out: Vec<P3> =
        us.chunks_exact(8).flat_map(|u| c.derivatives(f64::from_le_bytes(u.try_into().unwrap()), nder)).map(|p| p.to_array()).collect();
    Ok(raw_bytes(py, &out))
}

/// Write curves and surfaces to one IGES file. `curves`, `surfaces`: lists of (label, geometry).
/// `trims` (optional, parallel to `surfaces`): None, or the trim loops in (u, v) of that surface
/// (outer first, then holes); trimmed surfaces are written as IGES 144.
#[pyfunction]
#[pyo3(signature = (path, curves, surfaces=Vec::new(), trims=Vec::new()))]
fn write_iges(path: &str, curves: Vec<(String, CurveT)>, surfaces: Vec<(String, SurfT)>, trims: Vec<Option<Loops>>) -> PyResult<()> {
    let cs: Vec<(String, NurbsCurve)> = curves.into_iter().map(|(l, c)| Ok((l, to_curve(c)?))).collect::<PyResult<_>>()?;
    let ss: Vec<(String, NurbsSurface)> = surfaces.into_iter().map(|(l, s)| Ok((l, to_surface(s)?))).collect::<PyResult<_>>()?;
    let mut ents: Vec<surfcore::iges::Entity> = cs.iter().map(|(l, c)| surfcore::iges::Entity::Curve(c, l.as_str())).collect();
    for (i, (l, s)) in ss.iter().enumerate() {
        match trims.get(i).and_then(|t| t.as_ref()) {
            Some(loops) if !loops.is_empty() => ents.push(surfcore::iges::Entity::Trimmed(s, loops.as_slice(), l.as_str())),
            _ => ents.push(surfcore::iges::Entity::Surface(s, l.as_str())),
        }
    }
    let txt = surfcore::iges::write_iges(&ents, &surfcore::iges::IgesOptions { file_name: path.to_string(), ..Default::default() });
    std::fs::write(path, txt).map_err(|e| PyValueError::new_err(e.to_string()))
}

/// Change the degree of a curve: (new curve, largest deviation). Raising is exact.
#[pyfunction]
fn curve_change_degree(curve: CurveT, degree: usize) -> PyResult<(CurveT, f64)> {
    let c = to_curve(curve)?;
    let (n, dev) = surfcore::curve_with_degree(&c, degree).map_err(err)?;
    Ok((from_curve(&n), dev))
}

/// Change the degree of a surface in "u" or "v": (new surface, largest deviation). Raising is exact.
#[pyfunction]
fn surface_change_degree(surface: SurfT, direction: &str, degree: usize) -> PyResult<(SurfT, f64)> {
    let s = to_surface(surface)?;
    let along_u = match direction {
        "u" | "U" => true,
        "v" | "V" => false,
        _ => return Err(PyValueError::new_err("direction must be 'u' or 'v'")),
    };
    let (n, dev) = surfcore::surface_with_degree(&s, along_u, degree).map_err(err)?;
    Ok((from_surface(&n), dev))
}

/// Alias' fillet section as Bezier CVs in the oblique frame of its two tangent lines (corner at 0, contacts
/// at (1, 0) and (0, 1), `theta` = the corner angle between the lines): kind "G1_TANGENT" (form factor) or
/// "G2_CURVATURE" (form factor, two CVs on each tangent line). "G1_TANGENT:V3" ...: Explicit Control's V Degree (`section_of`).
#[pyfunction]
fn fillet_section_shape(kind: &str, form: f64, theta: f64) -> PyResult<Vec<(f64, f64)>> {
    match kind {
        "G1_TANGENT" => Ok(surfcore::build::g1_tangent_shape(form, theta)),
        "G1_TANGENT_ARC" => Ok(surfcore::build::arc_g1_shape(form, theta)),
        "G1_CIRCULAR_ARC" => Ok(surfcore::build::arc_circular_shape(theta)),
        "G2_CURVATURE" => Ok(surfcore::build::curvature_shape(form, 2, theta)),
        _ => {
            if let Some((k, n)) = kind.split_once(":V").and_then(|(k, n)| Some((k.split_once('_')?.1, n.parse::<usize>().ok()?))) {
                if surfcore::fillet_sections::has_degree(k, n) {
                    return Ok(surfcore::fillet_sections::degree_shape(k, n, form, theta));
                }
            }
            Err(pyo3::exceptions::PyValueError::new_err(format!("unknown section kind {kind}")))
        }
    }
}

/// The section of a Build Theoretical fillet between the contacts ca on a (at uva) and cb on b (at uvb), the tangent lines there
/// meeting at `corner`: (degree, knots, CVs from ca to cb). `section`, `form`: as in `section_of` ("G1_TANGENT_ARC" and
/// "G1_CIRCULAR_ARC" for the G1 sections).
#[pyfunction]
#[allow(clippy::too_many_arguments)]
fn fillet_section_between(a: SurfT, b: SurfT, section: &str, form: f64, corner: P3, ca: P3, cb: P3, uva: (f64, f64), uvb: (f64, f64)) -> PyResult<(usize, Vec<f64>, Vec<P3>)> {
    let c = surfcore::build::section_between(&section_of(section, form), &to_surface(a)?, &to_surface(b)?, Vec3::from_array(corner), Vec3::from_array(ca), Vec3::from_array(cb), uva, uvb).map_err(err)?;
    Ok((c.degree, c.knots.clone(), c.points.iter().map(|p| [p.x, p.y, p.z]).collect()))
}

/// Keypoint arc from a through b to c (Alias defaults: degree 6, one span).
#[pyfunction]
#[pyo3(signature = (a, b, c, degree=6, spans=1))]
fn arc_three_points(a: P3, b: P3, c: P3, degree: usize, spans: usize) -> PyResult<CurveT> {
    let arc = surfcore::arc_three_points(Vec3::from_array(a), Vec3::from_array(b), Vec3::from_array(c), degree, spans)
        .map_err(err)?;
    Ok(from_curve(&arc))
}

/// Keypoint circle: one open curve from `start` around `center` (Alias: degree 6, one span).
#[pyfunction]
#[pyo3(signature = (center, start, normal, degree=6, spans=1))]
fn circle_open(center: P3, start: P3, normal: P3, degree: usize, spans: usize) -> PyResult<CurveT> {
    let c = surfcore::circle_open(Vec3::from_array(center), Vec3::from_array(start), Vec3::from_array(normal), degree, spans)
        .map_err(err)?;
    Ok(from_curve(&c))
}

/// Periodic circle (Alias Curves > Circle: degree 5, 12 spans).
#[pyfunction]
#[pyo3(signature = (center, start, normal, degree=5, spans=12))]
fn circle_periodic(center: P3, start: P3, normal: P3, degree: usize, spans: usize) -> PyResult<CurveT> {
    let c = surfcore::circle_periodic(Vec3::from_array(center), Vec3::from_array(start), Vec3::from_array(normal), degree, spans)
        .map_err(err)?;
    Ok(from_curve(&c))
}

/// Periodic ellipse (Alias: degree 3, 36 spans, ratio 0.5).
#[pyfunction]
#[pyo3(signature = (center, major_end, normal, ratio=0.5, degree=3, spans=36))]
fn ellipse_periodic(center: P3, major_end: P3, normal: P3, ratio: f64, degree: usize, spans: usize) -> PyResult<CurveT> {
    let c = surfcore::ellipse_periodic(Vec3::from_array(center), Vec3::from_array(major_end), Vec3::from_array(normal), ratio, degree, spans)
        .map_err(err)?;
    Ok(from_curve(&c))
}

type Loops = Vec<Vec<(f64, f64)>>;

/// Read an IGES file: (faces, curves, unit_mm, warnings).
/// faces: (label, surface, trim loops in (u, v) - outer first, natural boundary?, colour or None).
#[pyfunction]
#[allow(clippy::type_complexity)]
fn read_iges(path: &str) -> PyResult<(Vec<(String, SurfT, Loops, bool, Option<[f64; 3]>)>, Vec<(String, CurveT)>, f64, Vec<String>)> {
    let bytes = std::fs::read(path).map_err(|e| PyValueError::new_err(e.to_string()))?;
    let text = String::from_utf8_lossy(&bytes);
    let m = std::panic::catch_unwind(|| surfcore::iges_read::read_iges(&text))
        .map_err(|_| PyValueError::new_err("the file is malformed (reader failed internally)"))?
        .map_err(err)?;
    let faces = m.faces.iter().map(|f| (f.label.clone(), from_surface(&f.surface), f.loops.clone(), f.natural, f.color)).collect();
    let curves = m.curves.iter().map(|c| (c.label.clone(), from_curve(&c.curve))).collect();
    Ok((faces, curves, m.unit_mm, m.warnings))
}

type Meta = (usize, i64, bool, Option<[f64; 3]>, String);

/// The parameter section of an IGES file: per entity a list of tokens (str) and stretches of numbers (bytes of
/// little-endian doubles). Returns the text and the number of lines of each entity.
#[pyfunction]
fn iges_param_section(entities: Vec<Vec<Bound<'_, PyAny>>>) -> PyResult<(String, Vec<usize>)> {
    use surfcore::iges_params::{section, Param};
    let mut all = Vec::with_capacity(entities.len());
    for e in &entities {
        let mut v = Vec::with_capacity(e.len());
        for p in e {
            v.push(match p.extract::<&[u8]>() {
                Ok(b) => Param::Reals(b.chunks_exact(8).map(|c| f64::from_le_bytes(c.try_into().unwrap())).collect()),
                Err(_) => Param::Token(p.extract::<String>()?),
            });
        }
        all.push(v);
    }
    section(&all).map_err(err)
}

/// Ambient occlusion: for every point (with its unit normal) the open share of `n` directions over its half sphere among the
/// triangles. Arrays as bytes: points, at, normals float64 x 3, tris uint32 x 3; returns float64.
#[pyfunction]
fn open_share<'py>(py: Python<'py>, points: &[u8], tris: &[u8], at: &[u8], normals: &[u8], n: usize, lift: f64) -> PyResult<Bound<'py, PyBytes>> {
    let p3 = |b: &[u8]| -> Vec<[f64; 3]> {
        b.chunks_exact(24).map(|c| std::array::from_fn(|k| f64::from_le_bytes(c[8 * k..8 * k + 8].try_into().unwrap()))).collect()
    };
    let t: Vec<[u32; 3]> =
        tris.chunks_exact(12).map(|c| std::array::from_fn(|k| u32::from_le_bytes(c[4 * k..4 * k + 4].try_into().unwrap()))).collect();
    let (p, a, w) = (p3(points), p3(at), p3(normals));
    if a.len() != w.len() || t.iter().flatten().any(|&i| i as usize >= p.len()) {
        return Err(pyo3::exceptions::PyValueError::new_err("open_share: arrays do not fit together"));
    }
    let at: Vec<_> = a.into_iter().zip(w).collect();
    let out = py.detach(|| surfcore::occlusion::open_share(&p, &t, &at, n, lift));
    Ok(PyBytes::new(py, &out.iter().flat_map(|x| x.to_le_bytes()).collect::<Vec<u8>>()))
}

/// Unify Object Normals (surfcore::sides): which faces run along each other within `tol` and, where nothing is that near, within
/// `wide`: [(a, b, gap, length running against each other, along each other, on each other with normals alike, opposite, how far they
/// go on into each other 0 .. 1, length with no third one there, found with the wide search)], and per face (length of the boundary, of it free).
#[pyfunction]
#[allow(clippy::type_complexity)]
fn face_meets(py: Python<'_>, faces: Vec<(SurfT, Loops)>, tol: f64, wide: f64) -> PyResult<(Vec<(usize, usize, f64, f64, f64, f64, f64, f64, f64, bool)>, Vec<(f64, f64)>)> {
    let surfs: Vec<(NurbsSurface, Loops)> = faces.into_iter().map(|(s, l)| Ok((to_surface(s)?, l))).collect::<PyResult<_>>()?;
    let (m, r) = py.detach(|| {
        let fb: Vec<surfcore::adjacency::FaceBoundary> = surfs.iter().map(|(s, l)| surfcore::adjacency::FaceBoundary { surface: s, loops: l }).collect();
        surfcore::sides::meets(&fb, tol, wide)
    });
    Ok((m.iter().map(|m| (m.a, m.b, m.gap, m.against, m.along, m.on_alike, m.on_opposite, m.open, m.lone, m.wide)).collect(), r.iter().map(|r| (r.length, r.free)).collect()))
}

/// The winding number of triangles at points on them (surfcore::sides::turning). Bytes: points, at float64 x 3, tris uint32 x 3, own (the
/// triangle each point lies in) uint32; returns float64.
#[pyfunction]
fn turning<'py>(py: Python<'py>, points: &[u8], tris: &[u8], at: &[u8], own: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
    let p3 = |b: &[u8]| -> Vec<[f64; 3]> {
        b.chunks_exact(24).map(|c| std::array::from_fn(|k| f64::from_le_bytes(c[8 * k..8 * k + 8].try_into().unwrap()))).collect()
    };
    let u = |b: &[u8]| -> Vec<u32> { b.chunks_exact(4).map(|c| u32::from_le_bytes(c.try_into().unwrap())).collect() };
    let t: Vec<[u32; 3]> = u(tris).chunks_exact(3).map(|c| [c[0], c[1], c[2]]).collect();
    let (p, a, o) = (p3(points), p3(at), u(own));
    if a.len() != o.len() || t.iter().flatten().any(|&i| i as usize >= p.len()) {
        return Err(pyo3::exceptions::PyValueError::new_err("turning: arrays do not fit together"));
    }
    let at: Vec<_> = a.into_iter().zip(o).collect();
    let out = py.detach(|| surfcore::sides::turning(&p, &t, &at));
    Ok(PyBytes::new(py, &out.iter().flat_map(|x| x.to_le_bytes()).collect::<Vec<u8>>()))
}

/// The winding number of triangles at points, in the shares of the triangles numbered alike in `of` (surfcore::sides::turning_shares). Bytes:
/// points, at float64 x 3, tris uint32 x 3, of (below n) uint32; returns float64, points x n.
#[pyfunction]
fn turning_shares<'py>(py: Python<'py>, points: &[u8], tris: &[u8], of: &[u8], n: usize, at: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
    let p3 = |b: &[u8]| -> Vec<[f64; 3]> {
        b.chunks_exact(24).map(|c| std::array::from_fn(|k| f64::from_le_bytes(c[8 * k..8 * k + 8].try_into().unwrap()))).collect()
    };
    let u = |b: &[u8]| -> Vec<u32> { b.chunks_exact(4).map(|c| u32::from_le_bytes(c.try_into().unwrap())).collect() };
    let t: Vec<[u32; 3]> = u(tris).chunks_exact(3).map(|c| [c[0], c[1], c[2]]).collect();
    let (p, a, o) = (p3(points), p3(at), u(of));
    if o.len() != t.len() || o.iter().any(|&k| k as usize >= n) || t.iter().flatten().any(|&i| i as usize >= p.len()) {
        return Err(pyo3::exceptions::PyValueError::new_err("turning_shares: arrays do not fit together"));
    }
    let out = py.detach(|| surfcore::sides::turning_shares(&p, &t, &o, n, &a));
    Ok(PyBytes::new(py, &out.iter().flatten().flat_map(|x| x.to_le_bytes()).collect::<Vec<u8>>()))
}

/// Which side of points on triangles is outside, by counting what rays meet (surfcore::sides::parity). Bytes: points, at, normals float64 x 3,
/// tris uint32 x 3; returns float64 x 2.
#[pyfunction]
fn ray_parity<'py>(py: Python<'py>, points: &[u8], tris: &[u8], at: &[u8], normals: &[u8], n: usize, lift: f64) -> PyResult<Bound<'py, PyBytes>> {
    let p3 = |b: &[u8]| -> Vec<[f64; 3]> {
        b.chunks_exact(24).map(|c| std::array::from_fn(|k| f64::from_le_bytes(c[8 * k..8 * k + 8].try_into().unwrap()))).collect()
    };
    let t: Vec<[u32; 3]> =
        tris.chunks_exact(12).map(|c| std::array::from_fn(|k| u32::from_le_bytes(c[4 * k..4 * k + 4].try_into().unwrap()))).collect();
    let (p, a, w) = (p3(points), p3(at), p3(normals));
    if a.len() != w.len() || t.iter().flatten().any(|&i| i as usize >= p.len()) {
        return Err(pyo3::exceptions::PyValueError::new_err("ray_parity: arrays do not fit together"));
    }
    let at: Vec<_> = a.into_iter().zip(w).collect();
    let out = py.detach(|| surfcore::sides::parity(&p, &t, &at, n, lift));
    Ok(PyBytes::new(py, &out.iter().flat_map(|x| [x.0, x.1]).flat_map(f64::to_le_bytes).collect::<Vec<u8>>()))
}

/// Pick Visible: which meshes are met first by the rays of a grid of pixels. meshes: (points as float32 x 3, triangles as
/// uint32 x 3, the 16 numbers of object -> clip space row by row); grid = (x0, y0, step, nx, ny, width, height).
#[pyfunction]
#[allow(clippy::type_complexity)]
fn visible_meshes(meshes: Vec<(Bound<'_, PyBytes>, Bound<'_, PyBytes>, [f64; 16])>, grid: (f64, f64, f64, usize, usize, f64, f64)) -> Vec<usize> {
    let data: Vec<(Vec<[f32; 3]>, Vec<[u32; 3]>)> = meshes.iter().map(|(p, t, _)| {
        let four = |b: &[u8], k: usize| -> [u8; 4] { b[k..k + 4].try_into().unwrap() };
        (p.as_bytes().chunks_exact(12).map(|b| std::array::from_fn(|k| f32::from_le_bytes(four(b, 4 * k)))).collect(),
         t.as_bytes().chunks_exact(12).map(|b| std::array::from_fn(|k| u32::from_le_bytes(four(b, 4 * k)))).collect())
    }).collect();
    let ms: Vec<surfcore::visible::Mesh> = data.iter().zip(&meshes).map(|((p, t), (_, _, m))| surfcore::visible::Mesh {
        points: p, tris: t, m: std::array::from_fn(|r| std::array::from_fn(|c| m[4 * r + c])),
    }).collect();
    let (x0, y0, step, nx, ny, width, height) = grid;
    surfcore::visible::visible(&ms, &surfcore::visible::Grid { x0, y0, step, nx, ny, width, height })
}

/// Trim loops refined until the 3D polyline through their surface points stays within `tol` of the surface's image of
/// each (u, v) segment (cadio.dense_loop), and those points: [(uv loop, 3D points)].
#[pyfunction]
fn dense_loops(surface: SurfT, loops: Loops, tol: f64, depth: usize) -> PyResult<Vec<(Vec<(f64, f64)>, Vec<P3>)>> {
    let s = to_surface(surface)?;
    Ok(loops.iter().map(|l| {
        let d = surfcore::iges_params::dense_loop(&s, l, tol, depth.min(24));
        let p = d.iter().map(|&(u, v)| s.point_normal(u, v).0.to_array()).collect();
        (d, p)
    }).collect())
}

type Structured = (
    Vec<(String, SurfT, Loops, bool, Option<[f64; 3]>)>,
    Vec<(String, CurveT)>,
    f64,
    Vec<String>,
    (Vec<Meta>, Vec<Meta>, Vec<(String, Vec<usize>)>, Vec<(i64, String)>, Vec<(String, Vec<usize>)>, Vec<i64>, Vec<(String, P3, Meta)>),
);

fn structured(path: &str, read: fn(String) -> Result<surfcore::iges_read::IgesModel, surfcore::Error>) -> PyResult<Structured> {
    let bytes = std::fs::read(path).map_err(|e| PyValueError::new_err(e.to_string()))?;
    let text = String::from_utf8(bytes).unwrap_or_else(|e| String::from_utf8_lossy(e.as_bytes()).into_owned());
    let m = std::panic::catch_unwind(move || read(text))
        .map_err(|_| PyValueError::new_err("the file is malformed (reader failed internally)"))?
        .map_err(err)?;
    let meta = |x: &surfcore::iges_read::EntityMeta| (x.de, x.level, x.hidden, x.color, x.color_name.clone());
    let fm = m.faces.iter().map(|f| meta(&f.meta)).collect();
    let cm = m.curves.iter().map(|c| meta(&c.meta)).collect();
    // (moved, not copied: a large file's faces take gigabytes)
    let faces = m.faces.into_iter().map(|f| (f.label, from_surface(&f.surface), f.loops, f.natural, f.color)).collect();
    let curves = m.curves.iter().map(|c| (c.label.clone(), from_curve(&c.curve))).collect();
    let pts = m.points.iter().map(|p| (p.label.clone(), p.point.to_array(), meta(&p.meta))).collect();
    let gp: Vec<i64> = m.group_parents.iter().map(|p| p.map_or(-1, |i| i as i64)).collect();
    Ok((faces, curves, m.unit_mm, m.warnings, (fm, cm, m.groups, m.level_names, m.shells, gp, pts)))
}

/// IGES structure as Alias reads it, next to the same faces and curves as read_iges:
/// (faces, curves, unit_mm, warnings, (face_meta, curve_meta, groups, level_names, shells, group_parents, points)).
/// meta = (DE number, level, hidden, colour, colour name); groups = [(name, [DE numbers])], nested ones flattened;
/// shells = [(name, [DE numbers of their faces])]; group_parents = per group the index of the group it is in, or -1
/// (subfigure instances nest); points = [(label, (x, y, z), meta)].
#[pyfunction]
fn read_iges_structured(path: &str) -> PyResult<Structured> {
    structured(path, |t| surfcore::iges_read::read_iges(&t))
}

/// Read a STEP file with its structure: same result shape as read_iges_structured (assembly instances as groups,
/// B-rep shells, layers as levels).
#[pyfunction]
fn read_step_structured(path: &str) -> PyResult<Structured> {
    structured(path, surfcore::step_read::read_step_owned)
}

/// A surface as it is stored on its object, read later (on all cores).
struct Stored {
    surface: String,
    points: Vec<Vec3>,
    trim: Option<String>,
    item: surfcore::step_write::Item,
    shell: Option<String>,
}

/// Collects the objects of a STEP export one by one (nothing of them stays in Python) and writes the file
/// (surfcore::step_write). Points times `scale` are mm; layer and colour -1: none; node: the group's index.
#[pyclass]
struct StepWriter {
    scale: f64,
    items: Vec<surfcore::step_write::Item>,
    shells: Vec<(String, Vec<usize>)>,
    shell_at: std::collections::HashMap<String, usize>,
    stored: Vec<Stored>,
    waiting: usize,
    skipped: Vec<(String, String)>,
}

impl StepWriter {
    fn push(&mut self, item: surfcore::step_write::Item, shell: Option<String>) {
        if let Some(s) = shell {
            let at = *self.shell_at.entry(s.clone()).or_insert_with(|| {
                self.shells.push((s, Vec::new()));
                self.shells.len() - 1
            });
            self.shells[at].1.push(self.items.len());
        }
        self.items.push(item);
    }

    /// The stored texts read: one item for each region of a trim.
    fn read(&mut self) {
        use surfcore::step_write::{Item, Shape};
        let stored = std::mem::take(&mut self.stored);
        self.waiting = 0;
        let read = surfcore::par::map(&stored, 16, |s| {
            let surface = surfcore::stored::surface(&s.surface, s.points.clone()).ok_or("the stored surface cannot be read")?;
            let mut regions = match &s.trim {
                Some(t) => surfcore::stored::regions(surfcore::stored::loops(t).ok_or("the stored trim cannot be read")?),
                None => Vec::new(),
            };
            if regions.is_empty() {
                regions.push(Vec::new());
            }
            Ok::<_, &str>(regions.into_iter().map(|loops| Item { shape: Shape::Face { surface: surface.clone(), loops }, ..s.item.clone() }).collect::<Vec<_>>())
        });
        for (s, r) in stored.into_iter().zip(read) {
            match r {
                Ok(items) => items.into_iter().for_each(|i| self.push(i, s.shell.clone())),
                Err(why) => self.skipped.push((s.item.name, why.into())),
            }
        }
    }
}

#[pymethods]
impl StepWriter {
    #[new]
    fn new(scale: f64) -> Self {
        StepWriter { scale, items: Vec::new(), shells: Vec::new(), shell_at: Default::default(), stored: Vec::new(), waiting: 0, skipped: Vec::new() }
    }

    /// A surface (with its trim loops, none: whole) or a curve.
    #[pyo3(signature = (name, layer, colour, node, hidden, surface=None, loops=None, curve=None, body=None))]
    #[allow(clippy::too_many_arguments)]
    fn add(&mut self, name: String, layer: i64, colour: i64, node: usize, hidden: bool, surface: Option<SurfT>, loops: Option<Loops>, curve: Option<CurveT>, body: Option<String>) -> PyResult<()> {
        use surfcore::step_write::{Item, Shape};
        self.read(); // (the objects' order)
        let scale = self.scale;
        let scaled = |pts: &mut [Vec3]| pts.iter_mut().for_each(|p| *p = *p * scale);
        let (shape, shell) = match (surface, curve) {
            (Some(s), _) => {
                let mut surface = to_surface(s)?;
                scaled(&mut surface.points);
                (Shape::Face { surface, loops: loops.unwrap_or_default() }, body)
            }
            (None, Some(c)) => {
                let mut c = to_curve(c)?;
                scaled(&mut c.points);
                (Shape::Curve(c), None)
            }
            _ => return Err(PyValueError::new_err("neither a surface nor a curve")),
        };
        self.push(Item { name, shape, layer: usize::try_from(layer).ok(), colour: usize::try_from(colour).ok(), node, hidden }, shell);
        Ok(())
    }

    /// A surface as the add-on stores it: the surface's and the trim's JSON texts, its control points as doubles.
    #[pyo3(signature = (name, layer, colour, node, hidden, surface, points, trim=None, shell=None))]
    #[allow(clippy::too_many_arguments)]
    fn add_stored(&mut self, py: Python<'_>, name: String, layer: i64, colour: i64, node: usize, hidden: bool, surface: String, points: &[u8], trim: Option<String>, shell: Option<String>) {
        let x: Vec<f64> = points.chunks_exact(8).map(|b| f64::from_ne_bytes([b[0], b[1], b[2], b[3], b[4], b[5], b[6], b[7]]) * self.scale).collect();
        let points = x.chunks_exact(3).map(|p| Vec3::new(p[0], p[1], p[2])).collect();
        self.waiting += surface.len() + trim.as_ref().map_or(0, |t| t.len());
        // (the shape is filled in when the texts are read)
        let shape = surfcore::step_write::Shape::Point(Vec3::ZERO);
        let item = surfcore::step_write::Item { name, shape, layer: usize::try_from(layer).ok(), colour: usize::try_from(colour).ok(), node, hidden };
        self.stored.push(Stored { surface, points, trim, item, shell });
        if self.waiting > 64 << 20 {
            py.detach(|| self.read());
        }
    }

    /// Write what was added; the writer is empty then. groups = [(name, index of the group around it or -1)], the first one the
    /// file's root. Faces of one shell become one body, with the edges shared that lie within `shell_tol` mm of each other
    /// (shells off: every face by itself). Returns (faces, curves, shells, closed ones, edges, edges as polylines, [(name, why
    /// it is left out)]).
    #[pyo3(signature = (path, groups, layers, colours, ap214=false, system="", time="", shells=true, shell_tol=0.1))]
    #[allow(clippy::too_many_arguments, clippy::type_complexity)]
    fn write(&mut self, py: Python<'_>, path: &str, groups: Vec<(String, i64)>, layers: Vec<String>, colours: Vec<([f64; 3], String)>, ap214: bool, system: &str, time: &str,
             shells: bool, shell_tol: f64) -> PyResult<(usize, usize, usize, usize, usize, usize, Vec<(String, String)>)> {
        use surfcore::step_write as st;
        let work = || -> std::io::Result<_> {
            self.read();
            let mut doc = st::Document {
                name: std::path::Path::new(path).file_name().map_or(String::new(), |n| n.to_string_lossy().into_owned()),
                system: system.into(), time: time.into(), schema: if ap214 { st::Schema::Ap214 } else { st::Schema::Ap242 },
                nodes: groups.into_iter().map(|(n, p)| (n, usize::try_from(p).ok())).collect(), layers, colours,
                items: std::mem::take(&mut self.items), shells: Vec::new(),
            };
            let members = std::mem::take(&mut self.shells);
            self.shell_at.clear();
            if shells {
                doc.shells = st::Shell::join_all(&members, &doc.items, shell_tol);
            }
            let closed = doc.shells.iter().filter(|s| s.closed).count();
            let mut out = std::io::BufWriter::with_capacity(1 << 20, std::fs::File::create(path)?);
            let r = st::write_step(&doc, &mut out)?;
            std::io::Write::flush(&mut out)?;
            let mut left = std::mem::take(&mut self.skipped);
            left.extend(r.skipped.iter().map(|(i, why)| (doc.items[*i].name.clone(), why.clone())));
            Ok((r.faces, r.curves, r.shells, closed, r.edges, r.polylines, left))
        };
        Ok(py.detach(|| std::panic::catch_unwind(std::panic::AssertUnwindSafe(work))).map_err(|_| PyValueError::new_err("the STEP writer failed internally"))??)
    }
}

type ShellUse = (bool, usize, bool, Vec<(f64, f64)>);

/// The shared edges of a shell (surfcore::shell_topology, the same as the add-on's breptopo.build): (vertices, edges (points, from,
/// to), per face (flip, loops of (is a vertex, number, forward, (u, v))) or None, closed, number of free edges). tight: build_tight.
#[pyfunction]
#[pyo3(signature = (faces, tol, tight=false))]
#[allow(clippy::type_complexity)]
fn shell_topology(py: Python<'_>, faces: Vec<(SurfT, Vec<Vec<(f64, f64)>>)>, tol: f64, tight: bool) -> PyResult<(Vec<P3>, Vec<(Vec<P3>, usize, usize)>, Vec<Option<(bool, Vec<Vec<ShellUse>>)>>, bool, usize)> {
    let faces = faces.into_iter().map(|(s, l)| Ok((to_surface(s)?, l))).collect::<PyResult<Vec<_>>>()?;
    let t = py.detach(|| {
        let parts: Vec<_> = faces.iter().map(|(s, l)| (s, l.clone())).collect();
        if tight { surfcore::shell_topology::build_tight(&parts, tol).0 } else { surfcore::shell_topology::build(&parts, tol) }
    });
    let pts = |p: &[Vec3]| p.iter().map(|q| q.to_array()).collect::<Vec<P3>>();
    Ok((pts(&t.vertices), t.edges.iter().map(|e| (pts(&e.0), e.1, e.2)).collect(),
        t.faces.into_iter().map(|f| f.map(|f| (f.flip, f.loops.into_iter().map(|l| l.into_iter().map(|u| (u.vertex, u.index, u.forward, u.uv)).collect()).collect()))).collect(),
        t.closed, t.free))
}

/// Points and unit normals of a surface at the given (u, v).
#[pyfunction]
fn surface_eval(surface: SurfT, uvs: Vec<(f64, f64)>) -> PyResult<(Vec<P3>, Vec<P3>)> {
    let s = to_surface(surface)?;
    let mut pts = Vec::with_capacity(uvs.len());
    let mut nrm = Vec::with_capacity(uvs.len());
    for (u, v) in uvs {
        let (p, n) = s.point_normal(u, v);
        pts.push(p.to_array());
        nrm.push(n.to_array());
    }
    Ok((pts, nrm))
}

/// The display's scale in u and v for trim_mesh_prepare / trim_mesh_finish: 1, or less in a direction in which the surface is
/// straight and the display needs no points of its own (a plane, the rulings of a cylinder).
#[pyfunction]
fn display_scale(surface: SurfT) -> PyResult<(f64, f64)> {
    let (u, v) = surfcore::trimmesh::straightness(&to_surface(surface)?);
    let c = |straight: bool| if straight { surfcore::trimmesh::STRAIGHT } else { 1.0 };
    Ok((c(u), c(v)))
}

/// The steps for trim_mesh_prepare / trim_mesh_finish of a trimmed face: more than `steps` where it is a small part of a
/// large curved surface.
#[pyfunction]
fn face_steps(surface: SurfT, domain: (f64, f64, f64, f64), loops: Vec<Vec<[f64; 2]>>, steps: usize, scale: (f64, f64)) -> PyResult<usize> {
    let loops: Vec<Vec<(f64, f64)>> = loops.into_iter().map(|l| l.into_iter().map(|p| (p[0], p[1])).collect()).collect();
    Ok(surfcore::trimmesh::face_steps(&to_surface(surface)?, domain, &loops, steps.max(1), scale))
}

/// Trimmed display, first half: the points and edges for Blender's constrained triangulation (the trim loops in
/// 0..1, thinned and densified, and the inner lattice points inside them). `domain` = (u0, u1, v0, v1); the loop
/// points may be tuples or lists.
#[pyfunction]
#[pyo3(signature = (domain, loops, steps, scale=(1.0, 1.0)))]
#[allow(clippy::type_complexity)]
fn trim_mesh_prepare(
    domain: (f64, f64, f64, f64),
    loops: Vec<Vec<[f64; 2]>>,
    steps: usize,
    scale: (f64, f64),
) -> (Vec<(f64, f64)>, Vec<(usize, usize)>) {
    let loops: Vec<Vec<(f64, f64)>> = loops.into_iter().map(|l| l.into_iter().map(|p| (p[0], p[1])).collect()).collect();
    surfcore::trimmesh::prepare(domain, &loops, steps.max(1), scale)
}

/// The bytes of a slice of plain numbers (for numpy.frombuffer on the Python side: no list of Python floats).
fn raw_bytes<'py, T: Copy>(py: Python<'py>, v: &[T]) -> Bound<'py, pyo3::types::PyBytes> {
    // SAFETY: T is f64 or u32 here (no padding, any bit pattern valid); the byte view lives only for the copy
    let b = unsafe { std::slice::from_raw_parts(v.as_ptr() as *const u8, std::mem::size_of_val(v)) };
    pyo3::types::PyBytes::new(py, b)
}

/// The displays of many trimmed faces at once, on all cores (an import): faces = [(surface, loops, steps)]; for each the buffers of
/// trim_mesh_finish and the scale (display_scale) it was made with, or None for a face to be made with Blender's
/// triangulation (its loops cross).
#[pyfunction]
#[allow(clippy::type_complexity)]
fn trim_displays<'py>(
    py: Python<'py>,
    faces: Vec<(SurfT, Vec<Vec<[f64; 2]>>, usize)>,
) -> PyResult<Vec<Option<(Bound<'py, PyBytes>, Bound<'py, PyBytes>, Bound<'py, PyBytes>, Bound<'py, PyBytes>, (f64, f64))>>> {
    let mut v = Vec::with_capacity(faces.len());
    for (s, l, steps) in faces {
        v.push((to_surface(s)?, l.into_iter().map(|l| l.into_iter().map(|p| (p[0], p[1])).collect()).collect(), steps));
    }
    let out = py.detach(|| surfcore::trimmesh::displays(&v));
    Ok(out.into_iter().map(|d| d.map(|d| {
        let p: Vec<P3> = d.points.iter().map(|p| p.to_array()).collect();
        let n: Vec<P3> = d.normals.iter().map(|p| p.to_array()).collect();
        let t: Vec<[u32; 3]> = d.tris.iter().map(|t| t.map(|i| i as u32)).collect();
        let uv: Vec<[f64; 2]> = d.uvs.iter().map(|q| [q.0, q.1]).collect();
        (raw_bytes(py, &p), raw_bytes(py, &n), raw_bytes(py, &t), raw_bytes(py, &uv), d.scale)
    })).collect())
}

/// Trimmed display, second half: from Blender's triangulation output (`vco` its points, `orig` the input points
/// each came from, `faces`) the mesh inside the trim on the surface, as raw little-endian buffers:
/// (points f64 xyz, unit normals f64 xyz, triangles u32 abc, uvs f64). A point that came from an input point
/// takes its exact coordinates (the triangulation's are float32). The triangulation's lists are read item by
/// item here: a conversion to nested Vecs took longer than the rest.
#[pyfunction]
#[pyo3(signature = (surface, domain, loops, steps, verts2d, vco, orig, faces, scale=(1.0, 1.0)))]
#[allow(clippy::too_many_arguments, clippy::type_complexity)]
fn trim_mesh_finish<'py>(
    py: Python<'py>,
    surface: SurfT,
    domain: (f64, f64, f64, f64),
    loops: Vec<Vec<[f64; 2]>>,
    steps: usize,
    verts2d: Vec<(f64, f64)>,
    vco: Bound<'py, PyAny>,
    orig: Bound<'py, PyAny>,
    faces: Bound<'py, PyAny>,
    scale: (f64, f64),
) -> PyResult<(Bound<'py, pyo3::types::PyBytes>, Bound<'py, pyo3::types::PyBytes>, Bound<'py, pyo3::types::PyBytes>, Bound<'py, pyo3::types::PyBytes>)> {
    let s = to_surface(surface)?;
    let loops: Vec<Vec<(f64, f64)>> = loops.into_iter().map(|l| l.into_iter().map(|p| (p[0], p[1])).collect()).collect();
    let n = vco.len()?;
    let no = orig.len()?;
    let mut v = Vec::with_capacity(n);
    for i in 0..n {
        let from = if i < no {
            let o = orig.get_item(i)?;
            if o.len()? > 0 { Some(o.get_item(0)?.extract::<usize>()?) } else { None }
        } else {
            None
        };
        v.push(match from {
            Some(k) if k < verts2d.len() => verts2d[k],
            _ => {
                let q = vco.get_item(i)?;
                (q.get_item(0)?.extract::<f64>()?, q.get_item(1)?.extract::<f64>()?)
            }
        });
    }
    let nf = faces.len()?;
    let mut tris: Vec<[usize; 3]> = Vec::with_capacity(nf);
    for i in 0..nf {
        let f = faces.get_item(i)?;
        if f.len()? == 3 {
            tris.push([f.get_item(0)?.extract()?, f.get_item(1)?.extract()?, f.get_item(2)?.extract()?]);
        }
    }
    let (pts, nrm, t, uvs) = surfcore::trimmesh::finish(&s, domain, &loops, steps.max(1), scale, &v, &tris);
    let pf: Vec<f64> = pts.iter().flat_map(|p| p.to_array()).collect();
    let nf: Vec<f64> = nrm.iter().flat_map(|p| p.to_array()).collect();
    let tf: Vec<u32> = t.iter().flat_map(|t| [t[0] as u32, t[1] as u32, t[2] as u32]).collect();
    let uf: Vec<f64> = uvs.iter().flat_map(|q| [q.0, q.1]).collect();
    Ok((raw_bytes(py, &pf), raw_bytes(py, &nf), raw_bytes(py, &tf), raw_bytes(py, &uf)))
}

/// The trim loops as the JSON the add-on stores (`{"loops": [[[u, v], ...], ...]}`), written here: Python's json
/// took seconds on an import. Every number in the shortest form that reads back exactly; a value that is not
/// finite is written as Python's json writes it (NaN, Infinity).
#[pyfunction]
fn loops_json(loops: Vec<Vec<[f64; 2]>>) -> String {
    use std::fmt::Write;
    let num = |out: &mut String, x: f64| {
        if x.is_finite() {
            let _ = write!(out, "{x:?}");
        } else {
            out.push_str(if x.is_nan() { "NaN" } else if x > 0.0 { "Infinity" } else { "-Infinity" });
        }
    };
    let mut out = String::with_capacity(16 + 40 * loops.iter().map(|l| l.len()).sum::<usize>());
    out.push_str("{\"loops\": [");
    for (i, lp) in loops.iter().enumerate() {
        out.push_str(if i > 0 { ", [" } else { "[" });
        for (j, p) in lp.iter().enumerate() {
            out.push_str(if j > 0 { ", [" } else { "[" });
            num(&mut out, p[0]);
            out.push_str(", ");
            num(&mut out, p[1]);
            out.push(']');
        }
        out.push(']');
    }
    out.push_str("]}");
    out
}

/// Partial derivatives of a surface at (u, v): result[i][j] = d^(i+j) S / du^i dv^j for i + j <= order.
#[pyfunction]
fn surface_derivs(surface: SurfT, u: f64, v: f64, order: usize) -> PyResult<Vec<Vec<P3>>> {
    let s = to_surface(surface)?;
    let d = s.derivatives(u, v, order.min(4));
    Ok(d.iter().map(|row| row.iter().map(|p| p.to_array()).collect()).collect())
}

/// The point and the first derivatives (along u, along v) at many (u, v) (float64 x 2 bytes): float64 x 9 bytes each, surface_derivs' numbers.
#[pyfunction]
fn surface_frames_each<'py>(py: Python<'py>, surface: SurfT, uv: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
    if uv.len() % 16 != 0 {
        return Err(PyValueError::new_err("uv: two f64 each"));
    }
    let s = to_surface(surface)?;
    let f = |c: &[u8]| f64::from_le_bytes(c.try_into().unwrap());
    let out: Vec<[P3; 3]> = uv
        .chunks_exact(16)
        .map(|c| {
            let d = s.derivatives(f(&c[..8]), f(&c[8..]), 1);
            [d[0][0].to_array(), d[1][0].to_array(), d[0][1].to_array()]
        })
        .collect();
    Ok(raw_bytes(py, &out))
}

/// Faces that share an edge: list of (a, b, max_gap, max_normal_angle_deg, shared_length).
/// `faces`: (surface, trim loops); `search`: largest gap looked at.
#[pyfunction]
fn face_contacts(faces: Vec<(SurfT, Loops)>, search: f64) -> PyResult<Vec<(usize, usize, f64, f64, f64)>> {
    let surfs: Vec<(NurbsSurface, Loops)> = faces.into_iter().map(|(s, l)| Ok((to_surface(s)?, l))).collect::<PyResult<_>>()?;
    let fb: Vec<surfcore::adjacency::FaceBoundary> =
        surfs.iter().map(|(s, l)| surfcore::adjacency::FaceBoundary { surface: s, loops: l }).collect();
    Ok(surfcore::adjacency::face_contacts(&fb, search)
        .into_iter()
        .map(|c| (c.a, c.b, c.max_gap, c.max_angle_deg, c.shared_length))
        .collect())
}

type MeshBytes<'py> = (Bound<'py, PyBytes>, Bound<'py, PyBytes>, [f64; 12]);
type MeshData = Vec<(Vec<[f64; 3]>, Vec<[u32; 3]>)>;

/// Faces' triangles in mm: (points as float32 x 3, triangles as uint32 x 3, the 12 numbers of object -> mm row by row).
fn meshes_in_mm(raw: &[(&[u8], &[u8], [f64; 12])]) -> Option<MeshData> {
    let four = |b: &[u8], k: usize| -> [u8; 4] { b[k..k + 4].try_into().unwrap() };
    let data = surfcore::par::map(raw, 16, |(p, t, m)| {
        let ps: Vec<[f64; 3]> = p.chunks_exact(12).map(|b| {
            let v: [f64; 3] = std::array::from_fn(|k| f32::from_le_bytes(four(b, 4 * k)) as f64);
            std::array::from_fn(|r| m[4 * r] * v[0] + m[4 * r + 1] * v[1] + m[4 * r + 2] * v[2] + m[4 * r + 3])
        }).collect();
        let ts: Vec<[u32; 3]> = t.chunks_exact(12).map(|b| std::array::from_fn(|k| u32::from_le_bytes(four(b, 4 * k)))).collect();
        (ps, ts)
    });
    let bad = data.iter().any(|(p, t)| t.iter().flatten().any(|&i| i as usize >= p.len()) || p.iter().flatten().any(|x| !x.is_finite()));
    (!bad).then_some(data)
}

/// Pick B-Side: which faces have a common edge [(a, b, length, share where more faces meet)] and per face (length of its border, length without a neighbour), in mm.
/// faces: see meshes_in_mm; gap: the largest gap between neighbours.
#[pyfunction]
#[allow(clippy::type_complexity)]
fn part_neighbours(py: Python<'_>, faces: Vec<MeshBytes<'_>>, gap: f64) -> PyResult<(Vec<(usize, usize, f64, f64)>, Vec<(f64, f64)>)> {
    let raw: Vec<(&[u8], &[u8], [f64; 12])> = faces.iter().map(|(p, t, m)| (p.as_bytes(), t.as_bytes(), *m)).collect();
    py.detach(|| meshes_in_mm(&raw).map(|d| surfcore::wallside::neighbours(&d, gap)))
        .ok_or_else(|| PyValueError::new_err("part_neighbours: arrays do not fit together"))
}

/// Pick B-Side: the walls of a part (surfcore::wallside). gap, thickness (0: found) in mm; start: the face clicked;
/// ends: also where the material ends. Returns (areas, end shares, wall shares,
/// area vectors, contacts (a, b, length, end share), opposite (a, b, area, thickness), usual thickness, limit, (thinnest, thickest)).
#[pyfunction]
#[allow(clippy::type_complexity)]
fn part_walls(py: Python<'_>, faces: Vec<MeshBytes<'_>>, gap: f64, thickness: f64, start: usize, ends: bool)
    -> PyResult<(Vec<f64>, Vec<f64>, Vec<f64>, Vec<P3>, Vec<(usize, usize, f64, f64)>, Vec<(usize, usize, f64, f64)>, f64, f64, (f64, f64))> {
    let raw: Vec<(&[u8], &[u8], [f64; 12])> = faces.iter().map(|(p, t, m)| (p.as_bytes(), t.as_bytes(), *m)).collect();
    let w = py.detach(|| meshes_in_mm(&raw).map(|d| surfcore::wallside::walls(&d, gap, thickness, start, ends)))
        .ok_or_else(|| PyValueError::new_err("part_walls: arrays do not fit together"))?;
    Ok((w.area, w.end, w.wall, w.vector, w.contacts.into_iter().map(|c| (c.a, c.b, c.length, c.end)).collect(), w.opposite, w.thickness, w.limit, w.range))
}

/// Extrude a curve along a vector.
#[pyfunction]
fn surface_extrude(curve: CurveT, vector: P3) -> PyResult<SurfT> {
    Ok(from_surface(&surfcore::surfaces::extrude(&to_curve(curve)?, Vec3::from_array(vector)).map_err(err)?))
}

/// Revolve a curve about an axis (Alias defaults: 360 degrees, degree 5, 1 span).
#[pyfunction]
#[pyo3(signature = (curve, origin, axis, sweep=360.0, degree=5, spans=1))]
fn surface_revolve(curve: CurveT, origin: P3, axis: P3, sweep: f64, degree: usize, spans: usize) -> PyResult<SurfT> {
    let s = surfcore::surfaces::revolve(&to_curve(curve)?, Vec3::from_array(origin), Vec3::from_array(axis), sweep, degree, spans)
        .map_err(err)?;
    Ok(from_surface(&s))
}

/// Skin through curves in the given order.
#[pyfunction]
fn surface_skin(curves: Vec<CurveT>) -> PyResult<SurfT> {
    let cs: Vec<NurbsCurve> = curves.into_iter().map(to_curve).collect::<PyResult<_>>()?;
    Ok(from_surface(&surfcore::surfaces::skin(&cs).map_err(err)?))
}

/// Square (Coons patch) from four boundary curves: (surface, largest corner gap).
#[pyfunction]
#[pyo3(signature = (curves, min_degree=3))]
fn surface_square(curves: Vec<CurveT>, min_degree: usize) -> PyResult<(SurfT, f64)> {
    let cs: Vec<NurbsCurve> = curves.into_iter().map(to_curve).collect::<PyResult<_>>()?;
    let (s, gap) = surfcore::surfaces::square(&cs, min_degree).map_err(err)?;
    Ok((from_surface(&s), gap))
}


// ---------------------------------------------------------------- edit operations (ops)

fn v3(p: P3) -> Vec3 { Vec3::new(p[0], p[1], p[2]) }
fn a3(v: Vec3) -> P3 { [v.x, v.y, v.z] }
fn pts_in(p: Vec<P3>) -> Vec<Vec3> { p.into_iter().map(v3).collect() }
fn pts_out(p: &[Vec3]) -> Vec<P3> { p.iter().map(|&q| a3(q)).collect() }

/// Least-squares curve (ends kept) through points.
#[pyfunction]
fn curve_fit(points: Vec<P3>, degree: usize, spans: usize) -> PyResult<CurveT> {
    Ok(from_curve(&surfcore::ops::fit_curve(&pts_in(points), degree, spans, None).map_err(err)?))
}
#[pyfunction]
fn curve_rebuild(curve: CurveT, degree: usize, spans: usize) -> PyResult<CurveT> {
    Ok(from_curve(&surfcore::ops::curve_rebuild(&to_curve(curve)?, degree, spans).map_err(err)?))
}
/// Split at a normalized parameter (0..1).
#[pyfunction]
fn curve_split(curve: CurveT, t: f64) -> PyResult<(CurveT, CurveT)> {
    let (a, b) = surfcore::ops::curve_split(&to_curve(curve)?, t).map_err(err)?;
    Ok((from_curve(&a), from_curve(&b)))
}
#[pyfunction]
fn curve_join(a: CurveT, b: CurveT) -> PyResult<(CurveT, f64)> {
    let (c, g) = surfcore::ops::curve_join(&to_curve(a)?, &to_curve(b)?).map_err(err)?;
    Ok((from_curve(&c), g))
}
#[pyfunction]
fn curve_extend(curve: CurveT, at_end: bool, length: f64) -> PyResult<CurveT> {
    Ok(from_curve(&surfcore::ops::curve_extend(&to_curve(curve)?, at_end, length).map_err(err)?))
}
#[pyfunction]
fn curve_offset(curve: CurveT, distance: f64, normal: P3) -> PyResult<CurveT> {
    Ok(from_curve(&surfcore::ops::curve_offset(&to_curve(curve)?, distance, v3(normal)).map_err(err)?))
}
#[pyfunction]
fn planarize(points: Vec<P3>) -> Vec<P3> {
    pts_out(&surfcore::ops::planarize(&pts_in(points)))
}
#[pyfunction]
fn best_plane(points: Vec<P3>) -> (P3, P3) {
    let (c, n) = surfcore::ops::best_plane(&pts_in(points));
    (a3(c), a3(n))
}
#[pyfunction]
fn smooth_points(points: Vec<P3>, factor: f64, iterations: usize) -> Vec<P3> {
    pts_out(&surfcore::ops::smooth_points(&pts_in(points), factor, iterations))
}
#[pyfunction]
#[pyo3(signature = (a, b, radius, normal, circular=false, near=None))]
fn curve_fillet(a: CurveT, b: CurveT, radius: f64, normal: P3, circular: bool, near: Option<(P3, P3)>) -> PyResult<(CurveT, f64, f64)> {
    let near = near.map(|(p, q)| (v3(p), v3(q)));
    let (ca, cb) = (to_curve(a)?, to_curve(b)?);
    let (c, ua, ub) = if circular {
        surfcore::ops::curve_fillet_circular_near(&ca, &cb, radius, v3(normal), near)
    } else {
        surfcore::ops::curve_fillet_near(&ca, &cb, radius, v3(normal), near)
    }
    .map_err(err)?;
    Ok((from_curve(&c), ua, ub))
}
#[pyfunction]
fn surface_split(surface: SurfT, direction: &str, t: f64) -> PyResult<(SurfT, SurfT)> {
    let (a, b) = surfcore::ops::surface_split(&to_surface(surface)?, direction.eq_ignore_ascii_case("u"), t).map_err(err)?;
    Ok((from_surface(&a), from_surface(&b)))
}
#[pyfunction]
fn surface_join(a: SurfT, b: SurfT) -> PyResult<(SurfT, f64)> {
    let (s, g) = surfcore::ops::surface_join(&to_surface(a)?, &to_surface(b)?).map_err(err)?;
    Ok((from_surface(&s), g))
}
/// Extend a surface across an edge ("U0" ...). `roll`: for something that rolls on past the edge (the inputs of the fillet tools, taken in the order
/// U0, U1, V0, V1), see `surfcore::ops::surface_carry_on`; the same as without it but beside a side (nearly) closed to a point.
#[pyfunction]
#[pyo3(signature = (surface, edge, length, roll = false))]
fn surface_extend(surface: SurfT, edge: &str, length: f64, roll: bool) -> PyResult<SurfT> {
    let s = to_surface(surface)?;
    let extend = if roll { surfcore::ops::surface_carry_on } else { surfcore::ops::surface_extend };
    Ok(from_surface(&extend(&s, edge, length).map_err(err)?))
}
#[pyfunction]
fn surface_offset(surface: SurfT, distance: f64) -> PyResult<SurfT> {
    Ok(from_surface(&surfcore::ops::surface_offset(&to_surface(surface)?, distance).map_err(err)?))
}
#[pyfunction]
fn surface_rebuild(surface: SurfT, du: usize, dv: usize, su: usize, sv: usize) -> PyResult<SurfT> {
    Ok(from_surface(&surfcore::ops::surface_rebuild(&to_surface(surface)?, du, dv, su, sv).map_err(err)?))
}
#[pyfunction]
fn surface_to_bezier(surface: SurfT) -> PyResult<Vec<SurfT>> {
    Ok(surfcore::ops::surface_to_bezier(&to_surface(surface)?).map_err(err)?.iter().map(from_surface).collect())
}
/// Points projected onto a surface along a direction (both ways): (u, v, distance along the line) or None where the
/// line misses the surface. `guesses`: start parameters (e.g. the closest points), one per point.
#[pyfunction]
#[pyo3(signature = (surface, points, direction, guesses=None))]
fn surface_ray_many(surface: SurfT, points: Vec<P3>, direction: P3, guesses: Option<Vec<(f64, f64)>>) -> PyResult<Vec<Option<(f64, f64, f64)>>> {
    let s = to_surface(surface)?;
    let pts: Vec<Vec3> = points.iter().map(|p| v3(*p)).collect();
    let hits = surfcore::ops::ray_surface_many(&s, &pts, v3(direction), guesses.as_deref());
    Ok(hits.into_iter().zip(&pts).map(|(h, p)| h.map(|(u, v, q)| (u, v, q.distance(*p)))).collect())
}
/// surface_ray_many with a direction for each point (rays of many stitches at once: Stitch And Seam).
#[pyfunction]
#[pyo3(signature = (surface, points, directions, guesses=None))]
fn surface_ray_each(surface: SurfT, points: Vec<P3>, directions: Vec<P3>, guesses: Option<Vec<(f64, f64)>>) -> PyResult<Vec<Option<(f64, f64, f64)>>> {
    let s = to_surface(surface)?;
    let pts: Vec<Vec3> = points.iter().map(|p| v3(*p)).collect();
    let dirs: Vec<Vec3> = directions.iter().map(|d| v3(*d)).collect();
    if dirs.is_empty() {
        return Ok(vec![None; pts.len()]);
    }
    let hits = surfcore::ops::ray_surface_each(&s, &pts, &dirs, guesses.as_deref());
    Ok(hits.into_iter().zip(&pts).map(|(h, p)| h.map(|(u, v, q)| (u, v, q.distance(*p)))).collect())
}
#[pyfunction]
fn surface_closest(surface: SurfT, point: P3) -> PyResult<(f64, f64, f64)> {
    Ok(surfcore::ops::surface_closest(&to_surface(surface)?, v3(point)))
}
/// surface_closest of many points (float64 x 3 bytes), each on its own, on all cores: float64 bytes of (u, v, distance).
#[pyfunction]
fn surface_closest_each<'py>(py: Python<'py>, surface: SurfT, points: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
    if points.len() % 24 != 0 {
        return Err(PyValueError::new_err("points: three f64 each"));
    }
    let s = to_surface(surface)?;
    let p: Vec<Vec3> =
        points.chunks_exact(24).map(|c| Vec3::from_array(std::array::from_fn(|k| f64::from_le_bytes(c[8 * k..8 * k + 8].try_into().unwrap())))).collect();
    let out: Vec<[f64; 3]> = py.detach(|| surfcore::ops::surface_closest_each(&s, &p)).into_iter().map(|(u, v, d)| [u, v, d]).collect();
    Ok(raw_bytes(py, &out))
}
/// Project a curve on a surface along a direction (None = surface normal): (uv, points).
#[pyfunction]
#[pyo3(signature = (curve, surface, direction, samples))]
fn project_curve(curve: CurveT, surface: SurfT, direction: Option<P3>, samples: usize) -> PyResult<(Vec<(f64, f64)>, Vec<P3>)> {
    let (uv, p) = surfcore::ops::project_curve(&to_curve(curve)?, &to_surface(surface)?, direction.map(v3), samples.max(2));
    Ok((uv, pts_out(&p)))
}
/// project_curve as connected pieces [(uv, points)] that end exactly where the curve leaves the surface.
#[pyfunction]
#[allow(clippy::type_complexity)]
fn project_curve_pieces(curve: CurveT, surface: SurfT, direction: Option<P3>, samples: usize) -> PyResult<Vec<(Vec<(f64, f64)>, Vec<P3>)>> {
    let r = surfcore::ops::project_curve_pieces(&to_curve(curve)?, &to_surface(surface)?, direction.map(v3), samples.max(2));
    Ok(r.into_iter().map(|(uv, p)| (uv, pts_out(&p))).collect())
}
/// Intersection chains: lists of (point, (u, v) on a, (u, v) on b).
#[pyfunction]
#[allow(clippy::type_complexity)]
fn intersect_surfaces(a: SurfT, b: SurfT, steps: usize) -> PyResult<Vec<Vec<(P3, (f64, f64), (f64, f64))>>> {
    let r = surfcore::ops::intersect_surfaces(&to_surface(a)?, &to_surface(b)?, steps.max(4));
    Ok(r.into_iter().map(|c| c.into_iter().map(|(p, x, y)| (a3(p), x, y)).collect()).collect())
}
/// Read a STEP file: same result shape as read_iges.
#[pyfunction]
#[allow(clippy::type_complexity)]
fn read_step(path: &str) -> PyResult<(Vec<(String, SurfT, Loops, bool, Option<[f64; 3]>)>, Vec<(String, CurveT)>, f64, Vec<String>)> {
    let bytes = std::fs::read(path).map_err(|e| PyValueError::new_err(e.to_string()))?;
    let text = String::from_utf8_lossy(&bytes);
    let m = std::panic::catch_unwind(|| surfcore::step_read::read_step(&text))
        .map_err(|_| PyValueError::new_err("the file is malformed (reader failed internally)"))?
        .map_err(err)?;
    let faces = m.faces.iter().map(|f| (f.label.clone(), from_surface(&f.surface), f.loops.clone(), f.natural, f.color)).collect();
    let curves = m.curves.iter().map(|c| (c.label.clone(), from_curve(&c.curve))).collect();
    Ok((faces, curves, m.unit_mm, m.warnings))
}

#[pyfunction]
fn surface_insert_knot(surface: SurfT, direction: &str, t: f64) -> PyResult<SurfT> {
    Ok(from_surface(&surfcore::ops::surface_insert_knot(&to_surface(surface)?, direction.eq_ignore_ascii_case("u"), t).map_err(err)?))
}
#[pyfunction]
fn curve_insert_knot(curve: CurveT, t: f64) -> PyResult<CurveT> {
    let c = surfcore::surfaces::normalized(&to_curve(curve)?);
    Ok(from_curve(&c.insert_knot(t, 1).map_err(err)?))
}

/// Least-squares surface through a grid of points (rows along u), evenly spaced parameters.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
fn surface_fit_grid(points: Vec<P3>, rows: usize, cols: usize, du: usize, dv: usize, su: usize, sv: usize) -> PyResult<SurfT> {
    if points.len() != rows * cols || rows < du + su || cols < dv + sv {
        return Err(PyValueError::new_err("grid size does not match rows x cols, or too few points for the spans"));
    }
    Ok(from_surface(&surfcore::ops::fit_surface_params(&pts_in(points), rows, cols, du, dv, su, sv).map_err(err)?))
}

// ---------------------------------------------------------------- construction (build)

#[pyfunction]
fn surface_rail1(profile: CurveT, rail: CurveT, end_scale: f64) -> PyResult<SurfT> {
    Ok(from_surface(&surfcore::build::rail1_alias(&to_curve(profile)?, &to_curve(rail)?, end_scale).map_err(err)?))
}
#[pyfunction]
fn surface_rail2(profiles: Vec<CurveT>, rail_a: CurveT, rail_b: CurveT) -> PyResult<SurfT> {
    let p: Vec<NurbsCurve> = profiles.into_iter().map(to_curve).collect::<PyResult<_>>()?;
    Ok(from_surface(&surfcore::build::rail2_alias(&p, &to_curve(rail_a)?, &to_curve(rail_b)?).map_err(err)?))
}
#[pyfunction]
fn surface_rail2_opts(profiles: Vec<CurveT>, rail_a: CurveT, rail_b: CurveT, blend: f64, nonprop: bool) -> PyResult<SurfT> {
    let p: Vec<NurbsCurve> = profiles.into_iter().map(to_curve).collect::<PyResult<_>>()?;
    Ok(from_surface(&surfcore::build::rail2_alias_opts(&p, &to_curve(rail_a)?, &to_curve(rail_b)?, blend, nonprop).map_err(err)?))
}
#[pyfunction]
fn surface_tube(path: CurveT, radius: f64) -> PyResult<SurfT> {
    Ok(from_surface(&surfcore::build::tube(&to_curve(path)?, radius).map_err(err)?))
}
#[pyfunction]
fn surface_draft(curve: CurveT, pull: P3, angle: f64, length: f64, side: f64) -> PyResult<SurfT> {
    Ok(from_surface(&surfcore::build::draft(&to_curve(curve)?, v3(pull), angle, length, side).map_err(err)?))
}
#[pyfunction]
fn surface_flange(curve: CurveT, surface: SurfT, angle: f64, length: f64, side: f64) -> PyResult<SurfT> {
    Ok(from_surface(&surfcore::build::flange(&to_curve(curve)?, &to_surface(surface)?, angle, length, side).map_err(err)?))
}
/// Alias' Flow Control from Python: (start, interior, end, range start, range end, the start is where the surface begins). "_HELD" behind an end's
/// name: an end line the fillet cannot follow is laid square (`fillet_flow_note`); "_STEEP" behind that: edges nearly along the fillet as Alias.
type FlowT = (String, String, String, f64, f64, bool);
type LoopsT = Vec<Vec<(f64, f64)>>;

fn to_flows(f: &FlowT) -> surfcore::fillet_flow::Flows {
    use surfcore::fillet_flow::{Flow, Flows};
    let steep = f.0.ends_with("_STEEP") || f.2.ends_with("_STEEP");
    let (start, end) = (f.0.trim_end_matches("_STEEP"), f.2.trim_end_matches("_STEEP"));
    let of = |n: &str| match n.trim_end_matches("_HELD") {
        "DEFAULT" => Flow::Default,
        "EXTEND" | "FREE" | "IGNORE" => Flow::Extend,
        "CONNECT" => Flow::Connect,
        "EDGE_ALIGN" => Flow::EdgeAlign,
        "AUTO_NEAR" => Flow::AutoNear,
        _ => Flow::Auto,
    };
    Flows { start: of(start), interior: of(&f.1), end: of(end), range: (f.3, f.4), own_start: f.5, held: start.ends_with("_HELD") || end.ends_with("_HELD"), steep }
}

/// What the fillets since the last call did with Flow Control's Edge Align and Connect Ends: (the start was laid square, the end was, how far a line
/// kept is off the ball's surface between the contacts).
#[pyfunction]
fn fillet_flow_note() -> (bool, bool, f64) {
    surfcore::fillet_flow::take_note()
}

/// A fillet `f` made elsewhere on inputs made longer (U across, V along), cut as Flow Control asks: (fillet, contacts on a, on b).
/// `closer`: more sections and up to 96 spans, for one that missed its surfaces.
#[pyfunction]
#[pyo3(signature = (f, a, b, flow, trims_a = None, trims_b = None, tol = 0.0, closer = false))]
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
fn surface_fillet_ends(f: SurfT, a: SurfT, b: SurfT, flow: FlowT, trims_a: Option<LoopsT>, trims_b: Option<LoopsT>, tol: f64, closer: bool) -> PyResult<(SurfT, Vec<(f64, f64)>, Vec<(f64, f64)>)> {
    let (f, a, b) = (to_surface(f)?, to_surface(a)?, to_surface(b)?);
    let (la, lb) = (trims_a.unwrap_or_default(), trims_b.unwrap_or_default());
    let cut = || surfcore::fillet_flow::fillet_ends(&f, (&a, &la), (&b, &lb), &to_flows(&flow), tol);
    let (s, ua, ub) = if closer { surfcore::build::built_closer(1.0, cut) } else { cut() }.map_err(err)?;
    Ok((from_surface(&s), ua, ub))
}

/// How far a fillet's long edges (u0 on `a`, u1 on `b`) are from those surfaces: (largest gap, largest angle in degrees between the
/// tangent planes); points beyond the surfaces' borders do not count.
#[pyfunction]
fn surface_fillet_miss(f: SurfT, a: SurfT, b: SurfT) -> PyResult<(f64, f64)> {
    let (f, a, b) = (to_surface(f)?, to_surface(a)?, to_surface(b)?);
    Ok(surfcore::build::contact_miss(&f, &[&a], &[&b], true, 0.0))
}

/// Surface fillet. section "G1_CIRCULAR" (radius = ball radius) or "G1_TANGENT"
/// (radius = Alias' center radius, form = Alias' form factor). `within` (here and below): the position tolerance the
/// result is held to where its own (a thousandth of the radius) is wider.
#[pyfunction]
#[pyo3(signature = (a, b, radius, side_a, side_b, section = "G1_CIRCULAR", form = 0.5, flow = None, trims_a = None, trims_b = None, within = None))]
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
fn surface_fillet(a: SurfT, b: SurfT, radius: f64, side_a: f64, side_b: f64, section: &str, form: f64, flow: Option<FlowT>, trims_a: Option<LoopsT>, trims_b: Option<LoopsT>, within: Option<f64>) -> PyResult<(SurfT, Vec<(f64, f64)>, Vec<(f64, f64)>)> {
    let (a, b) = (to_surface(a)?, to_surface(b)?);
    let (la, lb) = (trims_a.unwrap_or_default(), trims_b.unwrap_or_default());
    let flows = flow.as_ref().map(to_flows);
    let (s, ua, ub) = surfcore::build::within(within, || match (section, &flows) {
        ("G1_TANGENT", _) => surfcore::build::fillet_g1_tangent_flow(&a, &b, radius, form, side_a, side_b, flows.as_ref().map(|f| ([&la, &lb], f))),
        (_, Some(f)) => surfcore::build::fillet_flow(&a, &b, radius, side_a, side_b, [&la, &lb], f),
        _ => surfcore::build::fillet(&a, &b, radius, side_a, side_b),
    })
    .map_err(err)?;
    Ok((from_surface(&s), ua, ub))
}

/// Variable radius fillet, radius r0 at the start edge to r1 at the end; `section` (as [`section_of`], with `form`) drawn between
/// the contacts of the ball of the radius there (default: circular).
#[pyfunction]
#[pyo3(signature = (a, b, r0, r1, side_a, side_b, mids = Vec::new(), flow = None, trims_a = None, trims_b = None, section = "G1_CIRCULAR", form = 0.5, kind = "BALL", explicit = None, within = None))]
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
fn surface_fillet_variable(a: SurfT, b: SurfT, r0: f64, r1: f64, side_a: f64, side_b: f64, mids: Vec<(f64, f64)>, flow: Option<FlowT>, trims_a: Option<LoopsT>, trims_b: Option<LoopsT>, section: &str, form: f64,
                           kind: &str, explicit: Option<(usize, usize, usize, usize)>, within: Option<f64>) -> PyResult<(SurfT, Vec<(f64, f64)>, Vec<(f64, f64)>)> {
    let (a, b) = (to_surface(a)?, to_surface(b)?);
    let mut pts = vec![(0.0, r0)];
    pts.extend(mids);
    pts.push((1.0, r1));
    let (la, lb) = (trims_a.unwrap_or_default(), trims_b.unwrap_or_default());
    let flows = flow.as_ref().map(to_flows);
    let ends = flows.as_ref().map(|f| ([&la, &lb], f));
    let kind = variable_kind(kind);
    let sec = section_of(section, form);
    let (mut s, ua, ub, (rmin, _)) = surfcore::build::within(within, || if section == "G1_CIRCULAR" && kind == surfcore::build::VariableKind::Ball {
        surfcore::build::fillet_variable_flow(&a, &b, &pts, side_a, side_b, ends).map(|(s, ua, ub)| (s, ua, ub, (r0.min(r1), 0.0)))
    } else {
        surfcore::build::fillet_variable_kind(&a, &b, &pts, kind, &sec, side_a, side_b, ends)
    })
    .map_err(err)?;
    // Explicit Control (U degree along, V degree across, spans along, maximum spans): fitted again as the sets' fillet does
    if let Some((du, dv, spans, max_spans)) = explicit {
        let tol = surfcore::build::FILLET_TOL_PER_RADIUS * rmin;
        s = surfcore::fillet_sets::refit_explicit(&s, &sec, du, dv, spans, max_spans, tol).map_err(err)?;
    }
    Ok((from_surface(&s), ua, ub))
}

/// "BALL", "CENTER", "CHORD", "TANGENT", "THEO_CHORD", "THEO_TANGENT" (Build Theoretical): what a variable fillet's radius points are.
fn variable_kind(kind: &str) -> surfcore::build::VariableKind {
    use surfcore::build::VariableKind as K;
    match kind {
        "CENTER" => K::Center,
        "CHORD" => K::Chord,
        "TANGENT" => K::Tangent,
        "THEO_CHORD" => K::TheoChord,
        "THEO_TANGENT" => K::TheoTangent,
        _ => K::Ball,
    }
}

/// The stations of a variable fillet (radius manipulators): list of (s 0..1, centre, contact a, contact b, radius).
#[pyfunction]
#[pyo3(signature = (a, b, r0, r1, side_a, side_b, mids = Vec::new(), kind = "BALL", section = "G1_CIRCULAR", form = 0.5))]
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
fn surface_fillet_variable_stations(a: SurfT, b: SurfT, r0: f64, r1: f64, side_a: f64, side_b: f64, mids: Vec<(f64, f64)>, kind: &str, section: &str, form: f64) -> PyResult<Vec<(f64, P3, P3, P3, f64)>> {
    let (a, b) = (to_surface(a)?, to_surface(b)?);
    let mut pts = vec![(0.0, r0)];
    pts.extend(mids);
    pts.push((1.0, r1));
    let st = surfcore::build::fillet_variable_stations_kind(&a, &b, &pts, variable_kind(kind), &section_of(section, form), side_a, side_b).map_err(err)?;
    Ok(st.into_iter().map(|(s, c, fa, fb, r)| (s, a3(c), a3(fa), a3(fb), r)).collect())
}

/// A fillet section by Alias' Section Type name. Sections with a second value carry it after a colon:
/// "CURVATURE_ARC:range" (form = Form Factor), "BIAS:factor" (form = Knee Ratio); "G1_CIRCULAR:V6", "G1_TANGENT:V3",
/// "G2_CURVATURE_SIDE1:V6": Explicit Control's V Degree as Alias builds it.
fn section_of(name: &str, form: f64) -> surfcore::build::Section {
    use surfcore::build::Section;
    if let Some((base, value)) = name.split_once(':') {
        let sec = section_of(base, form);
        let x = value.parse::<f64>();
        let n = value.strip_prefix('V').and_then(|s| s.parse::<usize>().ok()).unwrap_or(0);
        let (kind, f, match_a, match_b) = match (base, &sec) {
            ("CURVATURE_ARC", _) => return Section::CurvatureArc { form: form.clamp(0.1, 2.0), range: x.unwrap_or(1.0).clamp(0.1, 1.0) },
            ("BIAS", _) => return Section::Bias { bias: x.unwrap_or(0.5).clamp(0.01, 0.99), knee: form.clamp(0.1, 100.0) },
            (_, Section::Circular) => ("CIRCULAR", 1.0, false, false),
            (_, Section::G1Tangent { form }) => ("TANGENT", form.clamp(0.1, 2.0), false, false),
            (_, Section::Curvature { form, m: 2, match_a, match_b }) => ("CURVATURE", *form, *match_a, *match_b),
            _ => return sec,
        };
        return if surfcore::fillet_sections::has_degree(kind, n) { Section::Degree { kind, n, form: f, match_a, match_b } } else { sec };
    }
    match name {
        "G1_TANGENT" => Section::G1Tangent { form },
        // under Construction Type Arc (Chord) / Build Theoretical
        "G1_TANGENT_ARC" => Section::ArcG1 { form },
        "G1_CIRCULAR_ARC" => Section::ArcCircular,
        "G2_CURVATURE" => Section::Curvature { form: form.clamp(0.1, 2.0), m: 2, match_a: true, match_b: true },
        "G3_CURVATURE" => Section::Curvature { form: form.clamp(0.1, 2.0), m: 3, match_a: true, match_b: true },
        // Alias' Curvature Side 1 / Side 2: only the first / second set's curvature
        "G2_CURVATURE_SIDE1" => Section::Curvature { form: form.clamp(0.1, 2.0), m: 2, match_a: true, match_b: false },
        "G2_CURVATURE_SIDE2" => Section::Curvature { form: form.clamp(0.1, 2.0), m: 2, match_a: false, match_b: true },
        "G3_CURVATURE_SIDE1" => Section::Curvature { form: form.clamp(0.1, 2.0), m: 3, match_a: true, match_b: false },
        "G3_CURVATURE_SIDE2" => Section::Curvature { form: form.clamp(0.1, 2.0), m: 3, match_a: false, match_b: true },
        // G0 Chamfer: a straight section between the contacts
        "G0_CHAMFER" => Section::Fixed(vec![(1.0, 0.0), (0.0, 1.0)]),
        // Lead: the caller passes the Knee Ratio in place of the form factor
        "LEAD" => Section::Lead { knee: form.clamp(0.5, 100.0) },
        _ => Section::Circular,
    }
}

/// Fillet with given contact lines (Alias Construction Type Arc (Chord)): kind "CHORD" (the distance
/// between the contact lines) or "TANGENT" (from each contact to the corner of the tangent lines); the
/// radius follows at every station. Returns (fillet, contacts on a, contacts on b, smallest radius, largest).
#[pyfunction]
#[pyo3(signature = (a, b, width, kind, side_a, side_b, section = "G1_CIRCULAR", form = 0.5, tol = 0.0, flow = None, trims_a = None, trims_b = None, within = None))]
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
fn surface_fillet_width(a: SurfT, b: SurfT, width: f64, kind: &str, side_a: f64, side_b: f64, section: &str, form: f64, tol: f64, flow: Option<FlowT>, trims_a: Option<LoopsT>, trims_b: Option<LoopsT>,
                        within: Option<f64>) -> PyResult<(SurfT, Vec<(f64, f64)>, Vec<(f64, f64)>, f64, f64)> {
    use surfcore::build::FilletWidth;
    let (a, b) = (to_surface(a)?, to_surface(b)?);
    let (la, lb) = (trims_a.unwrap_or_default(), trims_b.unwrap_or_default());
    let flows = flow.as_ref().map(to_flows);
    let w = match kind {
        "TANGENT" => FilletWidth::Tangent(width),
        _ => FilletWidth::Chord(width),
    };
    let (s, ua, ub, (r0, r1)) = surfcore::build::within(within, || surfcore::build::fillet_width_flow(&a, &b, w, &section_of(section, form), side_a, side_b, tol, flows.as_ref().map(|f| ([&la, &lb], f)))).map_err(err)?;
    Ok((from_surface(&s), ua, ub, r0, r1))
}

/// Surface Fillet between two sets of surfaces. Returns [(surface, chain, [(on set A, index, uv polyline)])].
/// `radii`: Variable with several surfaces on a side, the radius points [(position 0 .. 1 along the chain, radius)]
/// (`radius` and `center` are then not used); `kind` what they are ("BALL", "CENTER", "CHORD", "TANGENT", as `surface_fillet_variable`).
#[pyfunction]
#[pyo3(signature = (a, b, sides_a, sides_b, section, radius, center = false, form = 0.5, degree_along = 5,
                    degree_across = 0, spans_along = 0, max_spans = 24, tol = 0.0, surface_type = "MULTIPLE",
                    trims_a = None, trims_b = None, flow = None, radii = None, kind = "BALL", within = None))]
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
fn surface_fillet_sets(a: Vec<SurfT>, b: Vec<SurfT>, sides_a: Vec<f64>, sides_b: Vec<f64>, section: &str, radius: f64,
                       center: bool, form: f64, degree_along: usize, degree_across: usize, spans_along: usize,
                       max_spans: usize, tol: f64, surface_type: &str,
                       trims_a: Option<Vec<Vec<Vec<(f64, f64)>>>>, trims_b: Option<Vec<Vec<Vec<(f64, f64)>>>>, flow: Option<FlowT>,
                       radii: Option<Vec<(f64, f64)>>, kind: &str, within: Option<f64>)
                       -> PyResult<Vec<(SurfT, usize, Vec<(bool, usize, Vec<(f64, f64)>)>)>> {
    let (a, b, o) = sets_options(a, b, section, radius, center, form, degree_along, degree_across, spans_along, max_spans, tol, surface_type, trims_a, trims_b, flow)?;
    let res = surfcore::build::within(within, || match radii {
        Some(r) => surfcore::fillet_sets::fillet_sets_variable_kind(&a, &b, &sides_a, &sides_b, &o, &r, variable_kind(kind)).map(|x| x.0),
        None => surfcore::fillet_sets::fillet_sets(&a, &b, &sides_a, &sides_b, &o),
    })
    .map_err(err)?;
    Ok(res.into_iter().map(|p| (from_surface(&p.surface), p.chain, p.contacts)).collect())
}

/// The stations of a variable set fillet (the arguments of `surface_fillet_sets` with `radii`) for its radius manipulators:
/// [(chain, position 0 .. 1 along it, centre, contact a, contact b, radius)].
#[pyfunction]
#[pyo3(signature = (a, b, sides_a, sides_b, section, radii, form = 0.5, degree_along = 5,
                    degree_across = 0, spans_along = 0, max_spans = 24, tol = 0.0, surface_type = "MULTIPLE",
                    trims_a = None, trims_b = None, flow = None, kind = "BALL"))]
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
fn surface_fillet_sets_stations(a: Vec<SurfT>, b: Vec<SurfT>, sides_a: Vec<f64>, sides_b: Vec<f64>, section: &str, radii: Vec<(f64, f64)>,
                                form: f64, degree_along: usize, degree_across: usize, spans_along: usize, max_spans: usize, tol: f64, surface_type: &str,
                                trims_a: Option<Vec<Vec<Vec<(f64, f64)>>>>, trims_b: Option<Vec<Vec<Vec<(f64, f64)>>>>, flow: Option<FlowT>,
                                kind: &str) -> PyResult<Vec<(usize, f64, P3, P3, P3, f64)>> {
    let (a, b, o) = sets_options(a, b, section, 0.0, false, form, degree_along, degree_across, spans_along, max_spans, tol, surface_type, trims_a, trims_b, flow)?;
    let (_, st) = surfcore::fillet_sets::fillet_sets_variable_kind(&a, &b, &sides_a, &sides_b, &o, &radii, variable_kind(kind)).map_err(err)?;
    Ok(st.into_iter().map(|(ci, (s, c, fa, fb, r))| (ci, s, a3(c), a3(fa), a3(fb), r)).collect())
}

#[allow(clippy::type_complexity, clippy::too_many_arguments)]
fn sets_options(a: Vec<SurfT>, b: Vec<SurfT>, section: &str, radius: f64, center: bool, form: f64, degree_along: usize, degree_across: usize, spans_along: usize,
                max_spans: usize, tol: f64, surface_type: &str, trims_a: Option<Vec<Vec<Vec<(f64, f64)>>>>, trims_b: Option<Vec<Vec<Vec<(f64, f64)>>>>, flow: Option<FlowT>)
                -> PyResult<(Vec<surfcore::surface::NurbsSurface>, Vec<surfcore::surface::NurbsSurface>, surfcore::fillet_sets::FilletOptions)> {
    use surfcore::fillet_sets::{FilletOptions, FilletSurfaceType};
    let a: Vec<_> = a.into_iter().map(to_surface).collect::<PyResult<_>>()?;
    let b: Vec<_> = b.into_iter().map(to_surface).collect::<PyResult<_>>()?;
    let section = section_of(section, form);
    let surface_type = match surface_type {
        "SINGLE" => FilletSurfaceType::Single,
        "BEZIER" => FilletSurfaceType::Bezier,
        "STRIPS" => FilletSurfaceType::Strips,
        _ => FilletSurfaceType::Multiple,
    };
    let o = FilletOptions { section, radius, center, degree_along, degree_across, spans_along, max_spans, tol, surface_type,
                            trims_a: trims_a.unwrap_or_default(), trims_b: trims_b.unwrap_or_default(), flows: flow.as_ref().map(to_flows) };
    Ok((a, b, o))
}

/// Bridge fillet: circular, tangent to a, b and c; returns (fillet, contacts on a, contacts on c, r min, r max).
#[pyfunction]
#[allow(clippy::type_complexity)]
#[pyo3(signature = (a, b, c, side_a, side_b, side_c, tol = 0.0, du=5, dv=5, max_spans=24, within=None, extend=None))]
#[allow(clippy::too_many_arguments)]
fn surface_fillet_bridge(a: SurfT, b: SurfT, c: SurfT, side_a: f64, side_b: f64, side_c: f64, tol: f64, du: usize, dv: usize, max_spans: usize,
                         within: Option<f64>, extend: Option<[bool; 2]>) -> PyResult<(SurfT, Vec<(f64, f64)>, Vec<(f64, f64)>, f64, f64)> {
    let (a, b, c) = (to_surface(a)?, to_surface(b)?, to_surface(c)?);
    let (s, ua, uc, r0, r1) = surfcore::build::within(within, || surfcore::build::fillet_bridge_ends(&a, &b, &c, side_a, side_b, side_c, tol, du, dv, max_spans, extend)).map_err(err)?;
    Ok((from_surface(&s), ua, uc, r0, r1))
}

// ------------------------------------------------------------------ diagnostics

/// Closest points on a trimmed face (loops empty: untrimmed) for points in order along a path:
/// list of (u, v, point, distance, unit normal, on_trim).
#[pyfunction]
#[allow(clippy::type_complexity)]
fn face_closest_many(surface: SurfT, loops: Loops, points: Vec<P3>) -> PyResult<Vec<(f64, f64, P3, f64, P3, bool)>> {
    let s = to_surface(surface)?;
    let f = surfcore::diagnose::Face::new(&s, &loops);
    let pts: Vec<Vec3> = points.into_iter().map(v3).collect();
    Ok(surfcore::diagnose::face_closest_many(&f, &pts)
        .into_iter()
        .map(|c| (c.u, c.v, a3(c.point), c.dist, a3(c.normal), c.on_trim))
        .collect())
}
/// face_closest_many of an untrimmed surface for many paths at once, on all cores: points as float64 x 3 bytes, `counts` points per
/// path; float64 bytes of (u, v), the points and the unit normals there (Stitch And Seam: thousands of stitches).
#[pyfunction]
#[allow(clippy::type_complexity)]
fn surface_closest_runs<'py>(
    py: Python<'py>,
    surface: SurfT,
    points: &[u8],
    counts: Vec<usize>,
) -> PyResult<(Bound<'py, PyBytes>, Bound<'py, PyBytes>, Bound<'py, PyBytes>)> {
    let s = to_surface(surface)?;
    let pts: Vec<Vec3> =
        points.chunks_exact(24).map(|c| Vec3::from_array(std::array::from_fn(|k| f64::from_le_bytes(c[8 * k..8 * k + 8].try_into().unwrap())))).collect();
    let mut runs = Vec::with_capacity(counts.len());
    let mut rest = &pts[..];
    for n in counts {
        if n > rest.len() {
            return Err(PyValueError::new_err("surface_closest_runs: arrays do not fit together"));
        }
        let (run, more) = rest.split_at(n);
        runs.push(run);
        rest = more;
    }
    let out: Vec<_> = py.detach(|| surfcore::diagnose::surface_closest_runs(&s, &runs)).into_iter().flatten().collect();
    let uv: Vec<[f64; 2]> = out.iter().map(|c| [c.u, c.v]).collect();
    let p: Vec<P3> = out.iter().map(|c| a3(c.point)).collect();
    let n: Vec<P3> = out.iter().map(|c| a3(c.normal)).collect();
    Ok((raw_bytes(py, &uv), raw_bytes(py, &p), raw_bytes(py, &n)))
}
/// Stitch And Seam's Trim Stitches / Trim Seams (surfcore::stitch_caps): per stitch (surface, numbers of the seams under it, up
/// direction) its boundary in its (u, v) and, per seam under it, in that one's (None where it leaves the seam); None for a stitch
/// wholly above or below.
#[pyfunction]
#[allow(clippy::type_complexity)]
fn stitch_caps(
    py: Python<'_>,
    seams: Vec<SurfT>,
    stitches: Vec<(SurfT, Vec<usize>, P3)>,
    rays: Vec<(f64, f64)>,
    over: bool,
) -> PyResult<Vec<Option<(Vec<(f64, f64)>, Vec<Option<Vec<(f64, f64)>>>)>>> {
    let seams = seams.into_iter().map(to_surface).collect::<PyResult<Vec<_>>>()?;
    let mut jobs = Vec::with_capacity(stitches.len());
    for (t, under, up) in stitches {
        if under.iter().any(|&i| i >= seams.len()) {
            return Err(PyValueError::new_err("stitch_caps: no such seam"));
        }
        jobs.push(surfcore::stitch_caps::Stitch { surface: to_surface(t)?, seams: under, up: v3(up) });
    }
    Ok(py.detach(|| surfcore::stitch_caps::caps(&seams, &jobs, &rays, over)).into_iter().map(|c| c.map(|c| (c.rim, c.on_seam))).collect())
}
/// Closest points on a curve: list of (u, point).
#[pyfunction]
fn curve_closest_many(curve: CurveT, points: Vec<P3>) -> PyResult<Vec<(f64, P3)>> {
    let c = to_curve(curve)?;
    let pts: Vec<Vec3> = points.into_iter().map(v3).collect();
    Ok(surfcore::diagnose::curve_closest_many(&c, &pts).into_iter().map(|(u, p)| (u, a3(p))).collect())
}
/// Curve samples between normalized t0..t1: (u, point, unit tangent); per_span points per span,
/// or evenly by arc length.
#[pyfunction]
#[pyo3(signature = (curve, per_span, t0=0.0, t1=1.0, by_length=false))]
fn curve_samples(curve: CurveT, per_span: usize, t0: f64, t1: f64, by_length: bool) -> PyResult<Vec<(f64, P3, P3)>> {
    let c = to_curve(curve)?;
    Ok(surfcore::diagnose::curve_samples(&c, per_span, t0, t1, by_length)
        .into_iter()
        .map(|(u, p, t)| (u, a3(p), a3(t)))
        .collect())
}
/// Matching across an edge: surface a at uvs (in order along the edge) against face b:
/// list of (pa, pb, gap, angle_deg, ka, kb, d2, na, across).
#[pyfunction]
#[allow(clippy::type_complexity)]
fn edge_match(a: SurfT, uvs: Vec<(f64, f64)>, b: SurfT, loops_b: Loops) -> PyResult<Vec<(P3, P3, f64, f64, f64, f64, f64, P3, P3)>> {
    let (a, b) = (to_surface(a)?, to_surface(b)?);
    let f = surfcore::diagnose::Face::new(&b, &loops_b);
    Ok(surfcore::diagnose::edge_match(&a, &uvs, &f)
        .into_iter()
        .map(|m| (a3(m.pa), a3(m.pb), m.gap, m.angle_deg, m.ka, m.kb, m.d2, a3(m.na), a3(m.across)))
        .collect())
}
/// Curvature vectors of a plane section (plane normal given) at surface points (u, v): (point, k).
#[pyfunction]
fn section_curvature(surface: SurfT, uvs: Vec<(f64, f64)>, plane_normal: P3) -> PyResult<Vec<(P3, P3)>> {
    let s = to_surface(surface)?;
    let n = v3(plane_normal);
    Ok(uvs.into_iter().map(|uv| {
        let (p, k) = surfcore::diagnose::section_curvature(&s, uv, n);
        (a3(p), a3(k))
    }).collect())
}
/// Closest pair between two curves: (ua, ub, distance).
#[pyfunction]
fn curve_curve_closest(a: CurveT, b: CurveT) -> PyResult<(f64, f64, f64)> {
    Ok(surfcore::diagnose::curve_curve_closest(&to_curve(a)?, &to_curve(b)?))
}

/// Alias' curve fitter's loop (curvefit.py): `passes` free least-squares fits with `newton` closest-point steps between
/// them. starts / coef: the basis functions' polynomials per span; q: samples; p: their parameters. gauss: Gauss-Newton
/// steps. None: singular.
#[pyfunction]
#[pyo3(signature = (degree, n, starts, coef, q, p, passes, newton, gauss=false))]
#[allow(clippy::too_many_arguments)]
fn curve_free_passes(
    py: Python<'_>,
    degree: usize,
    n: usize,
    starts: Vec<f64>,
    coef: Vec<f64>,
    q: Vec<P3>,
    p: Vec<f64>,
    passes: usize,
    newton: usize,
    gauss: bool,
) -> PyResult<Option<Vec<P3>>> {
    let q: Vec<Vec3> = q.into_iter().map(Vec3::from_array).collect();
    let basis = surfcore::curve_passes::PolyBasis { degree, n, starts: &starts, coef: &coef };
    let r = py.detach(|| surfcore::curve_passes::free_passes(&basis, &q, &p, passes, newton, gauss)).map_err(err)?;
    Ok(r.map(|f| f.iter().map(|c| c.to_array()).collect()))
}

/// Alias' curve fit as a whole (surfcore::curve_alias_fit): (CVs, largest distance of the samples), or None when the add-on's own
/// version has to do it. coef: x, y, z, w of every span's powers, one after the other.
#[pyfunction]
#[pyo3(signature = (starts, coef, powers, rational, degree, spans, tol, blocks, by_arc))]
#[allow(clippy::too_many_arguments)]
fn curve_alias_fit(
    py: Python<'_>,
    starts: Vec<f64>,
    coef: Vec<f64>,
    powers: usize,
    rational: bool,
    degree: usize,
    spans: usize,
    tol: f64,
    blocks: usize,
    by_arc: bool,
) -> Option<(Vec<P3>, f64)> {
    use surfcore::curve_alias_fit::{alias_fit, Source};
    let coef = coef.chunks_exact(4).map(|c| [c[0], c[1], c[2], c[3]]).collect();
    let src = Source::new(starts, coef, powers, rational)?;
    let (f, e) = py.detach(|| alias_fit(src, degree, spans, tol, blocks, by_arc))?;
    Some((f.iter().map(|c| (*c).into()).collect(), e))
}

#[pymodule]
fn surfcore_py(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(version, m)?)?;
    m.add_function(wrap_pyfunction!(curve_fit, m)?)?;
    m.add_function(wrap_pyfunction!(surface_fit_grid, m)?)?;
    m.add_function(wrap_pyfunction!(surface_insert_knot, m)?)?;
    m.add_function(wrap_pyfunction!(curve_insert_knot, m)?)?;
    m.add_function(wrap_pyfunction!(curve_rebuild, m)?)?;
    m.add_function(wrap_pyfunction!(curve_split, m)?)?;
    m.add_function(wrap_pyfunction!(curve_join, m)?)?;
    m.add_function(wrap_pyfunction!(curve_extend, m)?)?;
    m.add_function(wrap_pyfunction!(curve_offset, m)?)?;
    m.add_function(wrap_pyfunction!(planarize, m)?)?;
    m.add_function(wrap_pyfunction!(best_plane, m)?)?;
    m.add_function(wrap_pyfunction!(smooth_points, m)?)?;
    m.add_function(wrap_pyfunction!(curve_fillet, m)?)?;
    m.add_function(wrap_pyfunction!(surface_split, m)?)?;
    m.add_function(wrap_pyfunction!(surface_join, m)?)?;
    m.add_function(wrap_pyfunction!(fillet_flow_note, m)?)?;
    m.add_function(wrap_pyfunction!(surface_extend, m)?)?;
    m.add_function(wrap_pyfunction!(fillet_section_between, m)?)?;
    m.add_function(wrap_pyfunction!(surface_offset, m)?)?;
    m.add_function(wrap_pyfunction!(surface_rebuild, m)?)?;
    m.add_function(wrap_pyfunction!(surface_to_bezier, m)?)?;
    m.add_function(wrap_pyfunction!(surface_closest, m)?)?;
    m.add_function(wrap_pyfunction!(surface_closest_each, m)?)?;
    m.add_function(wrap_pyfunction!(surface_ray_many, m)?)?;
    m.add_function(wrap_pyfunction!(surface_ray_each, m)?)?;
    m.add_function(wrap_pyfunction!(surface_fillet_variable_stations, m)?)?;
    m.add_function(wrap_pyfunction!(project_curve, m)?)?;
    m.add_function(wrap_pyfunction!(project_curve_pieces, m)?)?;
    m.add_function(wrap_pyfunction!(intersect_surfaces, m)?)?;
    m.add_function(wrap_pyfunction!(read_step, m)?)?;
    m.add_function(wrap_pyfunction!(surface_rail1, m)?)?;
    m.add_function(wrap_pyfunction!(surface_rail2, m)?)?;
    m.add_function(wrap_pyfunction!(surface_rail2_opts, m)?)?;
    m.add_function(wrap_pyfunction!(surface_tube, m)?)?;
    m.add_function(wrap_pyfunction!(surface_draft, m)?)?;
    m.add_function(wrap_pyfunction!(surface_flange, m)?)?;
    m.add_function(wrap_pyfunction!(surface_fillet, m)?)?;
    m.add_function(wrap_pyfunction!(surface_fillet_ends, m)?)?;
    m.add_function(wrap_pyfunction!(surface_fillet_miss, m)?)?;
    m.add_function(wrap_pyfunction!(surface_fillet_variable, m)?)?;
    m.add_function(wrap_pyfunction!(surface_fillet_width, m)?)?;
    m.add_function(wrap_pyfunction!(align_surface_face, m)?)?;
    m.add_function(wrap_pyfunction!(align_alias, m)?)?;
    m.add_function(wrap_pyfunction!(surface_curvature, m)?)?;
    m.add_function(wrap_pyfunction!(surface_curvatures, m)?)?;
    m.add_function(wrap_pyfunction!(face_edge_continuity, m)?)?;
    m.add_function(wrap_pyfunction!(surface_fillet_bridge, m)?)?;
    m.add_function(wrap_pyfunction!(surface_fillet_sets, m)?)?;
    m.add_function(wrap_pyfunction!(surface_fillet_sets_stations, m)?)?;
    m.add_function(wrap_pyfunction!(surface_extrude, m)?)?;
    m.add_function(wrap_pyfunction!(surface_revolve, m)?)?;
    m.add_function(wrap_pyfunction!(surface_skin, m)?)?;
    m.add_function(wrap_pyfunction!(surface_square, m)?)?;
    m.add_function(wrap_pyfunction!(read_iges, m)?)?;
    m.add_function(wrap_pyfunction!(read_iges_structured, m)?)?;
    m.add_function(wrap_pyfunction!(read_step_structured, m)?)?;
    m.add_class::<StepWriter>()?;
    m.add_class::<surfcheck_py::SurfaceChecker>()?;
    m.add_function(wrap_pyfunction!(shell_topology, m)?)?;
    m.add_function(wrap_pyfunction!(surface_eval, m)?)?;
    m.add_function(wrap_pyfunction!(trim_mesh_prepare, m)?)?;
    m.add_function(wrap_pyfunction!(loops_json, m)?)?;
    m.add_function(wrap_pyfunction!(trim_displays, m)?)?;
    m.add_function(wrap_pyfunction!(trim_mesh_finish, m)?)?;
    m.add_function(wrap_pyfunction!(display_scale, m)?)?;
    m.add_function(wrap_pyfunction!(face_steps, m)?)?;
    m.add_function(wrap_pyfunction!(surface_derivs, m)?)?;
    m.add_function(wrap_pyfunction!(surface_frames_each, m)?)?;
    m.add_function(wrap_pyfunction!(face_contacts, m)?)?;
    m.add_function(wrap_pyfunction!(part_walls, m)?)?;
    m.add_function(wrap_pyfunction!(part_neighbours, m)?)?;
    m.add_function(wrap_pyfunction!(ellipse_periodic, m)?)?;
    m.add_function(wrap_pyfunction!(circle_open, m)?)?;
    m.add_function(wrap_pyfunction!(circle_periodic, m)?)?;
    m.add_function(wrap_pyfunction!(arc_three_points, m)?)?;
    m.add_function(wrap_pyfunction!(fillet_section_shape, m)?)?;
    m.add_function(wrap_pyfunction!(curve_change_degree, m)?)?;
    m.add_function(wrap_pyfunction!(surface_change_degree, m)?)?;
    m.add_function(wrap_pyfunction!(curve_from_cvs, m)?)?;
    m.add_function(wrap_pyfunction!(curve_interpolate, m)?)?;
    m.add_function(wrap_pyfunction!(curve_polyline, m)?)?;
    m.add_function(wrap_pyfunction!(curve_closest, m)?)?;
    m.add_function(wrap_pyfunction!(curve_eval, m)?)?;
    m.add_function(wrap_pyfunction!(curve_eval_each, m)?)?;
    m.add_function(wrap_pyfunction!(write_iges, m)?)?;
    m.add_function(wrap_pyfunction!(bezier_surface, m)?)?;
    m.add_function(wrap_pyfunction!(tessellate, m)?)?;
    m.add_function(wrap_pyfunction!(align_surface, m)?)?;
    m.add_function(wrap_pyfunction!(surface_continuity, m)?)?;
    m.add_function(wrap_pyfunction!(align_curve, m)?)?;
    m.add_function(wrap_pyfunction!(curvature_comb, m)?)?;
    m.add_function(wrap_pyfunction!(iso_combs, m)?)?;
    m.add_function(wrap_pyfunction!(blend_curve, m)?)?;
    m.add_function(wrap_pyfunction!(blend_surface, m)?)?;
    m.add_function(wrap_pyfunction!(curve_continuity, m)?)?;
    m.add_function(wrap_pyfunction!(write_iges_surfaces, m)?)?;
    m.add_function(wrap_pyfunction!(face_closest_many, m)?)?;
    m.add_function(wrap_pyfunction!(curve_closest_many, m)?)?;
    m.add_function(wrap_pyfunction!(curve_samples, m)?)?;
    m.add_function(wrap_pyfunction!(edge_match, m)?)?;
    m.add_function(wrap_pyfunction!(section_curvature, m)?)?;
    m.add_function(wrap_pyfunction!(curve_curve_closest, m)?)?;
    meshops_py::register(m)?;
    m.add_function(wrap_pyfunction!(curve_free_passes, m)?)?;
    m.add_function(wrap_pyfunction!(curve_alias_fit, m)?)?;
    m.add_function(wrap_pyfunction!(iges_param_section, m)?)?;
    m.add_function(wrap_pyfunction!(dense_loops, m)?)?;
    m.add_function(wrap_pyfunction!(visible_meshes, m)?)?;
    m.add_function(wrap_pyfunction!(open_share, m)?)?;
    m.add_function(wrap_pyfunction!(face_meets, m)?)?;
    m.add_function(wrap_pyfunction!(turning, m)?)?;
    m.add_function(wrap_pyfunction!(turning_shares, m)?)?;
    m.add_function(wrap_pyfunction!(ray_parity, m)?)?;
    m.add_function(wrap_pyfunction!(surface_closest_runs, m)?)?;
    m.add_function(wrap_pyfunction!(stitch_caps, m)?)?;
    Ok(())
}
