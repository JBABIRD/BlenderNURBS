// SPDX-License-Identifier: Apache-2.0
//! Independent work on all cores (std only): the file readers' faces.

/// `f` of every item, in the items' order, on up to 16 threads that take `chunk` items at a time. A panic in `f` comes
/// out here, as it would without threads.
pub fn map<T: Sync, R: Send>(items: &[T], chunk: usize, f: impl Fn(&T) -> R + Sync) -> Vec<R> {
    let chunk = chunk.max(1);
    let n_chunks = items.len().div_ceil(chunk);
    let threads = std::thread::available_parallelism().map_or(1, |n| n.get()).clamp(1, 16).min(n_chunks.max(1));
    if threads <= 1 {
        return items.iter().map(f).collect();
    }
    let next = std::sync::atomic::AtomicUsize::new(0);
    let mut parts: Vec<(usize, Vec<R>)> = std::thread::scope(|sc| {
        let work = || {
            let mut got = Vec::new();
            loop {
                let k = next.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
                if k >= n_chunks {
                    break got;
                }
                got.push((k, items[k * chunk..((k + 1) * chunk).min(items.len())].iter().map(&f).collect()));
            }
        };
        // (closures that only borrow are Copy: every thread gets the same one)
        let hs: Vec<_> = (0..threads).map(|_| std::thread::Builder::new().stack_size(8 << 20).spawn_scoped(sc, work)).collect();
        let mut all: Vec<(usize, Vec<R>)> = Vec::new();
        for h in hs.into_iter().flatten() {
            match h.join() {
                Ok(v) => all.extend(v),
                Err(e) => std::panic::resume_unwind(e),
            }
        }
        all
    });
    parts.sort_by_key(|p| p.0);
    // (a thread that could not be started leaves its share to the others; with none at all, here)
    if parts.len() < n_chunks {
        return items.iter().map(f).collect();
    }
    parts.into_iter().flat_map(|p| p.1).collect()
}

/// [`map`] when there is enough work (starting threads takes longer than a small job), else one after the other.
pub(crate) fn map_if<T: Sync, R: Send>(many: bool, items: &[T], chunk: usize, f: impl Fn(&T) -> R + Sync) -> Vec<R> {
    if many { map(items, chunk, f) } else { items.iter().map(f).collect() }
}
