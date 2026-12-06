"""A question its issuer cannot answer goes up as his own BLOCK on the node he executes, one issuer at a time, to the goal's
(§10.1, §11.2): whoever executes and whatever the mode. Where his own node admits no BLOCK, a machine that says it
cannot answer is not asked again until that node moves; at the goal the system is asked as any holder is, and then it is
the person's, whose door was open all along.

CONTROL (run): let `climbs_to` return the root — the level cases go red; drop `he_cannot`'s line — the asked-once
cases; return False from `carried_up` — the carried question is paid for again; from `_waits_on_itself` — the circle
cases; drop the parts' words from `block_up` — the verbatim case; `held_above` from `mover` — the wake-up case;
`names` out of `carried_up` — the block about something else."""
from __future__ import annotations


import pytest

from gfso import config as C, issuer as I, tools as T, tools_llm as TL
from gfso.core.types import Mode, Signal, State, TaskId
from tests.support import REGISTER, criterion, make_engine
from tests.test_nothing_is_paid_while_a_node_stands_blocked import a_run, chain, lift, move as by_hand
from tests import test_nothing_is_paid_while_a_node_stands_blocked as W
from tests.test_the_mode_decides_who_holds_what import _admit, _engine, _kid

ASKED = "which vault key?\nthe old one is gone"


@pytest.fixture(autouse=True)
def _no_l2(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "0")


@pytest.fixture
def run(tmp_path, monkeypatch):
    yield from a_run(tmp_path, monkeypatch)


def test_it_goes_up_one_issuer_at_a_time_and_stops_at_the_person(run):
    run.move("n", Signal.BLOCK, reason=ASKED)
    assert run.sweep() == ["n"] and run.states() == {"root": State.EXECUTING, "mid": State.BLOCKED, "n": State.BLOCKED,
                                                     "m": State.EXECUTING}, "one level, never past it"
    assert str(run.e.audit_log(TaskId("mid"))[-1].source) == str(run.task("mid").assignee)
    assert run.sweep() == ["mid"] and run.task("root").state == State.BLOCKED
    assert run.sweep() == ["root"], "the goal's system issuer, once"
    assert run.sweep(50) == [] and not run.e.stops.paused()


def test_the_words_go_up_verbatim_of_every_part_that_stands(run):
    run.move("n", Signal.BLOCK, reason=ASKED)
    run.move("m", Signal.CHALLENGE, reason="KM cannot be decided")
    run.sweep()
    said = run.said("mid")
    assert ASKED in said and "KM cannot be decided" in said and "not mine: " in said, said
    run.sweep()
    assert ASKED in run.said("root") and "KM cannot be decided" in run.said("root")


def test_a_part_blocked_later_is_asked_once_and_carried_by_the_next(run):
    run.move("n", Signal.BLOCK, reason=ASKED)
    run.sweep()
    run.move("m", Signal.BLOCK, reason="no schema")
    asked = run.sweep()
    assert asked.count("m") == 1 and "block" not in _admissible(run, "m")
    assert run.sweep(20).count("m") == 0
    run.move("root", Signal.RESOLVE_BLOCK, "user", external=True, action="go on")   # …the goal's block, raised meanwhile
    run.move("mid", Signal.RESOLVE_BLOCK, run.task("root").assignee, external=True, action="key K2")
    assert "block" in _admissible(run, "m")
    assert set(run.sweep()) >= {"n"} and "key K2" in "".join(run.model.prompts[-2:])
    assert "no schema" in run.said("mid")


def _admissible(run, tid, q="external"):
    return I.moves_for(run.e, run.task(tid), q)


@pytest.mark.parametrize("state,asked_again", [(State.EXECUTING, True), (State.REWORKING, True), (State.OFFERED, True),
                                               (State.BLOCKED, False), (State.VALIDATING, False),
                                               (State.CHALLENGED, False), (State.ESCALATED, False)])
