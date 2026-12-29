// SPDX-License-Identifier: Apache-2.0
//! B-spline knot vectors and basis functions.
//!
//! Basis values come from the Cox-de Boor recurrence, built as a triangle of
//! all degrees on one knot span. Derivatives use the identity
//! N'_{i,d} = d/(u_{i+d}-u_i) N_{i,d-1} - d/(u_{i+d+1}-u_{i+1}) N_{i+1,d-1},
//! applied k times, then evaluated with the lower-degree row of the triangle.

use crate::Error;

/// Check that `knots` is a valid knot vector for `n_points` control points of `degree`.
pub fn validate_knots(knots: &[f64], degree: usize, n_points: usize) -> Result<(), Error> {
    if degree == 0 {
        return Err(Error::Invalid("degree must be at least 1".into()));
    }
    if n_points < degree + 1 {
        return Err(Error::Invalid(format!(
            "need at least {} control points for degree {}, got {}",
            degree + 1,
            degree,
            n_points
        )));
    }
    if knots.len() != n_points + degree + 1 {
        return Err(Error::Invalid(format!(
            "expected {} knots, got {}",
            n_points + degree + 1,
            knots.len()
        )));
    }
    if knots.iter().any(|k| !k.is_finite()) {
        return Err(Error::Invalid("knots must be finite".into()));
    }
    if knots.windows(2).any(|w| w[1] < w[0]) {
        return Err(Error::Invalid("knots must be non-decreasing".into()));
    }
    if knots[n_points] <= knots[degree] {
        return Err(Error::Invalid("empty parameter domain".into()));
    }
    // Interior multiplicity above the degree would make the curve discontinuous.
    let mut run = 1;
    for i in 1..knots.len() {
        if knots[i] == knots[i - 1] {
            run += 1;
            let interior = i > degree && i < n_points;
            if interior && run > degree {
                return Err(Error::Invalid("interior knot multiplicity exceeds degree".into()));
            }
        } else {
            run = 1;
        }
    }
    Ok(())
}

/// Knot vector of a single-span Bezier of `degree` on [0, 1].
pub fn bezier_knots(degree: usize) -> Vec<f64> {
    let mut k = vec![0.0; degree + 1];
    k.extend(std::iter::repeat(1.0).take(degree + 1));
    k
}

/// Clamped uniform knot vector on [0, 1] for `n_points` control points.
pub fn clamped_uniform_knots(degree: usize, n_points: usize) -> Vec<f64> {
    let spans = n_points - degree;
    let mut k = vec![0.0; degree + 1];
    for i in 1..spans {
        k.push(i as f64 / spans as f64);
    }
    k.extend(std::iter::repeat(1.0).take(degree + 1));
    k
}

/// Is the knot vector clamped (multiplicity degree+1) at its start?
pub fn clamped_start(knots: &[f64], degree: usize) -> bool {
    knots[..=degree].iter().all(|&k| k == knots[0])
}

/// Is the knot vector clamped at its end?
pub fn clamped_end(knots: &[f64], degree: usize) -> bool {
    let n = knots.len();
    knots[n - degree - 1..].iter().all(|&k| k == knots[n - 1])
}

/// Index `s` of the knot span with knots[s] <= u < knots[s+1], restricted to
/// the valid range [degree, n_points-1]. Parameters outside the domain are clamped.
pub fn find_span(knots: &[f64], degree: usize, n_points: usize, u: f64) -> usize {
    let last = n_points - 1;
    if u >= knots[last + 1] {
        // At the domain end use the last non-empty span.
        let mut s = last;
        while s > degree && knots[s] >= knots[s + 1] {
            s -= 1;
        }
        return s;
    }
    if u <= knots[degree] {
        let mut s = degree;
        while s < last && knots[s + 1] <= knots[s] {
            s += 1;
        }
        return s;
    }
    let (mut lo, mut hi) = (degree, last + 1);
    while hi - lo > 1 {
        let mid = (lo + hi) / 2;
        if u < knots[mid] {
            hi = mid;
        } else {
            lo = mid;
        }
    }
    lo
}

