# SPDX-License-Identifier: GPL-3.0-or-later
"""IGES 5.3 writer in plain Python (no Blender, no native code needed).

Writes
  * curves as rational B-spline curves (entity 126),
  * untrimmed surfaces as rational B-spline surfaces (entity 128),
  * trimmed surfaces as trimmed parametric surfaces (entity 144): the surface (128) and one
    curve on surface (142) per trim loop. Each loop carries its (u, v) polyline (126 in
    parameter space) and, for readers that prefer model space, the same loop in 3D (126).

Structure (the entities Alias 2027 reads, alias_check/STRUCTURED_IGES_2027.md):
  * colour: a 314 colour definition (RGB in percent and the colour's name, here the material name),
    pointed to from the entity's colour field,
  * object name: a 406 form 15 name property (the 8-character DE label keeps a short form),
  * layer: the IGES level of the entity; a 406 form 3 property on that level names it,
  * group: a 402 form 7 group of the members, named by a 406 form 15 property,
  * hidden: blank status 01.

Units: the numbers are written as they are, labelled millimetres (IGES unit flag 2).
Curves: (degree, knots, points[(x, y, z)], weights or None)
Surfaces: (du, dv, knots_u, knots_v, nu, nv, points, weights or None); points row-major,
the u index outer: point (i, j) = points[i * nv + j].
"""
import time
import unicodedata

DEFAULT_RESOLUTION = 1e-6


def _ascii(s):
    """IGES text is ASCII: accents dropped (Ä -> A), anything else becomes '_'."""
    s = unicodedata.normalize("NFKD", str(s))
    return "".join(c if 32 <= ord(c) < 127 else ("" if unicodedata.combining(c) else "_") for c in s)


def _hollerith(s):
    s = _ascii(s)
    return f"{len(s)}H{s}"


def _real(x):
    x = float(x)
    if x == 0.0:
        return "0.0"
    s = f"{x:.14E}"                      # 15 significant digits
    mant, exp = s.split("E")
    mant = mant.rstrip("0")
    if mant.endswith("."):
        mant += "0"
    return f"{mant}E{int(exp)}"


def _pack(tokens, width):
    lines, cur = [], ""
    for t in tokens:
        if cur and len(cur) + len(t) > width:
            lines.append(cur)
            cur = ""
        while len(t) > width:            # only for absurdly long tokens
            lines.append(t[:width])
            t = t[width:]
        cur += t
    if cur:
        lines.append(cur)
    return lines


def _delims(values):
    return [v + (";" if k == len(values) - 1 else ",") for k, v in enumerate(values)]


def _line(data, section, seq):
    return f"{data:<72}{section}{seq:>7}"


def _clean_label(label):
    return "".join(c for c in _ascii(label) if 33 <= ord(c) < 127)[:8]


def _domain(knots, degree):
    return knots[degree], knots[len(knots) - degree - 1]


