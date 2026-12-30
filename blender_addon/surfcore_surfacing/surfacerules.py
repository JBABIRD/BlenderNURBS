# SPDX-License-Identifier: GPL-3.0-or-later
"""Surface Checker's rules, without Blender: the phases and their limits, what the measurements mean for a phase (`judge`), what was fixed or is new since
the check before (`compare`), the reports (text, CSV, HTML).

A phase is {"checks": {key: {"mode": "ON" / "INFO" / "OFF", "limit": number}}, "design": degrees, "search": mm, "flat": metres}. INFO: listed, but the part
passes all the same. The limits of the four phases are starting values, ordinary rules of thumb: no standard. Every number can be changed, saved, exported.

`Part` holds the measurements of a run (all lengths in mm); judging it for another phase needs no new measuring. The continuity limits as Surface
Continuity: the curvature jump is |ka - kb| / (|ka| + |kb|).

Inversions (user request 2026-12-30: "a shallow lake", requested out by the toolmakers, but negotiable: a recommendation, no fault): places hollow in every
direction on the outside of the skin. Measured by the core (hollows.rs); Report Only in every phase, the user can make them count."""
import copy
import csv
import html
import io
import json
import math

import numpy as np

# key, title, unit ("" = no limit), colour of the marks, what is checked
CHECKS = [
    ("g0", "Gaps (G0)", "mm", (1.0, 0.15, 0.15), "Largest distance between the edges of neighbouring surfaces, also where they overlap"),
    ("g1", "Kinks (G1)", "deg", (1.0, 0.55, 0.05), "Largest angle between neighbouring surfaces along their shared edge"),
    ("g2", "Curvature Jumps (G2)", "%", (1.0, 0.92, 0.1), "Largest difference of the curvature across a shared edge, |k1 - k2| / (|k1| + |k2|). "
                                                         "Looked at where the edge is tangent"),
    ("g3", "Curvature Flow (G3)", "%", (0.65, 0.95, 0.15), "Largest difference of the change of curvature across a shared edge. Looked at where the edge "
                                                         "is curvature continuous"),
    ("inv", "Inversions", "mm", (0.05, 0.45, 1.0), "Areas of the outside that are hollow in every direction, like a shallow lake, deeper than this. The depth is that "
                                                  "of the water that could stand there. Toolmakers ask to take them out: a recommendation"),
    ("flipped", "Flipped Normals", "", (0.95, 0.95, 0.95), "Surfaces whose normal points to the other side than that of the surfaces around them"),
    ("fold", "Folded Surfaces", "", (0.9, 0.2, 1.0), "Surfaces that fold over themselves"),
    ("net", "Inverted CV Net", "", (0.65, 0.45, 1.0), "Rows of CVs that run back on themselves"),
    ("dup", "Duplicates", "mm", (0.1, 0.85, 1.0), "Copies of a surface and surfaces lying inside another one, within this distance"),
    ("edge", "Mini Edges", "mm", (0.2, 1.0, 0.45), "Edges shorter than this"),
    ("sliver", "Mini Surfaces", "mm", (0.1, 0.75, 0.55), "Surfaces narrower than this (slivers)"),
    ("trim", "Self-Intersecting Trims", "", (1.0, 0.35, 0.65), "Trims that cross themselves or each other"),
    ("degen", "Degenerate Edges", "", (0.75, 0.6, 0.45), "Edges drawn together to a point, CVs on one point, corners without an angle"),
    ("degree", "Degree", "max", (0.45, 0.65, 1.0), "Surfaces of a higher degree"),
    ("spans", "Spans", "max", (0.35, 0.5, 0.95), "Surfaces with more spans in one direction"),
    ("wavy", "Waviness", "max", (0.25, 0.8, 0.85), "Surfaces that change the side they bend to more often along a line"),
    ("knots", "Multiple Knots", "", (0.6, 0.6, 0.75), "Knots repeated inside a surface"),
    ("unread", "Not Checked", "", (1.0, 0.0, 0.0), "Surfaces that could not be read"),
    ("design", "Design Edges", "", (0.5, 0.5, 0.55), "Edges sharper than the design edge angle: meant to be sharp, no fault"),
    ("recess", "Designed Hollows", "mm", (0.35, 0.5, 0.65), "Deeper hollows (number plate, handle cup, scoop) and those open along the border of the skin: meant to be so, no fault"),
]
NOTED = ("design", "recess")                                               # listed apart, neither fault nor recommendation
TITLE = {c[0]: c[1] for c in CHECKS}
UNIT = {c[0]: c[2] for c in CHECKS}
COLOUR = {c[0]: c[3] for c in CHECKS}
TELLS = {c[0]: c[4] for c in CHECKS}
KEYS = [c[0] for c in CHECKS if c[0] != "unread" and c[0] not in NOTED]     # those with a rule in a phase
WHOLE = {"degree", "spans", "wavy"}                                        # limits that are whole numbers
SMALL = {"edge", "sliver"}                                                 # limits not to fall below
QUALITY = ("degree", "spans", "wavy", "knots")                             # the layout of the CVs

