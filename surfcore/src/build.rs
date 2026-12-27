// SPDX-License-Identifier: Apache-2.0
//! Surface construction beyond extrude/revolve/skin/square: rail (sweep along one or two
//! rails), tube, draft, flange, ruled surfaces and the constant-radius fillet between two
//! surfaces. Every surface is built from cross sections that share one structure, joined
//! along the path by a least-squares fit.

use crate::diagnose::Loops;
use crate::fillet_flow::{at, cut, reach, Face, Flows};
use crate::arc::{bridge_arc_degree, fillet_arc};
use crate::curve::NurbsCurve;
use crate::ops::{closed_directions, project_wrap, seam_ends, surface_closest, best_plane, fit_curve, fit_lines, intersect_surfaces, surface_offset, surface_offset_tol};
use crate::surface::NurbsSurface;
use crate::surfaces::{make_compatible, normalized};
use crate::vec3::Vec3;
use crate::iges_read::project_uv;
use crate::Error;

type Frame = [Vec3; 3];

fn apply(f: &Frame, l: Vec3) -> Vec3 {
    f[0] * l.x + f[1] * l.y + f[2] * l.z
}
fn local(f: &Frame, p: Vec3) -> Vec3 {
    Vec3::new(p.dot(f[0]), p.dot(f[1]), p.dot(f[2]))
}

fn any_perp(t: Vec3) -> Vec3 {
    let a = if t.x.abs() < 0.9 { Vec3::new(1.0, 0.0, 0.0) } else { Vec3::new(0.0, 1.0, 0.0) };
    (a - t * a.dot(t)).normalized(1e-300).unwrap()
}

/// Rotation-minimizing frames (tangent, normal, binormal) along a curve, double reflection.
pub fn rmf(c: &NurbsCurve, params: &[f64], first_normal: Option<Vec3>) -> Vec<Frame> {
    let mut out = Vec::with_capacity(params.len());
    let d0 = c.derivatives(params[0], 1);
    let t0 = d0[1].normalized(1e-300).unwrap_or(Vec3::new(1.0, 0.0, 0.0));
    let n0 = first_normal.and_then(|n| (n - t0 * n.dot(t0)).normalized(1e-6 * n.norm())).unwrap_or_else(|| any_perp(t0));
    out.push([t0, n0, t0.cross(n0)]);
    let mut prev_p = d0[0];
    for &u in &params[1..] {
        let d = c.derivatives(u, 1);
        let ti = d[1].normalized(1e-300).unwrap_or(out.last().unwrap()[0]);
        let [tp, rp, _] = *out.last().unwrap();
        let v1 = d[0] - prev_p;
        let c1 = v1.dot(v1);
        let (rl, tl) = if c1 < 1e-300 { (rp, tp) } else { (rp - v1 * (2.0 / c1 * v1.dot(rp)), tp - v1 * (2.0 / c1 * v1.dot(tp))) };
        let v2 = ti - tl;
        let c2 = v2.dot(v2);
        let r = if c2 < 1e-300 { rl } else { rl - v2 * (2.0 / c2 * v2.dot(rl)) };
        let r = (r - ti * r.dot(ti)).normalized(1e-300).unwrap_or(rp);
        out.push([ti, r, ti.cross(r)]);
        prev_p = d[0];
    }
    out
}

fn params_of(c: &NurbsCurve, n: usize) -> Vec<f64> {
    let (a, b) = c.domain();
    (0..n).map(|k| a + (b - a) * k as f64 / (n - 1) as f64).collect()
}

/// Surface from cross sections that share one structure: section k is placed at path
/// parameter t[k] (0..1); the path direction gets `degree` and `spans`.
pub fn loft_sections(sections: &[Vec<Vec3>], weights: Option<&[f64]>, profile: &NurbsCurve, t: &[f64], degree: usize, spans: usize) -> Result<NurbsSurface, Error> {
    let n = sections[0].len();
    let lines: Vec<Vec<Vec3>> = (0..n).map(|i| sections.iter().map(|s| s[i]).collect()).collect();
    let rows = fit_lines(&lines, degree, spans, t)?;
    let nv = rows[0].len();
    let mut pts = Vec::with_capacity(n * nv);
    let mut w = Vec::with_capacity(n * nv);
    for i in 0..n {
        for j in 0..nv {
            pts.push(rows[i][j]);
            w.push(weights.map_or(1.0, |w| w[i]));
        }
    }
    let mut kv = vec![0.0; degree + 1];
    kv.extend((1..spans).map(|i| i as f64 / spans as f64));
    kv.extend(std::iter::repeat(1.0).take(degree + 1));
    NurbsSurface::new(profile.degree, degree, profile.knots.clone(), kv, n, nv, pts, weights.map(|_| w))
}

fn path_spans(rail: &NurbsCurve) -> (usize, usize) {
    let p = rail.degree.max(3);
    (p, (rail.span_count() * 2).max(4))
}

/// Sweep a profile along one rail (rotation-minimizing frame). Optional end scale.
pub fn rail1(profile: &NurbsCurve, rail: &NurbsCurve, end_scale: f64) -> Result<NurbsSurface, Error> {
    let prof = normalized(profile);
    let (deg, spans) = path_spans(rail);
    let m = 12 * spans + 1;
    let us = params_of(rail, m);
    let (_, pn) = best_plane(&prof.points);
    let frames = rmf(rail, &us, Some(pn));
    let r0 = rail.point(us[0]);
    // the profile rides rigidly on the rail's frame
    let locals: Vec<Vec3> = prof.points.iter().map(|&p| local(&frames[0], p - r0)).collect();
    let t: Vec<f64> = (0..m).map(|k| k as f64 / (m - 1) as f64).collect();
    // section k: the profile carried by the frame at station k (and scaled)
    let sections: Vec<Vec<Vec3>> = (0..m)
        .map(|k| {
            let s = 1.0 + (end_scale - 1.0) * t[k];
            let o = rail.point(us[k]);
            locals.iter().map(|&l| o + apply(&frames[k], l * s)).collect()
        })
        .collect();
    let w: Option<Vec<f64>> = prof.weights.clone();
    loft_sections(&sections, w.as_deref(), &prof, &t, deg, spans)
}

/// Rail Surface with one generation curve and one rail, as Alias 2027 builds it (Sweep Mode
/// Natural, Fixed Curve Rail): the profile rides on the rail's rotation-minimizing frame and
/// the sections are interpolated at the rail's Greville parameters with the rail's own knots,
/// so the result has the rail's degree and spans along the rail. Checked against Alias with a
/// degree-3, one-span rail: same spans (1 x 1) and the same CV bounding box to 4 decimals.
/// Rational rails (arcs, circles) are not checked in Alias yet and keep the fitted sweep.
pub fn rail1_alias(profile: &NurbsCurve, rail: &NurbsCurve, end_scale: f64) -> Result<NurbsSurface, Error> {
    if rail.weights.is_some() {
        return rail1(profile, rail, end_scale);
    }
    let prof = normalized(profile);
    let rail = normalized(rail);
    let p = rail.degree;
    let n = rail.points.len();
    let k = &rail.knots;
    let g: Vec<f64> = (0..n).map(|j| k[j + 1..j + p + 1].iter().sum::<f64>() / p as f64).collect();
    // rotation-minimizing frames need fine steps: march densely, keep the frames at the stations
    let mut dense: Vec<f64> = params_of(&rail, 400);
    dense.extend_from_slice(&g);
    dense.sort_by(|a, b| a.partial_cmp(b).unwrap());
    dense.dedup_by(|a, b| (*a - *b).abs() < 1e-12);
    let (_, pn) = best_plane(&prof.points);
    let frames = rmf(&rail, &dense, Some(pn));
    let frame_at = |u: f64| -> Frame {
        let i = dense.iter().position(|&d| (d - u).abs() < 1e-12).unwrap();
        frames[i]
    };
    let r0 = rail.point(g[0]);
    let f0 = frame_at(g[0]);
    let locals: Vec<Vec3> = prof.points.iter().map(|&q| local(&f0, q - r0)).collect();
    let (a, b) = rail.domain();
    let sections: Vec<Vec<Vec3>> = g
        .iter()
        .map(|&u| {
            let s = 1.0 + (end_scale - 1.0) * (u - a) / (b - a);
            let (o, f) = (rail.point(u), frame_at(u));
            locals.iter().map(|&l| o + apply(&f, l * s)).collect()
        })
        .collect();
    // interpolate every profile CV's path through the stations with the rail's basis
    let nu = locals.len();
    let mut pts = vec![Vec3::new(0.0, 0.0, 0.0); nu * n];
    for i in 0..nu {
        let rows: Vec<(Vec<f64>, Vec3)> = g.iter().enumerate().map(|(j, &u)| (crate::fit::basis_row(k, p, n, u, 0), sections[j][i])).collect();
        let col = crate::fit::solve(rows, n)?;
        for j in 0..n {
            pts[i * n + j] = col[j];
        }
    }
    let w = prof.weights.as_ref().map(|pw| (0..nu * n).map(|idx| pw[idx / n]).collect());
    NurbsSurface::new(prof.degree, p, prof.knots.clone(), k.clone(), nu, n, pts, w)
}

/// Rail Surface with two rails as Alias 2027 builds it (alias_check/RAIL_2027.md): when both
/// rails are non-rational with the same degree and knots, the sections are interpolated at the
/// rails' Greville parameters, so the result has the rails' degree and spans. Each section is
/// the profile scaled uniformly with the chord between the rails; every profile point is carried
/// in a frame along that chord whose "up" direction blends the two rails' unit tangents
/// linearly by the point's position along the chord (rail 1's tangent at rail 1, rail 2's at
/// rail 2). Matches Alias' CV box to 4 decimals on the recorded test. Other rails fall back
/// to [`rail2`].
pub fn rail2_alias(profiles: &[NurbsCurve], rail_a: &NurbsCurve, rail_b: &NurbsCurve) -> Result<NurbsSurface, Error> {
    rail2_alias_opts(profiles, rail_a, rail_b, 0.5, false)
}

/// rail2_alias with Alias' Rail options (2027 help): `blend` is Gen. Blend Value (two generation curves: 0.5 an even
/// blend, toward 1 the first picked curve's shape holds longer, toward 0 the second's; clamped to 0.02..0.98 so the
/// extremes still blend), `nonprop` Transform Control Non-Prop Scale (the generation curve scaled only along the
/// line joining the rails; across it keeps its own size). Not used by the dense sweep (rails of different knots).
pub fn rail2_alias_opts(profiles: &[NurbsCurve], rail_a: &NurbsCurve, rail_b: &NurbsCurve, blend: f64, nonprop: bool) -> Result<NurbsSurface, Error> {
    let (ra, rb) = (normalized(rail_a), normalized(rail_b));
    let same = ra.weights.is_none()
        && rb.weights.is_none()
        && ra.degree == rb.degree
        && ra.knots.len() == rb.knots.len()
        && ra.knots.iter().zip(&rb.knots).all(|(x, y)| (x - y).abs() < 1e-9);
    if !same || profiles.is_empty() || profiles.len() > 2 {
        // (three or more generation curves: the dense sweep, which places each profile at its own station)
        return rail2(profiles, rail_a, rail_b);
    }
    let profs: Vec<NurbsCurve> = if profiles.len() == 2 { make_compatible(profiles, 1)? } else { vec![normalized(&profiles[0])] };
    let p = ra.degree;
    let n = ra.points.len();
    let k = ra.knots.clone();
    let g: Vec<f64> = (0..n).map(|j| k[j + 1..j + p + 1].iter().sum::<f64>() / p as f64).collect();
    let unit_tangent = |c: &NurbsCurve, u: f64| c.derivatives(u, 1)[1].normalized(1e-300).unwrap_or(Vec3::new(1.0, 0.0, 0.0));
    // frame at rail parameter u for a point at chord fraction w (0 at rail 1, 1 at rail 2)
    let frame_at = |u: f64, w: f64| -> (Vec3, f64, Frame) {
        let (pa, pb) = (ra.point(u), rb.point(u));
        let chord = pb - pa;
        let len = chord.norm().max(1e-300);
        let e1 = chord / len;
        let tg = unit_tangent(&ra, u) * (1.0 - w) + unit_tangent(&rb, u) * w;
        let e3 = (tg - e1 * tg.dot(e1)).normalized(1e-300).unwrap_or_else(|| any_perp(e1));
        (pa, len, [e1, e3.cross(e1), e3])
    };
    // each profile in the frames of the rail parameter closest to it: per CV (chord fraction, local)
    let (a0, a1) = ra.domain();
    let mut locals: Vec<(f64, Vec<(f64, Vec3)>)> = Vec::new();
    for pr in &profs {
        let (s0, s1) = (pr.point(pr.domain().0), pr.point(pr.domain().1));
        let u = { let (u0, u1) = (ra.closest_param(s0), ra.closest_param(s1)); if ra.point(u0).distance(s0) <= ra.point(u1).distance(s1) { u0 } else { u1 } };
        let (o, len, f) = frame_at(u, 0.0);
        let pr = if s0.distance(o) > s1.distance(o) { pr.reversed() } else { pr.clone() };
        let cvs = pr.points.iter().map(|&q| {
            let w = ((q - o).dot(f[0]) / len).clamp(0.0, 1.0);
            let (_, _, fw) = frame_at(u, w);
            let l = local(&fw, q - o);
            (w, if nonprop { Vec3::new(l.x / len, l.y, l.z) } else { l / len })
        }).collect();
        locals.push(((u - a0) / (a1 - a0), cvs));
    }
    // the second picked curve's weight at the fraction x from the first: x^gamma, 0.5^gamma = 1 - blend
    let b = blend.clamp(0.02, 0.98);
    let gamma = (1.0 - b).ln() / 0.5f64.ln();
    let mut swapped = false;
    if locals.len() == 2 && locals[0].0 > locals[1].0 {
        locals.swap(0, 1);
        swapped = true;
    }
    let nu = locals[0].1.len();
    let sections: Vec<Vec<Vec3>> = g
        .iter()
        .map(|&u| {
            let t = (u - a0) / (a1 - a0);
            let l: Vec<(f64, Vec3)> = if locals.len() == 1 {
                locals[0].1.clone()
            } else {
                let (ta, tb) = (locals[0].0, locals[1].0);
                let s0 = if (tb - ta).abs() < 1e-12 { 0.0 } else { ((t - ta) / (tb - ta)).clamp(0.0, 1.0) };
                let s = if swapped { 1.0 - (1.0 - s0).powf(gamma) } else { s0.powf(gamma) };
                locals[0].1.iter().zip(&locals[1].1).map(|(a, b)| (a.0 * (1.0 - s) + b.0 * s, a.1 * (1.0 - s) + b.1 * s)).collect()
            };
            l.iter().map(|&(w, q)| {
                let (o, len, f) = frame_at(u, w);
                o + apply(&f, if nonprop { Vec3::new(q.x * len, q.y, q.z) } else { q * len })
            }).collect()
        })
        .collect();
    let mut pts = vec![Vec3::new(0.0, 0.0, 0.0); nu * n];
    for i in 0..nu {
        let rows: Vec<(Vec<f64>, Vec3)> = g.iter().enumerate().map(|(j, &u)| (crate::fit::basis_row(&k, p, n, u, 0), sections[j][i])).collect();
        let col = crate::fit::solve(rows, n)?;
        for j in 0..n {
            pts[i * n + j] = col[j];
        }
    }
    let prof = &profs[0];
    let w = prof.weights.as_ref().map(|pw| (0..nu * n).map(|idx| pw[idx / n]).collect());
    NurbsSurface::new(prof.degree, p, prof.knots.clone(), k, nu, n, pts, w)
}

/// Profiles given at stations `ts` (increasing) blended at t: linear between two, a cubic Hermite
/// curve through three or more (tangents from the neighbours, one-sided at the ends); constant
/// before the first and after the last.
fn blend_profiles(ts: &[f64], vals: &[Vec<Vec3>], t: f64) -> Vec<Vec3> {
    let n = ts.len();
    if n == 1 || t <= ts[0] {
        return vals[0].clone();
    }
    if t >= ts[n - 1] {
        return vals[n - 1].clone();
    }
    let i = (0..n - 1).find(|&i| t <= ts[i + 1]).unwrap_or(n - 2);
    let h = ts[i + 1] - ts[i];
    if h.abs() < 1e-12 {
        return vals[i].clone();
    }
    let s = (t - ts[i]) / h;
    if n == 2 {
        return vals[0].iter().zip(&vals[1]).map(|(a, b)| *a * (1.0 - s) + *b * s).collect();
    }
    let slope = |j: usize, k: usize| -> f64 { 1.0 / (ts[k] - ts[j]).max(1e-12) };
    let tangent = |j: usize, c: usize| -> Vec3 {
        let (a, b) = if j == 0 { (0, 1) } else if j == n - 1 { (n - 2, n - 1) } else { (j - 1, j + 1) };
        (vals[b][c] - vals[a][c]) * slope(a, b)
    };
    let (h00, h10, h01, h11) = (2.0 * s * s * s - 3.0 * s * s + 1.0, s * s * s - 2.0 * s * s + s, -2.0 * s * s * s + 3.0 * s * s, s * s * s - s * s);
    (0..vals[i].len())
        .map(|c| vals[i][c] * h00 + tangent(i, c) * (h10 * h) + vals[i + 1][c] * h01 + tangent(i + 1, c) * (h11 * h))
        .collect()
}

/// Sweep one profile, or blend several, along two rails; the profiles span from rail 1 to rail 2.
/// With three or more generation curves the shape runs through each at its place along the rails
/// (cubic Hermite blend between them).
pub fn rail2(profiles: &[NurbsCurve], rail_a: &NurbsCurve, rail_b: &NurbsCurve) -> Result<NurbsSurface, Error> {
    if profiles.is_empty() {
        return Err(Error::Invalid("Rail with two rails needs a generation curve".into()));
    }
    let profs: Vec<NurbsCurve> = if profiles.len() >= 2 { make_compatible(profiles, 1)? } else { vec![normalized(&profiles[0])] };
    let (da, sa) = path_spans(rail_a);
    let (db, sb) = path_spans(rail_b);
    let (deg, spans) = (da.max(db), sa.max(sb));
    let m = 12 * spans + 1;
    let ua = params_of(rail_a, m);
    let ub = params_of(rail_b, m);
    let frame_at = |k: usize| -> (Vec3, f64, Frame) {
        let (pa, pb) = (rail_a.point(ua[k]), rail_b.point(ub[k]));
        let chord = pb - pa;
        let len = chord.norm().max(1e-300);
        let e1 = chord / len;
        let tg = rail_a.derivatives(ua[k], 1)[1] + rail_b.derivatives(ub[k], 1)[1];
        let e3 = (tg - e1 * tg.dot(e1)).normalized(1e-300).unwrap_or_else(|| any_perp(e1));
        (pa, len, [e1, e3.cross(e1), e3])
    };
    // local coordinates of each profile, relative to the frame at the rail station nearest to it
    let mut locals: Vec<(f64, Vec<Vec3>)> = Vec::new();
    for p in &profs {
        let s0 = p.point(p.domain().0);
        // station: where rail a is closest to the profile's start (or end)
        let ka = (0..m).min_by(|&x, &y| {
            let dx = rail_a.point(ua[x]).distance(s0).min(rail_a.point(ua[x]).distance(p.point(p.domain().1)));
            let dy = rail_a.point(ua[y]).distance(s0).min(rail_a.point(ua[y]).distance(p.point(p.domain().1)));
            dx.partial_cmp(&dy).unwrap()
        }).unwrap();
        let (o, len, f) = frame_at(ka);
        // profile must run from rail a to rail b
        let p = if p.point(p.domain().0).distance(o) > p.point(p.domain().1).distance(o) { p.reversed() } else { p.clone() };
        let l: Vec<Vec3> = p.points.iter().map(|&q| local(&f, q - o) / len).collect();
        locals.push((ka as f64 / (m - 1) as f64, l));
    }
    locals.sort_by(|a, b| a.0.total_cmp(&b.0));
    let ts: Vec<f64> = locals.iter().map(|l| l.0).collect();
    let vals: Vec<Vec<Vec3>> = locals.into_iter().map(|l| l.1).collect();
    let t: Vec<f64> = (0..m).map(|k| k as f64 / (m - 1) as f64).collect();
    let sections: Vec<Vec<Vec3>> = (0..m)
        .map(|k| {
            let (o, len, f) = frame_at(k);
            let l = blend_profiles(&ts, &vals, t[k]);
            l.iter().map(|&q| o + apply(&f, q * len)).collect()
        })
        .collect();
    let prof = &profs[0];
    loft_sections(&sections, prof.weights.as_deref(), prof, &t, deg, spans)
}

/// A tube of `radius` around a path curve.
pub fn tube(path: &NurbsCurve, radius: f64) -> Result<NurbsSurface, Error> {
    let p0 = path.point(path.domain().0);
    let t0 = path.derivatives(path.domain().0, 1)[1].normalized(1e-300).ok_or_else(|| Error::Invalid("degenerate path".into()))?;
    let n = any_perp(t0);
    let circle = crate::arc::circle_pieces(p0, p0 + n * radius, t0, 6, 4)?;
    rail1(&circle, path, 1.0)
}

/// Ruled surface between a curve and offsets of it: point(t) + dir(t) * length.
fn ruled_from(c: &NurbsCurve, dir: &dyn Fn(f64, Vec3, Vec3) -> Vec3, length: f64) -> Result<NurbsSurface, Error> {
    let spans = (c.span_count() * 2).max(4);
    let deg = c.degree.max(3);
    let m = 30 * spans + 1;
    let us = params_of(c, m);
    let t: Vec<f64> = (0..m).map(|k| k as f64 / (m - 1) as f64).collect();
    let mut a = Vec::with_capacity(m);
    let mut b = Vec::with_capacity(m);
    for &u in &us {
        let d = c.derivatives(u, 1);
        let tg = d[1].normalized(1e-300).unwrap_or(Vec3::new(1.0, 0.0, 0.0));
        a.push(d[0]);
        b.push(d[0] + dir(u, d[0], tg) * length);
    }
    let ca = fit_curve(&a, deg, spans, Some(&t))?;
    let cb = fit_curve(&b, deg, spans, Some(&t))?;
    let nu = ca.points.len();
    let mut pts = Vec::with_capacity(2 * nu);
    for i in 0..nu {
        pts.push(ca.points[i]);
        pts.push(cb.points[i]);
    }
    NurbsSurface::new(deg, 1, ca.knots.clone(), vec![0.0, 0.0, 1.0, 1.0], nu, 2, pts, None)
}

/// Ruled surface that keeps the curve's own degree and knots along U (as Alias' draft does):
/// the curve is one edge, the other edge interpolates point(t) + dir(t) * length at the curve's
/// Greville parameters. Rational curves fall back to the fitted [`ruled_from`].
fn ruled_keep(c: &NurbsCurve, dir: &dyn Fn(f64, Vec3, Vec3) -> Vec3, length: f64) -> Result<NurbsSurface, Error> {
    if c.weights.is_some() {
        return ruled_from(c, dir, length);
    }
    let p = c.degree;
    let n = c.points.len();
    let k = &c.knots;
    let g: Vec<f64> = (0..n).map(|j| k[j + 1..j + p + 1].iter().sum::<f64>() / p as f64).collect();
    let rows: Vec<(Vec<f64>, Vec3)> = g
        .iter()
        .map(|&u| {
            let d = c.derivatives(u, 1);
            let tg = d[1].normalized(1e-300).unwrap_or(Vec3::new(1.0, 0.0, 0.0));
            (crate::fit::basis_row(k, p, n, u, 0), d[0] + dir(u, d[0], tg) * length)
        })
        .collect();
    let top = crate::fit::solve(rows, n)?;
    let mut pts = Vec::with_capacity(2 * n);
    for i in 0..n {
        pts.push(c.points[i]);
        pts.push(top[i]);
    }
    NurbsSurface::new(p, 1, k.clone(), vec![0.0, 0.0, 1.0, 1.0], n, 2, pts, None)
}

/// Draft surface from a curve: leaves the curve at `angle_deg` from the pull direction,
/// tilted to the side `side` (+1 / -1) of the curve. As Alias 2027 (alias_check/DRAFT_2027.md):
/// the surface keeps the curve's degree and spans along it, linear across.
pub fn draft(c: &NurbsCurve, pull: Vec3, angle_deg: f64, length: f64, side: f64) -> Result<NurbsSurface, Error> {
    let d = pull.normalized(1e-300).ok_or_else(|| Error::Invalid("the pull direction has no length".into()))?;
    let a = angle_deg.to_radians();
    ruled_keep(c, &|_, _, tg| {
        let out = d.cross(tg).normalized(1e-300).unwrap_or_else(|| any_perp(d)) * side;
        d * a.cos() + out * a.sin()
    }, length)
}

/// Flange from a curve lying on a surface: at `angle_deg` from the surface tangent plane
/// (0 = continues the surface, 90 = along the normal).
pub fn flange(c: &NurbsCurve, s: &NurbsSurface, angle_deg: f64, length: f64, side: f64) -> Result<NurbsSurface, Error> {
    let a = angle_deg.to_radians();
    let guess = std::cell::Cell::new(None);
    ruled_from(c, &|_, p, tg| {
        let uv = project_uv(s, p, guess.get());
        guess.set(Some(uv));
        let dd = s.derivatives(uv.0, uv.1, 1);
        let n = s.unit_normal(uv.0, uv.1, dd[1][0], dd[0][1]).normalized(0.5).unwrap_or(Vec3::new(0.0, 0.0, 1.0));
        let out = n.cross(tg).normalized(1e-300).unwrap_or_else(|| any_perp(n)) * side;
        out * a.cos() + n * a.sin()
    }, length)
}

/// Constant radius fillet between two surfaces. `side_a`/`side_b` (+1/-1) choose on which
/// side of each surface (along its normal) the ball rolls. Returns the fillet surface and
/// the contact polylines in (u, v) of a and b (for trimming).
#[allow(clippy::type_complexity)]
pub fn fillet(a: &NurbsSurface, b: &NurbsSurface, radius: f64, side_a: f64, side_b: f64) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>), Error> {
    fillet_tol(a, b, radius, side_a, side_b, FILLET_TOL_PER_RADIUS * radius)
}

/// [`fillet`] with an explicit fit tolerance along the fillet.
#[allow(clippy::type_complexity)]
pub fn fillet_tol(a: &NurbsSurface, b: &NurbsSurface, radius: f64, side_a: f64, side_b: f64, tol: f64) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>), Error> {
    fillet_spans(a, b, radius, side_a, side_b, tol, 1)
}

/// [`fillet_tol`] with a smallest number of spans along the fillet.
///
/// As Alias 2027 (flow control Auto, alias_check/FILLET_2027.md) the fillet runs out to the
/// surface edges: the inputs are extended by twice the radius, the ball rolls along the
/// extended surfaces, and the fillet is cut where its contact edges leave the original
/// surfaces; each end runs from the edge of one input to the edge of the other. When that
/// fails (the extension or the cut), the fillet ends where the ball's centre line ends.
#[allow(clippy::type_complexity)]
pub fn fillet_spans(a: &NurbsSurface, b: &NurbsSurface, radius: f64, side_a: f64, side_b: f64, tol: f64, min_spans: usize) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>), Error> {
    fillet_shaped(a, b, radius, side_a, side_b, tol, min_spans, &Section::Circular, None)
}

