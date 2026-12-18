// SPDX-License-Identifier: Apache-2.0
//! Surfaces and trims as the add-on stores them on an object (JSON text): {"du", "dv", "ku", "kv", "nu", "nv", "w"} and
//! {"loops": [[[u, v], ...], ...]}. Read here, an export needs no Python lists of every number.

use crate::{NurbsSurface, Vec3};

type Uv = (f64, f64);

struct Scan<'a> {
    b: &'a [u8],
    i: usize,
}

impl Scan<'_> {
    fn peek(&mut self) -> Option<u8> {
        while self.b.get(self.i).is_some_and(|c| c.is_ascii_whitespace()) {
            self.i += 1;
        }
        self.b.get(self.i).copied()
    }
    fn take(&mut self, c: u8) -> Option<()> {
        (self.peek()? == c).then(|| self.i += 1)
    }
    /// Whether another item follows in a list or object that ends with `end` (which is taken).
    fn more(&mut self, first: &mut bool, end: u8) -> Option<bool> {
        if self.peek()? == end {
            self.i += 1;
            return Some(false);
        }
        if !std::mem::replace(first, false) {
            self.take(b',')?;
        }
        Some(true)
    }
    fn number(&mut self) -> Option<f64> {
        self.peek()?;
        let a = self.i;
        while self.b.get(self.i).is_some_and(|c| matches!(c, b'0'..=b'9' | b'+' | b'-' | b'.' | b'e' | b'E')) {
            self.i += 1;
        }
        std::str::from_utf8(&self.b[a..self.i]).ok()?.parse().ok().filter(|x: &f64| x.is_finite())
    }
    /// A text without its quotes (escapes as they are: only compared with plain keys).
    fn text(&mut self) -> Option<&[u8]> {
        self.take(b'"')?;
        let a = self.i;
        while *self.b.get(self.i)? != b'"' {
            self.i += if self.b[self.i] == b'\\' { 2 } else { 1 };
        }
        self.i += 1;
        Some(&self.b[a..self.i - 1])
    }
    fn skip(&mut self, depth: usize) -> Option<()> {
        match self.peek()? {
            _ if depth > 64 => None,
            b'"' => self.text().map(|_| ()),
            open @ (b'[' | b'{') => {
                self.i += 1;
                let mut first = true;
                while self.more(&mut first, if open == b'[' { b']' } else { b'}' })? {
                    if open == b'{' {
                        self.text()?;
                        self.take(b':')?;
                    }
                    self.skip(depth + 1)?;
                }
                Some(())
            }
            _ => {
                let a = self.i;
                while self.b.get(self.i).is_some_and(|c| !matches!(c, b',' | b']' | b'}') && !c.is_ascii_whitespace()) {
                    self.i += 1;
                }
                (self.i > a).then_some(())
            }
        }
    }
    fn list<T>(&mut self, mut item: impl FnMut(&mut Self) -> Option<T>) -> Option<Vec<T>> {
        self.take(b'[')?;
        let (mut out, mut first) = (Vec::new(), true);
        while self.more(&mut first, b']')? {
            out.push(item(self)?);
        }
        Some(out)
    }
    /// The object's entries: `f` reads the value of a key it knows and says so, others are passed over.
    fn object(&mut self, mut f: impl FnMut(&mut Self, &[u8]) -> Option<bool>) -> Option<()> {
        self.take(b'{')?;
        let mut first = true;
        while self.more(&mut first, b'}')? {
            let key = self.text()?.to_vec();
            self.take(b':')?;
            if !f(self, &key)? {
                self.skip(0)?;
            }
        }
        Some(())
    }
}

/// The surface of a stored text with its control points; None when something is missing or does not fit together.
pub fn surface(text: &str, points: Vec<Vec3>) -> Option<NurbsSurface> {
    let mut n = [None; 4];
    let (mut ku, mut kv, mut w) = (None, None, None);
    Scan { b: text.as_bytes(), i: 0 }.object(|s, key| {
        match key {
            b"du" => n[0] = Some(s.number()? as usize),
            b"dv" => n[1] = Some(s.number()? as usize),
            b"nu" => n[2] = Some(s.number()? as usize),
            b"nv" => n[3] = Some(s.number()? as usize),
            b"ku" => ku = Some(s.list(Scan::number)?),
            b"kv" => kv = Some(s.list(Scan::number)?),
            b"w" if s.peek()? == b'[' => w = Some(s.list(Scan::number)?),
            _ => return Some(false),
        }
        Some(true)
    })?;
    NurbsSurface::new(n[0]?, n[1]?, ku?, kv?, n[2]?, n[3]?, points, w).ok()
}

