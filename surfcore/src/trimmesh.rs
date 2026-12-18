// SPDX-License-Identifier: Apache-2.0
//! Display mesh of a trimmed surface: whole, for many faces at once (`displays`, an import), and the parts around the
//! constrained triangulation, which for a single face the Blender add-on leaves to Blender's `delaunay_2d_cdt`: the trim loops prepared for it (normalised to 0..1, thinned, densified)
//! with a lattice of inner points, and afterwards the triangles inside the trim, their vertices on the surface.
//! A port of the add-on's Python `trimmed_mesh` (importing.py), whose numpy steps took most of an IGES import.

use crate::surface::NurbsSurface;
use crate::vec3::Vec3;

/// How far the drawn trim edge may leave the file's trim polyline, in the parameter range scaled to 0..1.
pub const DISPLAY_LOOP_TOL: f64 = 5e-5;
/// Largest number of points of one loop in the display.
pub const DISPLAY_LOOP_POINTS: usize = 4000;

/// A surface's parameter domain (u0, u1, v0, v1).
pub type Domain = (f64, f64, f64, f64);

fn spans(d: Domain) -> (f64, f64) {
    let su = if d.1 - d.0 != 0.0 { d.1 - d.0 } else { 1.0 };
    let sv = if d.3 - d.2 != 0.0 { d.3 - d.2 } else { 1.0 };
    (su, sv)
}

/// A closed loop thinned for the display: every other point within tol / 3 of the line between its neighbours
/// goes, pass after pass, until none does (as importing._simplify).
pub fn simplify(lp: &[(f64, f64)], tol: f64) -> Vec<(f64, f64)> {
    let n = lp.len();
    if n <= 8 {
        return lp.to_vec();
    }
    let mut idx: Vec<usize> = (0..n).collect();
    let t2 = (tol / 3.0) * (tol / 3.0);
    let mut idle = 0;
    for k in 0..64 {
        let m = idx.len();
        if m <= 8 {
            break;
        }
        let mut rem = vec![false; m];
        let mut any = false;
        for i in 0..m {
            if i == 0 || i % 2 != k % 2 {
                continue;
            }
            let c = lp[idx[i]];
            let a = lp[idx[(i + m - 1) % m]];
            let b = lp[idx[(i + 1) % m]];
            let d = (b.0 - a.0, b.1 - a.1);
            let l = d.0 * d.0 + d.1 * d.1;
            let tt = if l > 0.0 { (((c.0 - a.0) * d.0 + (c.1 - a.1) * d.1) / l).clamp(0.0, 1.0) } else { 0.0 };
            let (ex, ey) = (c.0 - (a.0 + tt * d.0), c.1 - (a.1 + tt * d.1));
            if ex * ex + ey * ey <= t2 {
                rem[i] = true;
                any = true;
            }
        }
        if !any {
            idle += 1;
            if idle >= 2 {
                break;
            }
            continue;
        }
        idle = 0;
        idx = idx.iter().zip(&rem).filter(|(_, &r)| !r).map(|(&i, _)| i).collect();
    }
    idx.into_iter().map(|i| lp[i]).collect()
}

/// At most `most` points of a loop, evenly picked (as importing._thin, Python's round-half-to-even included).
pub fn thin(lp: &[(f64, f64)], most: usize) -> Vec<(f64, f64)> {
    let n = lp.len();
    if n <= most || most < 2 {
        return lp.to_vec();
    }
    let mut idx: Vec<usize> = (0..most).map(|k| (k as f64 * (n - 1) as f64 / (most - 1) as f64).round_ties_even() as usize).collect();
    idx.sort_unstable();
    idx.dedup();
    idx.into_iter().map(|i| lp[i]).collect()
}

