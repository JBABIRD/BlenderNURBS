// SPDX-License-Identifier: Apache-2.0
//! Surface Fillet between two sets of surfaces (Alias: Surface Fillet with several surfaces picked
//! for each side), with the section types G1 Circular, G1 Tangent, G2 and G3 Curvature and Alias'
//! Explicit Control (degree along and across, spans along) and Surface Type (one surface, one per
//! pair of input surfaces, or Bezier surfaces: one per span).
//!
//! The ball rolls along every pair (surface of set A, surface of set B) on the inputs extended
//! beyond their edges. A pair counts where both contacts lie on the original surfaces and the ball
//! does not cut into another input; the pieces of the pairs are joined into chains where they meet
//! (a contact passes from one input to its neighbour). At the ends of a chain the fillet runs out to
//! the edges of the inputs as with two surfaces: each end runs from the edge of the A surface to the
//! edge of the B surface. A chain is fitted as one surface (knots at the joins), then split at the
//! joins (Multiple) or at every knot (Bezier).

use crate::arc::circle_through;
use crate::build::{close_tol, closer, nearer, contact_miss, extend_open, is_closer, is_fine, ball_radius_for_center, center_at, CENTER_VARIES, fillet_core_ex, law_strip, more_spans, most_spans, shape_mid_radius, unit_normal, variable_law, CenterFix, FilletStation, Section, VariableKind,
                   FILLET_ANGLE_TOL_DEG, FILLET_TOL_PER_RADIUS, CLOSE_COLS, SEEK_CORE, SHORT};
use crate::diagnose::Loops;
use crate::fillet_flow::{at, leave, reach, valid_run, Face, Flow, Flows, Part, Track, ROWS};
use crate::iges_read::project_uv;
use crate::ops::{closed_directions, fit_curve_knots, project_wrap, seam_ends, surface_split, surface_to_bezier};
use crate::surface::NurbsSurface;
use crate::vec3::Vec3;
use crate::Error;

/// Alias' Surface Type of the result.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum FilletSurfaceType {
    /// One surface per chain.
    Single,
    /// One surface per pair of input surfaces (Alias default).
    Multiple,
    /// One single-span (Bezier) surface per span along.
    Bezier,
    /// Not a choice of the tool: every stretch between two joints fitted by itself, joints square to the fillet, so that each
    /// follows its sections as closely as `tol` asks (the add-on's Single Span fits its patches to them).
    Strips,
}

/// Options of [`fillet_sets`].
#[derive(Clone, Debug)]
pub struct FilletOptions {
    pub section: Section,
    /// Ball radius, or the radius of curvature in the middle of the section when `center` is set
    /// (G1 Tangent / G2 / G3 with Specify = Center Radius).
    pub radius: f64,
    pub center: bool,
    /// Degree along the fillet (Alias' U degree).
    pub degree_along: usize,
    /// Degree across (Alias' V degree); 0 or less than the section needs = the section's degree.
    pub degree_across: usize,
    /// Spans along each piece; 0 = the fewest within `tol`.
    pub spans_along: usize,
    pub max_spans: usize,
    /// Fit tolerance; 0 = 0.001 x radius.
    pub tol: f64,
    pub surface_type: FilletSurfaceType,
    /// Trim loops (uv) of the inputs of set A / set B, by index; missing or empty = untrimmed. A contact
    /// counts only inside its surface's trim (Alias: the fillet runs to the trimmed edges).
    pub trims_a: Vec<Loops>,
    pub trims_b: Vec<Loops>,
    /// Flow Control and Modify Range; None: the ends and joints of before v0.443.0.
    pub flows: Option<Flows>,
}

impl Default for FilletOptions {
    fn default() -> Self {
        FilletOptions {
            section: Section::Circular,
            radius: 10.0,
            center: false,
            degree_along: 5,
            degree_across: 0,
            spans_along: 0,
            max_spans: 24,
            tol: 0.0,
            surface_type: FilletSurfaceType::Multiple,
            trims_a: Vec::new(),
            trims_b: Vec::new(),
            flows: None,
        }
    }
}

/// One fillet surface of the result: its chain, and the contact polylines (uv) on the inputs it
/// touches: (on set A?, index in its set, polyline).
#[derive(Clone, Debug)]
pub struct FilletPiece {
    pub surface: NurbsSurface,
    pub chain: usize,
    pub contacts: Vec<(bool, usize, Vec<(f64, f64)>)>,
}

/// A pair's ball fillet on the extended inputs, and the part of it that counts.
struct Raw {
    i: usize,
    j: usize,
    f: NurbsSurface,
    t0: f64,
    t1: f64,
}

fn faces<'a>(srfs: &'a [NurbsSurface], trims: &'a [Loops]) -> Vec<Face<'a>> {
    srfs.iter()
        .enumerate()
        .map(|(k, s)| Face { s, loops: trims.get(k).map(|l| l.as_slice()).unwrap_or(&[]) })
        .collect()
}

/// Fillet between the surface sets `a` and `b`; `sides_a[i]` / `sides_b[j]` (+1 / -1) choose the
/// side of each surface (along its normal) the ball rolls on.
pub fn fillet_sets(a: &[NurbsSurface], b: &[NurbsSurface], sides_a: &[f64], sides_b: &[f64], o: &FilletOptions) -> Result<Vec<FilletPiece>, Error> {
    if o.surface_type == FilletSurfaceType::Strips {
        return finely_for(o, || sets(a, b, sides_a, sides_b, o, None)).map(|x| x.0);
    }
    TURNED.set(0.0);
    SHORT.set(false);
    let mut first = sets(a, b, sides_a, sides_b, o, None).map(|x| x.0);
    let turned = TURNED.get();
    if first.is_ok() && SHORT.get() && turned > FILLET_ANGLE_TOL_DEG && !SEEK_CORE.get() {
        // the usual most spans did not do: built once more with more of them and the angle tolerance looked for too
        SEEK_CORE.set(true);
        TURNED.set(0.0);
        let again = sets(a, b, sides_a, sides_b, o, None).map(|x| x.0);
        SEEK_CORE.set(false);
        // (a kink between or in the inputs stays, however many spans)
        if again.is_ok() && TURNED.get() < 0.5 * turned {
            first = again;
        }
    }
    let (miss, again) = (|f: &Vec<FilletPiece>| miss(f, a, b, o), || sets(a, b, sides_a, sides_b, o, None).map(|x| x.0));
    first.map(|f| closer(f, &miss, &again)).map(|f| if o.flows.is_some() { nearer(f, &miss, &again) } else { f })
}

