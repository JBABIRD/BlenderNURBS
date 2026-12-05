// SPDX-License-Identifier: Apache-2.0
//! Surface construction beyond extrude/revolve/skin/square: rail (sweep along one or two
//! rails), tube, draft, flange, ruled surfaces and the constant-radius fillet between two
//! surfaces. Every surface is built from cross sections that share one structure, joined
//! along the path by a least-squares fit.

use crate::arc::arc_three_points;
use crate::curve::NurbsCurve;
use crate::ops::{best_plane, fit_curve, intersect_surfaces, surface_offset};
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
    let mut rows: Vec<Vec<Vec3>> = Vec::with_capacity(n);
    for i in 0..n {
        let col: Vec<Vec3> = sections.iter().map(|s| s[i]).collect();
        rows.push(fit_curve(&col, degree, spans, Some(t))?.points);
    }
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
            (w, local(&fw, q - o) / len)
        }).collect();
        locals.push(((u - a0) / (a1 - a0), cvs));
    }
    if locals.len() == 2 && locals[0].0 > locals[1].0 {
        locals.swap(0, 1);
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
                let s = if (tb - ta).abs() < 1e-12 { 0.0 } else { ((t - ta) / (tb - ta)).clamp(0.0, 1.0) };
                locals[0].1.iter().zip(&locals[1].1).map(|(a, b)| (a.0 * (1.0 - s) + b.0 * s, a.1 * (1.0 - s) + b.1 * s)).collect()
            };
            l.iter().map(|&(w, q)| {
                let (o, len, f) = frame_at(u, w);
                o + apply(&f, q * len)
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
    let circle = crate::arc::circle_open(p0, p0 + n * radius, t0, 6, 4)?;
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
        let n = dd[1][0].cross(dd[0][1]).normalized(1e-300).unwrap_or(Vec3::new(0.0, 0.0, 1.0));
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
    fillet_shaped(a, b, radius, side_a, side_b, tol, min_spans, None)
}

/// Unit section of Alias' "G1 Tangent" fillet for a form factor, as six Bezier CVs in the
/// oblique frame of the two tangent lines (corner at 0, contacts at (1, 0) and (0, 1)).
/// Measured in Alias 2027 on a 90 degree corner (alias_check/FILLET_2027.md) at form factors
/// 0.25, 0.5 and 0.75 and interpolated quadratically; Alias' exact rule is not known.
pub fn g1_tangent_shape(form: f64) -> Vec<(f64, f64)> {
    let f = form.clamp(0.05, 1.0);
    let lag = |y: [f64; 3]| {
        let x = [0.25, 0.5, 0.75];
        (0..3).map(|i| {
            let mut w = y[i];
            for j in 0..3 {
                if j != i {
                    w *= (f - x[j]) / (x[i] - x[j]);
                }
            }
            w
        }).sum::<f64>()
    };
    let p = lag([0.5089, 0.5821, 0.6357]);
    let q = lag([0.2143, 0.28125, 0.3304]);
    let r = lag([0.12483, 0.12593, 0.12866]); // tuned within 2 px so the contact distances match Alias
    vec![(1.0, 0.0), (p, 0.0), (q, r), (r, q), (0.0, p), (0.0, 1.0)]
}

/// Radius of curvature at the middle of a unit section drawn with the corner angle `theta`.
pub(crate) fn shape_mid_radius(shape: &[(f64, f64)], theta: f64) -> f64 {
    let (e1, e2) = (Vec3::new(1.0, 0.0, 0.0), Vec3::new(theta.cos(), theta.sin(), 0.0));
    let c = NurbsCurve::bezier(shape.iter().map(|&(x, y)| e1 * x + e2 * y).collect()).unwrap();
    let d = c.derivatives(0.5, 2);
    d[1].norm().powi(3) / d[1].cross(d[2]).norm().max(1e-300)
}

/// Alias' default Surface Fillet section, "G1 Tangent": tangent to both surfaces, radius of
/// curvature `center_radius` in the middle of each section, shape set by `form` (Alias'
/// Form Factor, default 0.5). Runs out to the surface edges like [`fillet`].
#[allow(clippy::type_complexity)]
pub fn fillet_g1_tangent(a: &NurbsSurface, b: &NurbsSurface, center_radius: f64, form: f64, side_a: f64, side_b: f64) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>), Error> {
    let shape = g1_tangent_shape(form);
    // the corner angle in the middle, from a circular fillet of the same radius
    let (f0, _, _) = fillet_core(a, b, center_radius, side_a, side_b, FILLET_TOL_PER_RADIUS * center_radius, 1, None)?;
    let (u0, u1) = f0.domain_u();
    let (v0, v1) = f0.domain_v();
    let vm = 0.5 * (v0 + v1);
    let (pa, pm, pb) = (f0.point(u0, vm), f0.point(0.5 * (u0 + u1), vm), f0.point(u1, vm));
    let chord = pb.distance(pa);
    let sag = pm.distance((pa + pb) * 0.5);
    let phi = 4.0 * (2.0 * sag / chord.max(1e-300)).atan(); // turning angle of the section
    if !(phi > 1e-3 && phi < std::f64::consts::PI - 1e-3) {
        return Err(Error::Invalid("the surfaces meet almost tangentially: no G1 Tangent fillet".into()));
    }
    let theta = std::f64::consts::PI - phi; // corner angle between the tangent lines
    let d = center_radius / shape_mid_radius(&shape, theta); // contact distance from the corner
    let rho = d / (phi / 2.0).tan(); // the ball that touches at that distance
    fillet_shaped(a, b, rho, side_a, side_b, FILLET_TOL_PER_RADIUS * center_radius, 1, Some(&shape))
}

