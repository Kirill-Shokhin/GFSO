"""What a machine's answering costs is bounded by one rule: its turns on one split, any question on any of its nodes and any
answer, up to `FREE_ANSWERS` with no progress; then it BLOCKs the node it holds, and the question is one issuer up. At the
goal it is the person's. Progress is read off the log: a part passed, a tree delivered that was not seen, a person's move,
an answer from above.

CONTROLS (run): `spent` False — every useless answer and the moves that make new nodes; nothing written by `turn_taken` —
the same, and the restart; a PASS, a new tree, a person's move out of `progress` — its case; a machine's every answer above
taken as progress — the answers from above; the same tree again taken as new — its case; `held_above` per node — the other question; an
empty paid answer `Unavailable` — the empty ones; `_blocked_itself` out of `issuer_turn` — his own node."""
from __future__ import annotations

import contextlib
import dataclasses
import inspect
import json
import threading
from types import SimpleNamespace

import pytest

from gfso import issuer as I, tools as T, tools_llm as TL
from gfso.config import CALLER, Principal
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.core.types import TERMINAL_STATES, AgentId, Signal, SignalData, State, TaskId
from gfso.core.types.primitives import system_decides
from gfso.engine.audit import standing_block
from tests.support import REGISTER, criterion, instrument_passes, make_engine, reviewer_passes
from tests.test_delegate import _agents
from tests.engines import _admit, _engine, _kid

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


def test_where_a_question_goes_up(e):
    assert str(e.climbs_to("n").id) == "mid" and str(e.climbs_to("mid").id) == "root" and e.climbs_to("root") is None
    assert sorted(e.carried_to("mid")) == ["m", "n"] and e.carried_to("root") == ["mid"]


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
        says = says(node) if callable(says) else says
        return says if isinstance(says, str) else json.dumps(says)

    def tag_last(self, stage):
        pass


#: who the go names to hold `mid`, where not the default (`Engine.del_at`)
MID = None
#: who holds the goal: a machine, so the system accepts it for the person
ROOT = "exec-1"


class Run:
    """root → mid → {n, m}, the goal a machine's (`ROOT`), all at work, and the system's sweeps over it, one after another."""

    def __init__(self, tmp_path, monkeypatch):
        self.agents, self.model = _agents(tmp_path, *((f"exec-{i}", "llm-executor") for i in (1, 2))), Model()
        sync = type("T", (), {"__init__": lambda s, target, **k: setattr(s, "go", target), "start": lambda s: s.go()})
        monkeypatch.setattr(I, "threading", type("M", (), {"Thread": sync}))
        self.e = _engine()
        T.TOOLS["create_task"](self.e, "root", {"description": "the goal", "criteria": [criterion("g", "G")]},
                               assignee=ROOT)
        self.e.workforce.publish_roster({f"exec-{i}": "llm-executor" for i in (1, 2)})
        _admit(self.e, "root", {**_kid("mid", ["g"], criterion("k", "K")), **({"assignee": MID} if MID else {})})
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


SPENT = I.FREE_ANSWERS
_new = iter(range(10_000))


def _promote(node):
    return {"move": "promote", "justification": "a producer", "child": {
        "name": f"p{next(_new)}", "description": "d", "criteria": [criterion(f"c{next(_new)}", "C")]}}


def _redecompose(node):
    return {"move": "redecompose", "justification": "again", "children": [
        {"name": f"r{next(_new)}", "covers": ["k"], "replaces": [node], "criteria": [criterion(f"c{next(_new)}", "C")]}]}


def _reworded(node):
    return {"move": "reassign", "decision": "accept", "justification": "reworded", "criteria": [
        criterion({"mid": "k", "root": "g"}.get(node, "kn"), f"wording {next(_new)}")]}


ANSWERS = {"junk": "not JSON", "empty": "", "a move that does not fit": {"move": "frobnicate", "decision": "frobnicate"},
           "go on, or reject": {"move": "resolve_block", "decision": "reject", "justification": "it stands", "prerequisites": []},
           "a later deadline": {"move": "reassign", "decision": "reject", "justification": "later", "extend_hours": 48},
           "reworded": _reworded, "promote": _promote, "redecompose": _redecompose, "block": None}


