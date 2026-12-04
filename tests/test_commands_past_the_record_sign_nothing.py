"""Where a session's commands ran and the system's record holds none, its move is not accepted and the project stops with
that cause — read at the signal and again at the session's end: a command past the record could forge the stream the
move is read from.

CONTROLS: take the call without asking `untrusted` (`SessionCalls._answer`) → the move lands; ask it after a report →
the report is filed; do not end the process →
the model goes on calling; ask only at the signal → the later command stops nothing."""
from __future__ import annotations

import time

import pytest

import gfso.sessions as S
from gfso.adapters import shell
from gfso.adapters.llm import headless as H
from gfso.core.types import TaskId
from gfso.delegate import Dispatcher
from tests.cli_stand import DELIVER, moves, project, ran, recorded, stand  # noqa: F401 — a fixture
from tests.support import LIMIT, dispatch_and_wait

ROOT = TaskId("root")
CAUSE = "did not come through the system's shell"
COMMAND = {"seq": 1, "run": "c", "argv": ["-c", "make"]}


@pytest.mark.parametrize("call", [DELIVER, {"signal": "BLOCK", "reason": "r"}, {"signal": "CHALLENGE", "reason": "r"}])
def test_its_move_is_not_accepted_the_session_ends_and_the_project_stops(tmp_path, stand, monkeypatch, call):
    llm, started, state = stand
    recorded(monkeypatch, [])
    e, agents, _ = project(tmp_path)
    n, read = len(e.audit_log()), []

    def model(cli):
        yield from ran(cli)
        read.append((yield from cli.call(call)))
        assert cli.killed.wait(LIMIT / 3), "the session goes on"
    state["script"] = model
    d = Dispatcher(e, agents, poll=30, runner=lambda en, t, ex, ag: S.run_executor(en, t, ex, ag, _llm=llm))
    dispatch_and_wait(d, e, lambda: len(started))
    # …read by the model, unless its process was ended first
    assert all(r.get("interrupted") or r["accepted"] is False and CAUSE in r["error"] for r in read), read
    assert len(e.audit_log()) == n and llm.calls[-1]["ended"] == "unavailable" and CAUSE in llm.calls[-1]["error"]
    assert CAUSE in str(e.stops.paused()) or "unavailable" in str(e.stops.paused()), e.stops.paused()
    d.dispatch_once()
    assert len(started) == 1 and not e.parking.is_execution_parked(e.graph.get_task(ROOT)), "the round waits for the stop"
    d.stop()
    e.stop()


def test_a_report_over_a_stream_past_the_record_is_not_filed(tmp_path, stand, monkeypatch):
    llm, started, state = stand
    recorded(monkeypatch, [])
    e, agents, _ = project(tmp_path)
    read = []

    def model(cli):
        yield from ran(cli)
        read.append((yield from cli.call({"text": "the disk is full"}, verb="tech_report")))
        yield from cli.result("done")
    state["script"] = model
    S.run_executor(e, ROOT, "exec-1", agents, _llm=llm)
    assert all(r.get("interrupted") or r["accepted"] is False and CAUSE in r["error"] for r in read), read
    assert not e.tech_reports(), e.tech_reports()
    e.stop()


def test_a_command_past_the_record_after_the_move_is_found_at_the_end(tmp_path, stand, monkeypatch):
    llm, started, state = stand
    recorded(monkeypatch, [])
    e, agents, _ = project(tmp_path)

    def model(cli):
        out = yield from cli.call(DELIVER)
        assert out["accepted"] is True, out
        yield from ran(cli)
        yield from cli.result("done")
    state["script"] = model
    out = S.run_executor(e, ROOT, "exec-1", agents, _llm=llm)
    assert CAUSE in out["untrusted"] and CAUSE in e.stops.paused()["why"] and len(moves(e)) == 1
    e.stop()


