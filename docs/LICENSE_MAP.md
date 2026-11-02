# License map

The owner approved MIT standalone geometry/domain and GPL-3.0-or-later Blender
application tooling. No single license overrides the per-directory split.

| Scope | SPDX license | Reason |
|---|---|---|
| crates/nurbs_kernel, crates/nurbs_domain, crates/nurbs_editing | MIT | Original standalone geometry/value layers |
| bindings/nurbs_python | MIT | Standalone Python interface to MIT geometry, with no Blender integration |
| typing_stubs/nurbs_native.pyi | MIT | First-party declarations of the existing PyO3 boundary |
| typing_stubs/bpy, typing_stubs/mathutils.pyi, typing_stubs/gpu, typing_stubs/gpu_extras, typing_stubs/blf.pyi | GPL-3.0-or-later | First-party narrow Blender adapter declarations; no external stub dependency |
| adapters/blender_nurbs, packages/nurbs_modeling, packages/nurbs_analysis, packages/nurbs_exchange | GPL-3.0-or-later | Blender/application tooling |
| tools and tests | GPL-3.0-or-later unless an explicit file header says otherwise | Development and application verification tooling |
| Original analytic fixture data | CC0-1.0 when explicitly dedicated | No external model datasets adopted |

Full project license texts live in LICENSES. Dependency notices retain their own
copyright and license terms. See DEPENDENCIES.md and the generated dependency
intake inventory for exact archives and hashes. No extension release is implied.

