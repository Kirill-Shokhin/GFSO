"""The root the person issues to his agent is a seam of his (§10.1): its issuer is the goal's issuer, the person, outside
the graph, and the moves
§11.2 gives an issuer are his. Who makes one is decided by the login alone (the author, 2026-11-22: «действовать от меня
может только агент залогиненный как user»): every issuer move is taken from a connection signed in as him with no
word beside the signal's own content, the step saying it is his to decide; words sent with it go on the feed. The
verdict alone asks them: `test_a_small_task_takes_the_canons_acts`, `test_the_mode_decides_who_holds_what`.

CONTROL: make `_the_persons_move` ask words for any issuer move again — the login case goes red; drop its verdict
refusal — the verdict case."""
from __future__ import annotations

import contextlib

import pytest

from gfso import tools_llm as TL
from gfso.config import CALLER, Principal
from gfso.core.types import AgentId, DoneReason, Signal, SignalData, State, TaskId
from tests.test_a_solo_chat_writes_its_own_plan_and_the_person_gives_the_go import ASKED, _filled, _gone, no_model  # noqa: F401
from tests.engines import old_record, _chat, _engine, its_plan

ROOT = TaskId("root")
HOLDER = "engineering"
WORDS = "LF, как в остальных файлах"


def _root_in(mode, state):
    """A root the person gave the go on in a solo chat, held by his agent under its own name — at work once it is taken —
    under `mode`, brought to `state` the way its agent brings it there."""
    e = _chat()
    # …his agent under its own name holds the root he issues: a seam of his (docs/notes/MODE_ON_THE_NODE.md step 7)
    out = TL.auto_decompose(e, plan=_filled(its_plan(e, ASKED)["text"]), user_said="да, делай так", assignee=HOLDER)
    assert str(e.graph.get_task(ROOT).assignee) == HOLDER, out
    old_record(e, mode)                    # …an earlier build's record, which decides nothing
    move = lambda s, **k: (e.send_signal_sync(SignalData(signal=s, task_id=ROOT, source=AgentId(HOLDER), **k)),
                           e.wait_idle())
    if e.graph.get_state(ROOT) == State.OFFERED:
        move(Signal.ACCEPT)
    if state == State.CHALLENGED:
        move(Signal.CHALLENGE, justification="which line ending does the person want?")
    elif state == State.BLOCKED:
        move(Signal.BLOCK, reason="the person's sample file is not in the repository", external=True)
    elif state == State.ESCALATED:
        t = e.graph.get_task(ROOT)
        t.state, t.done_reason = State.ESCALATED, DoneReason.FAIL
        e.graph.save_task(t)
    assert e.graph.get_state(ROOT) == state
    return e


def _feed(e):
    said = []
    real = e.emit_info
    e.emit_info = lambda kind, msg, *a, **k: (said.append(msg), real(kind, msg, *a, **k))[1]
    return said


MOVES = [(State.CHALLENGED, lambda e, **w: TL.TOOLS["signal"](e, "root", "REJECT_CHALLENGE", "user",
                                                                justification="the contract stands", **w)),
         (State.CHALLENGED, lambda e, **w: TL.TOOLS["signal"](e, "root", "ACCEPT_CHALLENGE", "user", **w)),
         (State.BLOCKED, lambda e, **w: TL.TOOLS["signal"](e, "root", "RESOLVE_BLOCK", "user", external=True, **w)),
         (State.EXECUTING, lambda e, **w: TL.TOOLS["signal"](e, "root", "CANCEL", "user", **w)),
         (State.ESCALATED, lambda e, **w: TL.TOOLS["reassign"](e, "root", HOLDER, **w)),
         (State.ESCALATED, lambda e, **w: TL.TOOLS["revise"](e, "root", deadline="2099-01-01T00:00:00", **w))]
IDS = ["reject_challenge", "accept_challenge", "resolve_block", "cancel", "reassign_escalated", "revise_escalated"]