/// [`contact_miss`] over the pieces of a set fillet, each against the inputs it touches (the largest of all).
fn miss(pieces: &[FilletPiece], a: &[NurbsSurface], b: &[NurbsSurface], o: &FilletOptions) -> (f64, f64) {
    if o.surface_type == FilletSurfaceType::Bezier && !o.section.knots_across().is_empty() {
        return (0.0, 0.0);              // (their long edges lie on each other)
    }
    let near = FILLET_TOL_PER_RADIUS * o.radius;
    let mut on: (Vec<&NurbsSurface>, Vec<&NurbsSurface>) = (Vec::new(), Vec::new());
    let mut worst: (f64, f64) = (0.0, 0.0);
    for p in pieces {
        if !p.contacts.is_empty() {     // (Bezier: given with the first surface of each piece)
            let of = |set_a: bool, s: &'_ [NurbsSurface]| -> Vec<usize> { p.contacts.iter().filter(|c| c.0 == set_a && c.1 < s.len()).map(|c| c.1).collect() };
            on = (of(true, a).into_iter().map(|i| &a[i]).collect(), of(false, b).into_iter().map(|i| &b[i]).collect());
        }
        let m = contact_miss(&p.surface, &on.0, &on.1, !matches!(o.section, Section::Fixed(_)), near);
        worst = (worst.0.max(m.0), worst.1.max(m.1));
    }
    worst
}

thread_local! {
    /// The largest angle (degrees) between the fitted chains and their inputs along the contacts, see [`contact_angle`].
    static TURNED: std::cell::Cell<f64> = const { std::cell::Cell::new(0.0) };
}

/// The largest angle in degrees between the normals of a fitted chain `g` (its pieces between `bounds`) and of the inputs at the
/// contacts `contacts_of`; a G0 section (more than 5 deg) and contacts beyond the inputs' edges do not count.
#[allow(clippy::type_complexity)]
fn contact_angle(g: &NurbsSurface, bounds: &[f64], contacts_of: &[Vec<(bool, usize, Vec<(f64, f64)>)>], a: &[NurbsSurface], b: &[NurbsSurface]) -> f64 {
    let ((u0, u1), (v0, v1)) = (g.domain_u(), g.domain_v());
    let mut worst: f64 = 0.0;
    for (k, contacts) in contacts_of.iter().enumerate() {
        for (on_a, i, line) in contacts {
            let (s, u) = if *on_a { (&a[*i], u0) } else { (&b[*i], u1) };
            for (m, &uv) in line.iter().enumerate() {
                let t = bounds[k] + (bounds[k + 1] - bounds[k]) * m as f64 / (line.len() - 1).max(1) as f64;
                let v = v0 + (v1 - v0) * t;
                if crate::build::outside(s, g.point(u, v)) {
                    continue;
                }
                if let (Some(x), Some(y)) = (unit_normal(g, u, v), unit_normal(s, uv.0, uv.1)) {
                    let w = x.angle_deg(y);
                    let w = w.min(180.0 - w);
                    if w <= 5.0 {
                        worst = worst.max(w);
                    }
                }
            }
        }
    }
    worst
}

/// `Strips`: the balls' own fits as close as their sections stand too.
fn finely_for<T>(o: &FilletOptions, f: impl FnOnce() -> T) -> T {
    if o.surface_type == FilletSurfaceType::Strips { crate::build::finely(f) } else { f() }
}

/// [`fillet_sets`] with a variable radius (Alias' Variable Fillets with several surfaces on a side): the ball's radius
/// follows the radius points `radii` (position 0 .. 1 along the whole chain, radius; [`crate::build::radius_law`]). The chains are found
/// with a ball of the mean radius (circular sections); then every piece is built again along that ball's centre line with each
/// centre moved onto the radius of its place along the chain (the arc length of the centre line, 0 where both contacts of
/// the chain's first piece start to lie on their faces, 1 where those of its last end), with the sections of `o.section`;
/// the chain is then joined and cut (Flow Control) as with a constant radius. `o.radius` and `o.center` are not used (the
/// points are the ball's radius). Plain geometry, not compared with Alias. Returns also the stations of every chain
/// (chain, (position, centre, contact a, contact b, radius)) for the radius manipulators.
#[allow(clippy::type_complexity)]
pub fn fillet_sets_variable(a: &[NurbsSurface], b: &[NurbsSurface], sides_a: &[f64], sides_b: &[f64], o: &FilletOptions, radii: &[(f64, f64)]) -> Result<(Vec<FilletPiece>, Vec<(usize, FilletStation)>), Error> {
    fillet_sets_variable_kind(a, b, sides_a, sides_b, o, radii, VariableKind::Ball)
}

/// [`fillet_sets_variable`] whose points are what `kind` says, at every station from its own corner (the one-surface
/// [`crate::build::fillet_variable_kind`]'s rule along the whole chain): Center Radius (the section's middle radius, on curved
/// inputs corrected per station as the constant fillet corrects its ball), Chordal Length / Tangent Length (Arc (Chord)). The
/// chains are found with the ball such a point gives in a right-angled corner. Plain geometry, not compared with Alias.
#[allow(clippy::type_complexity)]
pub fn fillet_sets_variable_kind(a: &[NurbsSurface], b: &[NurbsSurface], sides_a: &[f64], sides_b: &[f64], o: &FilletOptions, radii: &[(f64, f64)], kind: VariableKind)
                                 -> Result<(Vec<FilletPiece>, Vec<(usize, FilletStation)>), Error> {
    let mut pts: Vec<(f64, f64)> = radii.to_vec();
    pts.sort_by(|x, y| x.0.total_cmp(&y.0));
    if pts.is_empty() || pts.iter().any(|p| !(p.1 > 0.0)) {
        return Err(Error::Invalid("fillet radii must be positive".into()));
    }
    let first = finely_for(o, || sets(a, b, sides_a, sides_b, o, Some((&pts, kind))));
    if o.surface_type == FilletSurfaceType::Strips {
        return first;
    }
    let (miss, again) = (|f: &(Vec<FilletPiece>, Vec<(usize, FilletStation)>)| miss(&f.0, a, b, o), || sets(a, b, sides_a, sides_b, o, Some((&pts, kind))));
    first.map(|f| closer(f, &miss, &again)).map(|f| if o.flows.is_some() { nearer(f, &miss, &again) } else { f })
}

