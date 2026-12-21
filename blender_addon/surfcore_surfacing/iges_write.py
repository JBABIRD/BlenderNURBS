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
from array import array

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


def _reals(values):
    """A stretch of numbers among an entity's parameters, turned into text when the file is written."""
    return array("d", values)


def _flat(rows, n=3):
    return [c for p in rows for c in p[:n]]


def _tokens(params):
    """An entity's parameters as text, its stretches of numbers included."""
    out = []
    for p in params:
        if isinstance(p, array):
            out += [_real(x) for x in p]
        else:
            out.append(p)
    return out


def _delims(values):
    return [v + (";" if k == len(values) - 1 else ",") for k, v in enumerate(values)]


def _line(data, section, seq):
    return f"{data:<72}{section}{seq:>7}"


def _clean_label(label):
    return "".join(c for c in _ascii(label) if 33 <= ord(c) < 127)[:8]


def _domain(knots, degree):
    return knots[degree], knots[len(knots) - degree - 1]


def _close(a, b, tol=1e-9):
    return all(abs(float(x) - float(y)) <= tol * max(1.0, abs(float(x)), abs(float(y))) for x, y in zip(a, b))


def _flags(deg, knots, rows):
    """IGES closed / periodic flags (126 PROP2 / PROP4, 128 PROP1-2 / PROP4-5) for one direction: rows are the CV
    rows along it. Periodic: unclamped ends, the last deg CVs of every row the first deg again and the knot steps
    repeating; closed: periodic, or each row's first CV equal to its last."""
    k = [float(x) for x in knots]
    m = len(rows[0]) - deg
    periodic = (deg >= 1 and m > deg and k[0] != k[deg] and
                all(_close(r[i + m], r[i]) for r in rows for i in range(deg)) and
                _close([k[i + 1] - k[i] for i in range(2 * deg)], [k[i + m + 1] - k[i + m] for i in range(2 * deg)]))
    closed = periodic or all(_close(r[0], r[-1]) for r in rows)
    return ("1" if closed else "0"), ("1" if periodic else "0")


