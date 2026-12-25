# SPDX-License-Identifier: GPL-3.0-or-later
"""History Visualizer's node graph as Alias shows it: nodes joined by lines, to pan, zoom and rearrange, in a small window drawn
over a 3D view (the popup of menutools.py stays; it draws the same graph as columns). The graph, Filter, Settings and presets are
in histviz.py.

From Alias' help (2021, 2022, 2027; Windows > Information > History Visualizer) and its window (alias_check/HISTORY_VISUALIZER_2027.md):
  zoom: Shift+Alt + right drag (right or up: in) or the mouse wheel; the magnifier: a rectangle dragged over an area;
  pan: Shift+Alt + middle drag; with Pan With MMB the middle button alone;
  a node is dragged; Ctrl+drag on a tool node takes its connected nodes along; dragged towards the node directly above it, a green
  spacer appears and the node is aligned with that one on release;
  click: an input node picks the input geometry, a tool node the object it made; Shift+click: also the connected nodes; a drag beside
  the nodes: a box; Alt+click: the view looks at the object; double-click on a tool node: Query Edit; the caret below it collapses it;
  a click on an input's row picks that connection (green); the right button: Replace, Revert, the presets;
  Fit Window, Reset (the default node layout; in the menu also without the filters), View Options (zoom to the filtered nodes, Node Tree
  Transparency: how far the others are dimmed), Hide Window on Replace.
Defaults and colours from Alias' DefaultPrefs.json (historyviz_*, HISTORYVIZ_*_COLOR).
Not compared with Alias: distances and sizes, the default layout (each history on its own, one below the other), how near the green
spacer appears, Node Tree Transparency 0.4 read as 60 % opaque, Ctrl+click (adds a node, as Surfcore's picks). A window over the view and
not one of its own: another tool from the palette or a marking menu ends it (one tool at a time); positions and zoom are kept for the
session. Not built: several connections replaced at once (Replace Multiple).

`Board` holds the window, the layout, the hit tests, the drawing (`picture`: shapes in pixels, cut off at the window) and what an event does
(`event`); it knows nothing of Blender. The operator below only passes events in and carries out the answers.
"""
import math
import time

import bpy
from bpy.app.handlers import persistent

TITLE = "History Visualizer"
HEAD, ROW, CARET, PAD = 24.0, 18.0, 13.0, 9.0         # a node's title, a row, the caret's strip, the space beside texts
COL_GAP, NODE_GAP, TREE_GAP = 80.0, 18.0, 44.0         # between columns, nodes and separate histories
MIN_W, MAX_W = 90.0, 260.0
BAR, FONT = 24.0, 12.0
ZOOM_MIN, ZOOM_MAX = 0.05, 4.0
ALIGN_X, ALIGN_Y = 40.0, 40.0                          # the green spacer appears this near below another node
CLICK_PX = 4.0
MIN_SIZE = (320.0, 200.0)

_c = lambda r, g, b: (r / 255.0, g / 255.0, b / 255.0)
COMMAND, DEPENDENCY, NODE_TEXT = _c(187, 187, 187), _c(255, 255, 255), _c(0, 0, 0)
ERROR, EXPANDER, GRID = _c(251, 181, 73), _c(102, 102, 102), _c(51, 51, 51)
HIGHLIGHT, BORDER_HIGHLIGHT = _c(192, 229, 245), _c(106, 192, 231)
PORT, PORT_ACTIVE = _c(204, 204, 204), _c(36, 179, 83)
WIRE, WIRE_SELECTED, TEXT, BOX_LINE = _c(128, 128, 128), _c(238, 238, 238), _c(255, 255, 255), _c(204, 204, 204)
BACK, BAR_BACK, BUTTON, BUTTON_ON = _c(64, 64, 64), _c(40, 40, 40), _c(72, 72, 72), _c(74, 116, 160)      # (Surfcore's own)

BUTTONS = [("SUSPEND", "Suspend"), ("DELETE", "Delete"), ("ALL", "All"), ("PICKED", "Picked"), ("LAYER", "By Layer"),
           ("SEARCH", "Search"), ("FILTER", "Filter"), ("SETTINGS", "Settings"), ("MORE", "More"), ("ZOOM", "Zoom"),
           ("FIT", "Fit Window"), ("RESET", "Reset")]


def _width(text, size):
    """A text's width when nobody measures it (checks without a font)."""
    return 0.55 * size * len(text)


# --------------------------------------------------------------------------- the layout (graph units, y up)

def trees(nodes):
    """The nodes in groups that hang together, each in the order given."""
    up = {n["key"]: n["key"] for n in nodes}

    def top(k):
        while up[k] != k:
            up[k] = up[up[k]]
            k = up[k]
        return k
    for n in nodes:
        for i in n["inputs"]:
            if i in up:
                up[top(i)] = top(n["key"])
    out = {}
    for n in nodes:
        out.setdefault(top(n["key"]), []).append(n)
    return list(out.values())


def box_of(node, folded, measure=_width):
    """A node's box at (0, 0): x, y its upper left corner, w, h; rows [(input key or None, text)]."""
    rows = []
    if node["kind"] == "TOOL":
        names = node.get("input_labels") or {}
        rows = [(None, "Multiple connections")] if folded and len(node["inputs"]) > 1 else \
            [(k, names.get(k, k)) for k in node["inputs"]]
    elif node["kind"] == "OUTPUTS":
        rows = [(None, n) for n in node["names"]]
    caret = node["kind"] == "TOOL" and len(node["inputs"]) > 1
    w = max([measure(node["label"], FONT)] + [measure(t, FONT) for _k, t in rows]) + 2 * PAD + 6
    return {"key": node["key"], "node": node, "x": 0.0, "y": 0.0, "w": min(max(w, MIN_W), MAX_W), "folded": folded and caret,
            "h": HEAD + ROW * len(rows) + (CARET if caret else 0.0), "rows": rows, "caret": caret}


