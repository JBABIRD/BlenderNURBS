# SPDX-License-Identifier: GPL-3.0-or-later
"""Closed (periodic) curves and surfaces stay closed when their CVs are moved.

Alias holds a periodic curve of n spans as n CVs (alias_check/CLOSE_2027.md: 7 CVs, 7 spans). Surfcore's cage has them with the
first `degree` CVs a second time at the end, so moving one of a pair alone would open the curve. After a change in the view the
other one follows here, whatever tool moved the CV (from the depsgraph handler, like symmodel.py)."""
import json

import numpy as np


def _wraps(deg, k, n):
    """Are the last `deg` of n CVs the first ones again (a periodic knot vector)?"""
    m = n - deg
    if deg < 1 or m < deg or len(k) != n + deg + 1:
        return False
    k = np.asarray(k, dtype=np.float64)
    T, eps = k[n] - k[deg], 1e-9 * max(float(k[-1] - k[0]), 1e-300)
    return k[deg] - k[0] > eps and float(np.abs(k[m:] - k[:2 * deg + 1] - T).max()) < eps


def pairs(ob):
    """[(CVs, the same ones again)] index arrays for each closed direction of a curve or surface."""
    from . import is_surface, surf_def
    from .curves import curve_def
    if is_surface(ob):
        d = surf_def(ob)
        I = np.arange(d["nu"] * d["nv"]).reshape(d["nu"], d["nv"])
        out = []
        if _wraps(d["du"], d["ku"], d["nu"]):
            out.append((I[:d["du"]].ravel(), I[-d["du"]:].ravel()))
        if _wraps(d["dv"], d["kv"], d["nv"]):
            out.append((I[:, :d["dv"]].ravel(), I[:, -d["dv"]:].ravel()))
        return out
    d = curve_def(ob)
    deg, n = d["degree"], len(d["knots"]) - d["degree"] - 1
    return [(np.arange(deg), np.arange(n - deg, n))] if _wraps(deg, d["knots"], n) else []


def enforce(ob):
    """After CVs were moved in the view: a CV and its double are in the same place again; the one that moved (further) leads.
    True when it wrote."""
    from . import CV_KEY, cage_array
    if ob.type != 'MESH' or not len(ob.data.vertices):      # a blend, or controls off: nothing was moved by hand
        return False
    ps = pairs(ob)
    if not ps:
        return False
    P = cage_array(ob)
    last = np.array(ob.get(CV_KEY, ()), dtype=np.float64).reshape(-1, 3)
    if last.shape != P.shape:
        return False
    way = np.linalg.norm(P - last, axis=1)
    if not way.any():
        return False
    Q, size = P.copy(), float(np.ptp(last, axis=0).max()) or 1.0
    for a, b in ps:
        if np.abs(last[a] - last[b]).max() > 1e-6 * size:   # it was open before
            continue
        lead = way[a] >= way[b]
        Q[b[lead]], Q[a[~lead]] = Q[a[lead]], Q[b[~lead]]
        way[a] = way[b] = np.maximum(way[a], way[b])        # (a corner of a surface closed in both directions)
    ob[CV_KEY] = [float(c) for c in P.ravel()]              # what the next change is measured from
    if not (np.abs(Q - P).max(axis=1) > 1e-12 * size).any():
        return False
    from .symmodel import _write
    _write(ob, Q)
    return True
