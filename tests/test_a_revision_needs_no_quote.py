"""A revision needs no quote of the person: its issuer makes it signed by his login, and the move carries its own reason
in its own words (§11.3: "ASSIGN(packet, reason)", "an ASSIGN's reason is signal data logged with it"), as
REJECT_CHALLENGE carries its justification. The person's words, where he said them, are recorded beside it — never
asked for, never standing in for the move's reason (the author, 12-04: «принимать по цитате — такого шага в каноне нет»;
«я думал канон требует обоснование а не цитату»)."""
from __future__ import annotations

import pytest

import gfso.tools_llm as TL
from gfso.config import CALLER, Principal
from gfso.core.types import Mode, Signal, SignalData, TaskId
from tests.support import criterion
from tests.test_the_mode_decides_who_holds_what import _engine, _goal

#: the person's own agent, signed in as him, no page: the door of `gfso solo, in chat`
AGENT = Principal("user", ("user",), "default", "default", "local")
WHY = "the forecast was short"


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "agents.json"))
    monkeypatch.setenv("GFSO_L2_GATE", "0")


def _door(verb, *a, **kw) -> dict:
    token = CALLER.set(AGENT)
    try:
        return TL.TOOLS[verb](*a, **kw) or {}
    finally:
        CALLER.reset(token)


def _executor(e, sig, **kw):
    e.send_signal_sync(SignalData(signal=sig, task_id=TaskId("kid"), source="exec-1", **kw))


def _last(e, tid, sig):
    return [a for a in e.audit_log(TaskId(tid)) if a.signal == sig and not a.rejected][-1]


@pytest.mark.parametrize("mode", [Mode.SOLO, Mode.SEMI])
@pytest.mark.parametrize("verb, tid, a, kw", [
    ("revise", "kid", (), {"max_iterations": 5}),
    ("edit_criteria", "root", ([criterion("g", "G holds"), criterion("g2", "G2 holds")],), {"reason": "spec_defect"}),
    ("edit_scope", "kid", (["no network"],), {}),
    ("reassign", "kid", ("exec-2",), {"reason": "other"}),
    ("edit_accepted_risks", "kid", ([{"item": "the host is slow", "predictability": "STATISTICAL", "p": 0.1,
                                      "impact": "a retry", "justification": "seen once",
                                      "invalidation_condition": "two in a row"}],), {"register": "packet"}),
])
def test_a_revision_without_his_words_is_admitted_with_its_reason(mode, verb, tid, a, kw):
    e = _engine(mode)
    _goal(e, "exec-1")
    out = _door(verb, e, tid, *a, justification=WHY, **kw)
    assert not out.get("refused") and not out.get("error"), out
    assert _last(e, tid, Signal.ASSIGN).reason == WHY


def test_a_dispute_is_answered_by_its_justification_alone():
    e = _engine(Mode.SOLO)
    _goal(e, "exec-1")
    _executor(e, Signal.ACCEPT)
    _executor(e, Signal.CHALLENGE, reason="K cannot be checked")
    assert _door("signal", e, "kid", "REJECT_CHALLENGE", "user", justification="K has its probe").get("accepted")
    _executor(e, Signal.CHALLENGE, reason="K cannot be checked")
    assert _door("signal", e, "kid", "ACCEPT_CHALLENGE", "user", justification="right: K2",
                 new_spec={"description": "a part", "criteria": [criterion("k", "K2 holds")]}).get("accepted")
    assert _last(e, "kid", Signal.ACCEPT_CHALLENGE).justification == "right: K2"


def test_his_words_given_are_recorded_beside_its_reason():
    e = _engine(Mode.SOLO)
    _goal(e, "exec-1")
    out = _door("edit_criteria", e, "root", [criterion("g", "G holds"), criterion("g3", "G3 holds")],
                justification=WHY, user_said="и тесты зелёные")
    assert not out.get("refused"), out
    assert _last(e, "root", Signal.ASSIGN).reason == WHY
    assert {c.name: c.asked for c in e.graph.get_task(TaskId("root")).spec.criteria}["g3"] == "и тесты зелёные"



@pytest.mark.parametrize("given", [{"justification": WHY}, {"user_said": "дай ему ключ"}])
def test_a_blocks_answer_is_logged_with_the_reason_it_brings(given):
    """A re-ASSIGN ending a block: its justification is its reason; with none of its own, the person's words are."""
    e = _engine(Mode.SOLO)
    _goal(e, "exec-1")
    _executor(e, Signal.ACCEPT)
    _executor(e, Signal.BLOCK, reason="needs a key")
    out = _door("revise", e, "kid", max_iterations=5, **given)
    assert not out.get("refused") and not out.get("error"), out
    assert _last(e, "kid", Signal.ASSIGN).reason == next(iter(given.values()))