def place(cols, folded=(), moved=None, measure=_width):
    """The default layout {key: box}: histvis' columns left to right, each history that hangs together on its own, one below the other, a
    column's nodes in the order of what they are linked to. `folded`: keys of collapsed nodes; `moved` {key: (x, y)}: nodes dragged."""
    column = {n["key"]: i for i, c in enumerate(cols) for n in c}
    nodes = [n for c in cols for n in c]
    boxes = {n["key"]: box_of(n, n["key"] in folded, measure) for n in nodes}
    x, at = 0.0, []
    for c in cols:
        at.append(x)
        x += max([boxes[n["key"]]["w"] for n in c], default=0.0) + COL_GAP
    top = 0.0
    for tree in trees(nodes):
        mid, stacks = {}, {}
        for n in tree:
            stacks.setdefault(column[n["key"]], []).append(n["key"])
        tall = {i: sum(boxes[k]["h"] for k in ks) + NODE_GAP * (len(ks) - 1) for i, ks in stacks.items()}
        height = max(tall.values())
        for i in sorted(stacks):
            def order(k):
                near = [mid[j] for j in boxes[k]["node"]["inputs"] if j in mid]
                return -sum(near) / len(near) if near else -1e300
            y = top - (height - tall[i]) / 2
            for k in sorted(stacks[i], key=order) if i else stacks[i]:
                b = boxes[k]
                b["x"], b["y"] = at[i], y
                mid[k] = y - b["h"] / 2
                y -= b["h"] + NODE_GAP
        top -= height + TREE_GAP
    for k, p in (moved or {}).items():
        if k in boxes:
            boxes[k]["x"], boxes[k]["y"] = p
    return boxes


def port_in(box, source):
    """Where the line from the node `source` ends on `box`."""
    y = box["y"] - HEAD / 2
    for i, (k, _t) in enumerate(box["rows"]):
        if box["node"]["kind"] == "TOOL" and (k == source or k is None):
            y = box["y"] - HEAD - ROW * (i + 0.5)
            break
    return box["x"], y


def port_out(box):
    return box["x"] + box["w"], box["y"] - HEAD / 2


def wires(boxes):
    """[(from key, to key, start, end)]: the lines between the nodes; a collapsed node's inputs end on its one row."""
    return [(i, k, port_out(boxes[i]), port_in(b, i)) for k, b in boxes.items() for i in b["node"]["inputs"] if i in boxes]


