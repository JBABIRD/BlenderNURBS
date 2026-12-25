# SPDX-License-Identifier: GPL-3.0-or-later
"""Transformer Rig: stress (Alias: "Failed. Stress exceeds threshold.").

Alias' help: "This error condition is triggered if there is too much stress in the shape modification, typically due to conflicting modifiers and
constraints simultaneously forcing the surface to move and stay put." Measured in Alias 2027.1 (alias_check/TRANSFORMER_RIG_2027.md, 13 limits
within 0.7 %): at each sample the mean of |difference of the moves| / distance to every other sample, weighted by 1 / distance;
the rig fails where the largest one is over 2. The targets then stay as they were last; one red arrow, "Max stress", shows the sample.
"""
import numpy as np

THRESHOLD = 2.0


def stress(P, V):
    """(largest stress, its sample) of samples P with the moves V."""
    P, V = np.asarray(P, dtype=float).reshape(-1, 3), np.asarray(V, dtype=float).reshape(-1, 3)
    if len(P) < 2 or not V.any():
        return 0.0, 0
    S = np.zeros(len(P))
    for i in range(0, len(P), 500):                      # (in stretches: up to some thousand samples)
        near = np.linalg.norm(P[i:i + 500, None] - P[None], axis=2)
        w = np.divide(1.0, near, out=np.zeros_like(near), where=near > 0)       # (itself, and what coincides with it, left out)
        apart = np.linalg.norm(V[i:i + 500, None] - V[None], axis=2)
        S[i:i + 500] = (apart * w * w).sum(axis=1) / np.maximum(w.sum(axis=1), 1e-300)
    i = int(S.argmax())
    return float(S[i]), i


def pull(P, V, i):
    """The move for the arrow at sample i: its own, or for a sample that holds still the move of what pulls most on it."""
    if np.linalg.norm(V[i]) > 0:
        return V[i]
    near = np.linalg.norm(P - P[i], axis=1)
    near[near <= 0] = np.inf
    return V[int((np.linalg.norm(V - V[i], axis=1) / near ** 2).argmax())]


def arrows(places, toward):
    """Line ends of the red arrows of [(place, move, arrow length)]: each points to its place, along the move; toward: the direction to the viewer."""
    out = []
    for p, move, length in places:
        a = move / np.linalg.norm(move)
        side = np.cross(a, toward)
        if np.linalg.norm(side) < 1e-6:                    # (seen along the arrow)
            side = np.cross(a, np.eye(3)[int(np.abs(a).argmin())])
        side = side / np.linalg.norm(side)
        out += [p - length * a, p]
        for s in (1, -1):
            out += [p, p - 0.3 * length * a + s * 0.12 * length * side]
    return np.array(out).reshape(-1, 3)
