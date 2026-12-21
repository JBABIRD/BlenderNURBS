# Third-party notices

Surfcore's own code is licensed as follows (texts in this folder):

| Part | Licence |
|---|---|
| Blender add-ons (`blender_addon/`, Python) and the dev tools | GPL-3.0-or-later (`GPL-3.0-or-later.txt`) |
| Rust core (`surfcore/`) and its Python bridge (`surfcore-py/`) | Apache-2.0 (`Apache-2.0.txt`) |

Each source file names its licence in an `SPDX-License-Identifier` line.

## Code compiled into the native module

The packages in `releases/` contain the native module `surfcore_py.pyd` (Windows) or `surfcore_py.abi3.so`
(macOS), built from `surfcore/` and `surfcore-py/`. Besides Surfcore's own code it contains the following
third-party code. The Rust core itself has no dependencies.

| Component | Version | Licence | Copyright | Source |
|---|---|---|---|---|
| pyo3 | 0.30.1 | MIT OR Apache-2.0 | 2017-present PyO3 Project and Contributors | https://github.com/pyo3/pyo3 |
| pyo3-ffi | 0.30.1 | MIT OR Apache-2.0 | 2017-present PyO3 Project and Contributors | https://github.com/pyo3/pyo3 |
| libc | 0.2.191 | MIT OR Apache-2.0 | The Rust Project Developers | https://github.com/rust-lang/libc |
| once_cell | 1.21.4 | MIT OR Apache-2.0 | Aleksey Kladov | https://github.com/matklad/once_cell |
| Rust standard library | as of the Rust toolchain used | MIT OR Apache-2.0 | The Rust Project Developers | https://github.com/rust-lang/rust |

Each of these may be used under either licence; the texts are `MIT.txt` and `Apache-2.0.txt` in this folder.
None of them carries a NOTICE file.

Crates used only while building (procedural macros and build scripts: pyo3-macros, pyo3-macros-backend,
pyo3-build-config, proc-macro2, quote, syn, unicode-ident, heck, target-lexicon) are not part of the module.

The list is taken from `cargo tree -e normal,no-proc-macro` for the targets `x86_64-pc-windows-msvc` and
`aarch64-apple-darwin`; it is the same for both. Check it again when `surfcore-py/Cargo.toml` changes.