/// A closed loop with points added so that no edge is longer than h (as importing._densify).
pub fn densify(lp: &[(f64, f64)], h: f64) -> Vec<(f64, f64)> {
    let m = lp.len();
    if m < 2 {
        return lp.to_vec();
    }
    let counts: Vec<usize> = (0..m)
        .map(|i| {
            let (p, q) = (lp[i], lp[(i + 1) % m]);
            (((q.0 - p.0).hypot(q.1 - p.1) / h).ceil() as usize).max(1)
        })
        .collect();
    if counts.iter().all(|&c| c == 1) {
        return lp.to_vec();
    }
    let mut out = Vec::with_capacity(counts.iter().sum());
    for i in 0..m {
        let (p, q) = (lp[i], lp[(i + 1) % m]);
        let n = counts[i];
        for j in 0..n {
            let f = j as f64 / n as f64;
            out.push((p.0 + (q.0 - p.0) * f, p.1 + (q.1 - p.1) * f));
        }
    }
    out
}

/// (along u, along v): is the surface linear along it, by the same vector everywhere? A plane's parallelogram is both ways,
/// a cylinder along its rulings: normal and curvature are then the same along it too, and any line in (u, v) keeps its
/// shape, so that a display needs no points for that direction. Judged on the CVs, so it holds everywhere: each row is its
/// first CV plus that vector times the knots' averages (within a millionth of the surface's size), with one weight.
pub fn straightness(s: &NurbsSurface) -> (bool, bool) {
    let size = s.points.iter().map(|p| p.distance(s.points[0])).fold(0.0, f64::max);
    let tol = 1e-6 * size;
    let along = |p: usize, knots: &[f64], n: usize, m: usize, at: &dyn Fn(usize, usize) -> (Vec3, f64)| -> bool {
        let g: Vec<f64> = (0..n).map(|j| knots[j + 1..=j + p].iter().sum::<f64>() / p as f64).collect();
        let span = g[n - 1] - g[0];
        if size <= 0.0 || span <= 0.0 {
            return false;
        }
        let d = at(0, n - 1).0 - at(0, 0).0;
        d.norm() > tol
            && (0..m).all(|i| {
                let (a, w) = at(i, 0);
                (1..n).all(|j| {
                    let (q, x) = at(i, j);
                    (x - w).abs() <= 1e-9 * w.abs() && q.distance(a + d * ((g[j] - g[0]) / span)) <= tol
                })
            })
    };
    (
        along(s.degree_u, &s.knots_u, s.count_u, s.count_v, &|j, i| (s.cp(i, j), s.weight(i, j))),
        along(s.degree_v, &s.knots_v, s.count_v, s.count_u, &|i, j| (s.cp(i, j), s.weight(i, j))),
    )
}

/// The scale of a direction in which the display needs no points of its own: shorter than a step, so that nothing is
/// added along it and the triangles lie along it.
pub const STRAIGHT: f64 = 1.0 / 64.0;

/// How far a chord of the display may lie off the surface, as a part of the face's size (`face_steps`).
pub const FACE_SAG: f64 = 2e-3;
/// The most steps `face_steps` gives.
pub const FACE_STEPS: usize = 1024;

