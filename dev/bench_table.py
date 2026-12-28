# SPDX-License-Identifier: GPL-3.0-or-later
"""The table of dev/bench_large.py's results against the limits (plain Python, no Blender):

    python dev/bench_table.py after.json [before.json] [--md] [--n 5000]

LIMITS: milliseconds until the result is drawn, (what feels immediate, what is still acceptable). They are set for the kind of step, not
for the size of the model. They are a proposal, written down after the first measurements were known: a step under the mouse needs a picture ten times a second, an answer to a click
should be there within a fifth of a second, one waits a second for an undo, and for files as long as for a coffee cup to be set down.
"now" and "before" are the median of the faster half of the runs (the test window itself stops for 0.3 to 0.5 s at about every third drawing, also
with the add-on off); "all runs" is the plain median, without that choice. The verdict goes by "now".
The exit code is 1 when a step of a model of up to 5000 surfaces is over the second limit or gave a wrong result."""
import json
import sys

LIMITS = (                                   # (what the name of the step begins with or holds, immediate, acceptable); the first that fits counts
    ("one mouse step", 100, 250),
    ("a redraw", 50, 100),
    ("letting go", 200, 500),
    ("box pick", 500, 1500),
    ("pick everything", 500, 1500),
    ("pick nothing", 200, 500),
    ("add another", 200, 500),
    ("Pick CV", 200, 500),
    ("back to Pick Object", 200, 500),
    ("pick ", 200, 500),
    ("undo", 1000, 2000),
    ("redo", 1000, 2000),
    ("Controls on, all", 1000, 3000),
    ("Controls off, all", 1000, 3000),
    ("Controls", 200, 500),
    ("hide 500", 500, 1000),
    ("Hide Unselected", 500, 1000),
    ("show all", 500, 1000),
    ("hide ", 200, 500),
    ("layer", 200, 500),
    ("Zebra", 1000, 3000),
    ("Curvature Evaluation", 1000, 3000),
    ("Isophotes", 1000, 3000),
    ("scaled view on", 1000, 3000),
    (": build", 1000, 2000),
    (": a changed option", 1000, 2000),
    ("export", 10000, 30000),
    ("import", 20000, 60000),
    ("save", 1000, 5000),
    ("open", 5000, 15000),
)
ALONE = (("one mouse step", "move one object, a step"), ("undo", "undo it"), ("redo", "redo it"), ("pick one surface", "pick one object"), ("add another", "pick one object"),
         ("hide one", "hide one object"), ("layer off", "layer off"), ("layer on", "layer on"), (": build", "make an object"), ("Zebra", "another material on every surface"),
         ("Curvature Evaluation", "another material on every surface"), ("Isophotes", "another material on every surface"), ("a redraw", "a redraw"))


def first(table, name):
    return next((t[1:] for t in table if t[0] in name), None)


def table(after, before, n, md):
    rows, over = [], []
    a, b = after.get(n, {}), before.get(n, {})
    for name, d in a.items():
        lim = first(LIMITS, name)
        if name.startswith("Blender alone") or lim is None:
            continue
        own = first(ALONE, name)
        own = a.get("Blender alone: " + own[0]) or b.get("Blender alone: " + own[0]) if own else None
        ms = d["ms"]
        word = "WRONG" if not d["ok"] else "immediate" if ms <= lim[0] else "acceptable" if ms <= lim[1] else "TOO SLOW"
        if word in ("WRONG", "TOO SLOW"):
            over.append(name)
        f = lambda x: "-" if x is None else f"{x:.0f}"                          # noqa: E731
        rows.append((name, f"{lim[0]} / {lim[1]}", f(b.get(name, {}).get("ms")), f(ms), f(d.get("median")), f(own and own["ms"]),
                     f"{100 * d['surfcore_share']:.0f} %" if "surfcore_share" in d else "-", word))
    head = ("step (ms)", "limits", "before", "now", "all runs", "Blender alone", "Surfcore's share", "")
    if md:
        out = ["| " + " | ".join(r) + " |" for r in (head, ("---",) + ("---:",) * 6 + ("---",), *rows)]
    else:
        w = [max(len(r[i]) for r in (head, *rows)) for i in range(len(head))]
        out = ["  ".join(x.ljust(w[0]) if i == 0 else x.rjust(w[i]) if i < 7 else x for i, x in enumerate(r)) for r in (head, *rows)]
    print(f"\n{n} surfaces\n")
    print("\n".join(out))
    print(f"\n{len(rows)} steps: {sum(r[-1] == 'immediate' for r in rows)} immediate, {sum(r[-1] == 'acceptable' for r in rows)} acceptable, {len(over)} over the limit")
    return over


def main(argv):
    md = "--md" in argv
    only = argv[argv.index("--n") + 1] if "--n" in argv else None
    files = [x for x in argv if x.endswith(".json")]
    after, before = (json.load(open(f, encoding="utf-8")) for f in (files + files[:1])[:2])
    if len(files) < 2:
        before = {}
    bad = []
    for n in sorted(after, key=lambda x: int(x.split()[0])):
        if only is None or n == only:
            over = table(after, before, n, md)
            bad += over if int(n.split()[0]) <= 5000 else []
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