/// [`fillet_sets`]; `law`: the sorted radius points of [`fillet_sets_variable_kind`] and what they are (None: one radius, as before).
#[allow(clippy::type_complexity)]
fn sets(a: &[NurbsSurface], b: &[NurbsSurface], sides_a: &[f64], sides_b: &[f64], o: &FilletOptions, law: Option<(&[(f64, f64)], VariableKind)>) -> Result<(Vec<FilletPiece>, Vec<(usize, FilletStation)>), Error> {
    if a.is_empty() || b.is_empty() || sides_a.len() != a.len() || sides_b.len() != b.len() {
        return Err(Error::Invalid("fillet: give at least one surface on each side".into()));
    }
    let (fa, fb) = (faces(a, &o.trims_a), faces(b, &o.trims_b));
    let shaped = !matches!(o.section, Section::Circular);
    // a variable radius: the smallest and largest point; the chains are found with circular sections
    // (other kinds than the ball's radius: the balls their smallest and largest point give in a right-angled corner)
    let span = law.map(|(p, kind)| match kind {
        VariableKind::Ball => (p.iter().map(|x| x.1).fold(f64::MAX, f64::min), p.iter().map(|x| x.1).fold(0.0, f64::max)),
        _ => variable_law(p, kind, &o.section).1,
    });
    let tol = if o.tol > 0.0 { o.tol } else if let Some((rmin, _)) = span { FILLET_TOL_PER_RADIUS * rmin } else { FILLET_TOL_PER_RADIUS * o.radius };
    // (built again for the angle tolerance: the fits along test positions only)
    let tol = close_tol(if SEEK_CORE.get() { 0.2 * tol } else { tol });
    let mut first = if law.is_some() { Section::Circular } else { o.section.clone() };
    // the ball radius: with Center Radius from the corner angle in the middle (as G1 Tangent)
    let rho = if let Some((rmin, rmax)) = span {
        0.5 * (rmin + rmax)
    } else if shaped && o.center {
        let raws = pieces(&fa, &fb, sides_a, sides_b, o.radius, &Section::Circular, tol, 5)?;
        // the ball that gives the Center Radius at `t` along a piece
        let ball = |r: &Raw, t: f64| -> Option<(f64, Option<Section>)> {
            let (pa, pm, pb) = (at(&r.f, 0.0, t), at(&r.f, 0.5, t), at(&r.f, 1.0, t));
            let chord = pb.distance(pa);
            let sag = pm.distance((pa + pb) * 0.5);
            let phi = 4.0 * (2.0 * sag / chord.max(1e-300)).atan();
            if !(phi > 1e-3 && phi < std::f64::consts::PI - 1e-3) {
                return None;
            }
            let theta = std::f64::consts::PI - phi;
            let d = o.radius / shape_mid_radius(&o.section.shape(theta)?, theta);
            let planar = d / (phi / 2.0).tan();
            // on curved inputs the section's own middle radius (Alias 2027.1): solved at the station
            if let Some((x, sec)) = center_at(fa[r.i].s, fb[r.j].s, &o.section, o.radius, (pa + pb) * 0.5) {
                return Some((x, Some(sec)));
            }
            Some((ball_radius_for_center(fa[r.i].s, fb[r.j].s, &o.section, o.radius, (pa + pb) * 0.5, planar).unwrap_or(planar), None))
        };
        let r = raws
            .iter()
            .max_by(|x, y| (x.t1 - x.t0).total_cmp(&(y.t1 - y.t0)))
            .ok_or_else(|| Error::Invalid("the ball does not fit between the surfaces (try the other sides)".into()))?;
        let (middle, own) = ball(r, 0.5 * (r.t0 + r.t1)).ok_or_else(|| Error::Invalid("the surfaces meet almost tangentially: no fillet with this section".into()))?;
        // Alias 2027.1 holds the Center Radius at every station (2026-12-23, alias_check/FILLET_VARIABLE_2027.md): where the corner's
        // angle changes the ball does too
        {
            let varies = raws.iter().any(|r| [0.02, 0.25, 0.5, 0.75, 0.98].iter().any(|q| ball(r, r.t0 + (r.t1 - r.t0) * q).is_some_and(|x| (x.0 / middle - 1.0).abs() > CENTER_VARIES)));
            if varies {
                return sets(a, b, sides_a, sides_b, o, Some((&[(0.0, o.radius), (1.0, o.radius)], VariableKind::Center)));
            }
        }
        first = own.unwrap_or(first);
        middle
    } else {
        o.radius
    };
    let mut raws = pieces(&fa, &fb, sides_a, sides_b, rho, &first, tol, 5)?;
    if raws.is_empty() {
        return Err(Error::Invalid("the ball does not fit between the surfaces (try the other sides)".into()));
    }
    // join the pieces into chains: an end meets another piece's end where both contacts coincide
    let end_pts = |r: &Raw, e: usize| {
        let t = if e == 0 { r.t0 } else { r.t1 };
        (at(&r.f, 0.0, t), at(&r.f, 1.0, t))
    };
    let near = 0.05 * rho;
    let mut link: Vec<[Option<(usize, usize)>; 2]> = vec![[None, None]; raws.len()];
    for p in 0..raws.len() {
        for e in 0..2 {
            let (pa, pb) = end_pts(&raws[p], e);
            let mut best: Option<(f64, usize, usize)> = None;
            for q in 0..raws.len() {
                if q == p {
                    continue;
                }
                for e2 in 0..2 {
                    let (qa, qb) = end_pts(&raws[q], e2);
                    let d = pa.distance(qa) + pb.distance(qb);
                    if d < near && best.is_none_or(|x| d < x.0) {
                        best = Some((d, q, e2));
                    }
                }
            }
            link[p][e] = best.map(|x| (x.1, x.2));
        }
    }
    // two pieces on a common input that end at a crease between their other inputs: their balls there are apart (by the radius x
    // the crease's angle), but the two fillets run through each other. They go on in one chain, each fitted by itself up to that line
    // (1.75 x radius: a crease of up to about 120 degrees; past that the line is farther off than the pieces run on)
    // (a low crease leaves the ends nearer than `near`: from about 0.7 degrees on it is one too, not a smooth joint)
    for p in 0..raws.len() {
        for e in 0..2 {
            let Some((q, e2)) = link[p][e] else { continue };
            if link[q][e2] != Some((p, e)) || (raws[p].i != raws[q].i && raws[p].j != raws[q].j) {
                continue;
            }
            let (x, y) = (end_pts(&raws[p], e), end_pts(&raws[q], e2));
            if x.0.distance(y.0).max(x.1.distance(y.1)) > 0.012 * rho && crossing(&raws[p], e, &raws[q], e2, rho, near, &[0.0, 0.5, 1.0]).is_some() {
                (link[p][e], link[q][e2]) = (None, None);
            }
        }
    }
    let mut creased = vec![[false, false]; raws.len()];
    for p in 0..raws.len() {
        for e in 0..2 {
            let mut best: Option<(f64, usize, usize)> = None;
            for q in 0..raws.len() {
                for e2 in 0..2 {
                    if q == p || link[p][e].is_some() || link[q][e2].is_some() || (raws[p].i != raws[q].i && raws[p].j != raws[q].j) {
                        continue;
                    }
                    let (x, y) = (end_pts(&raws[p], e), end_pts(&raws[q], e2));
                    let d = x.0.distance(y.0).max(x.1.distance(y.1));
                    if d < 1.75 * rho && best.is_none_or(|b| d < b.0) && crossing(&raws[p], e, &raws[q], e2, rho, near, &[0.0, 0.5, 1.0]).is_some() {
                        best = Some((d, q, e2));
                    }
                }
            }
            if let Some((_, q, e2)) = best {
                (link[p][e], link[q][e2]) = (Some((q, e2)), Some((p, e)));
                (creased[p][e], creased[q][e2]) = (true, true);
            }
        }
    }
    // walk the chains from their free ends (then any closed loops)
    let mut used = vec![false; raws.len()];
    let mut chains: Vec<Vec<(usize, bool)>> = Vec::new(); // (piece, reversed)
    let mut starts: Vec<(usize, usize)> = Vec::new();
    for p in 0..raws.len() {
        for e in 0..2 {
            if link[p][e].is_none() {
                starts.push((p, e));
            }
        }
    }
    for p in 0..raws.len() {
        starts.push((p, 0));
    }
    for (p, e) in starts {
        if used[p] {
            continue;
        }
        let mut chain = Vec::new();
        let (mut cur, mut enter) = (p, e);
        loop {
            used[cur] = true;
            chain.push((cur, enter == 1));
            let exit = 1 - enter;
            match link[cur][exit] {
                Some((q, e2)) if !used[q] => {
                    cur = q;
                    enter = e2;
                }
                _ => break,
            }
        }
        chains.push(chain);
    }
    // (a section with inner knots keeps its degree: raised it would need them twice)
    let du = if o.section.knots_across().is_empty() { o.degree_across.max(o.section.degree()).min(9) } else { o.section.degree() };
    let dv = o.degree_along.clamp(1, 9);
    let mut out = Vec::new();
    let mut stations = Vec::new();
    // (variable radius: the inputs as the flows carried them on, per piece)
    let mut carried: Vec<Option<(NurbsSurface, NurbsSurface)>> = vec![None; raws.len()];
    for (ci, chain) in chains.iter().enumerate() {
        // a chain that runs back into its start (round a pipe of several surfaces) has no free ends
        let ((p0, rev0), (p1, rev1)) = (chain[0], chain[chain.len() - 1]);
        let ring = chain.len() > 1 && link[p1][if rev1 { 0 } else { 1 }] == Some((p0, if rev0 { 1 } else { 0 }));
        let flows = o.flows.filter(|_| !ring);
        if let Some(flows) = flows {
            // the free ends: the inputs carried on as far as the flow needs
            for (n, &(p, rev)) in [(0, &chain[0]), (1, &chain[chain.len() - 1])] {
                let mut wanted = [false, false];
                wanted[if rev { 1 - n } else { n }] = true;
                if chain.len() == 1 {
                    if n == 1 {
                        break;
                    }
                    wanted = [true, true];
                }
                let Raw { i, j, t0, .. } = raws[p];
                let made = std::cell::RefCell::new(Vec::new());
                let ball = |ae: &NurbsSurface, be: &NurbsSurface| {
                    let f = fillet_core_ex(ae, be, rho, sides_a[i], sides_b[j], tol, 1, &first, 5, Some(&|p, q| fa[i].holds(p) && fb[j].holds(q))).ok().map(|r| r.0);
                    if let (Some(f), true) = (&f, law.is_some()) {
                        made.borrow_mut().push((f.clone(), ae.clone(), be.clone()));
                    }
                    f
                };
                let Some(mut f) = reach(fa[i], fb[j], 2.0 * rho, &flows, wanted, &ball) else { continue };
                let Some((r0, r1)) = valid_run(&f, fa[i], fb[j], 480) else { continue };
                let was = at(&raws[p].f, 0.5, t0);
                let turned = at(&f, 0.5, r1).distance(was) < at(&f, 0.5, r0).distance(was);
                if law.is_some() {
                    carried[p] = made.borrow().iter().find(|m| m.0 == f).map(|m| (m.1.clone(), m.2.clone()));
                }
                if turned {
                    f = f.reversed_v();
                }
                raws[p] = Raw { i, j, f, t0: if turned { 1.0 - r1 } else { r0 }, t1: if turned { 1.0 - r0 } else { r1 } };
            }
        }
        if let (Some((pts, kind)), Some((rmin, _))) = (law, span) {
            let st = vary_chain(&fa, &fb, sides_a, sides_b, &mut raws, &carried, chain, rho, pts, kind, rmin, &o.section, tol)?;
            stations.extend(st.into_iter().map(|x| (ci, x)));
        }
        // (at a crease a new surface starts: each part of the chain by itself, up to the line where the two run through each other)
        let cut_after = |c: &(usize, bool)| creased[c.0][if c.1 { 0 } else { 1 }];
        let mut chain = chain.clone();
        let cuts = chain.iter().filter(|c| cut_after(c)).count();
        if ring && cuts > 0 {
            while !cut_after(&chain[chain.len() - 1]) {
                chain.rotate_left(1);
            }
        }
        let rows: Vec<f64> = (0..ROWS).map(|i| i as f64 / (ROWS - 1) as f64).collect();
        let mut ends: Creases = vec![[None, None]; raws.len()];
        for c in chain.iter().filter(|c| cut_after(c)) {
            let (p, e) = (c.0, if c.1 { 0 } else { 1 });
            if let Some((q, e2)) = link[p][e] {
                let (lp, lq) = crossing(&raws[p], e, &raws[q], e2, rho, near, &rows).ok_or_else(|| Error::Invalid("the fillets do not meet at the crease of their surfaces".into()))?;
                (ends[p][e], ends[q][e2]) = (Some(lp), Some(lq));
            }
        }
        for part in chain.split_inclusive(cut_after) {
            match flows.or(o.flows.filter(|_| cuts > 0)) {
                Some(flows) => out.extend(flow_chain(&fa, &fb, &raws, part, ci, du, dv, tol, o, &flows, &ends)?),
                None => out.extend(fit_chain(a, b, &raws, part, ring && cuts == 0, ci, du, dv, tol, o, &ends)?),
            }
        }
    }
    // (where the tangent planes at the contacts are almost one, their corner lies hundreds of radii away and so does the section)
    if out.iter().any(|x| strays(&x.surface, a.iter().chain(b))) {
        return Err(Error::Invalid("the ball does not fit between the surfaces (try the other sides)".into()));
    }
    Ok((out, stations))
}

