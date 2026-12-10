"""A repeat of a move — node, version, signer, signal, content — joins it while it is undecided and is answered as accepted
already once it stands, with nothing written (§12.11); another move meanwhile is told the earlier one is undecided; a
move made again where the node admits it again (a DELIVER after a FAIL) is a new one.

CONTROL: tell a repeat by node and signal alone, or look for a standing move past a state that admits it — and these
fail."""
from __future__ import annotations

import sys
import threading

import pytest

import gfso.engine as engine
import gfso.tools as T
import gfso.tools_llm as TL
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.core.types import AgentId, Signal, SignalData, State, TaskId
from gfso.engine.acts import Act, Acts, Outcome
from gfso.engine.validation import heard_on
from gfso.issuer import signal_ok
from tests.engines import old_record
from tests.support import HeldStep, REGISTER, criterion, make_engine
from tests.test_a_solo_chat_writes_its_own_plan_and_the_person_gives_the_go import door

ROOT = TaskId("root")


def _taken(e):
    e.start()
    T.create_task(e, "root", {"description": "x", "accepted_risks": REGISTER, "criteria": [criterion("f", "c")]},
                  assignee="me")
    assert T.signal(e, "root", "ACCEPT", "me")["accepted"]
    return e


@pytest.fixture
def e():
    e = _taken(make_engine(validate_signals=False, state_timeout=0))
    yield e
    e.stop()


def _deliver(e, said="one", **kw):
    return T.signal(e, "root", "DELIVER", "me", result=said, **kw)


def _rows(e, sig=Signal.DELIVER):
    return [(a.result, a.rejected) for a in e.audit_log(ROOT) if a.signal == sig]


def test_a_repeat_of_an_undecided_move_joins_it(e, monkeypatch):
    held, entered, got = HeldStep(e, lambda sd: sd.signal == Signal.DELIVER, monkeypatch), [], []
    e.on_transition(lambda tid, old, new, sig: entered.append(new))
    assert _deliver(e)["sent"] is True
    again = _deliver(e)
    assert again["undecided"] and again["sent"] is True, again
    waiting = threading.Event()
    monkeypatch.setattr(e, "_answered", lambda act, timeout: waiting.set() or act.ended.wait(60))
    joined = threading.Thread(target=lambda: got.append(_deliver(e)))
    joined.start()
    assert waiting.wait(60)
    held.release()
    joined.join(60)
    assert got[0]["accepted"] is True and "already" not in got[0], got
    assert _rows(e) == [("one", False)] and entered.count(State.VALIDATING) == 1


def test_a_repeat_of_a_move_that_stands_is_accepted_already(e):
    entered = []
    assert _deliver(e, self_validation="PASS")["accepted"]
    log, e_ = len(e.audit_log()), e.on_transition(lambda *a: entered.append(a))
    out = _deliver(e, self_validation="PASS")
    assert out["accepted"] is True and out["already"] and out["state"] == "VALIDATING", out
    assert len(e.audit_log()) == log and not entered
    assert T.signal(e, "root", "PASS", "me")["accepted"]
    assert _deliver(e, self_validation="PASS")["already"], "it stands past its PASS too"
    assert T.signal(e, "root", "PASS", "me")["already"]


@pytest.mark.parametrize("other", [{"said": "two"}, {"self_validation": "FAIL"}, {"build": "make"}])
def test_another_content_is_another_move_and_answered_by_its_own_row(e, other):
    assert _deliver(e)["accepted"]
    out = _deliver(e, **other)
    assert out["accepted"] is False and "VALIDATING" in out["error"] and _rows(e)[-1][1] is True, out


def test_another_signers_repeat_is_not_this_one(e):
    assert _deliver(e)["accepted"]
    assert T.signal(e, "root", "DELIVER", "a-stranger", result="one")["accepted"] is False