/// Values and derivatives of the `degree+1` basis functions that are non-zero
/// on `span`. Returns `ders[k][r]` = k-th derivative of N_{span-degree+r, degree}(u),
/// for k = 0..=nder. Derivatives above the degree are zero.
pub fn basis_derivatives(knots: &[f64], degree: usize, span: usize, u: f64, nder: usize) -> Vec<Vec<f64>> {
    let p = degree;
    if p < SMALL && nder < SMALL_DERS {
        return basis_small(knots, p, span, u, nder)[..=nder].iter().map(|r| r[..=p].to_vec()).collect();
    }
    // tri[d][r] = N_{span-d+r, d}(u), r = 0..=d
    let mut tri: Vec<Vec<f64>> = Vec::with_capacity(p + 1);
    tri.push(vec![1.0]);
    for d in 1..=p {
        let prev = &tri[d - 1];
        let mut row = vec![0.0; d + 1];
        for (r, slot) in row.iter_mut().enumerate() {
            let i = span + r - d; // global index of N_{i,d}
            // N_{i,d-1} lives at prev[r-1] when r >= 1; N_{i+1,d-1} at prev[r] when r <= d-1.
            let a = if r >= 1 { prev[r - 1] } else { 0.0 };
            let b = if r < d { prev[r] } else { 0.0 };
            let mut v = 0.0;
            let den1 = knots[i + d] - knots[i];
            if a != 0.0 && den1 > 0.0 {
                v += (u - knots[i]) / den1 * a;
            }
            let den2 = knots[i + d + 1] - knots[i + 1];
            if b != 0.0 && den2 > 0.0 {
                v += (knots[i + d + 1] - u) / den2 * b;
            }
            *slot = v;
        }
        tri.push(row);
    }

    let mut ders = vec![vec![0.0; p + 1]; nder + 1];
    ders[0] = tri[p].clone();
    for (k, der_row) in ders.iter_mut().enumerate().skip(1) {
        if k > p {
            break; // stays zero
        }
        for (r, slot) in der_row.iter_mut().enumerate() {
            // coefficients over degree-d functions, keyed by global index
            let mut coeffs: Vec<(usize, f64)> = vec![(span - p + r, 1.0)];
            for step in 0..k {
                let d = p - step;
                let mut next: Vec<(usize, f64)> = Vec::with_capacity(coeffs.len() + 1);
                for &(i, c) in &coeffs {
                    let den1 = knots[i + d] - knots[i];
                    if den1 > 0.0 {
                        add_coeff(&mut next, i, c * d as f64 / den1);
                    }
                    let den2 = knots[i + d + 1] - knots[i + 1];
                    if den2 > 0.0 {
                        add_coeff(&mut next, i + 1, -c * d as f64 / den2);
                    }
                }
                coeffs = next;
            }
            let d = p - k;
            let row = &tri[d];
            let mut v = 0.0;
            for (i, c) in coeffs {
                // N_{i,d} is stored at row[i - (span - d)] when in range.
                if i + d >= span && i <= span {
                    v += c * row[i + d - span];
                }
            }
            *slot = v;
        }
    }
    ders
}

pub(crate) const SMALL: usize = 10;
pub(crate) const SMALL_DERS: usize = 4;

/// [`basis_derivatives`] for degrees below SMALL and fewer than SMALL_DERS derivatives, without allocating: the same arithmetic, the same
/// numbers.
pub(crate) fn basis_small(knots: &[f64], p: usize, span: usize, u: f64, nder: usize) -> [[f64; SMALL]; SMALL_DERS] {
    let mut tri = [[0.0f64; SMALL]; SMALL];                         // tri[d][r] = N_{span-d+r, d}(u), r = 0..=d
    tri[0][0] = 1.0;
    for d in 1..=p {
        let (done, rest) = tri.split_at_mut(d);
        let (prev, row) = (&done[d - 1], &mut rest[0]);
        for (r, slot) in row.iter_mut().enumerate().take(d + 1) {
            let i = span + r - d;
            let a = if r >= 1 { prev[r - 1] } else { 0.0 };
            let b = if r < d { prev[r] } else { 0.0 };
            let mut v = 0.0;
            let den1 = knots[i + d] - knots[i];
            if a != 0.0 && den1 > 0.0 {
                v += (u - knots[i]) / den1 * a;
            }
            let den2 = knots[i + d + 1] - knots[i + 1];
            if b != 0.0 && den2 > 0.0 {
                v += (knots[i + d + 1] - u) / den2 * b;
            }
            *slot = v;
        }
    }
    let mut ders = [[0.0; SMALL]; SMALL_DERS];
    ders[0] = tri[p];
    for k in 1..=nder.min(p) {
        for r in 0..=p {
            let first = span - p + r;
            let mut c = [0.0; SMALL_DERS + 1];                      // of the functions first, first + 1, ...
            c[0] = 1.0;
            for step in 0..k {
                let d = p - step;
                let mut next = [0.0; SMALL_DERS + 1];
                for (j, c) in c.iter().enumerate().take(step + 1) {
                    let i = first + j;
                    let den1 = knots[i + d] - knots[i];
                    if den1 > 0.0 {
                        next[j] += c * d as f64 / den1;
                    }
                    let den2 = knots[i + d + 1] - knots[i + 1];
                    if den2 > 0.0 {
                        next[j + 1] += -c * d as f64 / den2;
                    }
                }
                c = next;
            }
            let d = p - k;
            let mut v = 0.0;
            for (j, c) in c.iter().enumerate().take(k + 1) {
                let i = first + j;
                if i + d >= span && i <= span {
                    v += c * tri[d][i + d - span];
                }
            }
            ders[k][r] = v;
        }
    }
    ders
}