NAMES = ("Concept", "Development", "Class A", "Final Release")
DEFAULT = "Class A"
_TABLE = {        # Concept, Development, Class A, Final Release: the limit, with "i" report only, None off
    "g0": (0.1, 0.05, 0.02, 0.01), "g1": (0.5, 0.2, 0.1, 0.05), "g2": (None, 20.0, 10.0, 5.0), "g3": (None, None, "20i", 20.0),
    "inv": ("0.005i", "0.005i", "0.005i", "0.005i"),       # (user decision: found everywhere, a fault nowhere; rather one too many than one missed)
    "flipped": ("0i", 0, 0, 0), "fold": (0, 0, 0, 0), "net": ("0i", 0, 0, 0), "dup": (0.01, 0.01, 0.01, 0.01),
    "edge": (0.05, 0.1, 0.2, 0.5), "sliver": (0.05, 0.1, 0.2, 0.3), "trim": (0, 0, 0, 0), "degen": (None, "0i", "0i", 0),
    "degree": (None, 9, 7, 7), "spans": (None, 20, 8, 4), "wavy": (None, 3, 2, 1), "knots": (None, "0i", 0, 0)}
NOTE = "The limits are set by the user. Those that come with the add-on are rules of thumb, not a standard."

LEAST = 0.05            # mm: a shorter stretch of two edges beside each other is no shared edge
SAME = 0.01             # mm: surfaces this close to an edge all belong to it
WAVE = 0.005            # mm: the height from which a wave counts
CROSS = 0.01            # mm: the length a crossing of trims must cut off
DOUBLE = 0.05           # mm: duplicates are looked for up to this distance (or the limit, where that is more)
BACK = 170.0            # degrees: from here on a surface does not go on beyond the edge, it lies on the other
EXACT = 1e-5            # mm: copies closer than this are exact
STEP = 5.0              # mm: distance of the points the first search for inversions looks at
SHALLOW = 0.002         # mm: what is less deep is not even measured (CVs written with three decimals make as much)
OPEN = 0.5              # share of its outline along borders of the skin from which a hollow is open, no inversion
FIRST = 50.0            # severity of what has no number: before gaps up to 50 times the limit


def _default(i):
    checks = {}
    for k in KEYS:
        v = _TABLE[k][i]
        info = isinstance(v, str)
        used = next(x for x in _TABLE[k][i:] if x is not None) if v is None else v     # (off: the next phase's limit, for when it is switched on)
        lim = float(used[:-1]) if isinstance(used, str) else float(used)
        checks[k] = {"mode": "OFF" if v is None else "INFO" if info else "ON", "limit": lim}
    return {"checks": checks, "design": 5.0, "search": 0.5, "flat": 100.0, "lake": 10.0, "recess": 3.0}


def defaults():
    return {n: _default(i) for i, n in enumerate(NAMES)}


def clean(phase, base=None):
    """A phase as read from a file: every value there and a sound one, or `base`'s (ValueError: it is no phase)."""
    if not isinstance(phase, dict) or not isinstance(phase.get("checks"), dict):
        raise ValueError("no phase in it")
    out = copy.deepcopy(base or defaults()[DEFAULT])

    def number(v, old, least=0.0):
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= least else old
    for k in KEYS:
        c = phase["checks"].get(k)
        if isinstance(c, dict):
            if c.get("mode") in ("ON", "INFO", "OFF"):
                out["checks"][k]["mode"] = c["mode"]
            out["checks"][k]["limit"] = number(c.get("limit"), out["checks"][k]["limit"])
    out["design"] = min(number(phase.get("design"), out["design"]), 180.0)
    out["search"] = max(number(phase.get("search"), out["search"]), 1e-3)
    out["lake"] = number(phase.get("lake"), out["lake"])
    out["recess"] = number(phase.get("recess"), out["recess"])
    out["flat"] = max(number(phase.get("flat"), out["flat"]), 1e-3)
    return out


def phases_text(phases):
    return json.dumps({"surfcore surface checker": 1, "lengths": "mm", "angles": "degrees", "note": NOTE, "phases": phases}, indent=1)


def phases_read(text):
    """{name: phase} from an exported file (ValueError where it is none)."""
    try:
        d = json.loads(text)
        ph = d["phases"]
        found = {str(n)[:60]: clean(p) for n, p in ph.items()}
    except (KeyError, TypeError, AttributeError, RecursionError, json.JSONDecodeError) as e:
        raise ValueError("no phases of the Surface Checker in this file") from e
    if not found:
        raise ValueError("no phases of the Surface Checker in this file")
    return found


# --------------------------------------------------------------------------- the measurements

