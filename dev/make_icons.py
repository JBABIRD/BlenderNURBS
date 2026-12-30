# SPDX-License-Identifier: GPL-3.0-or-later
"""Draw the palette icons of the Surfcore add-on (simple line icons, one per tool).

    python dev/make_icons.py        -> blender_addon/surfcore_surfacing/icons/<slug>.png (64 x 64)

The icons are drawn here from simple shapes (no Alias artwork). Coordinates are on a 64 x 64 grid,
y down; everything is drawn 4x larger and scaled down for anti-aliasing. Colours: light grey for the
input geometry, orange for curves a tool makes, blue for surfaces, green for edits / movement,
magenta for evaluation, red for removing or cutting.
"""
import math
import os
import re
import sys

from PIL import Image, ImageDraw

S = 4                      # supersampling
N = 64
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "blender_addon", "surfcore_surfacing", "icons")

FG = (225, 225, 225)
DIM = (150, 150, 150)
CRV = (255, 165, 50)
SRF = (90, 165, 255)
EDT = (110, 215, 120)
EVL = (235, 100, 215)
RED = (245, 85, 85)
YEL = (245, 215, 70)
W = 4.5                    # stroke width (grid units)


def slug(label):
    return re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")


# ---------------------------------------------------------------------------- geometry helpers

def bez(p0, p1, p2, p3, n=40):
    out = []
    for i in range(n + 1):
        t = i / n
        a, b, c, d = (1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3
        out.append((a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0], a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]))
    return out


def spline(pts, n=16):
    """Catmull-Rom through the points."""
    p = [pts[0]] + list(pts) + [pts[-1]]
    out = []
    for i in range(1, len(p) - 2):
        p0, p1, p2, p3 = p[i - 1], p[i], p[i + 1], p[i + 2]
        for k in range(n):
            t = k / n
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * (2 * p1[j] + (-p0[j] + p2[j]) * t + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t2
                                    + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t3) for j in (0, 1)))
    out.append(pts[-1])
    return out