/// The steps for the display of a trimmed face: `steps`, which go over the surface's whole domain, or more where the face is
/// a small part of a large curved surface, so that a chord of the trim edge or of the inner points stays within FACE_SAG
/// of the face's size. From the second derivatives at 16 points over the loops' box, with at most about as many inner
/// points as a whole surface has.
pub fn face_steps(s: &NurbsSurface, domain: Domain, loops: &[Vec<(f64, f64)>], steps: usize, scale: (f64, f64)) -> usize {
    let (su, sv) = spans(domain);
    let mut b = (f64::MAX, f64::MIN, f64::MAX, f64::MIN);
    for &(u, v) in loops.iter().flatten() {
        b = (b.0.min(u), b.1.max(u), b.2.min(v), b.3.max(v));
    }
    let part = ((b.1 - b.0) / su).min(1.0) * ((b.3 - b.2) / sv).min(1.0);
    // (both directions straight: a plane's parallelogram; a face over most of its surface: the steps are right)
    if !(part >= 0.0) || part > 0.25 || (scale.0 < 1.0 && scale.1 < 1.0) {
        return steps;
    }
    let (mut lo, mut hi, mut bend) = (Vec3::new(f64::MAX, f64::MAX, f64::MAX), Vec3::new(f64::MIN, f64::MIN, f64::MIN), (0.0f64, 0.0f64));
    for i in 0..4 {
        for j in 0..4 {
            let at = |a: f64, z: f64, k: usize, d0: f64, d1: f64| (a + (z - a) * k as f64 / 3.0).clamp(d0, d1);
            let d = s.derivatives(at(b.0, b.1, i, domain.0, domain.1), at(b.2, b.3, j, domain.2, domain.3), 2);
            let p = d[0][0];
            lo = Vec3::new(lo.x.min(p.x), lo.y.min(p.y), lo.z.min(p.z));
            hi = Vec3::new(hi.x.max(p.x), hi.y.max(p.y), hi.z.max(p.z));
            // the part of the second derivative across the line, for the domain scaled to 0..1
            let across = |t: Vec3, c: Vec3, h: f64| {
                let l = t.dot(t);
                (if l > 0.0 { c - t * (c.dot(t) / l) } else { c }).norm() * h * h
            };
            if scale.0 >= 1.0 {
                bend.0 = bend.0.max(across(d[1][0], d[2][0], su));
            }
            if scale.1 >= 1.0 {
                bend.1 = bend.1.max(across(d[0][1], d[0][2], sv));
            }
        }
    }
    let most = FACE_SAG * hi.distance(lo);
    if !(most > 0.0) {
        return steps;
    }
    // a chord over h lies bend h^2 / 8 off: is one a step long (or as long as the face) too far off, how many steps then
    let need = |bend: f64, long: f64| {
        let h = long.min(1.0 / steps as f64);
        if bend * h * h / 8.0 > most { (bend / (8.0 * most)).sqrt() } else { 0.0 }
    };
    let n = need(bend.0, (b.1 - b.0) / su).max(need(bend.1, (b.3 - b.2) / sv));
    (n.min(steps as f64 / part.max(1e-12).sqrt()).ceil() as usize).clamp(steps, FACE_STEPS)
}

/// The loops as the display uses them: normalised to 0..1, simplified, thinned, scaled (see `STRAIGHT`), densified to
/// 1 / steps.
pub fn display_loops(domain: Domain, loops: &[Vec<(f64, f64)>], steps: usize, scale: (f64, f64)) -> Vec<Vec<(f64, f64)>> {
    let (su, sv) = spans(domain);
    loops
        .iter()
        .filter(|lp| lp.len() >= 3)
        .map(|lp| {
            let nrm: Vec<(f64, f64)> = lp.iter().map(|p| ((p.0 - domain.0) / su, (p.1 - domain.2) / sv)).collect();
            let lp: Vec<(f64, f64)> =
                thin(&simplify(&nrm, DISPLAY_LOOP_TOL), DISPLAY_LOOP_POINTS).iter().map(|p| (p.0 * scale.0, p.1 * scale.1)).collect();
            densify(&lp, 1.0 / steps as f64)
        })
        .collect()
}

/// Even-odd inside test against all loops at once: the loop edges sorted into height bands.
pub struct Inside {
    edges: Vec<(f64, f64, f64, f64)>,
    bands: Vec<Vec<u32>>,
    y0: f64,
    y1: f64,
    h: f64,
}