def test_another_move_while_one_is_undecided_is_told_so(e, monkeypatch):
    held = HeldStep(e, lambda sd: sd.signal == Signal.DELIVER, monkeypatch)
    assert _deliver(e)["undecided"]
    for out in (_deliver(e, "two"), T.signal(e, "root", "BLOCK", "me", reason="stuck")):
        assert out["undecided"] and out["sent"] is False and out["accepted"] is None and "DELIVER on this node" in out["why"], out
    held.release()
    assert _rows(e) == [("one", False)] and _rows(e, Signal.BLOCK) == []
    assert _deliver(e, "two")["accepted"] is False, "…and once it is decided the other is sent, and answered by its own row"


def test_a_delivery_after_a_fail_is_a_new_one_and_a_failed_one_never_stands(e):
    assert _deliver(e)["accepted"]
    assert T.signal(e, "root", "FAIL", "me", failed_criteria=["f"], reason="no")["accepted"]
    out = _deliver(e)
    assert out["accepted"] and "already" not in out and _rows(e) == [("one", False)] * 2
    assert T.signal(e, "root", "FAIL", "me", failed_criteria=["f"], reason="no")["accepted"], "a FAIL of the new delivery"
    assert _deliver(e, "two")["accepted"]
    assert _deliver(e)["accepted"] is False, "the failed delivery again: its own refusal, not the old acceptance"


def test_the_same_words_under_a_new_version_are_a_new_move(e):
    spec = e.graph.get_task(ROOT).spec
    assert T.signal(e, "root", "ACCEPT", "me")["already"]
    e.revise(ROOT, spec, AgentId("me"))
    out = T.signal(e, "root", "ACCEPT", "me")
    assert out["accepted"] and "already" not in out
    assert len(_rows(e, Signal.ACCEPT)) == 2
    assert T.signal(e, "root", "BLOCK", "me", reason="r")["accepted"]
    assert T.signal(e, "root", "RESOLVE_BLOCK", "me", external=True)["accepted"]
    assert "already" not in T.signal(e, "root", "BLOCK", "me", reason="r"), "a block after its answer is a new block"


def test_a_repeat_is_known_after_a_restart(tmp_path):
    e = _taken(make_engine(SqliteStorage(str(tmp_path / "g.db")), validate_signals=False, state_timeout=0))
    assert _deliver(e, self_validation="PASS")["accepted"]
    e.stop()
    e = make_engine(SqliteStorage(str(tmp_path / "g.db")), validate_signals=False, state_timeout=0)
    e.start()
    assert _deliver(e, self_validation="PASS").get("already") and _deliver(e)["accepted"] is False
    e.stop()


def test_a_delivery_of_the_version_before_does_not_stand(e):
    assert _deliver(e)["accepted"]
    e.revise(ROOT, e.graph.get_task(ROOT).spec, AgentId("me"))
    out = _deliver(e)
    assert out["accepted"] is False and "OFFERED" in out["error"], out


def _cancelled(e):
    assert T.signal(e, "root", "CANCEL", "me", reason="r")["accepted"]


def _abandoned(e):
    _cancelled(e)
    assert T.signal(e, "root", "CONFIRM_CANCEL", "me", in_flight="none")["accepted"]


def _spent(e):
    e.graph.update_task(ROOT, iteration=e.graph.get_task(ROOT).max_iterations)
    assert T.signal(e, "root", "FAIL", "me", failed_criteria=["f"], reason="no")["accepted"]


def _lapsed(e):
    e.send_signal_sync(SignalData(signal=Signal.TIMEOUT, task_id=ROOT))


@pytest.mark.parametrize("act, state", [(_cancelled, "CANCELLING"), (_abandoned, "ABANDONED"), (_spent, "ESCALATED"),
                                        (_lapsed, "ESCALATED")])
