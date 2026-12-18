# Alias .wire import and export (not in the add-ons)

Taken out of Surfcore Surfacing and Surfcore Exchange in v0.442.0; the code is kept here in working order. It reads and writes
.wire files through the OpenModel interface of an installed Alias (Windows, Alias 2027.1 or newer, with its licence).

- `surfcore_wire.cpp`, `build_wire.cmd`: the helper program (Apache-2.0), built into `addon/surfcore_wire.exe`.
- `addon/wirefile.py` (both add-ons), `addon/wireio.py` (Surfcore Surfacing), `addon/exchange_wireio.py` (Surfcore Exchange):
  GPL-3.0-or-later.

Tests: `python dev/test_wire.py [folder]` and `python dev/test_exchange.py --wire` put these files into a temporary copy of the
add-on. To put .wire back for good: copy the files into the add-on's folder, and call `register()` / `unregister()` of `wireio`
(or `exchange_wireio`) in its `__init__.py`.