/// [`fillet_spans`] with an optional section shape (see [`g1_tangent_shape`]); None = circular.
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
fn fillet_shaped(a: &NurbsSurface, b: &NurbsSurface, radius: f64, side_a: f64, side_b: f64, tol: f64, min_spans: usize, shape: Option<&[(f64, f64)]>) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>), Error> {
    let extend_all = |s: &NurbsSurface| -> Result<NurbsSurface, Error> {
        let mut e = s.clone();
        for edge in ["U0", "U1", "V0", "V1"] {
            e = crate::ops::surface_extend(&e, edge, 2.0 * radius)?;
        }
        Ok(e)
    };
    if let (Ok(ae), Ok(be)) = (extend_all(a), extend_all(b)) {
        if let Ok((f, _, _)) = fillet_core(&ae, &be, radius, side_a, side_b, tol, 1, shape) {
            if let Some(r) = fillet_to_edges(&f, a, b, tol, min_spans) {
                return Ok(r);
            }
        }
    }
    fillet_core(a, b, radius, side_a, side_b, tol, min_spans, shape)
}

/// Is `p` beyond the boundary of `s` (its closest point lies on an edge of the domain)?
pub(crate) fn outside(s: &NurbsSurface, p: Vec3) -> bool {
    let (u0, u1) = s.domain_u();
    let (v0, v1) = s.domain_v();
    let (u, v) = project_uv(s, p, None);
    let eu = 1e-9 * (u1 - u0);
    let ev = 1e-9 * (v1 - v0);
    let on_edge = u <= u0 + eu || u >= u1 - eu || v <= v0 + ev || v >= v1 - ev;
    // a point on the edge itself is inside; beyond it the distance grows
    on_edge && s.point(u, v).distance(p) > 1e-9 * (1.0 + p.norm())
}

/// Cut a fillet built on extended inputs to the original surfaces `a` (at u0) and `b` (at u1).
#[allow(clippy::type_complexity)]
fn fillet_to_edges(f: &NurbsSurface, a: &NurbsSurface, b: &NurbsSurface, tol: f64, min_spans: usize) -> Option<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>)> {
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
    // resample: row s runs from the start line (a's edge to b's edge) to the end line
    let (rows, cols) = (21usize, 121usize);
    let mut grid = Vec::with_capacity(rows * cols);
    for i in 0..rows {
        let s = i as f64 / (rows - 1) as f64;
        let (t0, t1) = (ta0 * (1.0 - s) + tb0 * s, ta1 * (1.0 - s) + tb1 * s);
        for j in 0..cols {
            let w = j as f64 / (cols - 1) as f64;
            grid.push(at(u0 + (u1 - u0) * s, t0 + (t1 - t0) * w));
        }
    }
    let (du, dv) = (f.degree_u, f.degree_v);
    let su = f.knots_u.len() - 2 * du - 1;
    let mut best = None;
    for sv in min_spans.max(1)..=24 {
        let g = crate::ops::fit_surface_params(&grid, rows, cols, du, dv, su.max(1), sv).ok()?;
        let mut dev: f64 = 0.0;
        for i in (0..rows).step_by(2) {
            for j in (0..cols).step_by(3) {
                let (uu, vv) = (i as f64 / (rows - 1) as f64, j as f64 / (cols - 1) as f64);
                dev = dev.max(g.point(uu, vv).distance(grid[i * cols + j]));
            }
        }
        best = Some(g);
        if dev <= tol {
            break;
        }
    }
    let g = best?;
    // contact polylines on the original surfaces, for trimming
    let poly = |s: &NurbsSurface, row: usize| -> Vec<(f64, f64)> {
        let mut guess = None;
        (0..cols)
            .map(|j| {
                let uv = project_uv(s, grid[row * cols + j], guess);
                guess = Some(uv);
                uv
            })
            .collect()
    };
    Some((g.clone(), poly(a, 0), poly(b, rows - 1)))
}

