// SPDX-License-Identifier: MIT
//! Standalone Python binding. Geometry is implemented in the independent Rust core.

use nurbs_kernel::{Curve, Side, Status};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyBytes;
mod domain;
mod editing;

pyo3::create_exception!(
    nurbs_native,
    InvalidGeometryError,
    pyo3::exceptions::PyValueError
);
pyo3::create_exception!(
    nurbs_native,
    UnsupportedGeometryError,
    pyo3::exceptions::PyValueError
);
pyo3::create_exception!(
    nurbs_native,
    NumericalError,
    pyo3::exceptions::PyArithmeticError
);

fn kernel_error(error: nurbs_kernel::Error) -> PyErr {
    match error.status {
        Status::Invalid => InvalidGeometryError::new_err(error.to_string()),
        Status::Unsupported => UnsupportedGeometryError::new_err(error.to_string()),
        _ => NumericalError::new_err(error.to_string()),
    }
}

#[pyclass(frozen, name = "Jet")]
struct PyJet {
    #[pyo3(get)]
    position_mm: [f64; 3],
    #[pyo3(get)]
    first: Option<[f64; 3]>,
    #[pyo3(get)]
    second: Option<[f64; 3]>,
    #[pyo3(get)]
    status: &'static str,
}

#[pyclass(frozen, name = "Curve")]
struct PyCurve {
    inner: Curve,
}

#[pymethods]
impl PyCurve {
    fn to_bytes<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyBytes>> {
        Ok(PyBytes::new(
            py,
            &self.inner.to_bytes().map_err(kernel_error)?,
        ))
    }
    #[staticmethod]
    fn from_bytes(data: &[u8]) -> PyResult<Self> {
        Ok(Self {
            inner: Curve::from_bytes(data).map_err(kernel_error)?,
        })
    }
    #[new]
    #[pyo3(signature = (degree, points_mm, weights, knots, periodic=false))]
    fn new(
        degree: isize,
        points_mm: Vec<Vec<f64>>,
        weights: Vec<f64>,
        knots: Vec<f64>,
        periodic: bool,
    ) -> PyResult<Self> {
        if degree < 1 {
            return Err(InvalidGeometryError::new_err(
                "Invalid: degree must be positive",
            ));
        }
        let points_mm = points_mm
            .into_iter()
            .map(|p| {
                p.try_into().map_err(|_| {
                    InvalidGeometryError::new_err("Invalid: each point must have three coordinates")
                })
            })
            .collect::<PyResult<Vec<[f64; 3]>>>()?;
        Ok(Self {
            inner: Curve::new(degree as usize, points_mm, weights, knots, periodic)
                .map_err(kernel_error)?,
        })
    }

    #[getter]
    fn degree(&self) -> usize {
        self.inner.degree()
    }
    #[getter]
    fn points_mm(&self) -> Vec<[f64; 3]> {
        self.inner.points_mm().to_vec()
    }
    #[getter]
    fn weights(&self) -> Vec<f64> {
        self.inner.weights().to_vec()
    }
    #[getter]
    fn knots(&self) -> Vec<f64> {
        self.inner.knots().to_vec()
    }
    #[getter]
    fn domain(&self) -> (f64, f64) {
        self.inner.domain()
    }

    #[pyo3(signature = (u, order=2, side=None))]
    fn evaluate(&self, u: f64, order: isize, side: Option<&str>) -> PyResult<PyJet> {
        if order < 0 {
            return Err(InvalidGeometryError::new_err(
                "Invalid: derivative order must be nonnegative",
            ));
        }
        let side = match side {
            None => None,
            Some("left") => Some(Side::Left),
            Some("right") => Some(Side::Right),
            _ => {
                return Err(InvalidGeometryError::new_err(
                    "Invalid: side must be left or right",
                ))
            }
        };
        let jet = self
            .inner
            .evaluate(u, order as usize, side)
            .map_err(kernel_error)?;
        Ok(PyJet {
            position_mm: jet.position_mm,
            first: jet.first,
            second: jet.second,
            status: "success",
        })
    }
}

