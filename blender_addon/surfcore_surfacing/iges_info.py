# SPDX-License-Identifier: GPL-3.0-or-later
"""Small IGES directory reader for what the Surfcore core does not return: colour names.

colour_names(path) -> {DE number: (rgb 0..1 or None, name)} for every entity whose colour field
points to a 314 colour definition or holds a standard colour number (1-8). For a trimmed surface
(144) without its own colour, the colour of its base surface is used, as the core does.
"""

STANDARD = {1: ((0.0, 0.0, 0.0), "Black"), 2: ((1.0, 0.0, 0.0), "Red"), 3: ((0.0, 1.0, 0.0), "Green"),
            4: ((0.0, 0.0, 1.0), "Blue"), 5: ((1.0, 1.0, 0.0), "Yellow"), 6: ((1.0, 0.0, 1.0), "Magenta"),
            7: ((0.0, 1.0, 1.0), "Cyan"), 8: ((1.0, 1.0, 1.0), "White")}


def _int(s, default=0):
    try:
        return int(str(s).strip() or default)
    except ValueError:
        try:
            return int(float(str(s).strip().replace("D", "E")))
        except ValueError:
            return default


def _tokens(text, pd=",", rd=";"):
    """Split a parameter record into values; Hollerith strings (nH...) are returned as ('H', text)."""
    out, i, n = [], 0, len(text)
    while i < n:
        j = i
        while j < n and text[j] == " ":
            j += 1
        k = j
        while k < n and text[k].isdigit():
            k += 1
        if k > j and k < n and text[k] in "Hh":
            ln = int(text[j:k])
            out.append(("H", text[k + 1:k + 1 + ln]))
            i = k + 1 + ln
            while i < n and text[i] not in (pd, rd):
                i += 1
        else:
            e = i
            while e < n and text[e] not in (pd, rd):
                e += 1
            out.append(text[i:e].strip())
            i = e
        if i < n and text[i] == rd:
            break
        i += 1
    return out


def _sections(path):
    with open(path, "r", encoding="latin-1", errors="replace") as fh:
        lines = [ln.rstrip("\r\n") for ln in fh]
    sec = {"G": [], "D": [], "P": []}
    for ln in lines:
        if len(ln) >= 73 and ln[72] in sec:
            sec[ln[72]].append(ln)
    return sec


def colour_names(path):
    try:
        sec = _sections(path)
    except OSError:
        return {}
    g = "".join(ln[:72] for ln in sec["G"])
    pd, rd = ",", ";"
    if g.startswith("1H") and len(g) > 2:
        pd = g[2]
        rest = g[4:] if len(g) > 3 and g[3] == pd else g[3:]
        if rest.startswith("1H") and len(rest) > 2:
            rd = rest[2]
    # the directory entries read lazily: a file of 200 000 entries spent seconds in parsing fields no one needs
    D, Plines = sec["D"], sec["P"]
    WANT = {"126", "128", "144", "143", "510", "100", "110"}

    def entry(de):
        k = de - 1
        if de < 1 or k + 1 >= len(D) or k % 2:
            return None
        return D[k], D[k + 1]

    P = None                                     # {DE: lines}, only if a pointer into P does not hold

    def params(de):
        nonlocal P
        e = entry(de)
        if e is not None:
            a, b = e
            st, cnt = _int(a[8:16]), _int(b[24:32])
            lines = Plines[st - 1:st - 1 + cnt] if st > 0 and cnt > 0 else []
            if lines and all(_int(ln[64:72]) == de for ln in lines):
                return _tokens("".join(ln[:64] for ln in lines), pd, rd)
        if P is None:
            P = {}
            for ln in Plines:
                P.setdefault(_int(ln[64:72]), []).append(ln[:64])
        return _tokens("".join(P.get(de, [])), pd, rd)

    def colour(de):
        e = entry(de)
        if e is None:
            return None
        c = _int(e[1][16:24])
        if c < 0:
            p = params(-c)
            try:
                rgb = tuple(float(str(p[i]).replace("D", "E")) / 100.0 for i in (1, 2, 3))
            except (IndexError, ValueError):
                return None
            name = p[4][1] if len(p) > 4 and isinstance(p[4], tuple) else ""
            return rgb, name
        return STANDARD.get(c)

    out = {}
    for k in range(0, len(D) - 1, 2):
        t = D[k][:8].strip()
        if t not in WANT:
            continue
        de = k + 1
        c = colour(de)
        if c is None and t == "144":
            p = params(de)
            if len(p) > 1:
                c = colour(_int(p[1]))
        if c is not None:
            out[de] = c
    return out