/// Section of a rolling-ball fillet, drawn between the ball's two contacts.
#[derive(Clone, Debug)]
pub enum Section {
    /// The ball's arc (G1 Circular).
    Circular,
    /// Fixed Bezier CVs in the oblique frame of the two tangent lines (G1 Tangent, [`g1_tangent_shape`]).
    Fixed(Vec<(f64, f64)>),
    /// Alias' G2 (m = 2, degree 5) or G3 (m = 3, degree 7) Curvature section, see [`curvature_shape`];
    /// on curved surfaces the inner CVs leave the tangent lines so that the section is curvature
    /// (G2) or curvature-derivative (G3) continuous with each surface.
    Curvature { form: f64, m: usize },
}

impl Section {
    /// Degree of the section (across the fillet).
    pub fn degree(&self) -> usize {
        match self {
            Section::Circular => 5,
            Section::Fixed(v) => v.len() - 1,
            Section::Curvature { m, .. } => 2 * m + 1,
        }
    }

    /// Unit section in the oblique frame for the corner angle `theta` (None for circular).
    pub fn shape(&self, theta: f64) -> Option<Vec<(f64, f64)>> {
        match self {
            Section::Circular => None,
            Section::Fixed(v) => Some(v.clone()),
            Section::Curvature { form, m } => Some(curvature_shape(*form, *m, theta)),
        }
    }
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
fn fillet_core(a: &NurbsSurface, b: &NurbsSurface, radius: f64, side_a: f64, side_b: f64, tol: f64, min_spans: usize, shape: Option<&[(f64, f64)]>) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>), Error> {
    let sec = match shape {
        None => Section::Circular,
        Some(v) => Section::Fixed(v.to_vec()),
    };
    fillet_core_ex(a, b, radius, side_a, side_b, tol, min_spans, &sec, 5)
}

/// [`fillet_core`] with any [`Section`] and a degree along the fillet.
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
pub(crate) fn fillet_core_ex(a: &NurbsSurface, b: &NurbsSurface, radius: f64, side_a: f64, side_b: f64, tol: f64, min_spans: usize, section: &Section, degree_along: usize) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>), Error> {
    let oa = surface_offset(a, radius * side_a)?;
    let ob = surface_offset(b, radius * side_b)?;
    let chains = intersect_surfaces(&oa, &ob, 40);
    let spine = chains.into_iter().max_by_key(|c| c.len()).ok_or_else(|| Error::Invalid("the ball does not fit between the surfaces (try the other sides)".into()))?;
    let centers: Vec<Vec3> = spine.iter().map(|x| x.0).collect();
    if centers.len() < 4 {
        return Err(Error::Invalid("fillet spine too short".into()));
    }
    let mut sections = Vec::new();
    let mut uva = Vec::new();
    let mut uvb = Vec::new();
    let (mut ga, mut gb) = (None, None);
    let mut proto: Option<NurbsCurve> = None;
    for c in &centers {
        let pa = project_uv(a, *c, ga);
        let pb = project_uv(b, *c, gb);
        ga = Some(pa);
        gb = Some(pb);
        let (fa, fb) = (a.point(pa.0, pa.1), b.point(pb.0, pb.1));
        let sec = section_curve(section, a, b, *c, radius, fa, fb, pa, pb)?;
        uva.push(pa);
        uvb.push(pb);
        sections.push(sec.points.clone());
        proto = Some(sec);
    }
    // chord-length stations along the spine; as in Alias, degree 5 along the fillet with the
    // fewest spans that keep the surface within `tol` of the exact ball sections
    let t = crate::ops::chord_params(&centers);
    let proto = proto.unwrap();
    let deg = degree_along.clamp(1, 9).min(centers.len() - 1);
    let max_spans = (centers.len() - deg).clamp(1, 24);
    let samples: Vec<f64> = (0..=8).map(|i| i as f64 / 8.0).collect();
    let mut best = None;
    for spans in min_spans.min(max_spans)..=max_spans {
        let s = loft_sections(&sections, None, &proto, &t, deg, spans)?;
        let mut dev: f64 = 0.0;
        for (k, sec) in sections.iter().enumerate() {
            let arc = NurbsCurve::new(proto.degree, proto.knots.clone(), sec.clone(), proto.weights.clone())?;
            for &u in &samples {
                dev = dev.max(s.point(u, t[k]).distance(arc.point(u)));
            }
        }
        best = Some(s);
        if dev <= tol {
            break;
        }
    }
    Ok((best.unwrap(), uva, uvb))
}

