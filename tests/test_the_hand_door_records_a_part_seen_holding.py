"""The hand door records a part's pinned check the person ran and SAW HOLD (`held`), as the instrument's report does
(§12.16: one bar for both doors). Under a FAILED criterion of the whole nothing else vouches for a DONE part's check, so
without `held` a check seen holding read as not shown holding — as if refuted. `failing` still writes `held: false`; a
probe said both held and failing (one probe = one observation, `same_probe`) reads not holding, and the reply names it.

CONTROL: drop the `held: True` write in `Engine.record_reviewer_verdict` and the first test goes red."""
from __future__ import annotations

import pytest

import gfso.tools as T
from gfso.core.protocol.procedure import probe_id
from gfso.core.types import State, TaskId
from gfso.signin import PAGE
from tests.support import REGISTER, a_repository, criterion, make_engine
from tests.test_a_named_party_checks_a_seam import _call

SEAM, PART = "root.s", "root.s.p"
CHECK = {"behaviour": "the stub answers", "command": "./stub; echo rc=$?", "expect": "stub\nrc=0", "exact": True}


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "agents.json"))
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    monkeypatch.delenv("GFSO_VALIDATE_INTERNAL", raising=False)


def _delivered(tmp_path, names=("d",)):
    """His root, a seam with criteria `names` he issues to `bob` and checks himself; bob's part covering all of them, its
    pinned check run and passed, the part DONE; the seam delivered."""
    a_repository(tmp_path)
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    e.project_name = "p"
    _call(PAGE, "create_task", e, "root", {"description": "g", "criteria": [criterion("g")]}, assignee="user")
    _call(PAGE, "decompose", e, "root", [{"task_id": SEAM, "assignee": "bob", "covers": ["g"],
                                          "spec": {"description": "d", "criteria": [criterion(n) for n in names]}}],
          accepted_risks=REGISTER)
    e.wait_idle()
    assert _call(PAGE, "set_checker", e, SEAM, "self", agent="user").get("checker") == "self"
    T.signal(e, SEAM, "ACCEPT", "bob")
    T.decompose(e, SEAM, [{"task_id": PART, "assignee": "bob", "covers": list(names), "spec": {
        "description": "the stub", "criteria": [criterion("stub", check=[CHECK])]}}], accepted_risks=REGISTER, agent="bob")
    e.wait_idle()
    T.signal(e, PART, "ACCEPT", "bob")
    T.signal(e, PART, "DELIVER", "bob", result="the stub")
    e.wait_idle()
    T.record_verdict(e, PART, "PASS", reviewer="bob", observed={"stub": {"note": "printed stub rc=0",
                                                                          "ran": [CHECK["command"]]}})
    T.signal(e, PART, "PASS", "bob")
    e.wait_idle()
    assert e.graph.get_state(TaskId(PART)) == State.DONE
    T.signal(e, SEAM, "DELIVER", "bob", result="the whole")
    e.wait_idle()
    assert e.graph.get_state(TaskId(SEAM)) == State.VALIDATING
    return e


def _pid(e) -> str:
    c = e.graph.get_task(TaskId(PART)).spec.criteria[0]
    return probe_id(f"{PART}/{c.name}", c.check[0])


def _fail(e, **said) -> dict:
    """A FAIL on every criterion of the seam; `said` = {criterion: what it names of the part's check}."""
    return T.record_verdict(e, SEAM, "FAIL", failed_criteria=list(said), reviewer="user",
                            observed={k: {"note": "cat misses -n; the stub's check printed stub rc=0", **v}
                                      for k, v in said.items()})


def _probes(e) -> list:
    return [p for x in e.get_exec_verdict(TaskId(SEAM))["per_criterion"] for p in x.get("probe", ())
            if p["id"] == _pid(e)]


def _unshown(e) -> dict:
    return e.get_exec_verdict(TaskId(SEAM)).get("parts_not_shown_holding") or {}


def test_a_part_check_seen_holding_under_a_fail_is_credited(tmp_path):
    e = _delivered(tmp_path)
    out = _fail(e, d={"held": [_pid(e)]})
    assert out.get("recorded") is True and "contradictory" not in out, out
    assert [p["held"] for p in _probes(e)] == [True]
    assert not _unshown(e), _unshown(e)
    e.stop()


def test_failing_still_writes_held_false(tmp_path):
    e = _delivered(tmp_path)
    _fail(e, d={"failing": [_pid(e)]})
    assert [p["held"] for p in _probes(e)] == [False]
    assert _unshown(e) == {"d": [PART]}
    e.stop()


def test_held_and_failing_in_one_criterion_reads_not_holding_and_is_named(tmp_path):
    e = _delivered(tmp_path)
    out = _fail(e, d={"held": [_pid(e)], "failing": [CHECK["command"]]})
    assert out.get("contradictory") == [_pid(e)], out
    assert [p["held"] for p in _probes(e)] == [False]
    assert _unshown(e) == {"d": [PART]}
    e.stop()


def test_held_and_failing_across_criteria_reads_not_holding_and_is_named(tmp_path):
    e = _delivered(tmp_path, names=("d", "d2"))
    out = _fail(e, d={"held": [_pid(e)]}, d2={"failing": [_pid(e)]})
    assert out.get("contradictory") == [_pid(e)], out
    assert sorted(p["held"] for p in _probes(e)) == [False, True]
    assert _unshown(e) == {"d": [PART], "d2": [PART]}
    e.stop()