/// Does `f` reach farther out of the box round the surfaces `inputs` than that box is large?
fn strays<'a>(f: &NurbsSurface, inputs: impl Iterator<Item = &'a NurbsSurface>) -> bool {
    let (mut lo, mut hi) = ([f64::MAX; 3], [f64::MIN; 3]);
    for p in inputs.flat_map(|s| s.points.iter()) {
        for (k, x) in [p.x, p.y, p.z].into_iter().enumerate() {
            (lo[k], hi[k]) = (lo[k].min(x), hi[k].max(x));
        }
    }
    let size = (0..3).map(|k| (hi[k] - lo[k]).powi(2)).sum::<f64>().sqrt();
    (0..=40).flat_map(|i| [0.0, 0.5, 1.0].map(|u| at(f, u, i as f64 / 40.0))).any(|p| [p.x, p.y, p.z].into_iter().enumerate().any(|(k, x)| x < lo[k] - size || x > hi[k] + size))
}

/// Where a piece ends at a crease: per piece and end its along parameter at every row across.
type Creases = Vec<[Option<Vec<f64>>; 2]>;

/// The line where two pieces run through each other near their ends `e` and `e2`: for each its along parameters at the places `rows`
/// across (0 .. 1); None when they do not come within `near` of each other there.
#[allow(clippy::type_complexity)]
fn crossing(p: &Raw, e: usize, q: &Raw, e2: usize, rho: f64, near: f64, rows: &[f64]) -> Option<(Vec<f64>, Vec<f64>)> {
    let mut out = (Vec::with_capacity(rows.len()), Vec::with_capacity(rows.len()));
    let (t0, u0) = (if e == 0 { p.t0 } else { p.t1 }, if e2 == 0 { q.t0 } else { q.t1 });
    for &s in rows {
        // a window of twice the radius along each, made smaller round the nearest pair
        let width = |f: &NurbsSurface, t: f64| {
            let h = if t > 0.5 { -1e-3 } else { 1e-3 };
            2.0 * rho * 1e-3 / at(f, s, t).distance(at(f, s, t + h)).max(1e-300)
        };
        let (mut t, mut u, mut wt, mut wu, mut best) = (t0, u0, width(&p.f, t0), width(&q.f, u0), f64::MAX);
        while wt > 1e-10 || wu > 1e-10 {
            let pts = |f: &NurbsSurface, t: f64, w: f64| -> Vec<(f64, Vec3)> {
                (-4..=4).map(|m| (t + w * m as f64 / 4.0).clamp(0.0, 1.0)).map(|x| (x, at(f, s, x))).collect()
            };
            let (a, b) = (pts(&p.f, t, wt), pts(&q.f, u, wu));
            for x in &a {
                for y in &b {
                    let d = x.1.distance(y.1);
                    if d < best {
                        (best, t, u) = (d, x.0, y.0);
                    }
                }
            }
            wt *= 0.6;
            wu *= 0.6;
        }
        if best > near {
            return None;
        }
        out.0.push(t);
        out.1.push(u);
    }
    Some(out)
}

