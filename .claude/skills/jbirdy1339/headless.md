# Running without a window

Needs Python 3.13, Rust and about 1 GB of disk. Nothing here changes the working copy.

```sh
python3.13 -m venv /tmp/sm/venv && /tmp/sm/venv/bin/pip install "bpy==5.2.*" numpy
mkdir -p /tmp/sm/ext/user_default /tmp/sm/cfg
cp -r blender_addon/surfcore_surfacing /tmp/sm/ext/user_default/
cargo build --release --manifest-path surfcore-py/Cargo.toml --target-dir /tmp/sm/target
cp /tmp/sm/target/release/libsurfcore_py.so /tmp/sm/ext/user_default/surfcore_surfacing/surfcore_py.abi3.so
sed -i 's/platforms = \[/&"linux-x64", /' /tmp/sm/ext/user_default/surfcore_surfacing/blender_manifest.toml
export BLENDER_USER_EXTENSIONS=/tmp/sm/ext BLENDER_USER_CONFIG=/tmp/sm/cfg
/tmp/sm/venv/bin/python build_my_model.py
```

- The manifest line is needed because the add-on names only Windows as its platform; without it Blender refuses to load it.
- Do not name a script like a module of Python's (`re.py`, `json.py`): Blender crashes on import.
- Anything that reads the 3D view or draws with the GPU (picking tools, viewport shading) ends the process with a crash.
  `sm.render` uses Cycles on the CPU and works.
- Blender keeps one scene per process: run variants as separate processes, side by side.