def arcpts(c, r, a0, a1, n=40, ry=None):
    ry = r if ry is None else ry
    return [(c[0] + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             c[1] - ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def lerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def bilin(q, u, v):
    a, b, c, d = q
    return lerp(lerp(a, b, u), lerp(d, c, u), v)


def offset(pts, d):
    out = []
    for i, p in enumerate(pts):
        a = pts[max(i - 1, 0)]
        b = pts[min(i + 1, len(pts) - 1)]
        tx, ty = b[0] - a[0], b[1] - a[1]
        L = math.hypot(tx, ty) or 1
        out.append((p[0] - ty / L * d, p[1] + tx / L * d))
    return out


def shift(pts, dx, dy):
    return [(x + dx, y + dy) for x, y in pts]


# ---------------------------------------------------------------------------- the canvas

class Icon:
    def __init__(self):
        self.im = Image.new("RGBA", (N * S, N * S), (0, 0, 0, 0))

    def _layer(self):
        lay = Image.new("RGBA", self.im.size, (0, 0, 0, 0))
        return lay, ImageDraw.Draw(lay)

    def _put(self, lay):
        self.im = Image.alpha_composite(self.im, lay)

    def line(self, pts, col=FG, w=W, dash=None):
        pts = [(x * S, y * S) for x, y in pts]
        lay, d = self._layer()
        if dash:
            on, off = dash[0] * S, dash[1] * S
            segs, cur, run, drawing = [], [pts[0]], 0.0, True
            for a, b in zip(pts, pts[1:]):
                L = math.hypot(b[0] - a[0], b[1] - a[1])
                pos = 0.0
                while pos < L:
                    lim = on if drawing else off
                    step = min(lim - run, L - pos)
                    pos += step
                    run += step
                    p = (a[0] + (b[0] - a[0]) * pos / L, a[1] + (b[1] - a[1]) * pos / L)
                    if drawing:
                        cur.append(p)
                    if run >= lim - 1e-9:
                        if drawing and len(cur) > 1:
                            segs.append(cur)
                        drawing, run, cur = not drawing, 0.0, [p]
            if drawing and len(cur) > 1:
                segs.append(cur)
        else:
            segs = [pts]
        r = w * S / 2
        for sg in segs:
            d.line(sg, fill=col + (255,), width=int(round(w * S)), joint="curve")
            for x, y in (sg[0], sg[-1]):
                d.ellipse((x - r, y - r, x + r, y + r), fill=col + (255,))
        self._put(lay)

    def fill(self, pts, col=SRF, alpha=80):
        lay, d = self._layer()
        d.polygon([(x * S, y * S) for x, y in pts], fill=col + (alpha,))
        self._put(lay)

    def poly(self, pts, col=FG, w=W, fill=None, alpha=80, dash=None):
        if fill is not None:
            self.fill(pts, fill, alpha)
        self.line(list(pts) + [pts[0]], col, w, dash)

    def dot(self, p, r=3.6, col=FG):
        lay, d = self._layer()
        x, y = p[0] * S, p[1] * S
        d.ellipse((x - r * S, y - r * S, x + r * S, y + r * S), fill=col + (255,))
        self._put(lay)

    def ring(self, p, r=4, col=FG, w=3):
        self.line(arcpts(p, r, 0, 360, 24), col, w)

    def sq(self, p, s=3.4, col=FG, hollow=False):
        q = [(p[0] - s, p[1] - s), (p[0] + s, p[1] - s), (p[0] + s, p[1] + s), (p[0] - s, p[1] + s)]
        if hollow:
            self.poly(q, col, 2.6)
        else:
            lay, d = self._layer()
            d.polygon([(x * S, y * S) for x, y in q], fill=col + (255,))
            self._put(lay)

    def diamond(self, p, s=4.5, col=FG):
        q = [(p[0], p[1] - s), (p[0] + s, p[1]), (p[0], p[1] + s), (p[0] - s, p[1])]
        lay, d = self._layer()
        d.polygon([(x * S, y * S) for x, y in q], fill=col + (255,))
        self._put(lay)

    def head(self, tip, frm, col=FG, size=9):
        ang = math.atan2(tip[1] - frm[1], tip[0] - frm[0])
        a = (tip[0] - size * math.cos(ang - 0.45), tip[1] - size * math.sin(ang - 0.45))
        b = (tip[0] - size * math.cos(ang + 0.45), tip[1] - size * math.sin(ang + 0.45))
        lay, d = self._layer()
        d.polygon([(tip[0] * S, tip[1] * S), (a[0] * S, a[1] * S), (b[0] * S, b[1] * S)], fill=col + (255,))
        self._put(lay)

    def arrow(self, a, b, col=EDT, w=W, size=10, both=False):
        ang = math.atan2(b[1] - a[1], b[0] - a[0])
        back = size * 0.7
        self.line([a if not both else (a[0] + back * math.cos(ang), a[1] + back * math.sin(ang)),
                   (b[0] - back * math.cos(ang), b[1] - back * math.sin(ang))], col, w)
        self.head(b, a, col, size)
        if both:
            self.head(a, b, col, size)

    def curve_arrow(self, pts, col=EDT, w=W, size=10):
        self.line(pts[:-3], col, w)
        self.head(pts[-1], pts[-4], col, size)

    def patch(self, q, col=SRF, iso=1, alpha=70, w=3.6, edge=None):
        self.fill(q, col, alpha)
        for i in range(1, iso + 1):
            t = i / (iso + 1)
            self.line([bilin(q, t, 0), bilin(q, t, 1)], col, 2.2)
            self.line([bilin(q, 0, t), bilin(q, 1, t)], col, 2.2)
        self.line(list(q) + [q[0]], col, w)
        if edge is not None:
            a, b = q[edge], q[(edge + 1) % 4]
            self.line([a, b], CRV, W + 0.6)

    def cpatch(self, front, back, col=SRF, iso=2, alpha=70, w=3.6):
        """A surface between two curves (same point count)."""
        self.fill(front + back[::-1], col, alpha)
        n = len(front) - 1
        for i in range(1, iso + 1):
            k = round(n * i / (iso + 1))
            self.line([front[k], back[k]], col, 2.2)
        mid = [lerp(a, b, 0.5) for a, b in zip(front, back)]
        self.line(mid, col, 2.2)
        self.line(front, col, w)
        self.line(back, col, w)
        self.line([front[0], back[0]], col, w)
        self.line([front[-1], back[-1]], col, w)

    def mesh(self, q, col=FG, n=3, alpha=40, w=2.4):
        self.fill(q, col, alpha)
        for i in range(n + 1):
            t = i / n
            self.line([bilin(q, t, 0), bilin(q, t, 1)], col, w)
            self.line([bilin(q, 0, t), bilin(q, 1, t)], col, w)
        for i in range(n):
            for j in range(n):
                self.line([bilin(q, i / n, j / n), bilin(q, (i + 1) / n, (j + 1) / n)], col, w * 0.8)

    def cursor(self, p=(44, 40), s=1.0, col=FG):
        x, y = p
        pts = [(0, 0), (0, 18), (4.5, 14), (8, 21), (11, 19.5), (7.5, 12.5), (13, 12.5)]
        pts = [(x + a * s, y + b * s) for a, b in pts]
        self.fill(pts, col, 255)
        self.line(pts + [pts[0]], (40, 40, 40), 1.4)

    def plus(self, c=(52, 12), r=7, col=EDT, w=W):
        self.line([(c[0] - r, c[1]), (c[0] + r, c[1])], col, w)
        self.line([(c[0], c[1] - r), (c[0], c[1] + r)], col, w)

    def minus(self, c=(52, 12), r=7, col=RED, w=W):
        self.line([(c[0] - r, c[1]), (c[0] + r, c[1])], col, w)

    def cross(self, c=(52, 12), r=6, col=RED, w=W):
        self.line([(c[0] - r, c[1] - r), (c[0] + r, c[1] + r)], col, w)
        self.line([(c[0] - r, c[1] + r), (c[0] + r, c[1] - r)], col, w)

    def check(self, c=(50, 14), r=8, col=EDT, w=W + 0.5):
        self.line([(c[0] - r, c[1]), (c[0] - r * 0.3, c[1] + r * 0.7), (c[0] + r, c[1] - r * 0.8)], col, w)

    def save(self, name):
        im = self.im.resize((N, N), Image.LANCZOS)
        im.save(os.path.join(OUT, slug(name) + ".png"))


# ---------------------------------------------------------------------------- shared shapes

PATCH = [(6, 38), (32, 56), (58, 34), (32, 14)]
SCURVE = bez((6, 50), (20, 6), (42, 60), (58, 14))
FLAT = bez((6, 44), (22, 30), (42, 30), (58, 44))
HULL = [(6, 50), (16, 16), (34, 44), (48, 12), (58, 30)]


def hull_curve():
    """A degree-3 curve with its hull (points HULL)."""
    p = HULL
    # sample a uniform cubic B-spline with clamped ends
    knots = [0, 0, 0, 0, 1, 2, 2, 2, 2]
    def basis(i, k, t):
        if k == 0:
            return 1.0 if knots[i] <= t < knots[i + 1] or (t == knots[-1] and knots[i] < t <= knots[i + 1]) else 0.0
        a = 0 if knots[i + k] == knots[i] else (t - knots[i]) / (knots[i + k] - knots[i]) * basis(i, k - 1, t)
        b = 0 if knots[i + k + 1] == knots[i + 1] else (knots[i + k + 1] - t) / (knots[i + k + 1] - knots[i + 1]) * basis(i + 1, k - 1, t)
        return a + b
    out = []
    for s in range(41):
        t = 2 * s / 40
        x = sum(basis(i, 3, t) * p[i][0] for i in range(5))
        y = sum(basis(i, 3, t) * p[i][1] for i in range(5))
        out.append((x, y))
    return out


HC = hull_curve()


def cv_curve(ic, col=CRV, hull=True, cvcol=FG, hi=None):
    if hull:
        ic.line(HULL, DIM, 2.2, dash=(3, 2.5))
    ic.line(HC, col)
    for i, p in enumerate(HULL):
        ic.sq(p, 3.4, YEL if i == hi else cvcol)


def surf_pick(ic):
    ic.patch(PATCH)


# ---------------------------------------------------------------------------- the icons

ICONS = {}


def icon(*names):
    def deco(fn):
        for n in names:
            ICONS[n] = fn
        return fn
    return deco


# --- Pick
@icon("Nothing")
def _(ic):
    ic.ring((26, 28), 16, DIM, W)
    ic.line([(14, 40), (38, 16)], DIM, W)
    ic.cursor()


@icon("Object")
def _(ic):
    ic.poly([(8, 20), (26, 10), (42, 18), (24, 28)], FG, 3.6, fill=FG, alpha=40)
    ic.line([(8, 20), (8, 40), (24, 50), (24, 28)], FG, 3.6)
    ic.line([(24, 50), (40, 40), (42, 18)], FG, 3.6)
    ic.cursor()


@icon("Component")
def _(ic):
    ic.line([(8, 44), (18, 14), (34, 34)], DIM, 2.2, dash=(3, 2.5))
    for p in [(8, 44), (18, 14), (34, 34)]:
        ic.sq(p, 4, YEL)
    ic.cursor()


@icon("Template")
def _(ic):
    ic.line(bez((6, 46), (14, 6), (30, 50), (40, 12)), DIM, W, dash=(5, 4))
    ic.cursor()


@icon("Selection Set")
def _(ic):
    for i, y in enumerate((12, 30, 48)):
        ic.sq((12, y), 4.5, CRV if i == 0 else FG)
        ic.line([(22, y), (56, y)], FG if i else CRV, W)


@icon("Pick Reference")
def _(ic):
    ic.poly([(8, 8), (32, 8), (40, 16), (40, 46), (8, 46)], FG, 3.2, fill=FG, alpha=30)
    ic.line([(14, 20), (32, 20)], DIM, 2.6)
    ic.line([(14, 28), (32, 28)], DIM, 2.6)
    ic.cursor()


@icon("Edit Point")
def _(ic):
    ic.line(SCURVE, CRV)
    for k in (0, 13, 27, 40):
        ic.sq(SCURVE[k], 3.6, FG, hollow=True)
    ic.sq(SCURVE[27], 4.4, YEL)


@icon("CV")
def _(ic):
    cv_curve(ic, hi=2)


@icon("Hull")
def _(ic):
    ic.line(HC, DIM, 2.6)
    ic.line(HULL, YEL, W)
    for p in HULL:
        ic.sq(p, 3, FG)


@icon("Edge")
def _(ic):
    ic.patch(PATCH, edge=2)
    ic.cursor((44, 40), 0.9)


@icon("Blend Point", "Blend Curve Edit")
def _(ic):
    pts = bez((6, 50), (30, 50), (34, 14), (58, 14))
    ic.line(pts, CRV)
    ic.diamond(pts[0], 5, FG)
    ic.diamond(pts[-1], 5, FG)
    ic.diamond(pts[20], 5.5, YEL)


# simple stroke glyphs (cell 0..1 x 0..1, y down) for the Blend Curve Toolbox settings buttons
GLYPHS = {
    "0": [[(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)]],
    "L": [[(0, 0), (0, 1), (1, 1)]],
    "D": [[(0, 0), (0, 1), (0.6, 1), (1, 0.7), (1, 0.3), (0.6, 0), (0, 0)]],
    "P": [[(0, 1), (0, 0), (1, 0), (1, 0.5), (0, 0.5)]],
    "+": [[(0.5, 0.1), (0.5, 0.9)], [(0.1, 0.5), (0.9, 0.5)]],
    "1": [[(0.25, 0.2), (0.6, 0), (0.6, 1)]],
    "2": [[(0, 0), (1, 0), (1, 0.5), (0, 0.5), (0, 1), (1, 1)]],
    "3": [[(0, 0), (1, 0), (1, 1), (0, 1)], [(0.2, 0.5), (1, 0.5)]],
    "4": [[(0.2, 0), (0, 0.6), (1, 0.6)], [(0.75, 0.25), (0.75, 1)]],
    "5": [[(1, 0), (0, 0), (0, 0.5), (1, 0.5), (1, 1), (0, 1)]],
    "7": [[(0, 0), (1, 0), (0.35, 1)]],
    "G": [[(1, 0), (0, 0), (0, 1), (1, 1), (1, 0.5), (0.5, 0.5)]],
    "R": [[(0, 1), (0, 0), (1, 0), (1, 0.5), (0, 0.5), (1, 1)]],
    "T": [[(0, 0), (1, 0)], [(0.5, 0), (0.5, 1)]],
    "C": [[(1, 0), (0, 0), (0, 1), (1, 1)]],
    "U": [[(0, 0), (0, 1), (1, 1), (1, 0)]],
}


def glyphs(ic, text, x, y, h=18, col=YEL, w=3.6):
    """Draw text (GLYPHS) from the top-left (x, y), each glyph h high and 0.6 h wide."""
    gw = 0.6 * h
    for ch in text:
        for stroke in GLYPHS[ch]:
            ic.line([(x + px * gw, y + py * h) for px, py in stroke], col, w)
        x += gw + 0.35 * h


def _blend_setting(ic, text):
    pts = bez((6, 56), (26, 56), (30, 30), (50, 30))
    ic.line(pts, CRV, 3.6)
    ic.diamond(pts[0], 4, FG)
    ic.diamond(pts[-1], 4, FG)
    glyphs(ic, text, 8, 6)


for _g in ("G0", "G1", "G2", "G3", "G4"):
    icon("Blend Constraint " + _g)(lambda ic, _t=_g: _blend_setting(ic, _t))
for _d in ("1", "2", "3", "5", "7"):
    icon("Blend Curve Degree " + _d)(lambda ic, _t=_d: _blend_setting(ic, _t))
icon("Blend Curve Shape Type Relaxed")(lambda ic: _blend_setting(ic, "R"))
icon("Blend Curve Shape Type Tight")(lambda ic: _blend_setting(ic, "T"))


icon("Blend Curve Chord")(lambda ic: _blend_setting(ic, "C"))
icon("Blend Constraint Interp Location")(lambda ic: _blend_setting(ic, "L"))
icon("Blend Constraint Interp Direction")(lambda ic: (_blend_setting(ic, "L"), ic.line([(34, 20), (56, 10)], YEL, 3.6)))
icon("Blend Constraint Directed")(lambda ic: _blend_setting(ic, "D"))
icon("Blend Constraint Parallel")(lambda ic: _blend_setting(ic, "P"))


@icon("Blend Pt Make Master")
def _blend_make_master(ic):
    ic.line([(4, 50), (40, 50)], DIM, 3.6)                                     # the curve it is attached to
    pts = bez((22, 50), (36, 50), (44, 28), (58, 14))
    ic.line(pts, CRV, 3.6)
    ic.diamond(pts[0], 5, YEL)                                                 # the attached blend point


@icon("Blend Curve Add Points")
def _blend_add_points(ic):
    pts = bez((6, 56), (26, 56), (30, 30), (50, 30))
    ic.line(pts, CRV, 3.6)
    ic.diamond(pts[0], 4, FG)
    ic.diamond(pts[-1], 4, FG)
    ic.diamond(pts[len(pts) // 2], 4.5, YEL)                                  # the added blend point
    glyphs(ic, "+", 8, 6)
icon("Blend Curve Uniform")(lambda ic: _blend_setting(ic, "U"))


@icon("Blend Constraint Dissociate")
def _blend_dissociate(ic):
    ic.line([(4, 50), (22, 50)], DIM, 3.6)                                     # the curve it was attached to
    pts = bez((30, 50), (44, 50), (46, 28), (58, 14))
    ic.line(pts, CRV, 3.6)
    ic.diamond(pts[0], 4.5, FG)
    ic.line([(24, 40), (28, 46)], FG, 2.4)                                     # the break
    ic.line([(24, 56), (28, 60)], FG, 2.4)


@icon("Accelerated Surface")
def _accel(ic):
    ic.poly([(4, 52), (34, 52), (34, 40), (4, 40)], DIM, 2.0, fill=SRF)            # the base surface
    pts = bez((34, 46), (46, 46), (54, 34), (58, 10))
    ic.line(pts, CRV, 3.6)                                                         # the section leaving it
    ic.line([(34, 40), (34, 52)], FG, 3.0)                                        # the curve on surface


@icon("Blend Curve Planarize")
def _blend_planarize(ic):
    ic.line([(4, 44), (20, 30), (60, 30), (44, 44), (4, 44)], DIM, 2.4)       # the reference plane, in perspective
    pts = bez((10, 40), (24, 40), (34, 22), (52, 34))
    ic.line(pts, CRV, 3.6)
    ic.diamond(pts[0], 4, FG)
    ic.diamond(pts[-1], 4, FG)


@icon("Curve on Surface")
def _(ic):
    ic.patch(PATCH, iso=0)
    ic.line(spline([(16, 40), (30, 34), (36, 40), (48, 32)]), CRV, W + 0.5)


@icon("Curves")
def _(ic):
    ic.line(bez((6, 44), (12, 6), (30, 48), (40, 10)), CRV, W + 0.5)
    ic.cursor()


@icon("Surfaces")
def _(ic):
    ic.patch([(4, 30), (22, 44), (42, 28), (22, 12)])
    ic.cursor()


@icon("Locator")
def _(ic):
    ic.line([(8, 40), (8, 14)], FG, 3)
    ic.fill([(8, 14), (30, 20), (8, 26)], EVL, 255)
    ic.dot((8, 42), 3.4, EVL)
    ic.cursor()


@icon("Pick Visible")
def _(ic):
    eye_t = arcpts((26, 34), 20, 20, 160, 30, ry=12)
    eye_b = arcpts((26, 18), 20, 200, 340, 30, ry=12)
    ic.line(eye_t, FG, 3.6)
    ic.line(eye_b, FG, 3.6)
    ic.dot((26, 26), 6, SRF)
    ic.cursor()


@icon("Face")
def _(ic):
    g = [[(6 + 16 * i + 2 * j, 46 - 15 * j) for j in range(3)] for i in range(3)]
    for i in range(3):
        ic.line([g[i][j] for j in range(3)], DIM, 2.4)
    for j in range(3):
        ic.line([g[i][j] for i in range(3)], DIM, 2.4)
    q = [g[1][0], g[2][0], g[2][1], g[1][1]]
    ic.fill(q, YEL, 90)
    for p in q:
        ic.sq(p, 3.6, YEL)
    ic.cursor((46, 40), 0.9)


@icon("Face Loop")
def _(ic):
    g = [[(6 + 16 * i + 2 * j, 46 - 15 * j) for j in range(3)] for i in range(3)]
    for i in range(3):
        ic.line([g[i][j] for j in range(3)], DIM, 2.4)
    for j in range(3):
        ic.line([g[i][j] for i in range(3)], DIM, 2.4)
    strip = [g[1][0], g[2][0], g[2][2], g[1][2]]
    ic.fill(strip, YEL, 90)
    for i in (1, 2):
        for j in range(3):
            ic.sq(g[i][j], 3.6, YEL)
    ic.cursor((46, 40), 0.9)


@icon("Cloud")
def _(ic):
    import random
    rnd = random.Random(7)
    for _k in range(34):
        a, r = rnd.uniform(0, 2 * math.pi), 18 * math.sqrt(rnd.random())
        ic.dot((26 + r * math.cos(a) * 1.15, 26 + r * math.sin(a) * 0.8), 1.9, FG)
    ic.cursor()


@icon("All Objects/Lights")
def _(ic):
    ic.poly([(4, 18), (16, 12), (26, 17), (14, 23)], FG, 3, fill=FG, alpha=40)
    ic.line([(4, 18), (4, 32), (14, 37), (14, 23)], FG, 3)
    ic.line([(14, 37), (26, 31), (26, 17)], FG, 3)
    ic.ring((44, 18), 8, YEL, 3.4)
    for k in range(8):
        a = math.radians(k * 45)
        ic.line([(44 + 11 * math.cos(a), 18 + 11 * math.sin(a)), (44 + 15 * math.cos(a), 18 + 15 * math.sin(a))], YEL, 2.6)
    ic.line(bez((6, 54), (20, 40), (30, 60), (42, 46)), CRV, W)
    ic.check((52, 50), 7)


@icon("Pick by Shader")
def _(ic):
    ic.ring((24, 24), 17, FG, 3.4)
    ic.fill(arcpts((24, 24), 17, 0, 360, 40), SRF, 120)
    ic.dot((18, 18), 4.5, (235, 245, 255))
    ic.cursor()


@icon("Pick by Layer")
def _(ic):
    for k, col in enumerate((DIM, FG, SRF)):
        y = 38 - 11 * k
        ic.poly([(4, y), (26, y - 9), (48, y), (26, y + 9)], col, 3, fill=col, alpha=70 if k == 2 else 30)
    ic.cursor((44, 40), 0.9)


@icon("Pick Chain")
def _(ic):
    for i, x in enumerate((4, 22, 40)):
        q = [(x, 44), (x + 18, 44), (x + 18, 22), (x, 22)]
        ic.patch(q, iso=0, w=3)
    ic.line([(4, 44), (58, 44)], CRV, W + 0.5)
    ic.line([(4, 22), (58, 22)], CRV, W + 0.5)


@icon("Pick B-Side")
def _(ic):
    out, back = [(5, 14), (32, 6), (59, 14), (59, 44)], [(12, 22), (32, 16), (50, 21), (50, 44)]
    ic.line(out, DIM, W + 0.5)
    ic.line(back, SRF, W + 1.5)
    ic.line([(5, 14), (12, 22)], SRF, W)
    ic.line([(59, 44), (50, 44)], SRF, W)
    ic.line([(26, 18), (26, 34), (32, 34), (32, 16)], SRF, W)
    ic.cursor((36, 38), 0.9)


@icon("Grow Current Selection", "Shrink Current Selection")
def _(ic, grow=True):
    pass


def _grow(ic, grow):
    for i in range(3):
        for j in range(3):
            x, y = 12 + i * 14, 12 + j * 14
            hit = (i, j) == (1, 1)
            ic.sq((x + 6, y + 6), 5.5, SRF if hit else DIM, hollow=not hit)
    c = (32, 32)
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        a = (c[0] + dx * 10, c[1] + dy * 10)
        b = (c[0] + dx * 28, c[1] + dy * 28)
        if grow:
            ic.arrow(a, b, EDT, 3.4, 8)
        else:
            ic.arrow(b, (c[0] + dx * 14, c[1] + dy * 14), RED, 3.4, 8)


ICONS["Grow Current Selection"] = lambda ic: _grow(ic, True)
ICONS["Shrink Current Selection"] = lambda ic: _grow(ic, False)


# --- Transform
@icon("Move")
def _(ic):
    c = (32, 32)
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        ic.arrow(c, (c[0] + dx * 27, c[1] + dy * 27), EDT, W, 11)
    ic.dot(c, 4, FG)


@icon("Rotate")
def _(ic):
    pts = arcpts((32, 32), 22, 120, 420, 50)
    ic.curve_arrow(pts, EDT, W, 12)
    ic.dot((32, 32), 4, FG)


@icon("Scale")
def _(ic):
    ic.poly([(8, 24), (40, 24), (40, 56), (8, 56)], DIM, 3)
    ic.poly([(8, 40), (24, 40), (24, 56), (8, 56)], FG, 3.6, fill=FG, alpha=60)
    ic.arrow((24, 40), (56, 8), EDT, W, 11)


@icon("Non-p Scale")
def _(ic):
    ic.poly([(14, 22), (50, 22), (50, 42), (14, 42)], FG, 3.6, fill=FG, alpha=40)
    ic.arrow((32, 32), (62, 32), EDT, W, 10)
    ic.arrow((32, 32), (2, 32), EDT, W, 10)
    ic.arrow((32, 32), (32, 8), DIM, 3, 8)


@icon("Transform")
def _(ic):
    c = (32, 32)
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        ic.arrow(c, (c[0] + dx * 27, c[1] + dy * 27), EDT, 3.6, 10)
    ic.line(arcpts(c, 15, 0, 360, 40), FG, 3)


@icon("Transform CV")
def _(ic):
    ic.line([(6, 50), (20, 20), (40, 46), (56, 30)], DIM, 2.2, dash=(3, 2.5))
    for p in [(6, 50), (40, 46), (56, 30)]:
        ic.sq(p, 3.4, FG)
    ic.sq((20, 20), 4.4, YEL)
    ic.arrow((22, 18), (44, 6), EDT, 3.6, 9)


@icon("Soft Proportional Modification")
def _(ic):
    pts = spline([(4, 50), (18, 48), (32, 16), (46, 48), (60, 50)])
    ic.line([(4, 50), (60, 50)], DIM, 2.4, dash=(3, 3))
    ic.line(pts, CRV)
    ic.arrow((32, 46), (32, 12), EDT, 3.6, 9)
    ic.line(arcpts((32, 50), 22, 0, 180, 30, ry=6), EVL, 2.2, dash=(2, 2))


@icon("Proportional Mod")
def _(ic):
    xs = [8, 20, 32, 44, 56]
    hs = [0, 10, 22, 10, 0]
    ic.line([(x, 48 - h) for x, h in zip(xs, hs)], DIM, 2.2, dash=(3, 2.5))
    for x, h in zip(xs, hs):
        ic.sq((x, 48 - h), 3.4, YEL if h == 22 else FG)
        if h:
            ic.arrow((x, 56), (x, 52 - h), EDT, 2.6 + h / 10, 6 + h / 4)


@icon("Move CV Normal")
def _(ic):
    ic.patch(PATCH, iso=1)
    c = bilin(PATCH, 0.5, 0.5)
    ic.sq(c, 4, YEL)
    ic.arrow(c, (c[0], 4), EDT, W, 10)


@icon("Rotational Scale")
def _(ic):
    ic.line(arcpts((32, 32), 22, 0, 360, 48), DIM, 3)
    ic.curve_arrow(arcpts((32, 32), 22, 40, 140, 20), EDT, W, 10)
    ic.arrow((32, 32), (52, 46), EDT, 3.6, 9)
    ic.dot((32, 32), 3.4, FG)


@icon("Set Pivot")
def _(ic):
    ic.ring((26, 38), 10, FG, 3.6)
    ic.line([(26, 22), (26, 54)], FG, 2.6)
    ic.line([(10, 38), (42, 38)], FG, 2.6)
    ic.arrow((34, 30), (56, 8), EDT, W, 10)


@icon("Center Pivot")
def _(ic):
    ic.poly([(8, 8), (56, 8), (56, 56), (8, 56)], DIM, 3, dash=(4, 3))
    ic.ring((32, 32), 9, EDT, 3.6)
    ic.line([(32, 18), (32, 46)], EDT, 2.6)
    ic.line([(18, 32), (46, 32)], EDT, 2.6)


@icon("Set Local Axes")
def _(ic):
    o = (20, 44)
    ic.arrow(o, (58, 44), RED, W, 10)
    ic.arrow(o, (20, 6), (120, 220, 90), W, 10)
    ic.arrow(o, (4, 60), SRF, W, 10)


@icon("Zero Transforms")
def _(ic):
    o = (18, 46)
    ic.line([o, (54, 46)], DIM, 3)
    ic.line([o, (18, 10)], DIM, 3)
    ic.sq((44, 18), 5, FG)
    ic.curve_arrow(bez((40, 26), (40, 42), (30, 46), (22, 46), 20), EDT, W, 10)


@icon("Place")
def _(ic):
    ic.poly([(6, 34), (24, 34), (24, 54), (6, 54)], DIM, 3)
    ic.poly([(36, 8), (56, 8), (56, 26), (36, 26)], FG, 3.6, fill=FG, alpha=50)
    ic.dot((24, 34), 4, YEL)
    ic.dot((36, 26), 4, YEL)
    ic.arrow((34, 28), (26, 33), EDT, 3, 7)


@icon("2 Planes")
def _(ic):
    ic.poly([(6, 44), (30, 36), (30, 54), (6, 60)], DIM, 3)
    ic.poly([(32, 14), (54, 4), (60, 26), (38, 36)], FG, 3.6, fill=FG, alpha=50)
    ic.dot((18, 48), 4, YEL)
    ic.dot((46, 20), 4, YEL)
    ic.arrow((22, 40), (38, 25), EDT, 3, 7)


@icon("Adjust")
def _(ic):
    ic.poly([(6, 36), (26, 30), (30, 52), (10, 58)], DIM, 3)
    for a, b in (((6, 36), (30, 8)), ((26, 30), (56, 8)), ((30, 52), (56, 34))):
        ic.arrow(a, b, EDT, 2.4, 6)
        ic.dot(a, 3.6, YEL)
        ic.dot(b, 3.6, FG)


def _box(ic, c, s, col, alpha):
    ic.poly([(c[0] - s, c[1] - s), (c[0] + s, c[1] - s), (c[0] + s, c[1] + s), (c[0] - s, c[1] + s)], col, 2.6,
            fill=col, alpha=alpha)


@icon("Array")
def _(ic):
    for i in range(3):
        for j in range(3):
            first = i == 0 and j == 2
            _box(ic, (12 + 20 * i, 12 + 20 * j), 6, FG if first else EDT, 90 if first else 50)


@icon("Path Array")
def _(ic):
    pts = spline([(4, 50), (20, 30), (40, 40), (60, 14)])
    ic.line(pts, DIM, 3)
    for t in (0.1, 0.37, 0.63, 0.9):
        p = pts[int(t * (len(pts) - 1))]
        ic.line([(p[0] - 5, p[1] + 5), (p[0] + 5, p[1] - 5)], EDT if t > 0.2 else FG, 4)


@icon("Surface Array")
def _(ic):
    ic.patch(PATCH, iso=0)
    for u in (0.25, 0.5, 0.75):
        for v in (0.25, 0.5, 0.75):
            c = bilin(PATCH, u, v)
            ic.line([c, (c[0], c[1] - 8)], EDT, 3)
            ic.dot(c, 2.4, FG)


# --- Curves
@icon("New CV Curve")
def _(ic):
    cv_curve(ic)


@icon("New Edit Point Curve")
def _(ic):
    pts = spline([(6, 48), (22, 18), (40, 44), (58, 14)])
    ic.line(pts, CRV)
    for p in [(6, 48), (22, 18), (40, 44), (58, 14)]:
        ic.sq(p, 4, FG, hollow=True)


@icon("New Sketch Curve")
def _(ic):
    ic.line(spline([(4, 54), (14, 40), (22, 48), (34, 34), (40, 40)]), CRV)
    pen = [(40, 34), (54, 6), (62, 10), (48, 38)]
    ic.poly(pen, FG, 3, fill=FG, alpha=90)
    ic.fill([(40, 34), (48, 38), (40, 44)], FG, 255)


@icon("Curve Fillet")
def _(ic):
    ic.line([(8, 56), (8, 8 + 20)], DIM, W)
    ic.line([(8 + 20, 8), (58, 8)], DIM, W)
    ic.line([(8, 28), (8, 8), (28, 8)], DIM, 2, dash=(3, 3))
    ic.line(arcpts((28, 28), 20, 90, 180, 24), CRV, W + 0.5)


@icon("Freeform Curve Blend", "Blend Curve Create")
def _(ic):
    ic.line([(4, 50), (22, 50)], FG, W)
    ic.line([(42, 14), (60, 14)], FG, W)
    ic.line(bez((22, 50), (36, 50), (28, 14), (42, 14)), CRV, W)
    ic.diamond((22, 50), 4.5, YEL)
    ic.diamond((42, 14), 4.5, YEL)


@icon("Circle")
def _(ic):
    ic.line(arcpts((32, 32), 24, 0, 360, 60), CRV, W + 0.5)
    ic.dot((32, 32), 3.4, FG)


@icon("New Curve on Surface")
def _(ic):
    ic.patch(PATCH, iso=0)
    ic.line(spline([(16, 40), (30, 34), (36, 40), (48, 32)]), CRV, W + 0.5)
    ic.plus((54, 10))


@icon("Text...")
def _(ic):
    ic.line([(10, 10), (54, 10)], CRV, W + 1.5)
    ic.line([(32, 10), (32, 56)], CRV, W + 1.5)
    ic.line([(22, 56), (42, 56)], CRV, W)


@icon("Curve & COS Offset")
def _(ic):
    ic.line(FLAT, FG)
    ic.line(shift(FLAT, 0, -18), CRV)
    ic.arrow((32, 32), (32, 18), EDT, 3.2, 8)


# --- Keypoint curves
@icon("Circular Arc")
def _(ic):
    ic.line(arcpts((32, 42), 24, 0, 180, 40), CRV, W + 0.5)
    ic.line([(32, 42), (32 + 17, 42 - 17)], DIM, 2.6)
    ic.dot((32, 42), 3.4, FG)


@icon("Ellipse")
def _(ic):
    ic.line(arcpts((32, 32), 27, 0, 360, 60, ry=15), CRV, W + 0.5)
    ic.dot((32, 32), 3, FG)


@icon("Rectangle")
def _(ic):
    ic.poly([(8, 16), (56, 16), (56, 48), (8, 48)], CRV, W + 0.5)
    ic.dot((8, 16), 4, FG)
    ic.dot((56, 48), 4, FG)


@icon("Arc (three Point)")
def _(ic):
    pts = arcpts((32, 46), 26, 10, 170, 40)
    ic.line(pts, CRV, W + 0.5)
    for k in (0, 20, 40):
        ic.dot(pts[k], 4, FG)


@icon("Arc (two Point)")
def _(ic):
    pts = arcpts((32, 46), 26, 10, 170, 40)
    ic.line(pts, CRV, W + 0.5)
    ic.dot(pts[0], 4, FG)
    ic.dot(pts[-1], 4, FG)
    ic.line([(32, 46), pts[0]], DIM, 2, dash=(3, 2))
    ic.dot((32, 46), 3, DIM)


@icon("Arc Tangent to Curve")
def _(ic):
    ic.line([(4, 50), (32, 50)], FG, W)
    ic.line(arcpts((32, 30), 20, 270, 400, 30), CRV, W + 0.5)
    ic.dot((32, 50), 3.6, YEL)


@icon("Concentric Arc")
def _(ic):
    ic.line(arcpts((32, 50), 16, 0, 180, 30), FG, W)
    ic.line(arcpts((32, 50), 28, 0, 180, 40), CRV, W + 0.5)
    ic.dot((32, 50), 3, DIM)


@icon("Line")
def _(ic):
    ic.line([(8, 52), (56, 12)], CRV, W + 0.5)
    ic.dot((8, 52), 4, FG)
    ic.dot((56, 12), 4, FG)


@icon("Polyline")
def _(ic):
    pts = [(6, 52), (20, 16), (36, 44), (56, 12)]
    ic.line(pts, CRV, W + 0.5)
    for p in pts:
        ic.dot(p, 3.6, FG)


@icon("Parallel Line")
def _(ic):
    ic.line([(4, 50), (44, 24)], FG, W)
    ic.line([(20, 58), (60, 32)], CRV, W + 0.5)
    ic.line([(28, 36), (36, 48)], DIM, 2, dash=(2, 2))


@icon("Line at Angle")
def _(ic):
    ic.line([(6, 52), (60, 52)], FG, W)
    ic.line([(10, 52), (48, 10)], CRV, W + 0.5)
    ic.line(arcpts((10, 52), 20, 0, 48, 16), EVL, 2.6)


@icon("Line Tangent to Curve")
def _(ic):
    ic.line(arcpts((38, 38), 16, 0, 360, 48), FG, W)
    ic.line([(4, 8), (60, 34)], CRV, W + 0.5)
    ic.dot((4, 8), 3.6, FG)


@icon("Line Tangent From/to Curve")
def _(ic):
    ic.line(arcpts((16, 38), 10, 0, 360, 40), FG, 3.6)
    ic.line(arcpts((46, 30), 14, 0, 360, 40), FG, 3.6)
    ic.line([(16, 28), (46, 16)], CRV, W + 0.5)


@icon("Line Perpendicular")
def _(ic):
    ic.line(bez((4, 50), (20, 40), (44, 40), (60, 50)), FG, W)
    ic.line([(32, 42), (32, 6)], CRV, W + 0.5)
    ic.line([(32, 34), (40, 34), (40, 42)], DIM, 2.2)


@icon("Line-arc")
def _(ic):
    ic.line([(4, 52), (30, 52)], CRV, W + 0.5)
    ic.line(arcpts((30, 34), 18, 270, 450, 30), CRV, W + 0.5)
    ic.line([(30, 16), (10, 16)], CRV, W + 0.5)
    ic.dot((30, 52), 3.4, FG)
    ic.dot((30, 16), 3.4, FG)


@icon("Break Curve at Keypoint")
def _(ic):
    ic.line(arcpts((32, 46), 24, 90, 180, 20), CRV, W + 0.5)
    ic.line(arcpts((32, 46), 24, 0, 84, 20), FG, W + 0.5)
    ic.line([(30, 14), (38, 30)], RED, 3)
    ic.dot((32, 22), 3.6, YEL)


@icon("Join Curves")
def _(ic):
    ic.line(bez((4, 46), (14, 30), (24, 30), (32, 32)), FG, W)
    ic.line(bez((32, 32), (40, 34), (50, 34), (60, 18)), CRV, W)
    ic.dot((32, 32), 4.5, EDT)


@icon("Drag Keypoints")
def _(ic):
    ic.line(arcpts((26, 46), 20, 0, 180, 30), CRV, W)
    ic.ring((6, 46), 4, FG, 2.6)
    ic.ring((46, 46), 4.5, YEL, 3)
    ic.arrow((48, 42), (60, 16), EDT, 3.6, 9)


# --- Curve edit
@icon("Duplicate Curve")
def _(ic):
    c = bez((4, 50), (14, 22), (30, 48), (44, 22))
    ic.line(c, FG, W)
    ic.line(shift(c, 14, -14), CRV, W)
    ic.plus((54, 50), 6)


@icon("Combine Curves")
def _(ic):
    ic.line([(4, 20), (22, 14)], FG, 3.6)
    ic.line([(4, 36), (22, 36)], FG, 3.6)
    ic.line([(4, 52), (22, 58)], FG, 3.6)
    ic.arrow((26, 36), (38, 36), EDT, 3.6, 8)
    ic.line(bez((42, 54), (60, 50), (40, 22), (60, 12)), CRV, W)


@icon("Add Points")
def _(ic):
    ic.line(HULL[:4], DIM, 2.2, dash=(3, 2.5))
    ic.line(HC[:30], CRV)
    for p in HULL[:4]:
        ic.sq(p, 3.4, FG)
    ic.line([HULL[3], (58, 30)], DIM, 2.2, dash=(3, 2.5))
    ic.sq((58, 30), 4, EDT)
    ic.plus((56, 50), 6)


@icon("Transform Curve")
def _(ic):
    ic.poly([(6, 10), (58, 10), (58, 54), (6, 54)], DIM, 2.2, dash=(3, 3))
    ic.line(bez((10, 48), (20, 6), (38, 60), (54, 16)), CRV, W)
    for p in [(6, 10), (58, 10), (58, 54), (6, 54), (32, 10), (32, 54), (6, 32), (58, 32)]:
        ic.sq(p, 3, FG)


@icon("Stretch")
def _(ic):
    ic.line(bez((4, 50), (14, 26), (26, 40), (34, 30)), FG, W)
    ic.line(bez((34, 30), (40, 22), (46, 20), (52, 14)), CRV, W)
    ic.sq((52, 14), 4, YEL)
    ic.arrow((40, 30), (60, 10), EDT, 3, 8)


@icon("Break Curve at Inflections")
def _(ic):
    ic.line(SCURVE[:19], CRV)
    ic.line(SCURVE[22:], FG)
    ic.dot(SCURVE[20], 4.2, RED)


@icon("Rebuild Curve")
def _(ic):
    ic.line(SCURVE, CRV)
    for k in range(0, 41, 8):
        ic.sq(SCURVE[k], 3, FG)
    ic.curve_arrow(arcpts((50, 46), 9, 200, 470, 30), EDT, 3, 8)


@icon("Project Tangent")
def _(ic):
    ic.patch([(30, 54), (60, 40), (60, 8), (30, 22)], iso=0)
    ic.line(bez((2, 46), (14, 42), (22, 36), (30, 34)), CRV, W)
    ic.arrow((30, 34), (16, 41), EDT, 3, 8)


@icon("Curve Planarize")
def _(ic):
    ic.poly([(4, 44), (40, 44), (60, 28), (24, 28)], DIM, 2.2, fill=SRF, alpha=40)
    ic.line(bez((10, 38), (20, 14), (34, 50), (48, 20)), FG, 3, dash=(3, 3))
    ic.line(bez((10, 38), (22, 34), (36, 40), (48, 34)), CRV, W)


@icon("Curve & COS Trim")
def _(ic):
    ic.line([(32, 4), (32, 60)], FG, 3.6)
    ic.line(bez((4, 40), (16, 30), (24, 30), (32, 32)), CRV, W)
    ic.line(bez((32, 32), (40, 34), (50, 34), (60, 22)), RED, 3, dash=(3, 3))


@icon("Curve Section")
def _(ic):
    ic.patch(PATCH, iso=0, alpha=40)
    ic.poly([(26, 2), (38, 8), (38, 62), (26, 56)], EVL, 2, fill=EVL, alpha=50)
    ic.line([bilin(PATCH, 0.5, 0), bilin(PATCH, 0.5, 1)], CRV, W)


@icon("Fit Curve")
def _(ic):
    pts = SCURVE
    for k, d in ((0, 3), (6, -4), (11, 4), (17, -3), (22, 4), (28, -4), (34, 3), (40, -2)):
        ic.dot((pts[k][0], pts[k][1] + d), 2.8, FG)
    ic.line(pts, CRV, 3.6)


@icon("Sort Sections")
def _(ic):
    for i, x in enumerate((14, 30, 46)):
        ic.line(arcpts((x, 34), 8, 0, 360, 20, ry=20), CRV if i == 1 else FG, 3.2)
    ic.arrow((6, 60), (58, 60), EDT, 3.2, 8)


@icon("Reverse Curve")
def _(ic):
    ic.line(FLAT, CRV)
    ic.arrow((44, 22), (20, 22), EDT, 3.6, 9)
    ic.head(FLAT[0], FLAT[3], FG, 9)


# --- Object edit
@icon("Attach")
def _(ic):
    ic.line(bez((4, 46), (14, 30), (22, 30), (30, 32)), FG, W)
    ic.line(bez((34, 32), (42, 34), (50, 34), (60, 18)), CRV, W)
    ic.plus((32, 14), 6)


@icon("Detach")
def _(ic):
    ic.line(bez((4, 46), (14, 30), (22, 30), (28, 32)), FG, W)
    ic.line(bez((36, 32), (42, 34), (50, 34), (60, 18)), CRV, W)
    ic.line([(32, 20), (32, 44)], RED, 2.6, dash=(3, 2))


@icon("Insert")
def _(ic):
    ic.patch(PATCH, iso=0)
    ic.line([bilin(PATCH, 0.4, 0), bilin(PATCH, 0.4, 1)], CRV, W)
    ic.plus((54, 10), 6)


@icon("Extend")
def _(ic):
    ic.line(bez((4, 50), (16, 30), (26, 28), (36, 26)), FG, W)
    ic.line(bez((36, 26), (44, 24), (52, 22), (60, 14)), CRV, W, dash=(4, 3))
    ic.head((61, 13), (52, 20), EDT, 9)


@icon("Symmetric Modeling")
def _(ic):
    ic.line([(32, 2), (32, 62)], EVL, 2.4, dash=(4, 3))
    c = bez((28, 52), (6, 46), (24, 14), (28, 10))
    ic.line(c, FG, W)
    ic.line([(64 - x, y) for x, y in c], CRV, W)


@icon("Mirrored Copy")
def _(ic):
    ic.line([(32, 2), (32, 62)], EVL, 2.4, dash=(4, 3))
    q = [(6, 52), (27, 46), (27, 16), (6, 12)]
    ic.patch(q, iso=0)
    ic.patch([(64 - x, y) for x, y in q], iso=0)


@icon("Mirror Display")
def _(ic):
    ic.line([(32, 2), (32, 62)], EVL, 2.4, dash=(4, 3))
    q = [(6, 52), (27, 46), (27, 16), (6, 12)]
    ic.patch(q, iso=0)
    ic.poly([(64 - x, y) for x, y in q], SRF, 3, dash=(4, 4))


@icon("Wheel Instances")
def _(ic):
    ic.ring((32, 32), 27, DIM, 3)
    for k in range(5):
        a = math.radians(90 + 72 * k)
        c, s = math.cos(a), -math.sin(a)
        q = [(32 + r * c - t * s, 32 + r * s + t * c) for r, t in ((8, -3.5), (23, -6.5), (23, 6.5), (8, 3.5))]
        ic.poly(q, SRF, 3, fill=SRF if k == 0 else None, alpha=110, dash=None if k == 0 else (4, 3.5))
    ic.dot((32, 32), 3.4, EVL)


@icon("Make Real Surfaces")
def _(ic):
    ic.poly([(4, 40), (20, 34), (20, 10), (4, 14)], SRF, 3, dash=(4, 4))
    ic.arrow((20, 46), (36, 46), EDT, 3.6, 8)
    ic.patch([(32, 58), (60, 50), (60, 16), (32, 22)], iso=1)


@icon("Align")
def _(ic):
    ic.patch([(4, 50), (30, 50), (30, 18), (4, 18)], col=FG, iso=0, alpha=40)
    ic.patch([(36, 56), (60, 50), (60, 14), (36, 10)], iso=0)
    ic.arrow((44, 32), (32, 32), EDT, 3.6, 8)
    ic.line([(30, 50), (30, 18)], CRV, W)


@icon("Symmetry Plane Align")
def _(ic):
    ic.line([(32, 2), (32, 62)], EVL, 2.4, dash=(4, 3))
    ic.patch([(8, 54), (30, 50), (30, 14), (8, 18)], iso=0)
    ic.line([(30, 50), (30, 14)], CRV, W)


@icon("Offset", "Surface Offset")
def _(ic):
    ic.patch([(4, 54), (30, 58), (60, 40), (34, 36)], col=FG, iso=0, alpha=30)
    ic.patch([(4, 34), (30, 38), (60, 20), (34, 16)], iso=1)
    ic.arrow((32, 48), (32, 30), EDT, 3.4, 8)


@icon("Close")
def _(ic):
    ic.line(arcpts((32, 32), 22, 120, 410, 50), FG, W)
    ic.line(arcpts((32, 32), 22, 50, 120, 20), CRV, W, dash=(3, 2.5))


@icon("Query Edit")
def _(ic):
    ic.line(HC, CRV)
    ic.ring((40, 40), 12, FG, W)
    ic.line([(49, 49), (60, 60)], FG, W + 1)


@icon("Smooth")
def _(ic):
    ic.line([(4, 40), (10, 28), (16, 42), (22, 26), (28, 40)], FG, 3.2)
    ic.arrow((30, 34), (38, 34), EDT, 3, 7)
    ic.line(bez((40, 40), (46, 24), (54, 24), (60, 40)), CRV, W)


# --- Surfaces
@icon("Primitives")
def _(ic):
    ic.fill(arcpts((32, 32), 24, 0, 360, 60), SRF, 70)
    ic.line(arcpts((32, 32), 24, 0, 360, 60), SRF, 3.6)
    ic.line(arcpts((32, 32), 24, 180, 360, 30, ry=8), SRF, 2.4)
    ic.line(arcpts((32, 32), 9, 90, 270, 30, ry=24), SRF, 2.4)


@icon("Set Planar")
def _(ic):
    pts = spline([(10, 40), (20, 16), (44, 12), (56, 34), (34, 52), (10, 40)])
    ic.fill(pts, SRF, 90)
    ic.line(pts, CRV, W)


@icon("Bevel")
def _(ic):
    ic.poly([(8, 24), (30, 24), (30, 56), (8, 56)], CRV, 3.6)
    ic.poly([(18, 14), (40, 14), (40, 46), (30, 56), (30, 24), (8, 24)], SRF, 3, fill=SRF, alpha=70)


@icon("Revolve")
def _(ic):
    ic.line([(32, 2), (32, 62)], DIM, 2.4, dash=(4, 3))
    prof = bez((40, 8), (56, 20), (44, 40), (52, 56))
    ic.cpatch([(64 - x, y) for x, y in prof], prof, iso=0, alpha=50)
    ic.line(prof, CRV, W)
    ic.curve_arrow(arcpts((32, 32), 14, 200, 340, 20, ry=5), EDT, 3, 8)


@icon("Skin")
def _(ic):
    a = bez((4, 22), (20, 6), (36, 16), (48, 8))
    b = bez((16, 58), (30, 42), (44, 52), (60, 44))
    ic.cpatch(a, b)
    ic.line(a, CRV, W)
    ic.line(b, CRV, W)


@icon("Rail Surface")
def _(ic):
    r1 = bez((4, 40), (16, 30), (30, 34), (44, 22))
    r2 = bez((20, 58), (32, 50), (46, 52), (60, 40))
    ic.cpatch(r1, r2, iso=1)
    ic.line(r1, FG, W)
    ic.line(r2, FG, W)
    ic.line(bez(r1[0], (2, 50), (14, 56), r2[0], 12), CRV, W)


@icon("Extrude")
def _(ic):
    a = bez((4, 56), (16, 40), (30, 52), (42, 40))
    b = shift(a, 16, -26)
    ic.cpatch(a, b, iso=1)
    ic.line(a, CRV, W)
    ic.arrow((44, 38), (60, 12), EDT, 3.4, 9)


@icon("Profile")
def _(ic):
    path = bez((6, 52), (20, 46), (40, 50), (58, 38))
    prof = [(6 + dx, 52 - dy) for dx, dy in [(0, 0), (-2, 12), (4, 24), (2, 34)]]
    ic.cpatch(path, shift(path, 2, -34), iso=1, alpha=50)
    ic.line(path, FG, W)
    ic.line(spline(prof), CRV, W)


@icon("Square")
def _(ic):
    q = PATCH
    ic.patch(q, iso=1, w=2)
    for i in range(4):
        ic.line([q[i], q[(i + 1) % 4]], CRV, W)


@icon("4 Point Surface")
def _(ic):
    ic.patch(PATCH, iso=1)
    for p in PATCH:
        ic.dot(p, 4.5, YEL)


@icon("Multi Blend")
def _(ic):
    ic.patch([(4, 4), (24, 4), (24, 20), (4, 20)], col=FG, iso=0, alpha=30, w=2.6)
    ic.patch([(40, 4), (60, 4), (60, 20), (40, 20)], col=FG, iso=0, alpha=30, w=2.6)
    ic.patch([(4, 44), (24, 44), (24, 60), (4, 60)], col=FG, iso=0, alpha=30, w=2.6)
    ic.patch([(40, 44), (60, 44), (60, 60), (40, 60)], col=FG, iso=0, alpha=30, w=2.6)
    ic.patch([(24, 20), (40, 20), (40, 44), (24, 44)], iso=1)


@icon("Fill Surface")
def _(ic):
    hole = [(18, 10), (46, 6), (58, 30), (40, 54), (10, 44)]
    ic.patch([(2, 2), (62, 2), (62, 62), (2, 62)], col=FG, iso=0, alpha=30, w=1.6)
    ic.patch(hole, iso=0, w=3.0)
    for p in hole:
        ic.dot(p, 4.5, YEL)


@icon("Surface Fillet")
def _(ic):
    ic.patch([(4, 60), (24, 60), (24, 40), (4, 26)], col=FG, iso=0, alpha=30)
    ic.patch([(26, 6), (60, 6), (60, 20), (38, 20)], col=FG, iso=0, alpha=30)
    a = arcpts((38, 40), 18, 90, 180, 20)
    ic.cpatch(a, shift(a, -14, -14), iso=1)


@icon("Symmetric Fillet")
def _(ic):
    ic.line([(32, 2), (32, 62)], EVL, 2.4, dash=(4, 3))
    ic.patch([(4, 56), (20, 56), (20, 24), (4, 24)], col=FG, iso=0, alpha=30)
    a = arcpts((32, 24), 12, 90, 180, 20)
    ic.cpatch(a, shift(a, 0, 30), iso=1)


@icon("Bridge Fillet")
def _(ic):
    a = arcpts((14, 50), 10, 90, 180, 12)
    b = arcpts((50, 50), 10, 0, 90, 12)
    ic.cpatch(a, shift(a, 0, -30), iso=0, alpha=40)
    ic.cpatch(b, shift(b, 0, -30), iso=0, alpha=40)
    c = bez((14, 40), (26, 40), (38, 40), (50, 40), 12)
    ic.cpatch(c, shift(c, 0, -30), col=CRV, iso=1, alpha=60)


@icon("Freeform Blend")
def _(ic):
    ic.patch([(2, 60), (18, 54), (18, 30), (2, 36)], col=FG, iso=0, alpha=30)
    ic.patch([(46, 30), (62, 24), (62, 2), (46, 8)], col=FG, iso=0, alpha=30)
    a = bez((18, 54), (34, 54), (30, 30), (46, 30), 20)
    b = bez((18, 30), (34, 30), (30, 8), (46, 8), 20)
    ic.cpatch(a, b, iso=1)


@icon("Profile Blend")
def _(ic):
    ic.patch([(2, 60), (18, 54), (18, 30), (2, 36)], col=FG, iso=0, alpha=30)
    ic.patch([(46, 30), (62, 24), (62, 2), (46, 8)], col=FG, iso=0, alpha=30)
    a = bez((18, 54), (34, 54), (30, 30), (46, 30), 20)
    b = bez((18, 30), (34, 30), (30, 8), (46, 8), 20)
    ic.cpatch(a, b, iso=0)
    ic.line(bez((18, 42), (34, 42), (30, 20), (46, 20), 20), CRV, W)


@icon("Fillet Flange")
def _(ic):
    ic.patch([(4, 40), (34, 40), (52, 20), (22, 20)], col=FG, iso=0, alpha=30)
    a = arcpts((20, 48), 8, 90, 180, 10) + [(12, 62)]
    ic.cpatch(a, shift(a, 26, -26), iso=1)


@icon("Tube Flange")
def _(ic):
    ic.line(arcpts((32, 18), 12, 0, 360, 40, ry=5), SRF, W)
    ic.line([(20, 18), (20, 42)], SRF, W)
    ic.line([(44, 18), (44, 42)], SRF, W)
    ic.fill([(20, 18), (44, 18), (44, 42), (20, 42)], SRF, 60)
    ic.line(arcpts((32, 46), 26, 0, 360, 50, ry=11), CRV, W)


@icon("Tubular Offset")
def _(ic):
    p = bez((4, 50), (20, 20), (40, 54), (60, 18))
    ic.cpatch(offset(p, 6), offset(p, -6), iso=0, alpha=80)
    ic.line(p, CRV, 2.4, dash=(3, 2))


@icon("Panel Gap")
def _(ic):
    ic.patch([(2, 56), (26, 56), (26, 10), (2, 10)], iso=0)
    ic.patch([(38, 56), (62, 56), (62, 10), (38, 10)], iso=0)
    ic.arrow((32, 33), (27, 33), EDT, 2.4, 6)
    ic.arrow((32, 33), (37, 33), EDT, 2.4, 6)


@icon("Round")
def _(ic):
    ic.poly([(8, 56), (8, 26), (26, 8), (56, 8)], FG, 3, dash=(3, 3))
    ic.line([(8, 56), (8, 30)], SRF, W)
    ic.line([(30, 8), (56, 8)], SRF, W)
    ic.line(arcpts((30, 30), 22, 90, 180, 20), CRV, W + 0.5)


@icon("Multi-Surface Draft")
def _(ic):
    ic.patch([(4, 20), (34, 20), (60, 4), (30, 4)], col=FG, iso=0, alpha=30)
    ic.cpatch([(4, 20), (34, 20)], [(10, 58), (40, 58)], iso=0)
    ic.line([(4, 20), (4, 58)], EVL, 2.2, dash=(3, 3))
    ic.line(arcpts((4, 20), 22, 270, 280, 6), EVL, 2.4)


@icon("Combine Surfaces")
def _(ic):
    ic.patch([(2, 30), (16, 30), (16, 6), (2, 6)], col=FG, iso=0, alpha=30, w=2.6)
    ic.patch([(2, 58), (16, 58), (16, 34), (2, 34)], col=FG, iso=0, alpha=30, w=2.6)
    ic.arrow((20, 32), (30, 32), EDT, 3.4, 8)
    ic.patch([(34, 58), (62, 58), (62, 6), (34, 6)], iso=2)


@icon("Ball Corner")
def _(ic):
    ic.patch([(4, 60), (4, 28), (28, 28), (28, 60)], col=FG, iso=0, alpha=25, w=2.4)
    ic.fill(arcpts((30, 30), 18, 0, 360, 40), SRF, 90)
    ic.line(arcpts((30, 30), 18, 0, 360, 40), SRF, 3.4)
    ic.line(arcpts((30, 30), 18, 180, 360, 20, ry=6), CRV, W)


@icon("Corner Blend")
def _(ic):
    ic.line([(4, 60), (4, 36)], FG, 3)
    ic.line([(28, 4), (60, 4)], FG, 3)
    ic.line([(60, 60), (36, 60)], FG, 3)
    tri = spline([(4, 36), (14, 14), (28, 4)]) + spline([(60, 4), (52, 34), (60, 60)])[1:] + spline([(36, 60), (14, 52), (4, 36)])[1:]
    ic.fill(tri, SRF, 90)
    ic.line(tri, SRF, 3.6)


@icon("Stitch And Seam")
def _(ic):
    ic.patch([(2, 56), (30, 56), (30, 10), (2, 10)], iso=0)
    ic.patch([(34, 56), (62, 56), (62, 10), (34, 10)], iso=0)
    ic.line([(26, 14), (38, 20), (26, 26), (38, 32), (26, 38), (38, 44), (26, 50)], CRV, 2.6)


@icon("Surface From Mesh")
def _(ic):
    ic.mesh([(2, 58), (26, 58), (26, 22), (2, 22)], FG, 3)
    ic.arrow((28, 40), (38, 40), EDT, 3, 7)
    ic.patch([(40, 58), (62, 58), (62, 6), (40, 6)], iso=1)


@icon("Surface From Subdiv")
def _(ic):
    ic.mesh([(2, 58), (26, 52), (26, 20), (2, 10)], FG, 2)
    ic.arrow((28, 38), (38, 38), EDT, 3, 7)
    ic.patch([(40, 56), (62, 50), (62, 14), (40, 6)], iso=2)


@icon("NURBS to Subdiv")
def _(ic):
    ic.patch([(2, 56), (24, 50), (24, 14), (2, 6)], iso=2)
    ic.arrow((26, 38), (36, 38), EDT, 3, 7)
    ic.mesh([(38, 58), (62, 52), (62, 20), (38, 10)], FG, 2)


@icon("Settle Area")
def _(ic):
    ic.mesh([(2, 58), (32, 58), (32, 6), (2, 6)], FG, 2)
    ic.patch([(34, 58), (62, 58), (62, 6), (34, 6)], iso=1)


@icon("Take Back Area")
def _(ic):
    ic.mesh([(2, 58), (24, 58), (24, 6), (2, 6)], FG, 2)
    ic.arrow((40, 32), (27, 32), EDT, 3, 7)
    ic.patch([(42, 58), (62, 58), (62, 6), (42, 6)], iso=0, alpha=40)


@icon("Subdiv Align Curve")
def _(ic):
    ic.mesh([(26, 58), (62, 58), (62, 6), (26, 6)], FG, 2)
    ic.arrow((23, 32), (13, 32), EDT, 3, 7)
    ic.line(bez((8, 60), (2, 44), (14, 22), (6, 4)), CRV, W + 1)


@icon("Subdiv Align Surface")
def _(ic):
    ic.patch([(2, 60), (22, 56), (22, 8), (2, 4)], iso=1)
    ic.arrow((38, 32), (26, 32), EDT, 3, 7)
    ic.mesh([(40, 58), (62, 58), (62, 6), (40, 6)], FG, 2)


@icon("Variable Surface Offset")
def _(ic):
    ic.patch([(4, 58), (60, 58), (60, 46), (4, 46)], col=FG, iso=0, alpha=30)
    ic.patch([(4, 38), (60, 14), (60, 4), (4, 30)], iso=0)
    for x, t in ((12, 30), (32, 21), (52, 12)):
        ic.arrow((x, 50), (x, t + 4), EDT, 2.8, 7)


# --- Surface edit
@icon("Project")
def _(ic):
    ic.patch([(2, 44), (30, 60), (62, 42), (34, 28)], iso=0)
    ic.line(bez((10, 14), (22, 4), (36, 14), (50, 6)), FG, 3.4)
    ic.line(bez((14, 46), (26, 38), (40, 48), (52, 40)), CRV, W)
    ic.arrow((30, 12), (30, 38), EDT, 3, 8)


@icon("Intersect")
def _(ic):
    ic.patch([(2, 40), (40, 40), (62, 24), (24, 24)], col=FG, iso=0, alpha=40)
    ic.patch([(20, 58), (20, 12), (44, 6), (44, 52)], iso=0)
    ic.line([(20, 34), (44, 28)], CRV, W + 1)


@icon("Geometry Mapping")
def _(ic):
    ic.poly([(4, 40), (24, 40), (24, 60), (4, 60)], FG, 3, fill=FG, alpha=30)
    ic.line(bez((6, 50), (12, 44), (16, 56), (22, 48)), CRV, 3)
    ic.arrow((26, 44), (36, 36), EDT, 3, 8)
    ic.patch([(36, 34), (62, 26), (60, 4), (40, 10)], iso=0)
    ic.line(bez((40, 26), (46, 18), (52, 26), (58, 16)), CRV, 3)


@icon("Trim Surface")
def _(ic):
    ic.patch(PATCH, iso=0)
    hole = spline([(22, 36), (30, 28), (42, 32), (38, 42), (26, 44), (22, 36)])
    ic.fill(hole, (40, 40, 40), 255)
    ic.line(hole, CRV, W)


@icon("Untrim")
def _(ic):
    ic.patch(PATCH, iso=0)
    hole = spline([(22, 36), (30, 28), (42, 32), (38, 42), (26, 44), (22, 36)])
    ic.line(hole, CRV, 2.6, dash=(3, 2.5))
    ic.curve_arrow(arcpts((52, 12), 8, 200, 470, 30), EDT, 3, 8)


@icon("Trim Convert")
def _(ic):
    ic.patch([(2, 40), (18, 50), (34, 38), (18, 28)], iso=0, w=2.6)
    ic.line(spline([(10, 40), (18, 34), (24, 40)]), CRV, 3)
    ic.arrow((30, 30), (40, 24), EDT, 3, 8)
    ic.patch([(36, 30), (62, 30), (62, 4), (36, 4)], iso=2)


@icon("Shell Stitch")
def _(ic):
    ic.patch([(4, 58), (32, 58), (32, 8), (4, 8)], iso=0)
    ic.patch([(32, 58), (60, 58), (60, 8), (32, 8)], iso=0)
    ic.line([(32, 58), (32, 8)], EDT, W + 1)


@icon("Shell Unstitch")
def _(ic):
    ic.patch([(2, 58), (26, 58), (26, 8), (2, 8)], iso=0)
    ic.patch([(38, 58), (62, 58), (62, 8), (38, 8)], iso=0)
    ic.line([(32, 12), (32, 54)], RED, 2.6, dash=(3, 3))


def _bool(ic, mode):
    a = arcpts((24, 32), 18, 0, 360, 50)
    b = arcpts((40, 32), 18, 0, 360, 50)
    if mode == "UNION":
        ic.fill(a, SRF, 120)
        ic.fill(b, SRF, 120)
    elif mode == "SUBTRACT":
        ic.fill(a, SRF, 140)
        ic.fill(b, (40, 40, 40), 255)
    else:
        lens = [p for p in a if math.hypot(p[0] - 40, p[1] - 32) <= 18.01]
        lens2 = [p for p in b if math.hypot(p[0] - 24, p[1] - 32) <= 18.01]
        ic.fill(sorted(lens + lens2, key=lambda p: math.atan2(p[1] - 32, p[0] - 32)), SRF, 160)
    ic.line(a, FG, 3.4)
    ic.line(b, FG if mode != "SUBTRACT" else DIM, 3.4, dash=(3, 2.5) if mode == "SUBTRACT" else None)


ICONS["Shell Subtract"] = lambda ic: _bool(ic, "SUBTRACT")
ICONS["Shell Intersect"] = lambda ic: _bool(ic, "INTERSECT")
ICONS["Shell Union"] = lambda ic: _bool(ic, "UNION")


@icon("Planarize Hull")
def _(ic):
    ic.line([(4, 40), (18, 22), (34, 44), (50, 18), (60, 34)], DIM, 2.4, dash=(3, 3))
    pts = [(4, 40), (18, 36), (34, 32), (50, 28), (60, 26)]
    ic.line(pts, YEL, W)
    for p in pts:
        ic.sq(p, 3.4, FG)


@icon("Rebuild Surface")
def _(ic):
    ic.patch(PATCH, iso=3)
    ic.curve_arrow(arcpts((52, 12), 8, 200, 470, 30), EDT, 3, 8)


@icon("Fit Scan")
def _(ic):
    for x in range(8, 60, 10):
        for y in range(12, 56, 10):
            ic.dot((x + (y % 20) / 4, y + (x % 30) / 8), 2.2, FG)
    ic.line(bez((4, 46), (24, 20), (40, 52), (60, 26)), SRF, W)


@icon("Refit Surfaces")
def _(ic):
    for x in range(8, 60, 10):
        for y in range(30, 56, 10):
            ic.dot((x + (y % 20) / 4, y + (x % 30) / 8), 2.2, FG)
    ic.line(bez((4, 40), (24, 26), (40, 50), (60, 30)), SRF, W)
    ic.line(bez((4, 18), (24, 4), (40, 26), (60, 8)), DIM, 2.0)


@icon("Unify Surface Orientation")
def _(ic):
    ic.patch([(2, 56), (30, 56), (30, 34), (2, 34)], iso=0)
    ic.patch([(34, 56), (62, 56), (62, 34), (34, 34)], iso=0)
    ic.arrow((16, 44), (16, 6), EDT, 3.4, 8)
    ic.arrow((48, 44), (48, 6), EDT, 3.4, 8)


@icon("Reverse Visual Surface Orientation")
def _(ic):
    ic.patch([(4, 44), (60, 44), (60, 28), (4, 28)], iso=0)
    ic.arrow((22, 36), (22, 4), DIM, 3, 8)
    ic.arrow((42, 36), (42, 62), EDT, 3.4, 8)


@icon("Reverse Surface UV")
def _(ic):
    ic.patch([(4, 60), (60, 60), (60, 22), (4, 22)], iso=1)
    ic.arrow((52, 12), (12, 12), EDT, 3.4, 9)
    ic.arrow((14, 50), (14, 30), DIM, 3, 8)


@icon("NURBS to Bezier")
def _(ic):
    ic.patch(PATCH, iso=0)
    ic.line([bilin(PATCH, 0.5, 0), bilin(PATCH, 0.5, 1)], CRV, W)
    ic.line([bilin(PATCH, 0, 0.5), bilin(PATCH, 1, 0.5)], CRV, W)


# --- Mesh
MQ = [(4, 58), (40, 58), (40, 22), (4, 22)]


@icon("NURBS to Mesh")
def _(ic):
    ic.patch([(2, 40), (22, 40), (22, 6), (2, 6)], iso=1)
    ic.arrow((24, 24), (34, 30), EDT, 3, 7)
    ic.mesh([(34, 60), (62, 60), (62, 30), (34, 30)], FG, 3)


@icon("Cloud to Mesh")
def _(ic):
    for x, y in [(4, 36), (10, 28), (16, 38), (8, 18), (18, 24), (22, 12), (4, 8), (14, 6), (24, 34)]:
        ic.dot((x, y), 2.2, FG)
    ic.arrow((26, 24), (36, 30), EDT, 3, 7)
    ic.mesh([(34, 60), (62, 60), (62, 30), (34, 30)], FG, 3)


@icon("Mesh Subset")
def _(ic):
    ic.mesh(MQ, FG, 3)
    ic.fill([MQ[0], (16, 58), (16, 46), (4, 46)], CRV, 200)
    ic.arrow((30, 30), (56, 8), EDT, 3, 8)


@icon("Mesh Merge", "Mesh Weld Vertices")
def _(ic):
    ic.mesh([(2, 58), (30, 58), (30, 24), (2, 24)], FG, 2)
    ic.mesh([(34, 40), (62, 40), (62, 6), (34, 6)], FG, 2)
    ic.dot((30, 24), 4.5, EDT)
    ic.dot((34, 40), 4.5, EDT)
    ic.line([(30, 24), (34, 40)], EDT, 2.6)


@icon("Mesh Cut")
def _(ic):
    ic.mesh(MQ, FG, 3)
    ic.line([(2, 50), (60, 12)], RED, W)


@icon("Mesh Project Curve")
def _(ic):
    ic.mesh([(4, 60), (60, 60), (52, 30), (12, 30)], FG, 3)
    ic.line(bez((10, 12), (22, 2), (36, 14), (50, 4)), FG, 3)
    ic.line(bez((12, 46), (24, 38), (38, 50), (50, 42)), CRV, W)
    ic.arrow((30, 10), (30, 34), EDT, 2.8, 7)


@icon("Mesh Project Normal")
def _(ic):
    # a curved mesh section, the curve above it, arrows perpendicular to the mesh (not along one direction)
    ic.line([(4, 58), (14, 46), (26, 40), (38, 40), (50, 46), (60, 58)], FG, 3)
    ic.line([(14, 46), (14, 60)], DIM, 1.6)
    ic.line([(26, 40), (26, 60)], DIM, 1.6)
    ic.line([(38, 40), (38, 60)], DIM, 1.6)
    ic.line([(50, 46), (50, 60)], DIM, 1.6)
    ic.line(bez((6, 18), (20, 4), (42, 4), (58, 18)), FG, 3)
    ic.arrow((14, 16), (18, 38), EDT, 2.6, 6)
    ic.arrow((50, 16), (46, 38), EDT, 2.6, 6)
    ic.line([(16, 42), (26, 37), (38, 37), (48, 42)], CRV, W)


@icon("Mesh Intersect")
def _(ic):
    ic.mesh([(4, 60), (36, 60), (36, 26), (4, 26)], FG, 3)
    ic.poly([(20, 4), (60, 4), (60, 44), (20, 44)], SRF, 2.4, fill=SRF, alpha=50)
    ic.line([(20, 34), (36, 34)], CRV, W + 1)


@icon("Mesh Boundaries")
def _(ic):
    ic.mesh(MQ, FG, 3)
    ic.line(list(MQ) + [MQ[0]], CRV, W)


@icon("Mesh Smooth")
def _(ic):
    ic.line([(4, 50), (12, 34), (18, 46), (26, 28), (32, 44)], FG, 3)
    ic.line([(4, 50), (32, 44)], DIM, 2)
    ic.arrow((34, 38), (42, 38), EDT, 3, 7)
    ic.line(bez((44, 46), (50, 30), (56, 30), (62, 46)), FG, W)


@icon("Mesh Reduce")
def _(ic):
    ic.mesh([(2, 58), (28, 58), (28, 22), (2, 22)], FG, 4, w=1.8)
    ic.arrow((30, 40), (38, 40), EDT, 3, 7)
    ic.mesh([(38, 58), (62, 58), (62, 22), (38, 22)], FG, 1)


@icon("Mesh Hole Fill")
def _(ic):
    ic.mesh(MQ, FG, 3)
    ic.fill([bilin(MQ, 1 / 3, 1 / 3), bilin(MQ, 2 / 3, 1 / 3), bilin(MQ, 2 / 3, 2 / 3), bilin(MQ, 1 / 3, 2 / 3)], EDT, 220)
    ic.plus((54, 12), 6)


@icon("Mesh Bridge")
def _(ic):
    # two mesh pieces with a gap; a bridge (two triangles) across it in the middle
    ic.mesh([(4, 58), (24, 58), (24, 6), (4, 6)], FG, 2)
    ic.mesh([(40, 58), (60, 58), (60, 6), (40, 6)], FG, 2)
    ic.fill([(24, 40), (40, 40), (40, 24), (24, 24)], EDT, 220)
    ic.line([(24, 24), (40, 40)], EDT, W)
    ic.line([(24, 40), (40, 40)], EDT, W)
    ic.line([(24, 24), (40, 24)], EDT, W)


@icon("Mesh Patch")
def _(ic):
    # a curved mesh with a hole, the patch following the curvature
    ic.mesh(MQ, FG, 3)
    ic.fill([bilin(MQ, 1 / 3, 1 / 3), bilin(MQ, 2 / 3, 1 / 3), bilin(MQ, 2 / 3, 2 / 3), bilin(MQ, 1 / 3, 2 / 3)], EDT, 220)
    ic.line([bilin(MQ, 1 / 3, 0.5), bilin(MQ, 0.5, 0.42), bilin(MQ, 2 / 3, 0.5)], FG, W)
    ic.line([bilin(MQ, 0.5, 1 / 3), bilin(MQ, 0.42, 0.5), bilin(MQ, 0.5, 2 / 3)], FG, W)


@icon("Mesh Collar")
def _(ic):
    # a mesh with its border; the collar strip (a NURBS surface) along the border
    ic.mesh([(4, 60), (60, 60), (60, 22), (4, 22)], FG, 3)
    ic.fill([(4, 22), (60, 22), (60, 32), (4, 32)], EDT, 200)
    ic.line([(4, 22), (60, 22)], EDT, W + 1)
    for x in (4, 25, 46, 60):
        ic.line([(x, 22), (x, 32)], EDT, W)


@icon("Mesh Positioning")
def _(ic):
    # a scan (dim, off) moved onto the destination mesh
    ic.mesh([(4, 50), (44, 50), (44, 14), (4, 14)], FG, 3)
    ic.mesh([(18, 58), (58, 58), (58, 22), (18, 22)], DIM, 3, alpha=30)
    ic.arrow((40, 40), (28, 32), EDT, 3, 7)


@icon("Mesh Extract Theoretical Intersection")
def _(ic):
    # a rounded edge (section) and the theoretical sharp corner its flanks meet at
    ic.line([(4, 52), (26, 30)], FG, W + 1)
    ic.line([(38, 30), (60, 52)], FG, W + 1)
    ic.line([(26, 30), (29, 27), (32, 26), (35, 27), (38, 30)], FG, W + 1)
    ic.line([(26, 30), (32, 24)], EDT, W)
    ic.line([(38, 30), (32, 24)], EDT, W)
    ic.ring((32, 24), 4, EDT, 3)


@icon("Mesh Edge Reconstruct")
def _(ic):
    # two flank surfaces meeting sharp where the mesh edge was rounded
    ic.fill([(4, 56), (32, 30), (32, 10), (4, 36)], DIM, 120)
    ic.fill([(32, 30), (60, 56), (60, 36), (32, 10)], DIM, 80)
    ic.line([(32, 30), (32, 10)], EDT, W + 2)
    ic.line([(4, 56), (32, 30), (60, 56)], FG, W)


@icon("Displacement Map to Mesh")
def _(ic):
    # a surface with a bumpy mesh grown out of it
    q = PATCH
    ic.fill(q, (120, 120, 130), 255)
    for t in (0.25, 0.5, 0.75):
        pts = [bilin(q, u / 24, t + 0.06 * math.sin(math.pi * u / 3)) for u in range(25)]
        ic.line(pts, (90, 220, 120), 2.5)
    ic.line(list(q) + [q[0]], SRF, 3)


@icon("Subdiv to Mesh")
def _(ic):
    # a coarse cage (dim) and the fine mesh it becomes
    ic.line([(6, 50), (20, 14), (44, 14), (58, 50), (6, 50)], DIM, W)
    ic.mesh([(14, 46), (50, 46), (42, 20), (22, 20)], FG, 4)


@icon("Mesh Repair")
def _(ic):
    ic.mesh(MQ, FG, 3)
    ic.line([(36, 30), (56, 10)], EDT, W + 1)
    ic.ring((58, 8), 5, EDT, 3)


@icon("Mesh Offset")
def _(ic):
    ic.mesh([(4, 62), (60, 62), (60, 46), (4, 46)], DIM, 3, alpha=20)
    ic.mesh([(4, 32), (60, 32), (60, 16), (4, 16)], FG, 3)
    ic.arrow((32, 46), (32, 34), EDT, 3, 7)


@icon("Mesh Stitch")
def _(ic):
    ic.mesh([(2, 58), (30, 58), (30, 10), (2, 10)], FG, 2)
    ic.mesh([(34, 58), (62, 58), (62, 10), (34, 10)], FG, 2)
    ic.line([(28, 14), (36, 22), (28, 30), (36, 38), (28, 46), (36, 54)], CRV, 2.6)


@icon("Reverse Mesh Orientation")
def _(ic):
    ic.mesh([(4, 46), (60, 46), (60, 28), (4, 28)], FG, 3)
    ic.arrow((22, 36), (22, 4), DIM, 3, 8)
    ic.arrow((42, 36), (42, 62), EDT, 3.4, 8)


# --- Construction
@icon("Point")
def _(ic):
    ic.line([(32, 12), (32, 52)], YEL, W)
    ic.line([(12, 32), (52, 32)], YEL, W)
    ic.dot((32, 32), 5, FG)


@icon("Vector")
def _(ic):
    ic.dot((10, 52), 5, FG)
    ic.arrow((10, 52), (56, 10), YEL, W, 12)


@icon("Plane")
def _(ic):
    ic.poly([(4, 44), (36, 56), (60, 38), (28, 26)], YEL, 3.4, fill=YEL, alpha=40)
    ic.arrow((32, 41), (32, 6), YEL, 3.4, 9)


@icon("Set Construction Plane")
def _(ic):
    ic.poly([(4, 44), (36, 56), (60, 38), (28, 26)], YEL, 3.4, fill=YEL, alpha=40)
    for t in (1 / 3, 2 / 3):
        q = [(4, 44), (36, 56), (60, 38), (28, 26)]
        ic.line([bilin(q, t, 0), bilin(q, t, 1)], YEL, 2)
        ic.line([bilin(q, 0, t), bilin(q, 1, t)], YEL, 2)
    ic.check((44, 12), 9)


@icon("Toggle Construction Plane")
def _(ic):
    ic.poly([(4, 44), (36, 56), (60, 38), (28, 26)], YEL, 3.4, fill=YEL, alpha=40)
    ic.curve_arrow(arcpts((30, 14), 10, 200, 470, 30), EDT, 3, 8)


@icon("Grid Preset")
def _(ic):
    for i in range(5):
        t = 8 + i * 12
        ic.line([(t, 8), (t, 56)], DIM, 2.4)
        ic.line([(8, t), (56, t)], DIM, 2.4)
    ic.poly([(8, 8), (56, 8), (56, 56), (8, 56)], FG, 3)


# --- Locators
@icon("Move Locator")
def _(ic):
    ic.line([(14, 44), (14, 10)], FG, 3)
    ic.fill([(14, 10), (36, 16), (14, 22)], EVL, 255)
    ic.dot((14, 46), 3.4, EVL)
    ic.arrow((30, 44), (60, 44), EDT, 3.4, 8)
    ic.arrow((30, 44), (30, 62), EDT, 3.4, 8)


@icon("Annotate")
def _(ic):
    ic.poly([(26, 6), (60, 6), (60, 28), (26, 28)], EVL, 3, fill=EVL, alpha=50)
    ic.line([(32, 14), (54, 14)], FG, 2.4)
    ic.line([(32, 21), (48, 21)], FG, 2.4)
    ic.line([(26, 28), (8, 54)], FG, 2.6)
    ic.dot((8, 54), 3.6, YEL)


@icon("Distance")
def _(ic):
    ic.line([(6, 20), (6, 56)], FG, 2.6)
    ic.line([(58, 20), (58, 56)], FG, 2.6)
    ic.arrow((32, 32), (7, 32), EVL, 3.4, 9)
    ic.arrow((32, 32), (57, 32), EVL, 3.4, 9)
    ic.dot((6, 56), 3.6, YEL)
    ic.dot((58, 56), 3.6, YEL)


@icon("Angle")
def _(ic):
    ic.line([(8, 54), (60, 54)], FG, W)
    ic.line([(8, 54), (44, 10)], FG, W)
    ic.line(arcpts((8, 54), 30, 0, 50, 20), EVL, 3.4)


@icon("Radius")
def _(ic):
    ic.line(arcpts((26, 38), 22, 0, 360, 50), FG, W)
    ic.arrow((26, 38), (42, 22), EVL, 3.4, 9)
    ic.line([(42, 22), (58, 6)], EVL, 2.4)
    ic.dot((26, 38), 3, FG)


@icon("Diameter")
def _(ic):
    ic.line(arcpts((32, 34), 22, 0, 360, 50), FG, W)
    ic.arrow((32, 34), (10, 34), EVL, 3.4, 9)
    ic.arrow((32, 34), (54, 34), EVL, 3.4, 9)
    ic.dot((32, 34), 3, FG)


@icon("Arc Length")
def _(ic):
    c = bez((6, 52), (18, 14), (44, 14), (58, 48))
    ic.line(c, FG, W)
    ic.line(c[:int(len(c) * 0.6)], EVL, 4.2)
    ic.dot(c[int(len(c) * 0.6)], 4.2, YEL)


@icon("Closest Point")
def _(ic):
    ic.line(FLAT, FG)
    ic.dot((32, 8), 4.5, YEL)
    ic.line([(32, 12), (32, 32)], EVL, 3, dash=(3, 2.5))
    ic.dot((32, 33), 4, EVL)


@icon("Deviation", "Curve to Curve")
def _(ic):
    a = bez((4, 44), (20, 24), (40, 24), (60, 40))
    b = bez((4, 54), (20, 44), (40, 30), (60, 50))
    ic.line(a, FG)
    ic.line(b, CRV)
    for k in (8, 20, 32):
        ic.line([a[k], b[k]], EVL, 2.4)


@icon("Surface to Surface")
def _(ic):
    ic.patch([(2, 28), (34, 28), (62, 10), (30, 10)], col=FG, iso=0, alpha=40)
    ic.patch([(2, 58), (34, 58), (62, 40), (30, 40)], iso=0)
    ic.arrow((32, 34), (32, 20), EVL, 2.8, 7, both=True)


@icon("Curve to Surface")
def _(ic):
    ic.patch([(2, 58), (34, 58), (62, 40), (30, 40)], iso=0)
    ic.line(bez((6, 24), (20, 8), (40, 26), (58, 10)), CRV, W)
    ic.arrow((32, 20), (32, 46), EVL, 2.8, 7, both=True)


def _comb(ic, col=EVL, base=FG):
    c = bez((4, 50), (20, 26), (40, 26), (60, 50), 24)
    ic.line(c, base)
    tips = []
    for k in range(0, 25, 3):
        p = c[k]
        a, b = c[max(k - 1, 0)], c[min(k + 1, 24)]
        tx, ty = b[0] - a[0], b[1] - a[1]
        L = math.hypot(tx, ty) or 1
        h = 6 + 12 * math.sin(math.pi * k / 24)
        q = (p[0] + ty / L * h, p[1] - tx / L * h)
        ic.line([p, q], col, 2)
        tips.append(q)
    ic.line(tips, col, 2.6)


@icon("Curve Curvature", "Curvature")
def _(ic):
    _comb(ic)


@icon("Gap Check")
def _(ic):
    ic.patch([(2, 56), (26, 56), (26, 18), (2, 18)], iso=0)
    ic.patch([(34, 56), (58, 56), (58, 18), (34, 18)], iso=0)
    ic.ring((30, 18), 11, EVL, 3.6)
    ic.line([(38, 10), (46, 2)], EVL, W)


# --- Evaluate
@icon("Surface Continuity")
def _(ic):
    ic.patch([(2, 56), (30, 56), (30, 14), (2, 14)], iso=0)
    ic.patch([(30, 56), (62, 56), (62, 14), (30, 14)], iso=0)
    ic.line([(30, 56), (30, 14)], EVL, W + 1)
    for y in (22, 35, 48):
        ic.line([(24, y), (36, y)], EVL, 2.4)


@icon("Curve Continuity")
def _(ic):
    ic.line(bez((4, 50), (14, 30), (22, 30), (32, 32)), FG, W)
    ic.line(bez((32, 32), (42, 34), (50, 34), (60, 14)), CRV, W)
    ic.line([(20, 30), (44, 34)], EVL, 2.4)
    ic.dot((32, 32), 4.5, EVL)


@icon("Highlights", "Zebra stripes")
def _(ic):
    q = PATCH
    ic.fill(q, (60, 60, 60), 200)
    for i in range(5):
        t0, t1 = i / 5, i / 5 + 0.1
        ic.fill([bilin(q, t0, 0), bilin(q, t1, 0), bilin(q, t1 + 0.05, 1), bilin(q, t0 + 0.05, 1)], (245, 245, 245), 255)
    ic.line(list(q) + [q[0]], SRF, 3)


@icon("Contour")
def _(ic):
    ic.patch(PATCH, iso=0, alpha=40)
    ic.poly([(26, 4), (40, 12), (40, 62), (26, 54)], EVL, 2.4, fill=EVL, alpha=45)
    ic.line([bilin(PATCH, 0.5, 0), bilin(PATCH, 0.5, 1)], CRV, W)


@icon("Horizon")
def _(ic):
    ic.ring((34, 36), 22, SRF, 3)
    ic.line(bez((34, 14), (22, 22), (22, 50), (34, 58)), CRV, W)
    ic.arrow((2, 36), (16, 36), EVL, 3.4, 8)


@icon("Dynamic Section")
def _(ic):
    ic.patch(PATCH, iso=0, alpha=40)
    for t in (0.25, 0.5, 0.75):
        ic.line([bilin(PATCH, t, 0), bilin(PATCH, t, 1)], EVL, 3)
    ic.arrow((44, 8), (58, 8), EDT, 3, 7)


@icon("Cross Section Editor")
def _(ic):
    ic.patch(PATCH, iso=0, alpha=40)
    for t in (0.3, 0.7):
        ic.line([bilin(PATCH, t, 0), bilin(PATCH, t, 1)], EVL, 3)
        ic.line([bilin(PATCH, 0, t), bilin(PATCH, 1, t)], EVL, 3)


@icon("Deviation Table")
def _(ic):
    ic.poly([(6, 10), (58, 10), (58, 54), (6, 54)], FG, 3)
    for y in (21, 32, 43):
        ic.line([(6, y), (58, y)], DIM, 2.4)
    ic.line([(26, 10), (26, 54)], DIM, 2.4)
    ic.arrow((56, 26), (32, 37.5), RED, 3.6, 9)


@icon("Edit Comment")
def _(ic):
    q = [(4, 50), (24, 62), (44, 48), (24, 36)]
    ic.patch(q, iso=0, alpha=40)
    ic.poly([(22, 4), (60, 4), (60, 28), (36, 28), (28, 36), (30, 28), (22, 28)], YEL, 3, fill=YEL, alpha=30)
    for y in (11, 17, 23):
        ic.line([(28, y), (54 if y < 23 else 44, y)], FG, 2.4)


@icon("Patch Precision")
def _(ic):
    q = [(4, 46), (26, 60), (60, 40), (36, 24)]
    ic.patch(q, iso=0, alpha=40)
    for t in (0.2, 0.4, 0.6, 0.8):
        ic.line([bilin(q, t, 0), bilin(q, t, 1)], EVL, 2.4)
        ic.line([bilin(q, 0, t), bilin(q, 1, t)], EVL, 2.4)
    ic.arrow((44, 14), (58, 4), EDT, 3, 7)


@icon("Feature Modifier")
def _(ic):
    q = [(2, 24), (12, 30), (24, 22), (14, 16)]               # the flat source reference with the feature on it
    ic.patch(q, iso=0, alpha=40)
    ic.poly([bilin(q, a, b) for a, b in ((0.3, 0.3), (0.7, 0.3), (0.7, 0.7), (0.3, 0.7))], EDT, 2.4, fill=EDT, alpha=60)
    top = bez((30, 44), (40, 30), (52, 30), (62, 40))         # the curved target with the feature placed on it
    low = [(x, y + 16) for x, y in top]
    ic.poly(top + low[::-1], SRF, 2.4, fill=SRF, alpha=40)
    f = [top[i] for i in (12, 28)]
    ic.poly([f[0], f[1], (f[1][0], f[1][1] + 9), (f[0][0], f[0][1] + 9)], EDT, 2.4, fill=EDT, alpha=60)
    ic.arrow((16, 40), (30, 52), FG, 3, 7)


@icon("FDesign")
def _(ic):
    for x, bend, col in ((2, 0, DIM), (34, 9, SRF)):            # a flat reference and its modified one, the same bars on both
        top = bez((x, 40), (x + 9, 40 - bend * 1.8), (x + 18, 40 - bend * 1.8), (x + 27, 40 + bend * 0.4))
        ic.poly(top + [(a, b + 16) for a, b in top[::-1]], col, 2.4, fill=col, alpha=40)
        for i in (6, 17, 28):
            a, b = top[i], top[i + 6]
            ic.poly([a, b, (b[0], b[1] - 15), (a[0], a[1] - 15)], EDT, 2.4, fill=EDT, alpha=80)
    ic.arrow((22, 10), (42, 10), FG, 3, 7)


@icon("Object to Plane")
def _(ic):
    ic.poly([(4, 50), (40, 60), (60, 44), (24, 34)], EVL, 3, fill=EVL, alpha=35)
    c = bez((6, 26), (22, 4), (42, 30), (58, 12))
    ic.line(c, FG)
    for t in (4, 14, 24, 34):
        ic.line([c[t], (c[t][0], c[t][1] + 18)], RED, 2.2)


@icon("Set Visual Surface Orientation", "Set Geometric Surface Orientation")
def _(ic):
    ic.patch([(4, 44), (26, 58), (58, 40), (34, 26)], iso=1)
    ic.arrow((31, 42), (31, 12), EDT, 3.4, 9)
    ic.cursor((44, 40), 0.8)


@icon("Dynamic Measurement")
def _(ic):
    ic.patch([(4, 44), (26, 58), (58, 40), (34, 26)], iso=0, alpha=40)
    ic.line([(14, 44), (46, 36)], EVL, 3)
    ic.dot((14, 44), 4.5, EVL)
    ic.dot((46, 36), 4.5, EVL)
    ic.line([(8, 16), (56, 16)], FG, 2.6)
    ic.line([(8, 10), (8, 22)], FG, 2.6)
    ic.line([(56, 10), (56, 22)], FG, 2.6)


@icon("Angular Deviation")
def _(ic):
    ic.patch([(2, 50), (24, 58), (28, 34), (6, 26)], iso=0)
    ic.patch([(36, 58), (60, 38), (58, 12), (34, 32)], iso=0)
    ic.line([(26, 46), (26, 20)], EVL, 3)
    ic.line([(26, 46), (44, 24)], EVL, 3)
    ic.line(bez((26, 28), (31, 27), (35, 29), (38, 32)), EVL, 2.6)


@icon("Mesh to Surface")
def _(ic):
    q = [(4, 46), (26, 60), (60, 42), (36, 28)]
    ic.patch(q, iso=0, alpha=50)
    ic.mesh([(6, 26), (28, 38), (58, 22), (34, 8)], n=3, alpha=20)
    for p in ((18, 32), (32, 26), (44, 22)):
        ic.line([p, (p[0], p[1] + 14)], RED, 2.2)


@icon("Extend Free")
def _(ic):
    ic.line(bez((6, 50), (16, 20), (30, 30), (38, 22)), CRV, 3)
    ic.line(bez((38, 22), (44, 17), (50, 15), (58, 14)), EDT, 3, dash=(4, 3))
    ic.dot((38, 22), 5, FG)
    ic.line([(30, 58), (58, 58)], FG, 2.4)
    ic.poly([(58, 58), (52, 54), (52, 62)], FG, 1, fill=FG)
    ic.poly([(30, 58), (36, 54), (36, 62)], FG, 1, fill=FG)


@icon("GExtrap")
def _(ic):
    ic.patch([(4, 40), (20, 58), (44, 36), (26, 16)], iso=0, alpha=50)
    ic.poly([(44, 36), (60, 20), (34, 8), (26, 16)], EDT, 2.6, dash=(4, 3))
    ic.line([(26, 16), (44, 36)], YEL, 3.6)
    ic.arrow((38, 30), (52, 17), FG, 3, 7)


def _lattice_box(ic, col=FG, dash=(4, 3), bulge=0):
    f = [(10, 22), (40, 22), (40, 54), (10, 54)]
    b = [(24, 10), (54, 10 - bulge), (54, 42), (24, 42)]
    for q in (f, b):
        ic.poly(q, col, 2.2, dash=dash)
    for p, r in zip(f, b):
        ic.line([p, r], col, 2.2, dash=dash)
    return f, b


def _xf_target(ic, col=SRF, w=4):
    """Transformer Rig: a target surface's section with a modifier curve over it."""
    ic.line(bez((6, 46), (22, 46), (40, 46), (58, 46)), col, w)


@icon("Transformer Rig")
def _(ic):
    ic.line(bez((6, 50), (22, 50), (24, 34), (32, 34)) + bez((32, 34), (40, 34), (42, 50), (58, 50)), SRF, 4)
    ic.line(bez((14, 30), (24, 22), (40, 22), (50, 30)), CRV, 3)
    ic.arrow((32, 42), (32, 12), EDT, 3, 8)
    ic.dot((6, 50), 4.5, RED)
    ic.dot((58, 50), 4.5, RED)


@icon("Add Flexible Targets")
def _(ic):
    ic.line(bez((6, 46), (22, 46), (24, 26), (32, 26)) + bez((32, 26), (40, 26), (42, 46), (58, 46)), SRF, 4)
    ic.line([(48, 8), (48, 24)], EDT, 3)
    ic.line([(40, 16), (56, 16)], EDT, 3)


@icon("Add Rigid Targets")
def _(ic):
    _xf_target(ic)
    ic.poly([(20, 22), (36, 22), (36, 38), (20, 38)], CRV, 3, fill=CRV, alpha=70)
    ic.line([(48, 8), (48, 24)], EDT, 3)
    ic.line([(40, 16), (56, 16)], EDT, 3)


@icon("Add Free Modifiers")
def _(ic):
    _xf_target(ic, DIM, 3)
    ic.line(bez((8, 34), (20, 20), (36, 20), (46, 34)), CRV, 4)
    ic.line([(52, 8), (52, 24)], EDT, 3)
    ic.line([(44, 16), (60, 16)], EDT, 3)


@icon("Add Predefined Modifiers")
def _(ic):
    ic.line(bez((6, 50), (20, 50), (36, 50), (50, 50)), CRV, 3)
    ic.line(bez((6, 50), (20, 26), (36, 26), (50, 50)), CRV, 3, dash=(4, 3))
    ic.arrow((28, 48), (28, 30), EDT, 3, 7)
    ic.line([(52, 8), (52, 24)], EDT, 3)
    ic.line([(44, 16), (60, 16)], EDT, 3)


@icon("Add Constraints")
def _(ic):
    _xf_target(ic)
    for x in (10, 22):
        ic.line([(x, 36), (x, 56)], RED, 3)
    ic.line([(48, 8), (48, 24)], EDT, 3)
    ic.line([(40, 16), (56, 16)], EDT, 3)


@icon("Add Clampers")
def _(ic):
    _xf_target(ic)
    for x in (10, 20, 30):
        ic.dot((x, 46), 4.2, RED)
    ic.dot((44, 46), 4.2, EDT)
    ic.line([(48, 8), (48, 24)], EDT, 3)
    ic.line([(40, 16), (56, 16)], EDT, 3)


@icon("Remove From Rig")
def _(ic):
    _xf_target(ic)
    ic.line(bez((8, 34), (20, 20), (36, 20), (46, 34)), CRV, 3)
    ic.line([(42, 8), (58, 24)], RED, 3)
    ic.line([(58, 8), (42, 24)], RED, 3)


@icon("Revert Transformer Rig")
def _(ic):
    ic.line(bez((6, 40), (22, 40), (24, 24), (32, 24)) + bez((32, 24), (40, 24), (42, 40), (58, 40)), SRF, 4)
    ic.curve_arrow(bez((50, 58), (36, 64), (20, 60), (12, 50)), YEL, 3, 8)


@icon("Commit Transformer Rig")
def _(ic):
    ic.line(bez((6, 40), (22, 40), (24, 24), (32, 24)) + bez((32, 24), (40, 24), (42, 40), (58, 40)), SRF, 4)
    ic.line([(30, 50), (38, 60), (56, 40)], EDT, 4)


@icon("Show Pick Mask")
def _(ic):
    for y, col in ((14, CRV), (32, SRF), (50, DIM)):
        ic.poly([(8, y - 6), (20, y - 6), (20, y + 6), (8, y + 6)], FG, 2.5)
        ic.line(bez((28, y + 4), (36, y - 8), (46, y + 8), (56, y - 4)), col, 4)
    for y in (14, 32):
        ic.line([(10, y), (13, y + 4), (19, y - 5)], EDT, 3)


@icon("Lattice Rig")
def _(ic):
    ic.line(bez((14, 44), (24, 30), (34, 46), (48, 30)), SRF, 4)
    f, b = _lattice_box(ic)
    for p in f + b:
        ic.dot(p, 3.4, EDT)


@icon("Toggle Lattice Engage State")
def _(ic):
    ic.line(bez((14, 44), (24, 30), (34, 46), (48, 30)), SRF, 4)
    _lattice_box(ic, EDT, dash=None)
    ic.dot((54, 10), 5, YEL)


@icon("Split Lattice Edge")
def _(ic):
    f, b = _lattice_box(ic)
    ic.poly([(25, 22), (39, 10), (39, 42), (25, 54)], EDT, 3)


@icon("Delete Lattice Edge")
def _(ic):
    f, b = _lattice_box(ic)
    ic.poly([(25, 22), (39, 10), (39, 42), (25, 54)], RED, 3, dash=(3, 3))
    ic.line([(46, 48), (60, 62)], RED, 3)
    ic.line([(60, 48), (46, 62)], RED, 3)


@icon("Center Lattice Pivot")
def _(ic):
    _lattice_box(ic)
    ic.line([(22, 32), (42, 32)], EDT, 3)
    ic.line([(32, 22), (32, 42)], EDT, 3)
    ic.dot((32, 32), 5, YEL)


@icon("Lattice Clear Selection")
def _(ic):
    f, b = _lattice_box(ic)
    for p in f + b:
        ic.dot(p, 3.4, FG)
    ic.line([(46, 48), (60, 62)], YEL, 3)
    ic.line([(60, 48), (46, 62)], YEL, 3)


@icon("Revert Lattice Rig")
def _(ic):
    _lattice_box(ic)
    ic.curve_arrow(bez((50, 58), (36, 64), (20, 60), (12, 50)), YEL, 3, 8)


@icon("Commit Lattice Rig")
def _(ic):
    _lattice_box(ic)
    ic.line([(30, 44), (40, 56), (60, 30)], EDT, 4)


@icon("Twist Rig")
def _(ic):
    ic.line([(6, 32), (58, 32)], FG, 2.4, dash=(4, 4))
    ic.poly([(8, 20), (24, 20), (24, 44), (8, 44)], SRF, 3, fill=SRF, alpha=60)
    ic.poly([(40, 24), (56, 16), (56, 40), (40, 48)], SRF, 3, fill=SRF, alpha=60)
    ic.curve_arrow(bez((44, 8), (54, 6), (62, 14), (60, 24)), EDT, 3, 8)


@icon("Bend Rig")
def _(ic):
    c = bez((6, 56), (10, 20), (30, 8), (58, 8))
    ic.line(c, EDT, 3)
    for t in (6, 16, 26, 36):
        ic.dot(c[t], 4, SRF)
    ic.line([(6, 60), (58, 60)], FG, 2.4, dash=(4, 4))


@icon("Conform Rig")
def _(ic):
    ic.line(bez((4, 52), (20, 30), (44, 30), (60, 52)), SRF, 4)
    ic.poly([(18, 8), (46, 8), (46, 20), (18, 20)], CRV, 2.6, dash=(3, 3))
    ic.line(bez((18, 37), (26, 33), (38, 33), (46, 37)), CRV, 3)
    ic.line(bez((19, 30), (27, 25), (37, 25), (45, 30)), CRV, 3)
    ic.curve_arrow([(32, 21), (32, 23), (32, 25), (32, 27)], EDT, 2.4, 6)


@icon("Object Editor")
def _(ic):
    ic.line(bez((4, 50), (20, 50), (24, 18), (32, 18)) + bez((32, 18), (40, 18), (44, 50), (60, 50))[1:], CRV, 3.4)
    ic.line([(32, 18), (32, 6)], EDT, 2.4)
    ic.line([(22, 18), (42, 18)], EDT, 2.4)
    ic.dot((32, 18), 5, FG)
    ic.dot((42, 18), 3.5, EDT)
    ic.line([(4, 58), (60, 58)], DIM, 2, dash=(4, 4))


@icon("Visual Clip")
def _(ic):
    ic.patch([(4, 40), (24, 56), (40, 44), (20, 28)], iso=1)
    ic.poly([(36, 6), (54, 18), (54, 58), (36, 46)], EVL, 3, fill=EVL, alpha=45)
    ic.line([(20, 28), (40, 44)], EVL, 4)
    ic.line([(40, 44), (60, 30)], FG, 2.4, dash=(4, 4))


@icon("Set Non Proportional View")
def _(ic):
    ic.line(bez((4, 40), (16, 10), (22, 10), (32, 30)) + bez((32, 30), (42, 50), (48, 50), (60, 20))[1:], CRV, 3.4)
    ic.line([(8, 58), (56, 58)], FG, 2.4)
    ic.line([(8, 54), (8, 62)], FG, 2.4)
    ic.line([(56, 54), (56, 62)], FG, 2.4)
    ic.poly([(18, 6), (46, 6), (46, 52), (18, 52)], EVL, 2.6, fill=EVL, alpha=45)


@icon("Toggle Non Proportional View")
def _(ic):
    ic.line(bez((4, 40), (16, 10), (22, 10), (32, 30)) + bez((32, 30), (42, 50), (48, 50), (60, 20))[1:], CRV, 3.4)
    ic.line([(4, 56), (60, 56)], DIM, 2.4)
    ic.line([(4, 56), (60, 50)], EVL, 2.6)


@icon("Min/Max Curvature")
def _(ic):
    c = bez((4, 50), (14, 4), (30, 60), (60, 30))
    ic.line(c, FG)
    ic.dot(c[9], 5, RED)
    ic.dot(c[34], 5, SRF)


@icon("Mass Properties")
def _(ic):
    ic.poly([(14, 22), (50, 22), (58, 58), (6, 58)], FG, 3.6, fill=FG, alpha=50)
    ic.ring((32, 14), 7, FG, 3.4)
    ic.dot((32, 42), 5, EVL)


@icon("Check Model")
def _(ic):
    ic.patch([(2, 44), (28, 58), (54, 40), (28, 26)], iso=1)
    ic.check((44, 16), 12)


@icon("Surface Checker")
def _(ic):
    ic.patch([(2, 46), (28, 60), (54, 42), (28, 28)], iso=1)
    ic.ring((40, 20), 13, EVL, 4)
    ic.line([(49, 30), (60, 42)], EVL, 5)
    ic.line([(34, 20), (39, 25), (47, 14)], EDT, 4)


@icon("Deviation Map", "Curvature Evaluation")
def _(ic):
    q = PATCH
    cols = [(255, 0, 127), (58, 0, 255), (0, 255, 200), (0, 255, 0), (255, 200, 0), (255, 0, 0)]
    for i, col in enumerate(cols):
        t0, t1 = i / 6, (i + 1) / 6
        ic.fill([bilin(q, t0, 0), bilin(q, t1, 0), bilin(q, t1, 1), bilin(q, t0, 1)], col, 230)
    ic.line(list(q) + [q[0]], FG, 2.6)


@icon("Contact Analysis")
def _(ic):
    q = PATCH
    ic.fill([bilin(q, 0, 0), bilin(q, 0.5, 0), bilin(q, 0.5, 1), bilin(q, 0, 1)], (0, 255, 0), 230)
    ic.fill([bilin(q, 0.5, 0), bilin(q, 1, 0), bilin(q, 1, 1), bilin(q, 0.5, 1)], (112, 128, 160), 230)
    ic.line([bilin(q, 0.5, 0), bilin(q, 0.5, 1)], (255, 0, 0), 3.4)
    ic.line(list(q) + [q[0]], FG, 2.6)
    ic.ring((24, 16), 10, FG, 3.2)


@icon("Draft Angle")
def _(ic):
    ic.fill([(4, 58), (20, 58), (26, 10), (14, 10)], (0, 0, 250), 255)
    ic.fill([(24, 58), (40, 58), (40, 10), (28, 10)], (250, 0, 0), 255)
    ic.fill([(44, 58), (60, 58), (52, 10), (42, 10)], (0, 250, 0), 255)
    ic.arrow((56, 40), (56, 2), FG, 2.6, 7)


@icon("Isophotes")
def _(ic):
    q = PATCH
    ic.fill(q, FG, 235)
    for t in (0.22, 0.45, 0.68):
        pts = [bilin(q, u / 20, t + 0.12 * math.sin(math.pi * u / 20)) for u in range(21)]
        ic.line(pts, (30, 30, 30), 2.4)
    ic.line(list(q) + [q[0]], SRF, 3)


@icon("Iso Angle")
def _(ic):
    q = PATCH
    ic.fill(q, (20, 20, 20), 255)
    for t, col in ((0.2, (250, 0, 0)), (0.35, (250, 200, 0)), (0.5, (0, 220, 0)), (0.65, (0, 90, 255)),
                   (0.8, (150, 0, 255))):
        pts = [bilin(q, u / 20, t + 0.06 * math.sin(math.pi * u / 20)) for u in range(21)]
        ic.line(pts, col, 3.2)
    ic.line(list(q) + [q[0]], SRF, 3)


@icon("Light Tunnel")
def _(ic):
    # a dark patch with the tunnel's long lights reflected as bands along it
    q = PATCH
    ic.fill(q, (20, 20, 20), 255)
    for t in (0.18, 0.42, 0.66, 0.9):                  # long lights, reflected as long bands
        pts = [bilin(q, u / 20, t + 0.05 * math.sin(math.pi * u / 20)) for u in range(21)]
        ic.line(pts, (255, 250, 225), 3.5)
    ic.line(list(q) + [q[0]], SRF, 3)


@icon("User Defined Texture")
def _(ic):
    # a patch with a coloured grid texture reflected on it
    q = PATCH
    ic.fill(q, (40, 40, 40), 255)
    cols = [(230, 60, 60), (60, 160, 230), (240, 200, 40), (90, 200, 90)]
    for i in range(4):
        for j in range(4):
            if (i + j) % 2 == 0:
                ic.fill([bilin(q, i / 4, j / 4), bilin(q, (i + 1) / 4, j / 4), bilin(q, (i + 1) / 4, (j + 1) / 4),
                         bilin(q, i / 4, (j + 1) / 4)], cols[(i + 2 * j) % 4], 255)
    ic.line(list(q) + [q[0]], SRF, 3)


@icon("Subdiv")
def _(ic):
    # a rounded box (a subdivision object) inside its square cage
    q = [(10, 54), (54, 54), (54, 10), (10, 10)]
    ic.line(q + [q[0]], (150, 150, 150), 2)
    pts = [(32 + 18 * abs(math.cos(2 * math.pi * t / 40)) ** 0.6 * (1 if math.cos(2 * math.pi * t / 40) >= 0 else -1),
            32 + 18 * abs(math.sin(2 * math.pi * t / 40)) ** 0.6 * (1 if math.sin(2 * math.pi * t / 40) >= 0 else -1))
           for t in range(41)]
    ic.fill(pts, (90, 170, 220), 255)
    ic.line(pts, (40, 90, 140), 2.5)


@icon("Subdiv Edge Loop")
def _(ic):
    # a cage grid with one edge loop highlighted
    q = [(8, 54), (56, 54), (56, 10), (8, 10)]
    for t in (0, 1 / 3, 2 / 3, 1):
        ic.line([bilin(q, t, 0), bilin(q, t, 1)], (150, 150, 150), 2)
        ic.line([bilin(q, 0, t), bilin(q, 1, t)], (150, 150, 150), 2)
    ic.line([bilin(q, 0, 1 / 3), bilin(q, 1, 1 / 3)], (255, 200, 40), 4)


@icon("Subdiv Loop From Edge")
def _(ic):
    # one picked edge grown into its loop
    q = [(8, 54), (56, 54), (56, 10), (8, 10)]
    for t in (0, 1 / 3, 2 / 3, 1):
        ic.line([bilin(q, t, 0), bilin(q, t, 1)], (150, 150, 150), 2)
        ic.line([bilin(q, 0, t), bilin(q, 1, t)], (150, 150, 150), 2)
    ic.line([bilin(q, 0, 2 / 3), bilin(q, 1, 2 / 3)], (255, 200, 40), 2.5)
    ic.line([bilin(q, 1 / 3, 2 / 3), bilin(q, 2 / 3, 2 / 3)], (255, 120, 20), 5)


@icon("Box Mode")
def _(ic):
    # a control cage shaded flat grey
    q = [(8, 54), (56, 54), (56, 10), (8, 10)]
    ic.fill(q, (117, 117, 117), 255)
    for t in (1 / 3, 2 / 3):
        ic.line([bilin(q, t, 0), bilin(q, t, 1)], (40, 40, 40), 2)
        ic.line([bilin(q, 0, t), bilin(q, 1, t)], (40, 40, 40), 2)
    ic.line(list(q) + [q[0]], (40, 40, 40), 3)


@icon("Show Orientation")
def _(ic):
    q = PATCH
    mid = [bilin(q, 0.5, 0), bilin(q, 0.5, 1)]
    ic.fill([q[0], mid[0], mid[1], q[3]], (200, 200, 205), 255)
    ic.fill([mid[0], q[1], q[2], mid[1]], (190, 60, 60), 255)
    ic.line(list(q) + [q[0]], SRF, 3)
    c = bilin(q, 0.25, 0.5)
    ic.arrow(c, (c[0], c[1] - 18), FG, 3, 8)


@icon("Random Color")
def _(ic):
    for (x, y), col in zip(((6, 8), (32, 8), (6, 34), (32, 34)), ((230, 70, 60), (90, 200, 80), (240, 190, 50), (80, 130, 240))):
        ic.fill([(x, y), (x + 24, y), (x + 24, y + 22), (x, y + 22)], col, 255)


@icon("Clay w/ AO")
def _(ic):
    q = PATCH
    ic.fill(q, (160, 120, 92), 255)
    for t in (0.15, 0.3):
        ic.line([bilin(q, u / 20, 1.0 - t * 0.5) for u in range(21)], (95, 70, 52), 3.0)
    ic.line(list(q) + [q[0]], (120, 90, 70), 3)


def _shader_ball(ic, c, r, col):
    ic.fill(arcpts(c, r, 0, 360), col, 255)
    ic.line(arcpts((c[0], c[1]), r * 0.62, 105, 165), (255, 255, 255), max(r * 0.2, 2))


@icon("Shader Library")
def _(ic):
    for c, col in zip(((17, 17), (47, 17), (17, 47), (47, 47)), ((205, 60, 55), (190, 195, 200), (60, 120, 220), (60, 62, 68))):
        _shader_ball(ic, c, 12.5, col)


@icon("Apply Shaders")
def _(ic):
    ic.patch([(4, 36), (26, 58), (60, 44), (36, 26)], iso=1)
    ic.line([(40, 34), (54, 8)], YEL, 6)
    _shader_ball(ic, (24, 18), 13, (205, 60, 55))


@icon("Shader Editor")
def _(ic):
    ic.line(bez((26, 20), (38, 20), (34, 44), (42, 44)), YEL, 3)
    ic.poly([(4, 8), (27, 8), (27, 32), (4, 32)], FG, 3, fill=DIM, alpha=60)
    _shader_ball(ic, (48, 44), 13, (60, 120, 220))


@icon("Default Shader")
def _(ic):
    _shader_ball(ic, (32, 30), 20, (140, 152, 168))
    ic.line([(12, 58), (52, 58)], DIM, 3, dash=(5, 4))


@icon("Variants")
def _(ic):
    ic.line([(8, 32), (22, 32), (38, 12), (58, 12)], YEL, W)          # one way is on
    for y in (32, 52):
        ic.line([(38, y), (58, y)], DIM, W)
    ic.line([(22, 32), (38, 52)], DIM, 3, dash=(5, 4))
    ic.ring((22, 32), 5, FG, W)


@icon("Curvature combs")
def _(ic):
    _comb(ic)


# --- group (tab) icons
@icon("tab_pick")
def _(ic):
    ic.cursor((18, 10), 2.2)


@icon("tab_transform")
def _(ic):
    ICONS["Move"](ic)


@icon("tab_curves")
def _(ic):
    cv_curve(ic)


@icon("tab_keypoint")
def _(ic):
    ICONS["Line-arc"](ic)


@icon("tab_blend_curve")
def _(ic):
    ICONS["Blend Curve Create"](ic)


@icon("tab_curve_edit")
def _(ic):
    ICONS["Stretch"](ic)


@icon("tab_object_edit")
def _(ic):
    ICONS["Align"](ic)


@icon("tab_surfaces")
def _(ic):
    ICONS["Skin"](ic)


@icon("tab_surface_edit")
def _(ic):
    ICONS["Trim Surface"](ic)


@icon("tab_subdivision")
def _(ic):
    ICONS["Subdiv"](ic)


@icon("tab_mesh")
def _(ic):
    ic.mesh([(4, 60), (60, 60), (60, 4), (4, 4)], FG, 3)


@icon("tab_construction")
def _(ic):
    ICONS["Plane"](ic)


@icon("tab_locators")
def _(ic):
    ICONS["Distance"](ic)


@icon("tab_evaluate")
def _(ic):
    ICONS["Highlights"](ic)


@icon("tab_qcheck")
def _(ic):
    ic.ring((32, 32), 24, FG, 5)
    ic.line([(20, 33), (29, 42), (45, 22)], FG, 7)


@icon("Unify Object Normals")
def _(ic):
    ic.patch([(6, 44), (38, 52), (38, 26), (6, 18)], iso=0)
    ic.patch([(38, 52), (56, 40), (56, 16), (38, 26)], iso=0)
    ic.arrow((20, 34), (6, 6), EDT, 3.4, 8)
    ic.arrow((47, 34), (62, 56), EDT, 3.4, 8)
    ic.arrow((26, 47), (24, 63), EDT, 3.4, 8)


def _car(ic, c=FG, w=4):
    """A car's front half from the side."""
    ic.line([(3, 16), (3, 30), (8, 37), (34, 43), (50, 60), (62, 60)], c, w)
    ic.line([(3, 16), (9, 16)], c, w)
    ic.ring((20, 14), 9, c, w)
    ic.line([(32, 14), (62, 14)], c, w)


@icon("tab_design_helper")
def _(ic):
    _car(ic)
    ic.line([(3, 60), (30, 30)], EDT, 5)


@icon("Car Setup")
def _(ic):
    _car(ic)
    ic.line([(1, 3), (63, 3)], EDT, 4)
    ic.arrow((30, 54), (6, 54), EDT, 4, 10)


@icon("Bonnet Side Line")
def _(ic):
    # the front of a car seen from ahead, the edge at 45 degrees on its side
    ic.line([(4, 10), (12, 34), (26, 40), (60, 40)], FG, 5)
    ic.line([(2, 24), (28, 50)], EDT, 5)
    ic.line([(2, 32), (22, 58)], CRV, 3)


@icon("Pedestrian Lines")
def _(ic):
    _car(ic)
    ic.line([(4, 24), (4, 62)], EDT, 3)
    for p in ((3, 24), (7, 36), (33, 43)):
        ic.ring(p, 4, EDT, 4)


@icon("Pendulum Test")
def _(ic):
    # the impactor on its arm in front of a bumper
    ic.line([(14, 62), (20, 40)], CRV, 3)
    ic.line([(16, 6), (16, 42)], EDT, 6)
    ic.line([(17, 14), (28, 18), (28, 26), (17, 30)], EDT, 5)
    ic.line([(62, 8), (38, 10), (34, 22), (38, 34), (62, 50)], FG, 5)


@icon("Lamp Visibility")
def _(ic):
    # a lamp and the angles it is seen from
    ic.ring((14, 30), 9, FG, 5)
    ic.line([(26, 36), (58, 58)], EDT, 4)
    ic.line([(26, 24), (58, 6)], EDT, 4)
    ic.line([(58, 58), (62, 44), (62, 20), (58, 6)], EDT, 4)


@icon("Radar Area")
def _(ic):
    # a sensor behind a leaning skin, its beam
    ic.line([(26, 4), (30, 30), (44, 60)], FG, 5)
    ic.line([(8, 26), (8, 38)], EDT, 7)
    ic.line([(13, 36), (56, 52)], EDT, 3)
    ic.line([(13, 28), (56, 12)], EDT, 3)


@icon("Create Helper Curves")
def _(ic):
    ic.line([(4, 10), (10, 34), (28, 46), (60, 50)], FG, 5)
    ic.line([(44, 6), (44, 30)], EDT, 5)
    ic.line([(32, 18), (56, 18)], EDT, 5)


@icon("Remove Helpers")
def _(ic):
    ic.line([(4, 10), (10, 34), (28, 46), (60, 50)], FG, 5)
    ic.line([(32, 6), (56, 30)], RED, 5)
    ic.line([(32, 30), (56, 6)], RED, 5)


@icon("tab_settings")
def _(ic):
    c = (32, 32)
    for k in range(8):
        a = math.radians(k * 45)
        ic.line([(c[0] + 14 * math.cos(a), c[1] + 14 * math.sin(a)), (c[0] + 26 * math.cos(a), c[1] + 26 * math.sin(a))], FG, 8)
    ic.ring(c, 15, FG, 6)
    ic.ring(c, 5, FG, 3)


def main():
    os.makedirs(OUT, exist_ok=True)
    want = set(sys.argv[1:])
    for name, fn in ICONS.items():
        if want and name not in want:
            continue
        ic = Icon()
        fn(ic)
        ic.save(name)
    print(len(ICONS), "icons ->", os.path.normpath(OUT))


if __name__ == "__main__":
    main()