class Part:
    """What was measured on the surfaces `names`."""

    def __init__(self, names):
        self.names = names
        self.unread = []                                    # names of surfaces that could not be read
        self.deg, self.spans, self.knots, self.degen = [], [], [], []
        self.single = []
        self.doubles = []
        self.runs = []                                      # (a, b, shared by more, inside a surface)
        self.at = np.zeros(1, dtype=np.int64)               # where the places of each run start
        self.m = np.zeros((0, 10))
        self.flipped, self.shown = set(), set()             # against their neighbours: in the geometry, as shown
        self.lakes = []                                     # inversions: a dict each (see `inversions`)
        self.map = np.zeros((0, 4), np.float32)             # the hollow map: corners of triangles x, y, z, -1..0 a valley, from 0 on a bowl, -2 not hollow
        self.hollow = 0.0                                   # the share of the area hollow in every direction
        self.bend = []                                      # per surface: how much it bends to the outside in all
        self.behind = 0                                     # inversions left out because they are on the B side
        self.other = False                                  # outside is where the normals do not point
        self.used = None                                    # (search, flat, duplicates' limit) measured with


def flat_of(phase):
    return 1.0 / (phase["flat"] * 1000.0)


def used_of(phase):
    """The values of a phase the measuring itself depends on."""
    return phase["search"], phase["flat"], phase["checks"]["dup"]["limit"], phase["design"]


def measuring(part, faces, opposite, phase, tools, checker, chunk=256):
    """Measure `faces` [(surface in mm, trim loops)] into `part`; yields how far it is (0 to 1). opposite: per surface, whether it is shown from its back.
    tools: checkmodel's knot_groups, _span_bounds, degenerate_of; checker: the core's SurfaceChecker class. part.other: outside is the side
    the normals do not point to."""
    ck = checker(tools.CORNER_DEG)
    names, turned = [], []
    n = len(faces)
    for i, (S, loops) in enumerate(faces):
        try:
            if not np.isfinite(np.asarray(S[6], dtype=float)).all():
                raise ValueError("a CV is no finite number")
            ck.add(S, loops)
        except (ValueError, TypeError, OverflowError):
            part.unread.append(part.names[i])
            continue
        names.append(part.names[i])
        turned.append(opposite[i])
        dirs = ((S[2], S[0]), (S[3], S[1]))
        part.deg.append((S[0], S[1]))
        part.spans.append(tuple(len(tools._span_bounds(k, d)) - 1 for k, d in dirs))
        part.knots.append(tuple(sum(1 for _v, m in tools.knot_groups(k, d, 1e-6) if m >= 2) for k, d in dirs))
        part.degen.append(tools.degenerate_of(S, 1e-3))
        if i % chunk == chunk - 1:
            yield 0.3 * i / n
    part.names = names
    ck.prepare()
    yield 0.35
    n = len(names)
    for i in range(0, n, chunk):
        part.single += ck.singles(i, i + chunk, WAVE, CROSS)
        yield 0.35 + 0.2 * min(1.0, (i + chunk) / n)
    search, flat, dup, design = used_of(phase)
    part.doubles = ck.doubles(max(DOUBLE, dup))
    yield 0.65
    out = {i for i, _t in duplicates(part, dup)}
    part.runs = ck.edges(search, SAME, sorted(out))
    yield 0.75
    counts, data, r = [], [], len(part.runs)
    for i in range(0, r, 4 * chunk):
        c, v = ck.measure(i, i + 4 * chunk, flat_of(phase))
        counts.append(np.frombuffer(c, dtype=np.uint32))
        data.append(np.frombuffer(v, dtype=float).reshape(-1, 10))
        yield 0.75 + 0.2 * min(1.0, (i + 4 * chunk) / r)
    if counts:
        part.at = np.concatenate([[0], np.cumsum(np.concatenate(counts).astype(np.int64))])
        part.m = np.concatenate(data)
        # a strip narrower than twice the gap: its far edge is as near as the one beside, no neighbour
        width = np.array([s[1][0] if s else 0.0 for s in part.single])
        run = np.repeat(np.arange(len(part.runs)), np.diff(part.at))
        ends = np.array([(r[0], r[1]) for r in part.runs])[run]
        keep = part.m[:, 3] <= np.maximum(SAME, 0.5 * width[ends].min(axis=1))
        if not keep.all():
            part.at = np.concatenate([[0], np.cumsum(np.bincount(run[keep], minlength=len(part.runs)))])
            part.m = part.m[keep]
    part.used = used_of(phase)
    # which surfaces face the other way than their neighbours (an edge shared by three has no two sides)
    links = []
    for k, (a, b, several, inner) in enumerate(part.runs):
        m = part.m[part.at[k]:part.at[k + 1]]
        if a == b or several or inner or not len(m):
            continue
        ang = middle_angle(m)
        if ang <= BACK:
            size = float(np.linalg.norm(np.diff(m[:, :3], axis=0), axis=1).sum())
            links.append((size / ((1.0 + float(np.median(m[:, 3])) / 0.02) * (1.0 + ang / 30.0)), a, b, bool(m[:, 5].mean() > 0.5)))
    links.sort(key=lambda x: -x[0])
    part.flipped |= against(n, links)
    part.shown |= against(n, [(w, a, b, same == (turned[a] == turned[b])) for w, a, b, same in links])
    yield 0.95
    inversions(part, ck, design, turned)