def test_a_record_a_moment_behind_its_stream_refuses_nothing(tmp_path, stand, monkeypatch):
    """The record is read through docker's log: a line a moment late is waited for, not read as a command past it."""
    llm, started, state = stand
    asked = []
    recorded(monkeypatch, lambda p: asked.append(1) or ([COMMAND] if len(asked) > 1 else []))
    monkeypatch.setattr(H, "RECORD_LAG_S", LIMIT)
    e, agents, _ = project(tmp_path)

    def model(cli):
        yield from ran(cli)
        out = yield from cli.call(DELIVER)
        assert out["accepted"] is True, out
        yield from cli.result("done")
    state["script"] = model
    assert S.run_executor(e, ROOT, "exec-1", agents, _llm=llm)["status"] == "delivered"
    assert e.stops.paused() is None
    e.stop()


def test_no_record_is_kept_on_the_host_and_nothing_is_asked_of_it(tmp_path, stand):
    llm, started, state = stand
    e, agents, _ = project(tmp_path)

    def model(cli):
        yield from ran(cli)
        yield from cli.call(DELIVER)
        yield from cli.result("done")
    state["script"] = model
    assert S.run_executor(e, ROOT, "exec-1", agents, _llm=llm)["status"] == "delivered" and e.stops.paused() is None
    e.stop()


def test_the_stop_is_a_persons_to_lift(tmp_path, stand, monkeypatch):
    """The place answers: a stop it lifts by itself paid for the same session again every few seconds."""
    llm, started, state = stand
    recorded(monkeypatch, [])
    e, agents, _ = project(tmp_path)
    e.stops.probe_the_place_with(lambda place: None)

    def model(cli):
        yield from ran(cli)
        yield from cli.call(DELIVER)
    state["script"] = model
    d = Dispatcher(e, agents, poll=30, runner=lambda en, t, ex, ag: S.run_executor(en, t, ex, ag, _llm=llm))
    dispatch_and_wait(d, e, lambda: len(started))
    e.stops.lift_the_system_stop(time.time())
    stop = e.stops.paused()
    assert stop and CAUSE in stop["why"] and not any(stop.get(k) for k in ("until", "place")), stop
    d.dispatch_once()
    assert len(started) == 1
    d.stop()
    e.stop()


@pytest.mark.parametrize("said, refused", [("Exit code 2\nmake: *** Error", True), ("Command timed out after 2m", True),
                                           ("<tool_use_error>Cancelled", False),
                                           (f"Exit code 126\n{shell.REFUSED}", False),
                                           (f"Exit code 126\n{shell.UNREACHED} (x): nothing ran", False)])
def test_a_command_that_failed_is_a_command_that_ran(tmp_path, stand, monkeypatch, said, refused):
    llm, started, state = stand
    recorded(monkeypatch, [])
    e, agents, _ = project(tmp_path)

    def model(cli):
        yield from cli.events(
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "b1", "name": "Bash",
                                                           "input": {"command": "make"}}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "b1", "content": said,
                                                      "is_error": True}]}})
        yield from cli.call(DELIVER)
        yield from cli.result("done")
    state["script"] = model
    S.run_executor(e, ROOT, "exec-1", agents, _llm=llm)
    assert (len(moves(e)) == 0) is refused and bool(e.stops.paused()) is refused
    e.stop()


def test_a_record_that_holds_one_command_refuses_nothing(tmp_path, stand, monkeypatch):
    """The guard's limit, as SECURITY.md says it: commands are not matched to the record one by one."""
    llm, started, state = stand
    recorded(monkeypatch, [COMMAND])
    e, agents, _ = project(tmp_path)

    def model(cli):
        yield from ran(cli, "b1")
        yield from ran(cli, "b2")
        yield from cli.call(DELIVER)
        yield from cli.result("done")
    state["script"] = model
    assert S.run_executor(e, ROOT, "exec-1", agents, _llm=llm)["status"] == "delivered" and e.stops.paused() is None
    e.stop()
