// SPDX-License-Identifier: MIT
//! Additive byte/value boundary: no changes to the frozen Document wrapper.
use crate::{kernel_error, PyCurve};
use nurbs_domain::Document;
use nurbs_editing::pointer::{Constraint, PointerView};
use nurbs_editing::{CvRef, Draft, EditBase, Error};
use pyo3::{prelude::*, types::PyBytes};
pyo3::create_exception!(nurbs_native, CvEditError, pyo3::exceptions::PyValueError);
fn edit_error(e: Error) -> PyErr {
    CvEditError::new_err((e.code(), e.to_string()))
}
fn reference(value: (String, usize)) -> CvRef {
    CvRef {
        entity_id: value.0,
        index: value.1,
    }
}

#[pyfunction]
fn parse_cv_mm(text: &str) -> PyResult<f64> {
    nurbs_editing::parse_mm(text).map_err(edit_error)
}

#[pyclass(frozen, name = "CvEditBase")]
struct PyEditBase {
    inner: EditBase,
}
#[pymethods]
impl PyEditBase {
    #[new]
    fn new(
        base_bytes: &[u8],
        selection: Vec<(String, usize)>,
        primary: (String, usize),
    ) -> PyResult<Self> {
        let document = Document::from_bytes(base_bytes).map_err(kernel_error)?;
        Ok(Self {
            inner: EditBase::new(
                &document,
                selection.into_iter().map(reference).collect(),
                reference(primary),
            )
            .map_err(edit_error)?,
        })
    }
    #[getter]
    fn base_bytes<'py>(&self, py: Python<'py>) -> Bound<'py, PyBytes> {
        PyBytes::new(py, self.inner.base_bytes())
    }
    fn translate(&self, delta_mm: [f64; 3], mask: [bool; 3]) -> PyResult<PyDraft> {
        Ok(PyDraft {
            inner: self.inner.translate(delta_mm, mask).map_err(edit_error)?,
        })
    }
    fn pointer(
        &self,
        view: &PyPointerView,
        start: [f64; 2],
        current: [f64; 2],
        constraint: &str,
    ) -> PyResult<PyPointerMove> {
        let (draft, delta_mm) = self
            .inner
            .pointer(
                &view.inner,
                start,
                current,
                Constraint::parse(constraint).map_err(edit_error)?,
            )
            .map_err(edit_error)?;
        Ok(PyPointerMove {
            inner: draft,
            delta_mm,
        })
    }
    #[pyo3(signature=(fields,mask,absolute=false))]
    fn text(
        &self,
        fields: [Option<String>; 3],
        mask: [bool; 3],
        absolute: bool,
    ) -> PyResult<PyDraft> {
        Ok(PyDraft {
            inner: self
                .inner
                .text(fields, mask, absolute)
                .map_err(edit_error)?,
        })
    }
}
#[pyclass(frozen, name = "CvEditDraft")]
struct PyDraft {
    inner: Draft,
}
#[pymethods]
impl PyDraft {
    #[getter]
    fn no_change(&self) -> bool {
        self.inner.is_no_change()
    }
    #[getter]
    fn replacements(&self) -> Vec<(String, PyCurve)> {
        self.inner
            .replacements()
            .map(|(id, c)| (id.to_owned(), PyCurve { inner: c.clone() }))
            .collect()
    }
    fn prepare<'py>(&self, py: Python<'py>, current_bytes: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
        let current = Document::from_bytes(current_bytes).map_err(kernel_error)?;
        let candidate = self.inner.prepare(&current).map_err(edit_error)?;
        Ok(PyBytes::new(
            py,
            &candidate.to_bytes().map_err(kernel_error)?,
        ))
    }
}
#[pyclass(frozen, name = "CvPointerView")]
struct PyPointerView {
    inner: PointerView,
}
#[pymethods]
impl PyPointerView {
    #[new]
    fn new(matrix: [[f64; 4]; 4], viewport: [f64; 2], mm_per_bu: f64) -> PyResult<Self> {
        Ok(Self {
            inner: PointerView::new(matrix, viewport, mm_per_bu).map_err(edit_error)?,
        })
    }
}
#[pyclass(frozen, name = "CvPointerMove")]
struct PyPointerMove {
    inner: Draft,
    #[pyo3(get)]
    delta_mm: [f64; 3],
}
#[pymethods]
impl PyPointerMove {
    #[getter]
    fn draft(&self) -> PyDraft {
        PyDraft {
            inner: self.inner.clone(),
        }
    }
}
pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add("CvEditError", module.py().get_type::<CvEditError>())?;
    module.add_function(wrap_pyfunction!(parse_cv_mm, module)?)?;
    module.add_class::<PyEditBase>()?;
    module.add_class::<PyDraft>()?;
    module.add_class::<PyPointerView>()?;
    module.add_class::<PyPointerMove>()?;
    Ok(())
}