/// Corner angles (degrees) of [`G1_TANGENT_TABLE`].
const G1_TANGENT_ANGLES: [f64; 20] = [10.0, 15.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0, 80.0, 90.0, 100.0, 110.0, 120.0, 130.0, 140.0, 150.0, 160.0, 170.0, 175.0, 178.0];
/// Form factors of [`G1_TANGENT_TABLE`] (Alias clamps the form factor at 0.1 from below).
const G1_TANGENT_FORMS: [f64; 14] = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.25, 1.5, 1.75, 2.0];
/// Alias 2027.1's G1 Tangent section (p, q, r) per corner angle and form factor, read over the
/// Alias API from planar corners (2026-12-06, alias_check/FILLET_2027.md): the six Bezier CVs in
/// the oblique frame of the two tangent lines are (1, 0) (p, 0) (q, r) (r, q) (0, p) (0, 1).
#[rustfmt::skip]
const G1_TANGENT_TABLE: [[[f64; 3]; 14]; 20] = [
    [[0.8613995, 0.4464284, 0.3580117], [0.8803815, 0.4896846, 0.3370694], [0.8947905, 0.5225197, 0.3211724], [0.9061013, 0.5482948, 0.3086935], [0.9152162, 0.5690659, 0.2986373], [0.9227181, 0.5861612, 0.2903607], [0.9290003, 0.6004771, 0.2834296], [0.9343379, 0.6126406, 0.2775408], [0.9389292, 0.6231030, 0.2724754], [0.9429203, 0.6321980, 0.2680721], [0.9509363, 0.6504650, 0.2592282], [0.9569782, 0.6642331, 0.2525625], [0.9616951, 0.6749821, 0.2473584], [0.9654799, 0.6836070, 0.2431827]], // 10 deg
    [[0.8066150, 0.4056904, 0.3234383], [0.8315613, 0.4506093, 0.3073258], [0.8508069, 0.4852634, 0.2948954], [0.8661056, 0.5128104, 0.2850142], [0.8785585, 0.5352334, 0.2769710], [0.8888922, 0.5538404, 0.2702966], [0.8976051, 0.5695291, 0.2646691], [0.9050509, 0.5829362, 0.2598599], [0.9114872, 0.5945256, 0.2557028], [0.9171064, 0.6046435, 0.2520735], [0.9284604, 0.6250878, 0.2447401], [0.9370788, 0.6406062, 0.2391736], [0.9438439, 0.6527877, 0.2348041], [0.9492955, 0.6626040, 0.2312830]], // 15 deg
    [[0.7591080, 0.3708795, 0.2940249], [0.7884830, 0.4166063, 0.2816409], [0.8114725, 0.4523931, 0.2719488], [0.8299545, 0.4811634, 0.2641571], [0.8451363, 0.5047963, 0.2577566], [0.8578295, 0.5245552, 0.2524054], [0.8685995, 0.5413204, 0.2478649], [0.8778527, 0.5557244, 0.2439639], [0.8858884, 0.5682333, 0.2405762], [0.8929320, 0.5791979, 0.2376067], [0.9072455, 0.6014790, 0.2315723], [0.9181832, 0.6185053, 0.2269611], [0.9268135, 0.6319397, 0.2233227], [0.9337968, 0.6428103, 0.2203787]], // 20 deg
    [[0.6810919, 0.3149135, 0.2470339], [0.7161796, 0.3606634, 0.2398409], [0.7443116, 0.3973439, 0.2340738], [0.7673696, 0.4274087, 0.2293469], [0.7866129, 0.4524995, 0.2254020], [0.8029158, 0.4737564, 0.2220599], [0.8169044, 0.4919958, 0.2191922], [0.8290389, 0.5078176, 0.2167046], [0.8396649, 0.5216726, 0.2145263], [0.8490473, 0.5339060, 0.2126029], [0.8683124, 0.5590252, 0.2086535], [0.8832167, 0.5784585, 0.2055981], [0.8950903, 0.5939402, 0.2031640], [0.9047723, 0.6065642, 0.2011792]], // 30 deg
    [[0.6200802, 0.2723643, 0.2116048], [0.6582246, 0.3169832, 0.2076648], [0.6894085, 0.3534599, 0.2044438], [0.7153776, 0.3838368, 0.2017614], [0.7373392, 0.4095260, 0.1994929], [0.7561544, 0.4315348, 0.1975494], [0.7724542, 0.4506012, 0.1958658], [0.7867114, 0.4672783, 0.1943932], [0.7992874, 0.4819888, 0.1930942], [0.8104629, 0.4950612, 0.1919398], [0.8336224, 0.5221516, 0.1895476], [0.8517384, 0.5433425, 0.1876764], [0.8662966, 0.5603717, 0.1861726], [0.8782515, 0.5743557, 0.1849378]], // 40 deg
    [[0.5714382, 0.2393474, 0.1843307], [0.6110927, 0.2823336, 0.1824815], [0.6440304, 0.3180386, 0.1809455], [0.6718245, 0.3481678, 0.1796493], [0.6955927, 0.3739328, 0.1785409], [0.7161505, 0.3962178, 0.1775823], [0.7341073, 0.4156832, 0.1767449], [0.7499273, 0.4328324, 0.1760071], [0.7639705, 0.4480554, 0.1753522], [0.7765204, 0.4616596, 0.1747670], [0.8027413, 0.4900835, 0.1735442], [0.8234553, 0.5125378, 0.1725783], [0.8402324, 0.5307245, 0.1717959], [0.8540976, 0.5457545, 0.1711493]], // 50 deg
    [[0.5320838, 0.2133116, 0.1629845], [0.5723369, 0.2545011, 0.1625057], [0.6062128, 0.2891651, 0.1621028], [0.6351160, 0.3187406, 0.1617590], [0.6600664, 0.3442715, 0.1614623], [0.6818230, 0.3665342, 0.1612035], [0.7009622, 0.3861187, 0.1609758], [0.7179295, 0.4034807, 0.1607740], [0.7330747, 0.4189782, 0.1605939], [0.7466764, 0.4328964, 0.1604321], [0.7753014, 0.4621872, 0.1600916], [0.7981140, 0.4855305, 0.1598203], [0.8167214, 0.5045708, 0.1595990], [0.8321883, 0.5203975, 0.1594150]], // 60 deg
    [[0.4998957, 0.1925235, 0.1460605], [0.5402118, 0.2319282, 0.1464936], [0.5745126, 0.2654536, 0.1468621], [0.6040510, 0.2943243, 0.1471794], [0.6297543, 0.3194466, 0.1474555], [0.6523240, 0.3415060, 0.1476979], [0.6723001, 0.3610306, 0.1479125], [0.6901054, 0.3784334, 0.1481038], [0.7060756, 0.3940426, 0.1482753], [0.7204804, 0.4081218, 0.1484301], [0.7509896, 0.4379412, 0.1487578], [0.7754941, 0.4618918, 0.1490210], [0.7956078, 0.4815508, 0.1492371], [0.8124138, 0.4979769, 0.1494176]], // 70 deg
    [[0.4733716, 0.1757720, 0.1325120], [0.5134448, 0.2134949, 0.1335586], [0.5478506, 0.2458828, 0.1344571], [0.5777118, 0.2739927, 0.1352369], [0.6038732, 0.2986197, 0.1359201], [0.6269822, 0.3203733, 0.1365236], [0.6475436, 0.3397288, 0.1370606], [0.6659567, 0.3570619, 0.1375415], [0.6825414, 0.3726739, 0.1379746], [0.6975571, 0.3868090, 0.1383667], [0.7295391, 0.4169152, 0.1392020], [0.7554040, 0.4412631, 0.1398774], [0.7767537, 0.4613606, 0.1404350], [0.7946755, 0.4782313, 0.1409030]], // 80 deg
    [[0.4514231, 0.1621919, 0.1215946], [0.4910902, 0.1983805, 0.1230569], [0.5254075, 0.2296885, 0.1243220], [0.5553890, 0.2570409, 0.1254273], [0.5818075, 0.2811427, 0.1264013], [0.6052625, 0.3025409, 0.1272660], [0.6262262, 0.3216664, 0.1280388], [0.6450756, 0.3388628, 0.1287337], [0.6621151, 0.3544081, 0.1293619], [0.6775934, 0.3685291, 0.1299325], [0.7107225, 0.3987531, 0.1311538], [0.7376777, 0.4233445, 0.1321476], [0.7600376, 0.4437436, 0.1329719], [0.7788851, 0.4609384, 0.1336667]], // 90 deg
    [[0.4332471, 0.1511531, 0.1127687], [0.4724351, 0.1859748, 0.1145141], [0.5065544, 0.2162925, 0.1160338], [0.5365285, 0.2429269, 0.1173689], [0.5630696, 0.2665108, 0.1185511], [0.5867356, 0.2875399, 0.1196052], [0.6079696, 0.3064080, 0.1205510], [0.6271282, 0.3234319, 0.1214043], [0.6445015, 0.3388695, 0.1221781], [0.6603278, 0.3529325, 0.1228831], [0.6943462, 0.3831606, 0.1243983], [0.7221710, 0.4078851, 0.1256376], [0.7453525, 0.4284837, 0.1266701], [0.7649634, 0.4459096, 0.1275436]], // 100 deg
    [[0.4182422, 0.1421904, 0.1056379], [0.4569363, 0.1758189, 0.1075764], [0.4908041, 0.2052530, 0.1092731], [0.5206957, 0.2312313, 0.1107705], [0.5472723, 0.2543288, 0.1121020], [0.5710565, 0.2749993, 0.1132935], [0.5924665, 0.2936064, 0.1143661], [0.6118407, 0.3104443, 0.1153366], [0.6294565, 0.3257539, 0.1162191], [0.6455427, 0.3397343, 0.1170250], [0.6802461, 0.3698945, 0.1187636], [0.7087601, 0.3946757, 0.1201920], [0.7326051, 0.4153990, 0.1213866], [0.7528409, 0.4329857, 0.1224004]], // 110 deg
    [[0.4059540, 0.1349567, 0.0999078], [0.4441767, 0.1675652, 0.1019775], [0.4777780, 0.1962310, 0.1037971], [0.5075482, 0.2216286, 0.1054091], [0.5341073, 0.2442866, 0.1068473], [0.5579482, 0.2646258, 0.1081383], [0.5794679, 0.2829846, 0.1093036], [0.5989897, 0.2996390, 0.1103607], [0.6167794, 0.3148157, 0.1113241], [0.6330577, 0.3287030, 0.1122055], [0.6682841, 0.3587553, 0.1141131], [0.6973394, 0.3835429, 0.1156864], [0.7217147, 0.4043379, 0.1170064], [0.7424564, 0.4220331, 0.1181295]], // 120 deg
    [[0.3960380, 0.1291922, 0.0953585], [0.4338359, 0.1609496, 0.0975170], [0.4671814, 0.1889662, 0.0994214], [0.4968175, 0.2138661, 0.1011138], [0.5233305, 0.2361421, 0.1026279], [0.5471893, 0.2561881, 0.1039905], [0.5687736, 0.2743230, 0.1052231], [0.5883938, 0.2908077, 0.1063436], [0.6063063, 0.3058576, 0.1073666], [0.6227247, 0.3196523, 0.1083042], [0.6583453, 0.3495804, 0.1103384], [0.6878200, 0.3743447, 0.1120217], [0.7126129, 0.3951755, 0.1134376], [0.7337575, 0.4129410, 0.1146451]], // 130 deg
    [[0.3882334, 0.1247022, 0.0918262], [0.4256690, 0.1557726, 0.0940441], [0.4587872, 0.1832598, 0.0960063], [0.4882942, 0.2077497, 0.0977544], [0.5147501, 0.2297073, 0.0993219], [0.5386049, 0.2495060, 0.1007352], [0.5602242, 0.2674493, 0.1020160], [0.5799082, 0.2837864, 0.1031822], [0.5979055, 0.2987237, 0.1042485], [0.6144242, 0.3124337, 0.1052272], [0.6503360, 0.3422394, 0.1073548], [0.6801283, 0.3669661, 0.1091199], [0.7052424, 0.3878100, 0.1106078], [0.7267000, 0.4056192, 0.1118791]], // 140 deg
    [[0.3823457, 0.1213433, 0.0891904], [0.4194916, 0.1518855, 0.0914471], [0.4524231, 0.1789625, 0.0934477], [0.4818188, 0.2031323, 0.0952335], [0.5082192, 0.2248393, 0.0968373], [0.5320599, 0.2444416, 0.0982857], [0.5536960, 0.2622312, 0.0996001], [0.5734197, 0.2784485, 0.1007983], [0.5914739, 0.2932931, 0.1018951], [0.6080619, 0.3069321, 0.1029029], [0.6441815, 0.3366304, 0.1050972], [0.6742056, 0.3613169, 0.1069211], [0.6995570, 0.3821614, 0.1084613], [0.7212479, 0.3999961, 0.1097790]], // 150 deg
    [[0.3782343, 0.1190125, 0.0873648], [0.4151695, 0.1491808, 0.0896455], [0.4479627, 0.1759659, 0.0916704], [0.4772735, 0.1999066, 0.0934802], [0.5036286, 0.2214332, 0.0951076], [0.5274538, 0.2408933, 0.0965787], [0.5490965, 0.2585709, 0.0979151], [0.5688436, 0.2747000, 0.0991344], [0.5869336, 0.2894758, 0.1002514], [0.6035668, 0.3030615, 0.1012785], [0.6398251, 0.3326770, 0.1035173], [0.6700068, 0.3573290, 0.1053810], [0.6955213, 0.3781689, 0.1069564], [0.7173734, 0.3960175, 0.1083057]], // 160 deg
    [[0.3758041, 0.1176405, 0.0862916], [0.4126116, 0.1475859, 0.0885853], [0.4453199, 0.1741963, 0.0906235], [0.4745777, 0.1979995, 0.0924467], [0.5009035, 0.2194174, 0.0940872], [0.5247172, 0.2387914, 0.0955712], [0.5463619, 0.2564008, 0.0969200], [0.5661211, 0.2724762, 0.0981513], [0.5842308, 0.2872097, 0.0992798], [0.6008893, 0.3007625, 0.1003179], [0.6372271, 0.3303257, 0.1025823], [0.6675001, 0.3549549, 0.1044688], [0.6931098, 0.3757902, 0.1060646], [0.7150567, 0.3936454, 0.1074323]], // 170 deg
    [[0.3752007, 0.1173005, 0.0860259], [0.4119761, 0.1471904, 0.0883226], [0.4446630, 0.1737572, 0.0903641], [0.4739073, 0.1975260, 0.0921905], [0.5002257, 0.2189166, 0.0938342], [0.5240362, 0.2382691, 0.0953212], [0.5456812, 0.2558614, 0.0966731], [0.5654431, 0.2719232, 0.0979073], [0.5835575, 0.2866460, 0.0990386], [0.6002222, 0.3001904, 0.1000794], [0.6365794, 0.3297404, 0.1023500], [0.6668749, 0.3543636, 0.1042421], [0.6925081, 0.3751974, 0.1058430], [0.7144784, 0.3930541, 0.1072151]], // 175 deg
    [[0.3750319, 0.1172056, 0.0859517], [0.4117985, 0.1470799, 0.0882493], [0.4444794, 0.1736345, 0.0902916], [0.4737199, 0.1973936, 0.0921189], [0.5000361, 0.2187766, 0.0937635], [0.5238458, 0.2381230, 0.0952514], [0.5454908, 0.2557105, 0.0966041], [0.5652535, 0.2717686, 0.0978391], [0.5833692, 0.2864883, 0.0989712], [0.6000356, 0.3000305, 0.1000127], [0.6363981, 0.3295766, 0.1022851], [0.6667000, 0.3541982, 0.1041787], [0.6923397, 0.3750316, 0.1057810], [0.7143165, 0.3928886, 0.1071544]], // 178 deg
];

/// Local four-point Lagrange interpolation on a sorted grid (clamped to its ends).
fn lagrange4(xs: &[f64], x: f64, y: impl Fn(usize) -> f64) -> f64 {
    let n = xs.len();
    let x = x.clamp(xs[0], xs[n - 1]);
    let i = xs.iter().position(|&g| g >= x).unwrap_or(n - 1).max(1) - 1;
    let lo = i.saturating_sub(1).min(n - 4);
    let mut s = 0.0;
    for j in lo..lo + 4 {
        let mut w = y(j);
        for m in lo..lo + 4 {
            if m != j {
                w *= (x - xs[m]) / (xs[j] - xs[m]);
            }
        }
        s += w;
    }
    s
}

/// Unit section of Alias' "G1 Tangent" fillet for a form factor and the corner angle `theta`
/// (radians, between the two tangent lines), as six Bezier CVs in the oblique frame of the
/// tangent lines (corner at 0, contacts at (1, 0) and (0, 1)). Interpolated (cubic in angle and
/// form) in Alias' sections [`G1_TANGENT_TABLE`]: within 1e-4 of the contact distance of Alias'
/// CVs on a 5 degree x 0.05 grid; the radius of curvature in the middle is Alias' Center Radius.
pub fn g1_tangent_shape(form: f64, theta: f64) -> Vec<(f64, f64)> {
    let f = form.clamp(0.1, 2.0);
    let a = theta.to_degrees().clamp(10.0, 178.0);
    let at = |c: usize| lagrange4(&G1_TANGENT_ANGLES, a, |i| lagrange4(&G1_TANGENT_FORMS, f, |j| G1_TANGENT_TABLE[i][j][c]));
    let (p, q, r) = (at(0), at(1), at(2));
    vec![(1.0, 0.0), (p, 0.0), (q, r), (r, q), (0.0, p), (0.0, 1.0)]
}

/// Radius of curvature at the middle of a unit section drawn with the corner angle `theta`.
pub(crate) fn shape_mid_radius(shape: &[(f64, f64)], theta: f64) -> f64 {
    let (e1, e2) = (Vec3::new(1.0, 0.0, 0.0), Vec3::new(theta.cos(), theta.sin(), 0.0));
    let c = NurbsCurve::bezier(shape.iter().map(|&(x, y)| e1 * x + e2 * y).collect()).unwrap();
    let d = c.derivatives(0.5, 2);
    d[1].norm().powi(3) / d[1].cross(d[2]).norm().max(1e-300)
}

/// The ball touching `a` and `b` near the centre `c0` with radius `rho`: (centre, uv on a, uv on b),
/// each contact one radius from the centre along its surface's normal.
pub(crate) fn ball_at(a: &NurbsSurface, b: &NurbsSurface, c0: Vec3, rho: f64) -> Option<(Vec3, (f64, f64), (f64, f64))> {
    let (mut cc, mut ga, mut gb) = (c0, None, None);
    let (ca, cb) = (closed_directions(a), closed_directions(b));
    let mut step = f64::MAX;
    for _ in 0..100 {
        let qa = project_wrap(a, cc, ga, ca);
        let qb = project_wrap(b, cc, gb, cb);
        ga = Some(qa);
        gb = Some(qb);
        let (fa, fb) = (a.point(qa.0, qa.1), b.point(qb.0, qb.1));
        let (na, nb) = (unit_normal(a, qa.0, qa.1)?, unit_normal(b, qb.0, qb.1)?);
        let na = if (cc - fa).dot(na) < 0.0 { na * -1.0 } else { na };
        let nb = if (cc - fb).dot(nb) < 0.0 { nb * -1.0 } else { nb };
        let next = (fa + na * rho + fb + nb * rho) * 0.5;
        step = next.distance(cc);
        cc = next;
        if step < 1e-12 * rho.max(1.0) {
            break;
        }
    }
    // where the surfaces meet at a small angle these steps come to nothing long before the ball touches both (1.8 degrees off beside a sphere's top):
    // on along the two normals
    if step > 1e-10 * rho {
        let kept = (cc, ga, gb);
        for _ in 0..20 {
            let (qa, qb) = (project_wrap(a, cc, ga, ca), project_wrap(b, cc, gb, cb));
            (ga, gb) = (Some(qa), Some(qb));
            let (da, db) = (cc - a.point(qa.0, qa.1), cc - b.point(qb.0, qb.1));
            let (na, nb) = (unit_normal(a, qa.0, qa.1)?, unit_normal(b, qb.0, qb.1)?);
            let na = if da.dot(na) < 0.0 { na * -1.0 } else { na };
            let nb = if db.dot(nb) < 0.0 { nb * -1.0 } else { nb };
            let (g, ra, rb) = (na.dot(nb), rho - da.dot(na), rho - db.dot(nb));
            let det = 1.0 - g * g;
            if det < 1e-8 {
                break;
            }
            let by = na * ((ra - g * rb) / det) + nb * ((rb - g * ra) / det);
            if by.norm() > 0.5 * rho {
                break;
            }
            cc = cc + by;
            if by.norm() < 1e-12 * rho.max(1.0) {
                break;
            }
        }
        (ga, gb) = (Some(project_wrap(a, cc, ga, ca)), Some(project_wrap(b, cc, gb, cb)));
        // (over a border there is nothing to touch: as it was)
        let touches = |s: &NurbsSurface, q: Option<(f64, f64)>| q.is_some_and(|q| {
            let (p, n) = s.point_normal(q.0, q.1);
            ((cc - p).dot(n).abs() - rho).abs() < 1e-6 * rho && (cc - p).cross(n).norm() < 1e-4 * rho
        });
        if !touches(a, ga) || !touches(b, gb) {
            (cc, ga, gb) = kept;
        }
    }
    Some((cc, ga?, gb?))
}

/// The radius of curvature of a section at `s`.
fn section_radius(sec: &NurbsCurve, s: f64) -> f64 {
    let d = sec.derivatives(s, 2);
    d[1].norm().powi(3) / d[1].cross(d[2]).norm().max(1e-300)
}

/// The smallest radius of curvature in the middle part of a section.
fn section_mid_radius(sec: &NurbsCurve) -> f64 {
    let (mut x0, mut x1) = (0.3, 0.7);
    let g = 0.5 * (5f64.sqrt() - 1.0);
    for _ in 0..30 {
        let (p, q) = (x1 - g * (x1 - x0), x0 + g * (x1 - x0));
        if section_radius(sec, p) < section_radius(sec, q) {
            x1 = q;
        } else {
            x0 = p;
        }
    }
    section_radius(sec, 0.5 * (x0 + x1))
}

/// The Form Factor of a section whose Center Radius follows [`center_ball`] and [`center_form`]: G1 Tangent, G2 and G3 Curvature.
pub(crate) fn center_rule_form(section: &Section) -> Option<f64> {
    match section {
        Section::Curvature { form, m: 2 | 3, .. } | Section::G1Tangent { form } if *form > 0.0 => Some(*form),
        _ => None,
    }
}

/// Alias' Center Radius with G1 Tangent, G2 and G3 Curvature on curved inputs (2027.1, exact to 0.00002 mm on 29 G2 sections, 2026-12-23,
/// alias_check/FILLET_2027.md), first step: the ball of radius R = `target` / form has a section with some radius of curvature at
/// its middle (t = 0.5); the fillet's ball is R x `target` / that radius (on flat inputs that is already the answer). `c`, `f`, `uv`:
/// the ball of radius `r` = R, its contacts and their uv. Returns the fillet's ball radius.
fn center_ball(section: &Section, a: &NurbsSurface, b: &NurbsSurface, target: f64, c: Vec3, r: f64, f: (Vec3, Vec3), uv: ((f64, f64), (f64, f64))) -> Option<f64> {
    let sec = section_curve(section, a, b, c, r, f.0, f.1, uv.0, uv.1).ok()?;
    let ball = r * target / section_radius(&sec, 0.5);
    (ball.is_finite() && ball > 0.0).then_some(ball)
}

/// The second step of [`center_ball`]: with the contacts of the fillet's ball the Form Factor is changed (by a few per cent) until
/// the section's smallest radius of curvature is `target`. Returns the section with that form (the given one where none is found).
#[allow(clippy::too_many_arguments)]
fn center_form(section: &Section, a: &NurbsSurface, b: &NurbsSurface, target: f64, c: Vec3, r: f64, f: (Vec3, Vec3), uv: ((f64, f64), (f64, f64))) -> Section {
    let Some(form) = center_rule_form(section) else { return section.clone() };
    let with = |x: f64| match section {
        Section::Curvature { m, match_a, match_b, .. } => Section::Curvature { form: x, m: *m, match_a: *match_a, match_b: *match_b },
        _ => Section::G1Tangent { form: x },
    };
    let miss = |x: f64| section_curve(&with(x), a, b, c, r, f.0, f.1, uv.0, uv.1).ok().map(|s| section_mid_radius(&s) / target - 1.0);
    let (mut x0, mut x1) = (form, form * 1.02);
    let (Some(mut y0), Some(mut y1)) = (miss(x0), miss(x1)) else { return section.clone() };
    for _ in 0..30 {
        if y0.abs() < 1e-11 {
            return with(x0);
        }
        if (y1 - y0).abs() < 1e-300 {
            break;
        }
        let x = (x1 - y1 * (x1 - x0) / (y1 - y0)).clamp(0.5 * form, 2.0 * form);
        let Some(y) = miss(x) else { return section.clone() };
        (x0, y0, x1, y1) = if y.abs() < y0.abs() { (x, y, x0, y0) } else { (x0, y0, x, y) };
        if (x1 - x0).abs() < 1e-14 * form {
            break;
        }
    }
    if y0.abs() < 1e-6 { with(x0) } else { section.clone() }
}

/// How much (part of the given one) the Form Factors of [`center_form`] may differ along a fillet. Alias' recordings match up to 0.1 (0.18:
/// within 0.08 mm); in tighter corners, where the form runs up within a few degrees and leaves a kink, the former way
/// ([`ball_radius_for_center`]) holds the radius. One corner all along: any form (G3 Curvature: matched far beyond this).
const CENTER_FORM_SPREAD: f64 = 0.2;

/// The balls of a Center Radius fillet differ by more than this part along it: one ball per station.
pub(crate) const CENTER_VARIES: f64 = 2e-4;

/// [`center_ball`] and [`center_form`] for the one ball near the centre `c0`: (ball radius, the section with its form).
pub(crate) fn center_at(a: &NurbsSurface, b: &NurbsSurface, section: &Section, target: f64, c0: Vec3) -> Option<(f64, Section)> {
    let r = target / center_rule_form(section)?;
    let ball = |c0: Vec3, r: f64| ball_at(a, b, c0, r).map(|(c, pa, pb)| (c, (a.point(pa.0, pa.1), b.point(pb.0, pb.1)), (pa, pb)));
    let (c, f, uv) = ball(c0, r)?;
    let rho = center_ball(section, a, b, target, c, r, f, uv)?;
    let (c, f, uv) = ball(c, rho)?;
    Some((rho, center_form(section, a, b, target, c, rho, f, uv)))
}

/// Specify = Center Radius on curved inputs for the other sections (2026-12-06, alias_check/FILLET_2027.md): the
/// ball radius whose actual section (with the surfaces' curvature, as `section` takes it) has its smallest
/// radius of curvature `target` (in the middle part), for the ball near the centre `c0` (radius `rho0`, a first guess).
pub(crate) fn ball_radius_for_center(a: &NurbsSurface, b: &NurbsSurface, section: &Section, target: f64, c0: Vec3, rho0: f64) -> Option<f64> {
    // (Curvature-Arc: the ball of the G2 Curvature section it starts from; not compared with Alias)
    let base = match section {
        Section::CurvatureArc { form, .. } => Section::Curvature { form: *form, m: 2, match_a: true, match_b: true },
        other => other.clone(),
    };
    let section = &base;
    let mid_radius = |rho: f64| -> Option<f64> {
        let (c, pa, pb) = ball_at(a, b, c0, rho)?;
        let (fa, fb) = (a.point(pa.0, pa.1), b.point(pb.0, pb.1));
        let sec = section_curve(section, a, b, c, rho, fa, fb, pa, pb).ok()?;
        let r = |s: f64| {
            let d = sec.derivatives(s, 2);
            d[1].norm().powi(3) / d[1].cross(d[2]).norm().max(1e-300)
        };
        // the smallest radius of curvature in the middle part (Alias: 5.0000 at t 0.507 on a section
        // matching one curved surface, where t = 0.5 gives 5.0053)
        let (mut x0, mut x1) = (0.3, 0.7);
        let g = 0.5 * (5f64.sqrt() - 1.0);
        for _ in 0..60 {
            let (p, q) = (x1 - g * (x1 - x0), x0 + g * (x1 - x0));
            if r(p) < r(q) {
                x1 = q;
            } else {
                x0 = p;
            }
        }
        Some(r(0.5 * (x0 + x1)))
    };
    let (mut lo, mut hi) = (0.5 * rho0, 2.0 * rho0);
    if !(mid_radius(lo).is_some_and(|x| x < target) && mid_radius(hi).is_some_and(|x| x > target)) {
        // (in a tight corner a ball of half or twice the size has no section: by small steps from the first guess)
        let up = mid_radius(rho0)? < target;
        let step = if up { 1.05 } else { 1.0 / 1.05 };
        let mut last = rho0;
        loop {
            let next = last * step;
            if !(0.5 * rho0..=2.0 * rho0).contains(&next) {
                return None;
            }
            if (mid_radius(next)? < target) != up {
                (lo, hi) = if up { (last, next) } else { (next, last) };
                break;
            }
            last = next;
        }
    }
    for _ in 0..60 {
        let mid = (lo * hi).sqrt();
        if mid_radius(mid)? < target {
            lo = mid;
        } else {
            hi = mid;
        }
    }
    Some((lo * hi).sqrt())
}