def test_what_was_taken_back_stands_no_more(e, act, state):
    assert _deliver(e)["accepted"]
    act(e)
    assert e.graph.get_state(ROOT).name == state
    log = len(e.audit_log())
    for out in (_deliver(e), T.signal(e, "root", "ACCEPT", "me")):
        assert out["accepted"] is False and state in out["error"], out
    assert len(e.audit_log()) == log + 2
    if act is _abandoned:          # …the moves that took it back stand themselves
        assert T.signal(e, "root", "CANCEL", "me", reason="r")["already"]
        assert T.signal(e, "root", "CONFIRM_CANCEL", "me", in_flight="none")["already"]
    if act is _spent:
        assert T.signal(e, "root", "FAIL", "me", failed_criteria=["f"], reason="no")["already"]


def test_one_content_under_two_versions_is_two_moves(e):
    sd = lambda: SignalData(signal=Signal.ACCEPT, task_id=ROOT, source=AgentId("me"), act=Act())
    acts, first, sends = Acts(e.graph), sd(), lambda _sd: None
    assert acts.enter(first, sends) == (None, False, None) and acts.enter(sd(), sends) == (first, True, None)
    e.revise(ROOT, e.graph.get_task(ROOT).spec, AgentId("me"))
    assert acts.enter(sd(), sends) == (first, False, None)


@pytest.mark.parametrize("by, said, unsaid", [
    ("me", "your DELIVER", "not yours"), ("boss", "boss's CANCEL", "Ask for that one"),
    ("system", "the system's (signed as me) CANCEL", "Ask for that one")])
def test_an_undecided_move_is_told_with_whose_it_is(e, monkeypatch, by, said, unsaid):
    own = by == "me"
    held = HeldStep(e, lambda sd: sd.signal == (Signal.DELIVER if own else Signal.CANCEL), monkeypatch)
    t = threading.Thread(target=lambda: _deliver(e) if own else T.signal(e, "root", "CANCEL", "boss", reason="r")
                         if by == "boss" else signal_ok(e, ROOT, Signal.CANCEL, "me", reason="r"))
    t.start()
    assert held.reached.wait(60)
    out = _deliver(e, "two")
    assert out["sent"] is False and said in out["why"] and unsaid not in out["why"], out
    held.release()
    t.join(60)


def test_a_doors_move_joins_the_same_one_a_system_sender_sent(e, monkeypatch):
    held, got = HeldStep(e, lambda sd: sd.signal == Signal.DELIVER, monkeypatch), []
    sender = threading.Thread(target=lambda: got.append(e.send_signal_sync(
        SignalData(signal=Signal.DELIVER, task_id=ROOT, source=AgentId("me"), result="one"))))
    sender.start()
    assert held.reached.wait(60)
    out = _deliver(e)
    assert out["undecided"] and out["sent"] is True, out
    other = _deliver(e, "two")
    assert other["sent"] is False and "DELIVER on this node" in other["why"], other
    held.release()
    sender.join(60)
    assert got[0].result == "one" and _rows(e) == [("one", False)] and _deliver(e)["already"]


def test_a_system_senders_move_is_entered_beside_another_and_both_are_known():
    sd = lambda said: SignalData(signal=Signal.DELIVER, task_id=ROOT, source=AgentId("me"), result=said, act=Act())
    acts, one, two = Acts(make_engine().graph), sd("one"), sd("two")
    acts.beside(one), acts.beside(two)
    ask = lambda said: acts.enter(sd(said), lambda _sd: None)[:2]
    assert ask("one") == (one, True) and ask("two") == (two, True) and ask("three") == (one, False)
    one.act.end()
    assert ask("three") == (two, False)
    two.act.end()
    assert ask("three") == (None, False) and ask("three")[1] is True


def test_a_move_that_sends_nothing_is_joined_by_no_one():
    sd = lambda: SignalData(signal=Signal.DELIVER, task_id=ROOT, source=AgentId("me"), result="one", act=Act())
    acts, why = Acts(make_engine().graph), Outcome(barred={"error": "no"})
    assert acts.enter(sd(), lambda _sd: why) == (None, False, why)
    assert acts.enter(sd(), lambda _sd: None) == (None, False, None)


