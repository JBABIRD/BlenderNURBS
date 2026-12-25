// SPDX-License-Identifier: Apache-2.0
//! Bindings of `surfcore::meshops`: points and triangles as raw little-endian buffers (f64 xyz, u32 abc), as numpy's
//! `tobytes` and `frombuffer` give and take them.

use crate::raw_bytes;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyBytes;
use surfcore::meshops;

fn points(b: &[u8]) -> PyResult<Vec<[f64; 3]>> {
    if b.len() % 24 != 0 {
        return Err(PyValueError::new_err("points: three f64 each"));
    }
    let f = |c: &[u8]| f64::from_le_bytes(c.try_into().unwrap());
    let p: Vec<[f64; 3]> = b.chunks_exact(24).map(|c| [f(&c[..8]), f(&c[8..16]), f(&c[16..])]).collect();
    if p.iter().flatten().any(|x| !x.is_finite()) {
        return Err(PyValueError::new_err("a vertex has no finite position"));
    }
    Ok(p)
}

fn triangles(b: &[u8], n: usize) -> PyResult<Vec<[u32; 3]>> {
    if b.len() % 12 != 0 {
        return Err(PyValueError::new_err("triangles: three u32 each"));
    }
    let f = |c: &[u8]| u32::from_le_bytes(c.try_into().unwrap());
    let t: Vec<[u32; 3]> = b.chunks_exact(12).map(|c| [f(&c[..4]), f(&c[4..8]), f(&c[8..])]).collect();
    if t.iter().flatten().any(|&x| x as usize >= n) {
        return Err(PyValueError::new_err("a triangle uses a vertex that does not exist"));
    }
    Ok(t)
}

/// Mesh Smooth: (points, iterations done). `fixed`: one byte per vertex.
#[pyfunction]
pub fn mesh_smooth<'py>(
    py: Python<'py>,
    pts: &[u8],
    tris: &[u8],
    iterations: usize,
    radius: f64,
    fixed: &[u8],
    limit: f64,
) -> PyResult<(Bound<'py, PyBytes>, usize)> {
    let p = points(pts)?;
    let t = triangles(tris, p.len())?;
    if fixed.len() != p.len() {
        return Err(PyValueError::new_err("fixed: one byte per vertex"));
    }
    let f: Vec<bool> = fixed.iter().map(|&x| x != 0).collect();
    let (q, n) = py.detach(|| meshops::smooth(&p, &t, iterations, radius, &f, limit));
    Ok((raw_bytes(py, &q), n))
}

/// Mesh Reduce: (triangles with the old vertex numbers, greatest distance of a removed vertex).
#[pyfunction]
pub fn mesh_reduce<'py>(py: Python<'py>, pts: &[u8], tris: &[u8], tol: f64, target: usize) -> PyResult<(Bound<'py, PyBytes>, f64)> {
    let p = points(pts)?;
    let t = triangles(tris, p.len())?;
    let (q, e) = py.detach(|| meshops::reduce(&p, &t, tol, target));
    Ok((raw_bytes(py, &q), e))
}

/// Pairs of crossing triangles (u32 a b).
#[pyfunction]
pub fn mesh_crossings<'py>(py: Python<'py>, pts: &[u8], tris: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
    let p = points(pts)?;
    let t = triangles(tris, p.len())?;
    let q: Vec<[u32; 2]> = py.detach(|| meshops::crossing_triangles(&p, &t)).into_iter().map(|x| [x.0, x.1]).collect();
    Ok(raw_bytes(py, &q))
}

/// Triangles between the points of a closed border.
#[pyfunction]
pub fn mesh_border_triangles<'py>(py: Python<'py>, pts: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
    let p = points(pts)?;
    if p.len() > 1500 {
        return Err(PyValueError::new_err("a border of more than 1500 edges"));
    }
    let t = py.detach(|| meshops::border_triangles(&p));
    Ok(raw_bytes(py, &t))
}

/// Triangles for a point cloud.
#[pyfunction]
pub fn mesh_cloud<'py>(py: Python<'py>, pts: &[u8], max_edge: f64) -> PyResult<Bound<'py, PyBytes>> {
    let p = points(pts)?;
    let t = py.detach(|| meshops::cloud_triangles(&p, max_edge));
    Ok(raw_bytes(py, &t))
}

/// Triangles in space, kept for many questions.
#[pyclass(frozen)]
pub struct MeshTree(meshops::MeshTree);

#[pymethods]
impl MeshTree {
    #[new]
    fn new(py: Python<'_>, pts: &[u8], tris: &[u8]) -> PyResult<MeshTree> {
        let p = points(pts)?;
        let t = triangles(tris, p.len())?;
        Ok(MeshTree(py.detach(|| meshops::MeshTree::new(p, t))))
    }
    /// The nearest place to every point: (places f64 xyz, their triangles u32; 2^32 - 1: there are none).
    #[allow(clippy::type_complexity)]
    fn nearest<'py>(&self, py: Python<'py>, at: &[u8]) -> PyResult<(Bound<'py, PyBytes>, Bound<'py, PyBytes>)> {
        let p = points(at)?;
        let (q, i): (Vec<[f64; 3]>, Vec<u32>) = py.detach(|| self.0.nearest(&p).into_iter().unzip());
        Ok((raw_bytes(py, &q), raw_bytes(py, &i)))
    }
    /// What every ray meets first within `far` lengths of its direction: (how many lengths f64, the triangles u32; 2^32 - 1: nothing).
    #[allow(clippy::type_complexity)]
    fn rays<'py>(&self, py: Python<'py>, from: &[u8], along: &[u8], far: f64) -> PyResult<(Bound<'py, PyBytes>, Bound<'py, PyBytes>)> {
        let (o, d) = (points(from)?, points(along)?);
        if o.len() != d.len() {
            return Err(PyValueError::new_err("rays: a direction for every point"));
        }
        let r: Vec<_> = o.into_iter().zip(d).collect();
        let (t, i): (Vec<f64>, Vec<u32>) = py.detach(|| self.0.rays(&r, far).into_iter().unzip());
        Ok((raw_bytes(py, &t), raw_bytes(py, &i)))
    }
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(mesh_smooth, m)?)?;
    m.add_function(wrap_pyfunction!(mesh_reduce, m)?)?;
    m.add_function(wrap_pyfunction!(mesh_crossings, m)?)?;
    m.add_function(wrap_pyfunction!(mesh_border_triangles, m)?)?;
    m.add_function(wrap_pyfunction!(mesh_cloud, m)?)?;
    m.add_class::<MeshTree>()?;
    Ok(())
}