/// One section of a rolling-ball fillet: ball centre `c`, radius `radius`, contacts `fa` on `a` (at
/// `pa`) and `fb` on `b` (at `pb`).
#[allow(clippy::too_many_arguments)]
fn section_curve(section: &Section, a: &NurbsSurface, b: &NurbsSurface, c: Vec3, radius: f64, fa: Vec3, fb: Vec3, pa: (f64, f64), pb: (f64, f64)) -> Result<NurbsCurve, Error> {
    let c = &c;
    let mid_dir = ((fa - *c) + (fb - *c)).normalized(1e-300).unwrap_or_else(|| any_perp((fb - fa).normalized(1e-300).unwrap_or(Vec3::new(1.0, 0.0, 0.0))));
    let sec = match section {
            Section::Circular => arc_three_points(fa, *c + mid_dir * radius, fb, 5, 1)?,
            Section::Curvature { form, m } => {
                let (ra, rb) = match ((fa - *c).normalized(1e-300), (fb - *c).normalized(1e-300)) {
                    (Some(x), Some(y)) => (x, y),
                    _ => return Err(Error::Invalid("degenerate fillet section".into())),
                };
                let half = 0.5 * ra.dot(rb).clamp(-1.0, 1.0).acos();
                if half < 1e-6 || half > std::f64::consts::FRAC_PI_2 - 1e-6 {
                    return Err(Error::Invalid("degenerate fillet section".into()));
                }
                let k = *c + mid_dir * (radius / half.cos());
                let d = radius * half.tan();
                let sh = curvature_shape(*form, *m, std::f64::consts::PI - 2.0 * half);
                let (e1, e2) = ((fa - k) / d, (fb - k) / d);
                let cvs: Vec<Vec3> = sh.iter().map(|&(x, y)| k + e1 * (x * d) + e2 * (y * d)).collect();
                let deg = cvs.len() - 1;
                let h = 0.25 * d;
                let (ta, tb) = (-e1, -e2); // from the contacts toward the corner
                let (na, nb) = (-ra, -rb); // from the contacts toward the ball's centre
                let (a2, a3) = normal_section(a, fa, pa, ta, na, h);
                let (b2, b3) = normal_section(b, fb, pb, tb, nb, h);
                let side_a = curvature_side(&cvs[..=*m], ta, na, a2, a3, deg);
                let rev: Vec<Vec3> = cvs.iter().rev().copied().collect();
                let side_b = curvature_side(&rev[..=*m], tb, nb, b2, b3, deg);
                let mut out = side_a;
                out.extend(side_b.iter().rev());
                NurbsCurve::bezier(out)?
            }
            Section::Fixed(sh) => {
                // corner of the two tangent lines: on the bisector, radius / cos(phi / 2) from the centre
                let (ra, rb) = ((fa - *c).normalized(1e-300), (fb - *c).normalized(1e-300));
                let (ra, rb) = match (ra, rb) { (Some(x), Some(y)) => (x, y), _ => return Err(Error::Invalid("degenerate fillet section".into())) };
                let half = 0.5 * ra.dot(rb).clamp(-1.0, 1.0).acos();
                if half < 1e-6 || half > std::f64::consts::FRAC_PI_2 - 1e-6 {
                    return Err(Error::Invalid("degenerate fillet section".into()));
                }
                let k = *c + mid_dir * (radius / half.cos());
                let d = radius * half.tan();
                let (e1, e2) = ((fa - k) / d, (fb - k) / d);
                NurbsCurve::bezier(sh.iter().map(|&(x, y)| k + e1 * (x * d) + e2 * (y * d)).collect())?
            }
        };
    Ok(sec)
}

