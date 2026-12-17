// SPDX-License-Identifier: Apache-2.0
//! Reads IGES / STEP files and prints one line per file (faces, loops, curves, groups, shells, warnings, seconds and
//! a hash of everything read) and, with `-v OUTDIR`, one line per face and curve into OUTDIR/<n>.txt, so that two
//! versions of the readers can be compared: `cargo run --release --example read_digest -- [-v DIR] FILE...`.
use std::fmt::Write as _;
use surfcore::iges_read::{read_iges, IgesModel};
use surfcore::step_read::read_step;
use surfcore::vec3::Vec3;

struct H(u64);
impl H {
    fn add(&mut self, x: u64) {
        self.0 = (self.0 ^ x).wrapping_mul(0x0000_0100_0000_01B3).rotate_left(23);
    }
    fn f(&mut self, x: f64) {
        self.add(if x == 0.0 { 0 } else { x.to_bits() });
    }
    fn p(&mut self, p: &Vec3) {
        self.f(p.x);
        self.f(p.y);
        self.f(p.z);
    }
    fn s(&mut self, s: &str) {
        s.bytes().for_each(|b| self.add(b as u64));
    }
}

fn lines(m: &IgesModel) -> Vec<String> {
    let mut out = Vec::new();
    for f in &m.faces {
        let s = &f.surface;
        let (mut g, mut l) = (H(1), H(2));
        s.knots_u.iter().chain(&s.knots_v).for_each(|&k| g.f(k));
        s.points.iter().for_each(|p| g.p(p));
        s.weights.iter().flatten().for_each(|&w| g.f(w));
        let mut area = 0.0;
        for lp in &f.loops {
            let mut a = 0.0;
            for (k, p) in lp.iter().enumerate() {
                l.f(p.0);
                l.f(p.1);
                let q = lp[(k + 1) % lp.len()];
                a += p.0 * q.1 - q.0 * p.1;
            }
            l.add(lp.len() as u64);
            area += a.abs() / 2.0;
        }
        out.push(format!(
            "F {} {} {}x{} {}x{} loops {} natural {} surf {:016x} loop {:016x} area {:.6e} color {:?} level {} hidden {}",
            f.meta.de, f.label, s.degree_u, s.degree_v, s.count_u, s.count_v, f.loops.len(), f.natural, g.0, l.0, area, f.color, f.meta.level, f.meta.hidden
        ));
    }
    for c in &m.curves {
        let k = &c.curve;
        let mut g = H(3);
        k.knots.iter().for_each(|&x| g.f(x));
        k.points.iter().for_each(|p| g.p(p));
        k.weights.iter().flatten().for_each(|&w| g.f(w));
        out.push(format!("C {} {} deg {} cvs {} {:016x} level {} hidden {}", c.meta.de, c.label, k.degree, k.points.len(), g.0, c.meta.level, c.meta.hidden));
    }
    for (k, (n, v)) in m.groups.iter().enumerate() {
        out.push(format!("G {n} {} parent {:?}", v.len(), m.group_parents.get(k)));
    }
    for (n, v) in &m.shells {
        out.push(format!("S {n} {}", v.len()));
    }
    for (l, n) in &m.level_names {
        out.push(format!("L {l} {n}"));
    }
    out.extend(m.warnings.iter().map(|w| format!("W {w}")));
    out
}

fn main() {
    let mut args: Vec<String> = std::env::args().skip(1).collect();
    let mut dir = None;
    if args.first().map_or(false, |a| a == "-v") && args.len() > 1 {
        dir = Some(args[1].clone());
        args.drain(..2);
    }
    for (n, path) in args.iter().enumerate() {
        let text = match std::fs::read(path) {
            Ok(b) => String::from_utf8_lossy(&b).into_owned(),
            Err(e) => {
                println!("{n}: {e}");
                continue;
            }
        };
        let low = path.to_lowercase();
        let t = std::time::Instant::now();
        let r = if low.ends_with(".stp") || low.ends_with(".step") { read_step(&text) } else { read_iges(&text) };
        let dt = t.elapsed().as_secs_f64();
        match r {
            Err(e) => println!("{n}: error {e}"),
            Ok(m) => {
                let ls = lines(&m);
                let mut h = H(7);
                ls.iter().for_each(|l| h.s(l));
                let loops: usize = m.faces.iter().map(|f| f.loops.len()).sum();
                let npts: usize = m.faces.iter().flat_map(|f| &f.loops).map(|l| l.len()).sum();
                println!(
                    "{n}: faces {} loops {loops} (points {npts}) curves {} groups {} shells {} unit {} warnings {} hash {:016x}  {dt:.2} s",
                    m.faces.len(), m.curves.len(), m.groups.len(), m.shells.len(), m.unit_mm, m.warnings.len(), h.0
                );
                if let Some(d) = &dir {
                    let mut t = String::new();
                    ls.iter().for_each(|l| {
                        let _ = writeln!(t, "{l}");
                    });
                    let _ = std::fs::write(format!("{d}/{n}.txt"), t);
                }
            }
        }
    }
}
