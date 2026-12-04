"""An answer that changed nothing is no answer: a node answered and standing BLOCKED (or ESCALATED) again with nothing new
on it stands in the same wait, and no model is paid to answer it the same way again. Read off the log alone.

What changes a node: a contract, an executor, a split, a producer, a delivered tree it has not had before. A new deadline
is no change, nor is a return to a contract or an executor it already had.

CONTROL (run): make `Waits._unchanged` return False — the repeat cases go red; drop the `seen` set from `_new` — the
A-B-A cases; return False from `told_since` — the answer-from-above case; read `stood` by the last answered block alone
— the two-parts-in-turn case."""
from __future__ import annotations

import dataclasses
from datetime import timedelta

import pytest

from gfso import tools as T
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.core.graph.model import project_now
from gfso.core.types import AgentId, Signal, SignalData, State, TaskId
from tests.support import REGISTER, criterion, make_engine

HELD = {"root": "boss", "mid": "ann", "n": "bob", "m": "bob"}


@pytest.fixture(autouse=True)
def _no_l2(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "0")


def move(e, tid, sig, by=None, **kw):
    e.send_signal_sync(SignalData(signal=sig, task_id=TaskId(tid), source=AgentId(by or HELD[tid]), **kw))
    e.wait_idle()


def state(e, tid):
    return e.graph.get_state(TaskId(tid))


def chain(e):
    """root (boss, issued by the person) → mid (ann) → n, m (bob), all at work."""
    part = lambda tid, cov, crit: {"task_id": tid, "covers": [cov], "assignee": HELD[tid],
                                   "spec": {"description": tid, "criteria": [criterion(crit, crit.upper())]}}
    T.create_task(e, "root", {"description": "a goal", "criteria": [criterion("c", "C")], "accepted_risks": REGISTER},
                  assignee="boss", agent="user")
    e.wait_idle()
    for tid, kids in (("root", [part("mid", "c", "k")]), ("mid", [part("n", "k", "kn"), part("m", "k", "km")]),
                      ("n", []), ("m", [])):
        move(e, tid, Signal.ACCEPT)
        if kids:
            T.decompose(e, tid, kids, accepted_risks=REGISTER, agent=HELD[tid])
            e.wait_idle()
    assert {state(e, t) for t in HELD} == {State.EXECUTING}
    return e


@pytest.fixture
def e():
    eng = make_engine()
    eng.start()
    yield chain(eng)
    eng.stop()


ISSUER = {"root": "user", "mid": "boss", "n": "ann", "m": "ann"}


def block(e, tid="n", why="no key"):
    move(e, tid, Signal.BLOCK, reason=why, external=True)
    assert state(e, tid) == State.BLOCKED


def lift(e, tid="n", said="go on"):
    move(e, tid, Signal.RESOLVE_BLOCK, ISSUER[tid], external=True, action=said)
    assert state(e, tid) == State.EXECUTING


def reissue(e, tid="n", to=None, **spec):
    t = e.graph.get_task(TaskId(tid))
    if spec or not to:
        kw = {"deadline": project_now(e.graph) + timedelta(days=9)} if not spec else {}
        e.revise(t.id, dataclasses.replace(t.spec, **spec), AgentId(ISSUER[tid]), **kw)
    if to:
        e.reassign(t.id, AgentId(to))
    e.wait_idle()
    HELD_NOW = str(e.graph.get_task(t.id).assignee)
    move(e, tid, Signal.ACCEPT, HELD_NOW)
    return HELD_NOW


def test_a_first_block_is_none(e):
    block(e)
    assert not e.wait_repeats("n")


def test_the_same_wait_after_an_answer_that_changed_nothing(e):
    block(e)
    lift(e)
    block(e, why="no key, again")
    assert e.wait_repeats("n")


def test_a_new_deadline_is_no_change(e):
    block(e)
    reissue(e)
    block(e)
    assert e.wait_repeats("n")


def test_a_contract_it_has_not_had_is_a_change_and_one_it_had_is_not(e):
    was = e.graph.get_task(TaskId("n")).spec.description
    block(e)
    reissue(e, description="n, without the key")
    block(e)
    assert not e.wait_repeats("n")
    reissue(e, description=was)
    block(e)
    assert e.wait_repeats("n"), "back to a contract it already had"