def test_the_checks_and_the_entry_are_one_step():
    """A second call of the move comes while the first is at its checks: it joins it, never sends beside it."""
    sd = lambda: SignalData(signal=Signal.DELIVER, task_id=ROOT, source=AgentId("me"), result="one", act=Act())
    acts, first, got, over = Acts(make_engine().graph), sd(), [], threading.Event()
    second = threading.Thread(target=lambda: (got.append(acts.enter(sd(), lambda _sd: None)), over.set()))
    assert acts.enter(first, lambda _sd: (second.start(), over.wait(1), None)[-1]) == (None, False, None)
    second.join(60)
    assert got == [(first, True, None)]


def test_a_repeat_beside_a_repeat_is_told_the_delivery_stands(e, monkeypatch):
    """A's repeat is paused at its checks, and again as its waiters are woken; B's repeat comes meanwhile."""
    assert _deliver(e)["accepted"]
    real, at_checks, go, entered, woken, on, got = engine.standing, *(threading.Event() for _ in range(5)), {}

    def paused(audit, sd):
        if not at_checks.is_set():
            wake = sd.act.ended.set
            sd.act.ended.set = lambda: (wake(), woken.set(), on.wait(60))
            at_checks.set()
            assert go.wait(60)
        return real(audit, sd)
    monkeypatch.setattr(engine, "standing", paused)
    call = lambda k: threading.Thread(target=lambda: got.update({k: _deliver(e)}))
    a, b, enter = call("a"), call("b"), e._undecided.enter
    a.start()
    assert at_checks.wait(60)
    monkeypatch.setattr(e._undecided, "enter", lambda *x: (enter(*x), entered.set())[0])
    b.start()
    entered.wait(1)                                   # …B has joined A where it could, or is held at the lock
    go.set()
    assert woken.wait(60)
    b.join(60)
    on.set()
    a.join(60)
    assert all(o["accepted"] is True and o.get("already") for o in (got["a"], got["b"])), got


def test_repeats_of_a_standing_move_at_once_are_each_answered_whole(e):
    """8 threads, the interpreter switching every microsecond: none is told a standing delivery is withdrawn or unknown."""
    assert _deliver(e)["accepted"]
    got, was = [], sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    try:
        ts = [threading.Thread(target=lambda: [got.append(_deliver(e)) for _ in range(25)]) for _ in range(8)]
        [t.start() for t in ts], [t.join(300) for t in ts]
    finally:
        sys.setswitchinterval(was)
    assert len(got) == 200 and all(o["accepted"] is True and o.get("already") for o in got), \
        [o for o in got if not o.get("already")][:3]


@pytest.mark.parametrize("sig, kw", [("PASS", {}), ("FAIL", {"failed_criteria": ["f"], "reason": "no"})])
def test_a_verdict_said_twice_keeps_the_persons_words_once(sig, kw):
    e = make_engine(validate_signals=False, state_timeout=0)
    e.start()
    old_record(e, "solo", hands=None)
    # …his seam: the root his agent holds under its own name (docs/notes/MODE_ON_THE_NODE.md step 7)
    T.create_task(e, "root", {"description": "x", "accepted_risks": REGISTER, "criteria": [criterion("f", "c")]},
                  assignee="engineering")
    e.graph.update_task(ROOT, max_iterations=0)
    for s, more in (("ACCEPT", {}), ("DELIVER", {"result": "one"})):
        assert T.signal(e, "root", s, "engineering", **more)["accepted"]
    feed, real = [], e.emit_info
    e.emit_info = lambda kind, msg, *a, **k: (feed.append(msg), real(kind, msg, *a, **k))[1]
    def sign():
        with door():                     # …through a door, as his connection signs
            return TL.TOOLS["signal"](e, "root", sig, "user", user_said="their words", confirm=True, **kw)
    assert sign()["accepted"]
    log = len(e.audit_log())
    assert sign().get("already") and len(e.audit_log()) == log
    assert [h["said"] for h in heard_on(e.graph, "root")] == ["their words"]
    assert sum("their words" in m for m in feed) == 2, "…the feed alone says each call: its line is written before the move"
    e.stop()