def bend(a, b, n=16):
    """The curved line from a to b (a cubic Bezier leaving and arriving level): n + 1 points."""
    d = max(abs(b[0] - a[0]) / 2, 30.0)
    out = []
    for i in range(n + 1):
        t = i / n
        c = ((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3)
        out.append((c[0] * a[0] + c[1] * (a[0] + d) + c[2] * (b[0] - d) + c[3] * b[0], (c[0] + c[1]) * a[1] + (c[2] + c[3]) * b[1]))
    return out


def around(boxes, key):
    """The keys of the nodes linked to `key` (one step both ways)."""
    out = {k for k, b in boxes.items() if key in b["node"]["inputs"]}
    return out | {i for i in boxes[key]["node"]["inputs"] if i in boxes} if key in boxes else set()


def above(boxes, key, skip=()):
    """The node directly above `key` that it would be aligned with (the nearest one within the spacer's reach), or None."""
    b, best = boxes[key], None
    for k, o in boxes.items():
        gap = o["y"] - o["h"] - b["y"]
        if k == key or k in skip or abs(o["x"] - b["x"]) > ALIGN_X or not -NODE_GAP <= gap <= ALIGN_Y:
            continue
        if best is None or gap < best[0]:
            best = (gap, k)
    return best[1] if best else None


def cut_line(p, q, r):
    """The part of the line p q inside the rectangle r (x0, y0, x1, y1), or None (Liang and Barsky)."""
    t0, t1, d = 0.0, 1.0, (q[0] - p[0], q[1] - p[1])
    for i in (0, 1):
        for s, lim in ((-1.0, p[i] - r[i]), (1.0, r[i + 2] - p[i])):
            v = s * d[i]
            if v == 0.0:
                if lim < 0:
                    return None
            elif v < 0:
                t0 = max(t0, lim / v)
            else:
                t1 = min(t1, lim / v)
    if t0 > t1:
        return None
    return (p[0] + t0 * d[0], p[1] + t0 * d[1]), (p[0] + t1 * d[0], p[1] + t1 * d[1])


# --------------------------------------------------------------------------- the window

class Board:
    """The graph's window in a region (pixels from its lower left corner)."""

    def __init__(self, measure=_width, ui=1.0):
        self.measure, self.ui = measure, ui
        self.rect = None                               # [x, y, w, h]
        self.view = [0.0, 0.0, ui]                     # the graph point at the canvas' lower left corner, pixels per unit
        self.cols, self.boxes, self.moved = [], {}, {}
        self.keep, self.folded, self.sel, self.ports = set(), set(), set(), set()
        self.errors, self.suspended = set(), set()
        self.show, self.note, self.all_suspended = "ALL", "", False
        self.pan_mmb, self.opaque = False, 0.6
        self.search, self.searching, self.typing = "", False, False
        self.magnifier, self.drag, self.mouse, self.last = False, None, (0.0, 0.0), (None, -1e9)
        self._bar = None                               # (what the bar was laid out for, the bar)

    # ------------------------------------------------ places

    def fit_in(self, free):
        """Keep the window inside `free` (x, y, w, h: the part of the region without the sidebar and toolbar); the first time it takes
        the lower half of it."""
        x, y, w, h = free
        if self.rect is None:
            self.rect = [x + 0.02 * w, y + 0.03 * h, 0.96 * w, 0.5 * h]
        r = self.rect
        r[2] = min(max(r[2], MIN_SIZE[0] * self.ui), w)
        r[3] = min(max(r[3], MIN_SIZE[1] * self.ui), h)
        r[0], r[1] = min(max(r[0], x), x + w - r[2]), min(max(r[1], y), y + h - r[3])

    def inside(self, m):
        r = self.rect
        return r is not None and r[0] <= m[0] < r[0] + r[2] and r[1] <= m[1] < r[1] + r[3]

    def bar(self):
        """The title's rectangle, [(id, label, rectangle)] of the icon bar (in as many rows as it takes) and the canvas: (x0, y0, x1, y1)."""
        stand = (*self.rect, self.ui, self.search, self.searching)
        if self._bar is not None and self._bar[0] == stand:
            return self._bar[1]
        x, y, w, h = self.rect
        b, u = BAR * self.ui, self.ui
        title = (x, y + h - b, x + w, y + h)
        row, at, out = y + h - 2 * b, x + 4 * u, []
        for idn, label in BUTTONS:
            bw = self.measure(label, FONT * u) + 14 * u
            if at + bw > x + w - 4 * u and at > x + 5 * u:
                row, at = row - b, x + 4 * u
            out.append((idn, label, (at, row + 2 * u, at + bw, row + b - 2 * u)))
            at += bw + 3 * u
        if self.searching:
            row -= b
            out.append(("FIELD", self.search, (x + 4 * u, row + 2 * u, x + w - 4 * u, row + b - 2 * u)))
        self._bar = (stand, (title, out, (x, y, x + w, max(row, y + 1))))
        return self._bar[1]

    def canvas(self):
        return self.bar()[2]

    def to_px(self, p):
        c = self.canvas()
        return c[0] + (p[0] - self.view[0]) * self.view[2], c[1] + (p[1] - self.view[1]) * self.view[2]

    def to_graph(self, m):
        c = self.canvas()
        return self.view[0] + (m[0] - c[0]) / self.view[2], self.view[1] + (m[1] - c[1]) / self.view[2]

    # ------------------------------------------------ view

    def pan(self, dx, dy):
        self.view[0] -= dx / self.view[2]
        self.view[1] -= dy / self.view[2]

    def zoom(self, factor, m):
        """Zoom about the pixel m: what lies under it stays there."""
        g, c = self.to_graph(m), self.canvas()
        z = self.view[2] = min(max(self.view[2] * factor, ZOOM_MIN * self.ui), ZOOM_MAX * self.ui)
        self.view[0], self.view[1] = g[0] - (m[0] - c[0]) / z, g[1] - (m[1] - c[1]) / z

    def look(self, x0, y0, x1, y1, most=ZOOM_MAX):
        """Show this part of the graph in the middle of the canvas, as large as it fits."""
        c = self.canvas()
        W, H = max(c[2] - c[0], 1.0), max(c[3] - c[1], 1.0)
        z = min(W / max(x1 - x0, 1e-6), H / max(y1 - y0, 1e-6))
        z = self.view[2] = min(max(z, ZOOM_MIN * self.ui), most * self.ui)
        self.view[0], self.view[1] = (x0 + x1) / 2 - W / z / 2, (y0 + y1) / 2 - H / z / 2

    def fit(self, keys=None):
        """Fit Window: all nodes (or those of `keys`) visible; never larger than 1.25 times."""
        bb = [b for k, b in self.boxes.items() if not keys or k in keys] or list(self.boxes.values())
        if bb:
            self.look(min(b["x"] for b in bb) - 20, min(b["y"] - b["h"] for b in bb) - 20, max(b["x"] + b["w"] for b in bb) + 20,
                      max(b["y"] for b in bb) + 20, 1.25)

    # ------------------------------------------------ the graph

    def lay_out(self):
        self.boxes = place(self.cols, self.folded, self.moved, self.measure)

    def take(self, cols, keep=None, folded=(), errors=(), suspended=()):
        """Take histviz' columns; keep: the keys that pass the filters (None: all), the others are dimmed."""
        self.cols, self.folded, self.errors, self.suspended = cols, set(folded), set(errors), set(suspended)
        labels = {n["key"]: n["label"] for c in cols for n in c}
        for c in cols:
            for n in c:
                n["input_labels"] = {i: labels.get(i, i) for i in n["inputs"]}
        self.keep = set(labels) if keep is None else set(keep)
        self.lay_out()
        self.sel &= set(self.boxes)
        self.ports = {(k, i) for k, i in self.ports if k in self.boxes and i in self.boxes[k]["node"]["inputs"]}

    def reset(self):
        """Reset: the default node layout."""
        self.moved = {}
        self.lay_out()
        self.fit()

    def names(self, keys):
        """The objects the nodes stand for (a tool node: those it made), each once."""
        return list(dict.fromkeys(n for k in keys if k in self.boxes for n in self.boxes[k]["node"]["names"]))

    def lit(self):
        """The keys of the nodes connected to the picked ones."""
        return {n for k in self.sel for n in around(self.boxes, k)} - self.sel

    # ------------------------------------------------ hit tests

    def hit(self, m):
        """What is at the pixel m: ("CLOSE",), ("SIZE",), ("TITLE",), ("BUTTON", id), ("CARET", key), ("PORT", key, input key),
        ("NODE", key), ("CANVAS",), ("BAR",) or None (outside)."""
        if not self.inside(m):
            return None
        title, buttons, c = self.bar()
        u, within = self.ui, lambda r: r[0] <= m[0] <= r[2] and r[1] <= m[1] <= r[3]
        if within(title):
            return ("CLOSE",) if m[0] > title[2] - BAR * u else ("TITLE",)
        for idn, _label, r in buttons:
            if within(r):
                return ("BUTTON", idn)
        if m[1] >= c[3]:
            return ("BAR",)
        if m[0] > c[2] - 14 * u and m[1] < c[1] + 14 * u:
            return ("SIZE",)
        g = self.to_graph(m)
        for k, b in reversed(list(self.boxes.items())):           # (the last one drawn lies on top)
            down = b["y"] - g[1]
            if not (b["x"] - 5 <= g[0] <= b["x"] + b["w"] + 5 and 0 <= down <= b["h"]):
                continue
            if b["caret"] and down > b["h"] - CARET:
                return ("CARET", k)
            i = int((down - HEAD) // ROW)
            if down > HEAD and b["node"]["kind"] == "TOOL" and i < len(b["rows"]) and b["rows"][i][0] is not None:
                return ("PORT", k, b["rows"][i][0])
            return ("NODE", k)
        return ("CANVAS",)

    # ------------------------------------------------ events

    def event(self, kind, value, m, shift=False, ctrl=False, alt=False, text="", now=0.0, delta=(0.0, 0.0), double=0.35):
        """One event: kind and value as Blender's event type and value, m the mouse in the region's pixels. Returns (used, what to do): a
        list of ("PICK", names, "SET" / "ADD" / "CONNECTED"), ("EDIT", name), ("LOOK", names), ("BUTTON", id), ("FOLD", key), ("MENU",
        key or None, input key or None), ("SEARCH", text), ("CLOSE",)."""
        self.mouse = m
        if self.drag is not None:
            return True, self._dragging(kind, value, m)
        if not self.inside(m) or kind.startswith(("TIMER", "WINDOW")) or kind in {"NONE", "LEFT_SHIFT", "RIGHT_SHIFT", "LEFT_ALT", "RIGHT_ALT",
                                                                                 "LEFT_CTRL", "RIGHT_CTRL", "OSKEY"}:
            return False, []
        down = value in {"PRESS", "DOUBLE_CLICK"}
        if ctrl and (shift or "MOUSE" not in kind):                # marking menus, undo ...: Blender's
            return False, []
        if kind in {"WHEELUPMOUSE", "WHEELDOWNMOUSE"}:
            self.zoom(1.15 if kind == "WHEELUPMOUSE" else 1 / 1.15, m)
        elif kind == "TRACKPADPAN":
            self.pan(*delta)
        elif kind == "TRACKPADZOOM":
            self.zoom(math.exp((delta[0] + delta[1]) / 200.0), m)
        elif down and kind in {"LEFTMOUSE", "MIDDLEMOUSE", "RIGHTMOUSE"}:
            return True, self._press(kind, value, m, shift, ctrl, alt, now, double)
        elif down and "MOUSE" not in kind:
            return True, self._key(kind, text)
        return True, []

    def _key(self, kind, text):
        if self.typing:
            if kind in {"RET", "NUMPAD_ENTER", "ESC", "TAB"}:
                self.typing = False
                return []
            old = self.search
            if kind == "BACK_SPACE":
                self.search = old[:-1]
            elif kind == "DEL":
                self.search = ""
            elif text and text.isprintable():
                self.search = old + text
            return [("SEARCH", self.search)] if self.search != old else []
        if kind == "ESC":
            if self.magnifier:
                self.magnifier = False
                return []
            return [("CLOSE",)]
        return []

    def _press(self, kind, value, m, shift, ctrl, alt, now, double):
        at = self.hit(m)
        what, key = at[0], at[1] if len(at) > 1 else None
        self.typing = at == ("BUTTON", "FIELD")
        start = {"from": m, "last": m, "moved": False, "button": kind}
        on_graph = what in {"CARET", "PORT", "NODE", "CANVAS", "SIZE"}
        if kind == "MIDDLEMOUSE":
            if on_graph and (self.pan_mmb or (shift and alt)):
                self.drag = {**start, "do": "PAN"}
            return []
        if kind == "RIGHTMOUSE":
            if on_graph and shift and alt:
                self.drag = {**start, "do": "ZOOM"}
                return []
            if what not in {"NODE", "PORT", "CARET"}:
                return [("MENU", None, None)] if what == "CANVAS" else []
            out = []
            if key not in self.sel:
                self.sel, out = {key}, [("PICK", self.names([key]), "SET")]
            if what == "PORT":
                self.ports = {(key, at[2])}
            return out + [("MENU", key, at[2] if what == "PORT" else None)]
        if shift and alt and on_graph:                             # (Alias' tumble: nothing to turn here)
            return []
        if what == "CLOSE":
            return [("CLOSE",)]
        if what in {"TITLE", "SIZE"}:
            self.drag = {**start, "do": what, "rect": list(self.rect)}
            return []
        if what == "BUTTON":
            return self._button(key)
        if self.magnifier and on_graph:
            self.drag = {**start, "do": "MAGNIFY"}
            return []
        if what == "CARET":
            return [("FOLD", key)]
        if what == "CANVAS":
            self.drag = {**start, "do": "BOX", "ctrl": ctrl}
        elif what in {"NODE", "PORT"}:
            again, self.last = self.last[0] == key and (value == "DOUBLE_CLICK" or now - self.last[1] < double), (key, now)
            if again and self.boxes[key]["node"]["kind"] == "TOOL" and not (shift or ctrl or alt):
                self.last = (None, -1e9)
                return [("EDIT", self.boxes[key]["node"]["names"][0])]
            keys = {key} | (around(self.boxes, key) if ctrl and self.boxes[key]["node"]["kind"] == "TOOL" else
                            self.sel if key in self.sel and not ctrl else set())
            self.drag = {**start, "do": "NODES", "key": key, "at": {k: (self.boxes[k]["x"], self.boxes[k]["y"]) for k in keys},
                         "port": at[2] if what == "PORT" else None, "shift": shift, "ctrl": ctrl, "alt": alt, "snap": None}
        return []

    def _button(self, idn):
        if idn == "SEARCH":
            self.searching = self.typing = not self.searching
            if not self.searching and self.search:             # closed: nothing is searched for
                self.search = ""
                return [("SEARCH", "")]
        elif idn == "ZOOM":
            self.magnifier = not self.magnifier
        elif idn == "FIT":
            self.fit()
        elif idn == "RESET":
            self.reset()
        elif idn != "FIELD":
            return [("BUTTON", idn)]
        return []

    def _dragging(self, kind, value, m):
        d = self.drag
        if kind in {"MOUSEMOVE", "INBETWEEN_MOUSEMOVE"}:
            if not d["moved"] and math.hypot(m[0] - d["from"][0], m[1] - d["from"][1]) < CLICK_PX * self.ui:
                return []
            d["moved"] = True
            dx, dy = m[0] - d["last"][0], m[1] - d["last"][1]
            d["last"] = m
            self._drag_to(d, m, dx, dy)
        elif kind == "ESC" and value == "PRESS":                  # the drag undone
            for k, p in d.get("at", {}).items():
                if k in self.boxes:
                    self.boxes[k]["x"], self.boxes[k]["y"] = p
            if "rect" in d:
                self.rect = d["rect"]
            self.drag = None
        elif kind == d["button"] and value == "RELEASE":
            self.drag = None
            return self._released(d, m)
        return []

    def _drag_to(self, d, m, dx, dy):
        z, u = self.view[2], self.ui
        tx, ty = m[0] - d["from"][0], m[1] - d["from"][1]
        if d["do"] == "PAN":
            self.pan(dx, dy)
        elif d["do"] == "ZOOM":
            self.zoom(math.exp((dx + dy) / 200.0), d["from"])
        elif d["do"] == "TITLE":
            self.rect[0], self.rect[1] = d["rect"][0] + tx, d["rect"][1] + ty
        elif d["do"] == "SIZE":                                  # (the upper left corner stays, and the graph under it)
            top = self.to_graph((self.rect[0], self.canvas()[3]))
            x, y, w, h = d["rect"]
            nw, nh = max(w + tx, MIN_SIZE[0] * u), max(h - ty, MIN_SIZE[1] * u)
            self.rect = [x, y + h - nh, nw, nh]
            c = self.canvas()
            self.view[0], self.view[1] = top[0], top[1] - (c[3] - c[1]) / z
        elif d["do"] == "NODES":
            for k, p in d["at"].items():
                if k in self.boxes:
                    self.boxes[k]["x"], self.boxes[k]["y"] = p[0] + tx / z, p[1] + ty / z
            d["snap"] = above(self.boxes, d["key"]) if len(d["at"]) == 1 and d["key"] in self.boxes else None

    def _released(self, d, m):
        if d["do"] == "NODES":
            return self._node_released(d)
        if d["do"] in {"BOX", "MAGNIFY"} and d["moved"]:
            a, b = self.to_graph(d["from"]), self.to_graph(m)
            x0, x1, y0, y1 = min(a[0], b[0]), max(a[0], b[0]), min(a[1], b[1]), max(a[1], b[1])
            if d["do"] == "MAGNIFY":
                self.magnifier = False
                self.look(x0, y0, x1, y1)
                return []
            got = {k for k, o in self.boxes.items() if o["x"] < x1 and o["x"] + o["w"] > x0 and o["y"] > y0 and o["y"] - o["h"] < y1}
            if got:
                self.sel = self.sel | got if d["ctrl"] else got
                return [("PICK", self.names(sorted(self.sel)), "SET")]
        elif d["do"] == "BOX":                                   # a click beside the nodes: the picks stay
            self.ports = set()
        return []

    def _node_released(self, d):
        key = d["key"]
        if key not in self.boxes:
            return []
        if d["moved"]:
            if d["snap"] in self.boxes:
                o, b = self.boxes[d["snap"]], self.boxes[key]
                b["x"], b["y"] = o["x"], o["y"] - o["h"] - NODE_GAP
            self.moved.update({k: (self.boxes[k]["x"], self.boxes[k]["y"]) for k in d["at"] if k in self.boxes})
            return []
        self.ports = {(key, d["port"])} if d["port"] is not None else set()
        if d["alt"]:
            self.sel = {key}
            return [("LOOK", self.names([key]))]
        if d["shift"]:
            self.sel = {key} | around(self.boxes, key)
        elif d["ctrl"]:
            self.sel = self.sel ^ {key}
        else:
            self.sel = {key}
        return [("PICK", self.names(sorted(self.sel)), "SET")]

    # ------------------------------------------------ drawing

    def picture(self):
        """What is drawn, back to front, in pixels and cut off at the window: ("rect", x0, y0, x1, y1, colour), ("line", points in pairs,
        colour, width), ("tri", three points, colour), ("text", x, y, text, size, colour, rectangle it is cut off at)."""
        out, u, z = [], self.ui, self.view[2]
        title, buttons, c = self.bar()
        x, y, w, h = self.rect

        def rect(r, rgb, a=1.0, cut=c):
            r = (max(r[0], cut[0]), max(r[1], cut[1]), min(r[2], cut[2]), min(r[3], cut[3]))
            if r[0] < r[2] and r[1] < r[3]:
                out.append(("rect", *r, (*rgb, a)))

        def line(P, rgb, a=1.0, width=1.0, cut=c):
            pairs = [s for s in (cut_line(p, q, cut) for p, q in zip(P, P[1:])) if s is not None]
            if pairs:
                out.append(("line", [p for s in pairs for p in s], (*rgb, a), width))

        def frame(r, rgb, a=1.0, width=1.0, cut=c):
            line([(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3]), (r[0], r[1])], rgb, a, width, cut)

        def tri(P, rgb, a=1.0):
            if all(c[0] <= p[0] <= c[2] and c[1] <= p[1] <= c[3] for p in P):
                out.append(("tri", P, (*rgb, a)))

        def write(px, py, text, size, rgb, a, r, cut=c):
            r = (max(r[0], cut[0]), max(r[1], cut[1]), min(r[2], cut[2]), min(r[3], cut[3]))
            if size >= 4 and r[0] < r[2] and r[1] < r[3]:
                out.append(("text", px, py, text, size, (*rgb, a), r))
        rect(c, BACK, 0.94)
        if 100 * z >= 12:
            g0, g1 = self.to_graph((c[0], c[1])), self.to_graph((c[2], c[3]))
            for i in (0, 1):
                for n in range(math.ceil(g0[i] / 100), math.floor(g1[i] / 100) + 1):
                    p = self.to_px((n * 100, n * 100))[i]
                    line([(p, c[1]), (p, c[3])] if i == 0 else [(c[0], p), (c[2], p)], GRID)
        lit, dim = self.lit(), max(min(self.opaque, 1.0), 0.0)
        lo, hi = self.to_graph((c[0], c[1])), self.to_graph((c[2], c[3]))
        for i, k, a, b in wires(self.boxes):
            d = max(abs(b[0] - a[0]) / 2, 30.0)                    # (how far the line reaches beyond its ends)
            if max(a[0], b[0]) + d < lo[0] or min(a[0], b[0]) - d > hi[0] or max(a[1], b[1]) < lo[1] or min(a[1], b[1]) > hi[1]:
                continue
            on, alpha = i in self.sel or k in self.sel, 1.0 if i in self.keep and k in self.keep else dim
            P = [self.to_px(p) for p in bend(a, b)]
            rgb = PORT_ACTIVE if (k, i) in self.ports else WIRE_SELECTED if on else WIRE
            line(P, rgb, alpha, 2.0 * u if on else 1.4 * u)
            m, q = P[8], P[9]
            n = math.hypot(q[0] - m[0], q[1] - m[1]) or 1.0
            ex, ey, s = (q[0] - m[0]) / n, (q[1] - m[1]) / n, 6 * z
            tri([(m[0] + s * ex, m[1] + s * ey), (m[0] - s * ex - s * ey, m[1] - s * ey + s * ex),
                 (m[0] - s * ex + s * ey, m[1] - s * ey - s * ex)], rgb, alpha)
        for k, b in self.boxes.items():
            self._node(k, b, k in lit, 1.0 if k in self.keep else dim, rect, frame, tri, write)
        d = self.drag
        if d is not None and d["do"] == "NODES" and d["snap"] in self.boxes and d["key"] in self.boxes:      # the green spacer
            o = self.boxes[d["snap"]]
            p, q = self.to_px((o["x"], o["y"] - o["h"] - NODE_GAP + 4)), self.to_px((o["x"] + o["w"], o["y"] - o["h"] - 4))
            rect((*p, *q), PORT_ACTIVE)
        if d is not None and d["do"] in {"BOX", "MAGNIFY"} and d["moved"]:
            a, b = d["from"], d["last"]
            frame((min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])), BOX_LINE, 1.0, 1.5 * u)
        if self.note:
            write(c[0] + 10 * u, c[3] - 20 * u, self.note, FONT * u, TEXT, 1.0, c)
        for i in (1, 2, 3):                                        # the corner that sizes the window
            line([(c[2] - 4 * i * u, c[1]), (c[2], c[1] + 4 * i * u)], BOX_LINE)
        whole = (x, y, x + w, y + h)
        rect((x, c[3], x + w, y + h), BAR_BACK, 1.0, whole)
        write(title[0] + 8 * u, title[1] + 7 * u, TITLE + ("   (Suspend Global)" if self.all_suspended else ""), FONT * u, TEXT, 1.0, title, whole)
        m, s = (title[2] - BAR * u / 2, (title[1] + title[3]) / 2), 5 * u
        for sy in (-s, s):
            line([(m[0] - s, m[1] - sy), (m[0] + s, m[1] + sy)], TEXT, 1.0, 1.6 * u, whole)
        for idn, label, r in buttons:
            on = idn == self.show or (idn == "SEARCH" and self.searching) or (idn == "ZOOM" and self.magnifier)
            rect(r, GRID if idn == "FIELD" else BUTTON_ON if on else BUTTON, 1.0, whole)
            if idn == "FIELD":
                label += "|" if self.typing else ""
            write(r[0] + 7 * u, r[1] + 6 * u, label, FONT * u, TEXT, 1.0, r, whole)
        frame(whole, BOX_LINE, 0.6, 1.0, whole)
        return out

    def _node(self, k, b, lit, alpha, rect, frame, tri, write):
        z, node, tool = self.view[2], b["node"], b["node"]["kind"] == "TOOL"
        x0, y1 = self.to_px((b["x"], b["y"]))
        x1, y0 = self.to_px((b["x"] + b["w"], b["y"] - b["h"]))
        c = self.canvas()
        if x1 + 6 * z < c[0] or x0 - 6 * z > c[2] or y1 < c[1] or y0 > c[3]:
            return
        body = (x0, y0, x1, y1)
        on = k in self.sel
        rect(body, ERROR if k in self.errors else HIGHLIGHT if on or lit else COMMAND if tool else DEPENDENCY, alpha)
        text = lambda row, t, a=1.0: write(x0 + PAD * z, y1 - row, t, FONT * z, NODE_TEXT, alpha * a, (x0, y0, x1 - 3 * z, y1))
        text(16 * z, node["label"] + ("   (suspended)" if k in self.suspended else ""))
        if b["rows"]:
            rect((x0, y1 - (HEAD + 0.5) * z, x1, y1 - (HEAD - 0.5) * z), EXPANDER, alpha)

        def port(px, py, active):
            s = 4 * z
            rect((px - s, py - s, px + s, py + s), PORT_ACTIVE if active else PORT, alpha)
            frame((px - s, py - s, px + s, py + s), EXPANDER, alpha)
        for i, (key, t) in enumerate(b["rows"]):
            text((HEAD + ROW * i + 13) * z, t, 0.8)
            if tool:
                port(x0, y1 - (HEAD + ROW * (i + 0.5)) * z, (k, key) in self.ports)
        if not tool and node["inputs"]:
            port(x0, y1 - HEAD / 2 * z, False)
        port(x1, y1 - HEAD / 2 * z, False)
        if b["caret"]:
            s, mx, my = 4 * z, (x0 + x1) / 2, y0 + CARET / 2 * z
            way = -1 if b["folded"] else 1
            tri([(mx - s, my - way * s / 2), (mx + s, my - way * s / 2), (mx, my + way * s / 2)], EXPANDER, alpha)
        frame(body, BORDER_HIGHLIGHT if on else EXPANDER, alpha, 2.0 if on else 1.0)


