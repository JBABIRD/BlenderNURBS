# SPDX-License-Identifier: GPL-3.0-or-later
"""Large matrices of the fits, multiplied and solved. Blender's numpy has no matrix library: it multiplies in three plain loops across the rows of
memory, and a scan's 40 000 samples of 400 CVs, transposed times themselves, took 45 seconds. The core's products (dense.rs) skip
the zeros, take the memory in order and use all cores; every sum is added up in the same order, so the numbers are the same to the last bit
and older files' histories build the same shapes."""
import numpy as np

SMALL = 300_000                                 # multiplications numpy does at once, faster than the way to the core


def _bytes(X):
    return np.ascontiguousarray(X, np.float64).tobytes()


def _read(b, *shape):
    return np.frombuffer(b, np.float64).reshape(shape).copy()


def gram(A):
    """A.T @ A."""
    if A.size * A.shape[1] < SMALL:
        return A.T @ A
    from . import sc
    return _read(sc.transposed_product(_bytes(A), len(A)), A.shape[1], A.shape[1])


def tdot(A, B):
    """A.T @ B; B: a matrix or one column (n,)."""
    if A.size * (B.size // max(len(B), 1)) < SMALL:
        return A.T @ B
    from . import sc
    return _read(sc.transposed_product(_bytes(A), len(A), _bytes(B)), A.shape[1], *B.shape[1:])


def tensor(Bu, Bv):
    """The matrix of a tensor fit: row k holds Bu[k, i] Bv[k, j] in column i nv + j."""
    return (Bu[:, :, None] * Bv[:, None, :]).reshape(len(Bu), Bu.shape[1] * Bv.shape[1])


def tensor_normal(Bu, Bv, T):
    """(A.T @ A, A.T @ T) of A = tensor(Bu, Bv), without A in memory (100 000 samples of 900 CVs: 700 MB)."""
    n = Bu.shape[1] * Bv.shape[1]
    if len(Bu) * n * n < SMALL:
        A = tensor(Bu, Bv)
        return A.T @ A, A.T @ T
    from . import sc
    G, r = sc.tensor_normal(_bytes(Bu), _bytes(Bv), _bytes(T), len(Bu))
    return _read(G, n, n), _read(r, n, *T.shape[1:])


def tensor_at(Bu, Bv, X):
    """tensor(Bu, Bv) @ X, some rows at a time."""
    step = max(1, 4_000_000 // max(Bu.shape[1] * Bv.shape[1], 1))
    return np.concatenate([tensor(Bu[i:i + step], Bv[i:i + step]) @ X for i in range(0, max(len(Bu), 1), step)])


def grid(Bu, Bv, P):
    """np.einsum("ai,bj,ijk->abk", Bu, Bv, P), one direction after the other: 161 x 161 places of 43 x 43 CVs took 4 s at once."""
    return np.einsum("bj,ajk->abk", Bv, np.einsum("ai,ijk->ajk", Bu, P))


def at_pairs(Bu, Bv, P):
    """np.einsum("ai,aj,ijk->ak", Bu, Bv, P) for B-spline matrices: a row's numbers that are not 0 stand side by side."""
    def window(B):
        on = B != 0
        first = np.where(on.any(axis=1), on.argmax(axis=1), 0)
        wide = int((np.where(on.any(axis=1), B.shape[1] - on[:, ::-1].argmax(axis=1), 1) - first).max(initial=1))
        return np.minimum(first, B.shape[1] - wide)[:, None] + np.arange(wide)
    a, i, j = np.arange(len(Bu))[:, None], window(Bu), window(Bv)
    return np.einsum("aj,ajk->ak", Bv[a, j], np.einsum("ai,aijk->ajk", Bu[a, i], P[i[:, :, None], j[:, None]]))


def solve(M, B):
    """np.linalg.solve for the symmetric M of a fit whose CVs or vertices meet only their neighbours. Up to 1000 unknowns numpy's own (the same
    bits as ever); above, the core's band of the numbers that are not 0 (4000 unknowns: 20 s before), or numpy's again where M hardly
    holds its unknowns and two ways of solving would differ."""
    n = len(M)
    if n > 1000 and __package__:                # (nurbssubd's test runs without the core)
        from . import sc
        i, j = np.nonzero(M)
        x = sc.sparse_symmetric_solve(i.astype(np.uint32).tobytes(), j.astype(np.uint32).tobytes(), M[i, j].tobytes(), n, _bytes(B)) \
            if len(i) < 0.3 * n * n else None
        if x is not None:
            return _read(x, *B.shape)
    return np.linalg.solve(M, B)


def along(crv, us, nder=0):
    """The core's curve_eval at every parameter us: [len(us), nder + 1, 3]."""
    from . import sc
    return _read(sc.curve_eval_each(crv, _bytes(us), nder), -1, nder + 1, 3)


def frames(S, uv):
    """The core's point, derivative along u and along v of the surface at every (u, v): [len(uv), 3, 3]."""
    from . import sc
    return _read(sc.surface_frames_each(S, _bytes(uv)), -1, 3, 3)


def closest(S, P):
    """The core's surface_closest of every point of P on its own, all at once: rows (u, v, distance)."""
    from . import sc
    return _read(sc.surface_closest_each(S, _bytes(P)), -1, 3)