def inversions(part, ck, design, turned):
    """The places hollow in every direction, seen from outside: where most of the normals shown point to in each group of joined surfaces (or the other side)."""
    if not hasattr(ck, "hollows"):                          # (a core older than this check)
        return
    outside = [(-1.0 if turned[i] != (i in part.shown) else 1.0) * (-1.0 if part.other else 1.0) for i in range(len(part.names))]
    joints = []                                             # the skin goes on over every edge that is no design edge
    for k, run in enumerate(part.runs):
        m = part.m[part.at[k]:part.at[k + 1]]
        if len(m) >= 2 and not run[3] and not stacked(m) and (np.nan_to_num(m[:, 4]) > design).mean() <= 0.5:
            joints.append((k, float(m[:, 3].max())))
    found, data, (area, hollow), part.bend = ck.hollows(outside, joints, STEP, SHALLOW)
    part.map, part.hollow = np.frombuffer(data, dtype=np.float32).reshape(-1, 4), hollow / area if area else 0.0
    part.lakes = [{"depth": d, "at": at, "up": up, "spill": spill, "length": s[0], "width": s[1], "area": s[2], "radius": s[3], "open": s[4], "wall": s[5],
                   "on": [i for i, _a in on], "fill": np.frombuffer(fill, dtype=np.float32).reshape(-1, 3), "lines": [np.array(ln) for ln in lines], "behind": False}
                  for d, (at, up, spill), s, on, fill, lines in found]


def against(n, links):
    """The surfaces (of 0 to n - 1) whose normal points to the other side than those of the surfaces around them: in each group of connected surfaces the
    smaller side (a tie: the side of the later ones). links: [(weight, a, b, same side)], the surest first: where three surfaces meet within the search
    distance the links can contradict each other, then the long, tight and smooth edges decide and a short one across a gap does not count."""
    up, turn = list(range(n)), [False] * n                  # (the way to the head of the group, turned against it or not)

    def head(i):
        way = []
        while up[i] != i:
            way.append(i)
            i = up[i]
        side = False
        for j in reversed(way):
            side ^= turn[j]
            up[j], turn[j] = i, side
        return i, side

    for _w, a, b, same in links:
        (i, si), (j, sj) = head(a), head(b)
        if i != j:
            up[max(i, j)], turn[max(i, j)] = min(i, j), si ^ sj ^ (not same)
    groups = {}
    for i in range(n):
        h, side = head(i)
        groups.setdefault(h, ([], []))[side].append(i)
    out = set()
    for ones, others in groups.values():
        out.update(ones if len(ones) < len(others) else others)
    return out


def duplicates(part, limit):
    """[(surface too many, what it is)] for the pairs within `limit` mm: of copies all but the first, and surfaces inside another."""
    on = {}
    for a, b, d, _p in part.doubles:
        if d <= limit:
            on.setdefault(a, {})[b] = d
    first, out = {}, []
    for a in sorted(on):
        twins = [b for b in on[a] if a in on.get(b, {})]
        if twins:
            head = min([a] + twins)
            head = first.get(head, head)
            first[a] = head
            if head != a:
                d = on[a].get(head, min(on[a].values()))
                out.append((a, ("COPY", head, d)))
        elif part.single[a][1][0] > 4.0 * limit:            # (a sliver lies on its neighbour anyway)
            b = min(on[a], key=on[a].get)
            out.append((a, ("INSIDE", b, on[a][b])))
    return out


# --------------------------------------------------------------------------- judging

def jumps(m, flat, width=100.0):
    """The jumps of curvature and of its change at the places `m`, 0 to 1 (as the core's jump2, jump3; 0 where a side has none). A change that makes less
    than `flat` over the width of the narrower surface (100 mm at most) is none."""
    ka, kb, ta, tb = m[:, 6], m[:, 7], m[:, 8], m[:, 9]
    with np.errstate(divide="ignore", invalid="ignore"):
        d = np.abs(ka - kb)
        two = np.where(d > flat, d / (np.abs(ka) + np.abs(kb)), 0.0)
        e = np.abs(ta - tb)
        three = np.where(e * np.minimum(width, 100.0) > flat, e / np.maximum(np.abs(ta) + np.abs(tb), ka * ka + kb * kb), 0.0)
    return np.nan_to_num(two), np.nan_to_num(three)


def middle_angle(m):
    a = m[:, 4]
    a = a[~np.isnan(a)]                                     # (none at a pole)
    return float(np.median(a)) if len(a) else 0.0


def stacked(m):
    """Not neighbours: one surface lies over the other, their edges above each other (a second skin close below)."""
    return middle_angle(m) > BACK and float(np.median(m[:, 3])) > SAME


def finding(check, names, at, value=0.0, text="", limit=None, severity=FIRST, lines=(), anchor=None, size=0.0, mode="ON"):
    """at: the place (mm); lines: polylines along it; anchor, size: to know it again in the next check."""
    return {"check": check, "names": list(names), "at": np.asarray(at, dtype=float), "value": value, "text": text, "limit": limit, "severity": severity,
            "lines": list(lines), "anchor": np.asarray(at if anchor is None else anchor, dtype=float), "size": size, "mode": mode, "state": "", "accepted": False}


