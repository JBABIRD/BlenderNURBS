# SPDX-FileCopyrightText: 2026 Surfcore contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Curves > Text, after Alias 2027.1 (alias_check/TEXT_2027.md).

"Select a position for the text.": click; "Enter text string:": type, Enter. The outlines of the characters become curves in
a group string_1 with a group per character (char_A ...), the text's baseline starting at the click: in the plane of an
orthographic view, on the construction plane (along X) in a perspective one.

Alias takes the outlines Windows gives for the font at 400 pixels per em (hinted TrueType outlines, GetGlyphOutline), one
pixel being 0.05 mm x the point size (an em of 24 pt is 480 mm), the characters set by their advance widths (no kerning):
- a curved run, from one explicit on-curve point of the font to the next, is one degree 2 curve (`curve`), its knots
  0, 1, 2 ..: the TrueType quadratics;
- a straight run is one degree 5 curve (`line`), a span per line; the line that closes a contour is a curve of its own.
Checked against Alias' CVs: the same to 1e-4 mm. On other systems (and for Blender's own font) the outlines come from Blender's
font reader: not hinted, so up to about a pixel (0.25 % of the em) different."""
import sys

import bpy
import numpy as np
from bpy.props import EnumProperty, FloatProperty, FloatVectorProperty, StringProperty

from .system import command

PPEM = 400                                       # pixels per em the outlines are read at (Alias)
MM_PER_POINT = 20.0                              # the em of a 1 pt text (Alias: 480 mm at 24 pt)
CAP = 0.7158                                     # Blender's font reader: cap height / em (Arial's), to find its em
STYLES = [("BOLD", "Bold", "Alias' default"), ("BOLD_ITALIC", "Bold Italic", ""), ("ITALIC", "Italic", ""),
          ("REGULAR", "Regular", "")]
BUILTIN = "BUILTIN"
_items = []                                      # the Font enum's items (Blender needs them to outlive the callback)


# --------------------------------------------------------------------------- Windows: the hinted outlines, as Alias

def _gdi():
    """(gdi32, its structures) with the argument types set."""
    import ctypes
    from ctypes import wintypes as w

    class Metrics(ctypes.Structure):
        _fields_ = [("bx", w.UINT), ("by", w.UINT), ("ox", w.LONG), ("oy", w.LONG), ("incx", ctypes.c_short),
                    ("incy", ctypes.c_short)]

    class Mat2(ctypes.Structure):
        _fields_ = [(n, ctypes.c_uint32) for n in ("m11", "m12", "m21", "m22")]

    class LogFont(ctypes.Structure):
        _fields_ = [(n, w.LONG) for n in ("height", "width", "escapement", "orientation", "weight")] + \
            [(n, ctypes.c_ubyte) for n in ("italic", "underline", "strikeout", "charset", "outprec", "clipprec", "quality",
                                           "pitch")] + [("face", w.WCHAR * 32)]
    g = ctypes.WinDLL("gdi32")
    g.CreateCompatibleDC.argtypes, g.CreateCompatibleDC.restype = [w.HDC], w.HDC
    g.CreateFontIndirectW.argtypes, g.CreateFontIndirectW.restype = [ctypes.POINTER(LogFont)], w.HFONT
    g.SelectObject.argtypes, g.SelectObject.restype = [w.HDC, w.HGDIOBJ], w.HGDIOBJ
    g.DeleteObject.argtypes = [w.HGDIOBJ]
    g.DeleteDC.argtypes = [w.HDC]
    g.GetGlyphOutlineW.argtypes = [w.HDC, w.UINT, w.UINT, ctypes.POINTER(Metrics), w.DWORD, ctypes.c_void_p,
                                   ctypes.POINTER(Mat2)]
    g.GetGlyphOutlineW.restype = w.DWORD
    return g, Metrics, Mat2, LogFont


def windows_families():
    """The names of the installed TrueType / OpenType families, sorted."""
    import ctypes
    from ctypes import wintypes as w
    g, _m, _a, LogFont = _gdi()
    names = set()
    PROC = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.POINTER(LogFont), ctypes.c_void_p, w.DWORD, w.LPARAM)

    def each(lf, _tm, kind, _lp):
        if kind & 4 and not lf.contents.face.startswith("@"):      # TRUETYPE_FONTTYPE; @: vertical text
            names.add(lf.contents.face)
        return 1
    g.EnumFontFamiliesExW.argtypes = [w.HDC, ctypes.POINTER(LogFont), PROC, w.LPARAM, w.DWORD]
    dc = g.CreateCompatibleDC(None)
    lf = LogFont()
    lf.charset = 1                                                 # DEFAULT_CHARSET: every font
    g.EnumFontFamiliesExW(dc, ctypes.byref(lf), PROC(each), 0, 0)
    g.DeleteDC(dc)
    return sorted(names, key=str.lower)


def windows_glyphs(text, family, style):
    """[(advance, contours)] per character, in pixels at 400 per em. A contour: (start point, runs), a run:
    (True for straight, points after the run's start)."""
    import ctypes
    import struct
    g, Metrics, Mat2, LogFont = _gdi()
    lf = LogFont()
    lf.height, lf.weight, lf.italic, lf.charset, lf.face = -PPEM, 700 if "BOLD" in style else 400, "ITALIC" in style, 1, family[:31]
    dc = g.CreateCompatibleDC(None)
    font = g.CreateFontIndirectW(ctypes.byref(lf))
    old = g.SelectObject(dc, font)
    unit = Mat2(0x10000, 0, 0, 0x10000)
    out = []
    try:
        for ch in text:
            m = Metrics()
            code = ord(ch) if ord(ch) < 0x10000 else 0xFFFD
            n = g.GetGlyphOutlineW(dc, code, 2, ctypes.byref(m), 0, None, ctypes.byref(unit))      # GGO_NATIVE
            contours = []
            if n not in (0, 0xFFFFFFFF):
                buf = ctypes.create_string_buffer(n)
                g.GetGlyphOutlineW(dc, code, 2, ctypes.byref(m), n, buf, ctypes.byref(unit))
                b, o = buf.raw, 0

                def point(at):
                    x, y = struct.unpack_from("<ii", b, at)
                    return x / 65536.0, y / 65536.0
                while o + 16 <= n:
                    size = struct.unpack_from("<I", b, o)[0]
                    q, runs = o + 16, []
                    while q < o + size:
                        kind, count = struct.unpack_from("<HH", b, q)
                        runs.append((kind == 1, [point(q + 4 + 8 * i) for i in range(count)]))
                        q += 4 + 8 * count
                    contours.append((point(o + 8), runs))
                    o += max(size, 16)
            elif n == 0xFFFFFFFF:                                  # no outline (a space): the advance from the metrics
                g.GetGlyphOutlineW(dc, code, 0, ctypes.byref(m), 0, None, ctypes.byref(unit))
            out.append((float(m.incx), contours))
    finally:
        g.SelectObject(dc, old)
        g.DeleteObject(font)
        g.DeleteDC(dc)
    return out


# --------------------------------------------------------------------------- elsewhere: Blender's font reader

def font_dirs():
    """Folders with the fonts installed on this computer."""
    import os
    if sys.platform == "darwin":
        out = ["/System/Library/Fonts", "/Library/Fonts", os.path.expanduser("~/Library/Fonts")]
    else:
        out = ["/usr/share/fonts", "/usr/local/share/fonts", os.path.expanduser("~/.local/share/fonts"),
               os.path.expanduser("~/.fonts")]
    return [d for d in out if os.path.isdir(d)]


def font_files():
    """{file name: path} of the installed font files."""
    import os
    return {f: os.path.join(root, f) for d in font_dirs() for root, _dirs, files in os.walk(d) for f in files
            if f.lower().endswith((".ttf", ".otf", ".pfb"))}


def _runs(points):
    """The runs of a closed Bezier contour [(left handle, point, right handle)]: straight lines together, TrueType
    quadratics together where the point between them is only implied (half way between their control points), other
    cubics one by one (True / False / None for straight / quadratic / cubic)."""
    runs = []
    n = len(points)
    size = max(float(np.ptp([p[1] for p in points], axis=0).max()), 1e-9)
    for i in range(n):
        p, q = points[i], points[(i + 1) % n]
        a, h, j, b = np.array(p[1]), np.array(p[2]), np.array(q[0]), np.array(q[1])
        if np.linalg.norm(b - a) < 1e-6 * size:
            continue
        d = (b - a) / np.linalg.norm(b - a)
        off = max(float(np.linalg.norm((x - a) - d * float((x - a) @ d))) for x in (h, j))
        c1, c2 = (3 * h - a) / 2, (3 * j - b) / 2
        if off < 1e-5 * size:
            if runs and runs[-1][0] is True:
                runs[-1][1].append(b)
            else:
                runs.append((True, [b]))
        elif np.linalg.norm(c1 - c2) < 2e-3 * size:
            c = (c1 + c2) / 2
            if runs and runs[-1][0] is False and np.linalg.norm((runs[-1][1][-2] + c) / 2 - a) < 1e-3 * size:
                runs[-1][1][-1:] = [c, b]                        # the point in between is implied
            else:
                runs.append((False, [c, b]))
        else:
            runs.append((None, [h, j, b]))
    if len(runs) > 1 and runs[-1][0] is True and len(runs[-1][1]) > 1:     # as Alias: the closing line by itself
        last = runs[-1][1].pop()
        runs.append((True, [last]))
    return (np.array(points[0][1]), runs)


def blender_glyphs(context, text, font):
    """windows_glyphs for Blender's own font or a font file, from Blender's outlines."""
    vf = None
    if font != BUILTIN:
        path = font_files().get(font)
        if path is None:
            raise ValueError(f"font {font} not found")
        vf = bpy.data.fonts.load(path, check_existing=True)
    cu = bpy.data.curves.new("sc_text_tmp", 'FONT')
    ob = bpy.data.objects.new("sc_text_tmp", cu)
    context.scene.collection.objects.link(ob)
    if vf is not None:
        cu.font = vf

    def splines(body):
        cu.body = body
        cu.update_tag()
        dg = context.evaluated_depsgraph_get()
        ev = ob.evaluated_get(dg)
        c = ev.to_curve(dg)
        got = [[(tuple(b.handle_left)[:2], tuple(b.co)[:2], tuple(b.handle_right)[:2]) for b in s.bezier_points]
               for s in c.splines if s.type == 'BEZIER' and len(s.bezier_points) > 1]
        ev.to_curve_clear()
        return got
    try:
        ref = splines("H") or splines("0")
        top = max((b[1][1] for s in ref for b in s), default=CAP)
        k = PPEM * CAP / top
        out, done = [], 0
        for i in range(len(text)):                # one character more each time: its outlines are the new ones
            got = splines(text[:i + 1])
            out.append((0.0, [_runs([tuple(tuple(c * k for c in q) for q in b) for b in s]) for s in got[done:]]))
            done = len(got)
    finally:
        bpy.data.objects.remove(ob)
        bpy.data.curves.remove(cu)
    return out


# --------------------------------------------------------------------------- the curves

def contour_curves(contour):
    """[(name, degree, knots, 2D CVs)] of one contour, as Alias."""
    start, runs = contour
    out = []
    at = np.asarray(start, dtype=np.float64)

    def line(pts):
        P = [pts[0]]
        for a, b in zip(pts, pts[1:]):
            P += [a + (b - a) * (i / 5.0) for i in range(1, 5)] + [b]
        n = len(pts) - 1
        return ("line", 5, [0.0] * 6 + [float(i) for i in range(1, n) for _ in range(5)] + [float(n)] * 6, P)
    for kind, pts in runs:
        pts = [np.asarray(p, dtype=np.float64) for p in pts]
        if not pts:
            continue
        if kind is True:
            keep = [at]
            for p in pts:
                if np.linalg.norm(p - keep[-1]) > 1e-9:
                    keep.append(p)
            if len(keep) > 1:
                out.append(line(keep))
        else:
            d = 2 if kind is False else 3
            n = len(pts) + 1 - d                                   # spans
            out.append(("curve", d, [0.0] * (d + 1) + [float(i) for i in range(1, n)] + [float(n)] * (d + 1), [at] + pts))
        at = pts[-1]
    if np.linalg.norm(at - np.asarray(start)) > 1e-9:
        out.append(line([at, np.asarray(start, dtype=np.float64)]))
    return out


def build(context, text, font, style, size, origin, ex, ey):
    """The text as curves in groups. Returns (string group, curve objects)."""
    from . import mm_per_unit
    from .curveedit import new_curve
    from .groups import alias_name
    from .importing import _parent, new_group
    glyphs = windows_glyphs(text, font, style) if sys.platform == "win32" and font != BUILTIN else \
        blender_glyphs(context, text, font)
    if not any(c for _a, c in glyphs):
        raise ValueError("no outlines for this text")
    k = size * MM_PER_POINT / PPEM / mm_per_unit(context.scene)
    o, ex, ey = (np.asarray(v, dtype=np.float64) for v in (origin, ex, ey))
    i = 1
    while bpy.data.objects.get(f"string_{i}") is not None:
        i += 1
    top = new_group(context, f"string_{i}")
    made, x = [], 0.0
    for ch, (advance, contours) in zip(text, glyphs):
        if contours:
            g = new_group(context, alias_name("char_" + ch), top)
            for c in contours:
                for name, deg, knots, P in contour_curves(c):
                    ob = new_curve(context, alias_name(name),
                                   (deg, knots, [tuple(o + ex * (k * (x + p[0])) + ey * (k * p[1])) for p in P], None))
                    _parent(ob, g)
                    made.append(ob)
        x += advance
    return top, made


# --------------------------------------------------------------------------- the tool

def _font_items(self, context):
    if not _items:
        names = windows_families() if sys.platform == "win32" else sorted(font_files(), key=str.lower)
        first = next((i for i, n in enumerate(names) if n.lower() in ("arial", "arial.ttf")), None)
        rows = [(n, n.rsplit(".", 1)[0] if sys.platform != "win32" else n, "", 'NONE', i + 1) for i, n in enumerate(names)]
        if first is not None:                     # number 0 is what a new tool starts with: Alias' default, Arial
            rows[first] = (*rows[first][:4], 0)
        rows.append((BUILTIN, "Blender default", "Blender's own font", 'NONE', 0 if first is None else len(names) + 1))
        _items[:] = rows
    return _items


def view_axes(rv3d):
    """(x, y) directions the text runs in: an orthographic view's right and up, else the construction plane's (X and Y)."""
    if rv3d is not None and not rv3d.is_perspective:
        R = np.round(np.array(rv3d.view_rotation.to_matrix(), dtype=np.float64), 7)
        return R[:, 0], R[:, 1]
    m = bpy.context.scene.get("sc_cplane")
    if m:
        M = np.array(list(m), dtype=np.float64).reshape(4, 4)
        x, y = M[:3, 0], M[:3, 1]
        return x / (np.linalg.norm(x) or 1.0), y / (np.linalg.norm(y) or 1.0)
    return np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0])