/// Unit normal of `s` at (u, v) (d/du x d/dv, the side `surface_offset` uses).
pub(crate) fn unit_normal(s: &NurbsSurface, u: f64, v: f64) -> Option<Vec3> {
    let d = s.derivatives(u, v, 1);
    d[1][0].cross(d[0][1]).normalized(1e-300)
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

/// The radius law of a variable fillet through (position 0..1 along, radius) points: cubic Hermite
/// with Catmull-Rom slopes (linear for two points), constant beyond the outer points (the fillet's
/// cut ends can lie a little beyond them).
pub fn radius_law(pts: &[(f64, f64)], s: f64) -> f64 {
    let n = pts.len();
    if n == 1 {
        return pts[0].1;
    }
    let slope = |k: usize| -> f64 {
        let (i, j) = (k.saturating_sub(1), (k + 1).min(n - 1));
        (pts[j].1 - pts[i].1) / (pts[j].0 - pts[i].0).max(1e-12)
    };
    if s <= pts[0].0 {
        return pts[0].1;
    }
    if s >= pts[n - 1].0 {
        return pts[n - 1].1;
    }
    let k = (0..n - 1).find(|&k| s <= pts[k + 1].0).unwrap_or(n - 2);
    let h = (pts[k + 1].0 - pts[k].0).max(1e-12);
    let f = (s - pts[k].0) / h;
    let (h00, h10, h01, h11) = (2.0 * f.powi(3) - 3.0 * f * f + 1.0, f.powi(3) - 2.0 * f * f + f, -2.0 * f.powi(3) + 3.0 * f * f, f.powi(3) - f * f);
    h00 * pts[k].1 + h10 * h * slope(k) + h01 * pts[k + 1].1 + h11 * h * slope(k + 1)
}

/// [`fillet_variable`] with radii at several positions along the fillet (0 = the start edge, 1 = the
/// end edge), joined smoothly ([`radius_law`]).
#[allow(clippy::type_complexity)]
pub fn fillet_variable_points(a: &NurbsSurface, b: &NurbsSurface, radii: &[(f64, f64)], side_a: f64, side_b: f64) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>), Error> {
    let mut pts: Vec<(f64, f64)> = radii.to_vec();
    pts.sort_by(|x, y| x.0.partial_cmp(&y.0).unwrap_or(std::cmp::Ordering::Equal));
    if pts.is_empty() || pts.iter().any(|p| !(p.1 > 0.0)) {
        return Err(Error::Invalid("fillet radii must be positive".into()));
    }
    let rmin = pts.iter().map(|p| p.1).fold(f64::MAX, f64::min);
    let rmax = pts.iter().map(|p| p.1).fold(0.0, f64::max);
    let law = |s: f64, _na: Vec3, _nb: Vec3| radius_law(&pts, s);
    fillet_law(a, b, rmin, rmax, &law, &Section::Circular, side_a, side_b, 0.0).map(|(f, ua, ub, _)| (f, ua, ub))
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
    let w = width.value();
    if !(w > 0.0) {
        return Err(Error::Invalid("the fillet width must be positive".into()));
    }
    let law = |_s: f64, na: Vec3, nb: Vec3| width.radius(na, nb);
    // the first guess: a right-angled corner; then the radii found there
    let mut est = match width {
        FilletWidth::Chord(c) => (c / 2f64.sqrt(), c / 2f64.sqrt()),
        FilletWidth::Tangent(t) => (t, t),
    };
    let mut last = Err(Error::Invalid("fillet: no result".into()));
    for _ in 0..3 {
        last = fillet_law(a, b, est.0, est.1, &law, section, side_a, side_b, tol);
        match &last {
            Ok((_, _, _, r)) if r.0 >= 0.6 * est.0 && r.1 <= 1.6 * est.1 => break,
            Ok((_, _, _, r)) => est = *r,
            Err(_) => break,
        }
    }
    last
}

/// The ball stations of a fillet whose radius follows `law` (see [`fillet_law`]): the inputs extended, the
/// chord parameters of the spine, the part between the contacts' ends on the originals (t0 .. t1), and per
/// station the ball's centre, radius, contact points and their uv on the extended inputs.
struct LawStations {
    ae: NurbsSurface,
    be: NurbsSurface,
    t: Vec<f64>,
    t0: f64,
    t1: f64,
    moved: Vec<Vec3>,
    radii: Vec<f64>,
    contacts: Vec<(Vec3, Vec3)>,
    uvs: Vec<((f64, f64), (f64, f64))>,
}