def shown(check, value):
    """A value or limit as text."""
    if value is None:
        return ""
    u = UNIT[check]
    if u == "mm":
        return f"{value:.4f} mm" if value < 1.0 else f"{value:.2f} mm"
    if u == "deg":
        return f"{value:.3f}\u00b0"
    if u == "%":
        return f"{value:.1f} %"
    return f"{value:.0f}" if u == "max" else ""


WORD = {"g0": "Gap", "g1": "Kink", "g2": "G2", "g3": "G3", "flipped": "Flipped", "fold": "Folded", "net": "CV Net", "dup": "Copy", "edge": "Edge",
        "sliver": "Narrow", "trim": "Trim", "degen": "Degen.", "degree": "Degree", "spans": "Spans", "wavy": "Waves", "knots": "Knots", "unread": "Unread",
        "design": "Sharp", "inv": "Inversion", "recess": "Hollow"}


def brief(f):
    """(one word, the value) of a finding for a narrow list."""
    c, v = f["check"], f["value"]
    if c == "dup":
        return "Inside" if f["text"].startswith("inside") else "Copy", "exact" if v <= EXACT else f"{v:.3f} mm"
    if c == "g0" and "or more" in f["text"]:
        return WORD[c], "\u2265 " + f["text"].split(" or more")[0]
    if UNIT[c] == "mm":
        return WORD[c], f"{v:.3f} mm" if v < 0.1 else f"{v:.2f} mm" if v < 10.0 else f"{v:.1f} mm"
    if c in ("g1", "design"):
        return WORD[c], f"{v:.2f}\u00b0" if v < 10.0 else f"{v:.0f}\u00b0"
    if UNIT[c] == "%":
        return WORD[c], f"{v:.0f} %" if v >= 10.0 else f"{v:.1f} %"
    return WORD[c], f"{v:.0f}" if c in ("net", "trim", "degree", "spans", "wavy", "knots") else ""


def advice(f):
    """A recommendation: an inversion, as long as the phase does not make it count."""
    return f["check"] == "inv" and f["mode"] == "INFO"


def tells(f):
    """A finding in full, for its tooltip."""
    lim = shown(f["check"], f["limit"])
    out = [TITLE[f["check"]] + (f": {f['text']}" if f["text"] else "") + (f" (limit {lim})" if lim else ""), " / ".join(f["names"])]
    if f["accepted"]:
        out.append("Accepted: it does not count")
    elif advice(f):
        out.append("Recommendation: smooth it out or agree on it with the toolmaker. The part passes with it")
    elif f["mode"] == "INFO":
        out.append("Reported only: the part can pass with it")
    if f["state"] == "NEW":
        out.append("New since the last check")
    return "\n".join(out)