def _raise_it(run, tid, state):
    """The node's executor asks again whenever it is at work, for `state`."""
    if run.task(tid).state == State.CANCELLING:
        run.move(tid, Signal.CONFIRM_CANCEL)
    if run.task(tid).state == State.OFFERED:
        run.move(tid, Signal.ACCEPT)
    if run.task(tid).state != State.EXECUTING:
        return
    if state == "parked":
        run.e.parking.park_execution(TaskId(tid))
    else:
        run.move(tid, Signal.CHALLENGE if state == State.CHALLENGED else Signal.BLOCK, reason="the deadline: which key?")
        if state == State.ESCALATED:
            run.lapse(tid)


def _answering(run, answer):
    if answer is not None:
        run.model.says = type("Any", (dict,), {"get": lambda s, k, d=None: answer})()


@pytest.mark.parametrize("node", ["n", "root"])
@pytest.mark.parametrize("state", [State.BLOCKED, State.ESCALATED, State.CHALLENGED, "parked"])
@pytest.mark.parametrize("answer", list(ANSWERS))
def test_a_useless_answer_is_bought_a_bounded_number_of_times(run, node, state, answer):
    """The retry delay off, the executor of the node (and of each made beside it) asking again whenever it is at work."""
    _answering(run, ANSWERS[answer])
    for i in range(260):
        for t in list(run.e.all_tasks()):
            if t.state not in TERMINAL_STATES and (str(t.id) == node or str(t.id).startswith("mid.")):
                _raise_it(run, str(t.id), state)
        run.sweep()
        if i == 230:
            before = len(run.model.asked)
    # …each split one round, and one more after a machine's first answer from above; the goal's, one
    # …each split one round, and one more after a machine's first answer from above, each with a part's first question
    # free; the goal's, one, about the goal itself
    assert len(run.model.asked) == before <= (4 * (SPENT + 1) + SPENT if node == "n" else SPENT), run.model.asked
    if answer == "junk":
        assert before == (3 * SPENT + 2 if node == "n" else SPENT) and run.e.mover("root", "issuer") is None
        assert run.e.held_above("root"), "the goal's question is the person's"


def test_an_answer_from_above_is_one_more_round_and_not_without_end(run):
    """A machine's "go on" above, again and again, with nothing coming of it."""
    _answering(run, "not JSON")
    run.move("n", Signal.BLOCK, reason="no key")
    for _ in range(6):
        run.sweep(40)
        if run.task("mid").state == State.BLOCKED:
            with system_decides():
                run.move("mid", Signal.RESOLVE_BLOCK, run.task("root").assignee, external=True, action="go on")
    assert run.model.asked.count("n") == 2 * (SPENT + 1), "two rounds, each with n's first question free"
    token = CALLER.set(Principal("user", ("user",), "session", "a page", "local"))
    try:                                            # …the person's own move above: the goal's deadline
        assert TL.TOOLS["revise"](run.e, "root", agent="user", deadline="2099-01-01T00:00:00").get("accepted", True)
    finally:
        CALLER.reset(token)
    run.e.wait_idle()
    run.sweep(40)
    assert run.model.asked.count("n") == 3 * (SPENT + 1), "a person's answer is heard each time"


def _turns(e, n):
    """`n` turns on mid's split, each counted: about the split itself, not a part's first question."""
    for _ in range(n):
        e.turn_taken("mid", True, "plan")


def _deliver(e, tid="n", **kw):
    move(e, tid, Signal.DELIVER, result="r", **kw)


def test_what_is_progress_and_what_is_not(e):
    e.workforce.publish_roster({"bob": "llm-executor", "ann": "llm-executor"})
    start = e.turns("n")
    _turns(e, 5)
    assert e.turns("n") == start + 5 == e.turns("m"), "one count for the split"
    block(e)
    lift(e)                                         # …the machine's own answer
    assert e.turns("n") == 5
    _deliver(e, artifact="tree-1")
    assert e.turns("n") == 0, "a delivered tree"
    _turns(e, 5)
    move(e, "n", Signal.FAIL, "ann", failed_criteria=("kn",))
    t = e.graph.get_task(TaskId("n"))
    e.revise(t.id, dataclasses.replace(t.spec, description="n, reworded"), AgentId("ann"))
    e.wait_idle()
    move(e, "n", Signal.ACCEPT)
    _deliver(e, artifact="tree-1")
    assert state(e, "n") == State.VALIDATING and e.turns("n") == 5, "the tree seen before, a rewording"
    move(e, "n", Signal.FAIL, "ann", failed_criteria=("kn",))
    move(e, "mid", Signal.BLOCK, reason="n")
    move(e, "mid", Signal.RESOLVE_BLOCK, "boss", external=True, action="K2")
    assert e.turns("n") == 0, "a person's answer above"
    lift(e, "mid")
    _deliver(e, artifact="tree-2")
    _turns(e, 3)
    assert e.turns("n") == 3
    reviewer_passes(e, TaskId("n"))
    instrument_passes(e, TaskId("n"))      # …a seam between machines: the validator observed it (§10.3)
    move(e, "n", Signal.PASS, "ann")
    assert state(e, "n") == State.DONE and e.turns("m") == 0, "a part's PASS"