/// [`fillet`] with Alias' Flow Control, between surfaces with trims (`loops`, uv; none: untrimmed).
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
pub fn fillet_flow(a: &NurbsSurface, b: &NurbsSurface, radius: f64, side_a: f64, side_b: f64, loops: [&Loops; 2], flows: &Flows) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>), Error> {
    fillet_shaped(a, b, radius, side_a, side_b, FILLET_TOL_PER_RADIUS * radius, 1, &Section::Circular, Some((loops, flows)))
}

/// Alias' default Surface Fillet section, "G1 Tangent": tangent to both surfaces, radius of
/// curvature `center_radius` in the middle of each section, shape set by `form` (Alias'
/// Form Factor, default 0.5). Runs out to the surface edges like [`fillet`].
#[allow(clippy::type_complexity)]
pub fn fillet_g1_tangent(a: &NurbsSurface, b: &NurbsSurface, center_radius: f64, form: f64, side_a: f64, side_b: f64) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>), Error> {
    fillet_g1_tangent_flow(a, b, center_radius, form, side_a, side_b, None)
}

/// [`fillet_g1_tangent`] with Flow Control, see [`fillet_flow`].
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
pub fn fillet_g1_tangent_flow(a: &NurbsSurface, b: &NurbsSurface, center_radius: f64, form: f64, side_a: f64, side_b: f64, ends: Option<Ends>) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>), Error> {
    // the corner angle in the middle, from a circular fillet of the same radius
    let (f0, _, _) = fillet_core(a, b, center_radius, side_a, side_b, FILLET_TOL_PER_RADIUS * center_radius, 1, &Section::Circular)?;
    let (u0, u1) = f0.domain_u();
    let (v0, v1) = f0.domain_v();
    // Alias' Center Radius rule at stations along: one ball where the corner stays the same, else one per station
    let section = Section::G1Tangent { form };
    let ball = |t: f64| {
        let v = v0 + (v1 - v0) * t;
        center_at(a, b, &section, center_radius, (f0.point(u0, v) + f0.point(u1, v)) * 0.5)
    };
    if let Some((rho, own)) = ball(0.5) {
        if [0.02, 0.25, 0.75, 0.98].iter().any(|&t| ball(t).is_some_and(|x| (x.0 / rho - 1.0).abs() > CENTER_VARIES)) {
            let r = fillet_variable_kind(a, b, &[(0.0, center_radius), (1.0, center_radius)], VariableKind::Center, &section, side_a, side_b, ends);
            if let Ok((f, ua, ub, _)) = r {
                return Ok((f, ua, ub));
            }
        }
        return fillet_shaped(a, b, rho, side_a, side_b, FILLET_TOL_PER_RADIUS * center_radius, 1, &own, ends);
    }
    let vm = 0.5 * (v0 + v1);
    let (pa, pm, pb) = (f0.point(u0, vm), f0.point(0.5 * (u0 + u1), vm), f0.point(u1, vm));
    let chord = pb.distance(pa);
    let sag = pm.distance((pa + pb) * 0.5);
    let phi = 4.0 * (2.0 * sag / chord.max(1e-300)).atan(); // turning angle of the section
    if !(phi > 1e-3 && phi < std::f64::consts::PI - 1e-3) {
        return Err(Error::Invalid("the surfaces meet almost tangentially: no G1 Tangent fillet".into()));
    }
    let theta = std::f64::consts::PI - phi; // corner angle between the tangent lines
    let shape = g1_tangent_shape(form, theta);
    let d = center_radius / shape_mid_radius(&shape, theta); // contact distance from the corner
    let rho = d / (phi / 2.0).tan(); // the ball that touches at that distance
    // each section takes Alias' shape for its own corner angle
    fillet_shaped(a, b, rho, side_a, side_b, FILLET_TOL_PER_RADIUS * center_radius, 1, &Section::G1Tangent { form }, ends)
}

/// The trims (uv loops) of both surfaces and the Flow Control of a fillet's ends; None: the ends of before v0.443.0
/// (each from edge to edge, in the plane of the two edges where there is one).
pub type Ends<'a> = ([&'a Loops; 2], &'a Flows);

fn faces<'a>(a: &'a NurbsSurface, b: &'a NurbsSurface, loops: [&'a Loops; 2]) -> (Face<'a>, Face<'a>) {
    (Face { s: a, loops: loops[0] }, Face { s: b, loops: loops[1] })
}

thread_local! {
    /// Whether the ball's own fit along ([`fillet_core_ex`]) takes more spans for the angle tolerance (see [`fillet_shaped`]).
    pub(crate) static SEEK_CORE: std::cell::Cell<bool> = const { std::cell::Cell::new(false) };
    /// Set where [`SPANS`] spans along did not bring a fit within its tolerance: only then is the ceiling lifted when it is built again.
    pub(crate) static SHORT: std::cell::Cell<bool> = const { std::cell::Cell::new(false) };
    /// The ball's own fit follows its sections as closely as they stand ([`finely`]).
    static FINE_CORE: std::cell::Cell<bool> = const { std::cell::Cell::new(false) };
    /// Set by [`fewest_spans`] and [`contact_normals`] when a fit misses the angle tolerance at the contacts.
    pub(crate) static MISSED: std::cell::Cell<bool> = const { std::cell::Cell::new(false) };
    /// The position tolerance the fillets are held to ([`within`]); infinite: none given.
    static LIMIT: std::cell::Cell<f64> = const { std::cell::Cell::new(f64::INFINITY) };
    /// Built once more with the inputs made only as long as the ball needs ([`nearer`], [`crate::fillet_flow::reach`]).
    pub(crate) static NEAR_REACH: std::cell::Cell<bool> = const { std::cell::Cell::new(false) };
    /// Built once more because the result missed its surfaces ([`closer`]): the share of the tolerance to aim at, 0 otherwise.
    static CLOSER: std::cell::Cell<f64> = const { std::cell::Cell::new(0.0) };
}

/// Sets a thread's value and puts the old one back at the end.
struct Held<T: Copy + 'static>(&'static std::thread::LocalKey<std::cell::Cell<T>>, T);

impl<T: Copy + 'static> Held<T> {
    fn new(key: &'static std::thread::LocalKey<std::cell::Cell<T>>, value: T) -> Self {
        Held(key, key.replace(value))
    }
}

impl<T: Copy + 'static> Drop for Held<T> {
    fn drop(&mut self) {
        self.0.set(self.1);
    }
}

/// Run `f` with a position tolerance: a fillet that comes out farther than `limit` from its surfaces (large radii: its own
/// tolerance goes with the radius) is built once more closer to its sections. Alias stays within 0.004 mm at a radius of 50 mm
/// (alias_check/FILLET_ACCURACY_2027.md). None: no such limit.
pub fn within<T>(limit: Option<f64>, f: impl FnOnce() -> T) -> T {
    let _held = Held::new(&LIMIT, limit.filter(|x| *x > 0.0).unwrap_or(f64::INFINITY));
    f()
}

/// Run `f` as [`closer`]'s second build aiming at this `share` of the tolerance (Build Theoretical, whose sections the add-on makes).
pub fn built_closer<T>(share: f64, f: impl FnOnce() -> T) -> T {
    let _held = Held::new(&CLOSER, share);
    f()
}

/// Whether this is the second build of [`closer`].
pub(crate) fn is_closer() -> bool {
    CLOSER.get() > 0.0
}

/// Whether the fits follow their sections as closely as those stand: the second build of [`closer`], or [`finely`] (Surface Type Strips).
pub(crate) fn is_fine() -> bool {
    is_closer() || FINE_CORE.get()
}

/// The tolerance of a fit: `tol`, in [`closer`]'s second build no more than half the limit, times its share.
pub(crate) fn close_tol(tol: f64) -> f64 {
    if is_closer() { tol.min(0.5 * LIMIT.get()) * CLOSER.get() } else { tol }
}

/// How often a miss (gap, angle in degrees) is over the tolerances.
fn over(miss: (f64, f64)) -> f64 {
    (miss.0 / LIMIT.get()).max(miss.1 / FILLET_ANGLE_TOL_DEG)
}

/// The fillet `first`, or where it misses its surfaces (`miss`: gap and angle in degrees at the contacts; over [`LIMIT`] or
/// [`FILLET_ANGLE_TOL_DEG`]) the one of `again`: the ball's centre line traced on true offsets and at even steps, more sections, up to
/// [`MORE_SPANS`] spans. Taken only when it is within both or misses by less than half as much (a kink of the inputs stays).
pub(crate) fn closer<R>(first: R, miss: &dyn Fn(&R) -> (f64, f64), again: &dyn Fn() -> Result<R, Error>) -> R {
    if is_closer() || FINE_CORE.get() {
        return first;
    }
    let over = |r: &R| over(miss(r));
    let was = over(&first);
    if was <= 1.0 {
        return first;
    }
    let mut best: Option<(R, f64)> = None;
    let mut before = f64::MAX;
    for share in [1.0, 0.5, 0.2, 0.05] {
        let got = { let _held = Held::new(&CLOSER, share); again() };
        let Ok(r) = got else { break };
        let x = over(&r);
        if best.as_ref().is_none_or(|b| x < b.1) {
            best = Some((r, x));
        }
        // (within, or a kink that no closer fit takes away)
        if x <= 1.0 || (x - before).abs() < 0.01 * x {
            break;
        }
        before = x;
    }
    match best {
        Some((r, x)) if x <= 1.0 || x < 0.5 * was => r,
        _ => first,
    }
}

/// The fillet `built`, or where it still misses its surfaces, perhaps only far out on an input carried on for Flow Control (a dome's rim, a tip), the one
/// of `again` with the inputs made no longer than the ball needs; taken as in [`closer`].
pub(crate) fn nearer<R>(built: R, miss: &dyn Fn(&R) -> (f64, f64), again: &dyn Fn() -> Result<R, Error>) -> R {
    if NEAR_REACH.get() || is_closer() || FINE_CORE.get() {
        return built;
    }
    let was = over(miss(&built));
    if was <= 1.0 {
        return built;
    }
    let _held = Held::new(&NEAR_REACH, true);
    let Ok(mut near) = again() else { return built };
    let mut now = over(miss(&near));
    if now > 1.0 && now < was {
        near = closer(near, miss, again);
        now = over(miss(&near));
    }
    if now <= 1.0 || now < 0.5 * was { near } else { built }
}

/// How far the long edges of the fillet `g` (u0 on one of `a`, u1 on one of `b`) lie from those surfaces: the largest gap and, with
/// `tangent`, the largest angle in degrees between the tangent planes. Between the stations of the fit too; points beyond the
/// surfaces' borders do not count. Where two surfaces meet the better one counts.
pub fn contact_miss(g: &NurbsSurface, a: &[&NurbsSurface], b: &[&NurbsSurface], tangent: bool, near: f64) -> (f64, f64) {
    let ((u0, u1), (v0, v1)) = (g.domain_u(), g.domain_v());
    let mut worst: (f64, f64) = (0.0, 0.0);
    let mut breaks: Vec<f64> = g.knots_v[g.degree_v..g.knots_v.len() - g.degree_v].to_vec();
    breaks.dedup_by(|x, y| (*x - *y).abs() < 1e-12 * (v1 - v0));
    let each = (24 / (breaks.len() - 1).max(1)).max(4);
    let vs: Vec<f64> = breaks.windows(2).flat_map(|w| (0..each).map(|k| w[0] + (w[1] - w[0]) * k as f64 / each as f64)).chain([v1]).collect();
    for (u, on) in [(u0, a), (u1, b)] {
        let closed: Vec<(bool, bool)> = on.iter().map(|s| closed_directions(s)).collect();
        for &v in &vs {
            let p = g.point(u, v);
            let hits: Vec<(f64, f64, f64)> = on.iter().map(|s| surface_closest(s, p)).collect();
            let Some(k) = (0..on.len()).min_by(|&x, &y| hits[x].2.total_cmp(&hits[y].2)) else { continue };
            let ((ua, ub), (va, vb)) = (on[k].domain_u(), on[k].domain_v());
            let h = hits[k];
            if !closed[k].0 && (h.0 == ua || h.0 == ub) || !closed[k].1 && (h.1 == va || h.1 == vb) {
                continue;
            }
            worst.0 = worst.0.max(h.2);
            let Some(n) = unit_normal(g, u, v).filter(|_| tangent) else { continue };
            let angle = (0..on.len())
                .filter(|&x| hits[x].2 <= h.2 + near)
                .filter_map(|x| unit_normal(on[x], hits[x].0, hits[x].1))
                .map(|m| { let w = n.angle_deg(m); w.min(180.0 - w) })
                .fold(f64::MAX, f64::min);
            if angle < f64::MAX {
                worst.1 = worst.1.max(angle);
            }
        }
    }
    worst
}

/// Spans along a fillet when none are asked for; [`MORE_SPANS`] where it is built once more because it missed the angle tolerance
/// (inside a tight bend, where the ball's centre line bends almost as tightly as the ball, 24 even spans left 1.5 deg).
const SPANS: usize = 24;
const MORE_SPANS: usize = 96;
/// Stations along the fillet in [`closer`]'s second build.
pub(crate) const CLOSE_COLS: usize = 361;

/// The number of spans to try after `n`: one more, above the usual number an eighth more.
pub(crate) fn more_spans(n: usize) -> usize {
    if n < SPANS { n + 1 } else { n + n / 8 }
}

/// The most spans along a fillet nobody asked a number for.
pub(crate) fn most_spans() -> usize {
    if is_closer() || SEEK_CORE.get() && SHORT.get() { MORE_SPANS } else { SPANS }
}

/// Run `f` with the ball's own fit ([`fillet_core_ex`]) not held to its few spans: a third of its stations, up to 160.
pub(crate) fn finely<T>(f: impl FnOnce() -> T) -> T {
    let was = FINE_CORE.replace(true);
    let out = f();
    FINE_CORE.set(was);
    out
}

/// [`fillet_spans`] with a [`Section`]. Where the result's normals at the contacts miss Alias' angle tolerance
/// ([`FILLET_ANGLE_TOL_DEG`]; seen at the start / end of a ring where a pipe leaves a pipe), it is built once more with the ball's
/// own fit taking more spans for it too; fillets that meet both tolerances come out as before. What still misses goes to [`closer`].
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
fn fillet_shaped(a: &NurbsSurface, b: &NurbsSurface, radius: f64, side_a: f64, side_b: f64, tol: f64, min_spans: usize, shape: &Section, ends: Option<Ends>) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>), Error> {
    SHORT.set(false);
    let mut first = fillet_shaped_once(a, b, radius, side_a, side_b, tol, min_spans, shape, ends);
    if first.is_ok() && MISSED.get() && !SEEK_CORE.get() {
        SEEK_CORE.set(true);
        let again = fillet_shaped_once(a, b, radius, side_a, side_b, tol, min_spans, shape, ends);
        SEEK_CORE.set(false);
        if again.is_ok() {
            first = again;
        }
    }
    let tangent = !matches!(shape, Section::Fixed(_));
    let miss = |f: &(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>)| contact_miss(&f.0, &[a], &[b], tangent, tol);
    let once = |tol: f64| fillet_shaped_once(a, b, radius, side_a, side_b, tol, min_spans, shape, ends);
    first.map(|f| closer(f, &miss, &|| once(close_tol(tol)))).map(|f| if ends.is_some() { nearer(f, &miss, &|| once(close_tol(tol))) } else { f })
}

#[allow(clippy::type_complexity, clippy::too_many_arguments)]
fn fillet_shaped_once(a: &NurbsSurface, b: &NurbsSurface, radius: f64, side_a: f64, side_b: f64, tol: f64, min_spans: usize, shape: &Section, ends: Option<Ends>) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>), Error> {
    if let Some((loops, flows)) = ends {
        let (fa, fb) = faces(a, b, loops);
        let on = |p: Vec3, q: Vec3| fa.holds(p) && fb.holds(q);
        let ball = |ae: &NurbsSurface, be: &NurbsSurface| fillet_core_ex(ae, be, radius, side_a, side_b, tol, 1, shape, 5, Some(&on)).ok().map(|r| r.0);
        if let Some(f) = reach(fa, fb, 2.0 * radius, flows, [true, true], &ball) {
            MISSED.set(false);
            return cut(&f, fa, fb, flows, tol, min_spans);
        }
    }
    if let (Ok(ae), Ok(be)) = (extend_open(a, 2.0 * radius), extend_open(b, 2.0 * radius)) {
        if let Ok((f, _, _)) = fillet_core_ex(&ae, &be, radius, side_a, side_b, tol, 1, shape, 5, Some(&|p, q| !outside(a, p) && !outside(b, q))) {
            MISSED.set(false);
            if let Some(r) = fillet_to_edges(&f, a, b, tol, min_spans) {
                return Ok(r);
            }
        }
    }
    MISSED.set(false);
    let on = |p: Vec3, q: Vec3| !outside(a, p) && !outside(b, q);
    fillet_core_ex(a, b, radius, side_a, side_b, tol, min_spans, shape, 5, if ends.is_some() { Some(&on) } else { None }).map(|r| (r.0, r.1, r.2))
}

/// Whether the ball's contacts on the first and the second surface lie on the surfaces the fillet is cut to.
pub(crate) type OnBoth<'a> = &'a dyn Fn(Vec3, Vec3) -> bool;

/// `s` made longer by `by` at its edges, so that the ball rolls to the ends of the fillet; a closed direction has no
/// ends (a pipe carried on over its seam gave a fillet that ran round it 1.1 times), nor has the tip of a cap closed all round (carried on over
/// it the surface lies on its own other side, and the contacts jumped between the two: fillets up to 22 degrees off, 2026-12-26) or of a
/// three-sided patch.
pub(crate) fn extend_open(s: &NurbsSurface, by: f64) -> Result<NurbsSurface, Error> {
    extend_by(s, [by; 4], by)
}

/// [`extend_open`] by its own length at each of the edges U0, U1, V0, V1; `plain`: see [`crate::ops::surface_extend_regular`].
pub(crate) fn extend_by(s: &NurbsSurface, by: [f64; 4], plain: f64) -> Result<NurbsSurface, Error> {
    let (cu, cv) = closed_directions(s);
    let mut e = s.clone();
    let tip = |along_u, first| crate::iges_read::pole_side(s, along_u, first);
    let still = [("U0", cu || tip(true, true)), ("U1", cu || tip(true, false)), ("V0", cv || tip(false, true)), ("V1", cv || tip(false, false))];
    for ((edge, closed), by) in still.into_iter().zip(by) {
        if !closed {
            e = crate::ops::surface_extend_regular(&e, edge, by, edge.ends_with('0'), plain)?;
        }
    }
    Ok(e)
}

/// The ball's centre line where it is a closed ring (a pipe on a plate; first and last point the same), turned so that
/// it starts in a good place: where the ball has left one of the original surfaces (`on`; the fillet is cut there), else
/// on the seam of `a` or `b` when the ring runs across it, so that the contact lines run from border to border. Returns
/// whether the line is a ring.
fn start_ring(centers: &mut Vec<Vec3>, a: &NurbsSurface, b: &NurbsSurface, on: Option<OnBoth>) -> bool {
    let len: f64 = centers.windows(2).map(|w| w[0].distance(w[1])).sum();
    if centers.len() < 9 || centers[0].distance(centers[centers.len() - 1]) > 1e-6 * len {
        return false;
    }
    // (the same point twice where the traced line closes: two stations with one parameter bend the fitted start)
    let end = centers[centers.len() - 1];
    centers.dedup_by(|y, x| y.distance(*x) <= 1e-6 * len);
    let last = centers.len() - 1;
    centers[last] = end;
    let n = centers.len();
    if n < 9 {
        return false;
    }
    let ring = &centers[..n - 1];
    let m = ring.len();
    let mut start = None;
    if let Some(on) = on {
        let out: Vec<bool> = ring.iter()
            .map(|&c| {
                let (p, q) = (surface_closest(a, c), surface_closest(b, c));
                !on(a.point(p.0, p.1), b.point(q.0, q.1))
            })
            .collect();
        // the middle of the longest run outside
        let mut best = (0, 0);
        for k in 0..m {
            if out[k] && (!out[(k + m - 1) % m] || k == 0) {
                let run = (0..m).take_while(|&j| out[(k + j) % m]).count();
                if run > best.0 {
                    best = (run, (k + run / 2) % m);
                }
            }
        }
        if best.0 > 0 {
            start = Some(best.1);
        }
    }
    for s in [a, b] {
        let closed = closed_directions(s);
        if start.is_some() || !(closed.0 || closed.1) {
            continue;
        }
        let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
        let at: Vec<(f64, f64)> = ring.iter()
            .map(|&c| { let (u, v, _) = surface_closest(s, c); ((u - u0) / (u1 - u0), (v - v0) / (v1 - v0)) })
            .collect();
        // the point nearest the seam, of the two on either side of a crossing
        let seam = |x: f64| x.min(1.0 - x);
        start = (0..m)
            .filter_map(|k| {
                let (p, q) = (at[k], at[(k + 1) % m]);
                let (x, y) = if closed.0 && (p.0 - q.0).abs() > 0.5 { (p.0, q.0) } else if closed.1 && (p.1 - q.1).abs() > 0.5 { (p.1, q.1) } else { return None };
                Some(if seam(x) <= seam(y) { (seam(x), k) } else { (seam(y), (k + 1) % m) })
            })
            .min_by(|x, y| x.0.total_cmp(&y.0))
            .map(|x| x.1);
    }
    centers.pop();
    centers.rotate_left(start.unwrap_or(0));
    centers.push(centers[0]);
    true
}

/// Is `p` beyond the boundary of `s` (its closest point lies on an edge of the domain)?
pub(crate) fn outside(s: &NurbsSurface, p: Vec3) -> bool {
    let (u0, u1) = s.domain_u();
    let (v0, v1) = s.domain_v();
    let (u, v) = project_uv(s, p, None);
    let eu = 1e-9 * (u1 - u0);
    let ev = 1e-9 * (v1 - v0);
    let on_edge = u <= u0 + eu || u >= u1 - eu || v <= v0 + ev || v >= v1 - ev;
    if on_edge && s.point(u, v).distance(p) > 1e-9 * (1.0 + p.norm()) {
        // on the seam of a closed surface there is no edge to be beyond
        let (cu, cv) = closed_directions(s);
        if cu || cv {
            let (u, v, _) = surface_closest(s, p);
            let on_edge = (!cu && (u <= u0 + eu || u >= u1 - eu)) || (!cv && (v <= v0 + ev || v >= v1 - ev));
            return on_edge && s.point(u, v).distance(p) > 1e-9 * (1.0 + p.norm());
        }
    }
    // a point on the edge itself is inside; beyond it the distance grows
    on_edge && s.point(u, v).distance(p) > 1e-9 * (1.0 + p.norm())
}

/// Unit direction of the boundary of `s` through `p` (a point on one of its natural edges).
pub(crate) fn edge_tangent(s: &NurbsSurface, p: Vec3) -> Option<Vec3> {
    let (u0, u1) = s.domain_u();
    let (v0, v1) = s.domain_v();
    let (u, v) = project_uv(s, p, None);
    let fu = ((u - u0).abs().min((u1 - u).abs())) / (u1 - u0);
    let fv = ((v - v0).abs().min((v1 - v).abs())) / (v1 - v0);
    if fu.min(fv) > 1e-6 {
        return None; // not on an edge
    }
    let (d, e) = if fu <= fv {
        let h = 1e-4 * (v1 - v0);
        (s.point(u, (v + h).min(v1)), s.point(u, (v - h).max(v0)))
    } else {
        let h = 1e-4 * (u1 - u0);
        (s.point((u + h).min(u1), v), s.point((u - h).max(u0), v))
    };
    (d - e).normalized(1e-300)
}

/// Normal of the plane through the contacts `pa`, `pb` that holds the two input edges' directions
/// `ea`, `eb` there (None when the edges do not lie nearly in one plane through both contacts).
fn end_plane_normal(pa: Vec3, pb: Vec3, ea: Vec3, eb: Vec3) -> Option<Vec3> {
    let d = pb - pa;
    let na = d.cross(ea).normalized(1e-12 * d.norm().max(1e-300))?;
    let mut nb = d.cross(eb).normalized(1e-12 * d.norm().max(1e-300))?;
    if na.dot(nb) < 0.0 {
        nb = nb * -1.0;
    }
    if na.dot(nb) < 0.98 {
        return None;
    }
    (na + nb).normalized(1e-300)
}

/// Cut a fillet built on extended inputs to the original surfaces `a` (at u0) and `b` (at u1).
#[allow(clippy::type_complexity)]
fn fillet_to_edges(f: &NurbsSurface, a: &NurbsSurface, b: &NurbsSurface, tol: f64, min_spans: usize) -> Option<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>)> {
    fillet_cut(f, a, b, tol, min_spans, None)
}