# --------------------------------------------------------------------------- Blender: drawing and the running window

def _measure(text, size):
    import blf
    blf.size(0, size)
    return blf.dimensions(0, text)[0]


def render(picture, size):
    """Draw a board's picture in a region of this size (neighbouring shapes of one kind together)."""
    import blf
    import gpu
    from gpu_extras.batch import batch_for_shader
    flat, thick = gpu.shader.from_builtin('SMOOTH_COLOR'), gpu.shader.from_builtin('POLYLINE_SMOOTH_COLOR')
    pend = {"kind": None, "pos": [], "col": []}

    def flush():
        if pend["pos"]:
            if pend["kind"] == "fill":
                batch_for_shader(flat, 'TRIS', {"pos": pend["pos"], "color": pend["col"]}).draw(flat)
            else:
                thick.bind()
                thick.uniform_float("viewportSize", size)
                thick.uniform_float("lineWidth", pend["kind"])
                batch_for_shader(thick, 'LINES', {"pos": pend["pos"], "color": pend["col"]}).draw(thick)
        pend.update(kind=None, pos=[], col=[])

    def add(kind, P, rgba):
        if pend["kind"] != kind:
            flush()
            pend["kind"] = kind
        pend["pos"] += [(float(p[0]), float(p[1]), 0.0) for p in P]
        pend["col"] += [rgba] * len(P)
    gpu.state.blend_set('ALPHA')
    for item in picture:
        if item[0] == "rect":
            _k, x0, y0, x1, y1, rgba = item
            add("fill", [(x0, y0), (x1, y0), (x1, y1), (x0, y0), (x1, y1), (x0, y1)], rgba)
        elif item[0] == "tri":
            add("fill", item[1], item[2])
        elif item[0] == "line":
            add(float(item[3]), item[1], item[2])
        else:
            flush()
            _k, x, y, text, px, rgba, cut = item
            blf.size(0, px)
            blf.color(0, *rgba)
            blf.enable(0, blf.CLIPPING)
            blf.clipping(0, *cut)
            blf.position(0, x, y, 0)
            blf.draw(0, text)
            blf.disable(0, blf.CLIPPING)
            gpu.state.blend_set('ALPHA')
    flush()
    gpu.state.blend_set('NONE')


