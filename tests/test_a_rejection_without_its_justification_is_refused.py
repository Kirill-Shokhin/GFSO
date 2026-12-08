"""A rejected dispute carries its justification: REJECT_CHALLENGE(justification) (§11.2), the issuer's feature against
ignoring feedback (§16.10). With none, or an empty one, it is refused at the rule every door reaches, naming the rule;
the canon asks a justification, not a quote (the author, 12-04)."""
from __future__ import annotations

import pytest

import gfso.tools_llm as TL
from gfso.core.types import Signal, SignalData, State, TaskId
from gfso.issuer import answer_the_challenge
from tests.support import make_engine
from tests.test_the_issuer_answers_a_dispute import ISSUER, _disputed, _IssuerLLM
from tests.test_the_mode_decides_who_holds_what import _engine, _goal


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "agents.json"))
    monkeypatch.setenv("GFSO_L2_GATE", "0")


def _send(e, sig, source, **kw):
    return e.send_signal_sync(SignalData(signal=sig, task_id=TaskId("kid"), source=source, **kw))


def _challenged():
    e = _engine()
    _goal(e, "exec-1")
    issuer = str(e.graph.issuer_of(TaskId("kid")))
    _send(e, Signal.ACCEPT, "exec-1")
    _send(e, Signal.CHALLENGE, "exec-1", reason="K cannot be checked")
    assert e.graph.get_state(TaskId("kid")) == State.CHALLENGED
    return e, issuer


@pytest.mark.parametrize("given", [{}, {"justification": ""}, {"justification": "  "}])
def test_a_rejection_without_its_justification_is_refused_naming_the_rule(given):
    e, issuer = _challenged()
    entry = _send(e, Signal.REJECT_CHALLENGE, issuer, **given)
    assert entry.rejected and "REJECT_CHALLENGE(justification)" in entry.error, entry
    out = TL.TOOLS["signal"](e, "kid", "REJECT_CHALLENGE", issuer, **given)
    assert not out.get("accepted") and "REJECT_CHALLENGE(justification)" in str(out.get("error")), out
    assert e.graph.get_state(TaskId("kid")) == State.CHALLENGED


def test_a_rejection_with_its_justification_is_admitted_and_logged():
    e, issuer = _challenged()
    _send(e, Signal.REJECT_CHALLENGE, issuer, justification="K has its probe")
    assert e.graph.get_state(TaskId("kid")) == State.EXECUTING
    assert [a.justification for a in e.audit_log(TaskId("kid"))
            if a.signal == Signal.REJECT_CHALLENGE and not a.rejected] == ["K has its probe"]


def test_the_machine_issuers_rejection_brings_its_own_justification_or_is_refused():
    """The system's issuer passes its own words, none put in for it: an empty one is refused by the same rule."""
    e = make_engine()
    e.start()
    try:
        _disputed(e)
        out = answer_the_challenge(e, TaskId("leaf"), ISSUER, _llm=_IssuerLLM({"decision": "reject", "justification": ""}))
        e.wait_idle()
        assert out["status"] == "refused" and "REJECT_CHALLENGE(justification)" in out["why"], out
        assert e.graph.get_state(TaskId("leaf")) == State.CHALLENGED
    finally:
        e.stop()