/// [`fillet_to_edges`]; `square`: both ends given instead, the same place (0 .. 1 along the fillet) in every row.
#[allow(clippy::type_complexity)]
fn fillet_cut(f: &NurbsSurface, a: &NurbsSurface, b: &NurbsSurface, tol: f64, min_spans: usize, square: Option<(f64, f64)>) -> Option<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>)> {
    let (u0, u1) = f.domain_u();
    let (v0, v1) = f.domain_v();
    let at = |u: f64, t: f64| f.point(u, v0 + (v1 - v0) * t);
    let out_a = |t: f64| outside(a, at(u0, t));
    let out_b = |t: f64| outside(b, at(u1, t));
    let n = 100;
    let ts: Vec<f64> = (0..=n).map(|k| k as f64 / n as f64).collect();
    // a station with both contacts on the original surfaces, nearest the middle
    let mid = (0..=n).filter(|&k| !out_a(ts[k]) && !out_b(ts[k])).min_by_key(|&k| (k as i64 - n as i64 / 2).abs())?;
    let cross = |out: &dyn Fn(f64) -> bool, upward: bool| -> f64 {
        let steps: Vec<usize> = if upward { (mid..=n).collect() } else { (0..=mid).rev().collect() };
        let mut last_in = ts[mid];
        for &k in &steps[1..] {
            if out(ts[k]) {
                let (mut lo, mut hi) = (last_in, ts[k]);
                for _ in 0..50 {
                    let m = 0.5 * (lo + hi);
                    if out(m) { hi = m } else { lo = m }
                }
                return lo;
            }
            last_in = ts[k];
        }
        if upward { 1.0 } else { 0.0 }
    };
    let (ta0, ta1) = (cross(&out_a, false), cross(&out_a, true));
    let (tb0, tb1) = (cross(&out_b, false), cross(&out_b, true));
    if !(ta1 > ta0 && tb1 > tb0) {
        return None;
    }
    // resample: row s runs from the start line (a's edge to b's edge) to the end line. As Alias 2027.1
    // (alias_check/FILLET_2027.md, curved test part) each end lies in the plane of the two input edges
    // there; where the edges are not (nearly) in one plane, the end runs straight in the fillet's
    // parameters from one contact to the other.
    let (rows, cols) = (21usize, if is_closer() { CLOSE_COLS } else { 121 });
    let ends = |ta: f64, tb: f64| -> Vec<f64> {
        let lin: Vec<f64> = (0..rows).map(|i| { let s = i as f64 / (rows - 1) as f64; ta * (1.0 - s) + tb * s }).collect();
        let (pa, pb) = (at(u0, ta), at(u1, tb));
        let n = match (edge_tangent(a, pa), edge_tangent(b, pb)) {
            (Some(ea), Some(eb)) => end_plane_normal(pa, pb, ea, eb),
            _ => None,
        };
        let Some(n) = n else { return lin };
        let h = |i: usize, t: f64| (at(u0 + (u1 - u0) * i as f64 / (rows - 1) as f64, t.clamp(0.0, 1.0)) - pa).dot(n);
        let span = 0.25 * (ta1 - ta0).min(tb1 - tb0).max(1e-6);
        lin.iter()
            .enumerate()
            .map(|(i, &tl)| {
                // the sign change of h nearest the straight end, refined by bisection
                let k = 64;
                let mut best: Option<(f64, f64, f64)> = None;
                for side in [-1.0, 1.0] {
                    let mut prev = tl;
                    let mut hp = h(i, prev);
                    if hp == 0.0 {
                        return tl;
                    }
                    for step in 1..=k {
                        let t = (tl + side * span * step as f64 / k as f64).clamp(0.0, 1.0);
                        let ht = h(i, t);
                        if hp * ht <= 0.0 {
                            let d = (t - tl).abs();
                            if best.is_none_or(|b| d < (b.1 - tl).abs()) {
                                best = Some((prev, t, hp));
                            }
                            break;
                        }
                        prev = t;
                        hp = ht;
                    }
                }
                let Some((mut lo, mut hi, hlo)) = best else { return tl };
                for _ in 0..50 {
                    let m = 0.5 * (lo + hi);
                    if h(i, m) * hlo > 0.0 { lo = m } else { hi = m }
                }
                0.5 * (lo + hi)
            })
            .collect()
    };
    // a ring (round a pipe) that lies on both surfaces all the way has no ends to cut
    let ring = [ta0, tb0, 1.0 - ta1, 1.0 - tb1].iter().all(|&x| x == 0.0)
        && [u0, 0.5 * (u0 + u1), u1].iter().all(|&u| at(u, 0.0).distance(at(u, 1.0)) < 1e-6 * at(u, 0.0).distance(at(u, 0.5)));
    let (starts, stops) = match square {
        _ if ring => (vec![0.0; rows], vec![1.0; rows]),
        Some((t0, t1)) => (vec![t0; rows], vec![t1; rows]),
        None => (ends(ta0, tb0), ends(ta1, tb1)),
    };
    let mut grid = Vec::with_capacity(rows * cols);
    for i in 0..rows {
        let s = i as f64 / (rows - 1) as f64;
        let (t0, t1) = (starts[i], stops[i]);
        for j in 0..cols {
            let w = j as f64 / (cols - 1) as f64;
            grid.push(at(u0 + (u1 - u0) * s, t0 + (t1 - t0) * w));
        }
    }
    let (du, dv) = (f.degree_u, f.degree_v);
    let su = f.knots_u.len() - 2 * du - 1;
    // contact polylines on the original surfaces, for trimming
    let poly = |s: &NurbsSurface, row: usize| -> Vec<(f64, f64)> {
        let mut guess = None;
        let closed = closed_directions(s);
        let mut line: Vec<(f64, f64)> = (0..cols)
            .map(|j| {
                let uv = project_wrap(s, grid[row * cols + j], guess, closed);
                guess = Some(uv);
                uv
            })
            .collect();
        seam_ends(s, &mut line, closed);
        line
    };
    let (line_a, line_b) = (poly(a, 0), poly(b, rows - 1));
    let own = |side: usize, j: usize| {
        let (u, w) = if side == 0 { (u0, 0) } else { (u1, rows - 1) };
        let t = starts[w] + (stops[w] - starts[w]) * j as f64 / (cols - 1) as f64;
        let d = f.derivatives(u, v0 + (v1 - v0) * t, 1);
        Some(d[1][0].cross(d[0][1]))
    };
    let normals = contact_normals(&grid, rows, cols, [(a, &line_a), (b, &line_b)], tol, &own);
    let g = fit_along(&grid, rows, cols, du, dv, su.max(1), min_spans, tol, &normals).ok()?;
    Some((g, line_a, line_b))
}

/// Section of a rolling-ball fillet, drawn between the ball's two contacts.
#[derive(Clone, Debug)]
pub enum Section {
    /// The ball's arc (G1 Circular).
    Circular,
    /// Fixed Bezier CVs in the oblique frame of the two tangent lines (e.g. G0 Chamfer).
    Fixed(Vec<(f64, f64)>),
    /// Alias' G1 Tangent section: [`g1_tangent_shape`] for each section's own corner angle.
    G1Tangent { form: f64 },
    /// Alias' G1 Tangent section under Construction Type Arc (Chord) / Build Theoretical, see [`arc_g1_shape`].
    ArcG1 { form: f64 },
    /// Alias' G1 Circular section under Construction Type Arc (Chord) / Build Theoretical, see [`arc_circular_shape`].
    ArcCircular,
    /// Alias' G2 (m = 2, degree 5) or G3 (m = 3, degree 7) Curvature section, see [`curvature_shape`];
    /// on curved surfaces the inner CVs leave the tangent lines so that the section is curvature
    /// (G2) or curvature-derivative (G3) continuous with each surface.
    /// `match_a` / `match_b`: whether the section takes that surface's curvature (Alias' Curvature
    /// Side 1 / Side 2 match only one); an unmatched side keeps its CVs on its tangent line.
    Curvature { form: f64, m: usize, match_a: bool, match_b: bool },
    /// Alias' Lead section: a cubic between the ball's contacts with its inner CVs on the tangent
    /// lines, whose middle radius of curvature is `knee` x the ball radius, see [`lead_shape`].
    Lead { knee: f64 },
    /// Alias' Curvature-Arc section: G2 with both surfaces and an arc in the middle (degree 5, 3 spans), see
    /// [`crate::fillet_sections::curvature_arc_section`].
    CurvatureArc { form: f64, range: f64 },
    /// Alias' Bias section (degree 7), see [`crate::fillet_sections::bias_shape`].
    Bias { bias: f64, knee: f64 },
    /// Explicit Control's V Degree `n` for a CIRCULAR, TANGENT or CURVATURE section, see
    /// [`crate::fillet_sections::degree_shape`]; `match_a` / `match_b` as in `Curvature`.
    Degree { kind: &'static str, n: usize, form: f64, match_a: bool, match_b: bool },
}

impl Section {
    /// Degree of the section (across the fillet).
    pub fn degree(&self) -> usize {
        match self {
            Section::Circular => 5,
            Section::Fixed(v) => v.len() - 1,
            Section::G1Tangent { .. } | Section::ArcG1 { .. } | Section::ArcCircular => 5,
            Section::Curvature { m, .. } => 2 * m + 1,
            Section::Lead { .. } => 3,
            Section::CurvatureArc { .. } => 5,
            Section::Bias { .. } => 7,
            Section::Degree { n, .. } => *n,
        }
    }

    /// Inner knots across (0 .. 1).
    pub fn knots_across(&self) -> &'static [f64] {
        if matches!(self, Section::CurvatureArc { .. }) { &[1.0 / 3.0, 2.0 / 3.0] } else { &[] }
    }

    /// Unit section in the oblique frame for the corner angle `theta` (None for circular; Curvature-Arc: the G2
    /// Curvature section it takes its contacts and middle radius from).
    pub fn shape(&self, theta: f64) -> Option<Vec<(f64, f64)>> {
        match self {
            Section::Circular => None,
            Section::Fixed(v) => Some(v.clone()),
            Section::G1Tangent { form } => Some(g1_tangent_shape(*form, theta)),
            Section::ArcG1 { form } => Some(arc_g1_shape(*form, theta)),
            Section::ArcCircular => Some(arc_circular_shape(theta)),
            Section::Curvature { form, m, .. } => Some(curvature_shape(*form, *m, theta)),
            Section::Lead { knee } => Some(lead_shape(*knee, theta)),
            Section::CurvatureArc { form, .. } => Some(curvature_shape(*form, 2, theta)),
            Section::Bias { bias, knee } => Some(crate::fillet_sections::bias_shape(*bias, *knee, theta)),
            Section::Degree { kind, n, form, .. } => Some(crate::fillet_sections::degree_shape(kind, *n, *form, theta)),
        }
    }
}

/// The circular section under Construction Type Arc (Chord) and Build Theoretical (Alias 2027.1, 2026-12-11,
/// alias_check/FILLET_THEO_2027.md) in the oblique frame of the tangent lines (corner at 0, contacts at (1, 0) and
/// (0, 1), angle `theta` between them): the cubic circle approximation (legs 4/3 tan(sweep / 4) r, sweep = pi -
/// theta, r = tan(theta / 2)) raised to degree 5. (Under Construction Type Radius the G1 Circular section is
/// [`fillet_arc`], a different quintic.)
pub fn arc_circular_shape(theta: f64) -> Vec<(f64, f64)> {
    let r = (0.5 * theta).tan();
    let l = 4.0 / 3.0 * (0.25 * (std::f64::consts::PI - theta)).tan() * r;
    let q = [(1.0, 0.0), (1.0 - l, 0.0), (0.0, 1.0 - l), (0.0, 1.0)];
    // degree elevation 3 -> 5: P_i = sum_j C(3, j) C(2, i - j) / C(5, i) Q_j
    let c = |n: usize, k: usize| -> f64 { (0..k).fold(1.0, |acc, i| acc * (n - i) as f64 / (i + 1) as f64) };
    (0..=5usize).map(|i| {
        let (mut x, mut y) = (0.0, 0.0);
        for (j, qj) in q.iter().enumerate() {
            if i >= j && i - j <= 2 {
                let w = c(3, j) * c(2, i - j) / c(5, i);
                x += w * qj.0;
                y += w * qj.1;
            }
        }
        (x, y)
    }).collect()
}

/// Alias' G1 Tangent section under Construction Type Arc (Chord) and Build Theoretical (Alias 2027.1 over the
/// MCP, 2026-12-11, alias_check/FILLET_THEO_2027.md: corners of 60, 90 and 120 degrees, Form Factor 0.3 .. 1.5, a
/// curved floor) as Bezier CVs in the oblique frame of the two tangent lines (corner at 0, contacts at (1, 0) and
/// (0, 1), angle `theta` between them): the CV polygon of [`arc_circular_shape`] keeps its edge directions, its
/// five arms become a x (1, (1 + form) / 2, form, (1 + form) / 2, 1), and `a` closes it from contact to contact.
/// (Under Construction Type Radius the G1 Tangent section is [`g1_tangent_shape`].)
pub fn arc_g1_shape(form: f64, theta: f64) -> Vec<(f64, f64)> {
    let (ct, st) = (theta.cos(), theta.sin().max(1e-12));
    let to_xy = |p: (f64, f64)| Vec3::new(p.0 + p.1 * ct, p.1 * st, 0.0);
    let circ: Vec<Vec3> = arc_circular_shape(theta).into_iter().map(to_xy).collect();
    let (e1, e2) = (circ[0], circ[5]);
    let fac = [1.0, 0.5 * (1.0 + form), form, 0.5 * (1.0 + form), 1.0];
    let dirs: Vec<Vec3> = (0..5).map(|i| (circ[i + 1] - circ[i]).normalized(1e-300).unwrap_or(e2 - e1)).collect();
    let sum = (0..5).fold(Vec3::new(0.0, 0.0, 0.0), |acc, i| acc + dirs[i] * fac[i]);
    let a = (e2 - e1).norm() / sum.norm().max(1e-300);
    let mut p = e1;
    let mut out = vec![(1.0, 0.0)];
    for i in 0..4 {
        p = p + dirs[i] * (a * fac[i]);
        let y = p.y / st; // p = x e1 + y e2
        out.push((p.x - y * ct, y));
    }
    out.push((0.0, 1.0));
    out
}

/// Alias' Lead section (measured over the Alias 2027.1 API, 2026-12-06, alias_check/FILLET_2027.md) as
/// Bezier CVs in the oblique frame of the two tangent lines (corner at 0, the ball's contacts at
/// (1, 0) and (0, 1), angle `theta` between the lines): a cubic (1, 0) (x, 0) (0, x) (0, 1) whose
/// radius of curvature in the middle is `knee` x the ball radius (in this frame the ball radius is
/// tan(theta / 2)); the Knee Ratio (0.5 .. 100, Alias' default 1) slides the inner CVs toward the
/// corner as it grows. Alias' Form Factor and Lead-in Factor do not change it on planar corners.
pub fn lead_shape(knee: f64, theta: f64) -> Vec<(f64, f64)> {
    let target = knee.clamp(0.5, 100.0) * (0.5 * theta).tan();
    let (c, s) = (theta.cos(), theta.sin());
    // middle radius of curvature of the cubic for the inner arm x (grows with x)
    let mid = |x: f64| {
        // P0 = e1, P1 = x e1, P2 = x e2, P3 = e2 with e1 = (1, 0), e2 = (c, s)
        let (p0, p1, p2, p3) = ((1.0, 0.0), (x, 0.0), (x * c, x * s), (c, s));
        let d1 = (0.75 * (p3.0 + p2.0 - p1.0 - p0.0), 0.75 * (p3.1 + p2.1 - p1.1 - p0.1));
        let d2 = (3.0 * (p3.0 - p2.0 - p1.0 + p0.0), 3.0 * (p3.1 - p2.1 - p1.1 + p0.1));
        let cr = (d1.0 * d2.1 - d1.1 * d2.0).abs().max(1e-300);
        (d1.0 * d1.0 + d1.1 * d1.1).powf(1.5) / cr
    };
    let (mut lo, mut hi) = (1e-9, 1.0 - 1e-9);
    for _ in 0..100 {
        let m = 0.5 * (lo + hi);
        if mid(m) < target {
            lo = m;
        } else {
            hi = m;
        }
    }
    let x = 0.5 * (lo + hi);
    vec![(1.0, 0.0), (x, 0.0), (0.0, x), (0.0, 1.0)]
}

/// Alias' G2 / G3 Curvature section (read from Alias' CVs on the Symmetric Fillet, 2026-11-12,
/// alias_check/SYMMETRIC_FILLET_2027.md) as Bezier CVs in the oblique frame of the two tangent
/// lines (corner at 0, contacts at (1, 0) and (0, 1), angle `theta` between the lines): `m` CVs
/// after each contact on its tangent line; the arms shrink linearly from the contact inward, from 1
/// to `form`, the last one being the arm across the corner between the two innermost CVs.
pub fn curvature_shape(form: f64, m: usize, theta: f64) -> Vec<(f64, f64)> {
    let fac: Vec<f64> = (0..=m).map(|i| 1.0 + (form - 1.0) * i as f64 / m as f64).collect();
    let g = (2.0 * (0.5 * theta).sin()).max(1e-9); // across arm per unit distance of the innermost CVs
    let a = 1.0 / (fac[..m].iter().sum::<f64>() + fac[m] / g);
    let mut xs = Vec::with_capacity(m);
    let mut acc = 0.0;
    for f in &fac[..m] {
        acc += f * a;
        xs.push(acc);
    }
    let mut out = vec![(1.0, 0.0)];
    out.extend(xs.iter().map(|&x| (1.0 - x, 0.0)));
    out.extend(xs.iter().rev().map(|&x| (0.0, 1.0 - x)));
    out.push((0.0, 1.0));
    out
}

/// Normal section of `s` at the point `p` = s(uv) in the plane of the tangent `t` and the normal
/// `n` (both unit): the coefficients (c2, c3) of y = c2 x^2 + c3 x^3 + ... (x along t, y along n).
pub(crate) fn normal_section(s: &NurbsSurface, p: Vec3, uv: (f64, f64), t: Vec3, n: Vec3, h: f64) -> (f64, f64) {
    let mut ata = [[0.0f64; 4]; 4];
    let mut aty = [0.0f64; 4];
    for k in [-4.0, -3.0, -2.0, -1.0, 1.0, 2.0, 3.0, 4.0] {
        let x = h * k / 4.0;
        let (u, v) = project_uv(s, p + t * x, Some(uv));
        let q = s.point(u, v) - p;
        let (xx, yy) = (q.dot(t), q.dot(n));
        let row = [xx, xx * xx, xx * xx * xx, xx * xx * xx * xx];
        for i in 0..4 {
            for j in 0..4 {
                ata[i][j] += row[i] * row[j];
            }
            aty[i] += row[i] * yy;
        }
    }
    // Gaussian elimination with partial pivoting
    let mut m = ata;
    let mut r = aty;
    for c in 0..4 {
        let piv = (c..4).max_by(|&i, &j| m[i][c].abs().total_cmp(&m[j][c].abs())).unwrap();
        m.swap(c, piv);
        r.swap(c, piv);
        if m[c][c].abs() < 1e-300 {
            return (0.0, 0.0);
        }
        for i in c + 1..4 {
            let f = m[i][c] / m[c][c];
            for j in c..4 {
                m[i][j] -= f * m[c][j];
            }
            r[i] -= f * r[c];
        }
    }
    let mut x = [0.0f64; 4];
    for c in (0..4).rev() {
        let mut acc = r[c];
        for j in c + 1..4 {
            acc -= m[c][j] * x[j];
        }
        x[c] = acc / m[c][c];
    }
    (x[1], x[2])
}

/// The CVs on one side of a curvature section (contact first, then the planar CVs on the tangent
/// line `t`) moved along `n` so that the section has the curvature (and with three inner CVs also
/// the curvature derivative) of the surface's normal section y = c2 x^2 + c3 x^3 there.
/// `deg` = the section's degree.
/// Alias' G2 Curvature section on curved surfaces (Symmetric Fillet 2026-12-05, Surface Fillet
/// 2026-12-06, alias_check/FILLET_2027.md: within 0.0001 mm): contacts `fa` / `fb`, unit tangents `ta` /
/// `tb` toward the corner of the tangent lines (`d` from each contact), `ka` / `kb` the surfaces'
/// curvature vectors along the section (zero: not matched, Alias' Curvature Side 1 / 2). The first arm
/// `arm` lies on the tangent line, the second (form-scaled) keeps its length while its end leaves the
/// line by 5/4 |k| arm^2 along k, and `arm` is solved so that the arm across the corner is
/// fac[2] x arm. Without curvature this is [`curvature_shape`] (m = 2).
fn curvature_section_g2(form: f64, fa: Vec3, fb: Vec3, ta: Vec3, tb: Vec3, d: f64, ka: Vec3, kb: Vec3) -> Result<NurbsCurve, Error> {
    let fac = [1.0, 1.0 + (form - 1.0) * 0.5, form];
    let legs = |arm: f64| {
        let leg = |p: Vec3, e: Vec3, k: Vec3| {
            let p1 = p + e * arm;
            let hv = k * (1.25 * arm * arm);
            let along = ((fac[1] * arm).powi(2) - hv.norm2()).max(0.0).sqrt();
            (p1, p1 + e * along + hv)
        };
        (leg(fa, ta, ka), leg(fb, tb, kb))
    };
    let gap = |arm: f64| {
        let ((_, a2), (_, b2)) = legs(arm);
        a2.distance(b2) - fac[2] * arm
    };
    let g = (ta - tb).norm().max(1e-12);
    let a0 = d / (fac[0] + fac[1] + fac[2] / g);
    let (mut lo, mut hi) = (0.25 * a0, a0);
    while gap(lo) < 0.0 && lo > 1e-9 * d {
        lo *= 0.5;
    }
    if gap(hi) > 0.0 {
        // (by small steps: with a small form the arms pass each other soon after, and the gap opens again)
        hi = lo;
        while gap(hi) > 0.0 && hi < 4.0 * d {
            lo = hi;
            hi *= 1.02;
        }
    }
    for _ in 0..100 {
        let mid = 0.5 * (lo + hi);
        if gap(mid) > 0.0 {
            lo = mid;
        } else {
            hi = mid;
        }
    }
    let ((a1, a2), (b1, b2)) = legs(0.5 * (lo + hi));
    NurbsCurve::bezier(vec![fa, a1, a2, b2, b1, fb])
}

/// Alias' G3 Curvature section on curved surfaces (2027.1, 2026-12-23, alias_check/FILLET_2027.md): as [`curvature_section_g2`]
/// with one more arm. The arms on each side are `arm`, then evenly stepped down to form x `arm` across the corner (1, f1, f2,
/// form), and keep their lengths; the second CV leaves the tangent line by 7/6 |k| arm^2, the third so that the section also has
/// the surface's change of curvature. `ca` / `cb`: the surfaces' normal sections y = c2 x^2 + c3 x^3 along `na` / `nb`.
#[allow(clippy::too_many_arguments)]
fn curvature_section_g3(form: f64, fa: Vec3, fb: Vec3, ta: Vec3, tb: Vec3, d: f64, na: Vec3, nb: Vec3, ca: (f64, f64), cb: (f64, f64)) -> Result<NurbsCurve, Error> {
    let f = [1.0 + (form - 1.0) / 3.0, 1.0 + (form - 1.0) * 2.0 / 3.0];
    let leg = |p: Vec3, e: Vec3, n: Vec3, (c2, c3): (f64, f64), arm: f64| {
        let along = |len: f64, off: f64| (len * len - off * off).max(0.0).sqrt();
        let y2 = 7.0 / 6.0 * 2.0 * c2 * arm * arm;
        let x2 = arm + along(f[0] * arm, y2);
        // (from the change of curvature along the length at the start of a curve of degree 7, 6 c3 on the surface's section)
        let y3 = 3.0 * y2 + 49.0 / 30.0 * arm.powi(3) * (6.0 * c3 + 108.0 / 49.0 * y2 * (x2 - 2.0 * arm) / arm.powi(4));
        let x3 = x2 + along(f[1] * arm, y3 - y2);
        [p + e * arm, p + e * x2 + n * y2, p + e * x3 + n * y3]
    };
    let gap = |arm: f64| leg(fa, ta, na, ca, arm)[2].distance(leg(fb, tb, nb, cb, arm)[2]) - form * arm;
    let a0 = d / (1.0 + f[0] + f[1] + form / (ta - tb).norm().max(1e-12));
    let mut lo = 0.25 * a0;
    while gap(lo) < 0.0 && lo > 1e-9 * d {
        lo *= 0.5;
    }
    let mut hi = lo;
    while gap(hi) > 0.0 && hi < 4.0 * d {
        lo = hi;
        hi *= 1.02;
    }
    for _ in 0..100 {
        let mid = 0.5 * (lo + hi);
        if gap(mid) > 0.0 {
            lo = mid;
        } else {
            hi = mid;
        }
    }
    let (p, q) = (leg(fa, ta, na, ca, 0.5 * (lo + hi)), leg(fb, tb, nb, cb, 0.5 * (lo + hi)));
    NurbsCurve::bezier(vec![fa, p[0], p[1], p[2], q[2], q[1], q[0], fb])
}

fn curvature_side(planar: &[Vec3], t: Vec3, n: Vec3, c2: f64, c3: f64, deg: usize) -> Vec<Vec3> {
    let p0 = planar[0];
    let nf = deg as f64;
    let x: Vec<f64> = planar.iter().map(|q| (*q - p0).dot(t)).collect();
    let mut out = planar.to_vec();
    if planar.len() < 3 {
        return out;
    }
    // Bezier end derivatives: B1 = n D1, B2 = n(n-1) D2, B3 = n(n-1)(n-2) D3 (forward
    // differences). The surface's section C(x) = x t + (c2 x^2 + c3 x^3) n, reparametrized with
    // x1 = lam, x2 = mu, x3 = nu: B1 = lam t, B2 = lam^2 C2 + mu t,
    // B3 = lam^3 C3 + 3 lam mu C2 + nu t (lam, mu, nu from the planar CVs).
    let lam = nf * x[1];
    let mu = nf * (nf - 1.0) * (x[2] - 2.0 * x[1]);
    let d2n = lam * lam * 2.0 * c2 / (nf * (nf - 1.0));
    out[2] = planar[2] + n * d2n;
    if planar.len() >= 4 && deg >= 3 {
        let d3n = (lam * lam * lam * 6.0 * c3 + 3.0 * lam * mu * 2.0 * c2) / (nf * (nf - 1.0) * (nf - 2.0));
        out[3] = planar[3] + n * (3.0 * d2n + d3n);
    }
    out
}

/// The rolling-ball fillet between `a` and `b`, ending where the ball's centre line ends.
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
fn fillet_core(a: &NurbsSurface, b: &NurbsSurface, radius: f64, side_a: f64, side_b: f64, tol: f64, min_spans: usize, section: &Section) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>), Error> {
    fillet_core_ex(a, b, radius, side_a, side_b, tol, min_spans, section, 5, None)
}

/// [`fillet_core`] with any [`Section`] and a degree along the fillet; `on`: whether contacts lie on the surfaces it is
/// cut to afterwards (where `a` and `b` are those made longer), see [`start_ring`].
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
pub(crate) fn fillet_core_ex(a: &NurbsSurface, b: &NurbsSurface, radius: f64, side_a: f64, side_b: f64, tol: f64, min_spans: usize, section: &Section, degree_along: usize, on: Option<OnBoth>) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>), Error> {
    let mut centers = ball_line(a, b, radius, side_a, side_b, on)?;
    start_ring(&mut centers, a, b, on);
    if on.is_some() {
        centers = touching(centers, a, b, radius, 2e-3, on)?;
    }
    if FINE_CORE.get() || is_closer() {
        return fillet_along(a, b, radius, &evenly(&centers, a, b, radius), tol, min_spans, section, degree_along);
    }
    let first = fillet_along(a, b, radius, &centers, tol, min_spans, section, degree_along);
    // more spans than the traced centres (some bunched together, some far apart) carry: again on even ones
    if first.as_ref().is_ok_and(|f| f.0.knots_v.len() > SPANS + 2 * f.0.degree_v + 1) {
        let again = even_line(a, b, radius, &centers, 3 * MORE_SPANS).and_then(|c| fillet_along(a, b, radius, &c, tol, min_spans.max(SPANS), section, degree_along));
        return again.or(first);
    }
    first
}

