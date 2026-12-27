// SPDX-License-Identifier: Apache-2.0
//! Products of large matrices for the add-on's fits. Blender's numpy multiplies without a library (three plain loops across the rows of
//! memory: 10 000 x 900, transposed times itself, took 68 seconds).

use crate::par;

/// Transposed A times B, for A with `n` columns and B with `p` (as many rows each, row after row). Every number is the sum over the rows
/// in their order, as numpy's own loops add them up: the same to the last bit. Zeros in A cost nothing (a B-spline's basis is mostly zeros).
/// `same`: B is A; one half is worked out.
pub fn transposed_product(a: &[f64], n: usize, b: &[f64], p: usize, same: bool) -> Vec<f64> {
    if n == 0 || p == 0 {
        return Vec::new();
    }
    // (0 x inf is not 0: such rows of B are added whatever A holds)
    let odd: Vec<bool> = b.chunks_exact(p).map(|r| r.iter().any(|x| !x.is_finite())).collect();
    // the columns of A by what is not 0 in them: (row, value), the rows ascending
    let mut start = vec![0usize; n + 1];
    let takes = |k: usize, v: f64| v != 0.0 || odd[k];
    for (k, row) in a.chunks_exact(n).enumerate() {
        for (i, &v) in row.iter().enumerate() {
            start[i + 1] += takes(k, v) as usize;
        }
    }
    for i in 0..n {
        start[i + 1] += start[i];
    }
    let (mut at, mut held) = (start.clone(), vec![(0u32, 0.0f64); start[n]]);
    for (k, row) in a.chunks_exact(n).enumerate() {
        for (i, &v) in row.iter().enumerate() {
            if takes(k, v) {
                held[at[i]] = (k as u32, v);
                at[i] += 1;
            }
        }
    }
    // some rows of the answer at a time, B taken in pieces that stay in the cache
    let blocks: Vec<usize> = (0..n).step_by(BLOCK).collect();
    let many = start[n] * p > 2_000_000;
    let parts = par::map_if(many, &blocks, 1, |&i0| {
        let i1 = (i0 + BLOCK).min(n);
        let mut out = vec![0.0; (i1 - i0) * p];
        let mut next: Vec<usize> = start[i0..i1].to_vec();
        let mut upto = 0;
        while (i0..i1).any(|i| next[i - i0] < start[i + 1]) {
            upto += DEPTH;
            for i in i0..i1 {
                let first = next[i - i0];
                let last = first + held[first..start[i + 1]].partition_point(|h| (h.0 as usize) < upto);
                next[i - i0] = last;
                let from = if same { i } else { 0 };
                add_rows(&mut out[(i - i0) * p + from..(i - i0 + 1) * p], &held[first..last], b, p, from);
            }
        }
        out
    });
    let mut out = parts.concat();
    if same {
        for i in 1..n {
            for j in 0..i {
                out[i * p + j] = out[j * p + i];
            }
        }
    }
    out
}

/// The normal equations of a tensor fit: row k of A holds bu[k][i] x bv[k][j] in column i x nv + j. (transposed A times A, transposed A
/// times T; T: `d` numbers a row), without A in memory; the sums are taken over the rows in their order, as in [`transposed_product`].
pub fn tensor_normal(bu: &[f64], nu: usize, bv: &[f64], nv: usize, t: &[f64], d: usize) -> (Vec<f64>, Vec<f64>) {
    let n = nu * nv;
    if n == 0 {
        return (Vec::new(), Vec::new());
    }
    // where each row's numbers are that are not 0 (everywhere, when one of them or of T's is not finite)
    let reach = |r: &[f64], all: bool| {
        let first = if all { 0 } else { r.iter().position(|&x| x != 0.0).unwrap_or(r.len()) };
        let last = if all { r.len() } else { r.iter().rposition(|&x| x != 0.0).map_or(first, |x| x + 1) };
        (first as u32, last as u32)
    };
    let rows: Vec<_> = bu
        .chunks_exact(nu)
        .zip(bv.chunks_exact(nv))
        .enumerate()
        .map(|(k, (u, v))| {
            let all = u.iter().chain(v).chain(&t[k * d..(k + 1) * d]).any(|x| !x.is_finite());
            (reach(u, all), reach(v, all))
        })
        .collect();
    let work: usize = rows.iter().map(|(u, v)| ((u.1 - u.0) * (v.1 - v.0)) as usize).map(|x| x * x).sum();
    let us: Vec<usize> = (0..nu).collect();
    // the answer's rows of one i at a time, right of the diagonal
    let parts = par::map_if(work > 4_000_000, &us, 1, |&i| {
        let (mut g, mut r) = (vec![0.0; nv * n], vec![0.0; nv * d]);
        let mut line = vec![0.0; n];
        for (k, &((u0, u1), (v0, v1))) in rows.iter().enumerate() {
            let (u0, u1, v0, v1) = (u0 as usize, u1 as usize, v0 as usize, v1 as usize);
            if i < u0 || i >= u1 {
                continue;
            }
            let (u, v) = (&bu[k * nu..(k + 1) * nu], &bv[k * nv + v0..k * nv + v1]);
            for i2 in i..u1 {
                line[i2 * nv + v0..i2 * nv + v1].iter_mut().zip(v).for_each(|(x, y)| *x = u[i2] * y);
            }
            for j in v0..v1 {
                let a = line[i * nv + j];
                for i2 in i..u1 {
                    let x = &line[i2 * nv + v0..i2 * nv + v1];
                    g[j * n + i2 * nv + v0..j * n + i2 * nv + v1].iter_mut().zip(x).for_each(|(o, x)| *o += a * x);
                }
                r[j * d..(j + 1) * d].iter_mut().zip(&t[k * d..]).for_each(|(o, x)| *o += a * x);
            }
        }
        (g, r)
    });
    let (mut g, mut r) = (Vec::with_capacity(n * n), Vec::with_capacity(n * d));
    for (x, y) in parts {
        g.extend(x);
        r.extend(y);
    }
    for i in 1..n {
        for j in 0..i {
            g[i * n + j] = g[j * n + i];
        }
    }
    (g, r)
}

