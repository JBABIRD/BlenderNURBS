# SPDX-License-Identifier: GPL-3.0-or-later
"""The tool status board for GitHub: docs/tool_status.md with one SVG card board per palette group
(docs/status/*.svg), cards coloured on a five-step scale from green (built and checked) to red (not built).

    python dev/board_data.py      (reads the catalogue, writes dev/board_rows.json, then runs this)
    python dev/board_docs.py      (only this, from dev/board_rows.json)

Regenerated for every release; the status comes from the markers in docs/alias-tool-catalogue.md."""
import json
import os
import re
from collections import Counter
from xml.sax.saxutils import escape

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
ROWS = os.path.join(ROOT, "dev", "board_rows.json")
DOC = os.path.join(ROOT, "docs", "tool_status.md")
SVG_DIR = os.path.join(ROOT, "docs", "status")

# status -> (label, fill, text colour, emoji): green .. red
SCALE = [("checked", "Built and checked", "#1a9850", "#ffffff", "\U0001F7E2"),
         ("tested", "Prototype, smoke-tested", "#91cf60", "#10240a", "\U0001F7E9"),
         ("untracked", "Built, not in the catalogue", "#fee08b", "#3a2f00", "\U0001F7E8"),
         ("partial", "Partly built", "#fc8d59", "#3a1400", "\U0001F7E7"),
         ("missing", "Not built", "#d73027", "#ffffff", "\U0001F7E5")]
ST = {s[0]: s for s in SCALE}
ORDER = [s[0] for s in SCALE]

COLS, CW, CH, GAP, PAD = 5, 232, 40, 8, 12
FONT = "font-family='Segoe UI, Helvetica, Arial, sans-serif'"


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def _bar(counts, total, w, h, y=0):
    out, x = [], 0.0
    for key in ORDER:
        n = counts.get(key, 0)
        if not n:
            continue
        ww = w * n / total
        out.append(f"<rect x='{x:.1f}' y='{y}' width='{ww:.1f}' height='{h}' fill='{ST[key][2]}'>"
                   f"<title>{ST[key][1]}: {n}</title></rect>")
        x += ww
    return "".join(out)


def _fit(text, n=27):
    return text if len(text) <= n else text[:n - 1] + "\u2026"


def group_svg(group, rows):
    counts = Counter(r["status"] for r in rows)
    nrow = (len(rows) + COLS - 1) // COLS
    w = PAD * 2 + COLS * CW + (COLS - 1) * GAP
    top = 34
    h = top + nrow * (CH + GAP) + PAD - GAP
    out = [f"<svg xmlns='http://www.w3.org/2000/svg' width='{w}' height='{h}' viewBox='0 0 {w} {h}'>",
           f"<rect width='{w}' height='{h}' rx='10' fill='#f6f8fa' stroke='#d0d7de'/>",
           f"<text x='{PAD}' y='22' {FONT} font-size='15' font-weight='600' fill='#1f2328'>{escape(group)}</text>",
           f"<text x='{PAD + 190}' y='22' {FONT} font-size='12' fill='#59636e'>{len(rows)} tools</text>",
           f"<g transform='translate({w - PAD - 300},12)'>{_bar(counts, len(rows), 300, 12)}</g>"]
    for i, r in enumerate(rows):
        c, rr = i % COLS, i // COLS
        x, y = PAD + c * (CW + GAP), top + rr * (CH + GAP)
        _k, label, fill, ink, _e = ST[r["status"]]
        tip = escape(f"{r['tool']}: {label}" + (f", v{r['version']}" if r["version"] else ""))
        out.append(f"<g><title>{tip}</title><rect x='{x}' y='{y}' width='{CW}' height='{CH}' rx='6' fill='{fill}'/>")
        out.append(f"<text x='{x + 10}' y='{y + 17}' {FONT} font-size='13' font-weight='600' fill='{ink}'>"
                   f"{escape(_fit(r['tool']))}</text>")
        sub = label + (f" \u00b7 v{r['version']}" if r["version"] else "") + (" \u00b7 Alias" if r["alias_ref"] else "")
        out.append(f"<text x='{x + 10}' y='{y + 32}' {FONT} font-size='10.5' fill='{ink}' opacity='0.85'>"
                   f"{escape(_fit(sub, 40))}</text></g>")
    out.append("</svg>")
    return "\n".join(out)