/// The run of `centers` whose ball touches both surfaces (made longer), the one with the most contacts on the surfaces the fillet is cut to (`on`);
/// `off`: how far a centre may be off, in radii. Far
/// out on a surface made longer there may be no such ball any more: the sections there met the surfaces at up to 12 degrees, and where the ball
/// only lay against a border a fillet came out that touches nothing (2026-12-26). As it was where every ball touches.
fn touching(centers: Vec<Vec3>, a: &NurbsSurface, b: &NurbsSurface, radius: f64, off: f64, on: Option<OnBoth>) -> Result<Vec<Vec3>, Error> {
    let closed = [closed_directions(a), closed_directions(b)];
    type Feet = [(f64, f64); 2];
    let good = |s: &NurbsSurface, c: Vec3, (u, v): (f64, f64)| {
        let (p, n) = s.point_normal(u, v);
        let d = c.distance(p);
        (d - radius).abs() <= off * radius && (c - p).dot(n).abs() > 0.999 * d
    };
    let nearest = |c: Vec3| -> Option<Feet> {
        let (qa, qb) = (surface_closest(a, c), surface_closest(b, c));
        let q = [(qa.0, qa.1), (qb.0, qb.1)];
        (good(a, c, q[0]) && good(b, c, q[1])).then_some(q)
    };
    // the feet of the next ball, beside those of its neighbour: a surface made longer may curl up to the ball from behind
    let beside = |c: Vec3, q: Feet| -> Option<Feet> {
        let q = [project_wrap(a, c, Some(q[0]), closed[0]), project_wrap(b, c, Some(q[1]), closed[1])];
        (good(a, c, q[0]) && good(b, c, q[1])).then_some(q)
    };
    let mut best: Option<(usize, usize, usize)> = None;
    let mut k = 0;
    while k < centers.len() {
        let Some(q) = nearest(centers[k]) else {
            k += 1;
            continue;
        };
        let mut run: std::collections::VecDeque<Feet> = [q].into();
        let (mut from, mut to) = (k, k + 1);
        while let Some(q) = centers.get(to).and_then(|&c| beside(c, *run.back()?)) {
            run.push_back(q);
            to += 1;
        }
        while let Some(q) = from.checked_sub(1).and_then(|f| beside(centers[f], *run.front()?)) {
            run.push_front(q);
            from -= 1;
        }
        k = to;
        if from == 0 && to == centers.len() {
            return Ok(centers);
        }
        // (it starts and ends at balls whose feet are the nearest points: from there it is followed again)
        let own = |k: usize, q: &Feet| nearest(centers[k]).is_some_and(|n| a.point(n[0].0, n[0].1).distance(a.point(q[0].0, q[0].1)).max(b.point(n[1].0, n[1].1).distance(b.point(q[1].0, q[1].1))) < 0.01 * radius);
        while run.front().is_some_and(|q| !own(from, q)) {
            run.pop_front();
            from += 1;
        }
        while run.back().is_some_and(|q| !own(to - 1, q)) {
            run.pop_back();
            to -= 1;
        }
        let held = run.iter().filter(|q| on.is_none_or(|on| on(a.point(q[0].0, q[0].1), b.point(q[1].0, q[1].1)))).count();
        if best.is_none_or(|b| (held, run.len()) > (b.0, b.2 - b.1)) {
            best = Some((held, from, to));
        }
    }
    match best {
        Some((held, from, to)) if held > 0 && to - from >= 4 => Ok(centers[from..to].to_vec()),
        _ => Err(Error::Invalid("the ball does not fit between the surfaces (try the other sides)".into())),
    }
}

/// The ball centres `centers` with about `n` even steps: those nearer to the one before than a third of a step left out, balls put
/// between those further apart. The ends stay.
fn even_line(a: &NurbsSurface, b: &NurbsSurface, radius: f64, centers: &[Vec3], n: usize) -> Result<Vec<Vec3>, Error> {
    let step = centers.windows(2).map(|w| w[0].distance(w[1])).sum::<f64>() / n as f64;
    let end = centers[centers.len() - 1];
    let mut kept = vec![centers[0]];
    for &c in &centers[1..centers.len() - 1] {
        if c.distance(kept[kept.len() - 1]) > step / 3.0 && c.distance(end) > step / 3.0 {
            kept.push(c);
        }
    }
    kept.push(end);
    let mut out = vec![kept[0]];
    for w in kept.windows(2) {
        let m = (w[0].distance(w[1]) / step).round().max(1.0) as usize;
        for k in 1..m {
            let c = w[0] + (w[1] - w[0]) * (k as f64 / m as f64);
            match ball_at(a, b, c, radius) {
                Some((x, _, _)) if x.distance(c) < 0.25 * radius => out.push(x),
                _ => return Err(Error::Invalid("no ball between two centres".into())),
            }
        }
        out.push(w[1]);
    }
    Ok(out)
}

/// The fillet through the sections at the ball centres `centers`, see [`fillet_core_ex`].
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
fn fillet_along(a: &NurbsSurface, b: &NurbsSurface, radius: f64, centers: &[Vec3], tol: f64, min_spans: usize, section: &Section, degree_along: usize) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>), Error> {
    let (ca, cb) = (closed_directions(a), closed_directions(b));
    let mut sections = Vec::new();
    let mut uva = Vec::new();
    let mut uvb = Vec::new();
    let (mut ga, mut gb) = (None, None);
    let mut proto: Option<NurbsCurve> = None;
    for c in centers {
        let pa = project_wrap(a, *c, ga, ca);
        let pb = project_wrap(b, *c, gb, cb);
        ga = Some(pa);
        gb = Some(pb);
        let (fa, fb) = (a.point(pa.0, pa.1), b.point(pb.0, pb.1));
        let sec = section_curve(section, a, b, *c, radius, fa, fb, pa, pb)?;
        uva.push(pa);
        uvb.push(pb);
        sections.push(sec.points.clone());
        proto = Some(sec);
    }
    seam_ends(a, &mut uva, ca);
    seam_ends(b, &mut uvb, cb);
    // chord-length stations along the spine; as in Alias, degree 5 along the fillet with the
    // fewest spans that keep the surface within `tol` of the exact ball sections
    let t = crate::ops::chord_params(centers);
    let proto = proto.unwrap();
    let deg = degree_along.clamp(1, 9).min(centers.len() - 1);
    let max_spans = (centers.len() - deg).clamp(1, most_spans());
    let samples: Vec<f64> = (0..=8).map(|i| i as f64 / 8.0).collect();
    // the inputs' normals at the contacts, where the section leaves them within the angle tolerance (not a G0 section)
    let tangent_to = |s: &NurbsSurface, uv: (f64, f64), d: Vec3| unit_normal(s, uv.0, uv.1).filter(|n| (90.0 - n.angle_deg(d)).abs() <= FILLET_ANGLE_TOL_DEG);
    let normals: Vec<[Option<Vec3>; 2]> = sections
        .iter()
        .enumerate()
        .map(|(k, sec)| {
            let m = sec.len() - 1;
            [tangent_to(a, uva[k], sec[1] - sec[0]), tangent_to(b, uvb[k], sec[m - 1] - sec[m])]
        })
        .collect();
    let turned = |s: &NurbsSurface| edge_angle(s, normals.iter().zip(&t).map(|(n, &v)| (v, *n)));
    let arcs = points_across(&sections, &proto, &samples)?;
    let fit = |spans: usize| -> Result<(NurbsSurface, f64), Error> {
        let s = loft_sections(&sections, None, &proto, &t, deg, spans)?;
        let mut dev: f64 = 0.0;
        for (arc, &v) in arcs.iter().zip(&t) {
            for (&u, &p) in samples.iter().zip(arc) {
                dev = dev.max(s.point(u, v).distance(p));
            }
        }
        Ok((s, dev))
    };
    if FINE_CORE.get() || is_closer() {
        let most = (centers.len() / 3).clamp(1, 160);
        let mut best: Option<(NurbsSurface, f64)> = None;
        for n in [6, 12, 24, 48, 96, 160] {
            let got = fit(n.min(most))?;
            if best.as_ref().is_none_or(|b| got.1 < b.1) {
                best = Some(got);
            }
            if n >= most || best.as_ref().is_some_and(|b| b.1 <= tol) {
                break;
            }
        }
        return Ok((best.unwrap().0, uva, uvb));
    }
    Ok((fewest_spans(min_spans.min(max_spans)..=max_spans, tol, fit, turned, SEEK_CORE.get())?, uva, uvb))
}

/// The ball's centre line at even stations (the traced ones lie closer in some places than in others, and a close fit would swing
/// between them): each on the chords of `centers`, then moved until the ball touches both surfaces there.
fn evenly(centers: &[Vec3], a: &NurbsSurface, b: &NurbsSurface, radius: f64) -> Vec<Vec3> {
    let mut run = vec![0.0];
    for w in centers.windows(2) {
        run.push(run[run.len() - 1] + w[0].distance(w[1]));
    }
    let (last, n) = (centers.len() - 1, (2 * centers.len()).clamp(241, 601));
    let mut k = 0;
    (0..n)
        .map(|m| {
            let x = run[last] * m as f64 / (n - 1) as f64;
            while k + 2 < run.len() && run[k + 1] < x {
                k += 1;
            }
            let f = ((x - run[k]) / (run[k + 1] - run[k]).max(1e-300)).clamp(0.0, 1.0);
            let c = centers[k] + (centers[k + 1] - centers[k]) * f;
            if m == 0 || m + 1 == n {
                return if m == 0 { centers[0] } else { centers[last] };
            }
            ball_at(a, b, c, radius).map(|r| r.0).filter(|r| r.distance(c) < 0.25 * radius).unwrap_or(c)
        })
        .collect()
}

/// The centre line of a ball of `radius` rolling on `a` and `b`: where their offsets meet, each centre then moved until it
/// lies one radius from both along their normals. The offsets are fits on uniform spans; on a surface with uneven spans (a
/// closed wall round a rim) they missed the true offset by up to the whole radius, so that no ball was found near the traced
/// centre and the sections met the surfaces at an angle (2026-12-22). Where a centre whose contacts count (`on`), or whose
/// ball's do, is off, the line is traced again on offsets within a tolerance; lines that were right come out as before.
fn ball_line(a: &NurbsSurface, b: &NurbsSurface, radius: f64, side_a: f64, side_b: f64, on: Option<OnBoth>) -> Result<Vec<Vec3>, Error> {
    let trace = |oa: &NurbsSurface, ob: &NurbsSurface| -> Result<(Vec<Vec3>, usize), Error> {
        let chains = intersect_surfaces(oa, ob, 40);
        // (the offsets run over 0 .. 1)
        let point = |s: &NurbsSurface, uv: (f64, f64)| {
            let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
            s.point(u0 + (u1 - u0) * uv.0, v0 + (v1 - v0) * uv.1)
        };
        // several centre lines (a pipe made longer comes out of the other side of the one it stands on): the one with the
        // most contacts on the surfaces the fillet is cut to
        let several = chains.len() > 1;
        let spine = chains.into_iter()
            .max_by_key(|c| (match on { Some(on) if several => c.iter().filter(|x| on(point(a, x.1), point(b, x.2))).count(), _ => 0 }, c.len()))
            .ok_or_else(|| Error::Invalid("the ball does not fit between the surfaces (try the other sides)".into()))?;
        let mut centers: Vec<Vec3> = spine.iter().map(|x| x.0).collect();
        if centers.len() < 4 {
            return Err(Error::Invalid("fillet spine too short".into()));
        }
        // the offset surfaces are approximations: move each centre until it lies one radius from both
        // surfaces along their normals (else the sections' tangent lines miss the surfaces' tangents on
        // curved inputs: 0.2 mm on a floor curved like the fillet, 2026-12-06)
        // (a ball over an edge touches nothing there: its nearest point on the edge is not a contact)
        let square = |s: &NurbsSurface, q: (f64, f64, f64), c: Vec3| {
            let (p, n) = s.point_normal(q.0, q.1);
            (c - p).dot(n).abs() > 0.999 * q.2
        };
        let counts = |c: Vec3| {
            let (qa, qb) = (surface_closest(a, c), surface_closest(b, c));
            square(a, qa, c) && square(b, qb, c) && on.is_none_or(|on| on(a.point(qa.0, qa.1), b.point(qb.0, qb.1)))
        };
        // (where the surfaces meet at a small angle a good centre moves far too)
        let astray = |c: Vec3| [a, b].iter().any(|s| (surface_closest(s, c).2 - radius).abs() > 0.02 * radius);
        let mut off = 0;
        for c in centers.iter_mut() {
            match ball_at(a, b, *c, radius) {
                Some((cc, _, _)) if cc.distance(*c) < 0.25 * radius => *c = cc,
                Some((cc, _, _)) if astray(*c) && (counts(cc) || counts(*c)) => off += 1,
                _ => {}
            }
        }
        Ok((centers, off))
    };
    let first = trace(&surface_offset(a, radius * side_a)?, &surface_offset(b, radius * side_b)?);
    if matches!(first, Ok((_, 0))) {
        return first.map(|x| x.0);
    }
    let again = surface_offset_tol(a, radius * side_a, 0.01 * radius).and_then(|oa| trace(&oa.0, &surface_offset_tol(b, radius * side_b, 0.01 * radius)?.0));
    match (first, again) {
        (Ok(x), Ok(y)) => Ok(if y.1 < x.1 { y.0 } else { x.0 }),
        (Err(_), Ok(y)) if y.1 == 0 => Ok(y.0),
        (x, _) => x.map(|x| x.0),
    }
}

/// One section of a rolling-ball fillet: ball centre `c`, radius `radius`, contacts `fa` on `a` (at
/// `pa`) and `fb` on `b` (at `pb`).
#[allow(clippy::too_many_arguments)]
fn section_curve(section: &Section, a: &NurbsSurface, b: &NurbsSurface, c: Vec3, radius: f64, fa: Vec3, fb: Vec3, pa: (f64, f64), pb: (f64, f64)) -> Result<NurbsCurve, Error> {
    let mid_dir = ((fa - c) + (fb - c)).normalized(1e-300).unwrap_or_else(|| any_perp((fb - fa).normalized(1e-300).unwrap_or(Vec3::new(1.0, 0.0, 0.0))));
    if matches!(section, Section::Circular) {
        return fillet_arc(fa, c + mid_dir * radius, fb);
    }
    let (ra, rb) = match ((fa - c).normalized(1e-300), (fb - c).normalized(1e-300)) {
        (Some(x), Some(y)) => (x, y),
        _ => return Err(Error::Invalid("degenerate fillet section".into())),
    };
    let half = 0.5 * ra.dot(rb).clamp(-1.0, 1.0).acos();
    if half < 1e-6 || half > std::f64::consts::FRAC_PI_2 - 1e-6 {
        return Err(Error::Invalid("degenerate fillet section".into()));
    }
    // corner of the two tangent lines: on the bisector, radius / cos(phi / 2) from the centre
    let k = c + mid_dir * (radius / half.cos());
    let d = radius * half.tan();
    section_at_corner(section, a, b, k, (d, d), std::f64::consts::PI - 2.0 * half, (fa, fb), (pa, pb), (-ra, -rb))
}

/// The section between the contacts `f` on `a` and `b` (at `uv`) whose tangent lines meet at `k` under the angle `theta`, the
/// contacts `d` from it, `n` the unit normals there toward the inside of the corner. Every section but Circular, which needs its
/// ball (Construction Type Radius); the two arms are the same there, under Build Theoretical they differ a little on curved inputs.
#[allow(clippy::too_many_arguments)]
fn section_at_corner(section: &Section, a: &NurbsSurface, b: &NurbsSurface, k: Vec3, d: (f64, f64), theta: f64, f: (Vec3, Vec3), uv: ((f64, f64), (f64, f64)), n: (Vec3, Vec3)) -> Result<NurbsCurve, Error> {
    let ((fa, fb), (pa, pb), (na, nb)) = (f, uv, n);
    let (e1, e2) = ((fa - k) / d.0, (fb - k) / d.1);
    let placed = || -> Result<Vec<Vec3>, Error> {
        let sh = section.shape(theta).ok_or_else(|| Error::Invalid("this section needs its ball".into()))?;
        Ok(sh.iter().map(|&(x, y)| k + e1 * (x * d.0) + e2 * (y * d.1)).collect())
    };
    let (form, m, match_a, match_b) = match section {
        Section::Curvature { form, m, match_a, match_b } => (*form, *m, *match_a, *match_b),
        Section::Degree { kind: "CURVATURE", form, match_a, match_b, .. } => (*form, 2, *match_a, *match_b),
        Section::CurvatureArc { form, .. } => (*form, 2, true, true),
        _ => return NurbsCurve::bezier(placed()?),
    };
    let (ta, tb) = (-e1, -e2); // from the contacts toward the corner
    let (a2, a3) = if match_a { normal_section(a, fa, pa, ta, na, 0.25 * d.0) } else { (0.0, 0.0) };
    let (b2, b3) = if match_b { normal_section(b, fb, pb, tb, nb, 0.25 * d.1) } else { (0.0, 0.0) };
    let (ka, kb) = (na * (2.0 * a2), nb * (2.0 * b2));
    if let Section::CurvatureArc { range, .. } = section {
        let base = curvature_section_g2(form, fa, fb, ta, tb, 0.5 * (d.0 + d.1), ka, kb)?;
        return crate::fillet_sections::curvature_arc_section(form, *range, fa, fb, ta, tb, d, ka, kb, &base);
    }
    if matches!(section, Section::Curvature { m: 2, .. }) {
        return curvature_section_g2(form, fa, fb, ta, tb, 0.5 * (d.0 + d.1), ka, kb);
    }
    if matches!(section, Section::Curvature { m: 3, .. }) {
        return curvature_section_g3(form, fa, fb, ta, tb, 0.5 * (d.0 + d.1), na, nb, (a2, a3), (b2, b3));
    }
    let cvs = placed()?;
    let deg = cvs.len() - 1;
    let side_a = curvature_side(&cvs[..=m], ta, na, a2, a3, deg);
    let rev: Vec<Vec3> = cvs.iter().rev().copied().collect();
    let side_b = curvature_side(&rev[..=m], tb, nb, b2, b3, deg);
    let mut out = cvs; // (a CV in the middle, degree 6, stays)
    out[..=m].copy_from_slice(&side_a);
    out[deg - m..].copy_from_slice(&side_b.into_iter().rev().collect::<Vec<_>>());
    NurbsCurve::bezier(out)
}

/// The section of Build Theoretical between the contacts `ca` on `a` and `cb` on `b` (at `pa`, `pb`), the tangent lines there
/// along `ta` / `tb` (unit, toward the corner) meeting at `k` (by least squares: they lie in one plane up to the surfaces' twist).
#[allow(clippy::too_many_arguments)]
pub fn section_between(section: &Section, a: &NurbsSurface, b: &NurbsSurface, k: Vec3, ca: Vec3, cb: Vec3, pa: (f64, f64), pb: (f64, f64)) -> Result<NurbsCurve, Error> {
    let bad = || Error::Invalid("degenerate fillet section".into());
    let (la, lb) = (ca - k, cb - k);
    let (ea, eb) = (la.normalized(1e-300).ok_or_else(bad)?, lb.normalized(1e-300).ok_or_else(bad)?);
    let cos = ea.dot(eb).clamp(-1.0, 1.0);
    // toward the inside of the corner, square to each tangent line
    let (na, nb) = ((eb - ea * cos).normalized(1e-9).ok_or_else(bad)?, (ea - eb * cos).normalized(1e-9).ok_or_else(bad)?);
    section_at_corner(section, a, b, k, (la.norm(), lb.norm()), cos.acos(), (ca, cb), (pa, pb), (na, nb))
}

/// Unit normal of `s` at (u, v) (d/du x d/dv, the side `surface_offset` uses).
pub(crate) fn unit_normal(s: &NurbsSurface, u: f64, v: f64) -> Option<Vec3> {
    s.point_normal(u, v).1.normalized(0.5)
}

/// The point on the three planes n_i . x = d_i (None when they are nearly parallel).
fn three_planes(n: [Vec3; 3], d: [f64; 3]) -> Option<Vec3> {
    let det = n[0].dot(n[1].cross(n[2]));
    if det.abs() < 1e-12 {
        return None;
    }
    Some((n[1].cross(n[2]) * d[0] + n[2].cross(n[0]) * d[1] + n[0].cross(n[1]) * d[2]) / det)
}

/// Variable radius fillet (Alias Surface Fillet, Variable mode, circular sections): the radius
/// changes linearly from `r0` where the fillet leaves the first edge of the inputs to `r1` at
/// the other end. The ball's centre line is found for the mean radius on the extended inputs,
/// then each centre is moved (in its normal plane of the centre line) until it lies at its own
/// radius from both surfaces; the fillet is cut to the edges like [`fillet`].
#[allow(clippy::type_complexity)]
pub fn fillet_variable(a: &NurbsSurface, b: &NurbsSurface, r0: f64, r1: f64, side_a: f64, side_b: f64) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>), Error> {
    fillet_variable_points(a, b, &[(0.0, r0), (1.0, r1)], side_a, side_b)
}

/// The radius law of a variable fillet through (position 0..1 along, radius) points, as Alias 2027.1's Variable Fillets
/// (and Tubular Offset's radius points; alias_check/FILLET_VARIABLE_2027.md, notes/m3_variable_law.md): one quintic per
/// stretch between the points, slope and curvature continuous at them, chosen for the least sum of the squared second
/// derivative at the middles of the quarters of every stretch (fifths when the law has two stretches; a stretch to an
/// inner end point counts). Slope 0 at a highest or lowest point, slope and curvature 0 at a point level with a
/// neighbour and at an end point inside 0 .. 1; the curvature at a highest or lowest point is
/// 20/3 (1 - a / 5) |rise| / length^2 of the steeper-curving one of its two stretches, a = the far point's slope (relative
/// to the stretch's rise / length) estimated as: 0 at a fixed point, 5/3 at an open end, else the harmonic mean of its two
/// rises per length. Two points: linear. Constant beyond the outer points (the fillet's cut ends can lie a little beyond them).
#[derive(Clone, Debug)]
pub struct RadiusLaw {
    u: Vec<f64>,
    f: Vec<f64>,
    /// Slopes, then curvatures at the points.
    y: Vec<f64>,
}

impl RadiusLaw {
    pub fn new(pts: &[(f64, f64)]) -> RadiusLaw {
        let mut p: Vec<(f64, f64)> = pts.to_vec();
        p.sort_by(|x, y| x.0.total_cmp(&y.0));
        let n = p.len();
        let u: Vec<f64> = p.iter().map(|q| q.0).collect();
        let f: Vec<f64> = p.iter().map(|q| q.1).collect();
        let mut y = vec![0.0; 2 * n];
        if n < 2 {
            return RadiusLaw { u, f, y };
        }
        let h: Vec<f64> = (0..n - 1).map(|k| (u[k + 1] - u[k]).max(1e-12)).collect();
        let rise: Vec<f64> = (0..n - 1).map(|k| f[k + 1] - f[k]).collect();
        if n == 2 {
            y[0] = rise[0] / h[0];
            y[1] = y[0];
            return RadiusLaw { u, f, y };
        }
        // fixed slopes / curvatures
        let mut fixed: Vec<Option<f64>> = vec![None; 2 * n];
        for i in 0..n {
            let level = if i == 0 { rise[0] == 0.0 } else if i == n - 1 { rise[n - 2] == 0.0 } else { rise[i - 1] * rise[i] == 0.0 };
            let inner_end = (i == 0 || i == n - 1) && u[i] > 0.0 && u[i] < 1.0;
            if level || inner_end {
                fixed[i] = Some(0.0);
                fixed[n + i] = Some(0.0);
            } else if i > 0 && i < n - 1 && rise[i - 1] * rise[i] < 0.0 {
                fixed[i] = Some(0.0);
            }
        }
        let estimate = |j: usize, fixed: &[Option<f64>]| -> f64 {
            if fixed[j].is_some() {
                0.0
            } else if j == 0 {
                5.0 / 3.0 * rise[0] / h[0]
            } else if j == n - 1 {
                5.0 / 3.0 * rise[n - 2] / h[n - 2]
            } else {
                let (a, b) = (rise[j - 1] / h[j - 1], rise[j] / h[j]);
                if a * b > 0.0 { 2.0 * a * b / (a + b) } else { 0.0 }
            }
        };
        for i in 1..n - 1 {
            if rise[i - 1] * rise[i] < 0.0 {
                let side = |j: usize, hh: f64, dd: f64| 20.0 / 3.0 * (1.0 - estimate(j, &fixed) * hh / dd / 5.0) * dd.abs() / (hh * hh);
                let bound = side(i - 1, h[i - 1], rise[i - 1]).min(side(i + 1, h[i], rise[i]));
                fixed[n + i] = Some(rise[i].signum() * bound);
            }
        }
        // least sum of squared second derivatives at the middles of quarters (fifths) of the stretches
        let stretches = (n - 1) + usize::from(u[0] > 0.0) + usize::from(u[n - 1] < 1.0);
        let parts = if stretches <= 2 { 5 } else { 4 };
        let m = 2 * n;
        let mut a = vec![vec![0.0; m]; m];
        let mut g = vec![0.0; m];
        for k in 0..n - 1 {
            let hk = h[k];
            for j in 0..parts {
                let t = (j as f64 + 0.5) / parts as f64;
                let (t2, t3) = (t * t, t * t * t);
                // f'' = sum of row . (m_k, c_k, m_k+1, c_k+1) + b
                let row = [(-36.0 * t + 96.0 * t2 - 60.0 * t3) / hk, 1.0 - 9.0 * t + 18.0 * t2 - 10.0 * t3, (-24.0 * t + 84.0 * t2 - 60.0 * t3) / hk, 3.0 * t - 12.0 * t2 + 10.0 * t3];
                let b = rise[k] * (60.0 * t - 180.0 * t2 + 120.0 * t3) / (hk * hk);
                let idx = [k, n + k, k + 1, n + k + 1];
                for (r, &ir) in idx.iter().enumerate() {
                    g[ir] += row[r] * b;
                    for (c, &ic) in idx.iter().enumerate() {
                        a[ir][ic] += row[r] * row[c];
                    }
                }
            }
        }
        let free: Vec<usize> = (0..m).filter(|&j| fixed[j].is_none()).collect();
        for j in 0..m {
            if let Some(v) = fixed[j] {
                y[j] = v;
            }
        }
        if !free.is_empty() {
            let nf = free.len();
            let mut sys = vec![vec![0.0; nf + 1]; nf];
            for (r, &ir) in free.iter().enumerate() {
                for (c, &ic) in free.iter().enumerate() {
                    sys[r][c] = a[ir][ic];
                }
                sys[r][nf] = -g[ir] - (0..m).filter_map(|j| fixed[j].map(|v| a[ir][j] * v)).sum::<f64>();
            }
            if let Some(sol) = solve_augmented(sys) {
                for (r, &ir) in free.iter().enumerate() {
                    y[ir] = sol[r];
                }
            }
        }
        RadiusLaw { u, f, y }
    }

    /// The radius at s (0 .. 1).
    pub fn at(&self, s: f64) -> f64 {
        let n = self.u.len();
        if n == 0 {
            return 0.0;
        }
        if n == 1 || s <= self.u[0] {
            return self.f[0];
        }
        if s >= self.u[n - 1] {
            return self.f[n - 1];
        }
        let k = (0..n - 1).find(|&k| s <= self.u[k + 1]).unwrap_or(n - 2);
        let h = (self.u[k + 1] - self.u[k]).max(1e-12);
        let t = ((s - self.u[k]) / h).clamp(0.0, 1.0);
        let (t2, t3) = (t * t, t * t * t);
        let (t4, t5) = (t3 * t, t3 * t2);
        let y = &self.y;
        self.f[k] + (self.f[k + 1] - self.f[k]) * (10.0 * t3 - 15.0 * t4 + 6.0 * t5) + h * y[k] * (t - 6.0 * t3 + 8.0 * t4 - 3.0 * t5)
            + h * y[k + 1] * (-4.0 * t3 + 7.0 * t4 - 3.0 * t5) + 0.5 * h * h * y[n + k] * (t2 - 3.0 * t3 + 3.0 * t4 - t5)
            + 0.5 * h * h * y[n + k + 1] * (t3 - 2.0 * t4 + t5)
    }
}

/// Gaussian elimination with partial pivoting of the augmented rows (None when singular).
fn solve_augmented(mut a: Vec<Vec<f64>>) -> Option<Vec<f64>> {
    let n = a.len();
    for c in 0..n {
        let p = (c..n).max_by(|&i, &j| a[i][c].abs().total_cmp(&a[j][c].abs()))?;
        if a[p][c].abs() < 1e-300 {
            return None;
        }
        a.swap(c, p);
        for r in c + 1..n {
            let q = a[r][c] / a[c][c];
            if q != 0.0 {
                for k in c..=n {
                    a[r][k] -= q * a[c][k];
                }
            }
        }
    }
    let mut x = vec![0.0; n];
    for r in (0..n).rev() {
        let s: f64 = (r + 1..n).map(|k| a[r][k] * x[k]).sum();
        x[r] = (a[r][n] - s) / a[r][r];
    }
    Some(x)
}

