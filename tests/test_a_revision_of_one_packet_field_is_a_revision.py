"""A re-ASSIGN that changes only the deadline, Del or the rework bound is a revision like one changing the spec (Inv-1
names every packet field); only a re-ASSIGN changing nothing is refused.

The audit of 2026-11-28 (K7): outside ESCALATED a re-ASSIGN carrying no spec was refused whatever else it changed, so an
issuer moving a deadline had to restate a contract he was not disputing (§12.3, §12.16 (ii)).

CONTROL: demand a spec again outside ESCALATED → the first test stays EXECUTING."""
from datetime import datetime, timedelta

from gfso.core.types import AgentId, Signal, SignalData, State, TaskId
from tests.support import make_engine, spec

N = TaskId("n")


def _taken():
    e = make_engine(llm=None, check_interval=10_000)
    e.start()
    e.assign_task(N, spec("g", "c1"), AgentId("w"))
    e.wait_idle()
    e.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=N, source=AgentId("w")))
    e.wait_idle()
    return e


def test_a_deadline_and_bound_only_re_assign_is_a_revision():
    e = _taken()
    at = datetime.now() + timedelta(days=3)
    r = e.send_signal_sync(SignalData(signal=Signal.ASSIGN, task_id=N, source=AgentId("w"), deadline=at,
                                      max_iterations=7))
    e.wait_idle()
    t = e.graph.get_task(N)
    assert t.state == State.OFFERED and t.max_iterations == 7, (r and r.error, t.state)
    e.stop()


def test_a_re_assign_changing_nothing_is_refused():
    e = _taken()
    r = e.send_signal_sync(SignalData(signal=Signal.ASSIGN, task_id=N, source=AgentId("w")))
    e.wait_idle()
    assert r.rejected and e.graph.get_task(N).state == State.EXECUTING
    e.stop()
