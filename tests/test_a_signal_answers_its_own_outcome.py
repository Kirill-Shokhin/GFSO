"""A `signal` call is answered by the outcome of that very move on the log (§11.1, §11.6, §12.11) — accepted, refused, or
undecided while the log does not say. Measured 2026-12-03 under a slowed engine: answered `accepted: false` after 5 s,
the DELIVER then landed; a second DELIVER was answered `accepted: true` by the first one's row, its own refused.

CONTROL: read a missing row as a refusal, read the node's last row for the move's own, or let a sender withdraw a move
the engine took — and these fail."""
from __future__ import annotations

import threading
import time

import pytest

import gfso.driver as driver
import gfso.engine.loop as loop
import gfso.issuer as I
import gfso.tools as T
from gfso.core.types import AgentId, Signal, SignalData, State, TaskId
from gfso.engine.acts import ANSWER_S, NO_ROW_YET, Act, Outcome
from gfso.engine.undecided import Undecided
from gfso.reports import report_into_signals
from tests.support import HeldStep, REGISTER, criterion, make_engine

ROOT = TaskId("root")


@pytest.fixture
def e():
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    T.create_task(e, "root", {"description": "x", "accepted_risks": REGISTER, "criteria": [criterion("f", "c")]},
                  assignee="me")
    assert T.signal(e, "root", "ACCEPT", "me")["accepted"]
    yield e
    e.stop()


def _deliver(e, said="one"):
    return T.signal(e, "root", "DELIVER", "me", result=said)


def _delivers(e):
    return [(a.result, a.rejected) for a in e.audit_log(ROOT) if a.signal == Signal.DELIVER]


def _undecided(out, sent):
    assert out["undecided"] is True and out["sent"] is sent and out["accepted"] is None, out
    assert not T.is_refusal(out) and "error" not in out and out["why"], out


def test_a_move_the_engine_is_on_is_undecided_and_lands_as_it_lands(e, monkeypatch):
    held = HeldStep(e, lambda sd: sd.signal == Signal.DELIVER, monkeypatch)
    _undecided(_deliver(e), sent=True)
    assert _delivers(e) == [] and not e.tech_reports(), "a move in hand is no failure of the system's"
    held.release()
    assert _delivers(e) == [("one", False)] and not e.tech_reports()


def test_a_move_the_engine_never_took_is_withdrawn_and_never_lands(e, monkeypatch):
    held = HeldStep(e, lambda sd: sd.task_id == "another", monkeypatch)
    e.send_signal(SignalData(signal=Signal.CANCEL, task_id=TaskId("another"), source=AgentId("me")))
    _undecided(_deliver(e), sent=False)
    held.release()
    assert _delivers(e) == [] and e.graph.get_state(ROOT) == State.EXECUTING
    assert any("withdrawn" in r["text"] for r in e.tech_reports())
    assert _deliver(e)["accepted"] is True and _delivers(e) == [("one", False)]


def test_a_move_on_the_log_is_accepted_whatever_a_listener_does_after(e, monkeypatch):
    held = HeldStep(e, lambda sd: sd.signal == Signal.DELIVER, monkeypatch, then="listener")
    assert _deliver(e)["accepted"] is True
    held.release()


def test_a_step_that_fails_after_its_row_is_accepted(e, monkeypatch):
    monkeypatch.setattr(loop, "_keep_the_moves_facts", lambda *a: 1 / 0)
    assert _deliver(e)["accepted"] is True and _delivers(e) == [("one", False)]