class SURFCORE_OT_text(bpy.types.Operator):
    """Text (Alias Curves palette): click a position, type the text, Enter: the outlines of its characters as curves
    (degree 2 for curved, 5 for straight runs), grouped by character"""
    bl_idname = "surfcore.text"
    bl_label = "Text"
    bl_options = {'REGISTER', 'UNDO'}
    text: StringProperty(name="Text", default="", options={'SKIP_SAVE'})
    font: EnumProperty(name="Font", items=_font_items, description="An installed font (Alias' default: Arial)")
    style: EnumProperty(name="Style", items=STYLES, default="BOLD")
    size: FloatProperty(name="Point Size", default=24.0, min=0.01, soft_max=500.0,
                        description="Alias: the em of the font is 20 mm per point (24: 480 mm, capitals about 340 mm high)")
    origin: FloatVectorProperty(size=3, options={'HIDDEN', 'SKIP_SAVE'})
    axis_x: FloatVectorProperty(size=3, default=(1.0, 0.0, 0.0), options={'HIDDEN', 'SKIP_SAVE'})
    axis_y: FloatVectorProperty(size=3, default=(0.0, 1.0, 0.0), options={'HIDDEN', 'SKIP_SAVE'})

    def _prompt(self, context):
        context.workspace.status_text_set(
            "Text: select a position for the text (Alt: grid, Ctrl: point, Ctrl+Alt: curve snap; Esc: cancel)"
            if self._typed is None else f"Enter text string: {self._typed}_     (Enter: build, a click: another position, "
                                        "Esc: cancel)")

    def invoke(self, context, event):
        if self.text:
            return self.execute(context)
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        self._typed = None
        self._prompt(context)
        from .prompts import running
        running(self, lambda c: None)            # another tool chosen: ends (new_tool clears the status bar)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        from .prompts import stopped, view_under_mouse
        if stopped(self):                        # another tool was chosen
            return {'CANCELLED'}
        if event.type == 'ESC' and event.value == 'PRESS':
            context.workspace.status_text_set(None)
            return {'CANCELLED'}
        if event.type == 'LEFTMOUSE' and event.value == 'PRESS':
            vm = view_under_mouse(context, event)
            if vm is None:
                return {'PASS_THROUGH'}
            from .curves import snap
            (region, rv3d), mouse = vm
            p, _what = snap(context, region, rv3d, mouse, event.alt, event.ctrl,
                            spacing=context.scene.surfcore_curve.grid_spacing, lock={})
            self.origin = tuple(p)
            self.axis_x, self.axis_y = (tuple(v) for v in view_axes(rv3d))
            self._typed = self._typed or ""
            self._prompt(context)
            return {'RUNNING_MODAL'}
        if self._typed is None or event.value != 'PRESS':
            return {'PASS_THROUGH'}
        if event.type in {'RET', 'NUMPAD_ENTER'}:
            if not self._typed.strip():
                return {'RUNNING_MODAL'}
            context.workspace.status_text_set(None)
            self.text = self._typed
            return self.execute(context)
        if event.type == 'BACK_SPACE':
            self._typed = self._typed[:-1]
        elif event.type == 'V' and command(event):
            self._typed += " ".join(context.window_manager.clipboard.split())
        elif event.unicode and event.unicode.isprintable() and not command(event):
            self._typed += event.unicode
        else:
            return {'PASS_THROUGH'}
        self._prompt(context)
        return {'RUNNING_MODAL'}

    def cancel(self, context):
        context.workspace.status_text_set(None)

    def execute(self, context):
        from .curveedit import _select
        if not self.text.strip():
            self.report({'INFO'}, "Text: no text typed")
            return {'CANCELLED'}
        try:
            top, made = build(context, self.text, self.font or BUILTIN, self.style, self.size, self.origin, self.axis_x,
                              self.axis_y)
        except (ValueError, OSError, RuntimeError) as e:
            self.report({'WARNING'}, f"Text: {e}")
            return {'CANCELLED'}
        _select(context, made)
        self.report({'INFO'}, f"Text: {top.name}, {len(made)} curve(s)")
        return {'FINISHED'}