class _File:
    """Entities collected in order; each gets its directory pointer (1, 3, 5, ...)."""

    def __init__(self):
        self.entities = []               # (type, params(list[str]), status, label, form, level, colour)
        self.attrs = {}                  # defaults for the next entities: level, colour, props, blank

    def add(self, etype, params, status="00000000", label="", form=0, level=None, color=None, props=None):
        a = self.attrs
        level = a.get("level", 0) if level is None else level
        color = a.get("color", 0) if color is None else color
        props = a.get("props", ()) if props is None else props
        if props:                        # NA back pointers (0), NP property pointers
            params = list(params) + ["0", str(len(props))] + [str(q) for q in props]
        self.entities.append((etype, params, status, _clean_label(label), form, level, color))
        return 2 * len(self.entities) - 1

    # -- structure ---------------------------------------------------------------------
    def color(self, rgb, name=""):
        """314 colour definition; returns the negative pointer for colour fields."""
        v = ["314"] + [_real(max(0.0, min(1.0, float(c))) * 100.0) for c in rgb[:3]]
        if name:
            v.append(_hollerith(name))
        return -self.add(314, v, "00000200", "COLOR", props=(), level=0, color=0)

    def name_prop(self, name):
        return self.add(406, ["406", "1", _hollerith(name)], "00000200", "NAME", form=15, props=(), level=0, color=0)

    def level_name(self, level, name):
        return self.add(406, ["406", "2", "0", _hollerith(name)], "00000200", "LEVNAME", form=3, props=(),
                        level=level, color=0)

    def group(self, members, name=""):
        props = (self.name_prop(name),) if name else ()
        return self.add(402, ["402", str(len(members))] + [str(m) for m in members], "00000000",
                        name or "GROUP", form=7, props=props, level=0, color=0)

    # -- geometry ----------------------------------------------------------------------
    def curve(self, crv, status="00000000", label="", planar_normal=None):
        deg, knots, pts, w = crv
        n = len(pts)
        rational = w is not None and any(abs(x - 1.0) > 1e-15 for x in w)
        weights = list(w) if w is not None else [1.0] * n
        v = ["126", str(n - 1), str(deg), "1" if planar_normal else "0", "0",
             "0" if rational else "1", "0"]
        v += [_real(k) for k in knots]
        v += [_real(x) for x in weights]
        for p in pts:
            v += [_real(p[0]), _real(p[1]), _real(p[2])]
        a, b = _domain(knots, deg)
        v += [_real(a), _real(b)]
        nrm = planar_normal or (0.0, 0.0, 1.0)
        v += [_real(nrm[0]), _real(nrm[1]), _real(nrm[2])]
        return self.add(126, v, status, label)

    def surface(self, srf, status="00000000", label=""):
        du, dv, ku, kv, nu, nv, pts, w = srf
        rational = w is not None and any(abs(x - 1.0) > 1e-15 for x in w)
        weights = list(w) if w is not None else [1.0] * (nu * nv)
        v = ["128", str(nu - 1), str(nv - 1), str(du), str(dv), "0", "0", "0" if rational else "1", "0", "0"]
        v += [_real(k) for k in ku]
        v += [_real(k) for k in kv]
        for j in range(nv):              # IGES: the first index (u) varies fastest
            for i in range(nu):
                v.append(_real(weights[i * nv + j]))
        for j in range(nv):
            for i in range(nu):
                p = pts[i * nv + j]
                v += [_real(p[0]), _real(p[1]), _real(p[2])]
        u0, u1 = _domain(ku, du)
        v0, v1 = _domain(kv, dv)
        v += [_real(u0), _real(u1), _real(v0), _real(v1)]
        return self.add(128, v, status, label)

    def polyline(self, pts, status, label=""):
        """Degree-1 B-spline through the points (parameter = point index)."""
        n = len(pts)
        knots = [0.0] + [float(k) for k in range(n)] + [float(n - 1)]
        return self.curve((1, knots, pts, None), status, label)

    def trimmed(self, srf, loops, loops3d=None, label="", top_status="00000000"):
        """Trimmed surface: loops[0] is the outer boundary, the rest are holes, all in (u, v).
        The name property (self.attrs["props"]) goes on the 144 only."""
        top_props = self.attrs.get("props", ())
        self.attrs = {**self.attrs, "props": ()}
        sde = self.surface(srf, status="00010000", label=label)
        cos = []
        for k, lp in enumerate(loops):
            lp = [tuple(map(float, p[:2])) for p in lp]
            if len(lp) < 3:
                continue
            if lp[0] != lp[-1]:
                lp = lp + [lp[0]]        # closed loop
            b = self.polyline([(u, v, 0.0) for u, v in lp], status="00010500")
            c = 0
            if loops3d is not None and k < len(loops3d) and len(loops3d[k]) >= 2:
                p3 = [tuple(map(float, p)) for p in loops3d[k]]
                if p3[0] != p3[-1]:
                    p3 = p3 + [p3[0]]
                c = self.polyline(p3, status="00010000")
            # 142: CRTN 0 (unspecified), SPTR, BPTR (uv), CPTR (3D), PREF 1 (uv is preferred)
            cos.append(self.add(142, ["142", "0", str(sde), str(b), str(c), "1"], status="00010500"))
        self.attrs = {**self.attrs, "props": top_props}
        if not cos:
            return self.add(144, ["144", str(sde), "0", "0", "0"], top_status, label=label)
        outer, holes = cos[0], cos[1:]
        v = ["144", str(sde), "1", str(len(holes)), str(outer)] + [str(h) for h in holes]
        return self.add(144, v, top_status, label=label)

    # -- output ------------------------------------------------------------------------
    def text(self, file_name="surfcore.igs", author="surfcore", organization="surfcore",
             timestamp=None, resolution=DEFAULT_RESOLUTION, max_coord=1.0, system="Surfcore IGES"):
        ts = timestamp or time.strftime("%Y%m%d.%H%M%S")
        out = []
        start = ["Exported by Surfcore (open-source, Blender). Units: mm."]
        file_name = _ascii(file_name)
        out += [_line(s, "S", k + 1) for k, s in enumerate(start)]
        g = ["1H,", "1H;", _hollerith(system), _hollerith(file_name), _hollerith(system), _hollerith("1.0"),
             "32", "38", "6", "308", "15", _hollerith(system), "1.0", "2", _hollerith("MM"), "1", "1.0",
             _hollerith(ts), _real(resolution), _real(max(max_coord, 1.0)), _hollerith(author),
             _hollerith(organization), "11", "0", _hollerith(ts)]
        g_lines = _pack(_delims(g), 72)
        out += [_line(s, "G", k + 1) for k, s in enumerate(g_lines)]
        p_lines, de_recs = [], []
        for n, (etype, params, status, label, form, _lv, _co) in enumerate(self.entities):
            de = 2 * n + 1
            lines = _pack(_delims(params), 64)
            de_recs.append((etype, len(p_lines) + 1, len(lines), status, label, form, _lv, _co))
            p_lines += [(ln, de) for ln in lines]
        f8 = lambda s: f"{str(s):>8}"
        for n, (etype, pstart, pcount, status, label, form, level, color) in enumerate(de_recs):
            seq = 2 * n + 1
            l1 = "".join([f8(etype), f8(pstart), f8(0), f8(1), f8(level), f8(0), f8(0), f8(0), f"{status:>8}"])
            l2 = "".join([f8(etype), f8(0), f8(color), f8(pcount), f8(form), f8(""), f8(""), f8(label), f8(0)])
            out.append(_line(l1, "D", seq))
            out.append(_line(l2, "D", seq + 1))
        out += [_line(f"{data:<64} {de:>7}", "P", k + 1) for k, (data, de) in enumerate(p_lines)]
        out.append(_line(f"S{len(start):>7}G{len(g_lines):>7}D{len(de_recs) * 2:>7}P{len(p_lines):>7}", "T", 1))
        return "\n".join(out) + "\n"