# board: kept while Blender runs (positions, zoom); region: the pointer of the region it is drawn in; menu: one of its own menus is open
_state = {"running": False, "board": None, "region": 0, "handler": None, "dirty": True, "at": 0.0, "cost": 0.0, "sig": None, "picks": None,
          "menu": False, "status": False, "run": 0}
STATUS = ("History Visualizer:   click a node: pick   Shift+click: with its connected nodes   Ctrl+drag a tool: with them   "
          "double-click a tool: Query Edit   Alt+click: Look At   wheel: zoom   Shift+Alt+middle: pan   right: menu   Esc in it: close")


def running():
    return _state["running"]


def mark(*_args):
    """Something changed: the graph is read again at the next event."""
    _state["dirty"] = True


def refresh(context, board=None):
    """Read the histories into the board: every history of the file is laid out, what Picked, By Layer, Search and Filter leave out is
    dimmed. Zooms to the filtered nodes when what is shown changed (View Options)."""
    from . import histviz as hv
    from .history import suspended
    from .menutools import _picked
    b, s, began = board or _state["board"], hv.settings(context), time.perf_counter()
    roots, ins, outs = hv.roots_of(context, s.show)
    cols = hv.graph(sorted(ins), ins, outs, compress=s.compress_outputs) if ins else []
    nodes = [n for c in cols for n in c]
    keep = hv.filtered(cols, s.filter, s.show_inputs, s.show_outputs, hv.hidden_commands(s), s.errors)
    if s.show != "ALL":
        names = hv.connected(roots, ins, outs) if roots else set()
        keep &= {n["key"] for n in nodes if names & set(n["names"])}
    held = {n["key"] for n in nodes if n["kind"] == "TOOL" and any("sc_suspended" in bpy.data.objects[x] for x in n["names"]
                                                                   if x in bpy.data.objects)}
    there = {o.name for o in bpy.data.objects}
    bad = {n["key"] for n in nodes if n["kind"] == "TOOL" and any(
        str(bpy.data.objects[x].get("sc_report", "")).startswith("History:") or any(i not in there for i in ins.get(x, []))
        for x in n["names"] if x in there)}
    b.show, b.search, b.pan_mmb, b.opaque = s.show, s.filter, s.pan_mmb, 1.0 - s.transparency
    b.searching = b.searching or bool(s.filter)
    b.all_suspended = bool(suspended(context.scene))
    b.take(cols, keep, {n["key"] for n in nodes if hv.is_collapsed(s, n["key"])}, bad, held)
    picks = {o.name for o in _picked(context)}
    outside = picks != _state["picks"]
    if outside:                                                 # picked in the views: their geometry nodes
        b.sel = {n["key"] for n in nodes if n["kind"] != "TOOL" and picks & set(n["names"])}
        _state["picks"] = picks
    b.note = "No construction history in the file" if not cols else "" if keep else \
        {"PICKED": "Pick objects to show their construction history (or All)",
         "LAYER": "No construction history on the current layer"}.get(s.show, "No node passes Search and Filter")
    sig = (s.show, s.filter, s.show_inputs, s.show_outputs, s.hidden_commands, s.errors)
    if b.rect is not None and (_state["sig"] is None or (s.zoom_filtered and (sig != _state["sig"] or (outside and s.show == "PICKED")))):
        b.fit(keep if s.zoom_filtered else None)
    if b.rect is not None:
        _state["sig"] = sig
    _state.update(dirty=False, at=time.perf_counter(), cost=time.perf_counter() - began)
    return b


