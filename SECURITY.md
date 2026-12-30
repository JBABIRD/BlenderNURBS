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
- Reads IGES, STEP and settings files only when the user picks them. By itself it reads only its own settings and, for the marking menus,
  the profile of an installed Alias (on this computer, nothing is sent anywhere). Writes files on
  export, to the path the user chooses, its settings and the optional shader library in Blender's user folders, a small picture in the
  temp folder, and a hash-verified copy of its own native module in the extension's user folder.
- No code execution from data (no `eval`, `exec`, `pickle`), and no other program is started.
- Settings files can only start Surfcore's own commands and a short fixed list of Blender's.
- Imported files are checked: malformed faces and curves are skipped with a warning (fuzz-tested).
- Each package is published with its SHA-256 (`*.zip.sha256`) and the list of its software parts (`*.zip.cdx.json`, CycloneDX 1.6).

Details: `docs/security_review_2026-12-30.md`.
