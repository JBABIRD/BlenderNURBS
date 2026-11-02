# SPDX-License-Identifier: GPL-3.0-or-later
"""Native-backed orchestration tests without Blender or shared arithmetic."""

import importlib.util
import sys
from pathlib import Path

import nurbs_native as native
import pytest

path = Path(__file__).resolve().parents[1] / "adapters/blender_nurbs/cv_session.py"
spec = importlib.util.spec_from_file_location("cv_numeric_session_contract", path)
assert spec and spec.loader
session = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = session
spec.loader.exec_module(session)


def fixture():
    doc = native.Document("session")
    tx = doc.begin()
    tx.put("line", native.Curve(1, [[6000, -0.0, 0], [7000, 100, 0]], [1, 1], [0, 0, 1, 1]))
    return tx.commit(doc).to_bytes()


def test_invalid_latest_cannot_commit_last_good():
    original = fixture()
    s = session.Session(original, (("line", 0),), ("line", 0))
    assert s.update(session.Intent((".125", "", "")))
    good = s.draft
    assert not s.update(session.Intent(("1+2", "", "")))
    assert not s.valid and s.draft is good and s.error
    with pytest.raises(ValueError):
        s.prepare(original, session.Intent(("1+2", "", "")))
    assert s.draft is good and original == s.base.base_bytes


def test_confirm_flushes_latest_and_drafts_do_not_accumulate():
    original = fixture()
    s = session.Session(original, (("line", 0),), ("line", 0))
    s.update(session.Intent(("1", "", "")))
    candidate = s.prepare(original, session.Intent(("2", "", "")))
    assert native.Document.from_bytes(candidate).get("line").curve.points_mm[0][0] == 6002
    assert s.sequence == 2 and s.valid
    assert s.base.base_bytes == original


def test_sampling_failure_blocks_until_latest_resampled():
    original = fixture()
    s = session.Session(original, (("line", 0),), ("line", 0))
    s.update(session.Intent(("1", "", "")))
    s.reject_preview("display failure")
    assert not s.valid and s.error == "display failure"
    # Host must resample after prepare before publication; native draft remains private.
    candidate = s.prepare(original, session.Intent(("2", "", "")))
    assert candidate != original and s.base.base_bytes == original


def test_cancel_drops_resources_and_prevents_reuse():
    original = fixture()
    s = session.Session(original, (("line", 0),), ("line", 0))
    s.update(session.Intent(("1", "", "")))
    s.close()
    s.close()
    assert s.closed and s.draft is None and not s.valid
    with pytest.raises(ValueError):
        s.prepare(original, session.Intent())
    assert s.base.base_bytes == original


def test_noop_and_primary_target():
    original = fixture()
    s = session.Session(original, (("line", 0),), ("line", 0))
    assert s.prepare(original, session.Intent()) == original
    result = s.prepare(original, session.Intent(("6000.001", "", ""), True))
    assert native.Document.from_bytes(result).get("line").curve.points_mm[0][0] == 6000.001


def test_stale_base_is_not_rebased():
    original = fixture()
    s = session.Session(original, (("line", 0),), ("line", 0))
    fork = s.prepare(original, session.Intent(("1", "", "")))
    with pytest.raises(native.CvEditError) as error:
        s.prepare(fork, session.Intent(("2", "", "")))
    assert error.value.args[0] == "Stale"
    assert not s.valid and s.error
    assert s.base.base_bytes == original