def write_iges(path, curves=(), surfaces=(), trimmed=(), objects=(), groups=(), level_names=None, **header):
    """curves: [(label, curve)], surfaces: [(label, surface)] (untrimmed),
    trimmed: [(label, surface, loops_uv, loops_3d or None)].
    objects: structured items, dicts with
        kind "curve" | "surface" | "trimmed", geom, loops, loops3d (trimmed),
        name (full name, 406/15), level (int), color ((r, g, b) 0..1, name) or None, hidden (bool),
        key (anything hashable, for groups).
    groups: [(name, [keys])] -> 402 form 7. level_names: {level: name} -> 406 form 3.
    Returns the number of entities written."""
    f = _File()
    coords = [0.0]
    for label, srf in surfaces:
        f.surface(srf, label=label)
        coords += [abs(c) for p in srf[6] for c in p]
    for label, srf, loops, loops3d in trimmed:
        f.trimmed(srf, loops, loops3d, label=label)
        coords += [abs(c) for p in srf[6] for c in p]
    for label, crv in curves:
        f.curve(crv, label=label)
        coords += [abs(c) for p in crv[2] for c in p]
    colors, by_key = {}, {}
    for lv, nm in sorted((level_names or {}).items()):
        if lv > 0 and nm:
            f.level_name(lv, nm)
    for ob in objects:
        col = 0
        if ob.get("color") is not None:
            rgb, cname = ob["color"]
            ck = (tuple(round(float(c), 4) for c in rgb[:3]), cname or "")
            if ck not in colors:
                colors[ck] = f.color(ck[0], ck[1])
            col = colors[ck]
        name = ob.get("name") or ""
        props = (f.name_prop(name),) if name else ()
        label = ob.get("label") or name
        status = "01000000" if ob.get("hidden") else "00000000"
        f.attrs = {"level": int(ob.get("level") or 0), "color": col, "props": props}
        g = ob["geom"]
        if ob["kind"] == "curve":
            de = f.curve(g, status=status, label=label)
            coords += [abs(c) for p in g[2] for c in p]
        elif ob["kind"] == "trimmed":
            de = f.trimmed(g, ob["loops"], ob.get("loops3d"), label=label, top_status=status)
            coords += [abs(c) for p in g[6] for c in p]
        else:
            de = f.surface(g, status=status, label=label)
            coords += [abs(c) for p in g[6] for c in p]
        f.attrs = {}
        if ob.get("key") is not None:
            by_key.setdefault(ob["key"], []).append(de)
    for gname, keys in groups:
        members = [de for k in keys for de in by_key.get(k, [])]
        if members:
            f.group(members, gname)
    import os
    header.setdefault("file_name", os.path.basename(path))
    header.setdefault("max_coord", max(coords))
    with open(path, "w", encoding="ascii", newline="\n") as fh:
        fh.write(f.text(**header))
    return len(f.entities)
