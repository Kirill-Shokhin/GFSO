"""A reopen of an ABANDONED child returns it to its split (§12.14), so it is held at its parent's bar as the admission that
makes it (§11.5); landed, that admission re-issues the child — OFFERED, one reopen spent. Named as it stood, an abandoned
child was read as "a standing child named unchanged" and not issued: the landing said «landed» and the node stayed
ABANDONED, reopens 0 (§12.16: a «landed» that changes nothing is a silent no-op).

CONTROL: drop the ABANDONED clause from `admission.named_unchanged` → the child stays ABANDONED, red."""
import json

import pytest

import gfso.tools as T
import gfso.tools_llm as TL
from gfso.core.types import AgentId, Signal, SignalData, State, TaskId
from tests.support import words_read, DENIAL_ENTRY, criterion, make_engine

ROOT = TaskId("root")
RISKS = [{"item": "fixture", "predictability": "extraordinary", "justification": "a", "invalidation_condition": "n",
          "p": 0.01, "impact": "the run stops and is resumed"}, DENIAL_ENTRY]


class Checker:
    """A model port reading every criterion sufficient."""
    _model, stage_hint, on_tick, calls = "fake", "", None, ()

    def complete(self, prompt, context=None, **kw):
        names = sorted({n for n in ("g1", "g2") if n in prompt})
        return json.dumps({"criteria": [{"criterion": n, "verdict": "sufficient", "why": "read"} for n in names],
                           "conflicts": [], "gaps": [], "obligations": [], "decided": [], **words_read(prompt)})

    def __getattr__(self, name):
        return lambda *a, **k: None


@pytest.fixture(autouse=True)
def _gate_on(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker())


def _sig(e, signal, tid, who):
    e.send_signal_sync(SignalData(signal=signal, task_id=TaskId(tid), source=AgentId(who)))
    e.wait_idle()


def _admitted(e, call):
    """`call` made over the review of the draft it leaves."""
    try:
        held = (call() or {}).get("error")
    except ValueError:
        held = True
    if held:
        TL.review_decomposition(e, "root", draft=True)
        call()
    e.wait_idle()


@pytest.fixture
def engine():
    e = make_engine(llm=None, check_interval=10_000, state_timeout=0)
    e.start()
    root = {"description": "the goal", "accepted_risks": RISKS, "criteria": [criterion("g1"), criterion("g2")]}
    _admitted(e, lambda: T.create_task(e, "root", root, "user"))
    _sig(e, Signal.ACCEPT, "root", "user")
    kids = [{"task_id": f"k{i}", "assignee": "bob", "covers": ["g1", "g2"] if i == 1 else ["g2"],
             "spec": {"description": f"part {i}", "accepted_risks": RISKS, "criteria": [criterion(f"c{i}")]}}
            for i in (1, 2)]
    _admitted(e, lambda: T.decompose(e, "root", kids, accepted_risks=RISKS, agent="user"))
    _sig(e, Signal.CANCEL, "k2", "user")
    _sig(e, Signal.CONFIRM_CANCEL, "k2", "bob")
    assert e.graph.get_state(TaskId("k2")) == State.ABANDONED and e.reopen_refusal(TaskId("k2")) is None
    yield e
    e.stop()


def test_a_held_reopen_of_an_abandoned_child_lands_it_offered(engine):
    with pytest.raises(ValueError, match="auto_decompose"):
        T.reopen(engine, "k2", "user")
    assert engine.graph.get_state(TaskId("k2")) == State.ABANDONED, "held, nothing installed before its review"
    TL.review_decomposition(engine, "root", draft=True)
    assert engine.open_l2_findings(ROOT, draft=True) == []
    engine.land_a_draft(ROOT)
    engine.wait_idle()
    k2 = engine.graph.get_task(TaskId("k2"))
    assert (k2.state, k2.reopens) == (State.OFFERED, 1), "the landed admission left the reopened child where it was"
    assert ("g2", "k2") in {(m.criterion_name, str(m.child_id)) for m in engine.graph.get_task(ROOT).criterion_mappings}


def test_a_reopen_of_a_final_abandoned_child_is_refused_naming_why(engine):
    """Reopened once and cancelled again, `k2` has spent its reopens: it is final (§12.14), and a re-admission naming it
    — by `reopen` or a split naming it as it stands — is refused naming that, never «landed» with it unchanged."""
    with pytest.raises(ValueError):
        T.reopen(engine, "k2", "user")
    TL.review_decomposition(engine, "root", draft=True)
    engine.land_a_draft(ROOT)
    engine.wait_idle()
    _sig(engine, Signal.CANCEL, "k2", "user")
    _sig(engine, Signal.CONFIRM_CANCEL, "k2", "bob")
    k2 = engine.graph.get_task(TaskId("k2"))
    assert (k2.state, k2.reopens) == (State.ABANDONED, 1) and "spent" in (engine.reopen_refusal(TaskId("k2")) or "")
    out = T.reopen(engine, "k2", "user")
    assert "spent" in str(out.get("error", "")), out
    named = {"task_id": "k2", "assignee": "bob", "covers": ["g2"],
             "spec": {"description": "part 2", "accepted_risks": RISKS, "criteria": [criterion("c2")]}}
    try:
        said = str(T.decompose(engine, "root", [named], accepted_risks=RISKS, agent="user"))
    except Exception as ex:      # …the admission refuses by raising at this door
        said = str(ex)
    assert "spent" in said, said
    assert engine.graph.get_state(TaskId("k2")) == State.ABANDONED