/// Variable radius: every piece of `chain` built again along the centre line of its ball of radius `rho` (circular sections),
/// each centre moved onto the radius of the law `pts` at its place along the whole chain (see [`fillet_sets_variable`]); the
/// pieces' usable runs are found again. `carried`: the inputs as the flows carried them on (else extended by 2 `rho` as
/// [`pieces`] does). Returns the stations between the chain's ends in its order.
#[allow(clippy::too_many_arguments)]
fn vary_chain(fa: &[Face], fb: &[Face], sides_a: &[f64], sides_b: &[f64], raws: &mut [Raw], carried: &[Option<(NurbsSurface, NurbsSurface)>], chain: &[(usize, bool)], rho: f64,
              pts: &[(f64, f64)], kind: VariableKind, rmin: f64, section: &Section, tol: f64) -> Result<Vec<FilletStation>, Error> {
    let (law, _) = variable_law(pts, kind, section);
    let fix = CenterFix { section, pts };
    let fix = if kind == VariableKind::Center { Some(&fix) } else { None };
    let steps: usize = if is_fine() { 360 } else { 120 };
    let ts: Vec<f64> = (0..=steps).map(|m| m as f64 / steps as f64).collect();
    // the ball centres of each piece (its sections are circular) and the arc length along them
    let mut centres: Vec<Vec<Vec3>> = Vec::with_capacity(chain.len());
    let mut lens: Vec<Vec<f64>> = Vec::with_capacity(chain.len());
    for &(p, _) in chain {
        let f = &raws[p].f;
        let cs = ts
            .iter()
            .map(|&t| circle_through(at(f, 0.0, t), at(f, 0.5, t), at(f, 1.0, t)).map(|c| c.0.center))
            .collect::<Result<Vec<Vec3>, Error>>()?;
        let mut l = vec![0.0];
        for m in 1..cs.len() {
            l.push(l[m - 1] + cs[m].distance(cs[m - 1]));
        }
        centres.push(cs);
        lens.push(l);
    }
    let len_at = |l: &[f64], t: f64| {
        let x = (t * steps as f64).clamp(0.0, steps as f64);
        let m = (x.floor() as usize).min(steps - 1);
        l[m] + (l[m + 1] - l[m]) * (x - m as f64)
    };
    // where each piece starts along the chain (its usable run, in the chain's direction)
    let runs: Vec<(f64, f64)> = chain
        .iter()
        .enumerate()
        .map(|(k, &(p, rev))| {
            let (from, to) = if rev { (raws[p].t1, raws[p].t0) } else { (raws[p].t0, raws[p].t1) };
            (len_at(&lens[k], from), len_at(&lens[k], to))
        })
        .collect();
    let total: f64 = runs.iter().map(|r| (r.1 - r.0).abs()).sum::<f64>().max(1e-300);
    let mut base = 0.0;
    let mut out = Vec::new();
    for (k, &(p, rev)) in chain.iter().enumerate() {
        let sign = if rev { -1.0 } else { 1.0 };
        let sk: Vec<f64> = lens[k].iter().map(|&l| (base + sign * (l - runs[k].0)) / total).collect();
        base += (runs[k].1 - runs[k].0).abs();
        let (i, j) = (raws[p].i, raws[p].j);
        let (ae, be) = match &carried[p] {
            Some(x) => x.clone(),
            None => (extend_open(fa[i].s, 2.0 * rho).unwrap_or_else(|_| fa[i].s.clone()), extend_open(fb[j].s, 2.0 * rho).unwrap_or_else(|_| fb[j].s.clone())),
        };
        let theo = match kind {
            VariableKind::TheoChord => Some((false, pts)),
            VariableKind::TheoTangent => Some((true, pts)),
            _ => None,
        };
        let (f, st) = law_strip(&ae, &be, &centres[k], &sk, &law, rmin, section, sides_a[i], sides_b[j], tol, fix, theo)?;
        let (t0, t1) = valid_run(&f, fa[i], fb[j], 120).ok_or_else(|| Error::Invalid("variable fillet: a piece does not lie on its surfaces".into()))?;
        raws[p] = Raw { i, j, f, t0, t1 };
        let mut mine: Vec<FilletStation> = (0..st.len()).filter(|&m| sk[m] >= -1e-9 && sk[m] <= 1.0 + 1e-9).map(|m| (sk[m], st[m].0, st[m].1, st[m].2, st[m].3)).collect();
        if rev {
            mine.reverse();
        }
        out.extend(mine);
    }
    Ok(out)
}

