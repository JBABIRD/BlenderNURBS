# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure numeric intent/session orchestration. All geometry arithmetic is native."""

from dataclasses import dataclass

import nurbs_native as native

Fields = tuple[str, str, str]


@dataclass(frozen=True)
class Intent:
    fields: Fields = ("", "", "")
    absolute: bool = False


class Session:
    def __init__(
        self, base: bytes, refs: tuple[tuple[str, int], ...], primary: tuple[str, int]
    ) -> None:
        self.base = native.CvEditBase(base, refs, primary)
        self.sequence = 0
        self.intent = Intent()
        self.draft: native.CvEditDraft | None = None
        self.valid = False
        self.error = ""
        self.closed = False

    def update(self, intent: Intent) -> bool:
        if self.closed:
            raise ValueError("Numeric edit session is closed")
        self.sequence += 1
        self.intent = intent
        self.valid = False
        try:
            draft = self.base.text(intent.fields, (True, True, True), absolute=intent.absolute)
        except (ValueError, ArithmeticError, RuntimeError) as exc:
            self.error = ": ".join(str(part) for part in exc.args)
            return False
        self.draft = draft
        self.valid = True
        self.error = ""
        return True

    def reject_preview(self, message: str) -> None:
        self.valid = False
        self.error = message

    def prepare(self, current: bytes, latest: Intent) -> bytes:
        # Confirm always flushes the latest fields synchronously, never an old draft.
        if not self.update(latest) or self.draft is None:
            raise ValueError(self.error)
        try:
            return self.draft.prepare(current)
        except (ValueError, ArithmeticError, RuntimeError) as exc:
            self.valid = False
            self.error = ": ".join(str(part) for part in exc.args)
            raise

    def close(self) -> None:
        self.closed = True
        self.valid = False
        self.draft = None
