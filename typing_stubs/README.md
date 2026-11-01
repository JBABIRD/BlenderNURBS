# M1 boundary declarations

These first-party stubs describe the API surface used by M1, not the whole Blender
SDK. They contain concrete return/argument types and no dynamic `Any` escape hatch.
They are static-analysis inputs only: `mypy_path` does not alter Python's runtime
import path, so these declarations can never replace Blender or the Rust extension.

- `nurbs_native.pyi` describes the existing immutable PyO3 API (MIT).
- `bpy/` and `mathutils.pyi` describe only the Blender calls used by this adapter
  (GPL-3.0-or-later). ID-property values use `object`, since the host can contain
  arbitrary unrelated data; the adapter narrows relevant metadata through checked
  text/scale/curve-data boundaries before using it.
- Blender's property-registration annotation remains eager at runtime. A
  `TYPE_CHECKING` branch describes the resulting string property to static tools;
  it does not remove or replace `EnumProperty` registration.

The real Blender/PyO3 contract probe lives in
`adapters/blender_nurbs/testing/typing_runtime.py`; the M1 integration suite also
checks operator creation, persistence, handlers and undo against the actual host.
Keep declarations and probes aligned when changing a public boundary. This is not
permission to replace precise declarations with blanket ignores or `Any`.