def test_where_the_node_above_stands_decides_whether_it_goes_up(run, state, asked_again):
    """EXECUTING, REWORKING and an OFFERED taken first admit BLOCK (§12.4); elsewhere he is asked once, with no `block`."""
    if state in (State.BLOCKED, State.ESCALATED):
        run.move("mid", Signal.BLOCK, reason="its own")
    if state == State.ESCALATED:
        run.lapse("mid")
    if state == State.CHALLENGED:
        run.move("mid", Signal.CHALLENGE, reason="its own")
    if state in (State.VALIDATING, State.REWORKING, State.OFFERED):
        t = run.task("mid")
        t.state = state
        run.e.graph.save_task(t)
    assert run.task("mid").state == state
    run.move("n", Signal.BLOCK, reason=ASKED)
    assert ("block" in _admissible(run, "n")) is asked_again
    got = run.sweep()
    assert got.count("n") == 1
    if asked_again:
        assert ASKED in run.said("mid")
    else:
        assert run.sweep(20).count("n") == 0 and run.task("n").state == State.BLOCKED


def test_back_at_work_the_question_is_asked_again_with_block(run):
    t = run.task("mid")
    t.state = State.VALIDATING
    run.e.graph.save_task(t)
    run.move("n", Signal.BLOCK, reason=ASKED)
    run.sweep(3)
    run.move("mid", Signal.FAIL, run.task("root").assignee, failed_criteria=("k",))
    assert run.task("mid").state == State.REWORKING
    assert run.sweep() == ["n"] and ASKED in run.said("mid")


def test_a_wait_that_lapsed_into_the_decision_is_the_same_wait(run):
    run.move("mid", Signal.BLOCK, reason="its own")
    run.move("n", Signal.BLOCK, reason=ASKED)
    assert run.sweep().count("n") == 1
    run.lapse("n")
    assert run.task("n").state == State.ESCALATED and run.sweep(5).count("n") == 0


@pytest.mark.parametrize("q,state", [("dispute", State.CHALLENGED), ("escalation", State.ESCALATED)])
def test_a_dispute_and_a_decision_go_up_too(run, q, state):
    run.move("n", Signal.CHALLENGE, reason=ASKED) if q == "dispute" else (run.move("n", Signal.BLOCK, reason=ASKED),
                                                                         run.lapse("n"))
    assert run.task("n").state == state and "block" in _admissible(run, "n", q)
    assert run.sweep() == ["n"] and ASKED in run.said("mid") and run.task("n").state == state


def test_where_he_issues_to_himself_there_is_no_one_to_hand_it_to():
    """A-B-A and one scope: the node he executes for another is the nearest above he does not issue himself (§10.3)."""
    e = make_engine()
    e.start()
    part = lambda tid, cov, who: {"task_id": tid, "covers": [cov], "assignee": who,
                                  "spec": {"description": tid, "criteria": [criterion("c" + tid, tid)]}}
    T.create_task(e, "root", {"description": "g", "criteria": [criterion("c", "C")], "accepted_risks": REGISTER},
                  assignee="ann", agent="user")
    e.wait_idle()
    for tid, who, kid in (("root", "ann", ("a", "bob")), ("a", "bob", ("b", "bob")), ("b", "bob", ("c2", "ann")),
                          ("c2", "ann", ("d", "bob")), ("d", "bob", None)):
        by_hand(e, tid, Signal.ACCEPT, who)
        if kid:
            T.decompose(e, tid, [part(kid[0], "c" if tid == "root" else "c" + tid, kid[1])], accepted_risks=REGISTER, agent=who)
            e.wait_idle()
    up = {t: str(e.climbs_to(t).id) if e.climbs_to(t) else None for t in ("a", "b", "c2", "d")}
    assert up == {"a": "root", "b": "a", "c2": "a", "d": "c2"}, up
    e.stop()


