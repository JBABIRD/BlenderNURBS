# SPDX-License-Identifier: GPL-3.0-or-later
"""Loading the Rust core (surfcore_py). Shared with Surfcore Exchange (import / export only)."""
import os
import sys

import bpy


def load_native():
    """Load the Rust core from a private copy in the user's extension folder.

    Windows keeps a loaded .pyd locked, so loading a copy leaves the packaged file free:
    an update can replace it and a reload of the add-on picks up the new core
    without restarting Blender. The copy is named after the source's content hash, is
    written under a temporary name and moved into place atomically, and an existing
    copy is only loaded when its hash matches the shipped file (never trusted blindly)."""
    import hashlib
    import importlib.util
    import shutil
    import tempfile
    from .system import native_name, package_name
    name = native_name()
    src = os.path.join(os.path.dirname(__file__), name)
    if not os.path.isfile(src):
        raise ImportError(f"surfcore: this package has no core for this computer ({sys.platform}): install the package whose name ends in "
                          + package_name())

    def digest(path):
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()

    want = digest(src)
    try:
        base = bpy.utils.extension_path_user(__package__, path="native", create=True)
    except Exception:
        base = ""
    if not base:  # fallback: a per-user folder, never a shared predictable temp path
        base = os.path.join(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir(), "surfcore_native")
        os.makedirs(base, exist_ok=True)
    folder = os.path.join(base, want[:24])
    dst = os.path.join(folder, name)
    if not (os.path.isfile(dst) and digest(dst) == want):
        os.makedirs(folder, exist_ok=True)
        tmp = f"{dst}.{os.getpid()}.tmp"
        try:
            shutil.copyfile(src, tmp)
            os.replace(tmp, dst)  # may fail while an older instance has the file loaded: verify below
        except OSError:
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
        if not (os.path.isfile(dst) and digest(dst) == want):
            raise ImportError("surfcore: could not make a verified copy of " + name)
    # tidy: drop older copies that are not loaded (a locked file just fails and is left alone)
    try:
        for d in os.listdir(base):
            if d != os.path.basename(folder):
                shutil.rmtree(os.path.join(base, d), ignore_errors=True)
    except OSError:
        pass
    spec = importlib.util.spec_from_file_location("surfcore_py", dst)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
