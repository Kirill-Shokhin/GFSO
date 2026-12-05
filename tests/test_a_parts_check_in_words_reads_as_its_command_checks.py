"""A part's check in words, read at its whole, reads as the part's command checks read: not holding where an
observation naming it says it did not, holding only where one says it held, otherwise not shown holding under a whole's
criterion that failed. Read as nothing, a FAIL the person recorded naming the part's failing check left no part not
shown holding, and the whole's executor's repair was refused as a refuted split; and the person's true PASS over it at a
seam he checks himself was refused, told to list under `held` a check he had seen fail.

CONTROLS (each breaks its test): `parts_not_shown_holding` reading command checks alone — the re-delivery test;
`_part_reading` without the checks in words — the departure test; the own check's refusal without its failing
branch — the wording test."""
from __future__ import annotations

import pytest

import gfso.tools as T
from gfso.core.protocol.procedure import probe_id
from gfso.core.types import State, TaskId
from tests.support import make_engine
from tests.test_a_check_in_words import READ
from tests.test_a_persons_pass_over_a_failing_part_stands import CHECK, PART, SEAM, _delivered, _home, _pid, _seen  # noqa: F401

KINDS = pytest.mark.parametrize("check", [CHECK, READ], ids=["command", "words"])


@KINDS
def test_his_fail_naming_a_parts_failing_check_is_repaired_by_the_wholes_executor(tmp_path, check):
    e = _delivered(tmp_path, check=check)
    rec = T.record_verdict(e, SEAM, "FAIL", reviewer="user", failed_criteria=["d"],
                           observed=_seen(failing=[_pid(e)]))
    assert rec.get("recorded") is not False, rec
    got = e.get_exec_verdict(TaskId(SEAM))
    assert got["parts_not_shown_holding"] == {"d": [PART]} and got["parts_read"] == {_pid(e): "failing"}, got
    T.signal(e, SEAM, "FAIL", "user", failed_criteria=["d"])
    e.wait_idle()
    assert e.graph.get_state(TaskId(SEAM)) == State.REWORKING
    out = T.signal(e, SEAM, "DELIVER", "bob", result="the whole, the stub repaired")
    e.wait_idle()
    assert e.graph.get_state(TaskId(SEAM)) == State.VALIDATING, out
    e.stop()


@KINDS
def test_his_pass_over_a_parts_check_he_saw_failing_carries_the_splits_denial(tmp_path, check):
    e = _delivered(tmp_path, check=check)
    out = T.record_verdict(e, SEAM, "PASS", reviewer="user", observed=_seen(failing=[_pid(e)]))
    assert out.get("recorded") is not False, out
    assert e.get_exec_verdict(TaskId(SEAM))["parts_not_shown_holding"] == {"d": [PART]}
    e.stop()


@KINDS
def test_anothers_pass_over_it_is_refused_naming_it_failing_never_asking_it_under_held(tmp_path, check):
    e = _delivered(tmp_path / "named", checker="rev", check=check)
    out = T.record_verdict(e, SEAM, "PASS", reviewer="rev", observed=_seen(failing=[_pid(e)]))
    assert out.get("recorded") is False and "shown not holding" in out["error"], out
    assert "under `held`" not in out["error"], out
    e.stop()


def test_a_pass_over_his_own_check_in_words_he_saw_failing_is_told_to_fail_it():
    e, pid = make_engine(check_interval=10_000), probe_id("c", READ)
    e.start()
    try:
        T.create_task(e, "n", {"description": "a table of the prompt", "criteria": [
            {"name": "c", "description": "the table covers the prompt", "check": [READ]}]}, "alice")
        T.signal(e, "n", "ACCEPT", "alice")
        T.signal(e, "n", "DELIVER", "alice", result="table.md")
        out = T.record_verdict(e, "n", "PASS", reviewer="bob",
                               observed={"c": {"note": "a behaviour of prompt.md is missing", "failing": [pid]}})
        assert out.get("recorded") is False and "FAIL it" in out["error"] and "under `held`" not in out["error"], out
    finally:
        e.stop()


@KINDS
def test_his_fail_with_no_note_keeps_the_part_he_listed_held(tmp_path, check):
    """A FAIL needs no note: a part's check he lists held under it reads held, whichever kind it is, so the whole's
    re-delivery is read as the split refuted, not repaired."""
    e = _delivered(tmp_path, check=check)
    rec = T.record_verdict(e, SEAM, "FAIL", reviewer="user", failed_criteria=["d"],
                           observed={"d": {"note": "", "ran": ["check d", _pid(e)], "held": [_pid(e)]}})
    assert rec.get("recorded") is not False, rec
    got = e.get_exec_verdict(TaskId(SEAM))
    assert got["parts_read"] == {_pid(e): "held"} and not got["parts_not_shown_holding"], got
    e.stop()


def test_a_noteless_pass_listing_his_own_check_in_words_failing_is_told_to_fail_it():
    e, pid = make_engine(check_interval=10_000), probe_id("c", READ)
    e.start()
    try:
        T.create_task(e, "n", {"description": "a table of the prompt", "criteria": [
            {"name": "c", "description": "the table covers the prompt", "check": [READ]}]}, "alice")
        T.signal(e, "n", "ACCEPT", "alice")
        T.signal(e, "n", "DELIVER", "alice", result="table.md")
        out = T.record_verdict(e, "n", "PASS", reviewer="bob", observed={"c": {"note": "", "failing": [pid]}})
        assert out.get("recorded") is False and "FAIL it" in out["error"] and "under `held`" not in out["error"], out
    finally:
        e.stop()
