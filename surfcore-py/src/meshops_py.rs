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

/// Triangles between the points of a closed border; `taken` (u32 a b): pairs of its points that must not be joined across it (none come
/// back when there is no other way).
#[pyfunction]
#[pyo3(signature = (pts, taken = None))]
pub fn mesh_border_triangles<'py>(py: Python<'py>, pts: &[u8], taken: Option<&[u8]>) -> PyResult<Bound<'py, PyBytes>> {
    let p = points(pts)?;
    if p.len() > 1500 {
        return Err(PyValueError::new_err("a border of more than 1500 edges"));
    }
    let f = |c: &[u8]| u32::from_le_bytes(c.try_into().unwrap());
    let no: Vec<[u32; 2]> = taken.unwrap_or(&[]).chunks_exact(8).map(|c| [f(&c[..4]), f(&c[4..])]).collect();
    let t = py.detach(|| meshops::border_triangles(&p, &no));
    Ok(raw_bytes(py, &t))
}

/// Least squares |A x - b| of a sparse A given as rows, columns (u32) and values (f64), numbers at the same place added; b (f64): `rows`
/// times d numbers. x as f64, n times d.
#[pyfunction]
pub fn sparse_least_squares<'py>(
    py: Python<'py>, row: &[u8], col: &[u8], val: &[u8], rows: usize, n: usize, b: &[u8],
) -> PyResult<Bound<'py, PyBytes>> {
    let ints = |b: &[u8]| -> Vec<u32> { b.chunks_exact(4).map(|c| u32::from_le_bytes(c.try_into().unwrap())).collect() };
    let nums = |b: &[u8]| -> Vec<f64> { b.chunks_exact(8).map(|c| f64::from_le_bytes(c.try_into().unwrap())).collect() };
    let (r, c, v, b) = (ints(row), ints(col), nums(val), nums(b));
    if r.len() != c.len() || r.len() != v.len() || rows == 0 || b.len() % rows != 0 {
        return Err(PyValueError::new_err("rows, columns, values: as many of each; b: as many numbers for every row"));
    }
    if r.iter().any(|&x| x as usize >= rows) || c.iter().any(|&x| x as usize >= n) || v.iter().chain(&b).any(|x| !x.is_finite()) {
        return Err(PyValueError::new_err("a place outside the matrix, or a value that is not a number"));
    }
    let a: Vec<(u32, u32, f64)> = r.into_iter().zip(c).zip(v).map(|((r, c), v)| (r, c, v)).collect();
    let d = b.len() / rows;
    match py.detach(|| meshops::sparse_least_squares(&a, rows, n, &b, d)) {
        Some(x) => Ok(raw_bytes(py, &x)),
        None => Err(PyValueError::new_err("the unknowns are not held")),
    }
}

/// f64 numbers as they lie in a buffer (copied only when it does not start at a multiple of 8 bytes).
fn numbers(b: &[u8]) -> std::borrow::Cow<'_, [f64]> {
    // SAFETY: every bit pattern is an f64; align_to gives the part that lies right
    match unsafe { b.align_to::<f64>() } {
        ([], x, []) if cfg!(target_endian = "little") => x.into(),
        _ => b.chunks_exact(8).map(|c| f64::from_le_bytes(c.try_into().unwrap())).collect::<Vec<_>>().into(),
    }
}

/// Whether the buffer holds `rows` rows of f64 numbers, as many in each.
fn whole(b: &[u8], rows: usize) -> bool {
    rows > 0 && b.len() % (8 * rows) == 0
}

/// Transposed A times B (f64, row after row; `rows` rows each; no B: A itself), the same bits as numpy's own loops.
#[pyfunction]
#[pyo3(signature = (a, rows, b = None))]
pub fn transposed_product<'py>(py: Python<'py>, a: &[u8], rows: usize, b: Option<&[u8]>) -> PyResult<Bound<'py, PyBytes>> {
    if !whole(a, rows) || !b.is_none_or(|b| whole(b, rows)) {
        return Err(PyValueError::new_err("two matrices with as many rows"));
    }
    let (n, p) = (a.len() / 8 / rows, b.unwrap_or(a).len() / 8 / rows);
    let out = py.detach(|| surfcore::dense::transposed_product(&numbers(a), n, &numbers(b.unwrap_or(a)), p, b.is_none()));
    Ok(raw_bytes(py, &out))
}

/// The normal equations of a tensor fit from its two bases (f64, `rows` rows each) and what it goes to: (transposed A times A, transposed
/// A times T), the same bits as with A written out.
#[pyfunction]
pub fn tensor_normal<'py>(py: Python<'py>, bu: &[u8], bv: &[u8], t: &[u8], rows: usize) -> PyResult<(Bound<'py, PyBytes>, Bound<'py, PyBytes>)> {
    if ![bu, bv, t].iter().all(|b| whole(b, rows)) {
        return Err(PyValueError::new_err("three matrices with as many rows"));
    }
    let wide = |b: &[u8]| b.len() / 8 / rows;
    let (g, r) = py.detach(|| surfcore::dense::tensor_normal(&numbers(bu), wide(bu), &numbers(bv), wide(bv), &numbers(t), wide(t)));
    Ok((raw_bytes(py, &g), raw_bytes(py, &r)))
}

/// A x = b for a symmetric matrix given by its numbers that are not 0 (rows, columns u32, values f64; both halves); b (f64): n times d
/// numbers. x as f64, or None when the matrix does not hold its unknowns well enough (sparse_symmetric_solve of the core).
#[pyfunction]
pub fn sparse_symmetric_solve<'py>(py: Python<'py>, row: &[u8], col: &[u8], val: &[u8], n: usize, b: &[u8]) -> PyResult<Option<Bound<'py, PyBytes>>> {
    let ints = |b: &[u8]| -> Vec<u32> { b.chunks_exact(4).map(|c| u32::from_le_bytes(c.try_into().unwrap())).collect() };
    let (r, c, v, b) = (ints(row), ints(col), numbers(val), numbers(b));
    if r.len() != c.len() || r.len() != v.len() || n == 0 || b.len() % n != 0 || r.iter().chain(&c).any(|&x| x as usize >= n) {
        return Err(PyValueError::new_err("rows, columns, values: as many of each, inside n x n; b: as many numbers for every row"));
    }
    if v.iter().chain(b.iter()).any(|x| !x.is_finite()) {
        return Ok(None);
    }
    let a: Vec<(u32, u32, f64)> = r.into_iter().zip(c).zip(v.iter()).map(|((r, c), &v)| (r, c, v)).collect();
    Ok(py.detach(|| meshops::sparse_symmetric_solve(&a, n, &b, b.len() / n)).map(|x| raw_bytes(py, &x)))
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
    m.add_function(wrap_pyfunction!(sparse_least_squares, m)?)?;
    m.add_function(wrap_pyfunction!(transposed_product, m)?)?;
    m.add_function(wrap_pyfunction!(tensor_normal, m)?)?;
    m.add_function(wrap_pyfunction!(sparse_symmetric_solve, m)?)?;
    m.add_function(wrap_pyfunction!(mesh_cloud, m)?)?;
    m.add_class::<MeshTree>()?;
    Ok(())
}