impl Inside {
    pub fn new(loops: &[Vec<(f64, f64)>]) -> Inside {
        let mut edges = Vec::new();
        for lp in loops {
            let n = lp.len();
            if n < 3 {
                continue;
            }
            for i in 0..n {
                let (a, b) = (lp[i], lp[(i + n - 1) % n]); // (x_i, y_i) and the previous point, as numpy's roll
                edges.push((a.0, a.1, b.0, b.1));
            }
        }
        let (mut y0, mut y1) = (f64::MAX, f64::MIN);
        for e in &edges {
            y0 = y0.min(e.1.min(e.3));
            y1 = y1.max(e.1.max(e.3));
        }
        let nb = (edges.len() / 16).clamp(1, 1024);
        let h = if edges.is_empty() || y1 <= y0 { 1.0 } else { (y1 - y0) / nb as f64 };
        let mut bands = vec![Vec::new(); nb];
        let band = |y: f64| (((y - y0) / h).floor().max(0.0) as usize).min(nb - 1);
        for (k, e) in edges.iter().enumerate() {
            let (lo, hi) = (band(e.1.min(e.3)), band(e.1.max(e.3)));
            for b in bands.iter_mut().take(hi + 1).skip(lo) {
                b.push(k as u32);
            }
        }
        Inside { edges, bands, y0, y1, h }
    }

    pub fn test(&self, x: f64, y: f64) -> bool {
        // outside the loops' height no edge is crossed (one end above y, the other not)
        if self.edges.is_empty() || !(y >= self.y0 && y <= self.y1) {
            return false;
        }
        let b = (((y - self.y0) / self.h).floor() as usize).min(self.bands.len() - 1);
        let mut c = false;
        for &k in &self.bands[b] {
            let (xi, yi, xj, yj) = self.edges[k as usize];
            if (yi > y) != (yj > y) {
                let xc = (xj - xi) * (y - yi) / (yj - yi) + xi;
                if x < xc {
                    c = !c;
                }
            }
        }
        c
    }
}

/// A finished display: points, unit normals, triangles, (u, v) of the points, and the scale it was made with.
pub struct Display {
    pub points: Vec<Vec3>,
    pub normals: Vec<Vec3>,
    pub tris: Vec<[usize; 3]>,
    pub uvs: Vec<(f64, f64)>,
    pub scale: (f64, f64),
}

/// The displays of many trimmed faces (surface, loops, steps), on all cores. None for a face whose loops cross themselves or each other (`cdt.rs`):
/// the add-on makes that one with Blender's triangulation.
#[allow(clippy::type_complexity)]
pub fn displays(faces: &[(NurbsSurface, Vec<Vec<(f64, f64)>>, usize)]) -> Vec<Option<Display>> {
    crate::par::map(faces, 4, |(s, loops, steps)| {
        // (a face that breaks something is left to the other way, the rest are made)
        std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| display(s, loops, (*steps).max(1)))).ok().flatten()
    })
}

fn display(s: &NurbsSurface, loops: &[Vec<(f64, f64)>], steps: usize) -> Option<Display> {
    let (u, v) = straightness(s);
    let scale = (if u { STRAIGHT } else { 1.0 }, if v { STRAIGHT } else { 1.0 });
    let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
    let domain = (u0, u1, v0, v1);
    let steps = face_steps(s, domain, loops, steps, scale);
    let nl = display_loops(domain, loops, steps, scale);
    let inside = Inside::new(&nl);
    let (verts, edges) = points_and_edges(&nl, &inside, steps, scale);
    let tris = crate::cdt::triangulate(&verts, &edges)?;
    let (points, normals, tris, uvs) = finish_in(s, domain, &inside, scale, &verts, &tris);
    Some(Display { points, normals, tris, uvs, scale })
}

/// Points and edges for the constrained triangulation: the display loops (closing point dropped) and the
/// lattice of inner points inside them (rows along u, every other one shifted half a step). With a scale other than
/// (1, 1) (`STRAIGHT` in a straight direction) the points are in the scaled 0..1 and there is no lattice.
pub fn prepare(domain: Domain, loops: &[Vec<(f64, f64)>], steps: usize, scale: (f64, f64)) -> (Vec<(f64, f64)>, Vec<(usize, usize)>) {
    let nl = display_loops(domain, loops, steps, scale);
    points_and_edges(&nl, &Inside::new(&nl), steps, scale)
}