/// The usable piece of every pair's ball fillet (on the extended inputs).
#[allow(clippy::too_many_arguments)]
fn pieces(fa: &[Face], fb: &[Face], sides_a: &[f64], sides_b: &[f64], rho: f64, section: &Section, tol: f64, deg: usize) -> Result<Vec<Raw>, Error> {
    let ext = |f: &Face| extend_open(f.s, 2.0 * rho).unwrap_or_else(|_| f.s.clone());
    let ae: Vec<NurbsSurface> = fa.iter().map(ext).collect();
    let be: Vec<NurbsSurface> = fb.iter().map(ext).collect();
    let (a, b): (Vec<&NurbsSurface>, Vec<&NurbsSurface>) = (fa.iter().map(|f| f.s).collect(), fb.iter().map(|f| f.s).collect());
    let mut out = Vec::new();
    for i in 0..a.len() {
        for j in 0..b.len() {
            let Ok((f, _, _)) = fillet_core_ex(&ae[i], &be[j], rho, sides_a[i], sides_b[j], tol, 1, section, deg, Some(&|p, q| fa[i].holds(p) && fb[j].holds(q))) else { continue };
            let Some((t0, t1)) = valid_run(&f, fa[i], fb[j], 120) else { continue };
            // the ball must not cut into another input (in the middle of the piece)
            let tm = 0.5 * (t0 + t1);
            let pa = at(&f, 0.0, tm);
            let (u, v) = project_uv(a[i], pa, None);
            let Some(n) = unit_normal(a[i], u, v) else { continue };
            let c = pa + n * (rho * sides_a[i]);
            // (a part trimmed away does not count)
            let cuts = fa
                .iter()
                .enumerate()
                .filter(|&(k, _)| k != i)
                .map(|(_, s)| s)
                .chain(fb.iter().enumerate().filter(|&(k, _)| k != j).map(|(_, s)| s))
                .any(|face| {
                    let (u, v) = project_uv(face.s, c, None);
                    let q = face.s.point(u, v);
                    q.distance(c) < rho * (1.0 - 1e-3) && face.holds(q)
                });
            if !cuts {
                out.push(Raw { i, j, f, t0, t1 });
            }
        }
    }
    Ok(out)
}

/// Fit one chain of pieces as one surface with knots at the joins, then split it as asked.
#[allow(clippy::too_many_arguments)]
fn fit_chain(a: &[NurbsSurface], b: &[NurbsSurface], raws: &[Raw], chain: &[(usize, bool)], ring: bool, ci: usize, du: usize, dv: usize, tol: f64, o: &FilletOptions, ends: &Creases) -> Result<Vec<FilletPiece>, Error> {
    let np = chain.len();
    let (fa, fb) = (faces(a, &o.trims_a), faces(b, &o.trims_b));
    // end lines of each piece in its own along parameter: (t on A at s = 0, t on B at s = 1)
    let mut lines: Vec<((f64, f64), (f64, f64))> = Vec::with_capacity(np);
    for (k, &(p, rev)) in chain.iter().enumerate() {
        let r = &raws[p];
        let (ts, te) = if rev { (r.t1, r.t0) } else { (r.t0, r.t1) };
        let outer_end = |t: f64, beyond: f64| (leave(&|t| fa[r.i].holds(at(&r.f, 0.0, t)), t, beyond), leave(&|t| fb[r.j].holds(at(&r.f, 1.0, t)), t, beyond));
        let crease = |last: bool| ends[p][if last != rev { 1 } else { 0 }].as_ref().map(|l| (l[0], l[l.len() - 1]));
        let start = if let Some(l) = crease(false).filter(|_| k == 0) { l } else if k == 0 && !ring { outer_end(ts, if rev { 1.0 } else { 0.0 }) } else { (ts, ts) };
        let end = if let Some(l) = crease(true).filter(|_| k + 1 == np) { l } else if k + 1 == np && !ring { outer_end(te, if rev { 0.0 } else { 1.0 }) } else { (te, te) };
        lines.push((start, end));
    }
    let tp = |l: (f64, f64), s: f64| l.0 + (l.1 - l.0) * s;
    let sample = |k: usize, s: f64, w: f64| {
        let r = &raws[chain[k].0];
        let (st, en) = lines[k];
        let (t0, t1) = (tp(st, s), tp(en, s));
        at(&r.f, s, t0 + (t1 - t0) * w)
    };
    // the contact polylines of each piece on its inputs
    let mut contacts_of: Vec<Vec<(bool, usize, Vec<(f64, f64)>)>> = Vec::with_capacity(np);
    for k in 0..np {
        let r = &raws[chain[k].0];
        let poly = |srf: &NurbsSurface, s: f64| -> Vec<(f64, f64)> {
            let mut guess = None;
            let closed = closed_directions(srf);
            let mut line: Vec<(f64, f64)> = (0..=60)
                .map(|m| {
                    let uv = project_wrap(srf, sample(k, s, m as f64 / 60.0), guess, closed);
                    guess = Some(uv);
                    uv
                })
                .collect();
            seam_ends(srf, &mut line, closed);
            line
        };
        contacts_of.push(vec![(true, r.i, poly(&a[r.i], 0.0)), (false, r.j, poly(&b[r.j], 1.0))]);
    }
    if o.surface_type == FilletSurfaceType::Strips {
        return strips(&|k, s, w| sample(k, s, w), contacts_of, ci, du, dv, tol, o);
    }
    let (g, bounds) = fit_strip(&|k, s, w| sample(k, s, w), np, du, dv, tol, o)?;
    TURNED.set(TURNED.get().max(contact_angle(&g, &bounds, &contacts_of, a, b)));
    split_strip(g, &bounds, contacts_of, ci, o)
}