/// The radius at s of the law through `pts` ([`RadiusLaw`]; build it once where many stations are evaluated).
pub fn radius_law(pts: &[(f64, f64)], s: f64) -> f64 {
    RadiusLaw::new(pts).at(s)
}

/// The points (s, value) of something that runs round (s 0 and 1 are one place), carried on by three points beyond both ends.
fn wrapped(q: &[(f64, f64)]) -> Vec<(f64, f64)> {
    let n = q.len();
    let mut p = q.to_vec();
    let twice = p[n - 1].0 - p[0].0 > 1.0 - 1e-6; // (both ends are there: one point)
    if twice {
        let mean = 0.5 * (p[0].1 + p[n - 1].1);
        (p[0].1, p[n - 1].1) = (mean, mean);
    }
    let x = twice as usize;
    let before: Vec<_> = p[n - 3 - x..n - x].iter().map(|x| (x.0 - 1.0, x.1)).collect();
    let after: Vec<_> = p[x..3 + x].iter().map(|x| (x.0 + 1.0, x.1)).collect();
    [before, p, after].concat()
}

/// The cubic spline with continuous curvature through (s, value) points (no knot at the second and the last but one: with four or
/// more points), straight on beyond the outer ones: joins solver factors between stations (Surfcore's own, not Alias' radius law).
fn smooth_join(pts: &[(f64, f64)]) -> impl Fn(f64) -> f64 {
    let p = pts.to_vec();
    let n = p.len();
    // the second derivatives at the points
    let mut m = vec![0.0; n];
    if n >= 4 {
        let h = |k: usize| p[k + 1].0 - p[k].0;
        let mut a = vec![vec![0.0; n + 1]; n];
        (a[0][0], a[0][1], a[0][2]) = (h(1), -h(0) - h(1), h(0));
        (a[n - 1][n - 3], a[n - 1][n - 2], a[n - 1][n - 1]) = (h(n - 2), -h(n - 3) - h(n - 2), h(n - 3));
        for k in 1..n - 1 {
            (a[k][k - 1], a[k][k], a[k][k + 1]) = (h(k - 1), 2.0 * (h(k - 1) + h(k)), h(k));
            a[k][n] = 6.0 * ((p[k + 1].1 - p[k].1) / h(k) - (p[k].1 - p[k - 1].1) / h(k - 1));
        }
        m = solve_augmented(a).unwrap_or(m);
    }
    move |s: f64| {
        if n == 1 {
            return p[0].1;
        }
        // (beyond the ends with the slope there, so that there is no kink where the fillet is cut)
        if s < p[0].0 || s > p[n - 1].0 {
            let (k, e, o, side) = if s < p[0].0 { (0, 0, 1, -1.0) } else { (n - 2, n - 1, n - 2, 1.0) };
            let h = p[k + 1].0 - p[k].0;
            let slope = (p[k + 1].1 - p[k].1) / h + side * h / 6.0 * (2.0 * m[e] + m[o]);
            return (p[e].1 + slope * (s - p[e].0)).clamp(0.5 * p[e].1, 2.0 * p[e].1);
        }
        let k = (0..n - 1).find(|&k| s <= p[k + 1].0).unwrap_or(n - 2);
        let h = p[k + 1].0 - p[k].0;
        let (x, y) = ((p[k + 1].0 - s) / h, (s - p[k].0) / h);
        x * p[k].1 + y * p[k + 1].1 + h * h / 6.0 * ((x.powi(3) - x) * m[k] + (y.powi(3) - y) * m[k + 1])
    }
}

/// [`fillet_variable`] with radii at several positions along the fillet (0 = the start edge, 1 = the
/// end edge), joined smoothly ([`radius_law`]).
#[allow(clippy::type_complexity)]
pub fn fillet_variable_points(a: &NurbsSurface, b: &NurbsSurface, radii: &[(f64, f64)], side_a: f64, side_b: f64) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>), Error> {
    fillet_variable_flow(a, b, radii, side_a, side_b, None)
}

/// [`fillet_variable_points`] with Flow Control, see [`fillet_flow`].
#[allow(clippy::type_complexity)]
pub fn fillet_variable_flow(a: &NurbsSurface, b: &NurbsSurface, radii: &[(f64, f64)], side_a: f64, side_b: f64, ends: Option<Ends>) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>), Error> {
    fillet_variable_section(a, b, radii, &Section::Circular, side_a, side_b, ends)
}

/// [`fillet_variable_flow`] with any section drawn between the contacts of the ball of the radius there (Variable with
/// another Section Type than G1 Circular; plain geometry, not compared with Alias).
#[allow(clippy::type_complexity)]
pub fn fillet_variable_section(a: &NurbsSurface, b: &NurbsSurface, radii: &[(f64, f64)], section: &Section, side_a: f64, side_b: f64, ends: Option<Ends>) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>), Error> {
    let mut pts: Vec<(f64, f64)> = radii.to_vec();
    pts.sort_by(|x, y| x.0.partial_cmp(&y.0).unwrap_or(std::cmp::Ordering::Equal));
    if pts.is_empty() || pts.iter().any(|p| !(p.1 > 0.0)) {
        return Err(Error::Invalid("fillet radii must be positive".into()));
    }
    let rmin = pts.iter().map(|p| p.1).fold(f64::MAX, f64::min);
    let rmax = pts.iter().map(|p| p.1).fold(0.0, f64::max);
    let rl = RadiusLaw::new(&pts);
    let law = |s: f64, _na: Vec3, _nb: Vec3| rl.at(s);
    fillet_law(a, b, rmin, rmax, &law, section, side_a, side_b, 0.0, ends, None).map(|(f, ua, ub, _)| (f, ua, ub))
}

/// What the radius points of a variable fillet are (Alias' Variable Fillets under each Construction Type and Specify).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum VariableKind {
    /// The rolling ball's radius (Specify Radius; G1 Circular, Chamfer, Lead, Bias).
    Ball,
    /// The section's radius of curvature in its middle (Specify Center Radius), as [`fillet_g1_tangent`] and the sets'
    /// fillet turn it into the ball's radius, here at every station from its own corner angle.
    Center,
    /// The width (Construction Type Arc (Chord)), as [`FilletWidth`].
    Chord,
    Tangent,
    /// The length of Construction Type Build Theoretical (Chordal Length / Tangent Length), measured from the surfaces'
    /// intersection (the sets' fillet: [`law_strip`] with `theo`); the ball that places each station is Arc (Chord)'s.
    TheoChord,
    TheoTangent,
}

/// The ball radius law of a variable fillet of this kind through the points `pts` (sorted), and the radii of the ball for
/// the smallest and the largest point in a right-angled corner (the first estimate).
pub(crate) fn variable_law<'a>(pts: &'a [(f64, f64)], kind: VariableKind, section: &'a Section) -> (impl Fn(f64, Vec3, Vec3) -> f64 + 'a, (f64, f64)) {
    let rl = RadiusLaw::new(pts);
    let law = move |s: f64, na: Vec3, nb: Vec3| -> f64 {
        let x = rl.at(s);
        match kind {
            VariableKind::Ball => x,
            VariableKind::Chord | VariableKind::TheoChord => FilletWidth::Chord(x).radius(na, nb),
            VariableKind::Tangent | VariableKind::TheoTangent => FilletWidth::Tangent(x).radius(na, nb),
            VariableKind::Center => {
                // (as the sets' fillet: the contacts at d from the corner of the tangent lines, d from the section's middle radius)
                let phi = na.dot(nb).clamp(-1.0, 1.0).acos();
                if !(phi > 1e-3 && phi < std::f64::consts::PI - 1e-3) {
                    return x;
                }
                let theta = std::f64::consts::PI - phi;
                match section.shape(theta) {
                    Some(shape) => x / shape_mid_radius(&shape, theta) / (phi / 2.0).tan(),
                    None => x,
                }
            }
        }
    };
    let (z, xa) = (Vec3::new(0.0, 0.0, 1.0), Vec3::new(1.0, 0.0, 0.0));
    let vmin = pts.iter().map(|p| p.1).fold(f64::MAX, f64::min);
    let vmax = pts.iter().map(|p| p.1).fold(0.0, f64::max);
    let est = (vmin * law(0.0, z, xa) / radius_law(pts, 0.0).max(1e-300), vmax * law(0.0, z, xa) / radius_law(pts, 0.0).max(1e-300));
    (law, est)
}

/// Center Radius of a variable fillet on curved inputs: the ball radius at each station corrected as the constant fillet
/// corrects its one ball ([`ball_radius_for_center`]), so the section's own middle radius follows the points `pts`.
pub(crate) struct CenterFix<'a> {
    pub section: &'a Section,
    pub pts: &'a [(f64, f64)],
}

/// The factor (ball radius for the section's own middle radius / the planar rule's) along s, solved at up to 13 stations
/// spread over 0 .. 1 and joined by [`smooth_join`]; no point where the solve finds nothing.
fn center_factors(ae: &NurbsSurface, be: &NurbsSurface, fix: &CenterFix, sk: &[f64], moved: &[Vec3], radii: &[f64], inner: bool) -> Vec<(f64, f64)> {
    const M: usize = 12;
    let mut out: Vec<(f64, f64)> = Vec::with_capacity(M + 1);
    for m in 0..=M {
        let s = m as f64 / M as f64;
        // (inner: only stations between the ends, where the law runs on with its end slope beyond them and the points' law does not)
        let Some(k) = (0..sk.len()).filter(|&x| !inner || (-1e-9..=1.0 + 1e-9).contains(&sk[x])).min_by(|&x, &y| (sk[x] - s).abs().total_cmp(&(sk[y] - s).abs())) else { continue };
        if out.last().is_some_and(|p: &(f64, f64)| (p.0 - sk[k]).abs() < 1e-9) {
            continue;
        }
        let target = radius_law(fix.pts, sk[k]);
        if let Some(r) = ball_radius_for_center(ae, be, fix.section, target, moved[k], radii[k]) {
            out.push((sk[k], r / radii[k]));
        }
    }
    if out.is_empty() {
        out.push((0.0, 1.0));
    }
    out
}

fn sorted_radii(radii: &[(f64, f64)]) -> Result<Vec<(f64, f64)>, Error> {
    let mut pts: Vec<(f64, f64)> = radii.to_vec();
    pts.sort_by(|x, y| x.0.partial_cmp(&y.0).unwrap_or(std::cmp::Ordering::Equal));
    if pts.is_empty() || pts.iter().any(|p| !(p.1 > 0.0)) {
        return Err(Error::Invalid("fillet radii must be positive".into()));
    }
    Ok(pts)
}

/// [`fillet_variable_section`] whose points give the ball radius as `kind` says (Center Radius, Arc (Chord) widths: plain
/// geometry, compared with Alias for one value all along, alias_check/FILLET_VARIABLE_2027.md). `Ball` is [`fillet_variable_section`] itself. Returns also the smallest and the largest
/// ball radius.
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
pub fn fillet_variable_kind(a: &NurbsSurface, b: &NurbsSurface, radii: &[(f64, f64)], kind: VariableKind, section: &Section, side_a: f64, side_b: f64, ends: Option<Ends>) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>, (f64, f64)), Error> {
    let pts = sorted_radii(radii)?;
    if kind == VariableKind::Ball {
        let rmin = pts.iter().map(|p| p.1).fold(f64::MAX, f64::min);
        let rmax = pts.iter().map(|p| p.1).fold(0.0, f64::max);
        return fillet_variable_section(a, b, &pts, section, side_a, side_b, ends).map(|(f, ua, ub)| (f, ua, ub, (rmin, rmax)));
    }
    let (law, est) = variable_law(&pts, kind, section);
    // (Center Radius: on curved inputs the ball corrected per station as the constant fillet corrects its one ball)
    let fix = CenterFix { section, pts: &pts };
    let fix = if kind == VariableKind::Center { Some(&fix) } else { None };
    fillet_law_from(a, b, est, &law, section, side_a, side_b, 0.0, ends, fix)
}

/// [`fillet_variable_stations`] for the points of [`fillet_variable_kind`] (the radius is the ball's).
pub fn fillet_variable_stations_kind(a: &NurbsSurface, b: &NurbsSurface, radii: &[(f64, f64)], kind: VariableKind, section: &Section, side_a: f64, side_b: f64) -> Result<Vec<FilletStation>, Error> {
    if kind == VariableKind::Ball {
        return fillet_variable_stations(a, b, radii, side_a, side_b);
    }
    let pts = sorted_radii(radii)?;
    let (law, est) = variable_law(&pts, kind, section);
    let fix = CenterFix { section, pts: &pts };
    let st = law_stations(a, b, est.0, est.1, &law, side_a, side_b, if kind == VariableKind::Center { Some(&fix) } else { None })?;
    Ok(stations_between_ends(&st, None))
}

/// The stations of `st` from s 0 to 1. The ends lie between the centre line's samples: there a station is put in between the
/// two samples around the end (its radius `radius_at(s)` where given, else in between too), so that s 0 and 1 are stations.
fn stations_between_ends(st: &LawStations, radius_at: Option<&dyn Fn(f64) -> f64>) -> Vec<FilletStation> {
    let all: Vec<FilletStation> = (0..st.moved.len())
        .map(|k| ((st.t[k] - st.t0) / (st.t1 - st.t0), st.moved[k], st.contacts[k].0, st.contacts[k].1, st.radii[k]))
        .collect();
    let mut out: Vec<FilletStation> = all.iter().copied().filter(|x| x.0 >= -1e-9 && x.0 <= 1.0 + 1e-9).collect();
    if st.ring || out.is_empty() {
        return out;
    }
    let at = |p: &FilletStation, q: &FilletStation, s: f64| -> FilletStation {
        let w = (s - p.0) / (q.0 - p.0);
        let r = radius_at.map_or(p.4 + (q.4 - p.4) * w, |f| f(s));
        let c = p.1 + (q.1 - p.1) * w;
        // (the contacts one radius from the centre, along the directions in between)
        let on = |x: Vec3, y: Vec3| -> Vec3 {
            let d = (x - p.1) + ((y - q.1) - (x - p.1)) * w;
            let n = d.norm();
            if n > 0.0 { c + d * (r / n) } else { x + (y - x) * w }
        };
        (s, c, on(p.2, q.2), on(p.3, q.3), r)
    };
    if let Some(i) = all.iter().position(|x| x.0 >= -1e-9) {
        if all[i].0 > 1e-9 && i > 0 {
            out.insert(0, at(&all[i - 1], &all[i], 0.0));
        }
    }
    if let Some(i) = all.iter().rposition(|x| x.0 <= 1.0 + 1e-9) {
        if all[i].0 < 1.0 - 1e-9 && i + 1 < all.len() {
            out.push(at(&all[i], &all[i + 1], 1.0));
        }
    }
    out
}

/// The width of a fillet whose contact lines are given instead of its radius (Alias' Construction Type
/// Arc (Chord), Specify Chord Length or Tangent Length).
#[derive(Clone, Copy, Debug)]
pub enum FilletWidth {
    /// The straight distance between the two contact lines.
    Chord(f64),
    /// The distance from each contact line along the surface's tangent to the corner where the two
    /// tangent lines meet.
    Tangent(f64),
}

impl FilletWidth {
    /// The ball radius that gives this width where the (ball-side) unit normals are `na` and `nb`:
    /// the contacts lie r (nb - na) apart, and the tangent lines meet r tan(beta / 2) from them
    /// (beta the angle between the normals).
    pub fn radius(&self, na: Vec3, nb: Vec3) -> f64 {
        let dif = (nb - na).norm().max(1e-9);
        match *self {
            FilletWidth::Chord(c) => c / dif,
            FilletWidth::Tangent(t) => t * (nb + na).norm() / dif,
        }
    }

    fn value(&self) -> f64 {
        match *self {
            FilletWidth::Chord(x) | FilletWidth::Tangent(x) => x,
        }
    }
}

/// Fillet with fixed contact lines (Alias' Construction Type Arc (Chord)): at every station the ball's
/// radius is the one whose contacts lie `width` apart (Chord Length) or `width` from the corner of the
/// tangent lines (Tangent Length), so on a corner whose angle changes the radius changes and the
/// width stays. Any section is drawn between the contacts (circular: a symmetric arc). Cut to the
/// edges like [`fillet`]. Returns the fillet, the contact polylines (uv) and the smallest and largest radius.
#[allow(clippy::type_complexity)]
pub fn fillet_width(a: &NurbsSurface, b: &NurbsSurface, width: FilletWidth, section: &Section, side_a: f64, side_b: f64, tol: f64) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>, (f64, f64)), Error> {
    fillet_width_flow(a, b, width, section, side_a, side_b, tol, None)
}

/// [`fillet_width`] with Flow Control, see [`fillet_flow`].
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
pub fn fillet_width_flow(a: &NurbsSurface, b: &NurbsSurface, width: FilletWidth, section: &Section, side_a: f64, side_b: f64, tol: f64, ends: Option<Ends>) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>, (f64, f64)), Error> {
    let w = width.value();
    if !(w > 0.0) {
        return Err(Error::Invalid("the fillet width must be positive".into()));
    }
    let law = |_s: f64, na: Vec3, nb: Vec3| width.radius(na, nb);
    // the first guess: a right-angled corner; then the radii found there
    let est = match width {
        FilletWidth::Chord(c) => (c / 2f64.sqrt(), c / 2f64.sqrt()),
        FilletWidth::Tangent(t) => (t, t),
    };
    fillet_law_from(a, b, est, &law, section, side_a, side_b, tol, ends, None)
}

/// The ball stations of a fillet whose radius follows `law` (see [`fillet_law`]): the inputs extended, the
/// chord parameters of the spine, the part between the contacts' ends on the originals (t0 .. t1), and per
/// station the ball's centre, radius, contact points and their uv on the extended inputs.
struct LawStations {
    /// The centre line closes on itself (a fillet round a pipe).
    ring: bool,
    ae: NurbsSurface,
    be: NurbsSurface,
    t: Vec<f64>,
    t0: f64,
    t1: f64,
    moved: Vec<Vec3>,
    radii: Vec<f64>,
    contacts: Vec<(Vec3, Vec3)>,
    uvs: Vec<((f64, f64), (f64, f64))>,
    /// Per station the section with its own Form Factor ([`center_form`]); empty: the same section everywhere.
    sections: Vec<Section>,
}

#[allow(clippy::type_complexity, clippy::too_many_arguments)]
fn law_stations(a: &NurbsSurface, b: &NurbsSurface, rmin: f64, rmax: f64, law: &dyn Fn(f64, Vec3, Vec3) -> f64, side_a: f64, side_b: f64, fix: Option<&CenterFix>) -> Result<LawStations, Error> {
    let (ae, be) = match (extend_open(a, 2.0 * rmax), extend_open(b, 2.0 * rmax)) {
        (Ok(x), Ok(y)) => (x, y),
        _ => (a.clone(), b.clone()),
    };
    law_stations_on(a, b, ae, be, rmin, rmax, law, side_a, side_b, fix)
}

/// [`law_stations`] with the inputs made longer by the caller (`ae`, `be`).
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
fn law_stations_on(a: &NurbsSurface, b: &NurbsSurface, ae: NurbsSurface, be: NurbsSurface, rmin: f64, rmax: f64, law: &dyn Fn(f64, Vec3, Vec3) -> f64, side_a: f64, side_b: f64,
                   fix: Option<&CenterFix>) -> Result<LawStations, Error> {
    let rm = 0.5 * (rmin + rmax);
    let on = |p: Vec3, q: Vec3| !outside(a, p) && !outside(b, q);
    let mut centers: Vec<Vec3> = if is_closer() {
        ball_line(&ae, &be, rm, side_a, side_b, Some(&on))?
    } else {
        let spine = intersect_surfaces(&surface_offset(&ae, rm * side_a)?, &surface_offset(&be, rm * side_b)?, 40).into_iter().max_by_key(|c| c.len())
            .ok_or_else(|| Error::Invalid("the ball does not fit between the surfaces (try the other sides)".into()))?;
        spine.iter().map(|x| x.0).collect()
    };
    let ring = start_ring(&mut centers, &ae, &be, Some(&on));
    // (these lie on fitted offsets, each is moved onto its own radius below)
    let count = centers.len();
    centers = touching(centers.clone(), &ae, &be, rm, 0.1, Some(&on)).unwrap_or(centers);
    let ring = ring && centers.len() == count;
    if is_closer() {
        centers = evenly(&centers, &ae, &be, rm);
    }
    let (ca, cb) = (closed_directions(&ae), closed_directions(&be));
    let n = centers.len();
    if n < 6 {
        return Err(Error::Invalid("fillet spine too short".into()));
    }
    // where the mean-radius contacts lie on the original surfaces: s = 0 .. 1 between those ends
    let t = crate::ops::chord_params(&centers);
    let (mut ga, mut gb) = (None, None);
    let mut inside = Vec::with_capacity(n);
    let mut guesses = Vec::with_capacity(n);
    for c in &centers {
        let pa = project_wrap(&ae, *c, ga, ca);
        let pb = project_wrap(&be, *c, gb, cb);
        ga = Some(pa);
        gb = Some(pb);
        guesses.push((pa, pb));
        inside.push(!outside(a, ae.point(pa.0, pa.1)) && !outside(b, be.point(pb.0, pb.1)));
    }
    let first = inside.iter().position(|&x| x).ok_or_else(|| Error::Invalid("the fillet does not touch both surfaces".into()))?;
    let last = inside.iter().rposition(|&x| x).unwrap();
    // the ends between the samples of the centre line (the samples lie a few mm apart: counted from the samples, the law's 0 and
    // 1 fell up to one step inside the fillet's ends, which put the middle radius of a 5 -> 15 fillet 0.6 % off)
    let cross = |i: usize, o: usize| -> f64 {
        let (mut lo, mut hi) = (0.0, 1.0); // lo: inside, hi: outside, as fractions from sample i toward sample o
        for _ in 0..40 {
            let m = 0.5 * (lo + hi);
            let c = centers[i] + (centers[o] - centers[i]) * m;
            let pa = project_wrap(&ae, c, Some(guesses[i].0), ca);
            let pb = project_wrap(&be, c, Some(guesses[i].1), cb);
            if !outside(a, ae.point(pa.0, pa.1)) && !outside(b, be.point(pb.0, pb.1)) {
                lo = m;
            } else {
                hi = m;
            }
        }
        t[i] + (t[o] - t[i]) * lo
    };
    let t0 = if first > 0 && !ring { cross(first, first - 1) } else { t[first] };
    let t1 = if last + 1 < n && !ring { cross(last, last + 1) } else { t[last] };
    let (t0, t1) = (t0, t1.max(t0 + 1e-9));
    // move every centre onto its own radius; beyond the ends (on the inputs made longer, cut away afterwards) the law runs on
    // with its slope at the end, so that the surface through the sections has no kink right at its cut ends
    let sk: Vec<f64> = t.iter().map(|tk| (tk - t0) / (t1 - t0)).collect();
    let on = |s: f64, na: Vec3, nb: Vec3| -> f64 {
        const H: f64 = 1e-3;
        if ring || (0.0..=1.0).contains(&s) {
            return law(s, na, nb);
        }
        let (e, f) = if s < 0.0 { (0.0, H) } else { (1.0, 1.0 - H) };
        let (re, rf) = (law(e, na, nb), law(f, na, nb));
        (re + (s - e) * (re - rf) / (e - f)).clamp(0.5 * re, 2.0 * re)
    };
    let (moved, radii, contacts, uvs) = move_onto(&ae, &be, &centers, ring, &sk, &on, rmin, side_a, side_b, fix, true)?;
    let sections = center_sections(&ae, &be, fix, ring, &sk, &moved, &radii, &contacts, &uvs);
    Ok(LawStations { ring, ae, be, t, t0, t1, moved, radii, contacts, uvs, sections })
}

/// The Center Radius of the points `pts` at `s`, beyond the ends going on with the slope there.
fn center_size(pts: &[(f64, f64)], s: f64, ring: bool) -> f64 {
    const H: f64 = 1e-3;
    if ring || (0.0..=1.0).contains(&s) {
        return radius_law(pts, s);
    }
    let (e, f) = if s < 0.0 { (0.0, H) } else { (1.0, 1.0 - H) };
    let (re, rf) = (radius_law(pts, e), radius_law(pts, f));
    (re + (s - e) * (re - rf) / (e - f)).clamp(0.5 * re, 2.0 * re)
}

/// The sections of the stations with their own Form Factor where the Center Radius rule changes it, else none.
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
fn center_sections(ae: &NurbsSurface, be: &NurbsSurface, fix: Option<&CenterFix>, ring: bool, sk: &[f64], moved: &[Vec3], radii: &[f64], contacts: &[(Vec3, Vec3)], uvs: &[((f64, f64), (f64, f64))]) -> Vec<Section> {
    let Some(fix) = fix.filter(|f| center_rule_form(f.section).is_some()) else { return Vec::new() };
    (0..sk.len()).map(|k| center_form(fix.section, ae, be, center_size(fix.pts, sk[k], ring), moved[k], radii[k], contacts[k], uvs[k])).collect()
}

/// How near to the Center Radius (as a share of it) [`move_onto`]'s balls must come round a closed ring: where there is such a fillet they settle to 1e-8,
/// where there is none they stay over 1e-3.
const CENTER_SETTLED: f64 = 5e-4;

