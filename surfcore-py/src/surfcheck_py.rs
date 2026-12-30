// SPDX-License-Identifier: Apache-2.0
//! Bindings of surfcore::surfcheck (Surface Checker): the surfaces are handed over once, then measured in portions, so that
//! the caller can show its progress. All lengths in mm.

use pyo3::prelude::*;
use pyo3::types::PyBytes;
use surfcore::hollows::hollows;
use surfcore::surfcheck::{doubles, measure, shared_edges, single, Part, Run};
use surfcore::NurbsSurface;

use crate::{raw_bytes, to_surface, SurfT, P3};

type SingleT = (Vec<(f64, P3)>, (f64, f64), (P3, P3), (usize, P3), (usize, P3), (usize, P3), (usize, f64, P3));

#[pyclass]
pub struct SurfaceChecker {
    corner: f64,
    given: Vec<(NurbsSurface, Vec<Vec<(f64, f64)>>)>,
    parts: Vec<Part>,
    runs: Vec<Run>,
    skip: Vec<bool>,
    same: f64,
}

#[pymethods]
impl SurfaceChecker {
    /// `corner`: a trim turning by more than this (degrees) starts a new edge.
    #[new]
    fn new(corner: f64) -> Self {
        SurfaceChecker { corner, given: Vec::new(), parts: Vec::new(), runs: Vec::new(), skip: Vec::new(), same: 0.0 }
    }

    /// One more surface with its trim loops ([]: untrimmed). An error: it cannot be read and is not taken.
    fn add(&mut self, surface: SurfT, loops: Vec<Vec<(f64, f64)>>) -> PyResult<usize> {
        self.given.push((to_surface(surface)?, loops));
        Ok(self.parts.len() + self.given.len() - 1)
    }

    /// Finds the edges of the surfaces added so far.
    fn prepare(&mut self, py: Python<'_>) {
        let given = std::mem::take(&mut self.given);
        let corner = self.corner;
        let new = py.detach(|| surfcore::par::map(&given, 8, |(s, l)| Part::new(s.clone(), l.clone(), corner)));
        self.parts.extend(new);
    }

    /// Surfaces `from`..`to` for themselves: (edges [(length, middle)], (width, area), (a point inside, its normal), folds, CV rows
    /// running back, waves: (number, place) each, crossing trims (number, longest piece cut off, place)).
    fn singles(&self, py: Python<'_>, from: usize, to: usize, wave: f64, cross: f64) -> Vec<SingleT> {
        let part = &self.parts[from.min(self.parts.len())..to.min(self.parts.len())];
        py.detach(|| surfcore::par::map(part, 4, |p| single(p, wave, cross)))
            .into_iter()
            .map(|s| {
                (
                    s.edges.iter().map(|e| (e.0, e.1.to_array())).collect(),
                    (s.width, s.area),
                    (s.middle.to_array(), s.normal.to_array()),
                    (s.folds, s.fold_at.to_array()),
                    (s.back, s.back_at.to_array()),
                    (s.waves, s.wave_at.to_array()),
                    (s.crossings, s.crossing, s.crossing_at.to_array()),
                )
            })
            .collect()
    }

    /// Surfaces lying on another one within `tol`: (which, on which, largest distance, a point of it).
    fn doubles(&self, py: Python<'_>, tol: f64) -> Vec<(usize, usize, f64, P3)> {
        py.detach(|| doubles(&self.parts, tol)).into_iter().map(|d| (d.0, d.1, d.2, d.3.to_array())).collect()
    }

    /// Finds the shared edges (`skip`: surfaces left out): (surface, surface, shared by more than two, inside a surface) each.
    fn edges(&mut self, py: Python<'_>, search: f64, same: f64, skip: Vec<usize>) -> Vec<(usize, usize, bool, bool)> {
        let mut off = vec![false; self.parts.len()];
        skip.into_iter().filter(|&i| i < off.len()).collect::<Vec<_>>().into_iter().for_each(|i| off[i] = true);
        let parts = &self.parts;
        self.runs = py.detach(|| shared_edges(parts, &off, search, same));
        (self.skip, self.same) = (off, same);
        self.runs.iter().map(|r| (r.a, r.b, r.several, r.inner.is_some())).collect()
    }

