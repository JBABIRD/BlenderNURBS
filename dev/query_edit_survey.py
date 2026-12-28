# SPDX-License-Identifier: GPL-3.0-or-later
"""Which tools does Query Edit open again? A survey over every tool that the smoke checks run, with the add-on of THIS working copy:

    python dev/query_edit_survey.py harvest FOLDER [word ...]   run the checks (a quick set that calls every operator twice; with
                                                                words: the checks with them) and keep a .blend of what tools leave
    python dev/query_edit_survey.py survey FOLDER [tool ...]    open each .blend, Query Edit its objects and write FOLDER/survey.json
    python dev/query_edit_survey.py table FOLDER                the table tool -> opens again / why not

For every object with history: the tool opens (in the file that was saved and loaded), it is the one that ran, with its options and
inputs, and nothing changes; one changed option changes the object in place (its name, no second object) and an offset or extrusion
built from it follows; with the inputs moved it has followed and opens as well. Background Blenders, five at a time (--jobs N).
Checks that read the view crash a background Blender: they are run alone then, and named.
"""
import json
import os
import re
import shutil
import subprocess      # nosec B404
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SMOKE = ROOT / "dev" / "smoke_test.py"
KEYS = ("sc_cv", "sc_surface", "sc_curve", "sc_trim", "sc_build", "sc_align", "sc_sblend", "sc_corner", "sc_blend", "sc_stitch",
        "sc_trim_history")


# --------------------------------------------------------------------------- outside Blender

def wanted(words):
    """The names of the checks to run: with the words in them, else enough to call every operator twice."""
    text = SMOKE.read_text(encoding="utf-8")
    name = {f: n for n, f in re.findall(r'\("([^"]+)", (t_\w+)\)', text)}
    body = {m[1]: m[0] for m in re.finditer(r'^def (t_\w+)\(.*?(?=^def |^class |\Z|^[A-Za-z_])', text, re.M | re.S) if m[1] in name}
    if words:
        return [n for f, n in name.items() if any(w.lower() in (n + " " + f).lower() for w in words)]
    ops = {}
    for f, b in body.items():
        for o in set(re.findall(r'bpy\.ops\.surfcore\.(\w+)', b)):
            ops.setdefault(o, set()).add(f)
    need, out = {o: min(2, len(v)) for o, v in ops.items()}, []
    while any(need.values()):
        best = max((f for f in body if f not in out), key=lambda f: sum(need[o] > 0 and f in v for o, v in ops.items()) / (len(body[f]) + 2000))
        out.append(best)
        for o, v in ops.items():
            need[o] -= need[o] > 0 and best in v
    return [name[f] for f in out]