/// The ball centres `centers` (a centre line) each moved in its normal plane onto the ball of radius `law(sk[k], na, nb)` that
/// touches `ae` and `be`: (centres, radii, contacts, their uv). `inner`: Center Radius is corrected from the stations between s 0 and 1 only.
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
fn move_onto(ae: &NurbsSurface, be: &NurbsSurface, centers: &[Vec3], ring: bool, sk: &[f64], law: &dyn Fn(f64, Vec3, Vec3) -> f64, rmin: f64, side_a: f64, side_b: f64,
             fix: Option<&CenterFix>, inner: bool) -> Result<(Vec<Vec3>, Vec<f64>, Vec<(Vec3, Vec3)>, Vec<((f64, f64), (f64, f64))>), Error> {
    if let Some((fix, form)) = fix.and_then(|f| center_rule_form(f.section).map(|x| (f, x))) {
        // G1 Tangent, G2 and G3 Curvature: Alias' own rule, at every station by itself
        let size = |s: f64| center_size(fix.pts, s, ring);
        let one = move_once(ae, be, centers, ring, sk, &|s: f64, _: Vec3, _: Vec3| size(s) / form, rmin, side_a, side_b)?;
        let found: Vec<Option<f64>> = (0..sk.len())
            .map(|k| {
                let (c, r, f, uv) = (one.0[k], one.1[k], one.2[k], one.3[k]);
                // (beyond the ends a ball may have rolled off the inputs made longer)
                let on = (c.distance(f.0) - r).abs().max((c.distance(f.1) - r).abs()) < 1e-5 * r;
                if on { center_ball(fix.section, ae, be, size(sk[k]), c, r, f, uv).map(|x| x / r) } else { None }
            })
            .collect();
        let known: Vec<usize> = (0..sk.len()).filter(|&k| found[k].is_some()).collect();
        if !known.is_empty() {
            let factor = |k: usize| found[*known.iter().min_by_key(|&&x| x.abs_diff(k)).unwrap()].unwrap();
            let balls: Vec<f64> = (0..sk.len()).map(|k| one.1[k] * factor(k)).collect();
            let own = |s: f64, _: Vec3, _: Vec3| balls[sk.iter().position(|&x| x == s).unwrap_or(0)];
            let out = move_once(ae, be, centers, ring, sk, &own, rmin, side_a, side_b)?;
            let forms = center_sections(ae, be, Some(fix), ring, sk, &out.0, &out.1, &out.2, &out.3);
            let (lo, hi) = sk
                .iter()
                .zip(&forms)
                .filter(|(s, _)| (-1e-9..=1.0 + 1e-9).contains(*s))
                .filter_map(|(_, x)| center_rule_form(x))
                .fold((f64::MAX, 0f64), |(lo, hi), x| (lo.min(x), hi.max(x)));
            if hi - lo <= CENTER_FORM_SPREAD * form {
                return Ok(out);
            }
        }
    }
    let first = move_once(ae, be, centers, ring, sk, law, rmin, side_a, side_b)?;
    let Some(fix) = fix else { return Ok(first) };
    // Center Radius on curved inputs: the planar rule's balls, then every one scaled by its station's factor; the corner's angle
    // changes with the ball there, so the factors are found again for the balls they give
    let mut q = center_factors(ae, be, fix, sk, &first.0, &first.1, inner);
    let mut out = first;
    let mut settled = false;
    for _ in 0..8 {
        if q.iter().all(|p| (p.1 - 1.0).abs() < 1e-12) {
            settled = true;
            break;
        }
        // (round a pipe with the same radius at both ends: the factors go on over the seam)
        let whole = ring && q.len() >= 5 && (radius_law(fix.pts, 0.0) - radius_law(fix.pts, 1.0)).abs() < 1e-9 * rmin;
        let join = smooth_join(&if whole { wrapped(&q) } else { q.clone() });
        let fixed = |s: f64, na: Vec3, nb: Vec3| law(s, na, nb) * join(s);
        out = move_once(ae, be, centers, ring, sk, &fixed, rmin, side_a, side_b)?;
        let more = center_factors(ae, be, fix, sk, &out.0, &out.1, inner);
        let left = more.iter().map(|p| (p.1 - 1.0).abs()).fold(0.0, f64::max);
        settled = more.len() == q.len() && left < CENTER_SETTLED;
        if more.len() != q.len() || q.iter().zip(&more).any(|(x, y)| (x.0 - y.0).abs() > 1e-9) || left < 1e-6 {
            break;
        }
        q.iter_mut().zip(&more).for_each(|(x, y)| x.1 *= y.1);
    }
    // (round a pipe, near the largest Center Radius there is room for: the balls run away from station to station, and what came out folded or did not
    // close. Pipe R 20 out of a pipe R 50: right up to 4 mm, folds from 4.2 mm on; whether it was refused hung on the last digits, 2026-12-27)
    if ring && !settled {
        return Err(Error::Invalid("the ball does not fit between the surfaces with this Center Radius (try the other sides)".into()));
    }
    Ok(out)
}

#[allow(clippy::type_complexity, clippy::too_many_arguments)]
fn move_once(ae: &NurbsSurface, be: &NurbsSurface, centers: &[Vec3], ring: bool, sk: &[f64], law: &dyn Fn(f64, Vec3, Vec3) -> f64, rmin: f64, side_a: f64, side_b: f64)
             -> Result<(Vec<Vec3>, Vec<f64>, Vec<(Vec3, Vec3)>, Vec<((f64, f64), (f64, f64))>), Error> {
    let (ca, cb) = (closed_directions(ae), closed_directions(be));
    let n = centers.len();
    let (mut ga, mut gb) = (None, None);
    let mut moved = Vec::with_capacity(n);
    let mut radii = Vec::with_capacity(n);
    let mut contacts = Vec::with_capacity(n);
    let mut uvs = Vec::with_capacity(n);
    for k in 0..n {
        let sk = sk[k];
        let mut r = law(sk, Vec3::new(0.0, 0.0, 1.0), Vec3::new(1.0, 0.0, 0.0)).max(0.05 * rmin);
        let (after, before) = if ring && (k == 0 || k == n - 1) { (1, n - 2) } else { ((k + 1).min(n - 1), k.saturating_sub(1)) };
        let tan = (centers[after] - centers[before]).normalized(1e-300)
            .ok_or_else(|| Error::Invalid("degenerate fillet spine".into()))?;
        let mut c = centers[k];
        let (mut fa, mut fb) = (c, c);
        let (mut pa, mut pb) = ((0.0, 0.0), (0.0, 0.0));
        for _ in 0..60 {
            pa = project_wrap(ae, c, ga, ca);
            pb = project_wrap(be, c, gb, cb);
            ga = Some(pa);
            gb = Some(pb);
            fa = ae.point(pa.0, pa.1);
            fb = be.point(pb.0, pb.1);
            let (na, nb) = match (unit_normal(ae, pa.0, pa.1), unit_normal(be, pb.0, pb.1)) {
                (Some(x), Some(y)) => (x * side_a, y * side_b),
                _ => break,
            };
            r = law(sk, na, nb).max(0.05 * rmin);
            let next = match three_planes([na, nb, tan], [na.dot(fa) + r, nb.dot(fb) + r, tan.dot(centers[k])]) {
                Some(x) => x,
                None => break,
            };
            let step = next.distance(c);
            c = next;
            if step < 1e-12 * (1.0 + c.norm()) {
                break;
            }
        }
        moved.push(c);
        radii.push(r);
        contacts.push((fa, fb));
        uvs.push((pa, pb));
    }
    Ok((moved, radii, contacts, uvs))
}

/// A strip of a variable fillet along the ball centres `centers` of a constant ball (the sets' fillet with Variable: each centre
/// moved onto the ball of radius `law(sk[k])`, `sk` its position along the whole chain), with the sections of `section`. Returns
/// the surface and per station (centre, contact a, contact b, radius).
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
pub(crate) fn law_strip(ae: &NurbsSurface, be: &NurbsSurface, centers: &[Vec3], sk: &[f64], law: &dyn Fn(f64, Vec3, Vec3) -> f64, rmin: f64, section: &Section, side_a: f64, side_b: f64, tol: f64,
                        fix: Option<&CenterFix>, theo: Option<(bool, &[(f64, f64)])>) -> Result<(NurbsSurface, Vec<(Vec3, Vec3, Vec3, f64)>), Error> {
    if centers.len() < 6 || sk.len() != centers.len() {
        return Err(Error::Invalid("fillet spine too short".into()));
    }
    let ring = centers[0].distance(centers[centers.len() - 1]) < 1e-6 * rmin;
    let (moved, radii, mut contacts, mut uvs) = move_onto(ae, be, centers, ring, sk, law, rmin, side_a, side_b, fix, false)?;
    if let Some((tangent, pts)) = theo {
        // Build Theoretical: the ball only places the station; contacts and section measured from the surfaces' intersection
        let n = moved.len();
        let mut sections = Vec::with_capacity(n);
        let mut proto = None;
        for k in 0..n {
            let tan = (centers[(k + 1).min(n - 1)] - centers[k.saturating_sub(1)]).normalized(1e-300).ok_or_else(|| Error::Invalid("degenerate fillet spine".into()))?;
            let got = theo_station(ae, be, moved[k], tan, contacts[k], uvs[k], radius_law(pts, sk[k]), tangent, section, side_a, side_b, 1e-9 * (1.0 + moved[k].norm()));
            let sec = match got {
                Some((sec, ca, cb, pa, pb)) => {
                    contacts[k] = (ca, cb);
                    uvs[k] = (pa, pb);
                    sec
                }
                // (far beyond the ends, on the inputs carried on, where it is cut away: the ball's section)
                None if !(-0.02..=1.02).contains(&sk[k]) => section_curve(section, ae, be, moved[k], radii[k], contacts[k].0, contacts[k].1, uvs[k].0, uvs[k].1)?,
                None => return Err(Error::Invalid("Build Theoretical: the surfaces' intersection or the contacts were not found".into())),
            };
            sections.push(sec.points.clone());
            proto = Some(sec);
        }
        let stations = (0..n).map(|k| (moved[k], contacts[k].0, contacts[k].1, radii[k])).collect();
        let f = loft_within(&sections, &proto.unwrap(), &moved, tol)?;
        return Ok((f, stations));
    }
    let stations = (0..moved.len()).map(|k| (moved[k], contacts[k].0, contacts[k].1, radii[k])).collect();
    let t = crate::ops::chord_params(&moved);
    // (the part that must stay: the stations of this strip between the chain's ends)
    let ins: Vec<usize> = (0..sk.len()).filter(|&k| (-1e-9..=1.0 + 1e-9).contains(&sk[k])).collect();
    let (t0, t1) = match (ins.first(), ins.last()) {
        (Some(&x), Some(&y)) => (t[x], t[y]),
        _ => (0.0, 1.0),
    };
    let sections = center_sections(ae, be, fix, ring, sk, &moved, &radii, &contacts, &uvs);
    let st = LawStations { ring, ae: ae.clone(), be: be.clone(), t, t0, t1, moved, radii, contacts, uvs, sections };
    let (f, _) = law_surface(&st, section, tol)?;
    Ok((f, stations))
}

/// One station of a variable fillet for its radius manipulators: (s = 0 .. 1 along the fillet as its radius
/// law counts it, ball centre, contact on the first surface, contact on the second, radius).
pub type FilletStation = (f64, Vec3, Vec3, Vec3, f64);

/// The stations of [`fillet_variable_points`] between its ends (s from 0 to 1), without building the
/// fillet: where the radius points lie along it, and its sections (Alias' Variable Fillets manipulators).
pub fn fillet_variable_stations(a: &NurbsSurface, b: &NurbsSurface, radii: &[(f64, f64)], side_a: f64, side_b: f64) -> Result<Vec<FilletStation>, Error> {
    let mut pts: Vec<(f64, f64)> = radii.to_vec();
    pts.sort_by(|x, y| x.0.partial_cmp(&y.0).unwrap_or(std::cmp::Ordering::Equal));
    if pts.is_empty() || pts.iter().any(|p| !(p.1 > 0.0)) {
        return Err(Error::Invalid("fillet radii must be positive".into()));
    }
    let rmin = pts.iter().map(|p| p.1).fold(f64::MAX, f64::min);
    let rmax = pts.iter().map(|p| p.1).fold(0.0, f64::max);
    let rl = RadiusLaw::new(&pts);
    let law = |s: f64, _na: Vec3, _nb: Vec3| rl.at(s);
    let st = law_stations(a, b, rmin, rmax, &law, side_a, side_b, None)?;
    Ok(stations_between_ends(&st, Some(&|s: f64| rl.at(s))))
}

/// The fillet whose ball radius at every station is `law(s, na, nb)` (s = 0..1 between the ends of the
/// contacts on the originals, na / nb the unit normals toward the ball at the contacts). `rmin` /
/// `rmax` estimate the radii (extension of the inputs, the starting centre line, the tolerance).
/// Returns the fillet cut to the edges, the contact polylines and the smallest and largest radius used.
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
fn fillet_law(a: &NurbsSurface, b: &NurbsSurface, rmin: f64, rmax: f64, law: &dyn Fn(f64, Vec3, Vec3) -> f64, section: &Section, side_a: f64, side_b: f64, tol: f64, ends: Option<Ends>,
              fix: Option<&CenterFix>) -> Result<LawFillet, Error> {
    let first = fillet_law_once(a, b, rmin, rmax, law, section, side_a, side_b, tol, ends, fix)?;
    let (tangent, near) = (!matches!(section, Section::Fixed(_)), FILLET_TOL_PER_RADIUS * rmin);
    let (miss, again) = (|f: &LawFillet| contact_miss(&f.0, &[a], &[b], tangent, near), || fillet_law_once(a, b, rmin, rmax, law, section, side_a, side_b, tol, ends, fix));
    let built = closer(first, &miss, &again);
    Ok(if ends.is_some() { nearer(built, &miss, &again) } else { built })
}

/// A fillet, its contact polylines and the smallest and largest radius used.
type LawFillet = (NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>, (f64, f64));

/// [`fillet_law`] from the estimates `est` of the radii: up to three times, the radii found becoming the estimates.
#[allow(clippy::too_many_arguments)]
fn fillet_law_from(a: &NurbsSurface, b: &NurbsSurface, mut est: (f64, f64), law: &dyn Fn(f64, Vec3, Vec3) -> f64, section: &Section, side_a: f64, side_b: f64, tol: f64, ends: Option<Ends>,
                   fix: Option<&CenterFix>) -> Result<LawFillet, Error> {
    let mut used = est;
    let mut last = Err(Error::Invalid("fillet: no result".into()));
    for _ in 0..3 {
        used = est;
        last = fillet_law_once(a, b, est.0, est.1, law, section, side_a, side_b, tol, ends, fix);
        match &last {
            Ok((_, _, _, r)) if r.0 >= 0.6 * est.0 && r.1 <= 1.6 * est.1 => break,
            Ok((_, _, _, r)) => est = *r,
            Err(_) => break,
        }
    }
    let (tangent, near) = (!matches!(section, Section::Fixed(_)), FILLET_TOL_PER_RADIUS * used.0);
    let (miss, again) = (|f: &LawFillet| contact_miss(&f.0, &[a], &[b], tangent, near), || fillet_law_once(a, b, used.0, used.1, law, section, side_a, side_b, tol, ends, fix));
    last.map(|f| closer(f, &miss, &again)).map(|f| if ends.is_some() { nearer(f, &miss, &again) } else { f })
}

#[allow(clippy::too_many_arguments)]
fn fillet_law_once(a: &NurbsSurface, b: &NurbsSurface, rmin: f64, rmax: f64, law: &dyn Fn(f64, Vec3, Vec3) -> f64, section: &Section, side_a: f64, side_b: f64, tol: f64, ends: Option<Ends>,
                   fix: Option<&CenterFix>) -> Result<LawFillet, Error> {
    let tol = close_tol(if tol > 0.0 { tol } else { FILLET_TOL_PER_RADIUS * rmin });
    if let Some((loops, flows)) = ends {
        let (fa, fb) = faces(a, b, loops);
        let mut why = std::cell::RefCell::new(None);
        let used = std::cell::Cell::new((0.0, 0.0));
        let ball = |ae: &NurbsSurface, be: &NurbsSurface| {
            let r = law_stations_on(a, b, ae.clone(), be.clone(), rmin, rmax, law, side_a, side_b, fix).and_then(|st| law_surface(&st, section, tol));
            r.map(|(f, rr)| { used.set(rr); f }).map_err(|e| why.replace(Some(e))).ok()
        };
        let f = reach(fa, fb, 2.0 * rmax, flows, [true, true], &ball);
        let Some(f) = f else { return Err(why.get_mut().take().unwrap_or_else(|| Error::Invalid("the ball does not fit between the surfaces (try the other sides)".into()))) };
        let (g, mut ua, mut ub) = cut(&f, fa, fb, flows, tol, 1)?;
        if at(&g, 0.5, 0.0).distance(at(&g, 0.5, 1.0)) < 0.5 * rmin {
            close_contacts(a, b, &mut ua, &mut ub);
        }
        return Ok((g, ua, ub, used.get()));
    }
    let st = law_stations(a, b, rmin, rmax, law, side_a, side_b, fix)?;
    let (f, rr) = law_surface(&st, section, tol)?;
    let (g, mut ua, mut ub) = fillet_to_edges(&f, a, b, tol, 1).ok_or_else(|| Error::Invalid("variable fillet: could not cut it to the surface edges".into()))?;
    if st.ring {
        close_contacts(a, b, &mut ua, &mut ub);
    }
    Ok((g, ua, ub, rr))
}

/// The surface through the stations' sections, and the smallest and largest radius between the ends on the originals.
fn law_surface(st: &LawStations, section: &Section, tol: f64) -> Result<(NurbsSurface, (f64, f64)), Error> {
    let LawStations { ae, be, t, t0, t1, moved, radii, contacts, uvs, sections: own, .. } = st;
    let n = moved.len();
    // beyond the ends a grown ball can roll off the inputs made longer: its contact stays at their border, the section there is
    // none (1.9 mm off, and the fit bent well inside the ends). Such stations are left out
    let touches = |k: usize| {
        let (c, r, (fa, fb)) = (moved[k], radii[k], contacts[k]);
        (c.distance(fa) - r).abs() < 1e-5 * r && (c.distance(fb) - r).abs() < 1e-5 * r
    };
    let within = |k: &usize| t[*k] >= *t0 - 1e-12 && t[*k] <= *t1 + 1e-12;
    let (mut lo, mut hi) = ((0..n).find(within).unwrap_or(0), (0..n).rev().find(within).unwrap_or(n - 1));
    while lo > 0 && touches(lo - 1) {
        lo -= 1;
    }
    while hi + 1 < n && touches(hi + 1) {
        hi += 1;
    }
    // between the ends it has to touch both, else it does not fit there
    let off = |k: usize| (moved[k].distance(contacts[k].0) - radii[k]).abs().max((moved[k].distance(contacts[k].1) - radii[k]).abs());
    if (0..n).filter(within).any(|k| off(k) > 1e-3 * radii[k]) {
        return Err(Error::Invalid("the ball does not fit between the surfaces (try the other sides)".into()));
    }
    if st.ring || hi < lo + 5 {
        (lo, hi) = (0, n - 1);
    }
    let mut sections = Vec::with_capacity(n);
    let mut proto = None;
    for k in lo..=hi {
        let (c, r, (fa, fb), (pa, pb)) = (moved[k], radii[k], contacts[k], uvs[k]);
        let sec = section_curve(own.get(k).unwrap_or(section), ae, be, c, r, fa, fb, pa, pb)?;
        sections.push(sec.points.clone());
        proto = Some(sec);
    }
    let f = loft_within(&sections, &proto.unwrap(), &moved[lo..=hi], tol)?;
    // the radii between the ends on the originals
    let used: Vec<f64> = (0..n).filter(|&k| t[k] >= *t0 - 1e-12 && t[k] <= *t1 + 1e-12).map(|k| radii[k]).collect();
    let rr = (used.iter().copied().fold(f64::MAX, f64::min), used.iter().copied().fold(0.0, f64::max));
    Ok((f, rr))
}

/// Points of each section at the parameters `samples` (the sections share the structure of `proto`).
fn points_across(sections: &[Vec<Vec3>], proto: &NurbsCurve, samples: &[f64]) -> Result<Vec<Vec<Vec3>>, Error> {
    sections
        .iter()
        .map(|sec| {
            let arc = NurbsCurve::new(proto.degree, proto.knots.clone(), sec.clone(), proto.weights.clone())?;
            Ok(samples.iter().map(|&u| arc.point(u)).collect())
        })
        .collect()
}

/// The surface through the sections (CVs of `proto`'s form) at the stations `moved`, with the fewest spans along within `tol`.
fn loft_within(sections: &[Vec<Vec3>], proto: &NurbsCurve, moved: &[Vec3], tol: f64) -> Result<NurbsSurface, Error> {
    let n = moved.len();
    let tm = crate::ops::chord_params(moved);
    let deg = 5.min(n - 1);
    let max_spans = (n - deg).clamp(1, if is_fine() { (n / 3).clamp(24, 160) } else { 24 });
    let next = |m: usize| if FINE_CORE.get() { (2 * m).min(max_spans.max(m + 1)) } else { more_spans(m) };
    let samples: Vec<f64> = (0..=8).map(|i| i as f64 / 8.0).collect();
    let arcs = points_across(sections, proto, &samples)?;
    let mut best = None;
    for spans in std::iter::successors(Some(if FINE_CORE.get() { 6.min(max_spans) } else { 1 }), |&m| Some(next(m))).take_while(|&m| m <= max_spans) {
        let s = loft_sections(sections, None, proto, &tm, deg, spans)?;
        let mut dev: f64 = 0.0;
        for (arc, &v) in arcs.iter().zip(&tm) {
            for (&u, &p) in samples.iter().zip(arc) {
                dev = dev.max(s.point(u, v).distance(p));
            }
        }
        best = Some(s);
        if dev <= tol {
            break;
        }
    }
    Ok(best.unwrap())
}

/// Build Theoretical at one station of a set fillet (Alias 2027.1, alias_check/FILLET_THEO_2027.md; the rule of theofillet.py):
/// K, the surfaces' intersection point in the plane through `c` square to `tan`; in the plane through K square to the
/// intersection both contacts at the same straight distance d from K (`tangent`: d = `len`, else the contacts `len` apart);
/// the section drawn in the frame of the contacts' tangent lines (their corner by least squares). `ball` / `uv`: the ball's
/// contacts there (the start). Returns (section from a to b, contact a, contact b, their uv); None when nothing is found.
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
fn theo_station(ae: &NurbsSurface, be: &NurbsSurface, c: Vec3, tan: Vec3, ball: (Vec3, Vec3), uv: ((f64, f64), (f64, f64)), len: f64, tangent: bool, section: &Section,
                side_a: f64, side_b: f64, tol: f64) -> Option<(NurbsCurve, Vec3, Vec3, (f64, f64), (f64, f64))> {
    let (cla, clb) = (closed_directions(ae), closed_directions(be));
    let toward = |t: Vec3, to: Vec3| if t.dot(to) >= 0.0 { t } else { -t };
    let corner = |pa: Vec3, ta: Vec3, pb: Vec3, tb: Vec3| {
        // the middle of the shortest line between the lines pa + x ta and pb + y tb
        let (aa, ab, bb, r) = (ta.dot(ta), ta.dot(tb), tb.dot(tb), pb - pa);
        let det = aa * bb - ab * ab;
        if det.abs() < 1e-14 {
            return None;
        }
        let (ra, rb) = (ta.dot(r), tb.dot(r));
        let (x, y) = ((ra * bb - ab * rb) / det, (ab * ra - aa * rb) / det);
        Some(((pa + ta * x) + (pb + tb * y)) * 0.5)
    };
    // start: the corner of the ball contacts' tangent lines in the station's plane
    let (na0, nb0) = (unit_normal(ae, uv.0 .0, uv.0 .1)?, unit_normal(be, uv.1 .0, uv.1 .1)?);
    let q0 = corner(ball.0, toward(tan.cross(na0), ball.1 - ball.0), ball.1, toward(tan.cross(nb0), ball.0 - ball.1))?;
    let (mut a, mut b) = (project_wrap(ae, q0, Some(uv.0), cla), project_wrap(be, q0, Some(uv.1), clb));
    // K: A(a) = B(b) and on the station's plane
    let mut found = false;
    for _ in 0..50 {
        let (da, db) = (ae.derivs2(a.0, a.1, 1), be.derivs2(b.0, b.1, 1));
        let gap = da[0][0] - db[0][0];
        let off = tan.dot(da[0][0] - c);
        if gap.norm() < tol && off.abs() < tol {
            found = true;
            break;
        }
        let row = |i: usize| {
            let g = |v: Vec3| [v.x, v.y, v.z][i];
            [g(da[1][0]), g(da[0][1]), -g(db[1][0]), -g(db[0][1])]
        };
        let m = [row(0), row(1), row(2), [tan.dot(da[1][0]), tan.dot(da[0][1]), 0.0, 0.0]];
        let x = solve4(m, [-gap.x, -gap.y, -gap.z, -off])?;
        a = (a.0 + x[0], a.1 + x[1]);
        b = (b.0 + x[2], b.1 + x[3]);
    }
    if !found {
        return None;
    }
    let k = ae.point(a.0, a.1);
    let (na, nb) = (unit_normal(ae, a.0, a.1)? * side_a, unit_normal(be, b.0, b.1)? * side_b);
    let t = toward(na.cross(nb).normalized(1e-12)?, tan);
    // A's contact runs from K toward B's ball side, and back
    let (ta, tb) = (toward(t.cross(na).normalized(1e-12)?, nb), toward(t.cross(nb).normalized(1e-12)?, na));
    let contact = |s: &NurbsSurface, cl: (bool, bool), start: (f64, f64), dir: Vec3, d: f64| -> Option<(Vec3, (f64, f64))> {
        let mut p = project_wrap(s, k + dir * d, Some(start), cl);
        for _ in 0..40 {
            let ds = s.derivs2(p.0, p.1, 1);
            let r = ds[0][0] - k;
            let dist = r.norm().max(1e-300);
            let f = [t.dot(r), dist - d];
            if f[0].abs() < tol && f[1].abs() < tol {
                return Some((ds[0][0], p));
            }
            let j = [[t.dot(ds[1][0]), t.dot(ds[0][1])], [r.dot(ds[1][0]) / dist, r.dot(ds[0][1]) / dist]];
            let det = j[0][0] * j[1][1] - j[0][1] * j[1][0];
            if det.abs() < 1e-300 {
                return None;
            }
            p = (p.0 - (f[0] * j[1][1] - f[1] * j[0][1]) / det, p.1 - (j[0][0] * f[1] - j[1][0] * f[0]) / det);
        }
        None
    };
    let both = |d: f64| Some((contact(ae, cla, uv.0, ta, d)?, contact(be, clb, uv.1, tb, d)?));
    let d = if tangent {
        len
    } else {
        // Chordal Length: the contacts that far apart (secant from the planar rule)
        let phi = ta.dot(tb).clamp(-1.0, 1.0).acos();
        let g = |x: f64| both(x).map(|(p, q)| p.0.distance(q.0) - len);
        let mut d0 = len / (2.0 * (0.5 * phi).sin()).max(1e-6);
        let mut d1 = d0 * 1.01;
        let (mut g0, mut g1) = (g(d0)?, g(d1)?);
        for _ in 0..30 {
            if g1.abs() < tol || (g1 - g0).abs() < 1e-300 {
                break;
            }
            let next = d1 - g1 * (d1 - d0) / (g1 - g0);
            (d0, g0, d1) = (d1, g1, next);
            g1 = g(d1)?;
        }
        if g1.abs() > 1e3 * tol {
            return None;
        }
        d1
    };
    let ((ca, pa), (cb, pb)) = both(d)?;
    let tan_a = toward(t.cross(unit_normal(ae, pa.0, pa.1)?).normalized(1e-12)?, k - ca);
    let tan_b = toward(t.cross(unit_normal(be, pb.0, pb.1)?).normalized(1e-12)?, k - cb);
    let kt = corner(ca, tan_a, cb, tan_b)?;
    Some((section_between(section, ae, be, kt, ca, cb, pa, pb).ok()?, ca, cb, pa, pb))
}

/// Round a pipe with a radius at the end other than at the start: the contact line ends beside its start; the step between
/// the two ends closes it, so that it cuts the surface it stands on.
fn close_contacts(a: &NurbsSurface, b: &NurbsSurface, ua: &mut Vec<(f64, f64)>, ub: &mut Vec<(f64, f64)>) {
    for (s, line) in [(a, ua), (b, ub)] {
        let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
        let inner = |q: (f64, f64)| q.0 > u0 + 1e-6 * (u1 - u0) && q.0 < u1 - 1e-6 * (u1 - u0) && q.1 > v0 + 1e-6 * (v1 - v0) && q.1 < v1 - 1e-6 * (v1 - v0);
        if let (Some(&p), Some(&q)) = (line.first(), line.last()) {
            if p != q && inner(p) && inner(q) {
                line.push(p);
            }
        }
    }
}

/// Solve the 4 x 4 system m x = r by Gaussian elimination with partial pivoting.
pub(crate) fn solve4(mut m: [[f64; 4]; 4], mut r: [f64; 4]) -> Option<[f64; 4]> {
    for col in 0..4 {
        let piv = (col..4).max_by(|&i, &j| m[i][col].abs().partial_cmp(&m[j][col].abs()).unwrap())?;
        if m[piv][col].abs() < 1e-14 {
            return None;
        }
        m.swap(col, piv);
        r.swap(col, piv);
        for row in 0..4 {
            if row != col {
                let f = m[row][col] / m[col][col];
                for k in col..4 {
                    m[row][k] -= f * m[col][k];
                }
                r[row] -= f * r[col];
            }
        }
    }
    Some([r[0] / m[0][0], r[1] / m[1][1], r[2] / m[2][2], r[3] / m[3][3]])
}

