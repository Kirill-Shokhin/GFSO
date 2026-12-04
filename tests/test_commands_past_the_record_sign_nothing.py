"""Where a session's commands ran and the system's record holds none, its move is not accepted and the project stops with
that cause — read at the signal and again at the session's end: a command past the record could forge the stream the
move is read from.

CONTROLS: take the call without asking `untrusted` (`SessionCalls._answer`) → the move lands; ask it after a report →
the report is filed; do not end the process →
the model goes on calling; ask only at the signal → the later command stops nothing."""
from __future__ import annotations

import subprocess
import time
from types import SimpleNamespace

import pytest

import gfso.reports as R
import gfso.sessions as S
from gfso.adapters import execution as E
from gfso.adapters import shell
from gfso.core.types import RecordUnread, TaskId
from gfso.engine import unread as U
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


def test_the_record_is_read_as_it_stands_once_per_reading_and_never_waited_for(tmp_path, stand, monkeypatch):
    """The system's shell writes a command's line before it runs it and answers the CLI after (`shell._one`): a command the
    stream says ran is on the record as it stands, and a reading is one read — at the signal, at the end. A window of
    seconds polled for a line «a moment late» decided by the clock a stop only a person lifts."""
    llm, started, state = stand
    asked = []
    recorded(monkeypatch, lambda p: asked.append(1) or [])
    e, agents, _ = project(tmp_path)
    read = []

    def model(cli):
        yield from ran(cli)
        read.append((yield from cli.call(DELIVER)))
    state["script"] = model
    S.run_executor(e, ROOT, "exec-1", agents, _llm=llm)
    assert all(r.get("interrupted") or CAUSE in r["error"] for r in read) and CAUSE in e.stops.paused()["why"], read
    assert len(asked) == 2, f"read {len(asked)} times"
    e.stop()


def test_a_record_that_cannot_be_read_as_it_stands_is_the_systems_fault_and_stops_nothing(tmp_path, stand,
                                                                                            monkeypatch):
    """Read only through docker's copy, the record may be behind its file: no evidence either way. The call is answered
    as the system's fault, nothing is signed, and the fault is on the record — a tech report and the node held for its
    issuer —, never «your move is not accepted» over the session's stream nor a stop laid on it."""
    def unread(p):
        raise RecordUnread("gfso-p-commands: its record could not be read as it stands (no pids left)")
    llm, started, state = stand
    recorded(monkeypatch, unread)
    e, agents, _ = project(tmp_path)
    read = []

    def model(cli):
        yield from ran(cli)
        read.append((yield from cli.call(DELIVER)))
        yield from cli.result("done")
    state["script"] = model
    d = Dispatcher(e, agents, poll=30, runner=lambda en, t, ex, ag: S.run_executor(en, t, ex, ag, _llm=llm))
    dispatch_and_wait(d, e, lambda: len(started))
    d.dispatch_once()
    assert read[0]["accepted"] is False and read[0]["error"] == R.FAULT, read
    assert not moves(e) and e.stops.paused() is None, e.stops.paused()
    assert any("could not be read as it stands" in r["text"] for r in e.tech_reports()), e.tech_reports()
    assert e.parking.is_execution_parked(e.graph.get_task(ROOT)) and len(started) == 1
    d.stop()
    e.stop()


def test_a_container_record_read_as_it_stands_takes_no_copy_that_may_be_behind(tmp_path, monkeypatch):
    """The listener's file is the record as it stands; docker's copy of what it printed is read where that file cannot be
    — kept for the mirror, never taken for a reading that decides a move."""
    ran_ = []

    def run(argv, **kw):
        ran_.append(argv[:2])
        no = argv[1] == "exec"
        return SimpleNamespace(returncode=1 if no else 0, stdout="" if no else '{"seq": 1, "run": "c", "argv": ["x"]}\n',
                               stderr="cannot start a process" if no else "")
    monkeypatch.setattr(E, "run", run)
    c = E.Commands(SimpleNamespace(container="gfso-p-s", way=SimpleNamespace(home=tmp_path, container="w")))
    monkeypatch.setitem(E._STARTED, c.name, "gfso-p-s")
    assert c.record() == [{"seq": 1, "run": "c", "argv": ["x"]}], "the mirror still keeps what docker copied"
    with pytest.raises(RecordUnread, match="cannot start a process"):
        E.PlaceContainer.commands_of(SimpleNamespace(commands=c), SimpleNamespace(call="c"))
    assert ran_[-1] == ["docker", "exec"], ran_


