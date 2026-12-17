# Security policy

Surfcore Surfacing is free open-source software (add-on GPL-3.0-or-later, native core Apache-2.0).

## Reporting a vulnerability

Please report security problems privately through GitHub's "Report a vulnerability" (Security tab of
the repository), not as a public issue. Include the Surfcore version, Blender version and, if possible,
the file that triggers the problem. Fixes are released as a new version; the release note names the
problem once it is fixed.

## Supported versions

Only the latest release receives fixes.

## What the add-on does (for IT departments)

The same holds for Surfcore Exchange (import and export only), which is built from the same modules.

- No network access of any kind; the extension manifest declares only the `files` permission.
- Reads files only when the user imports them (IGES, STEP, Alias wire); writes files only on IGES or wire export, to the
  path the user chooses (wire files go through a temporary folder that is deleted afterwards), plus a hash-verified copy of its own native module in the extension's user folder.
- No code execution from data (no `eval`, `exec`, `pickle`). Two programs are started, only for Alias `.wire` files on
  Windows and without a shell: the bundled helper `surfcore_wire.exe` and Autodesk's licensing tool (`list`, read only). The helper loads the
  installed Alias' own library, whose licensing may contact Autodesk as Alias does.
- Imported files are checked: malformed faces and curves are skipped with a warning (fuzz-tested).
- Each package is published with its SHA-256 (`*.zip.sha256`).

Details: `docs/security_review_2026-11-25.md`.