@pytest.mark.parametrize("mode", ["solo", "semi"])
@pytest.mark.parametrize("state,move", MOVES, ids=IDS)
def test_an_issuer_move_on_the_root_is_the_logins_to_make(no_model, mode, state, move):
    e = _root_in(mode, state)
    with _agent():
        out = move(e)
    e.wait_idle()
    assert not TL.is_refusal(out) and e.graph.get_state(ROOT) != state, out


@contextlib.contextmanager
def _agent(name="user"):
    token = CALLER.set(Principal(name, (name,), "tok", "token"))
    try:
        yield
    finally:
        CALLER.reset(token)


def test_a_connection_signed_in_as_another_makes_none_of_them(no_model):
    e = _root_in("solo", State.BLOCKED)
    with _agent("exec-1"):
        out = TL.TOOLS["signal"](e, "root", "RESOLVE_BLOCK", "exec-1", external=True)
    assert not out.get("accepted") and e.graph.get_state(ROOT) == State.BLOCKED, out


def test_the_verdict_asks_his_words_no_more_than_any_move(no_model):
    """A PASS out of its state is refused by the state alone: no quote of his is asked (his word, 2026-12-04)."""
    e = _root_in("solo", State.EXECUTING)
    with _agent():
        out = TL.TOOLS["signal"](e, "root", "PASS", "user")
    assert TL.is_refusal(out) and "user_said" not in out["error"], out


def test_a_reassign_of_the_root_at_work_with_the_persons_words_is_taken(no_model):
    e = _root_in("solo", State.EXECUTING)
    said = _feed(e)
    with _agent():                       # …through a door: a call no door served is no connection of his
        out = TL.TOOLS["reassign"](e, "root", HOLDER, reason="other", user_said=WORDS)
    e.wait_idle()
    assert not TL.is_refusal(out) and e.graph.get_state(ROOT) == State.OFFERED, out
    assert any(WORDS in m for m in said), said


@pytest.mark.parametrize("state,move", MOVES, ids=IDS)
def test_the_same_move_with_the_persons_words_is_taken_and_heard_on_the_feed(no_model, state, move):
    e = _root_in("solo", state)
    said = _feed(e)
    with _agent():                       # …through a door: a call no door served is no connection of his
        out = move(e, user_said=WORDS)
    e.wait_idle()
    assert not TL.is_refusal(out) and e.graph.get_state(ROOT) != state, out
    assert any(WORDS in m for m in said), said


def test_the_persons_page_answers_the_challenge_with_no_words(no_model):
    e = _root_in("solo", State.CHALLENGED)
    token = CALLER.set(Principal("user", ("user",), "session", "a page", "local"))
    try:
        out = TL.TOOLS["signal"](e, "root", "REJECT_CHALLENGE", "user", justification="the contract stands")
    finally:
        CALLER.reset(token)
    e.wait_idle()
    assert not TL.is_refusal(out) and e.graph.get_state(ROOT) != State.CHALLENGED, out


def test_under_auto_the_system_still_answers_its_own_roots_dispute(no_model):
    """The root's issuer under `auto` is the system (§10.1): its moves need nobody's words."""
    assert TL._the_persons_move(_engine(), ROOT, "REJECT_CHALLENGE") is None


@pytest.mark.parametrize("state", [State.CHALLENGED, State.BLOCKED, State.ESCALATED])
def test_the_step_on_the_roots_issuer_move_says_it_is_the_persons(no_model, state):
    e = _root_in("solo", state)
    with _agent():                       # …read through a door, as his agent reads it
        step = next(s for s in TL.TOOLS["next_steps"](e)["steps"] if s["task_id"] == "root")
    assert "This is YOURS" not in step["directive"] and "It is YOURS" not in step["directive"], step
    assert "the person's to answer" in step["directive"] and "user_said" not in step["directive"], step