fn points_and_edges(nl: &[Vec<(f64, f64)>], inside: &Inside, steps: usize, scale: (f64, f64)) -> (Vec<(f64, f64)>, Vec<(usize, usize)>) {
    let mut verts = Vec::new();
    let mut edges = Vec::new();
    for lp in nl {
        let base = verts.len();
        let pts: &[(f64, f64)] = if lp.len() > 1 && lp[0] == lp[lp.len() - 1] { &lp[..lp.len() - 1] } else { lp };
        let n = pts.len();
        verts.extend_from_slice(pts);
        edges.extend((0..n).map(|k| (base + k, base + (k + 1) % n)));
    }
    if scale != (1.0, 1.0) {
        return (verts, edges);
    }
    let g: Vec<f64> = (0..=steps).map(|k| k as f64 / steps as f64).collect();
    let mid: Vec<f64> = (0..steps).map(|k| 0.5 * (g[k] + g[k + 1])).collect();
    for (j, &b) in g.iter().enumerate() {
        let row = if j % 2 == 0 { &g } else { &mid };
        for &a in row {
            if inside.test(a, b) {
                verts.push((a, b));
            }
        }
    }
    (verts, edges)
}

/// The finished display mesh from the triangulation's vertices (in 0..1, scaled as for `prepare`) and triangles: the triangles whose
/// centre is inside the trim and that cover some area, their vertices renumbered and put on the surface.
/// Returns (points, unit normals, triangles, (u, v) of the points).
#[allow(clippy::type_complexity)]
pub fn finish(
    s: &NurbsSurface,
    domain: Domain,
    loops: &[Vec<(f64, f64)>],
    steps: usize,
    scale: (f64, f64),
    verts: &[(f64, f64)],
    tris: &[[usize; 3]],
) -> (Vec<Vec3>, Vec<Vec3>, Vec<[usize; 3]>, Vec<(f64, f64)>) {
    finish_in(s, domain, &Inside::new(&display_loops(domain, loops, steps, scale)), scale, verts, tris)
}

#[allow(clippy::type_complexity)]
fn finish_in(
    s: &NurbsSurface,
    domain: Domain,
    inside: &Inside,
    scale: (f64, f64),
    verts: &[(f64, f64)],
    tris: &[[usize; 3]],
) -> (Vec<Vec3>, Vec<Vec3>, Vec<[usize; 3]>, Vec<(f64, f64)>) {
    let least = 1e-14 * scale.0 * scale.1;
    let mut keep: Vec<[usize; 3]> = Vec::with_capacity(tris.len());
    for t in tris {
        if t.iter().any(|&i| i >= verts.len()) {
            continue;
        }
        let (a, b, c) = (verts[t[0]], verts[t[1]], verts[t[2]]);
        let (cx, cy) = ((a.0 + b.0 + c.0) / 3.0, (a.1 + b.1 + c.1) / 3.0);
        if !inside.test(cx, cy) {
            continue;
        }
        let (e1, e2) = ((b.0 - a.0, b.1 - a.1), (c.0 - a.0, c.1 - a.1));
        if (e1.0 * e2.1 - e1.1 * e2.0).abs() <= least {
            continue;
        }
        keep.push(*t);
    }
    let mut used: Vec<usize> = keep.iter().flatten().copied().collect();
    used.sort_unstable();
    used.dedup();
    let mut inv = vec![usize::MAX; verts.len()];
    for (k, &i) in used.iter().enumerate() {
        inv[i] = k;
    }
    let out_tris: Vec<[usize; 3]> = keep.iter().map(|t| [inv[t[0]], inv[t[1]], inv[t[2]]]).collect();
    let (su, sv) = spans(domain);
    let uvs: Vec<(f64, f64)> = used.iter().map(|&i| (domain.0 + verts[i].0 / scale.0 * su, domain.2 + verts[i].1 / scale.1 * sv)).collect();
    let mut pts = Vec::with_capacity(uvs.len());
    let mut nrm = Vec::with_capacity(uvs.len());
    for &(u, v) in &uvs {
        let d = s.derivs2(u, v, 1);
        pts.push(d[0][0]);
        nrm.push(s.unit_normal(u, v, d[1][0], d[0][1]));
    }
    (pts, nrm, out_tris, uvs)
}
