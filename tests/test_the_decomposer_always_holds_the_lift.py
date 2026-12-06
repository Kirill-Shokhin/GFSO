"""Every refusal of the admission gate is liftable by the decomposer's own acts in time (§12.16 (ii)): a finding by its
reason or a repair, a review that cannot be had by EXPLORE — the model's silence is no veto; and after the
admission nothing is held — a revision of an issued child flags only, by `revise` and by a re-admission alike (§12.10).

CONTROL: refuse the `no verdict` answer in `Engine.dispute_review_finding` → the first test is red; hold the issued
child again in `execution_blocked_by` (drop `admitted_over_its_review`) → the last is red."""
import dataclasses

import pytest

import gfso.tools as T
import gfso.tools_llm as TL
from gfso.core.graph.review import NO_VERDICT
from gfso.core.types import AgentId, Criteria, State, TaskId
from gfso.engine.validation import DraftUnreviewed
from tests.support import criterion, make_engine, pinned
from tests.test_a_split_is_admitted_over_its_answered_review import (Checker, ROOT, _accept, _decompose, _kid,
                                                                     _review, engine, _gate_on)  # noqa: F401


class Silent(Checker):
    """A checker whose every reply is unreadable."""

    def complete(self, prompt, context=None, **kw):
        self.calls.append({"cost_usd": 0.0})
        return "sorry, I cannot"


class Raising(Checker):
    """A checker that refuses the call."""

    def complete(self, prompt, context=None, **kw):
        raise RuntimeError("401 unauthorized")


def _none(*a, **k):
    raise RuntimeError("no credential is set")


@pytest.mark.parametrize("checker, cause", [(Silent, "could be read"), (Raising, "401 unauthorized"), (None, "no credential")])
def test_a_review_that_cannot_be_had_is_answered_explore_its_cause_kept(engine, monkeypatch, checker, cause):
    """An unreadable, refusing or missing checker: the review is recorded as one that could not be had, with why, and
    EXPLORE answers that alone (§9.9). RED on 68003baa for a raise and a missing checker: nothing was recorded, so no
    answer was taken — a loop."""
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, _kid("1"))
    monkeypatch.setattr(TL, "llm_factory", (lambda *a, **k: checker()) if checker else _none)
    out = TL.review_decomposition(engine, "root", draft=True)
    assert out["draft"] and cause in out["cause"] and "no verdict" in out["what_this_means"], out
    with pytest.raises(DraftUnreviewed) as no:
        _decompose(engine, _kid("1"))
    assert cause in str(no.value) and f"'{NO_VERDICT}'" in str(no.value)
    T.dispute_finding(engine, "root", NO_VERDICT, "no checker answers here; contact decides the split", agent="user", draft=True)
    _decompose(engine, _kid("1"))
    assert engine.graph.get_task(TaskId("k1")).state == State.OFFERED
    said = engine.get_critique(ROOT)["disputes"][NO_VERDICT]
    assert said["explore"] and cause in said["cause"]


def test_a_root_whose_reading_cannot_be_had_is_answered_the_same(monkeypatch):
    """CONTROL: keep the cause for splits alone → red."""
    e = make_engine(llm=None, check_interval=10_000, state_timeout=0)
    e.start()
    packet = {"description": "the goal", "criteria": [criterion("g1")]}
    assert T.create_task(e, "root", packet, "user")["held"]
    monkeypatch.setattr(TL, "llm_factory", _none)
    assert "no credential" in TL.review_decomposition(e, "root")["cause"]
    T.dispute_finding(e, "root", NO_VERDICT, "no checker is set on this machine; the first run decides", agent="user", draft=True)
    T.create_task(e, "root", packet, "user")
    assert e.graph.get_task(ROOT) is not None
    e.stop()


def test_a_round_that_could_not_be_had_answers_no_finding_of_an_earlier_one(engine, monkeypatch):
    """RED on 68003baa: the silent round replaced the findings, and one EXPLORE admitted the split over them."""
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, _kid("1"))
    _review(engine, monkeypatch, Checker("insufficient"))
    _review(engine, monkeypatch, Silent())
    assert engine.open_l2_findings(ROOT, draft=True) == ["g1", "g2", NO_VERDICT]
    T.dispute_finding(engine, "root", NO_VERDICT, "no checker answers here; contact decides the split", agent="user", draft=True)
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, _kid("1"))


def test_nothing_is_held_after_admission(engine, monkeypatch):
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, _kid("1", "user"), _kid("2", "user"))
    _review(engine, monkeypatch, Checker())
    _decompose(engine, _kid("1", "user"), _kid("2", "user"))
    assert engine.graph.get_task(ROOT).verified
    k1 = engine.graph.get_task(TaskId("k1"))
    engine.revise(k1.id, dataclasses.replace(k1.spec, criteria=k1.spec.criteria + (
        Criteria("c1b", "more", check=pinned("c1b")),)), AgentId("user"))
    engine.wait_idle()
    again = _kid("2", "user")
    again["spec"]["criteria"].append(criterion("c2b"))
    assert engine.graph.get_task(ROOT).verified, "a child's revision stales no review of its parent's split (§12.10)"
    with pytest.raises(DraftUnreviewed):       # …a child's contract sent by `decompose` is a re-admission of the split
        _decompose(engine, again)
    _review(engine, monkeypatch, Checker())
    _decompose(engine, again)
    for k in ("k1", "k2"):
        assert engine.execution_blocked_by(TaskId(k)) is None
        _accept(engine, TaskId(k))
        assert engine.graph.get_task(TaskId(k)).state == State.EXECUTING
