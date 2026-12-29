// SPDX-License-Identifier: Apache-2.0
//! The slow loop of Alias' curve fitter (`curvefit.py` in the add-on, alias_check/FIT_CURVE_2027.md): many passes of
//! "parameters to the closest points, least squares again" with all inner CVs free and the end points fixed.
//! The same arithmetic as the add-on's numpy version, which stays as the fallback and as the test's reference.

use crate::{Error, Vec3};

/// Basis functions as polynomials per span: `coef[(span * n + i) * (degree + 1) + power]` belongs to basis function
/// `i` and powers of `u - starts[span]`.
pub struct PolyBasis<'a> {
    pub degree: usize,
    pub n: usize,
    pub starts: &'a [f64],
    pub coef: &'a [f64],
}

impl PolyBasis<'_> {
    fn span(&self, u: f64) -> usize {
        self.starts.partition_point(|s| *s <= u).saturating_sub(1)
    }
}

/// Solves the symmetric `m` x `m` system in place (partial pivoting, three right-hand sides). False: singular.
fn solve(a: &mut [f64], b: &mut [Vec3], m: usize) -> bool {
    for c in 0..m {
        let mut r = c;
        for i in c + 1..m {
            if a[i * m + c].abs() > a[r * m + c].abs() {
                r = i;
            }
        }
        if a[r * m + c] == 0.0 || !a[r * m + c].is_finite() {
            return false;
        }
        if r != c {
            for j in 0..m {
                a.swap(r * m + j, c * m + j);
            }
            b.swap(r, c);
        }
        for i in c + 1..m {
            let f = a[i * m + c] / a[c * m + c];
            for j in c + 1..m {
                a[i * m + j] -= f * a[c * m + j];
            }
            b[i] = b[i] - b[c] * f;
        }
    }
    for i in (0..m).rev() {
        for j in i + 1..m {
            b[i] = b[i] - b[j] * a[i * m + j];
        }
        b[i] = b[i] * (1.0 / a[i * m + i]);
    }
    true
}

/// `passes` least-squares fits of the samples `q`, first at the parameters `p`, before each further one `newton` steps
/// of the parameters toward the closest points of the last fit. `gauss`: Gauss-Newton steps (without the curve's second
/// derivative, no limit on a step), as Alias takes them. Returns the CVs (the ends are the first and the last sample), or
/// None when a system is singular.
pub fn free_passes(
    basis: &PolyBasis,
    q: &[Vec3],
    p: &[f64],
    passes: usize,
    newton: usize,
    gauss: bool,
) -> Result<Option<Vec<Vec3>>, Error> {
    let (d, n, spans) = (basis.degree, basis.n, basis.starts.len());
    if d < 1 || n < 3 || spans < 1 || q.len() < 2 || p.len() != q.len() || basis.coef.len() != spans * n * (d + 1) {
        return Err(Error::Invalid("free_passes: the sizes do not fit together".into()));
    }
    if passes < 1 || p.iter().any(|u| !u.is_finite()) {
        return Err(Error::Invalid("free_passes: at least one pass and finite parameters are needed".into()));
    }
    let m = n - 2;
    let w = d + 1;
    let zero = Vec3::ZERO;
    let mut p = p.to_vec();
    let mut f = vec![zero; n];
    f[0] = q[0];
    f[n - 1] = q[q.len() - 1];
    let mut poly = vec![zero; spans * w];       // the curve's own polynomial coefficients per span
    let (mut a, mut b, mut row) = (vec![0.0; m * m], vec![zero; m], vec![0.0; n]);
    for pass in 0..passes {
        if pass > 0 {
            for (s, c) in poly.chunks_mut(w).enumerate() {
                for (k, c) in c.iter_mut().enumerate() {
                    *c = zero;
                    for (i, cv) in f.iter().enumerate() {
                        *c = *c + *cv * basis.coef[(s * n + i) * w + k];
                    }
                }
            }
            for (u, q) in p.iter_mut().zip(q) {
                for _ in 0..newton {
                    let s = basis.span(*u);
                    let x = *u - basis.starts[s];
                    let c = &poly[s * w..(s + 1) * w];
                    let (mut c0, mut c1, mut c2) = (c[d], zero, zero);       // value, derivative, half the second
                    for k in (0..d).rev() {
                        c2 = c2 * x + c1;
                        c1 = c1 * x + c0;
                        c0 = c0 * x + c[k];
                    }
                    let r = c0 - *q;
                    let h = c1.dot(c1);
                    if gauss {
                        if h > 0.0 {
                            *u = (*u - r.dot(c1) / h).clamp(0.0, 1.0);
                        }
                        continue;
                    }
                    let mut e = h + 2.0 * r.dot(c2);
                    if !(e > 1e-9 * h) {
                        e = h + 1e-300;
                    }
                    *u = (*u - (r.dot(c1) / e).clamp(-0.2, 0.2)).clamp(0.0, 1.0);
                }
            }
        }
        a.fill(0.0);
        b.fill(zero);
        for (u, q) in p.iter().zip(q) {
            let s = basis.span(*u);
            let x = *u - basis.starts[s];
            for (i, r) in row.iter_mut().enumerate() {
                let c = &basis.coef[(s * n + i) * w..(s * n + i + 1) * w];
                *r = c.iter().rev().fold(0.0, |v, c| v * x + c);
            }
            let r = *q - f[0] * row[0] - f[n - 1] * row[n - 1];
            for i in 0..m {
                for j in 0..m {
                    a[i * m + j] += row[i + 1] * row[j + 1];
                }
                b[i] = b[i] + r * row[i + 1];
            }
        }
        if !solve(&mut a, &mut b, m) {
            return Ok(None);
        }
        f[1..n - 1].copy_from_slice(&b);
        if f.iter().any(|c| !c.dot(*c).is_finite()) {
            return Ok(None);
        }
    }
    Ok(Some(f))
}