const BLOCK: usize = 32;
const DEPTH: usize = 128;

/// out += value x (row of B from `from` on), one after the other in the rows' order (four at a time: the sum is still taken in order).
fn add_rows(out: &mut [f64], held: &[(u32, f64)], b: &[f64], p: usize, from: usize) {
    let row = |k: u32| &b[k as usize * p + from..(k as usize + 1) * p];
    let four = held.chunks_exact(4);
    let rest = four.remainder();
    for h in four {
        let (r, s, t, u) = (row(h[0].0), row(h[1].0), row(h[2].0), row(h[3].0));
        for ((((o, r), s), t), u) in out.iter_mut().zip(r).zip(s).zip(t).zip(u) {
            *o = *o + h[0].1 * r + h[1].1 * s + h[2].1 * t + h[3].1 * u;
        }
    }
    for h in rest {
        for (o, r) in out.iter_mut().zip(row(h.0)) {
            *o += h.1 * r;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn plain(a: &[f64], n: usize, b: &[f64], p: usize) -> Vec<f64> {
        let mut out = vec![0.0; n * p];
        for i in 0..n {
            for j in 0..p {
                for k in 0..a.len() / n {
                    out[i * p + j] += a[k * n + i] * b[k * p + j];
                }
            }
        }
        out
    }

    fn numbers(count: usize, seed: u64, zeros: u64) -> Vec<f64> {
        let mut x = seed;
        (0..count)
            .map(|_| {
                x = x.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
                if (x >> 40) % 10 < zeros { 0.0 } else { ((x >> 20) as f64 / 1e9).sin() * 10f64.powi((x >> 50) as i32 % 7 - 3) }
            })
            .collect()
    }

    /// The same bits as three plain loops: full and mostly empty matrices, sizes beside the blocks', on one thread and on several.
    #[test]
    fn transposed_product_is_the_plain_sum() {
        for (rows, n, p, zeros) in [(1, 1, 1, 0), (7, 3, 5, 0), (127, 33, 4, 5), (129, 32, 65, 9), (400, 97, 90, 0), (900, 70, 70, 8)] {
            let (a, b) = (numbers(rows * n, 3, zeros), numbers(rows * p, 11, 0));
            let bits = |v: Vec<f64>| v.into_iter().map(f64::to_bits).collect::<Vec<_>>();
            assert_eq!(bits(transposed_product(&a, n, &b, p, false)), bits(plain(&a, n, &b, p)), "{rows} {n} {p}");
            assert_eq!(bits(transposed_product(&a, n, &a, n, true)), bits(plain(&a, n, &a, n)), "{rows} {n} with itself");
        }
    }

    /// A number that is not finite comes out as in the plain sum, also where A is 0.
    #[test]
    fn transposed_product_keeps_what_is_not_finite() {
        let a = vec![0.0, 1.0, 2.0, 0.0];
        let b = vec![f64::INFINITY, 1.0, 3.0, 4.0];
        let (x, y) = (transposed_product(&a, 2, &b, 2, false), plain(&a, 2, &b, 2));
        assert!(x.iter().zip(&y).all(|(p, q)| p == q || (p.is_nan() && q.is_nan())), "{x:?} {y:?}");
        assert!(x[0].is_nan());
    }

    /// A tensor fit's normal equations have the bits of the products with A written out: bases that are mostly 0 and full ones, a T with a
    /// number that is not finite.
    #[test]
    fn tensor_normal_is_the_product_written_out() {
        let bits = |v: &[f64]| v.iter().map(|x| if x.is_nan() { 1 } else { x.to_bits() }).collect::<Vec<_>>();
        for (rows, nu, nv, d, zeros, odd) in [(1, 1, 1, 1, 0, false), (60, 4, 7, 3, 0, false), (300, 9, 11, 3, 6, false), (40, 5, 3, 2, 5, true), (3000, 10, 9, 3, 0, false)] {
            let (bu, bv, mut t) = (numbers(rows * nu, 5, zeros), numbers(rows * nv, 17, zeros), numbers(rows * d, 23, 0));
            if odd {
                t[7] = f64::NAN;
            }
            let a: Vec<f64> = (0..rows).flat_map(|k| (0..nu * nv).map(move |c| (k, c))).map(|(k, c)| bu[k * nu + c / nv] * bv[k * nv + c % nv]).collect();
            let (g, r) = tensor_normal(&bu, nu, &bv, nv, &t, d);
            assert_eq!(bits(&g), bits(&plain(&a, nu * nv, &a, nu * nv)), "{rows} {nu} {nv}");
            assert_eq!(bits(&r), bits(&plain(&a, nu * nv, &t, d)), "{rows} {nu} {nv}: the right side");
        }
    }
}
