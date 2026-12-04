"""A move of the system's own for an executor — its ACCEPT, a consent's, a text report's DELIVER — is never taken back: the
engine lands it when it comes to it, its sender is told so and not "refused", nothing is made twice meanwhile, and a late
DELIVER is settled as one answered in time. A stopped engine ends every wait.

CONTROLS: withdraw a patient move once sent (`Act._end`) → lost; answer it as a refusal → HELD, or "refused"; start a round
beside it (`Dispatcher._with_the_engine`) → a second session; drop `then` (`reports.move`) → its node never closes; leave
out the stop (`Engine.waited_out`) → a wait for ever."""
from __future__ import annotations

import json
import threading
import time


import gfso.delegate as D
import gfso.reports as R
import gfso.sessions as S
import gfso.store as store
from gfso.core.types import AgentId, Signal, SignalData, State, TaskId
from gfso.engine.acts import NO_ROW_YET, Act
from gfso.packets import HELD
from tests.cli_stand import moves, project, revise
from tests.support import LIMIT, HeldStep, round_over

ROOT = TaskId("root")


def _stalled(e, monkeypatch):
    """The engine on another node's step: it takes no move until released."""
    held = HeldStep(e, lambda sd: sd.task_id == "another", monkeypatch)
    e.send_signal(SignalData(signal=Signal.CANCEL, task_id=TaskId("another"), source=AgentId("me")))
    assert held.reached.wait(60)
    monkeypatch.setattr("gfso.engine.SYSTEM_ANSWER_S", 0)
    return held


def _until(done):
    end = time.monotonic() + LIMIT
    while not done() and time.monotonic() < end:
        time.sleep(0.05)
    assert done()


def _said(e):
    return [r["message"] for r in e.pipeline_log()]


class Text:
    """A session with no pipe back, its report its final text."""
    def __init__(self):
        self.calls, self.ran = [], 0

    def run_agent(self, *a, cwd=None, **kw):
        self.ran += 1
        return "```json\n" + json.dumps({"status": "delivered", "summary": "done", "self_validation": "PASS"}) + "\n```"

    def tag_last(self, stage):
        pass


def _entered(e, agents, tid=ROOT):
    task = e.graph.get_task(tid)
    cwd, unjoined, ws = S._enter_workspace(e, agents, task, [task])
    return task, unjoined, ws


def _reports(e, task, unjoined, ws):
    R.report_into_signals(e, task.id, "exec-1", task, {"summary": "done", "self_validation": "PASS"}, "delivered", Text(),
                          lambda m: e.emit_info("delegate", m), workspace=ws, started_on=S.generation_of_task(task),
                          unjoined=unjoined)


def test_a_text_reports_late_delivery_is_kept_and_settles_its_node_once(tmp_path, monkeypatch):
    e, agents, _ = project(tmp_path, parent=True)
    kept, keep = [], store.keep
    monkeypatch.setattr(store, "keep", lambda *a, **k: kept.append(a[2]) or keep(*a, **k))
    task, unjoined, ws = _entered(e, agents, TaskId("root.a"))
    held = _stalled(e, monkeypatch)
    _reports(e, task, unjoined, ws)
    assert e.undecided_on("root.a") and not kept and not e.tech_reports()
    assert any(NO_ROW_YET in m for m in _said(e)) and not any(HELD in m or "not taken —" in m for m in _said(e)), _said(e)
    held.release()
    _until(lambda: e.graph.get_state(TaskId("root.a")) == State.DONE)
    (entry,) = moves(e, "root.a")
    assert kept == [entry.commit] and len(moves(e, "root.a", "PASS")) == 1 and not e.undecided_on("root.a")
    e.stop()


def test_a_consent_and_a_delivery_behind_it_land_in_their_order(tmp_path, monkeypatch):
    e, agents, _ = project(tmp_path)
    revise(e)
    task, unjoined, ws = _entered(e, agents)
    held = _stalled(e, monkeypatch)
    _reports(e, task, unjoined, ws)
    assert e.graph.get_state(ROOT) == State.OFFERED, "both are sent while the engine is still on another step"
    held.release()
    _until(lambda: e.graph.get_state(ROOT) == State.VALIDATING)
    assert len(moves(e)) == 1 and len(moves(e, signal="ACCEPT")) == 2 and moves(e)[0].commit
    assert not [x for x in e.audit_log(ROOT) if x.rejected]
    e.stop()