def free_part(area, region):
    """(x, y, w, h) of the region in its own pixels that no sidebar, toolbar or header lies over."""
    x0, y0, x1, y1 = region.x, region.y, region.x + region.width, region.y + region.height
    for r in area.regions:
        if r.type == 'WINDOW' or r.width <= 1 or r.height <= 1:
            continue
        if r.height > r.width and r.type in {'UI', 'TOOLS'}:
            if r.alignment == 'RIGHT':
                x1 = min(x1, r.x)
            elif r.alignment == 'LEFT':
                x0 = max(x0, r.x + r.width)
        elif r.type in {'HEADER', 'TOOL_HEADER'}:
            if r.alignment == 'BOTTOM':
                y0 = max(y0, r.y + r.height)
            elif r.alignment == 'TOP':
                y1 = min(y1, r.y)
    if x1 - x0 < 100 or y1 - y0 < 100:                          # (hardly anything left: over them)
        return 0, 0, region.width, region.height
    return x0 - region.x, y0 - region.y, x1 - x0, y1 - y0


def _home(window):
    """(area, region) the window is drawn in, or None when that view is gone."""
    for area in window.screen.areas if window is not None else ():
        if area.type == 'VIEW_3D':
            for region in area.regions:
                if region.type == 'WINDOW' and region.as_pointer() == _state["region"]:
                    return area, region
    return None