fn add_coeff(v: &mut Vec<(usize, f64)>, i: usize, c: f64) {
    if let Some(e) = v.iter_mut().find(|e| e.0 == i) {
        e.1 += c;
    } else {
        v.push((i, c));
    }
}

/// Binomial coefficient as f64 (small arguments only).
pub fn binomial(n: usize, k: usize) -> f64 {
    if k > n {
        return 0.0;
    }
    let mut r = 1.0;
    for i in 0..k {
        r = r * (n - i) as f64 / (i + 1) as f64;
    }
    r
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The functions and their derivatives against the recursion N' = d (N1 / den1 - N2 / den2), evaluated plainly, also with repeated knots.
    #[test]
    fn small_basis_is_the_general_one() {
        fn n(k: &[f64], i: usize, d: usize, u: f64, der: usize, span: usize) -> f64 {
            let (a, b) = (k[i + d] - k[i], k[i + d + 1] - k[i + 1]);
            if d == 0 {
                return if der == 0 && i == span { 1.0 } else { 0.0 };
            }
            let part = |den: f64, x: f64| if den > 0.0 { x / den } else { 0.0 };
            if der > 0 {
                return d as f64 * (part(a, n(k, i, d - 1, u, der - 1, span)) - part(b, n(k, i + 1, d - 1, u, der - 1, span)));
            }
            part(a, (u - k[i]) * n(k, i, d - 1, u, 0, span)) + part(b, (k[i + d + 1] - u) * n(k, i + 1, d - 1, u, 0, span))
        }
        for p in 1..=6 {
            let mut k = vec![0.0; p + 1];
            k.extend([0.7, 1.5]);
            k.extend(vec![2.0; p]);
            k.extend(vec![3.0; p + 1]);
            let count = k.len() - p - 1;
            for u in [0.0, 0.3, 0.7, 1.1, 1.99, 2.0, 2.4, 3.0] {
                let s = find_span(&k, p, count, u);
                let got = basis_derivatives(&k, p, s, u, 3);
                for (der, row) in got.iter().enumerate() {
                    for (r, x) in row.iter().enumerate() {
                        let y = n(&k, s - p + r, p, u, der, s);
                        assert!((x - y).abs() <= 1e-11 * (1.0 + y.abs()), "p {p} u {u} der {der} r {r}: {x} {y}");
                    }
                }
            }
        }
    }

    #[test]
    fn partition_of_unity_and_bernstein() {
        let p = 3;
        let k = bezier_knots(p);
        for t in [0.0, 0.13, 0.5, 0.77, 1.0] {
            let s = find_span(&k, p, 4, t);
            let d = basis_derivatives(&k, p, s, t, 2);
            let sum: f64 = d[0].iter().sum();
            assert!((sum - 1.0).abs() < 1e-14);
            // Bernstein B_{1,3}(t) = 3 t (1-t)^2
            let b1 = 3.0 * t * (1.0 - t) * (1.0 - t);
            assert!((d[0][1] - b1).abs() < 1e-14);
            // derivative of B_{1,3}: 3(1-t)^2 - 6t(1-t)
            let db1 = 3.0 * (1.0 - t) * (1.0 - t) - 6.0 * t * (1.0 - t);
            assert!((d[1][1] - db1).abs() < 1e-12, "t={t}: {} vs {db1}", d[1][1]);
            // derivatives of a partition of unity sum to zero
            assert!(d[1].iter().sum::<f64>().abs() < 1e-12);
            assert!(d[2].iter().sum::<f64>().abs() < 1e-11);
        }
    }

    #[test]
    fn derivatives_match_finite_differences_on_nonuniform_knots() {
        let p = 3;
        let k = vec![0.0, 0.0, 0.0, 0.0, 0.2, 0.5, 0.5, 0.9, 1.0, 1.0, 1.0, 1.0];
        let n = k.len() - p - 1;
        validate_knots(&k, p, n).unwrap();
        let h = 1e-6;
        for &u in &[0.1, 0.3, 0.45, 0.6, 0.95] {
            let s = find_span(&k, p, n, u);
            let d = basis_derivatives(&k, p, s, u, 3);
            let dp = basis_derivatives(&k, p, find_span(&k, p, n, u + h), u + h, 0);
            let dm = basis_derivatives(&k, p, find_span(&k, p, n, u - h), u - h, 0);
            // compare by global index (span may differ by one only at knots; avoid knots here)
            for r in 0..=p {
                let fd = (dp[0][r] - dm[0][r]) / (2.0 * h);
                assert!((fd - d[1][r]).abs() < 1e-5, "u={u} r={r}: fd {fd} vs {}", d[1][r]);
            }
        }
    }

    #[test]
    fn span_at_domain_end_is_valid() {
        let p = 2;
        let k = clamped_uniform_knots(p, 5);
        let s = find_span(&k, p, 5, 1.0);
        assert_eq!(s, 4);
        let d = basis_derivatives(&k, p, s, 1.0, 0);
        assert!((d[0][p] - 1.0).abs() < 1e-14);
    }
}