def blender(tmp, label, what, job):
    """One background Blender with its own settings. Its output; `job` is read by the part below."""
    exe = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Blender Foundation" / ("Blender " + os.environ.get("SC_BLENDER", "5.3")) / "blender.exe"
    own = Path(tmp) / label
    (own / "cfg").mkdir(parents=True)
    (own / "t").mkdir()
    (own / "job.json").write_text(json.dumps({**job, "label": label}), encoding="utf-8")
    env = dict(os.environ, SURFCORE_ROOT=str(ROOT), SC_TREE=str(ROOT), BLENDER_USER_CONFIG=str(own / "cfg"), PYTHONUNBUFFERED="1",
               BLENDER_USER_EXTENSIONS=str(Path(tmp) / "ext"), TEMP=str(own / "t"), TMP=str(own / "t"), PYTHONIOENCODING="utf-8")
    out = subprocess.run([str(exe), "-b", "--python", str(Path(__file__).resolve()), "--", what, str(own / "job.json")], env=env,      # nosec B603
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    return out.stdout + out.stderr


def pool(tmp, what, items, jobs, job, size):
    """The items in parts of `size`; a part whose Blender crashed is run again one by one. The items that crash alone."""
    lost = []

    def part(label, some):
        text = blender(tmp, label, what, {**job, "items": some})
        if "RUN ENDED" in text:
            for ln in text.splitlines():
                if ln.startswith(("FAIL ", "SURVEY")):
                    print(ln[:300])
            return
        if len(some) == 1:
            lost.append(some[0])
            return
        for i, x in enumerate(some):
            part(f"{label}x{i}", [x])
    with ThreadPoolExecutor(jobs) as ex:
        for f in [ex.submit(part, f"{what[0]}{i}", items[i::max(1, -(-len(items) // size))]) for i in range(max(1, -(-len(items) // size)))]:
            f.result()
    return lost


def main(args):
    jobs = 5
    if "--jobs" in args:
        i = args.index("--jobs")
        jobs = int(args[i + 1])
        del args[i:i + 2]
    if len(args) < 2 or args[0] not in ("harvest", "survey", "table"):
        print(__doc__)
        return 2
    what, folder, words = args[0], Path(args[1]).resolve(), args[2:]
    folder.mkdir(parents=True, exist_ok=True)
    if what == "table":
        return table(folder)
    with tempfile.TemporaryDirectory(prefix="surfcore_survey_", ignore_cleanup_errors=True) as tmp:
        shutil.copytree(ROOT / "blender_addon" / "surfcore_surfacing", Path(tmp) / "ext" / "user_default" / "surfcore_surfacing",
                        ignore=shutil.ignore_patterns("__pycache__", "*.so"))
        if what == "harvest":
            for f in [*folder.glob("rows_*.json"), *folder.glob("*__*.blend")] if not words else []:
                f.unlink()
            lost = pool(tmp, what, wanted(words), jobs, {"folder": str(folder)}, 12)
            print("checks that crash in the background (run them in a window):", lost)
            return 0
        rows = [r for r in harvested(folder) if any(r["tool"].values()) and (not words or r["op"][9:] in words)]
        for f in folder.glob("result_*.json"):
            f.unlink()
        lost = pool(tmp, what, rows, jobs, {"folder": str(folder)}, 14)
        out = [x for f in folder.glob("result_*.json") for x in json.loads(f.read_text(encoding="utf-8"))]
        out += [{"op": r["op"], "case": r["case"], "ob": "", "kind": "", "problems": ["Blender crashed"]} for r in lost]
        (folder / "survey.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return table(folder)


def harvested(folder):
    return [r for f in sorted(folder.glob("rows_*.json")) for r in json.loads(f.read_text(encoding="utf-8"))]


def table(folder):
    """tool | history it leaves | Query Edit"""
    res = json.loads((folder / "survey.json").read_text(encoding="utf-8")) if (folder / "survey.json").exists() else []
    bad = 0
    for op in sorted({r["op"] for r in harvested(folder)}):
        mine = [r for r in harvested(folder) if r["op"] == op]
        kinds = sorted({k for r in mine for n, k in r["spec"].items() if k})
        got = [x for x in res if x["op"] == op]
        if not got:
            print(f"| {op[9:]} | {', '.join(kinds) or '-'} | no history |")
            continue
        wrong = sorted({f"{x['kind']}: {p}" for x in got for p in x["problems"]})
        bad += bool(wrong)
        print(f"| {op[9:]} | {', '.join(kinds)} | " + (f"opens ({len(got)} objects)" if not wrong else "; ".join(wrong)[:600]) + " |")
    print(f"{bad} tools with problems")
    return 0


# --------------------------------------------------------------------------- in Blender

def values(v):
    return v.to_list() if hasattr(v, "to_list") else v


def state(tool=False):
    """What every object is: its CVs, knots, trims, histories, place; a mesh's points."""
    import zlib
    import bpy
    import numpy as np
    out = {}
    for o in bpy.data.objects:
        if o.get("sc_display"):
            continue
        s = {k: values(o[k]) for k in (*KEYS, *(("sc_tool",) if tool else ())) if k in o}
        s["at"] = [round(x, 9) for r in o.matrix_world for x in r]
        if o.type == 'MESH' and "sc_cv" not in o:
            c = np.empty(3 * len(o.data.vertices), dtype=np.float32)
            o.data.vertices.foreach_get("co", c)
            s["mesh"] = (len(o.data.polygons), zlib.crc32(c.tobytes()))
        if "sc_stitch" in o:                                # (a seam is the pieces in its group)
            s["pieces"] = [[values(c.get("sc_cv")), c.get("sc_trim")] for c in o.children]
        out[o.name] = s
    return out


def kind(o):
    return "surface" if "sc_surface" in o else "curve" if "sc_curve" in o else o.type.lower()


def harvest(job, M, root):
    """Run the checks with every operator watched: what it made or changed goes into a .blend and a row."""
    import bpy
    hi = sys.modules[M + ".history"]
    rows, seen, depth = [], {}, [0]

    def watch(cls):
        idname, orig = "surfcore." + cls.__name__[len("SURFCORE_OT_"):], cls.execute

        def execute(self, context):
            if depth[0] or getattr(self, "sc_reopen", "") or getattr(self, "sc_options_only", False):
                return orig(self, context)
            depth[0] += 1
            try:
                mode, was = context.mode, state(True)
                r = orig(self, context)
                if 'FINISHED' not in r:
                    return r
                now, D = state(True), bpy.data.objects
                made, changed = [n for n in now if n not in was], [n for n in now if n in was and now[n] != was[n]]
                if not made and not changed:
                    return r
                spec = {n: hi.history_kind(D[n]) for n in made + changed}
                sig = json.dumps([sorted({(kind(D[n]), str(spec[n])) for n in ns}) for ns in (made, changed)])
                c = seen.setdefault(idname, {})
                c[sig] = c.get(sig, 0) + 1
                if c[sig] > 2 or sum(min(v, 2) for v in c.values()) > 8:
                    return r
                rows.append({"case": f"{idname[9:]}__{job['label']}_{len(rows)}", "op": idname, "mode": mode, "spec": spec,
                             "made": made, "changed": changed, "options": hi.tool_options(self),
                             "tool": {n: json.loads(D[n]["sc_tool"])["op"] if "sc_tool" in D[n] and hi.has_tool(D[n]) else None for n in made + changed}})
                if mode == 'OBJECT' and any(rows[-1]["tool"].values()):
                    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(job["folder"], rows[-1]["case"] + ".blend"), copy=True, compress=False)
                with open(os.path.join(job["folder"], f"rows_{job['label']}.json"), "w", encoding="utf-8") as f:
                    json.dump(rows, f)
                return r
            finally:
                depth[0] -= 1
        cls.execute = execute

    def below(c):
        for s in c.__subclasses__():
            yield s
            yield from below(s)
    for c in set(below(bpy.types.Operator)):
        if c.__name__.startswith("SURFCORE_OT_") and hasattr(c, "execute") and 'UNDO' in getattr(c, "bl_options", ()) \
                and hasattr(bpy.types, c.__name__):
            watch(c)
    for o in [o for o in bpy.data.objects if o.name == "Cube"]:
        bpy.data.objects.remove(o)
    g = {"__name__": "__smoke__", "SMOKE_ONLY": job["items"], "M": M, "root": root, "sc": root.sc, "TREE": str(ROOT)}
    with bpy.context.temp_override(window=bpy.context.window_manager.windows[0]):
        exec(compile(SMOKE.read_text(encoding="utf-8"), str(SMOKE), "exec"), g)      # nosec (our own checks)


def variants(hi, op, options):
    """(option, changed options) of the visible options of a tool, the ones likely to change its shape first."""
    props, out = hi._props(op), []
    for p in props:
        n = p.identifier
        if n not in options or p.is_hidden or getattr(p, "is_array", False) or re.search("history|auto_update|^update$|metadata|check|show|chain|locator", n):
            continue
        v = options[n]
        if p.type == 'FLOAT':
            for rank, x in ((0, v * 1.2), (3, v * 0.8)) if abs(v) > 1e-9 else ((2, 0.002), (4, 0.2)):
                out.append((rank, n, max(p.hard_min, min(p.hard_max, x))))
        elif p.type == 'INT':
            out.append((1, n, max(p.hard_min, min(p.hard_max, v + 1))))
        elif p.type == 'BOOLEAN':
            out.append((2, n, not v))
        elif p.type == 'ENUM' and not p.is_enum_flag:
            out += [(2, n, e.identifier) for e in p.enum_items if e.identifier != v][:2]
    return [(n, {**options, n: x}) for _r, n, x in sorted(out, key=lambda q: q[0]) if x != options[n]]


def again(hi, ob, options):
    """The opened tool run with other options, as its options window does."""
    import bpy
    rec = json.loads(ob["sc_tool"])
    data = {"ob": ob.name, "first": False, "gone": rec.get("gone", []), **{q: rec.get(q) for q in ("obs", "edges", "order", "where")}}
    fn = getattr(bpy.ops.surfcore, rec["op"].split(".")[1])
    return fn('EXEC_DEFAULT', sc_reopen=json.dumps(data), **hi.to_call(rec["op"], options))


def shape(s):
    return {k: v for k, v in s.items() if k in ("sc_cv", "sc_surface", "sc_curve", "sc_trim", "at", "mesh", "pieces")}


def size(o):
    """How large an object is (a cage without its controls has no vertices: from its stored CVs)."""
    import numpy as np
    flat = list(o["sc_cv"]) if "sc_cv" in o else [x for c in o.bound_box for x in c]
    P = np.array(flat, dtype=float).reshape(-1, 3)
    return max(float(np.ptp(P, axis=0).max()), 1e-5) if len(P) else 1e-5


def roots(names):
    """What these objects are built from in the end: the objects without history above them (a curve on surface: its surface)."""
    import bpy
    out, todo, seen = [], list(names), set()
    while todo:
        n = todo.pop(0)
        o = bpy.data.objects.get(n)
        if o is None or n in seen:
            continue
        seen.add(n)
        up = [json.loads(o["sc_cos"]).get("surface")] if "sc_cos" in o else []
        for key in ("sc_build", "sc_sblend", "sc_corner", "sc_stitch"):
            sp = json.loads(o[key]) if key in o else {}
            up += [*sp.get("curves", []), *sp.get("surfaces", []), *sp.get("meshes", []), *sp.get("blends", []), sp.get("source"), sp.get("a"), sp.get("b")]
        up = [u for u in up if u and u != n]
        if up:
            todo += up
        else:
            out.append(n)
    return out


def follower(ob):
    """Something built from `ob`: an offset of a surface, an extrusion of a curve. Its name, or None."""
    import bpy
    ob = next((c for c in ob.children if "sc_surface" in c), ob) if "sc_stitch" in ob else ob
    seen = set(bpy.data.objects.keys())
    for o in bpy.context.selected_objects:
        o.select_set(False)
    ob.hide_set(False)
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    sys.modules["bl_ext.user_default.surfcore_surfacing"].remember_selection(bpy.context.view_layer)
    far = size(ob)
    try:
        if "sc_surface" in ob:
            bpy.ops.surfcore.object_offset('EXEC_DEFAULT', distance=0.01 * far)
        elif "sc_curve" in ob:
            bpy.ops.surfcore.extrude('EXEC_DEFAULT', direction="Z", distance=0.1 * far)
    except RuntimeError:
        pass
    new = [o.name for o in bpy.data.objects if o.name not in seen and not o.get("sc_display") and "sc_build" in o]
    return new[0] if new else None


def look(hi, row, name):
    """The three questions about one object of a case. (problems, notes)"""
    import bpy
    path = os.path.join(row["folder"], row["case"] + ".blend")
    bad, note = [], {}                              # (no bpy.data.objects kept: a loaded file frees it)

    def load():
        bpy.ops.wm.open_mainfile(filepath=path)
        bpy.context.view_layer.update()
        return bpy.data.objects[name]

    def opens(when):
        ob = bpy.data.objects[name]
        rec, was = json.loads(ob["sc_tool"]), state()
        if not hi.reopen(bpy.context, ob):
            bad.append(f"{when}not opened ({hi._last['refused']})")
            return False
        now, new = state(), json.loads(bpy.data.objects[name]["sc_tool"])
        if new["op"] != rec["op"]:
            bad.append(f"{when}{new['op']} opens")
        seen = {p.identifier for p in hi._props(rec["op"]) if not p.is_hidden}      # (a hidden one may tell the same in other words)
        off = [k for k, v in rec["options"].items() if k in seen and not hi._same(v, new["options"].get(k))]
        if off or [rec["obs"], rec["edges"]] != [new["obs"], new["edges"]]:
            bad.append(f"{when}opens with other options or inputs: {off}")
        differ = sorted({k for n in {*was, *now} for k in {*was.get(n, {}), *now.get(n, {})} if was.get(n, {}).get(k) != now.get(n, {}).get(k)})
        if differ:
            bad.append(f"{when}opening changes {differ} of {[n for n in {*was, *now} if was.get(n) != now.get(n)][:3]}")
        return True
    ob = load()
    rec = json.loads(ob["sc_tool"])
    own = name in rec["obs"]
    if not opens(""):
        return bad, note
    # another option
    fol = follower(bpy.data.objects[name]) if not own or "sc_surface" in ob else None
    done, tried = None, []
    for opt, options in variants(hi, rec["op"], json.loads(bpy.data.objects[name]["sc_tool"])["options"])[:14]:
        was = state()
        try:
            r = again(hi, bpy.data.objects[name], options)
        except (RuntimeError, TypeError) as e:
            r = {str(e).strip().splitlines()[-1]}
        bpy.context.view_layer.update()
        now = state()
        if name not in now:
            bad.append(f"option {opt}: the object is gone")
            return bad, note
        if 'FINISHED' not in r:
            tried.append(f"{opt} {sorted(r)}")
            if was != now:
                bad.append(f"option {opt} refused, yet something changed")
            continue
        if shape(was[name]) == shape(now[name]):
            tried.append(f"{opt}: the same shape")
            continue
        done = opt
        run = lambda n: json.loads(bpy.data.objects[n].get("sc_tool", "{}")).get("run")
        family = {n for n in now if n != name and run(n) == run(name)}
        extra = [n for n in now if n not in was and n not in family and "sc_build" in now[n]]
        if extra:
            bad.append(f"option {opt}: second object {extra[:2]}")
        if fol:
            report = str(bpy.data.objects[fol].get("sc_report", "")) if fol in now else "gone"
            if fol not in now or (shape(was[fol]) == shape(now[fol]) and not report.startswith("History")):
                bad.append(f"option {opt}: what is built from it does not follow ({report})")
        break
    note.update(option=done, tried=tried, follower=bool(fol))
    if done is None and not any(x.endswith("same shape") for x in tried) and tried:
        bad.append("no option can be changed: " + "; ".join(tried)[:200])
    # its inputs moved (all they come from, together, so that the tool still has its result)
    ob = load()
    inputs = [n for n in roots([name]) if n != name]
    if not inputs or own:
        return bad, note
    d = 0.013 * max(size(bpy.data.objects[n]) for n in inputs)
    was = state()
    for n in inputs:
        if bpy.data.objects[n].parent is None or bpy.data.objects[n].parent.name not in inputs:
            o = bpy.data.objects[n]
            m = o.matrix_world.copy()
            m.translation += type(m.translation)((d, 0.7 * d, 0.4 * d))
            o.matrix_world = m
    bpy.context.view_layer.update()
    bpy.context.view_layer.update()
    if shape(was[name]) == shape(state()[name]):
        bad.append("inputs moved: it does not follow")
    report = str(bpy.data.objects[name].get("sc_report", ""))
    if report.startswith("History"):
        bad.append(f"inputs moved: {report}")
    opens("inputs moved: ")
    return bad, note


def survey(job, M, root):
    import traceback
    hi = sys.modules[M + ".history"]
    out = []
    for row in job["items"]:
        row["folder"] = job["folder"]
        done = set()
        for n, t in row["tool"].items():
            if t != row["op"] or row["spec"][n] in done:
                continue
            done.add(row["spec"][n])
            try:
                bad, note = look(hi, row, n)
            except Exception as e:
                bad, note = [f"{type(e).__name__}: {e}"], {"trace": traceback.format_exc(limit=4)}
            out.append({"op": row["op"], "case": row["case"], "ob": n, "kind": row["spec"][n], "problems": bad, **note})
            print("SURVEY", row["case"], n, bad or "ok", flush=True)
            with open(os.path.join(job["folder"], f"result_{job['label']}.json"), "w", encoding="utf-8") as f:
                json.dump(out, f)


def inside(what, path):
    import traceback
    import addon_utils
    M = "bl_ext.user_default.surfcore_surfacing"
    addon_utils.enable(M, default_set=True)
    with open(path, encoding="utf-8") as f:
        job = json.load(f)
    try:
        {"harvest": harvest, "survey": survey}[what](job, M, sys.modules[M])
    except BaseException:
        traceback.print_exc()
    print("RUN ENDED", flush=True)


if __name__ == "__main__":
    if "--" in sys.argv and "bpy" in sys.modules:
        inside(*sys.argv[sys.argv.index("--") + 1:][:2])
    else:
        sys.exit(main(sys.argv[1:]))