def test_an_executor_it_has_not_had_is_a_change_and_one_it_had_is_not(e):
    by = "bob"
    for to, repeats in (("eve", False), ("bob", True)):
        move(e, "n", Signal.BLOCK, by, reason="no key", external=True)
        by = reissue(e, to=to)
        move(e, "n", Signal.BLOCK, by, reason="no key", external=True)
        assert e.wait_repeats("n") is repeats, to
        move(e, "n", Signal.RESOLVE_BLOCK, "ann", external=True, action="go on")


def test_a_delivered_tree_is_a_change(e):
    block(e)
    lift(e)
    move(e, "n", Signal.DELIVER, result="r", artifact="tree-1")
    move(e, "n", Signal.FAIL, "ann", failed_criteria=("kn",))
    block(e)
    assert not e.wait_repeats("n")


def test_a_rewording_of_the_systems_own_counts_once(e):
    from gfso.core.types.primitives import system_decides

    def reworded(text):
        with system_decides():
            return reissue(e, description=text)
    block(e)
    reworded("n, reworded")
    block(e)
    assert not e.wait_repeats("n")
    reworded("n, reworded once more")
    block(e)
    assert e.wait_repeats("n")


def test_an_answer_above_given_while_it_stands_is_a_change(e):
    block(e)
    lift(e)
    block(e)
    assert e.wait_repeats("n")
    block(e, "mid", "n: no key")
    assert e.wait_repeats("n")
    lift(e, "mid", "the key is in the vault")
    assert not e.wait_repeats("n"), "answered from above while it stood"
    lift(e, "n", "the key is in the vault")
    block(e)
    assert e.wait_repeats("n"), "it blocked again after that answer"


def test_a_second_parts_first_question_is_no_repeat_of_the_firsts(e):
    block(e)
    block(e, "mid", "n: no key")
    lift(e, "mid")
    lift(e)
    block(e, "m", "no schema")
    block(e, "mid", "m: no schema")
    assert not e.wait_repeats("mid")


def test_parts_that_each_stood_in_an_earlier_answered_block_are_a_repeat(e):
    for part in ("n", "m"):
        block(e, part)
        block(e, "mid", part)
        lift(e, "mid")
        lift(e, part)
    block(e, "n")
    block(e, "m")
    block(e, "mid", "both")
    assert e._waits().stood("mid", len(e.audit_log())) == {"n", "m"}
    assert e.wait_repeats("mid")


def test_a_part_changed_since_is_no_repeat_of_its_holders_block(e):
    block(e)
    block(e, "mid", "n")
    lift(e, "mid")
    reissue(e, description="n, without the key")
    block(e)
    block(e, "mid", "n")
    assert not e.wait_repeats("mid")


def test_a_block_that_lapsed_and_was_re_issued_was_answered(e):
    block(e)
    t = e.graph.get_task(TaskId("n"))
    e.send_signal_sync(SignalData(signal=Signal.TIMEOUT, task_id=t.id, visit=(t.state, t.state_entered_at)))
    e.wait_idle()
    assert state(e, "n") == State.ESCALATED and not e.wait_repeats("n")
    reissue(e)
    block(e)
    assert e.wait_repeats("n")


def test_where_a_question_goes_up(e):
    assert str(e.climbs_to("n").id) == "mid" and str(e.climbs_to("mid").id) == "root" and e.climbs_to("root") is None
    assert sorted(e.carried_to("mid")) == ["m", "n"] and e.carried_to("root") == ["mid"]


def test_it_is_read_from_the_log_after_a_restart(tmp_path):
    first = make_engine(storage=SqliteStorage(tmp_path / "p.db"))
    first.start()
    chain(first)
    block(first)
    lift(first)
    block(first)
    first.stop()
    again = make_engine(storage=SqliteStorage(tmp_path / "p.db"))
    again.start()
    try:
        assert again.wait_repeats("n") and not again.wait_repeats("mid")
    finally:
        again.stop()