def test_a_step_that_fails_with_no_row_is_undecided_and_reported(e, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(loop, "transition", lambda *a: 1 / 0)
        out = _deliver(e)
    _undecided(out, sent=True)
    assert _delivers(e) == [] and any("failed" in r["text"] for r in e.tech_reports())
    assert _deliver(e)["accepted"] is True


@pytest.mark.parametrize("when", ["storage", "record"])
def test_a_step_that_moved_the_node_and_left_no_row_is_told_by_the_log(e, monkeypatch, when):
    with monkeypatch.context() as m:
        m.setattr(*((e._audit._storage, "append_audit") if when == "storage" else (e._audit, "record")), lambda *a: 1 / 0)
        out = _deliver(e)
    _undecided(out, sent=True)
    assert out["state"] == "VALIDATING" and _delivers(e) == []
    assert "DELIVER is not on the log" in out["why"] and "ACCEPT (→ EXECUTING)" in out["why"], out
    assert "stands on no row" in out["why"] and "get_task" not in out["why"], out
    again = _deliver(e)
    assert again["accepted"] is False and "stands on no row" in again["error"] and _delivers(e) == [("one", True)], again


def test_a_stored_row_is_in_memory_and_one_the_storage_refused_is_in_neither(e, monkeypatch):
    log, kept = len(e.audit_log()), e._audit._storage.load_audit
    with monkeypatch.context() as m:
        m.setattr(e._audit._storage, "append_audit", lambda row: 1 / 0)
        _deliver(e)
    assert len(e.audit_log()) == len(kept()) == log
    seen = []
    e.on_transition(lambda *_: seen.append((len(e.audit_log()), len(kept()))))
    assert T.signal(e, "root", "CANCEL", "me", reason="r")["accepted"]
    assert seen[0] == (log + 1, log + 1), "a listener reads the row in both"


@pytest.mark.parametrize("ends, want", [
    (lambda a: (a.take(), a.land("row")), ("entry", "row")), (lambda a: (a.take(), a.end(failed=True)), ("failed", True)),
    (lambda a: a.withdraw(), ("withdrawn", True)), (lambda a: a.answered(Outcome(entry="row", repeated=True)), ("repeated", True)),
    (lambda a: a.answered(Outcome(barred={})), ("barred", {}))])
def test_a_waiter_is_woken_to_a_whole_outcome(ends, want):
    act, seen = Act(), []
    for woken in (act.known, act.ended):
        woken.set = lambda real=woken.set: (seen.append(act.outcome), real())
    act.then(lambda ok: seen.append(act.outcome))
    ends(act)
    assert seen and all(o is act.outcome and o.known and getattr(o, want[0]) == want[1] for o in seen), seen


def test_an_outcome_is_set_once():
    act = Act()
    assert act.take()
    act.withdraw()
    assert not act.outcome.known, "its sender cannot take back what the engine took"
    act.land("row")
    act.end(failed=True)
    assert act.outcome.entry == "row" and not act.outcome.failed
    withdrawn = Act()
    withdrawn.withdraw()
    assert not withdrawn.take() and withdrawn.ended.is_set()


def test_an_answer_is_made_of_one_reading_of_the_outcome(e, monkeypatch):
    assert _deliver(e)["accepted"]
    row, asked = next(a for a in reversed(e.audit_log(ROOT)) if a.signal == Signal.DELIVER), []

    class Lands(Act):
        """Lands between the first reading of its outcome and the next."""
        @property
        def outcome(self):
            asked.append(1)
            return Outcome(known=False) if len(asked) == 1 else Outcome(entry=row)
    act = Lands()
    monkeypatch.setattr(e, "signalled", lambda *_: act)
    out = _deliver(e)
    _undecided(out, sent=True)
    assert len(asked) == 1


@pytest.mark.parametrize("taken", [True, False])
def test_a_report_that_could_not_be_filed_changes_no_answer_and_is_not_claimed(e, monkeypatch, taken):
    def broken(*_):
        raise OSError("the disk is gone")
    held = None if taken else HeldStep(e, lambda sd: sd.task_id == "another", monkeypatch)
    if held:
        e.send_signal(SignalData(signal=Signal.CANCEL, task_id=TaskId("another"), source=AgentId("me")))
    with monkeypatch.context() as m:
        m.setattr(e._audit._storage, "append_audit", broken)
        m.setattr(e._storage, "store_setting", broken)
        out = _deliver(e)
    _undecided(out, sent=taken)
    assert "tech report" not in out["why"] and not e.tech_reports(), out
    if held:
        held.release()


def test_a_report_filed_is_said(e, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(loop, "transition", lambda *a: 1 / 0)
        out = _deliver(e)
    assert "a tech report is filed" in out["why"] and e.tech_reports()


KID = {"task_id": "root.k", "spec": {"description": "k", "criteria": [criterion("k", "K")]}, "assignee": "me", "covers": ["f"]}


@pytest.mark.parametrize("node, verb", [
    ("root", lambda e: e.revise(ROOT, e.graph.get_task(ROOT).spec, AgentId("me"))),
    ("root.k", lambda e: T.decompose(e, "root", [KID], accepted_risks=REGISTER)),
    ("root", lambda e: e.assign_task(ROOT, e.graph.get_task(ROOT).spec, AgentId("me")))])
@pytest.mark.parametrize("own", [True, False])
def test_an_authoring_verb_waits_as_long_as_a_doors_call(e, monkeypatch, node, verb, own):
    """Its own step hung, or a neighbour's: after one wait of `ANSWER_S` it says so and holds the split no longer."""
    held, said, waits = HeldStep(e, lambda sd: sd.task_id == (node if own else "another"), monkeypatch), [], []
    answered = e._answered
    monkeypatch.setattr(e, "_answered", lambda act, timeout: (waits.append(timeout), answered(act, timeout))[1])
    if not own:
        e.send_signal(SignalData(signal=Signal.CANCEL, task_id=TaskId("another"), source=AgentId("me")))

    def made():
        try:
            verb(e)
        except Undecided as ex:
            said.append(ex.sent)
    t = threading.Thread(target=made, daemon=True)
    t.start()
    t.join(60)
    over = not t.is_alive()
    held.release()
    t.join(60)
    assert over and waits == [ANSWER_S] and said == [own], (over, waits, said)


def test_a_refusal_is_the_moves_own_row(e):
    out = T.signal(e, "root", "DELIVER", "a-stranger", result="one")
    assert out["accepted"] is False and "a-stranger" in out["error"] and "undecided" not in out
    assert T.signal(e, "nowhere", "ACCEPT", "me")["accepted"] is False


def test_a_system_sender_hears_its_own_row_not_another_moves(e, monkeypatch):
    held = HeldStep(e, lambda sd: sd.result == "one", monkeypatch)
    send = lambda said: e.send_signal_sync(SignalData(signal=Signal.DELIVER, task_id=ROOT, source=AgentId("me"),
                                                      result=said))
    got = {}
    first = threading.Thread(target=lambda: got.update(one=send("one")))
    first.start()
    assert held.reached.wait(60)
    monkeypatch.setattr(e, "_answered", lambda act, timeout: act.ended.wait(60))
    second = threading.Thread(target=lambda: got.update(two=send("two")))
    second.start()
    held.gate.set()
    first.join(60), second.join(60)
    assert (got["one"].result, got["one"].rejected, got["two"].result, got["two"].rejected) == ("one", False, "two", True)


def test_a_taken_move_is_waited_out_by_a_system_sender(e, monkeypatch):
    held, got = HeldStep(e, lambda sd: sd.signal == Signal.DELIVER, monkeypatch), []
    gave_up, sent = threading.Event(), e._sent
    monkeypatch.setattr(e, "_sent", lambda *a: (sent(*a), gave_up.set())[0])
    sender = threading.Thread(target=lambda: got.append(I.signal_ok(e, ROOT, Signal.DELIVER, "me", result="one")))
    sender.start()
    assert gave_up.wait(60)                          # …its own wait is over, the step still held
    sender.join(0.5)
    assert sender.is_alive() and not got
    held.release()
    sender.join(60)
    assert got == [True]


def test_a_systems_move_the_engine_had_not_taken_stays_and_lands_once(e, monkeypatch):
    """It is the system's own: withdrawn after a wait it was lost for good, and sent again it was made twice."""
    held, why = HeldStep(e, lambda sd: sd.task_id == "another", monkeypatch), []
    monkeypatch.setattr("gfso.engine.SYSTEM_ANSWER_S", 0)
    e.send_signal(SignalData(signal=Signal.CANCEL, task_id=TaskId("another"), source=AgentId("me")))
    assert held.reached.wait(60)
    assert e.send_signal_sync(SignalData(signal=Signal.DELIVER, task_id=ROOT, source=AgentId("me"), result="one"),
                              timeout=0) is None
    held.release()
    end = time.monotonic() + 60
    while not _delivers(e) and time.monotonic() < end:
        time.sleep(0.05)
    assert len(_delivers(e)) == 1


def test_an_automatic_executors_late_delivery_is_settled_as_one_in_time(e, monkeypatch):
    """Its sender's wait is over when the delivery lands: a part that checks itself still closes, and once."""
    T.decompose(e, "root", [KID], accepted_risks=REGISTER)
    e.wait_idle()
    k, said = TaskId("root.k"), []
    assert T.signal(e, "root.k", "ACCEPT", "me")["accepted"]
    held = HeldStep(e, lambda sd: sd.task_id == "another", monkeypatch)
    e.send_signal(SignalData(signal=Signal.CANCEL, task_id=TaskId("another"), source=AgentId("me")))
    assert held.reached.wait(60)
    report_into_signals(e, k, "me", e.graph.get_task(k), {"status": "delivered", "summary": "s", "self_validation": "PASS"},
                        "delivered", type("L", (), {"calls": []})(), said.append)
    assert "not a refusal" in said[0] and "NOT delivered" not in said[0], said
    held.release()
    end = time.monotonic() + 60
    while e.graph.get_state(k) != State.DONE and time.monotonic() < end:
        time.sleep(0.05)
    assert e.graph.get_state(k) == State.DONE, said
    assert [a.signal for a in e.audit_log(k) if a.signal in (Signal.DELIVER, Signal.PASS)] == [Signal.DELIVER, Signal.PASS]


def test_a_system_sender_whose_move_was_not_taken_is_told_so_not_refused(e, monkeypatch):
    held, why = HeldStep(e, lambda sd: sd.task_id == "another", monkeypatch), []
    monkeypatch.setattr("gfso.engine.SYSTEM_ANSWER_S", 0)
    e.send_signal(SignalData(signal=Signal.CANCEL, task_id=TaskId("another"), source=AgentId("me")))
    assert held.reached.wait(60)
    e._stop.set()                                    # …a stopped engine takes nothing: the wait ends
    assert I.signal_ok(e, ROOT, Signal.DELIVER, "me", why, result="one") is False and why == [NO_ROW_YET]
    with pytest.raises(Undecided, match="not on the log"):
        e.revise(ROOT, e.graph.get_task(ROOT).spec, AgentId("me"))
    with pytest.raises(Undecided, match="not on the log"):
        T.decompose(e, "root", [{"task_id": "root.k", "spec": {"description": "k", "criteria": [criterion("k", "K")]},
                                 "assignee": "me", "covers": ["f"]}], accepted_risks=REGISTER)
    with pytest.raises(Undecided, match="not on the log"):
        e.assign_task(ROOT, e.graph.get_task(ROOT).spec, AgentId("me"))
    held.release()


def test_a_step_that_fails_after_its_sender_left_is_reported(e, monkeypatch):
    held = HeldStep(e, lambda sd: sd.signal == Signal.DELIVER, monkeypatch)
    _undecided(_deliver(e), sent=True)
    monkeypatch.setattr(loop, "transition", lambda *a: 1 / 0)
    held.release()
    assert any("failed" in r["text"] for r in e.tech_reports())


def test_a_disputes_answer_that_lands_late_settles_the_revision(e, monkeypatch):
    settled, done = [], threading.Event()
    assert T.signal(e, "root", "CHALLENGE", "me", reason="f is vague")["accepted"]
    monkeypatch.setattr(e, "_settled_revision", lambda tid: (settled.append(tid), done.set()))
    held = HeldStep(e, lambda sd: sd.signal == Signal.ACCEPT_CHALLENGE, monkeypatch)
    _undecided(T.signal(e, "root", "ACCEPT_CHALLENGE", "me"), sent=True)
    assert not settled
    held.release()
    assert done.wait(60) and settled == [ROOT]


@pytest.mark.parametrize("out, code", [({"accepted": None, "undecided": True, "sent": True, "why": "w"}, 75),
                                       ({"accepted": False, "error": "no"}, 1), ({"accepted": True}, 0)])
def test_a_script_reads_an_undecided_move_apart_from_a_refusal(out, code, monkeypatch):
    monkeypatch.setattr(driver, "_through_server", lambda *a, **k: out)
    assert driver.run(["signal", "root", "DELIVER", "me"]) == code