def test_a_restart_buys_no_turn_again(tmp_path):
    first = make_engine(storage=SqliteStorage(tmp_path / "p.db"))
    first.start()
    chain(first)
    block(first)
    _turns(first, SPENT - 1)
    assert not first.spent("n")
    _turns(first, 1)
    first.stop()
    again = make_engine(storage=SqliteStorage(tmp_path / "p.db"))
    again.start()
    try:
        assert again.spent("n") and again.spent("mid", split=True) and not again.spent("root")
    finally:
        again.stop()


def test_a_long_healthy_split_is_never_stopped():
    """Thirty parts, each answered several times and passed: far more turns than the bound, each part's PASS progress."""
    r = make_engine()
    r.start()
    try:
        part = lambda i: {"task_id": f"n{i}", "covers": ["c"], "assignee": "bob",
                          "spec": {"description": f"n{i}", "criteria": [criterion(f"k{i}", f"K{i}")]}}
        T.create_task(r, "root", {"description": "g", "criteria": [criterion("c", "C")], "accepted_risks": REGISTER},
                      assignee="ann", agent="user")
        r.wait_idle()
        move(r, "root", Signal.ACCEPT, "ann")
        T.decompose(r, "root", [part(i) for i in range(30)], accepted_risks=REGISTER, agent="ann")
        r.wait_idle()
        for i in range(30):
            tid = f"n{i}"
            move(r, tid, Signal.ACCEPT, "bob")
            for _ in range(SPENT - 1):
                r.turn_taken(tid, False, "external")
            assert not r.spent(tid), tid
            move(r, tid, Signal.DELIVER, "bob", result="done")
            reviewer_passes(r, TaskId(tid))
            move(r, tid, Signal.PASS, "ann")
            assert r.graph.get_state(TaskId(tid)) == State.DONE and r.turns("n0") == 0, tid
    finally:
        r.stop()


def test_parts_asking_once_each_and_passing_are_never_stopped():
    """Thirty parts at work at once, each asking its holder once before any delivers, then each passing."""
    r = make_engine()
    r.start()
    try:
        part = lambda i: {"task_id": f"n{i}", "covers": ["c"], "assignee": "bob",
                          "spec": {"description": f"n{i}", "criteria": [criterion(f"k{i}", f"K{i}")]}}
        T.create_task(r, "root", {"description": "g", "criteria": [criterion("c", "C")], "accepted_risks": REGISTER},
                      assignee="ann", agent="user")
        r.wait_idle()
        move(r, "root", Signal.ACCEPT, "ann")
        T.decompose(r, "root", [part(i) for i in range(30)], accepted_risks=REGISTER, agent="ann")
        r.wait_idle()
        for i in range(30):
            move(r, f"n{i}", Signal.ACCEPT, "bob")
            r.turn_taken(f"n{i}", False, "dispute")
        assert r.turns("n0") == 0 and not r.spent("n29")
        r.turn_taken("n0", False, "dispute")
        assert r.turns("n0") == 1, "a part's second question counts"
        for i in range(30):
            move(r, f"n{i}", Signal.DELIVER, "bob", result="done")
            reviewer_passes(r, TaskId(f"n{i}"))
            move(r, f"n{i}", Signal.PASS, "ann")
        assert r.turns("n0") == 0
    finally:
        r.stop()