def _turned(srf, loops):
    """A face turned round for the shell: its surface reversed in u (the normal flips) and its loops
    mirrored to match, each loop's edge uses in the opposite order and direction (the (u, v) curves
    still run along their edges' model curves)."""
    du, dv, ku, kv, nu, nv, pts, w = srf
    a, b = ku[0], ku[-1]
    ku2 = [a + b - k for k in reversed(ku)]
    pts2 = [pts[(nu - 1 - i) * nv + j] for i in range(nu) for j in range(nv)]
    w2 = None if w is None else [w[(nu - 1 - i) * nv + j] for i in range(nu) for j in range(nv)]
    out = []
    for lp in loops:
        out.append([{**u, "forward": u["forward"] if u["vertex"] else not u["forward"],
                     "uv": [(a + b - p[0], p[1]) for p in u["uv"]][::(-1 if u["vertex"] else 1)]}
                    for u in reversed(lp)])
    return (du, dv, ku2, kv, nu, nv, pts2, w2), out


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
        closed, periodic = _flags(deg, knots, [[tuple(p) for p in pts]])
        v = ["126", str(n - 1), str(deg), "1" if planar_normal else "0", closed,
             "0" if rational else "1", periodic]
        v.append(_reals([*knots, *weights, *_flat(pts), *_domain(knots, deg), *(planar_normal or (0.0, 0.0, 1.0))[:3]]))
        return self.add(126, v, status, label)

    def surface(self, srf, status="00000000", label=""):
        du, dv, ku, kv, nu, nv, pts, w = srf
        rational = w is not None and any(abs(x - 1.0) > 1e-15 for x in w)
        weights = list(w) if w is not None else [1.0] * (nu * nv)
        cu, pu = _flags(du, ku, [[tuple(pts[i * nv + j]) for i in range(nu)] for j in range(nv)])
        cv, pv = _flags(dv, kv, [[tuple(pts[i * nv + j]) for j in range(nv)] for i in range(nu)])
        v = ["128", str(nu - 1), str(nv - 1), str(du), str(dv), cu, cv, "0" if rational else "1", pu, pv]
        order = [i * nv + j for j in range(nv) for i in range(nu)]      # IGES: the first index (u) varies fastest
        v.append(_reals([*ku, *kv, *(weights[k] for k in order), *_flat(pts[k] for k in order),
                         *_domain(ku, du), *_domain(kv, dv)]))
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

    def brep_shell(self, faces, topo, name="", status="00000000", turn_surfaces=True):
        """A shell as IGES B-rep: vertex list 502, edge list 504 (model curves 126), per face a 128
        surface, its loops 508 (edge uses with (u, v) curves 126 along the model curves) and a face 510;
        the shell 514 (form 1 closed, form 2 open; a face turned against its surface normal has
        orientation flag 0), and around a closed shell a manifold solid 186.
        faces: [(surface, label, level, colour pointer)] in the order of topo["faces"] (from
        breptopo.build). The name goes on the 186 (closed) or the 514. Returns the top entity."""
        sub = "00010000"
        keep = self.attrs
        V = topo["vertices"]
        vl = self.add(502, ["502", str(len(V))] + [_real(c) for p in V for c in p], sub, "VERTEX", form=1,
                      props=())
        cdes = [self.polyline(pts, status=sub) for pts, _a, _b in topo["edges"]]
        ev = ["504", str(len(cdes))]
        for c, (_p, v0, v1) in zip(cdes, topo["edges"]):
            ev += [str(c), str(vl), str(v0 + 1), str(vl), str(v1 + 1)]
        el = self.add(504, ev, sub, "EDGE", form=1, props=()) if cdes else 0
        face_des = []
        for (srf, label, level, color), f in zip(faces, topo["faces"]):
            if f is None or not f["loops"]:
                continue
            self.attrs = {"level": level, "color": color, "props": ()}
            loops = f["loops"]
            if f["flip"] and turn_surfaces:
                srf, loops = _turned(srf, loops)
            sde = self.surface(srf, status=sub, label=label)
            loop_des = []
            for lp in loops:
                v = ["508", str(len(lp))]
                for u in lp:
                    pc = self.polyline([(float(x), float(y), 0.0) for x, y in u["uv"]], status="00010500")
                    if u["vertex"]:
                        v += ["1", str(vl), str(u["index"] + 1), "1", "1", "0", str(pc)]
                    else:
                        v += ["0", str(el), str(u["index"] + 1), "1" if u["forward"] else "0", "1", "0", str(pc)]
                loop_des.append(self.add(508, v, sub, "LOOP", form=1, props=()))
            props = (self.name_prop(label),) if label else ()
            face_des.append((self.add(510, ["510", str(sde), str(len(loop_des)), "1"] + [str(d) for d in loop_des],
                                      sub, label or "FACE", form=1, props=props), f["flip"]))
        self.attrs = keep
        sv = ["514", str(len(face_des))]
        for d, flip in face_des:
            sv += [str(d), "0" if flip and not turn_surfaces else "1"]
        props = (self.name_prop(name),) if name else ()
        if topo["closed"]:
            sh = self.add(514, sv, sub, "SHELL", form=1, props=())
            return self.add(186, ["186", str(sh), "1", "0"], status, name or "SOLID", form=0, props=props)
        return self.add(514, sv, status, name or "SHELL", form=2, props=props)

    # -- output ------------------------------------------------------------------------
    def text(self, file_name="surfcore.igs", author="surfcore", organization="surfcore",
             timestamp=None, resolution=DEFAULT_RESOLUTION, max_coord=1.0, system="Surfcore IGES", section=None):
        """The file's text. section: the core's iges_param_section (the same text as the loop here, on all cores)."""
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
        p_text, counts = [], []
        if section is not None:
            text, counts = section([[p.tobytes() if isinstance(p, array) else p for p in e[1]] for e in self.entities])
            p_text = [text[:-1]] if text else []
        else:
            for n, e in enumerate(self.entities):
                lines = _pack(_delims(_tokens(e[1])), 64)
                p_text += [_line(f"{ln:<64} {2 * n + 1:>7}", "P", len(p_text) + k + 1) for k, ln in enumerate(lines)]
                counts.append(len(lines))
        de_recs, n_lines = [], 0
        for (etype, _params, status, label, form, _lv, _co), n in zip(self.entities, counts):
            de_recs.append((etype, n_lines + 1, n, status, label, form, _lv, _co))
            n_lines += n
        f8 = lambda s: f"{str(s):>8}"
        for n, (etype, pstart, pcount, status, label, form, level, color) in enumerate(de_recs):
            seq = 2 * n + 1
            l1 = "".join([f8(etype), f8(pstart), f8(0), f8(1), f8(level), f8(0), f8(0), f8(0), f"{status:>8}"])
            l2 = "".join([f8(etype), f8(0), f8(color), f8(pcount), f8(form), f8(""), f8(""), f8(label), f8(0)])
            out.append(_line(l1, "D", seq))
            out.append(_line(l2, "D", seq + 1))
        out += p_text
        out.append(_line(f"S{len(start):>7}G{len(g_lines):>7}D{len(de_recs) * 2:>7}P{n_lines:>7}", "T", 1))
        return "\n".join(out) + "\n"