    /// The measurements along the shared edges `from`..`to`: the number of places of each (u32 bytes) and for each place x, y, z, gap, kink
    /// (degrees), normals to the same side (1 / 0), curvature on both sides, its change per mm on both sides (f64 bytes).
    fn measure<'py>(&self, py: Python<'py>, from: usize, to: usize, flat: f64) -> (Bound<'py, PyBytes>, Bound<'py, PyBytes>) {
        let runs = &self.runs[from.min(self.runs.len())..to.min(self.runs.len())];
        let got = py.detach(|| surfcore::par::map(runs, 4, |r| measure(&self.parts, &self.skip, r, self.same, flat)));
        let n: Vec<u32> = got.iter().map(|g| g.len() as u32).collect();
        let v: Vec<[f64; 10]> =
            got.iter().flatten().map(|m| [m.p.x, m.p.y, m.p.z, m.gap, m.angle, m.same as u8 as f64, m.ka, m.kb, m.ta, m.tb]).collect();
        (raw_bytes(py, &n), raw_bytes(py, &v))
    }

    /// Inversions: areas hollow in every direction, seen from outside (surfcore::hollows). `outside`: per surface 1 (its normal points outside), -1, or 0 (left
    /// out); `joints`: the shared edges the skin goes on over, with their largest gap. Returns ([(depth, (lowest point, up, where it runs over), (length, width,
    /// area, smallest radius, share of the outline on borders, wall behind), [(surface, area)], triangles (f32 bytes), outlines)], the hollow map
    /// (x, y, z, -1..1 or -2 per corner, f32 bytes), (area, area hollow in every direction), per surface how
    /// much it bends to the outside).
    #[allow(clippy::type_complexity)]
    fn hollows<'py>(
        &self,
        py: Python<'py>,
        outside: Vec<f64>,
        joints: Vec<(usize, f64)>,
        step: f64,
        least: f64,
    ) -> (Vec<(f64, (P3, P3, P3), (f64, f64, f64, f64, f64, f64), Vec<(usize, f64)>, Bound<'py, PyBytes>, Vec<Vec<P3>>)>, Bound<'py, PyBytes>, (f64, f64), Vec<f64>) {
        let mut outside = outside;
        outside.resize(self.parts.len(), 0.0);
        self.skip.iter().zip(&mut outside).for_each(|(&s, o)| if s { *o = 0.0 });
        let joints: Vec<(usize, f64)> = joints.into_iter().filter(|j| j.0 < self.runs.len()).collect();
        let got = py.detach(|| hollows(&self.parts, &outside, &self.runs, &joints, step.max(1e-3), least));
        let f = |p: &surfcore::Vec3| [p.x as f32, p.y as f32, p.z as f32];
        let lakes = got
            .lakes
            .iter()
            .map(|l| {
                let fill: Vec<[f32; 3]> = l.fill.iter().map(f).collect();
                (
                    l.depth,
                    (l.bottom.to_array(), l.up.to_array(), l.spill.to_array()),
                    (l.length, l.width, l.area, l.radius, l.open, l.wall),
                    l.faces.clone(),
                    raw_bytes(py, &fill),
                    l.outline.iter().map(|o| o.iter().map(|p| p.to_array()).collect()).collect(),
                )
            })
            .collect();
        let map: Vec<[f32; 4]> = got.map.iter().map(|(p, k)| [p.x as f32, p.y as f32, p.z as f32, *k as f32]).collect();
        (lakes, raw_bytes(py, &map), (got.area, got.hollow), got.bend)
    }
}