/// Largest degree of the allocation-free evaluation (`ders_basis_small`); higher degrees use `basis_derivatives`.
pub const SMALL_DEGREE: usize = 16;

/// Basis functions N_{span-p..span, p}(u) and their first `n` (at most 2) derivatives into `out[k][r]`, without
/// allocating (Piegl & Tiller, The NURBS Book, A2.3; zero knot differences give zero terms, as in
/// `basis_derivatives`). Needs `degree <= SMALL_DEGREE`.
pub fn ders_basis_small(knots: &[f64], degree: usize, span: usize, u: f64, n: usize, out: &mut [[f64; SMALL_DEGREE + 1]; 3]) {
    let p = degree;
    let div = |a: f64, b: f64| if b != 0.0 { a / b } else { 0.0 };
    let mut ndu = [[0.0f64; SMALL_DEGREE + 1]; SMALL_DEGREE + 1];
    let mut left = [0.0f64; SMALL_DEGREE + 1];
    let mut right = [0.0f64; SMALL_DEGREE + 1];
    ndu[0][0] = 1.0;
    for j in 1..=p {
        left[j] = u - knots[span + 1 - j];
        right[j] = knots[span + j] - u;
        let mut saved = 0.0;
        for r in 0..j {
            ndu[j][r] = right[r + 1] + left[j - r];
            let temp = div(ndu[r][j - 1], ndu[j][r]);
            ndu[r][j] = saved + right[r + 1] * temp;
            saved = left[j - r] * temp;
        }
        ndu[j][j] = saved;
    }
    for k in 0..3 {
        for r in 0..=p {
            out[k][r] = 0.0;
        }
    }
    for j in 0..=p {
        out[0][j] = ndu[j][p];
    }
    let n = n.min(2).min(p);
    let mut a = [[0.0f64; 3]; 2];
    for r in 0..=p {
        let (mut s1, mut s2) = (0usize, 1usize);
        a[0][0] = 1.0;
        for k in 1..=n {
            let mut d = 0.0;
            let rk = r as isize - k as isize;
            let pk = p - k;
            if rk >= 0 {
                a[s2][0] = div(a[s1][0], ndu[pk + 1][rk as usize]);
                d = a[s2][0] * ndu[rk as usize][pk];
            }
            let j1: usize = if rk >= -1 { 1 } else { (-rk) as usize };
            let j2: usize = if r as isize - 1 <= pk as isize { k - 1 } else { p - r };
            let mut j = j1;
            while j <= j2 {
                let idx = (rk + j as isize) as usize;
                a[s2][j] = div(a[s1][j] - a[s1][j - 1], ndu[pk + 1][idx]);
                d += a[s2][j] * ndu[idx][pk];
                j += 1;
            }
            if r <= pk {
                a[s2][k] = div(-a[s1][k - 1], ndu[pk + 1][r]);
                d += a[s2][k] * ndu[r][pk];
            }
            out[k][r] = d;
            std::mem::swap(&mut s1, &mut s2);
        }
    }
    let mut f = p as f64;
    for k in 1..=n {
        for j in 0..=p {
            out[k][j] *= f;
        }
        f *= (p - k) as f64;
    }
}
