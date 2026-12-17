// SPDX-License-Identifier: Apache-2.0
//! Mutation fuzzing of the IGES and STEP readers (no dependencies, stable Rust).
//!
//! Files from other people are the main way untrusted data reaches the add-on. Every mutated file
//! must: return (Ok or Err) within a time limit, never panic or overflow the stack, and every surface
//! and curve it returns must be well formed (knot counts, finite numbers, positive weights), so the
//! code after the import never sees broken geometry.
//!
//! Quick run in every `cargo test`; long run: `SURFCORE_FUZZ_ITERS=20000 cargo test --release
//! --test fuzz_readers -- --nocapture`.
use std::sync::mpsc;
use std::time::Duration;
use surfcore::iges_read::{read_iges, IgesModel};
use surfcore::step_read::read_step;

struct Rng(u64);
impl Rng {
    fn next(&mut self) -> u64 {
        let mut x = self.0;
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        self.0 = x;
        x
    }
    fn below(&mut self, n: usize) -> usize {
        if n == 0 { 0 } else { (self.next() % n as u64) as usize }
    }
}

const NUMBERS: &[&str] = &[
    "0", "-1", "1", "2", "1e308", "-1e308", "1e-308", "1.E30", "99999999999", "2147483647",
    "-2147483648", "NaN", "inf", "-0", "0.", "1000000", "65", "7",
];

fn mutate(src: &str, rng: &mut Rng) -> String {
    let mut lines: Vec<String> = src.lines().map(String::from).collect();
    for _ in 0..1 + rng.below(4) {
        if lines.is_empty() {
            break;
        }
        let i = rng.below(lines.len());
        match rng.below(7) {
            0 => {
                // one character replaced by a random printable one
                let mut b: Vec<char> = lines[i].chars().collect();
                if !b.is_empty() {
                    let j = rng.below(b.len());
                    b[j] = (b' ' + rng.below(95) as u8) as char;
                }
                lines[i] = b.into_iter().collect();
            }
            1 | 2 => {
                // a number replaced by an extreme one
                let l = lines[i].clone();
                let spans: Vec<(usize, usize)> = {
                    let mut v = Vec::new();
                    let b = l.as_bytes();
                    let mut k = 0;
                    while k < b.len() {
                        if b[k].is_ascii_digit() {
                            let s = k;
                            while k < b.len() && (b[k].is_ascii_digit() || b[k] == b'.' || b[k] == b'E' || b[k] == b'e') {
                                k += 1;
                            }
                            v.push((s, k));
                        } else {
                            k += 1;
                        }
                    }
                    v
                };
                if !spans.is_empty() {
                    let (s, e) = spans[rng.below(spans.len())];
                    let n = NUMBERS[rng.below(NUMBERS.len())];
                    lines[i] = format!("{}{}{}", &l[..s], n, &l[e..]);
                }
            }
            3 => {
                lines.remove(i);
            }
            4 => {
                let l = lines[i].clone();
                lines.insert(i, l);
            }
            5 => {
                let j = rng.below(lines.len());
                lines.swap(i, j);
            }
            _ => {
                lines.truncate(i);
            }
        }
    }
    let mut s = lines.join("\n");
    s.push('\n');
    s
}

fn finite(x: f64) -> bool {
    x.is_finite()
}

/// Everything the importer hands on must be well formed.
fn check_model(m: &IgesModel) -> Result<(), String> {
    for f in &m.faces {
        let s = &f.surface;
        if s.degree_u < 1 || s.degree_v < 1 {
            return Err(format!("face {}: degree {} x {}", f.label, s.degree_u, s.degree_v));
        }
        if s.knots_u.len() != s.count_u + s.degree_u + 1 || s.knots_v.len() != s.count_v + s.degree_v + 1 {
            return Err(format!("face {}: knot counts", f.label));
        }
        if s.points.len() != s.count_u * s.count_v {
            return Err(format!("face {}: point count", f.label));
        }
        if !s.knots_u.iter().chain(&s.knots_v).all(|&k| finite(k))
            || s.knots_u.windows(2).any(|w| w[1] < w[0])
            || s.knots_v.windows(2).any(|w| w[1] < w[0])
        {
            return Err(format!("face {}: knots not finite / not increasing", f.label));
        }
        if !s.points.iter().all(|p| finite(p.x) && finite(p.y) && finite(p.z)) {
            return Err(format!("face {}: points not finite", f.label));
        }
        if let Some(w) = &s.weights {
            if w.len() != s.points.len() || !w.iter().all(|&x| finite(x) && x > 0.0) {
                return Err(format!("face {}: weights", f.label));
            }
        }
        if !f.loops.iter().flatten().all(|&(u, v)| finite(u) && finite(v)) {
            return Err(format!("face {}: trim loop not finite", f.label));
        }
        let (u0, u1) = (s.knots_u[s.degree_u], s.knots_u[s.count_u]);
        let (v0, v1) = (s.knots_v[s.degree_v], s.knots_v[s.count_v]);
        for (a, b) in [(0.0, 0.0), (0.5, 0.5), (1.0, 1.0), (0.3, 0.9)] {
            let p = s.point(u0 + a * (u1 - u0), v0 + b * (v1 - v0));
            if !(finite(p.x) && finite(p.y) && finite(p.z)) {
                return Err(format!("face {}: evaluates to a non-finite point", f.label));
            }
        }
    }
    for c in &m.curves {
        let k = &c.curve;
        if k.degree < 1 || k.knots.len() != k.points.len() + k.degree + 1 {
            return Err(format!("curve {}: degree / knot count", c.label));
        }
        if !k.knots.iter().all(|&x| finite(x)) || k.knots.windows(2).any(|w| w[1] < w[0]) {
            return Err(format!("curve {}: knots", c.label));
        }
        if !k.points.iter().all(|p| finite(p.x) && finite(p.y) && finite(p.z)) {
            return Err(format!("curve {}: points not finite", c.label));
        }
        if let Some(w) = &k.weights {
            if w.len() != k.points.len() || !w.iter().all(|&x| finite(x) && x > 0.0) {
                return Err(format!("curve {}: weights", c.label));
            }
        }
        let (t0, t1) = (k.knots[k.degree], k.knots[k.points.len()]);
        for a in [0.0, 0.5, 1.0] {
            let p = k.point(t0 + a * (t1 - t0));
            if !(finite(p.x) && finite(p.y) && finite(p.z)) {
                return Err(format!("curve {}: evaluates to a non-finite point", c.label));
            }
        }
    }
    if !(m.unit_mm.is_finite() && m.unit_mm > 0.0) {
        return Err(format!("unit_mm {}", m.unit_mm));
    }
    Ok(())
}