@pytest.mark.parametrize("answer", ["promote", "redecompose"])
def test_a_chain_of_parts_the_holder_makes_is_bounded(run, answer):
    """Each new part the holder makes is asked at once: its first question is not free, so the chain ends at the bound."""
    _answering(run, ANSWERS[answer])
    for _ in range(150):
        for t in list(run.e.all_tasks()):
            if t.state not in TERMINAL_STATES and (str(t.id) == "n" or str(t.id).startswith("mid.")):
                _raise_it(run, str(t.id), State.ESCALATED if answer == "redecompose" else State.BLOCKED)
        run.sweep()
    made = [t for t in run.e.all_tasks() if str(t.id).startswith("mid.")]
    assert run.task("mid").state == State.BLOCKED
    # …a round, and one more after the machine's first answer from above (`test_an_answer_from_above_…`)
    on_mids = [a for a in run.model.asked if a not in ("mid", "root")]
    assert len(made) <= 2 * (SPENT + 1) and len(on_mids) <= 2 * (SPENT + 1), (len(made), on_mids)


def test_another_question_of_the_same_node_is_still_asked(run, monkeypatch):
    """mid's own question waits on the person; the split mid holds is its holder's to repair meanwhile."""
    run.move("mid", Signal.BLOCK, reason="no key")
    run.sweep(3)
    assert run.e.held_above("mid") and not run.e.held_above("mid", split=True)
    _owes(run, monkeypatch, "repair")
    run.model.says["mid"] = "not JSON"
    assert run.sweep(1) == ["mid", "mid"]


def test_no_signal_is_written_for_a_turn(run):
    run.move("n", Signal.BLOCK, reason="no key")
    run.model.says["n"] = "not JSON"
    before = len(run.e.audit_log())
    run.sweep(5)
    assert len(run.e.audit_log()) == before
    assert "its issuer's turn" in run.e.pipeline_log(1, "mid: ")[0]["message"]


def _owes(run, monkeypatch, question):
    """mid's split owed an answer (`split`: n's, a leaf larger than a session)."""
    monkeypatch.setattr(I, "review_due", lambda *a: False)
    if question == "plan":
        monkeypatch.setattr(run.e, "split_holes", lambda t: [SimpleNamespace(check_name="CHECK-1", details="d")]
                            if str(t) == "mid" else [])
    elif question == "repair":
        monkeypatch.setattr(run.e, "dep_order_refuted", lambda t: "against the order" if str(t) == "mid" else "")
    else:
        monkeypatch.setattr(run.e, "split_owed", lambda t: "larger than a session" if str(t) == "n" else None)
        monkeypatch.setattr(I, "_refine", lambda *a, **k: run.model.asked.append("n") or (False, "no plan came"))
    return "n" if question == "split" else "mid"


@pytest.mark.parametrize("question", ["plan", "repair"])
def test_a_splits_holder_blocks_on_his_own_node(run, monkeypatch, question):
    assert run.sweep(2) == []
    node = _owes(run, monkeypatch, question)
    assert run.sweep()[0] == node and run.task(node).state == State.BLOCKED and "not mine" in run.said(node)
    assert str(run.e.audit_log(TaskId(node))[-1].source) == str(run.task(node).assignee)


@pytest.mark.parametrize("question", ["plan", "repair", "split"])
def test_a_split_no_turn_moves_is_given_up(run, monkeypatch, question):
    node = _owes(run, monkeypatch, question)
    run.model.says[node] = "not JSON"
    for _ in range(100):
        run.sweep()
        if run.task(node).state == State.BLOCKED:
            break
    assert run.task(node).state == State.BLOCKED and run.model.asked.count(node) == SPENT, run.model.asked


def test_turns_that_only_rewrite_a_part_are_turns(run, monkeypatch):
    _owes(run, monkeypatch, "plan")
    run.model.says["mid"] = lambda _: {"move": "revise_child", "child_id": "n", "justification": "w", "covers": ["k"],
                                       "criteria": [criterion("kn", f"w{next(_new)}")]}
    for _ in range(60):
        run.sweep()
        if run.task("mid").state == State.BLOCKED:
            break
    assert run.task("mid").state == State.BLOCKED and run.model.asked.count("mid") == SPENT


def test_where_no_block_of_his_is_admitted_a_split_waits_unpaid(run, monkeypatch):
    node = _owes(run, monkeypatch, "repair")
    run.move("mid", Signal.BLOCK, reason="something else")
    monkeypatch.setattr(run.e, "block_clears_itself", lambda t: str(t.id) == "mid")
    run.model.says[node] = "not JSON"
    assert run.sweep(100).count(node) == SPENT