/// Bridge Fillet (Alias): a circular fillet tangent to three surfaces, e.g. the full round on top of
/// a rib: from `a` over `b` to `c`. The radius is not given; at every station the ball touches all
/// three surfaces (on the sides `side_*` of their normals), so it follows from the geometry. The
/// ball's centre line starts from a constant fillet between `a` and `b` (radius: half the distance
/// of `a` and `c` at the middle of `b`); each centre and radius is then solved (in its normal plane of the centre line).
/// Sections are circular arcs from the contact on `a` through the contact on `b` to the contact on
/// `c`; degree 5 along, cut to the edges of `a` and `c`. Returns the fillet, the contact polylines
/// in (u, v) of a and c, and the smallest and largest radius. `tol` is the fit tolerance (0: a
/// thousandth of the smallest radius).
#[allow(clippy::type_complexity)]
pub fn fillet_bridge(a: &NurbsSurface, b: &NurbsSurface, c: &NurbsSurface, side_a: f64, side_b: f64, side_c: f64, tol: f64) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>, f64, f64), Error> {
    fillet_bridge_explicit(a, b, c, side_a, side_b, side_c, tol, 5, 5, 24)
}

/// `fillet_bridge` with Alias' Explicit Control: degree `du` along (with at most `max_spans` spans) and the
/// section degree `dv` (`bridge_arc_degree`).
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
pub fn fillet_bridge_explicit(a: &NurbsSurface, b: &NurbsSurface, c: &NurbsSurface, side_a: f64, side_b: f64, side_c: f64, tol: f64, du: usize, dv: usize, max_spans: usize) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>, f64, f64), Error> {
    fillet_bridge_ends(a, b, c, side_a, side_b, side_c, tol, du, dv, max_spans, None)
}

/// `fillet_bridge_explicit` with Alias' Flow Control. `extend`: Extend (else Default) at the fillet's start and end, every end square to the
/// fillet (alias_check/BRIDGE_FILLET_2027.md): Default ends it where the first of the three surfaces ends, Extend where the last of the two walls
/// does. It then runs from Alias' start to its end. None (histories from before): from wall end to wall end, the middle surface not looked at.
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
pub fn fillet_bridge_ends(a: &NurbsSurface, b: &NurbsSurface, c: &NurbsSurface, side_a: f64, side_b: f64, side_c: f64, tol: f64, du: usize, dv: usize, max_spans: usize, extend: Option<[bool; 2]>) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>, f64, f64), Error> {
    let first = fillet_bridge_once(a, b, c, side_a, side_b, side_c, tol, du, dv, max_spans, false, extend);
    // (a surface with a side closed to a point cannot be carried on there: only as far as there is something, the fillet as long as that)
    let tips = first.is_err() && [a, b, c].iter().any(|s| [(true, true), (true, false), (false, true), (false, false)].iter().any(|&(u, f)| crate::iges_read::pole_side(s, u, f)));
    let build = || fillet_bridge_once(a, b, c, side_a, side_b, side_c, tol, du, dv, max_spans, tips, extend);
    let first = if tips { build().map_err(|e| first.err().unwrap_or(e))? } else { first? };
    let near = FILLET_TOL_PER_RADIUS * first.3;
    Ok(closer(first, &|f| contact_miss(&f.0, &[a], &[c], true, near), &build))
}

#[allow(clippy::type_complexity, clippy::too_many_arguments)]
fn fillet_bridge_once(a: &NurbsSurface, b: &NurbsSurface, c: &NurbsSurface, side_a: f64, side_b: f64, side_c: f64, tol: f64, du: usize, dv: usize, max_spans: usize, tips: bool, extend: Option<[bool; 2]>) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>, f64, f64), Error> {
    // (Extend: the surfaces made longer until the last wall's end is reached)
    let mut grow = 2.0;
    loop {
        let (res, short) = fillet_bridge_run(a, b, c, side_a, side_b, side_c, tol, du, dv, max_spans, tips, extend, grow)?;
        if !short || grow > 60.0 {
            return Ok(res);
        }
        grow *= 2.0;
    }
}

/// [`fillet_bridge_once`] on the surfaces made longer by `grow` radii; whether an end with Extend was out of reach.
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
fn fillet_bridge_run(a: &NurbsSurface, b: &NurbsSurface, c: &NurbsSurface, side_a: f64, side_b: f64, side_c: f64, tol: f64, du: usize, dv: usize, max_spans: usize, tips: bool, extend: Option<[bool; 2]>, grow: f64) -> Result<((NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>, f64, f64), bool), Error> {
    // the starting radius: half the distance between a and c at the middle of b
    let (bu0, bu1) = b.domain_u();
    let (bv0, bv1) = b.domain_v();
    let pb = b.point(0.5 * (bu0 + bu1), 0.5 * (bv0 + bv1));
    let qa = { let (u, v) = project_uv(a, pb, None); a.point(u, v) };
    let qc = { let (u, v) = project_uv(c, pb, None); c.point(u, v) };
    let r0 = 0.5 * qa.distance(qc);
    if !(r0 > 0.0) {
        return Err(Error::Invalid("the first and third surfaces touch: no bridge fillet".into()));
    }
    let ext = |s: &NurbsSurface, len: f64| -> NurbsSurface {
        if is_closer() || tips {
            return extend_open(s, len).unwrap_or_else(|_| s.clone());        // (a closed wall not over its seam)
        }
        let mut e = s.clone();
        for edge in ["U0", "U1", "V0", "V1"] {
            match crate::ops::surface_extend(&e, edge, len) {
                Ok(x) => e = x,
                Err(_) => return s.clone(),
            }
        }
        e
    };
    let (ae, be, ce) = (ext(a, grow * r0), ext(b, grow * r0), ext(c, grow * r0));
    // the centre line of a ball of that radius between a and b (a and c may be parallel, as rib walls)
    let mut ring = false;
    let centers: Vec<Vec3> = if is_closer() {
        let mut line = ball_line(&ae, &be, r0, side_a, side_b, None)?;
        ring = start_ring(&mut line, &ae, &be, Some(&|p, _| !outside(a, p)));
        evenly(&line, &ae, &be, r0)
    } else {
        let spine = intersect_surfaces(&surface_offset(&ae, r0 * side_a)?, &surface_offset(&be, r0 * side_b)?, 40).into_iter().max_by_key(|x| x.len())
            .ok_or_else(|| Error::Invalid("no ball fits between the surfaces (try the other sides)".into()))?;
        let mut line: Vec<Vec3> = Vec::with_capacity(spine.len());
        for p in spine.iter().map(|x| x.0) {
            if tips || extend.is_some() {           // (at a tip the trace takes many steps to and fro, some on the spot; also at a border)
                while line.len() > 1 && (p - line[line.len() - 1]).dot(line[line.len() - 1] - line[line.len() - 2]) < 0.0 {
                    line.pop();
                }
                if line.last().is_some_and(|q| q.distance(p) <= 1e-3 * r0) {
                    continue;
                }
            }
            line.push(p);
        }
        line
    };
    let n = centers.len();
    if n < 6 {
        return Err(Error::Invalid("bridge fillet spine too short".into()));
    }
    let closed = [&ae, &be, &ce].map(closed_directions);
    // (over the seam of a closed wall: only where the ring is followed)
    let foot = |s: &NurbsSurface, k: usize, x: Vec3, guess: Option<(f64, f64)>| if ring { project_wrap(s, x, guess, closed[k]) } else { project_uv(s, x, guess) };
    // the ball at `start`, in the plane through it square to `tan`: its centre, radius, feet, and the feet's places on the three surfaces
    type Feet = [Option<(f64, f64)>; 3];
    let touching = |start: Vec3, tan: Vec3, guess: Feet| -> Option<(Vec3, f64, [Vec3; 3], Feet)> {
        let [mut ga, mut gb, mut gc] = guess;
        let (mut x, mut r) = (start, r0);
        for _ in 0..60 {
            let pa = foot(&ae, 0, x, ga);
            let pbb = foot(&be, 1, x, gb);
            let pc = foot(&ce, 2, x, gc);
            ga = Some(pa);
            gb = Some(pbb);
            gc = Some(pc);
            let (fa, fb, fc) = (ae.point(pa.0, pa.1), be.point(pbb.0, pbb.1), ce.point(pc.0, pc.1));
            let (na, nb, nc) = (unit_normal(&ae, pa.0, pa.1)? * side_a, unit_normal(&be, pbb.0, pbb.1)? * side_b, unit_normal(&ce, pc.0, pc.1)? * side_c);
            // n . x - r = n . f  (x at distance r from each tangent plane), tan . x = tan . start
            let m = [[na.x, na.y, na.z, -1.0], [nb.x, nb.y, nb.z, -1.0], [nc.x, nc.y, nc.z, -1.0], [tan.x, tan.y, tan.z, 0.0]];
            let rhs = [na.dot(fa), nb.dot(fb), nc.dot(fc), tan.dot(start)];
            let s = solve4(m, rhs)?;
            let nx = Vec3::new(s[0], s[1], s[2]);
            let step = nx.distance(x) + (s[3] - r).abs();
            x = nx;
            r = s[3];
            if !(r > 0.0) {
                return None;
            }
            if step < 1e-12 * (1.0 + x.norm()) {
                return Some((x, r, [fa, fb, fc], [ga, gb, gc]));
            }
        }
        None
    };
    let none = || Error::Invalid("no ball touches all three surfaces here (try the other sides)".into());
    let (mut found, mut guess) = (Vec::with_capacity(n), [None; 3]);
    for k in 0..n {
        let (after, before) = if ring && (k == 0 || k == n - 1) { (1, n - 2) } else { ((k + 1).min(n - 1), k.saturating_sub(1)) };
        let tan = (centers[after] - centers[before]).normalized(1e-300)
            .ok_or_else(|| Error::Invalid("degenerate bridge fillet spine".into()))?;
        let ball = touching(centers[k], tan, guess);
        guess = ball.map_or([None; 3], |b| b.3);
        found.push((tan, ball));
    }
    let real = |b: &(Vec3, f64, [Vec3; 3], Feet)| b.2.iter().all(|p| (b.0.distance(*p) - b.1).abs() <= 1e-6 * b.1);
    let tips = tips || extend.is_some();
    if found.iter().any(|f| !f.1.as_ref().is_some_and(|b| !tips || real(b))) {
        // the three do not run beside each other all the way (the middle one ends in a point): the longest part where the ball
        // touches all of them, a ball that hangs on a border not counted
        if ring || !tips {
            return Err(none());
        }
        let good: Vec<bool> = found.iter().map(|f| f.1.as_ref().is_some_and(real)).collect();
        let (mut from, mut to, mut k) = (0, 0, 0);
        while k < n {
            let end = (k..n).find(|&j| !good[j]).unwrap_or(n);
            if end - k > to - from {
                (from, to) = (k, end);
            }
            k = end + 1;
        }
        if to - from < 6 {
            return Err(none());
        }
        // (its ends found between the last station and the next)
        let edge = |inner: usize, outer: usize| {
            let (tan, last) = (found[inner].0, found[inner].1?);
            let (mut lo, mut hi, mut best) = (0.0, 1.0, None);
            for _ in 0..24 {
                let m = 0.5 * (lo + hi);
                match touching(centers[inner] + (centers[outer] - centers[inner]) * m, tan, last.3).filter(real) {
                    Some(b) => (lo, best) = (m, Some((tan, Some(b)))),
                    None => hi = m,
                }
            }
            best.filter(|_| lo > 1e-3)
        };
        let (first, last) = ((from > 0).then(|| edge(from, from - 1)).flatten(), (to < n).then(|| edge(to - 1, to)).flatten());
        found = first.into_iter().chain(found[from..to].iter().copied()).chain(last).collect();
    }
    let n = found.len();
    let mut sections = Vec::with_capacity(n);
    let mut planes: Vec<[Option<Vec3>; 2]> = Vec::with_capacity(n);
    let mut moved = Vec::with_capacity(n);
    let mut proto = None;
    let (mut rmin, mut rmax) = (f64::MAX, 0.0_f64);
    for (_, ball) in found {
        let (x, r, [fa, fb, fc], [ga, _, gc]) = ball.ok_or_else(none)?;
        if !outside(a, fa) && !outside(c, fc) {      // the radius range of the part that is kept
            rmin = rmin.min(r);
            rmax = rmax.max(r);
        }
        let sec = bridge_arc_degree(fa, fb, fc, dv.max(5))?;
        // (the tangent planes at the contacts: beyond the walls' borders nothing is kept)
        planes.push([(a, fa, &ae, ga), (c, fc, &ce, gc)].map(|(s, p, e, uv)| if outside(s, p) { None } else { uv.and_then(|q| unit_normal(e, q.0, q.1)) }));
        sections.push(sec.points.clone());
        proto = Some(sec);
        moved.push(x);
    }
    if rmin > rmax {
        return Err(Error::Invalid("the bridge fillet does not touch the first and third surfaces".into()));
    }
    let proto = proto.unwrap();
    let tm = crate::ops::chord_params(&moved);
    let deg = du.clamp(1, 9).min(n - 1);
    let most = if is_closer() && max_spans >= SPANS { (n / 3).clamp(SPANS, 160) } else { SPANS.min(max_spans.max(1)) };
    let max_spans = (n - deg).clamp(1, most);
    // the fit tolerance: given (Alias: the construction tolerance, 0.01 mm), else relative to the radius
    let tol = close_tol(if tol > 0.0 { tol } else { FILLET_TOL_PER_RADIUS * rmin });
    let samples: Vec<f64> = (0..=8).map(|i| i as f64 / 8.0).collect();
    let arcs = points_across(&sections, &proto, &samples)?;
    let mut best = None;
    for spans in std::iter::successors(Some(1), |&m| Some(more_spans(m))).take_while(|&m| m <= max_spans) {
        let s = loft_sections(&sections, None, &proto, &tm, deg, spans)?;
        let mut dev: f64 = 0.0;
        for (arc, &v) in arcs.iter().zip(&tm) {
            for (&u, &p) in samples.iter().zip(arc) {
                dev = dev.max(s.point(u, v).distance(p));
            }
        }
        // (built once more: tangent to the walls as well, before the cut to their edges follows it)
        let tangent = !is_closer() || edge_angle(&s, tm.iter().copied().zip(planes.iter().copied())) <= 0.5 * FILLET_ANGLE_TOL_DEG;
        best = Some(s);
        if dev <= tol && tangent {
            break;
        }
    }
    let f = best.unwrap();
    let cut = |e: Option<(f64, f64)>| fillet_cut(&f, a, c, tol, 1, e).ok_or_else(|| Error::Invalid("bridge fillet: could not cut it to the surface edges".into()));
    let Some(extend) = extend.filter(|_| !ring) else {
        let (g, ua, uc) = cut(None)?;
        return Ok(((g, ua, uc, rmin, rmax), false));
    };
    // Alias' start: the fillet runs along (normal of b) x (normal of a), both toward the ball
    let ((u0, u1), (v0, v1)) = (f.domain_u(), f.domain_v());
    let at = |u: f64, t: f64| f.point(u, v0 + (v1 - v0) * t);
    let centre = |t: f64| {
        let k = tm.partition_point(|&x| x < t).clamp(2, n - 2) - 2;
        (k..k + 4).fold(Vec3::new(0.0, 0.0, 0.0), |p, i| p + moved[i] * (k..k + 4).filter(|&j| j != i).map(|j| (t - tm[j]) / (tm[i] - tm[j])).product::<f64>())
    };
    let on_top = |p: Vec3| { let (u, v) = project_uv(&be, p, None); be.point(u, v) };
    let (m, tops) = (centre(0.5), on_top(centre(0.5)));
    let backward = (m - tops).cross(m - at(u0, 0.5)).dot(at(u0, 0.51) - at(u0, 0.49)) < 0.0;
    let extend = if backward { [extend[1], extend[0]] } else { extend };
    let walls = |t: f64| [!outside(a, at(u0, t)), !outside(c, at(u1, t))];
    // (the middle surface: under the ball, and under the contact on the first wall; one that does not reach to the first wall: under the ball;
    // not even there: only the walls count. Alias builds nothing in the last two cases, "Could not build the guide rail")
    let under = |t: f64, level: usize| (level > 1 || !outside(b, on_top(centre(t)))) && (level > 0 || !outside(b, on_top(at(u0, t))));
    let one = |t: f64| walls(t).contains(&true);
    // the longest run with all three
    let steps = 480;
    let longest = |level: usize| {
        let flags: Vec<bool> = (0..=steps).map(|k| k as f64 / steps as f64).map(|t| walls(t) == [true; 2] && under(t, level)).collect();
        let (mut from, mut to, mut k) = (0, 0, 0);
        while k <= steps {
            let stop = (k..=steps).find(|&j| !flags[j]).unwrap_or(steps + 1);
            if stop > k + 1 && stop - 1 - k > to - from {
                (from, to) = (k, stop - 1);
            }
            k = stop + 1;
        }
        (to > from).then_some((from, to, level))
    };
    let (from, to, level) = (0..3).find_map(longest)
        .ok_or_else(|| Error::Invalid("the bridge fillet does not touch all three surfaces at one place".into()))?;
    let all = |t: f64| walls(t) == [true; 2] && under(t, level);
    let (from, to) = (from as f64 / steps as f64, to as f64 / steps as f64);
    let end = |start: f64, limit: f64, far: bool| if far { crate::fillet_flow::leave(&one, start, limit) } else { crate::fillet_flow::leave(&all, start, limit) };
    let (t0, t1) = (end(from, 0.0, extend[0]), end(to, 1.0, extend[1]));
    let short = extend[0] && t0 == 0.0 || extend[1] && t1 == 1.0;
    let (mut g, mut ua, mut uc) = cut(Some((t0, t1)))?;
    if backward {
        g = g.reversed_v();
        ua.reverse();
        uc.reverse();
    }
    // (Extend: only what lies on the wall, up to its border)
    let on = |line: &mut Vec<(f64, f64)>, s: &NurbsSurface, u: f64| {
        let ((p0, p1), last) = (g.domain_v(), line.len() - 1);
        let spot = |t: f64| g.point(u, p0 + (p1 - p0) * t);
        let foot = |t: f64| project_uv(s, spot(t), None);
        let inside = |t: f64| { let (x, y) = foot(t); s.point(x, y).distance(spot(t)) <= tol.max(1e-6 * rmax) };
        let share = |k: usize| k as f64 / last as f64;
        let (Some(first), Some(end)) = ((0..=last).find(|&k| inside(share(k))), (0..=last).rev().find(|&k| inside(share(k)))) else { return };
        let mut kept = line[first..=end].to_vec();
        if first > 0 {
            kept.insert(0, foot(crate::fillet_flow::leave(&inside, share(first), share(first - 1))));
        }
        if end < last {
            kept.push(foot(crate::fillet_flow::leave(&inside, share(end), share(end + 1))));
        }
        *line = kept;
    };
    let (w0, w1) = g.domain_u();
    if extend[0] || extend[1] {
        on(&mut ua, a, w0);
        on(&mut uc, c, w1);
    }
    Ok(((g, ua, uc, rmin, rmax), short))
}

/// Fit tolerance of the fillet surface, relative to the radius (0.01 for radius 10, as Alias'
/// default 0.01 mm construction tolerance with its default 10 mm radius).
pub const FILLET_TOL_PER_RADIUS: f64 = 1e-3;

/// Alias' construction tolerance for tangent angles, degrees (Preferences > Construction Options, mo_tol_continuity_angle 0.1).
pub const FILLET_ANGLE_TOL_DEG: f64 = 0.1;

/// The input surfaces' normals at the fillet's contact rows (row 0 on the first, the last row on the second; `lines`: the rows'
/// points projected on them, uv), for [`fit_along`]; None where the point lies more than 2 `tol` off the surface (beyond its edge)
/// or where the fillet `own` (its normal at side 0 / 1, column j) is not within the angle tolerance of it there (G0 sections; a
/// near miss of up to 5 deg is noted in [`MISSED`]).
pub(crate) fn contact_normals(grid: &[Vec3], rows: usize, cols: usize, lines: [(&NurbsSurface, &[(f64, f64)]); 2], tol: f64, own: &dyn Fn(usize, usize) -> Option<Vec3>) -> Vec<[Option<Vec3>; 2]> {
    let at = |side: usize, j: usize| {
        let (s, line) = lines[side];
        let (u, v) = *line.get(j)?;
        let p = grid[side * (rows - 1) * cols + j];
        if s.point(u, v).distance(p) > 2.0 * tol {
            return None;
        }
        let n = unit_normal(s, u, v)?;
        let a = own(side, j)?.angle_deg(n);
        let a = a.min(180.0 - a);
        if a > FILLET_ANGLE_TOL_DEG && a <= 5.0 {
            MISSED.set(true); // the fillet itself is a little off there (its own fit), not a G0 section
        }
        (a <= FILLET_ANGLE_TOL_DEG).then_some(n)
    };
    (0..cols).map(|j| [at(0, j), at(1, j)]).collect()
}

/// A fillet fitted to `grid` (`rows` x `cols`, row 0 and the last on the contacts) with `su` spans across and the fewest spans along
/// from `min_spans` that meet [`fewest_spans`]' tolerances (`normals`: the inputs' at each column, rows 0 and last, [`contact_normals`]).
#[allow(clippy::too_many_arguments)]
pub(crate) fn fit_along(grid: &[Vec3], rows: usize, cols: usize, du: usize, dv: usize, su: usize, min_spans: usize, tol: f64, normals: &[[Option<Vec3>; 2]]) -> Result<NurbsSurface, Error> {
    let fit = |sv: usize, level: bool| -> Result<(NurbsSurface, f64), Error> {
        let mut g = crate::ops::fit_surface_params(grid, rows, cols, du, dv, su, sv)?;
        if level {
            level_edges(&mut g, normals)?;
        }
        let mut dev: f64 = 0.0;
        // (a straight section is all in its two contact lines: between them it cannot follow a cut that runs obliquely over the
        // stations, whatever the spans, and took the most there are)
        for i in (0..rows).step_by(if du == 1 { rows - 1 } else { 2 }) {
            for j in (0..cols).step_by(3) {
                let (uu, vv) = (i as f64 / (rows - 1) as f64, j as f64 / (cols - 1) as f64);
                dev = dev.max(g.point(uu, vv).distance(grid[i * cols + j]));
            }
        }
        Ok((g, dev))
    };
    let turned = |g: &NurbsSurface| edge_angle(g, normals.iter().enumerate().map(|(j, n)| (j as f64 / (cols - 1) as f64, *n)));
    let range = min_spans.max(1)..=most_spans().min((cols - 1) / 2);
    let g = fewest_spans(range.clone(), tol, |sv| fit(sv, false), turned, true)?;
    if !is_closer() || du < 3 || turned(&g) <= FILLET_ANGLE_TOL_DEG {
        return Ok(g);
    }
    // built once more and still turned at the contacts, however many spans along (an end that runs obliquely over the sections is
    // more than the spans across follow): the CVs beside the contacts moved into the inputs' tangent planes
    let h = fewest_spans(range, tol, |sv| fit(sv, true), turned, true)?;
    Ok(if turned(&h) < turned(&g) { h } else { g })
}

/// Moves the CV rows beside the edges u0 and u1 of `s` along `normals` (at even places along v, as [`fit_along`]'s; None: left as it
/// is) so that the surface leaves both edges in the planes of these normals.
fn level_edges(s: &mut NurbsSurface, normals: &[[Option<Vec3>; 2]]) -> Result<(), Error> {
    let ((u0, u1), (v0, v1)) = (s.domain_u(), s.domain_v());
    let (p, nu, nv) = (s.degree_u, s.count_u, s.count_v);
    let ts: Vec<f64> = (0..normals.len()).map(|j| j as f64 / (normals.len() - 1) as f64).collect();
    // (the derivative at an edge is `rate` x the difference of the two rows there)
    let rates = [p as f64 / (s.knots_u[p + 1] - s.knots_u[p]), p as f64 / (s.knots_u[nu] - s.knots_u[nu - 1])];
    let mut moves = Vec::with_capacity(2);
    for side in 0..2 {
        let u = if side == 0 { u0 } else { u1 };
        let sign = if side == 0 { -1.0 } else { 1.0 };
        let off: Vec<Vec3> = normals.iter().zip(&ts)
            .map(|(n, &t)| n[side].map_or(Vec3::ZERO, |n| n * (sign * s.derivatives(u, v0 + (v1 - v0) * t, 1)[1][0].dot(n) / rates[side])))
            .collect();
        moves.push(crate::ops::fit_curve(&off, s.degree_v, nv - s.degree_v, Some(&ts))?.points);
    }
    for (row, by) in [1, nu - 2].into_iter().zip(moves) {
        for (j, d) in by.into_iter().enumerate() {
            s.points[row * nv + j] = s.points[row * nv + j] + d;
        }
    }
    Ok(())
}

/// The largest angle in degrees between the normals of `s` (u across, v along) at its edges u0 and u1 and the given normals
/// there (v, [at u0, at u1]; None: not measured).
fn edge_angle(s: &NurbsSurface, normals: impl Iterator<Item = (f64, [Option<Vec3>; 2])>) -> f64 {
    let (u0, u1) = s.domain_u();
    let mut worst: f64 = 0.0;
    for (v, ns) in normals {
        for (side, n) in ns.iter().enumerate() {
            let Some(n) = n else { continue };
            let d = s.derivatives(if side == 0 { u0 } else { u1 }, v, 1);
            let a = d[1][0].cross(d[0][1]).angle_deg(*n);
            worst = worst.max(a.min(180.0 - a));
        }
    }
    worst
}

/// The fewest spans along in `range` whose fit (`fit`: the surface and its largest distance from what it fits) lies within `tol`.
/// Where that fit's normals at the contacts lie more than [`FILLET_ANGLE_TOL_DEG`] from the inputs' (`turned`: the largest angle),
/// more spans (with `seek`) until both hold; when no count in `range` does, the first within `tol` (fits that meet both
/// tolerances keep the spans of the position test alone; a miss is noted in [`MISSED`]), and when none is within `tol`, the last.
fn fewest_spans(range: std::ops::RangeInclusive<usize>, tol: f64, mut fit: impl FnMut(usize) -> Result<(NurbsSurface, f64), Error>, turned: impl Fn(&NurbsSurface) -> f64, seek: bool) -> Result<NurbsSurface, Error> {
    let (mut last, mut first_in) = (None, None);
    let ceiling = *range.end() == SPANS;
    let mut least = f64::MAX;
    // (above the usual number in steps of an eighth)
    let counts = std::iter::successors(Some(*range.start()), |&n| Some(more_spans(n))).take_while(|n| n <= range.end());
    for spans in counts {
        let (g, dev) = match fit(spans) {
            Ok(x) => x,
            Err(_) if first_in.is_some() || (spans > SPANS && last.is_some()) => break,
            Err(e) => return Err(e),
        };
        if dev <= tol {
            if turned(&g) <= FILLET_ANGLE_TOL_DEG {
                return Ok(g);
            }
            if !seek {
                MISSED.set(true);
                return Ok(g);
            }
            if first_in.is_none() {
                first_in = Some(g.clone());
            }
        }
        if spans <= SPANS || dev < least {
            last = Some(g);
        }
        least = least.min(dev);
    }
    if first_in.is_some() {
        MISSED.set(true);
    } else if ceiling && last.as_ref().is_some_and(|g| turned(g) > FILLET_ANGLE_TOL_DEG) {
        SHORT.set(true);
        MISSED.set(true);
    }
    first_in.or(last).ok_or_else(|| Error::Invalid("fillet fit: no span count".into()))
}

/// Ruled surface between two curves.
pub fn ruled(a: &NurbsCurve, b: &NurbsCurve) -> Result<NurbsSurface, Error> {
    crate::surfaces::skin(&[a.clone(), b.clone()])
}
