# Contributing to Surfcore

Questions, bug reports and ideas: open an [issue](https://github.com/JBABIRD/BlenderNURBS/issues), in English or German. Security problems:
privately, see [SECURITY.md](SECURITY.md).

## Changes to the code

1. Fork the repository, work on a branch made from `surfcore`, and open a pull request against `surfcore`. For something larger, open an issue first.
2. Every push and pull request runs the tests that need no Blender, the security checks and a build of the packages
   (`.github/workflows/build.yml`). They have to pass.

What a change needs:

- **Behaviour**: a tool behaves like the Alias tool of the same name: compare in Alias where possible, keep Alias' option defaults. Say what
  was compared and what was not. Never copy from Alias: no code, no library content, nothing decompiled.
- **Tests**: a new tool or a major new function comes with an automatic test: a check in `dev/smoke_test.py`, a plain test `dev/test_*.py` for
  maths without Blender, or a Rust test in `surfcore/tests/`. A fixed bug gets a check that fails without the fix. Lengths in checks
  are real lengths (metre and millimetre scenes).
- **Code**: an `SPDX-License-Identifier` line in every file (add-on GPL-3.0-or-later, Rust Apache-2.0); lines up to 150 characters. The Rust core has
  no dependencies and no `unsafe`; the add-on needs nothing but Blender's own Python modules.
- **Security**: no network access, no `eval` / `exec` / `pickle`, no other programs started; files are untrusted input, their readers need a test with
  damaged files; commands named in a file are only started from a fixed list.
- **No personal or confidential data**: no customer geometry, names or paths of a computer.

## Running the tests

| Tests | Command |
|---|---|
| Rust core | `cargo test --release` in `surfcore/` |
| Readers against damaged files | `SURFCORE_FUZZ_ITERS=5000 cargo test --release --test fuzz_readers` in `surfcore/` |
| Python maths, without Blender (needs numpy) | `python dev/run_plain_tests.py` |
| The add-on inside Blender, all or some checks | `python dev/release.py --only smoke`; `python dev/run_checks.py "name of a check"` (`--list word` finds names) |
| Known vulnerabilities, Python scan | `cargo audit` in `surfcore-py/`; `bandit -r blender_addon` |

Building: see "Build" in the [README](README.md).

By contributing you agree that your work is published under the licence of the part it belongs to.
