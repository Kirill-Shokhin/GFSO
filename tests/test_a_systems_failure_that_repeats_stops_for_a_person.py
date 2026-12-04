"""A round that fails in the SYSTEM, its session having moved nothing, and fails again on the same node stops the project
for a person: parked each time for its issuer, a machine one re-issued it and the next session was paid for — 113 in 30 s
(critic over 5dc6109d). The issuer's decisions on the work have no count (§12.15); the system's failures are none of them.

CONTROLS: no stop in `Engine.round_failed` → every case; `begun_afresh` reading any ASSIGN as one → the system's re-issue
resets it; none → a person's, a changed contract never does; the repeat read from memory → the restart."""
from __future__ import annotations

import pytest

import gfso.delegate as D
import gfso.sessions as S
import gfso.tools as T
import gfso.tools_llm as TL
from gfso.core.types import Mode, TaskId, system_decides
from tests.cli_stand import DELIVER, project, stand  # noqa: F401 — a fixture
from tests.support import REGISTER, criterion, make_engine, round_over

ROOT = TaskId("root")
MODES = pytest.mark.parametrize("mode", [None, Mode.AUTO], ids=["no mode", "AUTO"])


def _boom(*a, **k):
    raise RuntimeError("the store is gone")


def _round(e, agents, runner):
    """One dispatch of root's round, ended."""
    d = D.Dispatcher(e, agents, poll=30, runner=runner, validator_runner=lambda *a, **k: "recorded")
    n = len(e.tech_reports())
    d.dispatch_once()
    round_over(d, "root", lambda: len(e.tech_reports()) > n or e.stops.paused())
    d.stop()


def _re_issued_by_the_system(e):
    with system_decides():
        T.reassign(e, "root", str(e.graph.get_task(ROOT).assignee))
    e.wait_idle()


def _executor(e, agents, llm):
    return lambda en, t, ex, ag: S.run_executor(en, t, ex, ag, _llm=llm)


@MODES
@pytest.mark.parametrize("case", ["raises at once", "answering DELIVER", "the log read fails"])
def test_a_repeat_with_no_move_stops_and_each_start_buys_one_round(tmp_path, stand, monkeypatch, mode, case):
    llm, started, state = stand
    e, agents, _ = project(tmp_path, mode=mode)

    def model(cli):
        if case == "answering DELIVER":
            yield from cli.call(DELIVER)
        yield from cli.result("done")
    state["script"] = model
    if case == "answering DELIVER":
        monkeypatch.setitem(TL.SYSTEM_TOOLS, "signal", _boom)
    elif case == "the log read fails":
        monkeypatch.setattr(S, "_by_the_log", _boom)
    ran = []
    real = _boom if case == "raises at once" else _executor(e, agents, llm)

    def runner(*a):
        ran.append(1)
        return real(*a)
    monkeypatch.setattr(D, "move", lambda en, t, sig, ex, place, **k: T.signal(en, str(t), sig.name, ex))   # …its ACCEPT lands
    _round(e, agents, runner)
    assert len(ran) == 1 and e.stops.paused() is None and e.parking.is_execution_parked(e.graph.get_task(ROOT))
    _re_issued_by_the_system(e)
    _round(e, agents, runner)
    assert len(ran) == 2 and e.stops.held_for_a_person() and "again" in e.stops.paused()["why"]
    _re_issued_by_the_system(e)
    _round(e, agents, runner)
    assert len(ran) == 2, "nothing starts under the stop"
    TL.start_project(e, by="user")
    _round(e, agents, runner)
    assert len(ran) == 3 and e.stops.held_for_a_person()
    e.stop()


def test_a_restart_in_between_is_no_first_failure_again(tmp_path):
    e, agents, _ = project(tmp_path)
    _round(e, agents, _boom)
    _re_issued_by_the_system(e)
    e.stop()
    e = make_engine(e.graph._storage, validate_signals=True, state_timeout=0)
    e.start()
    e.project_name = "p"
    _round(e, agents, _boom)
    assert e.stops.held_for_a_person()
    e.stop()


@pytest.mark.parametrize("by", ["a person's re-issue", "a person's contract", "the system's contract", "the system's bound"])
def test_what_begins_the_node_afresh(tmp_path, by):
    e, agents, _ = project(tmp_path)
    _round(e, agents, _boom)
    issuer = str(e.graph.issuer_of(ROOT))
    with system_decides(by.startswith("the system")):
        if by.endswith("contract"):
            T.revise(e, "root", {"description": "revised", "accepted_risks": REGISTER,
                                 "criteria": [criterion("g", "G holds, revised")]}, agent=issuer)
        elif by.endswith("bound"):
            T.revise(e, "root", agent=issuer, max_iterations=9)
        else:
            T.reassign(e, "root", "exec-1")
    e.wait_idle()
    _round(e, agents, _boom)
    assert bool(e.stops.paused()) is (by == "the system's bound"), e.stops.paused()
    e.stop()


def test_another_nodes_failure_and_a_resolved_report_are_no_repeat(tmp_path):
    e, agents, _ = project(tmp_path, parent=2)
    assert not e.round_failed("root.a", "RuntimeError") and not e.round_failed("root.b", "RuntimeError")
    for r in e.tech_reports():
        assert not isinstance(e.resolve_report(r["id"], "mended", r["addressee"]), str)
    assert not e.round_failed("root.b", "RuntimeError") and e.round_failed("root.b", "RuntimeError")
    e.stop()
