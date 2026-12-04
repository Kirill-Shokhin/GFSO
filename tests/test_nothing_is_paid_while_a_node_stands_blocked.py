"""An answer that changed nothing is no answer: a node answered and standing BLOCKED (or ESCALATED) again with nothing new
on it stands in the same wait, and no model is paid to answer it the same way again. Read off the log alone.

What changes a node: a contract, an executor, a split, a producer, a delivered tree it has not had before. A new deadline
is no change, nor is a return to a contract or an executor it already had.

CONTROL (run): make `Waits._unchanged` return False — the repeat cases go red; drop the `seen` set from `_new` — the
A-B-A cases; return False from `told_since` — the answer-from-above case; read `stood` by the last answered block alone
— the two-parts-in-turn case."""
from __future__ import annotations

import contextlib
import dataclasses
import inspect
import json
import threading
from datetime import timedelta

import pytest

from gfso import issuer as I, tools as T
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.core.graph.model import project_now
from gfso.core.types import AgentId, Mode, Signal, SignalData, State, TaskId
from gfso.core.types.primitives import system_decides
from gfso.engine.audit import standing_block
from tests.support import REGISTER, criterion, make_engine
from tests.test_delegate import _agents
from tests.test_the_mode_decides_who_holds_what import _admit, _engine, _kid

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


# --- what the machine's questions cost (`test_a_block_climbs_issuer_by_issuer`: the sweeps over a machine chain)

class Model:
    """The issuers' model: each answers by the node it is asked of, `block` where it is told nothing."""

    def __init__(self):
        self.calls, self.asked, self.says, self.prompts = [], [], {}, []

    def llm(self, *a, **k):
        return self

    def complete(self, prompt, context=""):
        node = self.stage_hint.split()[0]
        self.asked.append(node)
        self.prompts.append(prompt)
        self.calls.append({"duration_ms": 1, "output_tokens": 1})
        says = self.says.get(node, {"move": "block", "decision": "block", "justification": f"not mine: {node}"})
        return json.dumps(says(node) if callable(says) else says)

    def tag_last(self, stage):
        pass


class Run:
    """root → mid → {n, m} under AUTO, all at work, and the system's sweeps over it, one after another."""

    def __init__(self, tmp_path, monkeypatch):
        self.agents, self.model = _agents(tmp_path, *((f"exec-{i}", "llm-executor") for i in (1, 2))), Model()
        sync = type("T", (), {"__init__": lambda s, target, **k: setattr(s, "go", target), "start": lambda s: s.go()})
        monkeypatch.setattr(I, "threading", type("M", (), {"Thread": sync}))
        self.e = _engine(Mode.AUTO)
        T.TOOLS["create_task"](self.e, "root", {"description": "the goal", "criteria": [criterion("g", "G")]})
        self.e.workforce.publish_roster({f"exec-{i}": "llm-executor" for i in (1, 2)})
        _admit(self.e, "root", _kid("mid", ["g"], criterion("k", "K")))
        self.move("root", Signal.ACCEPT), self.move("mid", Signal.ACCEPT)
        _admit(self.e, "mid", _kid("n", ["k"], criterion("kn", "KN")), _kid("m", ["k"], criterion("km", "KM")))
        self.move("n", Signal.ACCEPT), self.move("m", Signal.ACCEPT)

    def task(self, tid):
        return self.e.graph.get_task(TaskId(tid))

    def move(self, tid, sig, by=None, **kw):
        self.e.send_signal_sync(SignalData(signal=sig, task_id=TaskId(tid), source=AgentId(by or self.task(tid).assignee), **kw))
        self.e.wait_idle()

    def lapse(self, tid):
        t = self.task(tid)
        self.e.send_signal_sync(SignalData(signal=Signal.TIMEOUT, task_id=t.id, visit=(t.state, t.state_entered_at)))
        self.e.wait_idle()

    def sweep(self, times=1):
        before = len(self.model.asked)
        for _ in range(times):
            I.answer_open_questions(self.e, self.agents, lambda k: True, lambda *a, **k: None,
                                    threading.Semaphore(), I.Verbs(self.model.llm, None, None, None), {})
            self.e.wait_idle()
        return self.model.asked[before:]

    def states(self):
        return {t: self.task(t).state for t in ("root", "mid", "n", "m")}

    def said(self, tid):
        return standing_block(self.e.audit_log(TaskId(tid))).reason


def a_run(tmp_path, monkeypatch):
    r, real = Run(tmp_path, monkeypatch), I.Verbs
    monkeypatch.setattr(I, "Verbs", lambda llm, busy, review, refine: real(llm, lambda *a, **k: contextlib.nullcontext(),
                                                                          review, refine))
    yield r
    r.e.stop()


@pytest.fixture
def run(tmp_path, monkeypatch):
    yield from a_run(tmp_path, monkeypatch)


def test_a_question_at_the_person_costs_nothing_however_long_it_stands(run):
    run.move("n", Signal.BLOCK, reason="no key")
    assert run.sweep(3) == ["n", "mid", "root"]
    assert run.sweep(1000) == []


def test_a_restart_costs_at_most_one_question(run):
    run.move("n", Signal.BLOCK, reason="no key")
    run.sweep(3)
    run.e.asked_once.clear()                # …what a restart forgets
    assert run.sweep(50) == ["root"], "the carried ones are read off the log"


def test_an_issuer_that_only_lets_it_go_on_is_heard_once_and_then_it_goes_up(run):
    run.model.says["n"] = {"move": "resolve_block", "justification": "go on", "prerequisites": []}
    for _ in range(30):
        if run.task("n").state == State.EXECUTING:
            run.move("n", Signal.BLOCK, reason="no key")
        run.sweep()
    assert run.model.asked.count("n") <= 3, run.model.asked     # the answer, then the repeat and its one refusal
    assert run.task("mid").state == State.BLOCKED and "no key" in run.said("mid")


def test_an_issuer_that_only_moves_the_deadline_is_heard_once(run):
    run.model.says["n"] = {"move": "reassign", "justification": "later", "extend_hours": 48}
    for _ in range(30):
        if run.task("n").state == State.OFFERED:
            run.move("n", Signal.ACCEPT)
        if run.task("n").state == State.EXECUTING:
            run.move("n", Signal.BLOCK, reason="no key")
        run.sweep()
    assert run.model.asked.count("n") <= 3 and run.task("mid").state == State.BLOCKED


def test_an_issuer_that_rewords_the_contract_for_ever_is_heard_twice(run):
    n = [0]
    def reworded(node):
        n[0] += 1
        return {"move": "reassign", "justification": "reworded", "criteria": [criterion("kn", f"KN, wording {n[0]}")]}
    run.model.says["n"] = reworded
    for _ in range(30):
        if run.task("n").state == State.OFFERED:
            run.move("n", Signal.ACCEPT)
        if run.task("n").state == State.EXECUTING:
            run.move("n", Signal.BLOCK, reason="no key")
        run.sweep()
    assert run.task("mid").state == State.BLOCKED, run.model.asked


def test_a_place_past_its_disk_bound_is_its_executors_block(run):
    run.e.parking.park_execution(TaskId("n"), why="its directories hold 2 GB of a 1 GB bound")
    run.e.give_users_plan("mid")
    asked = run.sweep()
    assert run.task("n").state == State.BLOCKED and "2 GB" in run.said("n") and asked == [], asked


def test_no_question_stops_the_run():
    assert "stops.pause(" not in inspect.getsource(I)
