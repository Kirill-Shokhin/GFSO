"""A person who checks his own seam may pass a whole's criterion over a DONE part's pinned check he ran on the whole's tree
and saw fail: a true PASS departing from AND over a child the check shows unneeded carries a split's denial met at the
node's own check to its decomposer (§11.2 PASS), and the signature is his (§10.2). His PASS stands as his verdict — no ⊥,
no refusal — the divergence is kept on the record as the split's denial and read back to the decomposer, and nothing
says the pin he ran and saw failing was not run. A pin his report does not show at all is demanded as before; at the
instrument door a part pin the system ran and saw print otherwise still fails the criterion (the decided safety layer).

CONTROLS: drop `departs` from `accounting.unaccounted_for` and the stand test goes red at ⊥; give the shown-failing
pins the «not run» text again, the wording test; compute `parts_not_shown_holding` for a FAIL alone in
`Engine.record_exec_verdict`, the denial test."""
from __future__ import annotations

import pytest

import gfso.tools as T
from gfso.core.protocol.accounting import with_engine_observations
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


def _delivered(tmp_path, checker="self", check=CHECK):
    """His root, a seam he issues to `bob` (a human: on no roster) and checks as `checker`; bob's split of it into a part
    whose pinned `check` covers d, the part settled; the seam delivered."""
    a_repository(tmp_path)
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    e.project_name = "p"
    e.workforce.publish_roster({**e.workforce.roster()})
    _call(PAGE, "create_task", e, "root", {"description": "g", "criteria": [criterion("g")]}, assignee="user")
    _call(PAGE, "decompose", e, "root", [{"task_id": SEAM, "assignee": "bob", "covers": ["g"],
                                          "spec": {"description": "d", "criteria": [criterion("d")]}}],
          accepted_risks=REGISTER)
    e.wait_idle()
    out = _call(PAGE, "set_checker", e, SEAM, checker, agent="user")
    assert out.get("checker") == checker, out
    assert e.appointee(TaskId(SEAM)) == checker
    T.signal(e, SEAM, "ACCEPT", "bob")
    out = T.decompose(e, SEAM, [{"task_id": PART, "assignee": "bob", "covers": ["d"], "spec": {
        "description": "the stub", "criteria": [criterion("stub", check=[check])]}}], accepted_risks=REGISTER,
        agent="bob")
    e.wait_idle()
    assert not any(isinstance(o, dict) and o.get("error") for o in out), out
    T.signal(e, PART, "ACCEPT", "bob")
    T.signal(e, PART, "DELIVER", "bob", result="the stub")
    e.wait_idle()
    T.record_verdict(e, PART, "PASS", reviewer="bob", observed={"stub": {"note": "ran it: printed stub rc=0",
                                                                          "held": [probe_id("stub", check)]}})
    T.signal(e, PART, "PASS", "bob")
    e.wait_idle()
    assert e.graph.get_state(TaskId(PART)) == State.DONE, e.audit_log(TaskId(PART))[-1]
    T.signal(e, SEAM, "DELIVER", "bob", result="the whole, cat built over the stub")
    e.wait_idle()
    assert e.graph.get_state(TaskId(SEAM)) == State.VALIDATING
    return e


def _pid(e) -> str:
    c = e.graph.get_task(TaskId(PART)).spec.criteria[0]
    return probe_id(f"{PART}/{c.name}", c.check[0])


def _seen(**more) -> dict:
    """Over d: its own pin run and holding, a note in his words, and what `more` says of the part's."""
    return {"d": {"note": "cat works; the stub's check printed cat's banner, not stub — the stub is no longer needed",
                  "ran": ["check d"], **more}}


def _his_pass(e, **more) -> dict:
    return T.record_verdict(e, SEAM, "PASS", reviewer="user", observed=_seen(**more))


def test_his_pass_over_a_part_he_saw_failing_stands_as_his_verdict(tmp_path):
    e = _delivered(tmp_path)
    out = _his_pass(e, failing=[_pid(e)])
    assert out.get("recorded") is not False, out
    rec = e.get_exec_verdict(TaskId(SEAM))
    assert rec["verdict"] == "PASS" and rec["by_hand"], rec
    assert [x["verdict"] for x in rec["per_criterion"]] == ["pass"], rec["per_criterion"]
    assert T.signal(e, SEAM, "PASS", "user").get("accepted")
    assert e.graph.get_state(TaskId(SEAM)) == State.DONE
    e.stop()


def test_the_divergence_is_the_splits_denial_read_back_to_its_decomposer(tmp_path):
    e = _delivered(tmp_path)
    _his_pass(e, failing=[_pid(e)])
    assert e.get_exec_verdict(TaskId(SEAM))["parts_not_shown_holding"] == {"d": [PART]}
    said = T.get_verdict(e, SEAM)
    assert said["split_denied"] == {"d": [PART]}, said
    assert any(PART in x["message"] and "bob" in x["message"] for x in e.pipeline_log(about=f"{SEAM}: ")), \
        e.pipeline_log(about=f"{SEAM}: ")
    e.stop()


def test_no_text_calls_a_pin_he_saw_failing_not_run(tmp_path):
    """Where the pass is not the issuer's own — a party he named checks the seam — the PASS over a part shown failing is
    no verdict, and the refusal says the pin ran and was shown failing."""
    e = _delivered(tmp_path / "named", checker="rev")
    out = T.record_verdict(e, SEAM, "PASS", reviewer="rev", observed=_seen(failing=[_pid(e)]))
    assert out.get("recorded") is False, out
    assert "was not run" not in out["error"] and "shown not holding" in out["error"] and _pid(e) in out["error"], out
    e.stop()


def test_at_his_own_seam_another_partys_pass_over_a_failing_part_is_no_verdict(tmp_path):
    """The departure PASS is the ISSUER's signature (§10.2, §11.2): at the seam he checks himself, another party's PASS
    over a part shown failing carries no such standing — no verdict, and the refusal says the pin ran and failed."""
    e = _delivered(tmp_path)
    out = T.record_verdict(e, SEAM, "PASS", reviewer="carol", observed=_seen(failing=[_pid(e)]))
    assert out.get("recorded") is False, out
    assert "shown not holding" in out["error"], out
    e.stop()


def test_a_pin_his_report_does_not_show_is_still_demanded(tmp_path):
    e = _delivered(tmp_path)
    out = _his_pass(e)
    assert out.get("recorded") is False and _pid(e) in out["error"] and "not run" in out["error"], out
    e.stop()


def test_at_the_instrument_door_a_part_pin_that_printed_otherwise_still_fails_the_criterion(tmp_path):
    e = _delivered(tmp_path)
    parts = e.parts_procedure(TaskId(SEAM))
    (got,) = with_engine_observations([{"criterion": "d", "verdict": "pass", "evidence": "cat works"}],
                                      e.graph.get_task(TaskId(SEAM)).spec.criteria, parts,
                                      {_pid(e): {"matched": False, "printed": "cat 1.0\nrc=0", "out": "cat 1.0\nrc=0", "rc": 0}})
    assert got["verdict"] == "fail" and _pid(e) in got["evidence"], got
    e.stop()