def _edges(part, phase, out):
    ck = phase["checks"]
    m, at = part.m, part.at
    if not len(m):
        return 0
    wide = np.array([s[1][0] for s in part.single])
    ends = np.array([(r[0], r[1]) for r in part.runs])
    two, three = jumps(m, flat_of(phase), np.repeat(wide[ends].min(axis=1), np.diff(at)))
    on = {k: ck[k]["mode"] != "OFF" for k in ("g0", "g1", "g2", "g3")}
    lim = {k: ck[k]["limit"] for k in on}
    tangent = lim["g1"] if on["g1"] else phase["design"]
    joint = {}                                              # (check, surfaces) -> its findings: one edge cut in two by a small corner is listed once
    edges = 0

    def add(check, k, i, value):
        a, b, several, inner = part.runs[k]
        P = m[at[k]:at[k + 1], :3]
        names = [part.names[a]] if a == b else [part.names[a], part.names[b]]
        what = "inside the surface" if inner else "at the seam" if a == b else ""
        ln = float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum())
        f = finding(check, names, m[at[k] + i, :3], value, "", lim.get(check), value / max(lim[check], 1e-9) if check != "design" else 0.0,
                    [P], P[len(P) // 2], ln, ck[check]["mode"] if check != "design" else "INFO")
        f["note"] = what
        for g in joint.setdefault((check, a, b, inner), []):
            ends = [g["lines"][0][0], g["lines"][-1][-1]] if len(g["lines"]) == 1 else [x for ln_ in g["lines"] for x in (ln_[0], ln_[-1])]
            if min(float(np.linalg.norm(e - q)) for e in ends for q in (P[0], P[-1])) < 1.0:
                g["lines"].append(P)
                g["size"] += ln
                if value > g["value"]:
                    g["value"], g["at"], g["severity"] = value, f["at"], f["severity"]
                return
        joint[check, a, b, inner].append(f)

    for k in range(len(part.runs)):
        a, b = int(at[k]), int(at[k + 1])
        if b - a < 2 or stacked(m[a:b]) or np.linalg.norm(np.diff(m[a:b, :3], axis=0), axis=1).sum() < LEAST:
            continue
        edges += 1
        gap, ang = m[a:b, 3], np.nan_to_num(m[a:b, 4])
        if middle_angle(m[a:b]) < 90.0:
            tip = ang > BACK                                # (round the tip of a pointed corner: the neighbour's other edge)
            ang[tip] = two[a:b][tip] = three[a:b][tip] = 0.0
        i = int(gap.argmax())
        if on["g0"] and gap[i] > lim["g0"]:
            add("g0", k, i, float(gap[i]))
        i = int(ang.argmax())
        if (ang > phase["design"]).mean() > 0.5:
            add("design", k, i, float(ang[i]))
            continue
        if ang[i] > tangent:
            if on["g1"]:
                add("g1", k, i, float(ang[i]))
            continue
        i = int(two[a:b].argmax())
        if on["g2"] and two[a + i] * 100.0 > lim["g2"]:
            add("g2", k, i, float(two[a + i] * 100.0))
            continue
        i = int(three[a:b].argmax())            # (inside a surface: every knot of a cubic breaks it, Multiple Knots tells)
        if on["g3"] and not part.runs[k][3] and three[a + i] * 100.0 > lim["g3"]:
            add("g3", k, i, float(three[a + i] * 100.0))
    for fs in joint.values():
        for f in fs:
            c = f["check"]
            f["text"] = (f"{f['value']:.1f}\u00b0" if c == "design" else f"{phase['search']:g} mm or more" if c == "g0" and f["value"] >= 0.98 * phase["search"]
                         else shown(c, f["value"])) + (f" {f['note']}" if f["note"] else "")
            out.append(f)
    return edges


def counted(h, phase):
    """A hollow is as deep and long as the phase wants it."""
    return h["length"] >= phase["lake"] and h["depth"] > phase["checks"]["inv"]["limit"]


def designed(h, phase):
    """Too deep for a mistake, or open along the border."""
    return h["open"] > OPEN or h["depth"] > phase["recess"]


def judge(part, phase):
    """The findings of a phase, the worst first, and the number of shared edges looked at."""
    ck, out = phase["checks"], []

    def on(k):
        return ck[k]["mode"] != "OFF"

    def add(k, i, at, value, text, severity=FIRST, limit=None, **kw):
        names = [part.names[j] for j in (i if isinstance(i, (list, tuple)) else (i,))]
        out.append(finding(k, names, at, value, text, limit, severity, mode=ck[k]["mode"], **kw))
    edges = _edges(part, phase, out)
    if on("dup"):
        for a, (what, b, d) in duplicates(part, ck["dup"]["limit"]):
            text = f"inside {part.names[b]}" if what == "INSIDE" else f"copy of {part.names[b]}"
            add("dup", [a, b], part.single[a][2][0], d, text + (" (exact)" if d <= EXACT else f" ({shown('dup', d)})"), limit=ck["dup"]["limit"])
    for h in part.lakes if on("inv") else ():
        deep = designed(h, phase)
        if h["behind"] or not counted(h, phase):
            continue
        r = h["radius"]
        text = f"{shown('inv', h['depth'])} deep, {h['length']:.0f} x {h['width']:.0f} mm, smallest radius " + (f"{r:.3g} mm" if r < 1000.0 else f"{r / 1000.0:.3g} m")
        if h["open"] > 0.02:
            text += f", {100.0 * h['open']:.0f} % of its outline on the border of the skin"
        out.append(finding("recess" if deep else "inv", [part.names[i] for i in h["on"]], h["at"], h["depth"], text, None if deep else ck["inv"]["limit"],
                           h["depth"] / max(ck["inv"]["limit"], 1e-6), h["lines"], size=h["length"], mode="INFO" if deep else ck["inv"]["mode"]))
        out[-1]["fill"] = h["fill"]
    if on("flipped"):
        for a in sorted(part.flipped | part.shown):
            text = "against its neighbours" if a in part.flipped and a in part.shown else \
                "in the geometry (as written to files)" if a in part.flipped else "as shown (Reverse Visual), not in the geometry"
            add("flipped", a, part.single[a][2][0], 1.0, text)
    small = []                                              # mini edges, the same one of two surfaces once
    for a, s in enumerate(part.single):
        lens, (width, _area), (mid, _n), fold, back, wave, cross = s
        thin = on("sliver") and 0.0 < width < ck["sliver"]["limit"]
        if on("edge") and not thin:                         # (a sliver's ends are short, it is listed itself)
            small += [(ln, p, a) for ln, p in lens if 0.0 < ln < ck["edge"]["limit"]]
        if thin:
            add("sliver", a, mid, width, f"{shown('sliver', width)} wide", ck["sliver"]["limit"] / max(width, 1e-6), ck["sliver"]["limit"])
        if on("fold") and fold[0]:
            add("fold", a, fold[1], fold[0], "folds over itself")
        if on("net") and back[0]:
            add("net", a, back[1], back[0], f"{back[0]} place{'s' if back[0] != 1 else ''} of the net")
        if on("wavy") and wave[0] > ck["wavy"]["limit"]:
            add("wavy", a, wave[1], wave[0], f"{wave[0]} inflections on a line", wave[0] / max(ck["wavy"]["limit"], 1.0), ck["wavy"]["limit"])
        if on("trim") and cross[0]:
            add("trim", a, cross[2], cross[0], f"{cross[0]} crossing{'s' if cross[0] != 1 else ''}")
        if on("degen") and part.degen[a]:
            tiny = [p for ln, p in lens if ln == 0.0]
            add("degen", a, tiny[0] if tiny else mid, 1.0, part.degen[a], 1.0)
        d, n, q = max(part.deg[a]), max(part.spans[a]), part.knots[a]
        if on("degree") and d > ck["degree"]["limit"]:
            add("degree", a, mid, d, "{} x {}".format(*part.deg[a]), d / max(ck["degree"]["limit"], 1.0), ck["degree"]["limit"])
        if on("spans") and n > ck["spans"]["limit"]:
            add("spans", a, mid, n, "{} x {}".format(*part.spans[a]), n / max(ck["spans"]["limit"], 1.0), ck["spans"]["limit"])
        if on("knots") and sum(q):
            add("knots", a, mid, sum(q), "u {}, v {}".format(*q), 1.0)
    cells = {}
    for ln, p, a in sorted(small):
        p = np.asarray(p)
        c = np.floor(p / 0.5).astype(int)
        near = [f for d in np.ndindex(3, 3, 3) for f in cells.get(tuple(c + d - 1), ())
                if np.linalg.norm(f["at"] - p) < max(0.02, 0.5 * ln) and part.names[a] not in f["names"]]
        if near:
            near[0]["names"].append(part.names[a])
            continue
        add("edge", a, p, ln, shown("edge", ln), ck["edge"]["limit"] / max(ln, 1e-6), ck["edge"]["limit"], size=ln)
        cells.setdefault(tuple(c), []).append(out[-1])
    for n in part.unread:
        out.append(finding("unread", [n], (0.0, 0.0, 0.0), 1.0, "cannot be read", severity=1e9))
    order = {k: i for i, k in enumerate(TITLE)}
    out.sort(key=lambda f: (0 if f["mode"] == "ON" else 1 if advice(f) else 2, f["check"] in NOTED, -f["severity"], order[f["check"]], f["names"]))
    return out, edges


def _same(f, g):
    """Whether two findings are the same fault, before and after a correction."""
    if f["check"] != g["check"]:
        return False
    d = float(np.linalg.norm(f["anchor"] - g["anchor"]))
    near = max(2.0, 0.25 * max(f["size"], g["size"]))
    if set(f["names"]) == set(g["names"]):
        return d <= near or (not f["size"] and f["check"] not in ("edge", "trim"))     # (one of its kind on the surface: also when that was moved)
    return d <= 0.25 * near and bool(set(f["names"]) & set(g["names"]))


def pairs(old, new):
    """For each finding of `new` the index of the same one in `old`, or None."""
    by, out, used = {}, [], set()
    for i, f in enumerate(old):
        for n in f["names"]:
            by.setdefault((f["check"], n), []).append(i)
    for g in new:
        cand = {i for n in g["names"] for i in by.get((g["check"], n), ()) if i not in used and _same(old[i], g)}
        best = min(cand, key=lambda i: float(np.linalg.norm(old[i]["anchor"] - g["anchor"])), default=None)
        if best is not None:
            used.add(best)
        out.append(best)
    return out


def compare(old, new):
    """Mark what is new since `old`; returns the findings of `old` that are gone (faults and notes, no design edges)."""
    at = pairs(old, new)
    for g, i in zip(new, at):
        g["state"] = "" if i is not None or g["check"] in NOTED else "NEW"
    left = {i for i in at if i is not None}
    return [f for i, f in enumerate(old) if i not in left and f["check"] not in NOTED]


def faults(findings):
    """Those that count against the part."""
    return [f for f in findings if f["mode"] == "ON" and not f["accepted"]]


def counts(findings):
    """{check: (faults, only reported, accepted)}"""
    out = {}
    for f in findings:
        c = out.setdefault(f["check"], [0, 0, 0])
        c[2 if f["accepted"] else 0 if f["mode"] == "ON" else 1] += 1
    return out


# --------------------------------------------------------------------------- reports

def advices(findings):
    """The recommendations as text ("": none)."""
    n = sum(advice(f) and not f["accepted"] for f in findings)
    return f"{n} recommendation{'s' if n != 1 else ''}" if n else ""


def verdict(findings, name, surfaces, short=False):
    if not surfaces:
        return f"Nothing checked for {name}"
    n = len(faults(findings))
    a = "" if short else advices(findings)
    return (f"Not passed for {name}: {n} finding{'s' if n != 1 else ''}" if n else f"Passed for {name}") + (f", {a}" if a else "")


HEAD = ("No.", "Check", "Value", "Limit", "Surfaces", "X mm", "Y mm", "Z mm", "Counts", "Since the last check")


def rows(findings):
    out = []
    for i, f in enumerate(findings, start=1):
        how = TITLE[f["check"]][:-1].lower() if f["check"] in NOTED else "accepted" if f["accepted"] else "recommendation" if advice(f) else "report only" if f["mode"] == "INFO" else "yes"
        out.append((str(i), TITLE[f["check"]], f["text"], shown(f["check"], f["limit"]), " / ".join(f["names"]), *(f"{c:.3f}" for c in f["at"]), how,
                    "new" if f["state"] == "NEW" else ""))
    return out


def rule_lines(phase):
    out = []
    for k in KEYS:
        c = phase["checks"][k]
        lim = shown(k, c["limit"]) if UNIT[k] else ""
        out.append((TITLE[k], "off" if c["mode"] == "OFF" else ("at least " if k in SMALL else "up to ") + lim if lim else "none allowed",
                    "report only" if c["mode"] == "INFO" else ""))
    return out + [("Smallest inversion", f"{phase['lake']:g} mm long", ""),
                  ("Designed hollows", f"deeper than {phase['recess']:g} mm", "no fault"), ("Design edges", f"sharper than {phase['design']:g}\u00b0", "no fault"), ("Gaps looked for", f"up to {phase['search']:g} mm", ""),
                  ("Flat", f"curvatures that differ by less than that of a radius of {phase['flat']:g} m", "")]


def report(kind, info, phase, findings, fixed=None):
    """The report as "TXT", "CSV" or "HTML". info: {"name": phase, "title", "date", "surfaces", "edges"}."""
    say = verdict(findings, info["name"], info["surfaces"])
    if kind == "CSV":
        f = io.StringIO()
        w = csv.writer(f, lineterminator="\n")
        w.writerow(HEAD)
        # (a name that begins like a formula: a spreadsheet would run it)
        w.writerows([["'" + c if c[:1] in "=+@" else c for c in r] for r in rows(findings)])
        return f.getvalue()
    num = counts(findings)
    table = []
    for k in TITLE:
        a, b, c = num.get(k, (0, 0, 0))
        if k in KEYS and phase["checks"][k]["mode"] == "OFF":
            continue
        if a + b + c or k in KEYS:
            table.append((TITLE[k], str(a), str(b), str(c)))
    head = [f"{info['surfaces']} surfaces, {info['edges']} shared edges, {info['date']}"]
    if fixed is not None:
        head.append(f"Since the last check: {len(fixed)} fixed, {sum(f['state'] == 'NEW' for f in findings)} new")
    every = rows(findings)                                  # (numbered through, as in the panel's list)
    parts = [("Findings", [r for r, f in zip(every, findings) if not advice(f)]), ("Recommendations", [r for r, f in zip(every, findings) if advice(f)])]
    if kind == "TXT":
        out = [f"Surface Checker: {info['title']}", say] + head + ["", "Check | Findings | Report only | Accepted"]
        out += [" | ".join(r) for r in table]
        for title, body in parts:
            if body:
                out += ["", title, " | ".join(HEAD)] + [" | ".join(r) for r in body]
        out += ["", f"Limits of {info['name']}"] + [" | ".join(r).rstrip(" |") for r in rule_lines(phase)] + [NOTE]
        return "\n".join(out) + "\n"
    e = html.escape

    def grid(top, body, number=()):
        cells = "".join("<tr>" + "".join(f"<td{' class=n' if i in number else ''}>{e(c)}</td>" for i, c in enumerate(r)) + "</tr>\n" for r in body)
        return "<table><thead><tr>" + "".join(f"<th>{e(h)}</th>" for h in top) + "</tr></thead><tbody>\n" + cells + "</tbody></table>"
    good = not faults(findings) and info["surfaces"]
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{e(info['title'])}: {e(say)}</title><style>
body {{ font: 14px/1.45 "Segoe UI", Arial, sans-serif; color: #1d2126; margin: 32px; max-width: 1200px }}
h1 {{ font-size: 20px }} h2 {{ font-size: 16px; margin-top: 28px }}
.say {{ display: inline-block; padding: 8px 14px; border-radius: 4px; font-weight: 600; color: #fff; background: {'#1f7a3d' if good else '#b3261e'} }}
table {{ border-collapse: collapse; margin-top: 8px }} th, td {{ border-bottom: 1px solid #d5d9de; padding: 4px 12px 4px 0; text-align: left; vertical-align: top }}
.n {{ text-align: right; font-variant-numeric: tabular-nums }} p.s {{ color: #555c64 }}
</style></head><body>
<h1>Surface Checker: {e(info['title'])}</h1>
<p class="say">{e(say)}</p>
{''.join(f'<p>{e(h)}</p>' for h in head)}
<h2>Summary</h2>
{grid(("Check", "Findings", "Report only", "Accepted"), table, (1, 2, 3))}
{"".join(f"<h2>{t}</h2>{chr(10)}{grid(HEAD, b, (0, 5, 6, 7)) if b else '<p>None.</p>'}{chr(10)}" for t, b in parts if b or t == "Findings")}<h2>Limits of {e(info['name'])}</h2>
{grid(("Check", "Limit", ""), rule_lines(phase))}
<p class="s">{e(NOTE)}</p>
</body></html>
"""
