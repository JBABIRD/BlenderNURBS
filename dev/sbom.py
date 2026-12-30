# SPDX-License-Identifier: GPL-3.0-or-later
"""The list of software parts of a package (SBOM, CycloneDX 1.6 as JSON), written next to it by the package stage of release.py:
    python dev/sbom.py PACKAGE.zip ...        writes PACKAGE.zip.cdx.json
Taken from Cargo.lock through `cargo metadata` for the system the package is for. What is only used while building (macros, build scripts)
is listed with the scope "excluded": it is not in the package. Checked by `python dev/sbom.py --check FILE.cdx.json ...`: every part of
the lock file is there, and the package beside it has the checksum named in it."""
import datetime
import hashlib
import json
import re
import shutil
import subprocess
import sys
import uuid
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "surfcore-py"
TARGETS = {"windows-x64": "x86_64-pc-windows-msvc", "macos-arm64": "aarch64-apple-darwin"}
REPO = "https://github.com/JBABIRD/BlenderNURBS"
NAMES = {"surfcore_surfacing": "Surfcore Surfacing", "surfcore_exchange": "Surfcore Exchange"}


def _run(name, *args):
    exe = shutil.which(name) or str(Path.home() / ".cargo" / "bin" / name)
    return subprocess.run([exe, *args], cwd=CRATE, capture_output=True, text=True, encoding="utf-8", check=True).stdout


def checksums():
    """{(crate, version): SHA-256 of the crate file} of the lock file; None for Surfcore's own."""
    out = {}
    for block in (CRATE / "Cargo.lock").read_text(encoding="utf-8").split("[[package]]")[1:]:
        at = dict(re.findall(r'^(name|version|checksum) = "([^"]+)"', block, re.M))
        out[at["name"], at["version"]] = at.get("checksum")
    return out


def crates(target):
    """[(package of cargo metadata, True when it is in the native module)] and {id: [ids it needs]} for one system."""
    d = json.loads(_run("cargo", "metadata", "--format-version", "1", "--locked", "--filter-platform", target))
    packs = {p["id"]: p for p in d["packages"]}
    nodes = {n["id"]: n for n in d["resolve"]["nodes"]}
    macro = {i for i, p in packs.items() if any("proc-macro" in t["kind"] for t in p["targets"])}
    inside, todo = set(), [d["resolve"]["root"]]
    while todo:
        i = todo.pop()
        if i in inside or i in macro:
            continue
        inside.add(i)
        todo += [x["pkg"] for x in nodes[i]["deps"] if any(k["kind"] is None for k in x["dep_kinds"])]
    return [(packs[i], i in inside) for i in sorted(nodes, key=lambda i: packs[i]["name"])], {i: [x["pkg"] for x in n["deps"]] for i, n in nodes.items()}


def sbom(zip_path):
    zip_path = Path(zip_path)
    m = re.fullmatch(r"(surfcore_\w+)-(\d+\.\d+\.\d+)-([a-z0-9-]+)\.zip", zip_path.name)
    if not m:
        raise ValueError(f"not a package of Surfcore: {zip_path.name}")
    edition, version, system = m.groups()
    digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    with zipfile.ZipFile(zip_path) as z:
        native = [n for n in z.namelist() if n.startswith("surfcore_py.")]
        native = [(n, hashlib.sha256(z.read(n)).hexdigest()) for n in native]
    packs, needs = crates(TARGETS[system])
    sums, refs, parts = checksums(), {}, []
    for p, inside in packs:
        ref = refs[p["id"]] = f"pkg:cargo/{p['name']}@{p['version']}"
        part = {"type": "library", "bom-ref": ref, "name": p["name"], "version": p["version"], "scope": "required" if inside else "excluded",
                "licenses": [{"expression": p["license"].replace("/", " OR ")}]}
        if sums.get((p["name"], p["version"])):                     # from crates.io; Surfcore's own have none
            part["hashes"] = [{"alg": "SHA-256", "content": sums[p["name"], p["version"]]}]
            part["purl"] = ref
        if p.get("repository"):
            part["externalReferences"] = [{"type": "vcs", "url": p["repository"]}]
        parts.append(part)
    rust = _run("rustc", "--version").split()[1]
    parts.append({"type": "library", "bom-ref": "rust-std", "name": "Rust standard library", "version": rust, "scope": "required",
                  "licenses": [{"expression": "MIT OR Apache-2.0"}], "externalReferences": [{"type": "vcs", "url": "https://github.com/rust-lang/rust"}]})
    for name, sha in native:
        parts.append({"type": "file", "bom-ref": "native", "name": name, "hashes": [{"alg": "SHA-256", "content": sha}],
                      "licenses": [{"expression": "Apache-2.0"}]})
    own = next(r for r in refs.values() if r.startswith("pkg:cargo/surfcore-py@"))
    links = [{"ref": "package", "dependsOn": ["native"]}, {"ref": "native", "dependsOn": [own, "rust-std"]}]
    links += [{"ref": refs[i], "dependsOn": sorted(refs[x] for x in xs)} for i, xs in needs.items()]
    return {"bomFormat": "CycloneDX", "specVersion": "1.6", "serialNumber": f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_URL, REPO + '#' + digest)}",
            "version": 1,
            "metadata": {"timestamp": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                         "component": {"type": "application", "bom-ref": "package", "name": NAMES[edition], "version": version,
                                       "description": f"Blender extension, package for {system}: {zip_path.name}",
                                       "hashes": [{"alg": "SHA-256", "content": digest}], "licenses": [{"expression": "GPL-3.0-or-later"}],
                                       "externalReferences": [{"type": "vcs", "url": REPO}]}},
            "components": parts, "dependencies": links}


def write(zip_path):
    out = Path(str(zip_path) + ".cdx.json")
    out.write_text(json.dumps(sbom(zip_path), indent=1) + "\n", encoding="utf-8", newline="\n")
    return out


def check(path):
    """What is wrong with a written list; empty when all is well."""
    path = Path(path)
    d, bad = json.loads(path.read_text(encoding="utf-8")), []
    here = {(c["name"], c.get("version")) for c in d["components"]}
    system = next(s for s in TARGETS if s in path.name)
    bad += [f"{p['name']} {p['version']} is missing" for p, _ in crates(TARGETS[system])[0] if (p["name"], p["version"]) not in here]
    bad += [f"{c['name']} has no licence" for c in d["components"] if not c.get("licenses")]
    pack = path.with_name(path.name[:-len(".cdx.json")])
    if hashlib.sha256(pack.read_bytes()).hexdigest() != d["metadata"]["component"]["hashes"][0]["content"]:
        bad.append("another checksum than the package")
    known = {c["bom-ref"] for c in d["components"]} | {"package"}
    bad += [f"unknown part {x}" for k in d["dependencies"] for x in (k["ref"], *k["dependsOn"]) if x not in known]
    return bad


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["--check"]:
        wrong = [f"{a}: {b}" for a in args[1:] for b in check(a)]
        print("\n".join(wrong) or f"{len(args) - 1} list(s) in order")
        sys.exit(bool(wrong))
    for a in args:
        print(write(a))