def test_a_person_in_the_chain_sends_it_up_by_the_same_signal(tmp_path):
    e = make_engine()
    e.start()
    chain(e)
    by_hand(e, "n", Signal.BLOCK, reason=ASKED)
    step = next(s for s in TL.TOOLS["next_steps"](e, actor="ann")["steps"] if s["task_id"] == "n")
    assert "BLOCK 'mid'" in step["directive"], step
    by_hand(e, "mid", Signal.BLOCK, reason=ASKED)
    assert e.graph.get_state(TaskId("mid")) == State.BLOCKED
    step = next(s for s in TL.TOOLS["next_steps"](e, actor="ann")["steps"] if s["task_id"] == "n")
    assert "BLOCK 'mid'" not in step["directive"], "he is BLOCKED there already"
    lift(e, "mid", "the key is K2")
    assert "the key is K2" in str(TL.TOOLS["get_task"](e, "n").get("blocks_answered"))
    e.stop()


# --- waits in a circle

def _waits_on(run, consumer, producer):
    run.move(consumer, Signal.BLOCK, reason=f"needs {producer}", blocker_task_ids=(TaskId(producer),))


def test_a_block_whose_wait_leads_back_to_it_is_asked_of_its_issuer(run):
    """mid waits on p, p on n, and n's question is mid's holder's: nobody was asked."""
    _admit(run.e, "root", _kid("mid", ["g"], criterion("k", "K")), _kid("p", ["g"], criterion("kp", "KP")))
    run.move("p", Signal.ACCEPT)
    _waits_on(run, "mid", "p")
    assert run.e.block_clears_itself(run.task("mid")), "p is at work: a wait"
    run.move("n", Signal.BLOCK, reason=ASKED)
    assert run.e.block_clears_itself(run.task("mid")), "n is no one p waits on"
    _waits_on(run, "p", "n")
    assert not run.e.block_clears_itself(run.task("mid"))
    assert "mid" in {str(t) for t, _ in I.open_questions(run.e)} | {
        str(t) for t in ("mid",) if run.e.block_is_the_splits(TaskId(t))}


def test_two_blocked_on_each_other_are_each_asked_of_their_issuer(run):
    _admit(run.e, "root", _kid("mid", ["g"], criterion("k", "K")), _kid("p", ["g"], criterion("kp", "KP")))
    run.move("p", Signal.ACCEPT)
    _waits_on(run, "mid", "p")
    assert run.e.block_clears_itself(run.task("mid"))
    _waits_on(run, "p", "mid")
    assert not run.e.block_clears_itself(run.task("mid")) and not run.e.block_clears_itself(run.task("p"))
    run.sweep(3)
    assert run.task("root").state == State.BLOCKED and run.sweep(50) == [], "it goes up and is the person's"
    assert "mid" in run.said("root") and "p (" in run.said("root"), run.said("root")


def test_blocked_on_its_own_part_that_stands_on_it(run):
    _waits_on(run, "mid", "n")
    run.move("n", Signal.BLOCK, reason=ASKED)
    assert not run.e.block_clears_itself(run.task("mid"))


# --- the goal

def test_the_person_is_woken_once_the_system_was_asked_and_did_not_decide(run):
    run.move("root", Signal.BLOCK, reason=ASKED)
    wait = lambda: TL.needs_its_customer(TL.TOOLS["next_steps"](run.e, actor="user"))
    with_token = C.CALLER.set(C.Principal("user", ("user",), "tok", "token"))
    try:
        assert wait() is None, "the system's question is not asked of him yet"
        run.sweep()
        assert "yours" in str(wait()), TL.TOOLS["next_steps"](run.e, actor="user")
        out = TL.TOOLS["signal"](run.e, "root", "RESOLVE_BLOCK", "user", external=True, action="key K2")
        run.e.wait_idle()
        assert out["accepted"] and wait() is None
    finally:
        C.CALLER.reset(with_token)


def test_a_transport_that_failed_asked_nobody(run, monkeypatch):
    run.move("root", Signal.BLOCK, reason=ASKED)
    monkeypatch.setattr(run.model, "complete", lambda *a, **k: "")
    run.sweep(3)
    assert not run.e.held_above("root")


def test_the_system_at_the_goal_has_the_turns_any_holder_has(run):
    run.model.says["root"] = {"move": "resolve_block", "justification": "go on", "prerequisites": []}
    for _ in range(60):
        if run.task("root").state == State.EXECUTING:
            run.move("root", Signal.BLOCK, reason=ASKED)
        run.sweep()
    assert run.model.asked.count("root") == I.FREE_ANSWERS and run.e.held_above("root")
    assert run.e.mover("root", "issuer") is None