/// Every piece of a chain fitted by itself.
#[allow(clippy::type_complexity, clippy::too_many_arguments)]
fn strips(sample: &dyn Fn(usize, f64, f64) -> Vec3, contacts_of: Vec<Vec<(bool, usize, Vec<(f64, f64)>)>>, ci: usize, du: usize, dv: usize, tol: f64, o: &FilletOptions) -> Result<Vec<FilletPiece>, Error> {
    let mut out = Vec::new();
    for (k, contacts) in contacts_of.into_iter().enumerate() {
        let (g, bounds) = fit_strip(&|_, s, w| sample(k, s, w), 1, du, dv, tol, o)?;
        out.extend(split_strip(g, &bounds, vec![contacts], ci, o)?);
    }
    Ok(out)
}

/// Fit the `np` pieces given by `sample(piece, s across, w along)` (0 .. 1) as one surface with knots where they meet.
/// Returns it with the pieces' bounds along it.
fn fit_strip(sample: &dyn Fn(usize, f64, f64) -> Vec3, np: usize, du: usize, dv: usize, tol: f64, o: &FilletOptions) -> Result<(NurbsSurface, Vec<f64>), Error> {
    // length of each piece along its middle, for the parameters and the sample density
    let rows = ROWS;
    let lens: Vec<f64> = (0..np)
        .map(|k| (1..=40).map(|m| sample(k, 0.5, m as f64 / 40.0).distance(sample(k, 0.5, (m - 1) as f64 / 40.0))).sum::<f64>().max(1e-300))
        .collect();
    let total: f64 = lens.iter().sum();
    let mut bounds = vec![0.0];
    for l in &lens {
        let last = *bounds.last().unwrap();
        bounds.push(last + l / total);
    }
    *bounds.last_mut().unwrap() = 1.0;
    let fine = o.surface_type == FilletSurfaceType::Strips;
    let most = if fine { 361.0 } else if is_closer() { CLOSE_COLS as f64 * np as f64 } else { 121.0 * np as f64 };
    let cols_of: Vec<usize> = lens.iter().map(|l| ((l / total * most).round() as usize).clamp(31, 361)).collect();
    // the grid: piece by piece, the join columns shared (averaged)
    let mut tv: Vec<f64> = Vec::new();
    let mut colpts: Vec<Vec<Vec3>> = Vec::new(); // per column, the rows
    for k in 0..np {
        let nc = cols_of[k];
        for c in 0..nc {
            let w = c as f64 / (nc - 1) as f64;
            let col: Vec<Vec3> = (0..rows).map(|i| sample(k, i as f64 / (rows - 1) as f64, w)).collect();
            if c == 0 && k > 0 {
                let prev = colpts.last_mut().unwrap();
                for (x, y) in prev.iter_mut().zip(&col) {
                    *x = (*x + *y) * 0.5;
                }
                continue;
            }
            tv.push(bounds[k] + (bounds[k + 1] - bounds[k]) * w);
            colpts.push(col);
        }
    }
    let tu: Vec<f64> = (0..rows).map(|i| i as f64 / (rows - 1) as f64).collect();
    let knots_for = |spans: &[usize]| {
        let mut kv = vec![0.0; dv + 1];
        for k in 0..np {
            for m in 0..spans[k] {
                if k == 0 && m == 0 {
                    continue;
                }
                kv.push(bounds[k] + (bounds[k + 1] - bounds[k]) * m as f64 / spans[k] as f64);
            }
        }
        kv.extend(std::iter::repeat_n(1.0, dv + 1));
        kv
    };
    let fit = |spans: &[usize]| -> Result<NurbsSurface, Error> {
        let kv = knots_for(spans);
        // along each row, then across each CV column (1 span across except Curvature-Arc)
        let mut along: Vec<Vec<Vec3>> = Vec::with_capacity(rows);
        for i in 0..rows {
            let pts: Vec<Vec3> = colpts.iter().map(|c| c[i]).collect();
            along.push(fit_curve_knots(&pts, dv, kv.clone(), &tv)?.points);
        }
        let nv = along[0].len();
        let mut ku = vec![0.0; du + 1];
        ku.extend(o.section.knots_across());
        ku.extend(std::iter::repeat_n(1.0, du + 1));
        let nu = ku.len() - du - 1;
        let mut cvs = vec![Vec3::ZERO; nu * nv];
        for jv in 0..nv {
            let col: Vec<Vec3> = (0..rows).map(|i| along[i][jv]).collect();
            let c = fit_curve_knots(&col, du, ku.clone(), &tu)?;
            for iu in 0..nu {
                cvs[iu * nv + jv] = c.points[iu];
            }
        }
        NurbsSurface::new(du, dv, ku, kv, nu, nv, cvs, None)
    };
    let dev_of = |g: &NurbsSurface, k: usize| -> f64 {
        let mut dev: f64 = 0.0;
        for (jc, &t) in tv.iter().enumerate() {
            if t < bounds[k] - 1e-12 || t > bounds[k + 1] + 1e-12 {
                continue;
            }
            // (a straight section is all in its two contact lines, see `build::fit_along`)
            for i in (0..rows).step_by(if du == 1 { rows - 1 } else { 2 }) {
                dev = dev.max(g.point(tu[i], t).distance(colpts[jc][i]));
            }
        }
        dev
    };
    // (Explicit Control's Max Spans, given together with its degree across, stays as asked)
    let most = if o.degree_across == 0 { o.max_spans.max(most_spans()) } else { o.max_spans.max(1) };
    let max_sp = |k: usize| ((cols_of[k] - 1) / 2).clamp(1, most);
    let mut spans: Vec<usize> = (0..np).map(|k| if o.spans_along > 0 { o.spans_along.min(max_sp(k)) } else { 1 }).collect();
    let mut g = fit(&spans)?;
    let mut tried: Vec<(f64, Vec<usize>)> = Vec::new();
    if o.spans_along == 0 {
        for _ in 0..64 {
            let devs: Vec<f64> = (0..np).map(|k| dev_of(&g, k)).collect();
            // (built once more, see `closer`: where, from 24 on, the last quarter of the spans did not bring it nearer, more do not help)
            if is_closer() {
                let (n, dev) = (spans.iter().sum::<usize>(), devs.iter().copied().fold(0.0, f64::max));
                let near = |t: &(f64, Vec<usize>)| 4 * t.1.iter().sum::<usize>() <= 3 * n && t.0 <= 1.05 * dev;
                if let Some(was) = tried.iter().find(|t| near(t)).filter(|_| dev > tol && n >= 24 * np) {
                    g = fit(&was.1)?;
                    break;
                }
                tried.push((dev, spans.clone()));
            }
            let mut more = false;
            for k in 0..np {
                if spans[k] < max_sp(k) && devs[k] > tol {
                    spans[k] = if fine { spans[k] + 1 + spans[k] / 3 } else { more_spans(spans[k]) }.min(max_sp(k));
                    more = true;
                }
            }
            if !more {
                break;
            }
            g = fit(&spans)?;
        }
    }
    Ok((g, bounds))
}

