"""A validation the system's door refuses before any model runs, for a cause no wait lifts — an empty working directory,
no DELIVER on record, a base no session may run in, a delivery with no scratch to be copied into — ends at once: recorded
as the ⊥ of this delivery with its cause, for the issuer (§12.2, §16.14), never «nothing was asked» (`NOT_STARTED`),
under which each was retried for 600 s labelled a usage limit (critic over 21d4c159). A genuine not-started — the
provider never answered — still waits; a failed copy of the delivery is asked again unless its cause lasts
(tests/test_a_failed_copy_is_asked_again_unless_its_cause_lasts.py). A hand ask refused at the door records nothing: its
asker lifts it by asking right (§12.16 (ii)). And a scope's top whose own verdict stands while what it is built from is
validated outside the scope is signed when that settles (`rejected`: the graph's next move), never recorded ⊥.

CONTROLS (run): drop the `STRUCTURAL` branch of `_classify_no_verdict` and the empty-workdir and no-scratch tests go
red; drop the `AgentsRefused` branch of `tools.answering` and the base test goes red; drop the outside-wait return of
`_sign_scope` and the scope test goes red."""
from __future__ import annotations

from contextlib import nullcontext

import gfso.tools as T
import gfso.validate as VAL
from gfso.core.types import AgentsRefused, TaskId, Verdict
from tests.support import REGISTER, criterion, make_engine
from tests.test_a_cut_call_does_not_spend_the_nodes_retry import _a_delivery
from tests.test_an_account_limit_is_no_answer import _LimitedProvider
from tests.test_a_validator_signs_only_for_a_machine_issuer import _RISK
from tests.test_delegate import _agents


def _delivered(tmp_path):
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    agents = _agents(tmp_path, ("exec-1", "llm-executor"), ("val-1", "llm-validator"))
    _a_delivery(e, tmp_path)
    e._graph.authorized_validators = {"val-1"}
    return e, agents


def _recorded(e, cause: str) -> bool:
    rec = e.refused_report_for_this_delivery(TaskId("kid")) or {}
    return cause in str(rec.get("defects") or "") and VAL.after_no_verdict(e, "kid", False) == VAL.BOTTOM


def test_an_empty_working_directory_ends_at_once_with_its_cause(tmp_path, monkeypatch):
    e, agents = _delivered(tmp_path)
    (empty := tmp_path / "elsewhere").mkdir()
    monkeypatch.setattr(VAL, "validator_workdir", lambda *a, **k: str(empty))
    assert VAL.auto_validate(e, "kid", agents) == VAL.BOTTOM
    assert _recorded(e, "is empty or absent"), e.rejected_report("kid")
    e.stop()


def test_a_delivery_with_no_scratch_to_be_copied_into_ends_at_once_with_its_cause(tmp_path, monkeypatch):
    e, agents = _delivered(tmp_path)
    monkeypatch.setattr(VAL, "_validation_place", lambda *a, **k: None)     # …a delivery on a share
    monkeypatch.setattr(VAL, "_the_build", lambda *a, **k: nullcontext())
    assert VAL.auto_validate(e, "kid", agents, _llm=_LimitedProvider()) == VAL.BOTTOM
    assert _recorded(e, "no scratch beside"), e.rejected_report("kid")
    e.stop()


def test_a_base_no_session_may_run_in_ends_at_once_with_its_cause(tmp_path, monkeypatch):
    e, agents = _delivered(tmp_path)

    def refused(engine, task=None):
        raise AgentsRefused("base", "the base is a tree in a volume: no session of its project may run there")
    monkeypatch.setattr(VAL, "validation_execution", refused)
    assert VAL.auto_validate(e, "kid", agents, _llm=_LimitedProvider()) == VAL.BOTTOM
    assert _recorded(e, "no session of its project may run there"), e.rejected_report("kid")
    e.stop()


def test_control_a_limit_is_still_not_started_and_records_nothing(tmp_path):
    e, agents = _delivered(tmp_path)
    assert VAL.auto_validate(e, "kid", agents, _llm=_LimitedProvider()) == VAL.NOT_STARTED
    assert e.rejected_report("kid") is None
    e.stop()


def test_a_hand_ask_refused_at_the_door_records_nothing(tmp_path):
    e, _ = _delivered(tmp_path)
    (empty := tmp_path / "elsewhere").mkdir()
    out = VAL.validate_result(e, "kid", workdir=str(empty))
    assert out["verdict"] is None and "is empty" in out["error"], out
    assert e.rejected_report("kid") is None, "a hand ask's wrong workdir recorded the delivery's ⊥"
    e.stop()


def test_a_scope_top_waiting_on_a_producer_outside_it_is_signed_when_that_settles():
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    T.create_task(e, "root", {"description": "g", "criteria": [criterion("g")], "accepted_risks": _RISK},
                  assignee="me")
    T.decompose(e, "root", [{"task_id": t, "spec": {"description": t, "criteria": [criterion(f"{t}_ok")]},
                             "assignee": "exec-1", "covers": ["g"]} for t in ("p", "c")], accepted_risks=REGISTER)
    T.TOOLS["add_dependency"](e, "p", "c", agent="me")
    for t in ("p", "c"):
        T.signal(e, t, "ACCEPT", "exec-1")
        T.signal(e, t, "DELIVER", "exec-1", result="did it")
    e.wait_idle()
    assert any(str(d.from_id) == "p" for d in e.adopted_dependencies()), "the Dep is no producer of c"
    top = e.graph.get_task(TaskId("c"))
    assert e.graph.get_state(TaskId("p")).name == "VALIDATING" and [str(m.id) for m in e.scope_members(top.id)] == ["c"]
    ret = VAL._sign_scope(e, top, {"c": {"verdict": Verdict.PASS, "failed_criteria": []}}, "val-1", True)
    assert ret == "rejected" and e.rejected_report("c") is None, ret
    e.stop()