#[allow(clippy::type_complexity, clippy::too_many_arguments)]
fn law_stations(a: &NurbsSurface, b: &NurbsSurface, rmin: f64, rmax: f64, law: &dyn Fn(f64, Vec3, Vec3) -> f64, side_a: f64, side_b: f64) -> Result<LawStations, Error> {
    let rm = 0.5 * (rmin + rmax);
    let extend_all = |s: &NurbsSurface| -> Result<NurbsSurface, Error> {
        let mut e = s.clone();
        for edge in ["U0", "U1", "V0", "V1"] {
            e = crate::ops::surface_extend(&e, edge, 2.0 * rmax)?;
        }
        Ok(e)
    };
    let (ae, be) = match (extend_all(a), extend_all(b)) {
        (Ok(x), Ok(y)) => (x, y),
        _ => (a.clone(), b.clone()),
    };
    let oa = surface_offset(&ae, rm * side_a)?;
    let ob = surface_offset(&be, rm * side_b)?;
    let spine = intersect_surfaces(&oa, &ob, 40).into_iter().max_by_key(|c| c.len())
        .ok_or_else(|| Error::Invalid("the ball does not fit between the surfaces (try the other sides)".into()))?;
    let centers: Vec<Vec3> = spine.iter().map(|x| x.0).collect();
    let n = centers.len();
    if n < 6 {
        return Err(Error::Invalid("fillet spine too short".into()));
    }
    // where the mean-radius contacts lie on the original surfaces: s = 0 .. 1 between those ends
    let t = crate::ops::chord_params(&centers);
    let (mut ga, mut gb) = (None, None);
    let mut inside = Vec::with_capacity(n);
    for c in &centers {
        let pa = project_uv(&ae, *c, ga);
        let pb = project_uv(&be, *c, gb);
        ga = Some(pa);
        gb = Some(pb);
        inside.push(!outside(a, ae.point(pa.0, pa.1)) && !outside(b, be.point(pb.0, pb.1)));
    }
    let first = inside.iter().position(|&x| x).ok_or_else(|| Error::Invalid("the fillet does not touch both surfaces".into()))?;
    let last = inside.iter().rposition(|&x| x).unwrap();
    let (t0, t1) = (t[first], t[last].max(t[first] + 1e-9));
    // move every centre onto its own radius
    let (mut ga, mut gb) = (None, None);
    let mut moved = Vec::with_capacity(n);
    let mut radii = Vec::with_capacity(n);
    let mut contacts = Vec::with_capacity(n);
    let mut uvs = Vec::with_capacity(n);
    for k in 0..n {
        let sk = (t[k] - t0) / (t1 - t0);
        let mut r = law(sk, Vec3::new(0.0, 0.0, 1.0), Vec3::new(1.0, 0.0, 0.0)).max(0.05 * rmin);
        let tan = (centers[(k + 1).min(n - 1)] - centers[k.saturating_sub(1)]).normalized(1e-300)
            .ok_or_else(|| Error::Invalid("degenerate fillet spine".into()))?;
        let mut c = centers[k];
        let (mut fa, mut fb) = (c, c);
        let (mut pa, mut pb) = ((0.0, 0.0), (0.0, 0.0));
        for _ in 0..60 {
            pa = project_uv(&ae, c, ga);
            pb = project_uv(&be, c, gb);
            ga = Some(pa);
            gb = Some(pb);
            fa = ae.point(pa.0, pa.1);
            fb = be.point(pb.0, pb.1);
            let (na, nb) = match (unit_normal(&ae, pa.0, pa.1), unit_normal(&be, pb.0, pb.1)) {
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
    Ok(LawStations { ae, be, t, t0, t1, moved, radii, contacts, uvs })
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
    let law = |s: f64, _na: Vec3, _nb: Vec3| radius_law(&pts, s);
    let st = law_stations(a, b, rmin, rmax, &law, side_a, side_b)?;
    Ok((0..st.moved.len())
        .map(|k| ((st.t[k] - st.t0) / (st.t1 - st.t0), st.moved[k], st.contacts[k].0, st.contacts[k].1, st.radii[k]))
        .filter(|x| x.0 >= -1e-9 && x.0 <= 1.0 + 1e-9)
        .collect())
}

/// The fillet whose ball radius at every station is `law(s, na, nb)` (s = 0..1 between the ends of the
/// contacts on the originals, na / nb the unit normals toward the ball at the contacts). `rmin` /
/// `rmax` estimate the radii (extension of the inputs, the starting centre line, the tolerance).
/// Returns the fillet cut to the edges, the contact polylines and the smallest and largest radius used.
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
fn fillet_law(a: &NurbsSurface, b: &NurbsSurface, rmin: f64, rmax: f64, law: &dyn Fn(f64, Vec3, Vec3) -> f64, section: &Section, side_a: f64, side_b: f64, tol: f64) -> Result<(NurbsSurface, Vec<(f64, f64)>, Vec<(f64, f64)>, (f64, f64)), Error> {
    let tol = if tol > 0.0 { tol } else { FILLET_TOL_PER_RADIUS * rmin };
    let LawStations { ae, be, t, t0, t1, moved, radii, contacts, uvs } = law_stations(a, b, rmin, rmax, law, side_a, side_b)?;
    let n = moved.len();
    let mut sections = Vec::with_capacity(n);
    let mut proto = None;
    for k in 0..n {
        let (c, r, (fa, fb), (pa, pb)) = (moved[k], radii[k], contacts[k], uvs[k]);
        let sec = section_curve(section, &ae, &be, c, r, fa, fb, pa, pb)?;
        sections.push(sec.points.clone());
        proto = Some(sec);
    }
    let proto = proto.unwrap();
    let tm = crate::ops::chord_params(&moved);
    let deg = 5.min(n - 1);
    let max_spans = (n - deg).clamp(1, 24);
    let samples: Vec<f64> = (0..=8).map(|i| i as f64 / 8.0).collect();
    let mut best = None;
    for spans in 1..=max_spans {
        let s = loft_sections(&sections, None, &proto, &tm, deg, spans)?;
        let mut dev: f64 = 0.0;
        for (k, sec) in sections.iter().enumerate() {
            let arc = NurbsCurve::new(proto.degree, proto.knots.clone(), sec.clone(), proto.weights.clone())?;
            for &u in &samples {
                dev = dev.max(s.point(u, tm[k]).distance(arc.point(u)));
            }
        }
        best = Some(s);
        if dev <= tol {
            break;
        }
    }
    let f = best.unwrap();
    // the radii between the ends on the originals
    let used: Vec<f64> = (0..n).filter(|&k| t[k] >= t0 - 1e-12 && t[k] <= t1 + 1e-12).map(|k| radii[k]).collect();
    let rr = (used.iter().copied().fold(f64::MAX, f64::min), used.iter().copied().fold(0.0, f64::max));
    let (g, ua, ub) = fillet_to_edges(&f, a, b, tol, 1).ok_or_else(|| Error::Invalid("variable fillet: could not cut it to the surface edges".into()))?;
    Ok((g, ua, ub, rr))
}

/// Solve the 4 x 4 system m x = r by Gaussian elimination with partial pivoting.
fn solve4(mut m: [[f64; 4]; 4], mut r: [f64; 4]) -> Option<[f64; 4]> {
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
        let mut e = s.clone();
        for edge in ["U0", "U1", "V0", "V1"] {
            match crate::ops::surface_extend(&e, edge, len) {
                Ok(x) => e = x,
                Err(_) => return s.clone(),
            }
        }
        e
    };
    let (ae, be, ce) = (ext(a, 2.0 * r0), ext(b, 2.0 * r0), ext(c, 2.0 * r0));
    // the centre line of a ball of that radius between a and b (a and c may be parallel, as rib walls)
    let oa = surface_offset(&ae, r0 * side_a)?;
    let ob = surface_offset(&be, r0 * side_b)?;
    let spine = intersect_surfaces(&oa, &ob, 40).into_iter().max_by_key(|x| x.len())
        .ok_or_else(|| Error::Invalid("no ball fits between the surfaces (try the other sides)".into()))?;
    let centers: Vec<Vec3> = spine.iter().map(|x| x.0).collect();
    let n = centers.len();
    if n < 6 {
        return Err(Error::Invalid("bridge fillet spine too short".into()));
    }
    let (mut ga, mut gb, mut gc) = (None, None, None);
    let mut sections = Vec::with_capacity(n);
    let mut moved = Vec::with_capacity(n);
    let mut proto = None;
    let (mut rmin, mut rmax) = (f64::MAX, 0.0_f64);
    for k in 0..n {
        let tan = (centers[(k + 1).min(n - 1)] - centers[k.saturating_sub(1)]).normalized(1e-300)
            .ok_or_else(|| Error::Invalid("degenerate bridge fillet spine".into()))?;
        let (mut x, mut r) = (centers[k], r0);
        let (mut fa, mut fb, mut fc) = (x, x, x);
        let mut ok = false;
        for _ in 0..60 {
            let pa = project_uv(&ae, x, ga);
            let pbb = project_uv(&be, x, gb);
            let pc = project_uv(&ce, x, gc);
            ga = Some(pa);
            gb = Some(pbb);
            gc = Some(pc);
            fa = ae.point(pa.0, pa.1);
            fb = be.point(pbb.0, pbb.1);
            fc = ce.point(pc.0, pc.1);
            let (na, nb, nc) = match (unit_normal(&ae, pa.0, pa.1), unit_normal(&be, pbb.0, pbb.1), unit_normal(&ce, pc.0, pc.1)) {
                (Some(p), Some(q), Some(s)) => (p * side_a, q * side_b, s * side_c),
                _ => break,
            };
            // n . x - r = n . f  (x at distance r from each tangent plane), tan . x = tan . start
            let m = [[na.x, na.y, na.z, -1.0], [nb.x, nb.y, nb.z, -1.0], [nc.x, nc.y, nc.z, -1.0], [tan.x, tan.y, tan.z, 0.0]];
            let rhs = [na.dot(fa), nb.dot(fb), nc.dot(fc), tan.dot(centers[k])];
            let Some(s) = solve4(m, rhs) else { break };
            let nx = Vec3::new(s[0], s[1], s[2]);
            let step = nx.distance(x) + (s[3] - r).abs();
            x = nx;
            r = s[3];
            if !(r > 0.0) {
                break;
            }
            if step < 1e-12 * (1.0 + x.norm()) {
                ok = true;
                break;
            }
        }
        if !ok || !(r > 0.0) {
            return Err(Error::Invalid("no ball touches all three surfaces here (try the other sides)".into()));
        }
        if !outside(a, fa) && !outside(c, fc) {      // the radius range of the part that is kept
            rmin = rmin.min(r);
            rmax = rmax.max(r);
        }
        let sec = arc_three_points(fa, fb, fc, 5, 1)?;
        sections.push(sec.points.clone());
        proto = Some(sec);
        moved.push(x);
    }
    if rmin > rmax {
        return Err(Error::Invalid("the bridge fillet does not touch the first and third surfaces".into()));
    }
    let proto = proto.unwrap();
    let tm = crate::ops::chord_params(&moved);
    let deg = 5.min(n - 1);
    let max_spans = (n - deg).clamp(1, 24);
    // the fit tolerance: given (Alias: the construction tolerance, 0.01 mm), else relative to the radius
    let tol = if tol > 0.0 { tol } else { FILLET_TOL_PER_RADIUS * rmin };
    let samples: Vec<f64> = (0..=8).map(|i| i as f64 / 8.0).collect();
    let mut best = None;
    for spans in 1..=max_spans {
        let s = loft_sections(&sections, None, &proto, &tm, deg, spans)?;
        let mut dev: f64 = 0.0;
        for (k, sec) in sections.iter().enumerate() {
            let arc = NurbsCurve::new(proto.degree, proto.knots.clone(), sec.clone(), proto.weights.clone())?;
            for &u in &samples {
                dev = dev.max(s.point(u, tm[k]).distance(arc.point(u)));
            }
        }
        best = Some(s);
        if dev <= tol {
            break;
        }
    }
    let f = best.unwrap();
    let (g, ua, uc) = fillet_to_edges(&f, a, c, tol, 1).ok_or_else(|| Error::Invalid("bridge fillet: could not cut it to the surface edges".into()))?;
    Ok((g, ua, uc, rmin, rmax))
}

/// Fit tolerance of the fillet surface, relative to the radius (0.01 for radius 10, as Alias'
/// default 0.01 mm construction tolerance with its default 10 mm radius).
pub const FILLET_TOL_PER_RADIUS: f64 = 1e-3;

/// Ruled surface between two curves.
pub fn ruled(a: &NurbsCurve, b: &NurbsCurve) -> Result<NurbsSurface, Error> {
    crate::surfaces::skin(&[a.clone(), b.clone()])
}