/// A fillet of two surfaces (U across, V along) fitted again as Explicit Control asks, the same way as a chain of the sets'
/// fillet ([`fit_strip`]: degree along, degree across (at least the section's), uniform spans along or the fewest within `tol`
/// up to `max_spans`). Used by the variable fillet.
pub fn refit_explicit(f: &NurbsSurface, section: &Section, degree_along: usize, degree_across: usize, spans_along: usize, max_spans: usize, tol: f64) -> Result<NurbsSurface, Error> {
    let o = FilletOptions { section: section.clone(), degree_along, degree_across, spans_along, max_spans, tol, ..FilletOptions::default() };
    let du = if o.section.knots_across().is_empty() { o.degree_across.max(o.section.degree()).min(9) } else { o.section.degree() };
    let dv = o.degree_along.clamp(1, 9);
    let (g, _) = fit_strip(&|_k, s, w| at(f, s, w), 1, du, dv, tol, &o)?;
    Ok(g)
}

/// The surfaces a fitted chain is given as (Surface Type), split at `bounds`.
#[allow(clippy::type_complexity)]
fn split_strip(g: NurbsSurface, bounds: &[f64], contacts_of: Vec<Vec<(bool, usize, Vec<(f64, f64)>)>>, ci: usize, o: &FilletOptions) -> Result<Vec<FilletPiece>, Error> {
    let np = contacts_of.len();
    let mut out = Vec::new();
    match o.surface_type {
        FilletSurfaceType::Single => {
            out.push(FilletPiece { surface: g, chain: ci, contacts: contacts_of.into_iter().flatten().collect() });
        }
        FilletSurfaceType::Multiple | FilletSurfaceType::Bezier | FilletSurfaceType::Strips => {
            let mut rest = g;
            let mut done = 0.0;
            let mut parts = Vec::with_capacity(np);
            for k in 0..np {
                if k + 1 == np {
                    parts.push(rest.clone());
                    break;
                }
                let local = (bounds[k + 1] - done) / (1.0 - done);
                let (x, y) = surface_split(&rest, false, local)?;
                parts.push(x);
                rest = y;
                done = bounds[k + 1];
            }
            for (k, part) in parts.into_iter().enumerate() {
                if o.surface_type != FilletSurfaceType::Bezier {
                    out.push(FilletPiece { surface: part, chain: ci, contacts: contacts_of[k].clone() });
                } else {
                    // (across too for Curvature-Arc, 3 spans; the other sections are single spans already)
                    for (m, bz) in surface_to_bezier(&part)?.into_iter().enumerate() {
                        let contacts = if m == 0 { contacts_of[k].clone() } else { Vec::new() };
                        out.push(FilletPiece { surface: bz, chain: ci, contacts });
                    }
                }
            }
        }
    }
    Ok(out)
}

/// A chain with Flow Control: the lines at its ends and joints, a surface between each two of them.
#[allow(clippy::too_many_arguments)]
fn flow_chain(fa: &[Face], fb: &[Face], raws: &[Raw], chain: &[(usize, bool)], ci: usize, du: usize, dv: usize, tol: f64, o: &FilletOptions, flows: &Flows, ends: &Creases) -> Result<Vec<FilletPiece>, Error> {
    let parts = chain.iter().map(|&(p, rev)| {
        let r = &raws[p];
        let (from, to) = if rev { (r.t1, r.t0) } else { (r.t0, r.t1) };
        Part { f: &r.f, a: fa[r.i], b: fb[r.j], ids: [r.i, r.j], from, to }
    }).collect();
    let track = Track::new(parts);
    let (a, b): (Vec<NurbsSurface>, Vec<NurbsSurface>) = (fa.iter().map(|f| f.s.clone()).collect(), fb.iter().map(|f| f.s.clone()).collect());
    let single = o.surface_type == FilletSurfaceType::Single;
    let apart = o.surface_type == FilletSurfaceType::Strips;
    let mut lines = track.lines(&if single || apart { Flows { interior: Flow::Default, ..*flows } } else { *flows }, true)?;
    let n = lines.len() - 1;
    for (last, k) in [(false, 0), (true, chain.len() - 1)] {
        let (p, rev) = chain[k];
        if let Some(l) = &ends[p][if last != rev { 1 } else { 0 }] {
            lines[if last { n } else { 0 }] = l.iter().map(|&t| track.place(k, t)).collect();
        }
    }
    let row = |s: f64| (s * (ROWS - 1) as f64).round() as usize;
    let sample = |k: usize, s: f64, w: f64| {
        let (y0, y1) = (lines[k][row(s)], lines[k + 1][row(s)]);
        track.point(s, y0 + (y1 - y0) * w)
    };
    let contacts_of: Vec<Vec<(bool, usize, Vec<(f64, f64)>)>> = (0..n)
        .map(|k| {
            let side = |side: usize| {
                let r = side * (ROWS - 1);
                track.contacts(side, lines[k][r], lines[k + 1][r], 61).into_iter().map(move |(i, l)| (side == 0, i, l))
            };
            side(0).chain(side(1)).collect()
        })
        .collect();
    // square lines: one smooth surface split there; else each surface by itself (its rows run at their own pace)
    if apart {
        return strips(&sample, contacts_of, ci, du, dv, tol, o);
    }
    if single || lines.iter().all(|l| l.iter().all(|&y| y == l[0])) {
        let (g, bounds) = fit_strip(&sample, n, du, dv, tol, o)?;
        TURNED.set(TURNED.get().max(contact_angle(&g, &bounds, &contacts_of, &a, &b)));
        return split_strip(g, &bounds, contacts_of, ci, o);
    }
    let mut out = Vec::new();
    for (k, contacts) in contacts_of.into_iter().enumerate() {
        let (g, bounds) = fit_strip(&|_, s, w| sample(k, s, w), 1, du, dv, tol, o)?;
        TURNED.set(TURNED.get().max(contact_angle(&g, &bounds, std::slice::from_ref(&contacts), &a, &b)));
        out.extend(split_strip(g, &bounds, vec![contacts], ci, o)?);
    }
    Ok(out)
}
