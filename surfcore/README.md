# surfcore

Open-source NURBS core for an Alias-style Class-A surfacing add-on for Blender.
Rust, no dependencies, Apache-2.0.

## What v0.1 does

| Module | Contents |
| --- | --- |
| `basis` | Knot vectors, span search, basis functions and derivatives (any degree) |
| `curve` | NURBS curves: evaluation, derivatives (rational), curvature, torsion, dκ/ds, knot insertion, reversal, curvature comb, closest point |
| `surface` | NURBS surfaces: mixed partial derivatives (rational), normal / Gaussian / mean curvature, edge curves, reorientation, tessellation |
| `continuity` | Curve joints G0–G3; surface edges G0–G2, sampled along the edge |
| `align` | Align a slave curve or surface to a master at G0, G1, G2 or G3 by solving its first control rows (beta constraints; defaults keep the slave's own tangent length) |
| `iges` | IGES 5.3 export, entities 126 (curve) and 128 (surface), millimetres |

## Build and test

```
cargo test
cargo run --example alias_check -- alias_check
python3 tools/iges_check.py alias_check/*.igs
```

On Windows, Rust uses the MSVC toolchain that comes with Visual Studio.

## Checking in Alias (P0 gate)

`alias_check` writes IGES files with a known expected verdict, plus `EXPECTED.md`.

1. In Alias: File > Import, choose each `.igs` file.
2. Evaluate > Continuity > Surface Continuity (curves: Curve Continuity) on the MASTER/SLAVE edge.
3. Set the Construction Options tolerances in Alias, and the same numbers in `Tolerances`.
4. Record Alias's label (P / T / C) next to `EXPECTED.md`.

The gate passes when Alias and surfcore agree on every file, **including the
negative controls** (`00` has a gap, `01` is position only, `02` is tangent
but not curvature continuous). A checker that passes everything proves nothing.

`tools/iges_check.py` is a second, independent reader: it parses the IGES
text, evaluates with its own Cox–de Boor code and measures continuity by
finite differences. It shares no code with the crate.

## Limits of v0.1

- Surface Align needs both surfaces non-rational and compatible along the shared
  edge (same degree, knots and point count). Knot insertion exists for curves;
  making surfaces compatible is next.
- Surface continuity is reported up to G2 (Alias also reports P/T/C).
- No trimming, intersection, fillets or STEP yet (planned via Open CASCADE).
- `Tolerances::default()` values are placeholders until copied from Alias.
- No Python bindings yet: the PyO3/maturin crate is built on the laptop
  (downloads were blocked where v0.1 was written).

## License

Apache-2.0 (SPDX header in every file). Add the full license text from
https://www.apache.org/licenses/LICENSE-2.0.txt as `LICENSE` before publishing.