/// Read in a worker thread with a time limit; a panic inside is a finding too (the bridge catches it,
/// but a reader should return Err).
fn run_one(text: String, step: bool) -> Result<(), String> {
    let (tx, rx) = mpsc::channel();
    let t = text.clone();
    std::thread::Builder::new()
        .stack_size(8 << 20)
        .spawn(move || {
            let r = std::panic::catch_unwind(|| if step { read_step(&t) } else { read_iges(&t) });
            let out = match r {
                Err(e) => Err(format!(
                    "panic: {}",
                    e.downcast_ref::<String>().cloned().or_else(|| e.downcast_ref::<&str>().map(|s| s.to_string())).unwrap_or_default()
                )),
                Ok(Err(_)) => Ok(()),
                Ok(Ok(m)) => std::panic::catch_unwind(|| check_model(&m)).unwrap_or_else(|_| Err("panic while evaluating the result".into())),
            };
            let _ = tx.send(out);
        })
        .unwrap();
    match rx.recv_timeout(Duration::from_secs(20)) {
        Ok(r) => r,
        Err(_) => Err("no answer within 20 s (hang or runaway allocation)".into()),
    }
}

fn seeds() -> Vec<(&'static str, String, bool)> {
    let dir = concat!(env!("CARGO_MANIFEST_DIR"), "/tests/");
    let mut v = Vec::new();
    for (name, step) in [("data_tray.igs", false), ("data_struct90.igs", false), ("data_struct91.igs", false), ("data_brep.igs", false), ("data_revolve.igs", false),
        ("data_subfig.igs", false), ("data_bounded.igs", false), ("data_conic.igs", false), ("data_ruled.igs", false), ("data_analytic.igs", false), ("data_spline.igs", false), ("data_seam.igs", false), ("data_more.igs", false), ("data_more.stp", true), ("data_units.stp", true), ("data_plate.stp", true), ("data_sphere.stp", true), ("data_swept.stp", true), ("data_assembly.stp", true), ("data_ring.stp", true)] {
        v.push((name, std::fs::read_to_string(format!("{dir}{name}")).unwrap(), step));
    }
    v
}

#[test]
fn mutated_files_are_safe() {
    let iters: usize = std::env::var("SURFCORE_FUZZ_ITERS").ok().and_then(|s| s.parse().ok()).unwrap_or(150);
    std::panic::set_hook(Box::new(|_| {})); // panics are reported below, not printed one by one
    let mut found: Vec<String> = Vec::new();
    for (si, (name, text, step)) in seeds().into_iter().enumerate() {
        // the unmutated seed must read cleanly
        if let Err(e) = run_one(text.clone(), step) {
            found.push(format!("{name} (unmutated): {e}"));
        }
        for i in 0..iters {
            let seed = 0x9E37_79B9_7F4A_7C15u64 ^ ((si as u64) << 40) ^ (i as u64 + 1);
            let mut rng = Rng(seed);
            let m = mutate(&text, &mut rng);
            if let Err(e) = run_one(m, step) {
                found.push(format!("{name} case {i} (seed {seed:#x}): {e}"));
                if found.len() > 40 {
                    break;
                }
            }
        }
    }
    let _ = std::panic::take_hook();
    if !found.is_empty() {
        let mut kinds: std::collections::BTreeMap<String, usize> = Default::default();
        for f in &found {
            let k = f.split(": ").skip(1).collect::<Vec<_>>().join(": ");
            *kinds.entry(k).or_default() += 1;
        }
        panic!("{} findings:\n{}\n\nfirst ones:\n{}", found.len(),
            kinds.iter().map(|(k, n)| format!("  {n} x {k}")).collect::<Vec<_>>().join("\n"),
            found.iter().take(10).cloned().collect::<Vec<_>>().join("\n"));
    }
}