def test_a_record_unread_at_the_end_holds_its_accepted_move_for_its_issuer_and_stops_nothing(tmp_path, stand,
                                                                                               monkeypatch):
    """Read clean at the signal, unreadable at the end: the move stands on the log (§10.3) and nothing is settled or
    validated on it — its stream was not read to its end —, the fault is the system's: a tech report naming it and the
    node held for its issuer, no stop laid on the project for the session's stream."""
    def record(p, n=[]):
        n.append(1)
        if len(n) > 1:
            raise RecordUnread("gfso-p-commands: its record could not be read as it stands (no pids left)")
        return [COMMAND]
    llm, started, state = stand
    recorded(monkeypatch, record)
    e, agents, _ = project(tmp_path)

    def model(cli):
        yield from ran(cli)
        assert (yield from cli.call(DELIVER))["accepted"] is True
        yield from cli.result("done")
    state["script"] = model
    d = Dispatcher(e, agents, poll=30, runner=lambda en, t, ex, ag: S.run_executor(en, t, ex, ag, _llm=llm))
    dispatch_and_wait(d, e, lambda: len(started))
    assert len(moves(e)) == 1 and e.stops.paused() is None, e.stops.paused()
    assert any("could not be read as it stands" in r["text"] for r in e.tech_reports()), e.tech_reports()
    held = U.marks(e.graph).get("root") or {}
    assert "read to its end" in str(held.get("ended")), "held, nothing settled on a move whose stream was not read"
    d.dispatch_once()
    assert len(started) == 1 and e.graph.get_state(ROOT).name == "VALIDATING" and not e.stops.paused()
    d.stop()
    e.stop()


def test_a_fault_met_at_a_call_the_session_retried_is_on_the_record_though_its_move_landed(tmp_path, stand,
                                                                                          monkeypatch):
    """The record unreadable at the first DELIVER, readable at the retry and at the end: the move lands and settles —
    its stream was read clean —, and the fault the first call's answer said is on its record is: a tech report on the
    node, counted by the same-again rule (`Engine.round_failed`)."""
    def record(p, n=[]):
        n.append(1)
        if len(n) == 1:
            raise RecordUnread("gfso-p-commands: its record could not be read as it stands (no pids left)")
        return [COMMAND]
    llm, started, state = stand
    recorded(monkeypatch, record)
    e, agents, _ = project(tmp_path)

    def model(cli):
        yield from ran(cli)
        assert (yield from cli.call(DELIVER))["accepted"] is False
        assert (yield from cli.call(DELIVER))["accepted"] is True
        yield from cli.result("done")
    state["script"] = model
    d = Dispatcher(e, agents, poll=30, runner=lambda en, t, ex, ag: S.run_executor(en, t, ex, ag, _llm=llm))
    dispatch_and_wait(d, e, lambda: len(started))
    d.stop()                                            # …joins the round: what it filed is filed
    assert any("could not be read as it stands" in r["text"] for r in e.tech_reports()), \
        f"the fault the call said is on its record is not: {e.tech_reports()}"
    assert len(moves(e)) == 1 and e.stops.paused() is None, e.stops.paused()
    assert not (U.marks(e.graph).get("root") or {}).get("ended"), "read clean at its end: nothing held"
    e.stop()


def test_a_read_of_the_record_that_hangs_is_an_unread_record(tmp_path, monkeypatch):
    """`docker exec` that does not come back within its bound says no more than one that failed."""
    def run(argv, **kw):
        raise subprocess.TimeoutExpired(argv, kw.get("timeout"))
    monkeypatch.setattr(E, "run", run)
    c = E.Commands(SimpleNamespace(container="gfso-p-s", way=SimpleNamespace(home=tmp_path, container="w")))
    monkeypatch.setitem(E._STARTED, c.name, "gfso-p-s")
    with pytest.raises(RecordUnread, match="timed out"):
        E.PlaceContainer.commands_of(SimpleNamespace(commands=c), SimpleNamespace(call="c"))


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