def test_a_block_about_something_else_carries_nobodys_question(run):
    """mid's holder blocks on his own matter, or on one of his parts: the other's question is still asked of him, once."""
    run.move("n", Signal.BLOCK, reason=ASKED)
    run.move("m", Signal.BLOCK, reason="no schema")
    run.move("mid", Signal.BLOCK, reason="m: no schema; nothing about the other, n.x or an-n")
    assert run.e.carried_up(run.task("m")) and not run.e.carried_up(run.task("n"))
    asked = run.sweep(50)
    assert (asked.count("n"), asked.count("m")) == (1, 0), asked


def test_a_dispute_at_the_goal_the_system_cannot_answer_is_the_persons(run):
    run.move("root", Signal.CHALLENGE, reason="g cannot be decided")
    assert TL.needs_its_customer(TL.TOOLS["next_steps"](run.e, actor="user")) is None
    run.model.says["root"] = "not JSON"
    assert run.sweep(50) == ["root"] * I.FREE_ANSWERS
    token = C.CALLER.set(C.Principal("user", ("user",), "tok", "token"))
    try:
        assert "yours" in str(TL.needs_its_customer(TL.TOOLS["next_steps"](run.e, actor="user")))
        assert TL.TOOLS["signal"](run.e, "root", "REJECT_CHALLENGE", "user", justification="it stands")["accepted"]
    finally:
        C.CALLER.reset(token)


# --- the other modes

def _moded(run_factory, tmp_path, monkeypatch, mode):
    """The run under `mode`'s record, its nodes held as that mode's go names them: under SEMI the goal the person's and
    its part a machine's — named, since no record hands a part to anyone (docs/notes/MODE_ON_THE_NODE.md step 2)."""
    monkeypatch.setattr(W, "_engine", lambda m: _engine(mode))
    if mode == Mode.SEMI:
        monkeypatch.setattr(W, "MID", "exec-1")
    yield from run_factory(tmp_path, monkeypatch)


@pytest.fixture
def semi(tmp_path, monkeypatch):
    yield from _moded(a_run, tmp_path, monkeypatch, Mode.SEMI)


@pytest.fixture
def solo(tmp_path, monkeypatch):
    yield from _moded(a_run, tmp_path, monkeypatch, Mode.SOLO)


def test_under_semi_the_machines_question_goes_up_to_the_holder_and_waits_for_him(semi):
    assert str(semi.task("root").assignee) == "user" and str(semi.task("mid").assignee).startswith("exec")
    semi.move("n", Signal.BLOCK, reason=ASKED)
    assert semi.sweep() == ["n"] and semi.task("mid").state == State.BLOCKED and ASKED in semi.said("mid")
    assert semi.sweep(50) == [] and semi.task("root").state == State.EXECUTING
    step = next(s for s in TL.TOOLS["next_steps"](semi.e, actor="user")["steps"] if s["task_id"] == "mid")
    assert step["mine"], step
    semi.move("mid", Signal.RESOLVE_BLOCK, "user", external=True, action="key K2")
    semi.sweep()
    assert "key K2" in semi.model.prompts[-1], "the machine below reads his answer"


def test_under_solo_there_is_no_one_above_the_holder_and_nothing_is_paid(solo):
    assert {str(solo.task(t).assignee) for t in solo.states()} == {"user"}
    solo.move("n", Signal.BLOCK, reason=ASKED)
    assert solo.e.climbs_to("n") is None and solo.sweep(50) == [] and solo.task("mid").state == State.EXECUTING
    step = next(s for s in TL.TOOLS["next_steps"](solo.e, actor="user")["steps"] if s["task_id"] == "n")
    assert step["mine"] and "BLOCK 'mid'" not in step["directive"], step
    solo.move("n", Signal.RESOLVE_BLOCK, "user", external=True, action="key K2")
    assert solo.task("n").state == State.EXECUTING