/// The loops of a stored trim.
pub fn loops(text: &str) -> Option<Vec<Vec<Uv>>> {
    let mut out = None;
    Scan { b: text.as_bytes(), i: 0 }.object(|s, key| {
        if key != b"loops" {
            return Some(false);
        }
        out = Some(s.list(|s| {
            s.list(|s| {
                s.take(b'[')?;
                let u = s.number()?;
                s.take(b',')?;
                let v = s.number()?;
                let mut first = false;
                while s.more(&mut first, b']')? {
                    s.skip(0)?;
                }
                Some((u, v))
            })
        })?);
        Some(true)
    })?;
    out
}

/// Loops grouped into regions, the outer loop first in each, by how many others they lie in (even-odd; the add-on's
/// trimshow.trim_regions).
pub fn regions(loops: Vec<Vec<Uv>>) -> Vec<Vec<Vec<Uv>>> {
    let loops: Vec<Vec<Uv>> = loops.into_iter().filter(|l| l.len() >= 3).collect();
    if loops.len() <= 1 {
        return loops.into_iter().map(|l| vec![l]).collect();
    }
    let around: Vec<Vec<usize>> = (0..loops.len()).map(|i| (0..loops.len()).filter(|&j| j != i && inside(loops[i][0], &loops[j])).collect()).collect();
    let outer = |i: usize| around[i].len() % 2 == 0;
    let host = |i: usize| around[i].iter().copied().filter(|&j| outer(j)).max_by_key(|&j| (around[j].len(), std::cmp::Reverse(j)));
    let mut at = vec![usize::MAX; loops.len()];
    let mut out: Vec<Vec<Vec<Uv>>> = Vec::new();
    for i in (0..loops.len()).filter(|&i| outer(i)) {
        at[i] = out.len();
        out.push(vec![loops[i].clone()]);
    }
    for i in (0..loops.len()).filter(|&i| !outer(i)) {
        if let Some(h) = host(i) {
            out[at[h]].push(loops[i].clone());
        }
    }
    out
}

fn inside(p: Uv, l: &[Uv]) -> bool {
    let mut c = false;
    for i in 0..l.len() {
        let (a, b) = (l[i], l[(i + 1) % l.len()]);
        if (a.1 > p.1) != (b.1 > p.1) && p.0 < (b.0 - a.0) * (p.1 - a.1) / (b.1 - a.1) + a.0 {
            c = !c;
        }
    }
    c
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_what_the_add_on_stores() {
        let p: Vec<Vec3> = (0..4).map(|k| Vec3::new((k / 2) as f64, (k % 2) as f64, 0.0)).collect();
        let t = r#"{"du": 1, "name": "a \"b\" [", "dv": 1, "ku": [0, 0.0, 1, 1e0], "kv": [0,0,1,1], "nu": 2, "nv": 2, "x": {"y": [1, null]}, "w": null}"#;
        let s = surface(t, p.clone()).unwrap();
        assert!(s.weights.is_none() && s.point(1.0, 0.5).distance(Vec3::new(1.0, 0.5, 0.0)) < 1e-15);
        assert!(surface(&t.replace("null}", "[1, 1, 2, 2]}"), p.clone()).unwrap().weights.is_some());
        for bad in ["", "{", "[]", r#"{"du": 1}"#, &t[..t.len() - 9], &t.replace("1e0", "NaN"), &t.replace("\"nu\": 2", "\"nu\": 3")] {
            assert!(surface(bad, p.clone()).is_none(), "{bad}");
        }
        assert_eq!(loops(r#"{"loops": [[[0, 1], [2.5, -3e-2, 7]], []]}"#), Some(vec![vec![(0.0, 1.0), (2.5, -0.03)], vec![]]));
        assert_eq!(loops(r#"{"loops": [[[0, 1], [2.5"#), None);
        assert_eq!(loops(&format!("{{\"a\": {}", "[".repeat(100_000))), None);
    }

    #[test]
    fn regions_by_nesting() {
        let sq = |c: f64, r: f64| vec![(c - r, -r), (c + r, -r), (c + r, r), (c - r, r)];
        let r = regions(vec![sq(0.0, 2.0), sq(0.0, 3.0), sq(0.0, 1.0), sq(9.0, 1.0), vec![(0.0, 0.0)]]);
        assert_eq!(r, vec![vec![sq(0.0, 3.0), sq(0.0, 2.0)], vec![sq(0.0, 1.0)], vec![sq(9.0, 1.0)]]);
    }
}