def write_iges(path, curves=(), surfaces=(), trimmed=(), objects=(), groups=(), level_names=None,
               evaluate=None, shell_tol=0.1, report=None, section=None, topology=None, **header):
    """curves: [(label, curve)], surfaces: [(label, surface)] (untrimmed),
    trimmed: [(label, surface, loops_uv, loops_3d or None)].
    objects: structured items, dicts with
        kind "curve" | "surface" | "trimmed", geom, loops, loops3d (trimmed),
        name (full name, 406/15), level (int), color ((r, g, b) 0..1, name) or None, hidden (bool),
        key (anything hashable, for groups), shell (name of its shell, or None).
    groups: [(name, [keys])] -> 402 form 7. level_names: {level: name} -> 406 form 3.
    evaluate(surface, uvs) -> (points, normals): given, the faces of each shell are written as one
    B-rep shell (brep_shell, topology from breptopo.build with gaps up to shell_tol); without it every
    face is a trimmed surface.
    section: the core's iges_param_section, for speed (None: plain Python, the same text).
    report: a dict that receives "shells" [(name, closed, faces, edges, free edges)].
    Returns the number of entities written."""
    f = _File()
    shell_items = {}
    if evaluate is not None:
        for ob in objects:
            if ob.get("shell") and ob["kind"] != "curve":
                shell_items.setdefault(ob["shell"], []).append(ob)
    in_shell = {id(ob) for obs in shell_items.values() for ob in obs}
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
    def color_of(ob):
        if ob.get("color") is None:
            return 0
        rgb, cname = ob["color"]
        ck = (tuple(round(float(c), 4) for c in rgb[:3]), cname or "")
        if ck not in colors:
            colors[ck] = f.color(ck[0], ck[1])
        return colors[ck]
    shells_done = []
    for sname, obs in shell_items.items():
        try:
            try:
                from . import breptopo
            except ImportError:
                import breptopo
            loops = []
            for ob in obs:
                g = ob["geom"]
                if ob["kind"] == "trimmed" and ob.get("loops"):
                    loops.append([list(map(tuple, lp)) for lp in ob["loops"]])
                else:
                    (u0, u1), (v0, v1) = _domain(g[2], g[0]), _domain(g[3], g[1])
                    loops.append([[(u0, v0), (u1, v0), (u1, v1), (u0, v1)]])
            if topology is not None:            # (the core's shell_topology)
                topo = breptopo.native(topology, [ob["geom"] for ob in obs], loops, shell_tol, True)
            else:
                topo = breptopo.build(loops, lambda i, uv: evaluate(obs[i]["geom"], uv), shell_tol)
            if not topo["edges"]:
                raise ValueError("no edges")
        except Exception as e:  # the faces are written as trimmed surfaces instead
            print(f"Surfcore IGES: shell {sname} written as separate surfaces ({e})")
            in_shell -= {id(ob) for ob in obs}
            continue
        first = obs[0]
        faces = [(ob["geom"], ob.get("label") or ob.get("name") or "", int(ob.get("level") or 0), color_of(ob))
                 for ob in obs]
        f.attrs = {"level": int(first.get("level") or 0), "color": color_of(first), "props": ()}
        de = f.brep_shell(faces, topo, name=sname,
                          status="01000000" if all(ob.get("hidden") for ob in obs) else "00000000")
        f.attrs = {}
        for ob in obs:
            coords += [abs(c) for p in ob["geom"][6] for c in p]
            if ob.get("key") is not None and de not in by_key.get(ob["key"], []):
                by_key.setdefault(ob["key"], []).append(de)
        shells_done.append((sname, topo["closed"], sum(x is not None for x in topo["faces"]), len(topo["edges"]),
                            topo["free"]))
    if report is not None:
        report["shells"] = shells_done
    for ob in objects:
        if id(ob) in in_shell:
            continue
        col = color_of(ob)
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
        fh.write(f.text(section=section, **header))
    return len(f.entities)