/// Binding smoke probe: finite millimeter coordinates pass through without conversion.
/// This does not evaluate or certify geometry. Invalid coordinates raise ValueError.
#[pyfunction]
fn probe_coordinate_mm(x: f64, y: f64, z: f64) -> PyResult<(f64, f64, f64)> {
    if ![x, y, z].iter().all(|value| value.is_finite()) {
        return Err(PyValueError::new_err(
            "invalid: coordinates must be finite millimeters",
        ));
    }
    Ok((x, y, z))
}

#[pymodule]
fn nurbs_native(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add("CANONICAL_LENGTH_UNIT", "mm")?;
    module.add("PRECISION", "IEEE 754 f64")?;
    module.add("PYO3_VERSION", "0.27.1")?;
    module.add(
        "InvalidGeometryError",
        module.py().get_type::<InvalidGeometryError>(),
    )?;
    module.add(
        "UnsupportedGeometryError",
        module.py().get_type::<UnsupportedGeometryError>(),
    )?;
    module.add("NumericalError", module.py().get_type::<NumericalError>())?;
    module.add_class::<PyCurve>()?;
    module.add_class::<PyJet>()?;
    module.add_class::<PyDiagnostic>()?;
    domain::register(module)?;
    editing::register(module)?;
    module.add_function(wrap_pyfunction!(endpoint_diagnostic, module)?)?;
    module.add_function(wrap_pyfunction!(probe_coordinate_mm, module)?)?;
    Ok(())
}

#[pyclass(frozen, name = "EndpointDiagnostic")]
struct PyDiagnostic {
    #[pyo3(get)]
    gap_mm: f64,
    #[pyo3(get)]
    angle_rad: Option<f64>,
    #[pyo3(get)]
    speed_a_mm: f64,
    #[pyo3(get)]
    speed_b_mm: f64,
    #[pyo3(get)]
    gap_pass: Option<bool>,
    #[pyo3(get)]
    tangent_pass: Option<bool>,
    #[pyo3(get)]
    status: &'static str,
}
#[pyfunction]
#[pyo3(signature=(a,b,*,a_end="end",b_end="start",a_orientation=1,b_orientation=1,speed_floor_mm=0.0,gap_mm=None,angle_rad=None))]
#[allow(clippy::too_many_arguments)] // Explicit typed endpoint and tolerance policy at public boundary.
fn endpoint_diagnostic(
    a: &PyCurve,
    b: &PyCurve,
    a_end: &str,
    b_end: &str,
    a_orientation: i8,
    b_orientation: i8,
    speed_floor_mm: f64,
    gap_mm: Option<f64>,
    angle_rad: Option<f64>,
) -> PyResult<PyDiagnostic> {
    use nurbs_kernel::diagnostic::{endpoints, Endpoint, Policy};
    let end = |x: &str| match x {
        "start" => Ok(Endpoint::Start),
        "end" => Ok(Endpoint::End),
        _ => Err(InvalidGeometryError::new_err(
            "Invalid: endpoint must be start or end",
        )),
    };
    let d = endpoints(
        &a.inner,
        end(a_end)?,
        a_orientation,
        &b.inner,
        end(b_end)?,
        b_orientation,
        Policy {
            speed_floor_mm,
            gap_mm,
            angle_rad,
        },
    )
    .map_err(kernel_error)?;
    Ok(PyDiagnostic {
        gap_mm: d.gap_mm,
        angle_rad: d.angle_rad,
        speed_a_mm: d.speed_a_mm,
        speed_b_mm: d.speed_b_mm,
        gap_pass: d.gap_pass,
        tangent_pass: d.tangent_pass,
        status: if d.singular { "singular" } else { "success" },
    })
}