def summary_svg(rows):
    counts = Counter(r["status"] for r in rows)
    w, h = 860, 64
    out = [f"<svg xmlns='http://www.w3.org/2000/svg' width='{w}' height='{h}' viewBox='0 0 {w} {h}'>",
           _bar(counts, len(rows), w, 22)]
    x = 0
    for key in ORDER:
        n = counts.get(key, 0)
        out.append(f"<rect x='{x}' y='36' width='12' height='12' rx='2' fill='{ST[key][2]}'/>"
                   f"<text x='{x + 17}' y='46' {FONT} font-size='12' fill='#59636e'>{ST[key][1]} {n}</text>")
        x += 172
    out.append("</svg>")
    return "".join(out)


def main():
    rows = json.load(open(ROWS, encoding="utf-8"))
    os.makedirs(SVG_DIR, exist_ok=True)
    groups = []
    for r in rows:
        if r["group"] not in groups:
            groups.append(r["group"])
    for f in os.listdir(SVG_DIR):                       # groups that are gone
        if f.endswith(".svg"):
            os.remove(os.path.join(SVG_DIR, f))
    open(os.path.join(SVG_DIR, "summary.svg"), "w", encoding="utf-8").write(summary_svg(rows))
    man = open(os.path.join(ROOT, "blender_addon", "surfcore_surfacing", "blender_manifest.toml"), encoding="utf-8").read()
    m = re.search(r'^version = "([^"]+)"', man, re.M)
    vtxt = m.group(1) if m else "?"
    counts = Counter(r["status"] for r in rows)
    lines = ["# Surfcore tool status",
             "",
             f"Every tool of the Alias-style palette and the foundations, {len(rows)} in all, as of **v{vtxt}**. "
             f"Generated from the status markers in [the tool catalogue](alias-tool-catalogue.md) by "
             f"`dev/board_data.py` for every release; do not edit by hand.",
             "",
             "![status of all tools](status/summary.svg)",
             "",
             "| Scale | Meaning | Tools |", "|---|---|---|"]
    for key in ORDER:
        _k, label, _f, _i, emo = ST[key]
        lines.append(f"| {emo} | {label} | {counts.get(key, 0)} |")
    lines += ["", f"{sum(1 for r in rows if r['alias_ref'])} tools are compared with Alias 2027 (the reference data "
              "is in [alias_check](../alias_check)).", "", "Groups: " +
              " \u00b7 ".join(f"[{g}](#{slug(g)})" for g in groups), ""]
    for g in groups:
        gr = [r for r in rows if r["group"] == g]
        name = slug(g)
        open(os.path.join(SVG_DIR, f"{name}.svg"), "w", encoding="utf-8").write(group_svg(g, gr))
        lines += [f"## {g}", "", f"![{g}](status/{name}.svg)", "", "<details><summary>Notes</summary>", "",
                  "| | Tool | Version | Alias | Note |", "|---|---|---|---|---|"]
        for r in gr:
            ref = r["alias_ref"]
            alias = "" if not ref else (f"[{ref}](../alias_check/{ref})" if ref.endswith(".md") else "compared")
            note = r["detail"].replace("|", "\\|").replace("\n", " ")
            lines.append(f"| {ST[r['status']][4]} | {r['tool']} | {r['version']} | {alias} | {note} |")
        lines += ["", "</details>", ""]
    open(DOC, "w", encoding="utf-8", newline="\n").write("\n".join(lines))
    print(DOC, len(groups), "groups,", len(rows), "tools, v" + vtxt)


if __name__ == "__main__":
    main()
