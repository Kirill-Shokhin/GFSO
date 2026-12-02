"""«The log carries every signal, every entry into a state, and the bound that fired and when» (§12.2). A TIMEOUT row
carried only the visit, so an OFFERED lapse on its state's own bound read as a missed deadline and the issuer was told
«give it more time (`revise(…, deadline=…)`)» — a move that cannot help when the deadline never ran out."""
import json
import time
from datetime import datetime, timedelta

import pytest

from gfso.adapters.llm.stub import StubLLM
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.core.types import AgentId, Criteria, Signal, SignalData, Spec, TaskId
from tests.support import make_engine, pinned

SPEC = Spec("a wait", (Criteria("c", "C", check=pinned("c")),))


def _engine(storage=None):
    eng = make_engine(*(() if storage is None else (storage,)), llm=StubLLM(), validate_signals=True,
                      check_interval=0.05, state_timeout=0)
    eng.start()
    return eng


@pytest.fixture
def e():
    eng = _engine()
    yield eng
    eng.stop()


def _escalated(e, tid, timeout=6.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if e.graph.get_state(TaskId(tid)).name == "ESCALATED":
            return True
        time.sleep(0.03)
    return False


def _timeouts(e, tid):
    return [a.bound for a in e.audit_log(TaskId(tid)) if a.signal == Signal.TIMEOUT and not a.rejected]


def test_a_lapse_on_the_states_own_bound_is_logged_as_that_bound(e):
    e.set_settings({"bounds": json.dumps({"OFFERED": 0.3})}, AgentId("user"))
    e.assign_task(TaskId("n"), SPEC, AgentId("human"), deadline=datetime.now() + timedelta(days=1))
    assert _escalated(e, "n")
    assert _timeouts(e, "n") == ["state:OFFERED"]
    assert e.lapse_bound(TaskId("n")) == "state:OFFERED"
    said = e.issuer_moves_on(TaskId("n"))
    assert "give it more time" not in said and "OFFERED's own bound" in said and "enters OFFERED" in said, said
    assert "changes nothing" not in said, "a revised deadline is a new version too (§12.3)"


def test_a_missed_deadline_is_logged_as_the_deadline(e):
    e.assign_task(TaskId("n"), SPEC, AgentId("human"), deadline=datetime.now() + timedelta(seconds=0.3))
    assert _escalated(e, "n")
    assert _timeouts(e, "n") == ["deadline"]
    assert "give it more time" in e.issuer_moves_on(TaskId("n"))


def test_the_bound_survives_a_restart(tmp_path):
    db = str(tmp_path / "t.db")
    e = _engine(SqliteStorage(db))
    e.set_settings({"bounds": json.dumps({"OFFERED": 0.3})}, AgentId("user"))
    e.assign_task(TaskId("n"), SPEC, AgentId("human"))
    assert _escalated(e, "n")
    e.stop()
    e2 = _engine(SqliteStorage(db))
    try:
        assert _timeouts(e2, "n") == ["state:OFFERED"]
    finally:
        e2.stop()


def test_of_two_bounds_passed_the_first_is_logged():
    """«Whichever comes first» (§12.2): a tick that finds both passed logs the one that passed first, not the deadline by
    rank; the advice still reads the deadline that is spent now."""
    e = make_engine(llm=StubLLM(), validate_signals=True, check_interval=1.5, state_timeout=0)
    e.start()
    try:
        e.set_settings({"bounds": json.dumps({"OFFERED": 0.2})}, AgentId("user"))
        e.assign_task(TaskId("n"), SPEC, AgentId("human"), deadline=datetime.now() + timedelta(seconds=0.8))
        assert _escalated(e, "n")
        assert _timeouts(e, "n") == ["state:OFFERED"]
        assert "give it more time" in e.issuer_moves_on(TaskId("n")), "a spent deadline is told as one"
    finally:
        e.stop()


def test_a_signal_on_a_spent_deadline_fires_the_deadline():
    """The clock speaks first on a signal sent past the deadline (§12.2): the monitor never ticked, the row still names
    the bound."""
    e = make_engine(llm=StubLLM(), validate_signals=True, check_interval=10_000, state_timeout=0)
    e.start()
    try:
        e.assign_task(TaskId("n"), SPEC, AgentId("human"), deadline=datetime.now() + timedelta(seconds=0.3))
        e.wait_idle()
        e.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=TaskId("n"), source=AgentId("human")))
        time.sleep(0.5)
        e.send_signal_sync(SignalData(signal=Signal.DELIVER, task_id=TaskId("n"), source=AgentId("human"), result="r"))
        assert _escalated(e, "n")
        assert _timeouts(e, "n") == ["deadline"]
    finally:
        e.stop()