def covers(region, x, y):
    """The point of the region lies on the window (prompts._viewport_at: the tools treat it as they treat the sidebar)."""
    return _state["running"] and region.as_pointer() == _state["region"] and _state["board"].inside((x, y))


def _under_ui(area, event):
    from .prompts import _UI_REGIONS
    return any(r.type in _UI_REGIONS and r.width > 1 and r.height > 1 and r.x <= event.mouse_x < r.x + r.width
               and r.y <= event.mouse_y < r.y + r.height for r in area.regions)


def _draw():
    region = bpy.context.region
    if _state["running"] and region is not None and region.as_pointer() == _state["region"] and _state["board"].rect is not None:
        render(_state["board"].picture(), (region.width, region.height))


def _redraw(context):
    for win in context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


def act(context, what):
    """Carry out one answer of Board.event (the context is the view's)."""
    from . import histviz as hv
    from .prompts import internal
    s, kind = hv.settings(context), what[0]
    with internal():
        if kind in {"PICK", "LOOK"}:
            from .menutools import _picked, pick_names
            n = pick_names(context, what[1])                    # (no operator: the last tool keeps its options window)
            _state["picks"] = {o.name for o in _picked(context)}
            if n:
                bpy.ops.ed.undo_push(message="Pick")
            if n and kind == "LOOK":
                bpy.ops.surfcore.look_at('INVOKE_DEFAULT')
        elif kind == "EDIT":
            bpy.ops.surfcore.history_edit('INVOKE_DEFAULT', target=what[1])
        elif kind == "FOLD":
            bpy.ops.surfcore.histviz_view(action="TOGGLE", key=what[1])
        elif kind == "SEARCH":
            s.filter = what[1]
        elif kind == "MENU":
            menu(what[1], what[2])
        elif kind == "BUTTON":
            if what[1] in {"ALL", "PICKED", "LAYER"}:
                s.show = what[1]
            elif what[1] == "SUSPEND":
                bpy.ops.surfcore.history_suspend('EXEC_DEFAULT', True, action="SUSPEND")
            elif what[1] == "DELETE":
                _state["menu"] = True                           # (its question is open)
                bpy.ops.surfcore.delete_construction_history('INVOKE_DEFAULT', True)
            else:
                _state["menu"] = True
                bpy.ops.wm.call_menu(name={"FILTER": "SURFCORE_MT_histviz_filter", "SETTINGS": "SURFCORE_MT_histviz_settings",
                                           "MORE": "SURFCORE_MT_histviz_more"}[what[1]])
    mark()


_menu_at = {"tool": "", "input": ""}               # the tool node's object and the connection the right button was pressed on


def menu(key, port):
    b = _state["board"]
    node = b.boxes[key]["node"] if key in b.boxes else None
    tool = node is not None and node["kind"] == "TOOL" and len(node["names"]) == 1
    _menu_at.update(tool=node["names"][0] if tool else "", input=port if tool and port and not port.startswith("outs:") else "")
    _state["menu"] = True
    bpy.ops.wm.call_menu(name="SURFCORE_MT_histviz_node" if node is not None else "SURFCORE_MT_histviz_settings")


def draw_node_menu(lay, tool, port):
    """The right button's menu on a node: Replace (the connection under the mouse, else each input of the tool node), Revert, the presets."""
    from .menutools import dependency_map
    lay.operator_context = 'INVOKE_DEFAULT'
    for i in [port] if port else dependency_map()[0].get(tool, []) if tool else []:
        op = lay.operator("surfcore.history_replace", text=f"Replace {i}")
        op.target, op.old = tool, i
    if tool:
        lay.separator()
        lay.operator("surfcore.query_edit", text="Query Edit")
    lay.operator("surfcore.history_revert", text="Revert")
    lay.separator()
    lay.operator("surfcore.history_preset_create", text="Create New Preset")
    lay.operator("surfcore.history_preset_assign", text="Assign Preset")
    lay.separator()
    lay.operator("surfcore.history_viz_pick", text="Pick Inputs").what = "INPUTS"
    lay.operator("surfcore.history_viz_pick", text="Pick Outputs").what = "OUTPUTS"