def test_while_a_delivery_is_with_the_engine_no_second_session_is_started(tmp_path, monkeypatch):
    e, agents, _ = project(tmp_path)
    monkeypatch.setattr(D, "TORN_DELAY_S", 0)
    llm, held = Text(), []
    run = llm.run_agent
    llm.run_agent = lambda *a, **k: (held or held.append(_stalled(e, monkeypatch)), run(*a, **k))[1]
    d = D.Dispatcher(e, agents, poll=30, runner=lambda en, t, ex, ag: S.run_executor(en, t, ex, ag, _llm=llm),
                     validator_runner=lambda *a, **k: None)
    d.dispatch_once()
    round_over(d, "root", lambda: llm.ran)
    for _ in range(2):
        d.dispatch_once()
        time.sleep(0.5)
    assert llm.ran == 1 and e.undecided_on("root") and not e.parking.is_execution_parked(e.graph.get_task(ROOT))
    held[0].release()
    _until(lambda: e.graph.get_state(ROOT) == State.VALIDATING)
    d.dispatch_once()
    assert llm.ran == 1 and len(moves(e)) == 1
    d.stop()
    e.stop()


def test_a_dispatchers_accept_is_kept_and_its_session_starts_once_it_lands(tmp_path, monkeypatch):
    e, agents, _ = project(tmp_path)
    revise(e)
    monkeypatch.setattr(D, "TORN_DELAY_S", 0)
    llm, held = Text(), _stalled(e, monkeypatch)
    d = D.Dispatcher(e, agents, poll=30, runner=lambda en, t, ex, ag: S.run_executor(en, t, ex, ag, _llm=llm),
                     validator_runner=lambda *a, **k: None)
    d.dispatch_once()
    round_over(d, "root", lambda: e.undecided_on("root"))
    assert not llm.ran and not any("was not taken" in m or "call was CUT" in m for m in _said(e)), _said(e)
    held.release()
    d.dispatch_once()
    _until(lambda: e.graph.get_state(ROOT) == State.VALIDATING)
    assert llm.ran == 1 and len(moves(e, signal="ACCEPT")) == 2
    d.stop()
    e.stop()


def test_a_consent_with_the_engine_is_not_said_refused_and_is_asked_once(tmp_path, monkeypatch):
    e, agents, _ = project(tmp_path)
    revise(e)
    monkeypatch.setattr(D, "TORN_DELAY_S", 0)
    asked, held = [], []

    def spawn(*a, **k):
        asked.append(1)
        held or held.append(_stalled(e, monkeypatch))
        return {"decision": "accept", "reason": "why"}, "", {}, None, lambda m: e.emit_info("delegate", m)
    monkeypatch.setattr(S, "_spawn", spawn)
    d = D.Dispatcher(e, agents, poll=30, runner=lambda *a: {}, consent_runner=S.run_consent)
    for _ in range(2):
        d._consent_guarded(ROOT, "exec-1")
    assert len(asked) == 1 and e.undecided_on("root") and not any("refused" in m for m in _said(e)), _said(e)
    assert not e.parking.is_execution_parked(e.graph.get_task(ROOT))
    held[0].release()
    assert len(moves(e, signal="ACCEPT")) == 2 and e.graph.get_state(ROOT) == State.EXECUTING
    d.stop()
    e.stop()


def test_a_stopped_engine_ends_the_wait_for_a_move_it_never_took(tmp_path, monkeypatch):
    e, agents, _ = project(tmp_path)
    monkeypatch.setattr("gfso.engine.ANSWER_S", 0.2)
    twin = SignalData(signal=Signal.CHALLENGE, task_id=ROOT, source=AgentId("exec-1"), reason="defect",
                      act=Act(patient=True))
    e._undecided.beside(twin)
    got = []
    e.wait_idle()
    e.stop()
    for said in ("defect", "another"):
        t = threading.Thread(daemon=True, target=lambda: got.append(
            R.move(e, "root", Signal.CHALLENGE, "exec-1", R.SessionPlace(e, "root", "exec-1"), reason=said)))
        t.start()
        t.join(20)
        assert not t.is_alive(), "it waits for ever"
    assert [(g["accepted"], g["undecided"], NO_ROW_YET in g["why"]) for g in got] == [(None, True, True)] * 2, got


def test_a_stopped_engine_ends_a_system_senders_wait_for_a_step_it_holds(tmp_path, monkeypatch):
    e, agents, _ = project(tmp_path)
    held = HeldStep(e, lambda sd: sd.signal == Signal.CHALLENGE, monkeypatch)
    monkeypatch.setattr("gfso.engine.ANSWER_S", 0.2)
    got = []
    t = threading.Thread(daemon=True, target=lambda: got.append(e.send_signal_sync(
        SignalData(signal=Signal.CHALLENGE, task_id=ROOT, source=AgentId("exec-1"), reason="defect"))))
    t.start()
    assert held.reached.wait(60)
    e._stop.set()
    t.join(20)
    ended = not t.is_alive()
    held.release()
    assert ended and got == [None]
    e.stop()
