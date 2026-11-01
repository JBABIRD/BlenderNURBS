// SPDX-License-Identifier: MIT
use crate::{kernel_error, PyCurve};
use nurbs_domain::{Document, Entity, Transaction};
use pyo3::{prelude::*, types::PyBytes};

#[pyclass(frozen, name = "Entity")]
struct PyEntity {
    inner: Entity,
}
#[pymethods]
impl PyEntity {
    #[getter]
    fn id(&self) -> &str {
        self.inner.id()
    }
    #[getter]
    fn revision(&self) -> u64 {
        self.inner.revision()
    }
    #[getter]
    fn curve(&self) -> PyCurve {
        PyCurve {
            inner: self.inner.curve().clone(),
        }
    }
}
#[pyclass(frozen, name = "Document")]
struct PyDocument {
    inner: Document,
}
#[pymethods]
impl PyDocument {
    #[new]
    #[pyo3(signature=(id,source_unit="mm",source_to_mm=1.0))]
    fn new(id: String, source_unit: &str, source_to_mm: f64) -> PyResult<Self> {
        Ok(Self {
            inner: Document::new_with_source(id, source_unit.into(), source_to_mm)
                .map_err(kernel_error)?,
        })
    }
    #[getter]
    fn id(&self) -> &str {
        self.inner.id()
    }
    #[getter]
    fn revision(&self) -> u64 {
        self.inner.revision()
    }
    #[getter]
    fn source_unit(&self) -> &str {
        self.inner.source_unit()
    }
    #[getter]
    fn source_to_mm(&self) -> f64 {
        self.inner.source_to_mm()
    }
    #[getter]
    fn entities(&self) -> Vec<PyEntity> {
        self.inner
            .entities()
            .map(|e| PyEntity { inner: e.clone() })
            .collect()
    }
    fn get(&self, id: &str) -> Option<PyEntity> {
        self.inner.get(id).map(|e| PyEntity { inner: e.clone() })
    }
    fn begin(&self) -> PyTransaction {
        PyTransaction {
            inner: self.inner.begin(),
        }
    }
    fn to_bytes<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyBytes>> {
        Ok(PyBytes::new(
            py,
            &self.inner.to_bytes().map_err(kernel_error)?,
        ))
    }
    #[staticmethod]
    fn from_bytes(data: &[u8]) -> PyResult<Self> {
        Ok(Self {
            inner: Document::from_bytes(data).map_err(kernel_error)?,
        })
    }
}
#[pyclass(name = "Transaction")]
struct PyTransaction {
    inner: Transaction,
}
#[pymethods]
impl PyTransaction {
    fn put(&mut self, id: String, curve: &PyCurve) -> PyResult<()> {
        self.inner
            .put(id, curve.inner.clone())
            .map_err(kernel_error)
    }
    fn commit(&mut self, current: &PyDocument) -> PyResult<PyDocument> {
        Ok(PyDocument {
            inner: self.inner.commit(&current.inner).map_err(kernel_error)?,
        })
    }
    fn rollback(&mut self) -> PyResult<PyDocument> {
        Ok(PyDocument {
            inner: self.inner.rollback().map_err(kernel_error)?,
        })
    }
    fn __enter__(slf: PyRefMut<'_, Self>) -> PyRefMut<'_, Self> {
        slf
    }
    fn __exit__(
        &mut self,
        _ty: &Bound<'_, PyAny>,
        _value: &Bound<'_, PyAny>,
        _traceback: &Bound<'_, PyAny>,
    ) -> PyResult<bool> {
        self.inner.rollback().map_err(kernel_error)?;
        Ok(false)
    }
}
pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<PyEntity>()?;
    module.add_class::<PyDocument>()?;
    module.add_class::<PyTransaction>()?;
    Ok(())
}