def replaced(context):
    """An input was replaced: Hide Window on Replace closes the window."""
    from .histviz import settings
    if _state["running"] and settings(context).hide_on_replace:
        stop()
        _redraw(context)


def view_changed(action):
    """Settings > Fit Window and Reset, for the open window."""
    if _state["running"]:
        _state["board"].fit() if action == "FIT" else _state["board"].reset()
        mark()


def stop():
    from . import prompts
    if _state["handler"] is not None:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(_state["handler"], 'WINDOW')
        except ValueError:
            pass
    if covers in prompts.covered:
        prompts.covered.remove(covers)
    for hs in (bpy.app.handlers.depsgraph_update_post, bpy.app.handlers.undo_post, bpy.app.handlers.redo_post):
        for h in [h for h in hs if h is mark]:
            hs.remove(h)
    if _state["board"] is not None:
        _state["board"].drag = None
    _state.update(running=False, handler=None, region=0, menu=False)


def begin(region, free, ui=1.0):
    """The window on this region: its board (positions and zoom as they were left), handlers and the tools told of it."""
    from . import prompts
    stop()
    if _state["board"] is None:
        _state["board"], _state["sig"] = Board(_measure, ui), None
    _state["board"].fit_in(free)
    _state.update(running=True, region=region.as_pointer(), dirty=True, picks=None, run=_state["run"] + 1,
                  handler=bpy.types.SpaceView3D.draw_handler_add(_draw, (), 'WINDOW', 'POST_PIXEL'))
    prompts.covered.append(covers)
    for hs in (bpy.app.handlers.depsgraph_update_post, bpy.app.handlers.undo_post, bpy.app.handlers.redo_post):
        hs.append(mark)
    return _state["board"]


@persistent
def forget(*_args):
    """Another file: the window closes, its positions go."""
    stop()
    _state.update(board=None, sig=None, picks=None)


class SURFCORE_OT_histviz_graph(bpy.types.Operator):
    """History Visualizer (Alias: Windows): the construction history as a node graph in a window over the view: drag nodes, zoom with
    the wheel, pan with Shift+Alt and the middle button; a node picks its object, a double-click on a tool node opens Query Edit"""
    bl_idname = "surfcore.histviz_graph"
    bl_label = "History Visualizer: Node Graph"
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        from . import prompts
        if _state["running"]:                                   # (again: it closes)
            self._close(context)
            return {'FINISHED'}
        views = [a for a in context.window.screen.areas if a.type == 'VIEW_3D']
        area = context.area if context.area in views else max(views, key=lambda a: a.width * a.height, default=None)
        region = next((r for r in area.regions if r.type == 'WINDOW'), None) if area is not None else None
        if region is None:
            self.report({'INFO'}, "History Visualizer: needs a 3D view")
            return {'CANCELLED'}
        begin(region, free_part(area, region), context.preferences.system.ui_scale)
        refresh(context)
        prompts.running(self, self._other_tool)
        prompts.set_status(context, STATUS)
        _state["status"], self._run = True, _state["run"]
        context.window_manager.modal_handler_add(self)
        _redraw(context)
        return {'RUNNING_MODAL'}

    def _other_tool(self, context):
        """Another tool was started: the window closes; from its own menus (Query Edit, Delete Selected History) it stays."""
        from . import prompts
        if _state["menu"]:
            self._sc_stopped, _state["status"] = False, False
            prompts.running(self, self._other_tool)
            return
        _state["status"] = False
        stop()
        _redraw(context)

    def _close(self, context):
        from .prompts import set_status
        if _state["status"]:
            set_status(context, None)
        _state["status"] = False
        stop()
        _redraw(context)

    def cancel(self, context):
        stop()

    def modal(self, context, event):
        from .prompts import stopped
        if stopped(self) or not _state["running"] or self._run != _state["run"]:      # (closed, or closed and opened again)
            return {'CANCELLED'}
        home = _home(context.window)
        if home is None:                                        # the view was closed
            self._close(context)
            return {'CANCELLED'}
        area, region = home
        b = _state["board"]
        if _state["menu"] and event.type in {'MOUSEMOVE', 'LEFTMOUSE', 'RIGHTMOUSE'}:      # (an open menu keeps the events to itself)
            _state["menu"] = False                                  # closed: what was chosen may have changed anything
            mark()
        if b.drag is None:
            b.fit_in(free_part(area, region))
        m = (event.mouse_x - region.x, event.mouse_y - region.y)
        if b.drag is None and b.inside(m) and _under_ui(area, event):
            return {'PASS_THROUGH'}
        sel = set(b.sel)
        used, todo = b.event(event.type, event.value, m, event.shift, event.ctrl, event.alt, event.unicode, time.perf_counter(),
                             (event.mouse_x - event.mouse_prev_x, event.mouse_y - event.mouse_prev_y),
                             context.preferences.inputs.mouse_double_click_time / 1000.0)
        for what in todo:
            if what[0] == "CLOSE":
                self._close(context)
                return {'FINISHED'}
            with context.temp_override(window=context.window, area=area, region=region):
                try:
                    act(context, what)
                except RuntimeError as e:
                    self.report({'WARNING'}, str(e).strip().splitlines()[-1])
            if not _state["running"]:
                return {'CANCELLED'}
        if b.drag is None and _state["dirty"] and time.perf_counter() - _state["at"] > max(0.2 if not todo else 0.0, 4 * _state["cost"]):
            refresh(context)
            area.tag_redraw()
        if used and (todo or sel != b.sel or b.drag is not None or event.type != 'MOUSEMOVE'):
            area.tag_redraw()
        return {'RUNNING_MODAL'} if used else {'PASS_THROUGH'}


class SURFCORE_MT_histviz_node(bpy.types.Menu):
    """History Visualizer: the right button on a node"""
    bl_label = "History Visualizer"
    bl_idname = "SURFCORE_MT_histviz_node"

    def draw(self, context):
        draw_node_menu(self.layout, _menu_at["tool"], _menu_at["input"])


CLASSES = (SURFCORE_OT_histviz_graph, SURFCORE_MT_histviz_node)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.app.handlers.load_pre.append(forget)


def unregister():
    if forget in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(forget)
    forget()
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
