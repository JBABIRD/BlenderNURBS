// SPDX-License-Identifier: Apache-2.0
//! The IGES parameter section as text (most of a large file's export): the same text as `_real`, `_delims` and `_pack` in the
//! add-on's iges_write.py, on all cores. And trim loops refined to follow their surface (cadio.dense_loop).

use crate::surface::NurbsSurface;
use crate::{par, Error};

/// One stretch of an entity's parameters: a ready token (an integer, a Hollerith string) or real numbers.
pub enum Param {
    Token(String),
    Reals(Vec<f64>),
}

/// A real with 15 significant digits, trailing zeros dropped: 1.25E1, 0.0.
fn push_real(out: &mut String, x: f64) {
    use std::fmt::Write;
    if x == 0.0 {
        out.push_str("0.0");
        return;
    }
    let at = out.len();
    let _ = write!(out, "{x:.14e}");
    let e = out[at..].find('e').map_or(out.len(), |k| at + k);
    let exp = out.split_off(e);
    let keep = out[at..].trim_end_matches('0').len();
    out.truncate(at + keep);
    if out.ends_with('.') {
        out.push('0');
    }
    out.push('E');
    out.push_str(exp.get(1..).unwrap_or("0"));
}

/// The data lines of one entity (at most `width` characters), tokens never split unless longer than a line.
fn lines(params: &[Param], width: usize) -> Vec<String> {
    let (mut out, mut cur, mut tok) = (Vec::new(), String::with_capacity(width), String::new());
    let total: usize = params.iter().map(|p| if let Param::Reals(r) = p { r.len() } else { 1 }).sum();
    let mut n = 0;
    let mut put = |tok: &mut String| {
        n += 1;
        tok.push(if n == total { ';' } else { ',' });
        if !cur.is_empty() && cur.len() + tok.len() > width {
            out.push(std::mem::replace(&mut cur, String::with_capacity(width)));
        }
        let mut t = tok.as_str();
        while t.len() > width {
            out.push(t[..width].to_string());
            t = &t[width..];
        }
        cur.push_str(t);
        tok.clear();
    };
    for p in params {
        match p {
            Param::Token(s) => {
                tok.push_str(s);
                put(&mut tok);
            }
            Param::Reals(r) => {
                for &x in r {
                    push_real(&mut tok, x);
                    put(&mut tok);
                }
            }
        }
    }
    if !cur.is_empty() {
        out.push(cur);
    }
    out
}

/// The whole parameter section (each line with its entity's directory number 1, 3, 5 ... and its own number) and per
/// entity the number of its lines.
pub fn section(entities: &[Vec<Param>]) -> Result<(String, Vec<usize>), Error> {
    for e in entities {
        for p in e {
            match p {
                Param::Token(s) if !s.is_ascii() => return Err(Error::Invalid("IGES text must be ASCII".into())),
                Param::Reals(r) if r.iter().any(|x| !x.is_finite()) => return Err(Error::Invalid("a number is not finite".into())),
                _ => {}
            }
        }
    }
    let data = par::map(entities, 16, |e| lines(e, 64));
    let counts: Vec<usize> = data.iter().map(|d| d.len()).collect();
    let mut first = 1;
    let jobs: Vec<(usize, usize, Vec<String>)> = data.into_iter().enumerate().map(|(k, d)| {
        let at = first;
        first += d.len();
        (2 * k + 1, at, d)
    }).collect();
    let parts = par::map(&jobs, 16, |(de, at, d)| {
        use std::fmt::Write;
        let mut s = String::with_capacity(81 * d.len());
        for (k, l) in d.iter().enumerate() {
            let _ = writeln!(s, "{l:<64} {de:>7}P{:>7}", at + k);
        }
        s
    });
    Ok((parts.concat(), counts))
}

/// A trim loop's (u, v) points with every straight segment halved (at most `depth` times) until the 3D polyline through
/// their surface points stays within `tol` of the surface's image of the segment.
pub fn dense_loop(s: &NurbsSurface, loop_uv: &[(f64, f64)], tol: f64, depth: usize) -> Vec<(f64, f64)> {
    if loop_uv.len() < 2 {
        return loop_uv.to_vec();
    }
    let ev = |p: (f64, f64)| s.point_normal(p.0, p.1).0.to_array();
    let mut out = vec![loop_uv[0]];
    let mut last = ev(loop_uv[0]);
    let mut stack = Vec::new();
    for w in loop_uv.windows(2) {
        let end = ev(w[1]);
        stack.push((w[0], w[1], last, end, 0));
        while let Some((p, q, pp, qq, lvl)) = stack.pop() {
            let m = (0.5 * (p.0 + q.0), 0.5 * (p.1 + q.1));
            let mp = ev(m);
            let err = (0..3).map(|i| (mp[i] - 0.5 * (pp[i] + qq[i])).powi(2)).sum::<f64>().sqrt();
            if err > tol && lvl < depth {
                stack.push((m, q, mp, qq, lvl + 1));
                stack.push((p, m, pp, mp, lvl + 1));
            } else {
                out.push(q);
            }
        }
        last = end;
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reals_as_the_python_writer() {
        // (expected texts from Python: f"{x:.14E}", zeros dropped, the exponent as a plain integer)
        for (x, want) in [(0.0, "0.0"), (-0.0, "0.0"), (12.5, "1.25E1"), (1.0, "1.0E0"), (-0.001, "-1.0E-3"), (1.0 / 3.0, "3.33333333333333E-1"),
                          (6.02214076e23, "6.02214076E23"), (-1e-300, "-1.0E-300"),
                          (100.0, "1.0E2"), (2.0 / 3.0 * 1e-5, "6.66666666666667E-6")] {
            let mut s = String::new();
            push_real(&mut s, x);
            assert_eq!(s, want);
        }
    }

    #[test]
    fn lines_break_between_tokens() {
        let (t, n) = section(&[vec![Param::Token("126".into()), Param::Reals((0..12).map(|k| k as f64 / 3.0).collect())],
                               vec![Param::Token("100".into()), Param::Token("x".repeat(130))]]).unwrap();
        let l: Vec<&str> = t.lines().collect();
        assert_eq!(n.iter().sum::<usize>(), l.len());
        assert!(l.iter().enumerate().all(|(k, x)| x.len() == 80 && x[73..].trim().parse::<usize>().unwrap() == k + 1));
        assert!(l[0].starts_with("126,0.0,3.33333333333333E-1,") && l[n[0] - 1][..64].trim_end().ends_with(';'));
        assert_eq!(l[n[0]][64..].split('P').next().unwrap().trim(), "3");
        assert!(section(&[vec![Param::Reals(vec![f64::NAN])]]).is_err());
    }
}
