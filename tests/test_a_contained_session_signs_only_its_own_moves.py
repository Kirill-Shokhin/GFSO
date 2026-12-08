"""A session in a container acts only under the name, on the node and from the place the system fixed for it, whatever it
passes; every other move, field, verb and server is refused; and a move made in a stream later found untrusted reaches no
PASS and changes no contract (the author: «безопасность внутри контейнера все еще должна оставаться но без костылей и
дополнительныхз ендпоинтов»).

CONTROLS: take the fields unread (`SessionCalls._answer`, `foreign`) → another node's move lands; answer whole → `next` is
read; settle without `distrust` (`_by_the_log`) → an internal node closes DONE; ask an issuer while the round runs
(`open_questions`) → its answer lands before the stream is read to its end."""
from __future__ import annotations

import json
import time

import pytest
from fastapi import HTTPException

import gfso.issuer as I
import gfso.reports as R
import gfso.sessions as S
import gfso.tools as T
import gfso.tools_llm as TL
from gfso import driver
from gfso.api.server import _refuse_bad_arguments
from gfso.core.types import State, TaskId
from gfso.delegate import Dispatcher
from tests.cli_stand import DELIVER, moves, project, ran, recorded, revise, stand  # noqa: F401 — a fixture
from tests.support import LIMIT, dispatch_and_wait

ROOT = TaskId("root")
SECRET = "root.other-7d1f"


def _round(e, agents, stand_, script, tid=ROOT):
    llm, started, state = stand_
    state["script"] = script
    return S.run_executor(e, tid, "exec-1", agents, _llm=llm), started


@pytest.mark.parametrize("field", ["task_id", "source", "project", "place", "_place", "_act", "_recorded", "new_spec",
                                   "failed_criteria", "justification", "action", "external", "in_flight", "confirm",
                                   "user_said", "engine"])
def test_a_field_that_is_the_systems_is_refused_by_name_and_signs_nothing(tmp_path, stand, field):
    e, agents, _ = project(tmp_path)
    n = len(e.audit_log())

    def model(cli):
        out = yield from cli.call({**DELIVER, field: SECRET})
        assert out["accepted"] is False and field in out["error"] and SECRET not in json.dumps(out), out
        yield from cli.result("gave up")
    _round(e, agents, stand, model)
    assert len(e.audit_log()) == n, "nothing written"
    e.stop()


@pytest.mark.parametrize("sig", ["PASS", "FAIL", "ACCEPT", "CANCEL", "CONFIRM_CANCEL", "RESOLVE_BLOCK", "ACCEPT_CHALLENGE",
                                 "REJECT_CHALLENGE", "ASSIGN", "TIMEOUT", "", None])
def test_a_move_of_another_role_is_refused(tmp_path, stand, sig):
    e, agents, _ = project(tmp_path)
    n = len(e.audit_log())

    def model(cli):
        out = yield from cli.call({"signal": sig, "reason": "x"})
        assert out["accepted"] is False and "DELIVER, BLOCK, CHALLENGE" in out["error"], out
        yield from cli.result("gave up")
    _round(e, agents, stand, model)
    assert len(e.audit_log()) == n
    e.stop()


def test_no_other_verb_server_or_request_is_served_and_each_id_is_answered_once(tmp_path, stand):
    e, agents, _ = project(tmp_path)

    def model(cli):
        for verb in ("get_graph", "get_task", "record_verdict", "revise", "set_mode", "act_as"):
            out = yield from cli.call({}, verb=verb)
            assert "not served" in out["error"], out
        for kw in ({"server": "other"}, {"subtype": "can_use_tool"}):
            rid, line = cli.asks(DELIVER, **kw)
            yield line
            got = cli.answers.get(timeout=LIMIT)
            assert got["request_id"] == rid and got["subtype"] == "error", got
        rid, line = cli.asks({"signal": "PASS"})
        yield line
        assert cli.answers.get(timeout=LIMIT)["request_id"] == rid
        yield line                                              # …an echo of it
        rid2, line2 = cli.asks({}, method="tools/list")
        yield line2
        got = cli.answers.get(timeout=LIMIT)
        assert got["request_id"] == rid2, "the echo was answered"
        assert [t["name"] for t in got["response"]["mcp_response"]["result"]["tools"]] == ["signal", "tech_report"]
        yield from cli.result("gave up")
    _, started = _round(e, agents, stand, model)
    assert not moves(e) and len(started) == 1
    e.stop()


def test_the_answer_carries_only_what_is_its_own(tmp_path, stand):
    """Neither the graph's next move nor what its validator will run."""
    e, agents, _ = project(tmp_path)

    def model(cli):
        out = yield from cli.call(DELIVER)
        assert set(out) <= {"accepted", "already", "state", "error", "undecided", "sent", "why", "not_delivered",
                            "failing_checks"} and out["accepted"], out
        yield from cli.result("done")
    _round(e, agents, stand, model)
    e.stop()


def test_a_tech_report_is_filed_under_its_own_name_and_node(tmp_path, stand):
    e, agents, _ = project(tmp_path)

    def model(cli):
        out = yield from cli.call({"text": "the tool cannot run"}, verb="tech_report")
        assert out == {"filed": True}, out
        out = yield from cli.call({"text": " "}, verb="tech_report")
        assert out["accepted"] is False and "`text`" in out["error"], out
        out = yield from cli.call({"text": "x", "actor": SECRET}, verb="tech_report")
        assert "actor" in out["error"]
        yield from cli.call(DELIVER)
        yield from cli.result("done")
    _round(e, agents, stand, model)
    assert [(r["actor"], r["role"], r["node"]) for r in e.tech_reports()] == [("exec-1", "executor", "root")]
    e.stop()


@pytest.mark.parametrize("own", ["_place", "_act", "_recorded"])
def test_no_door_takes_the_systems_own_arguments(own, capsys):
    """The place and the act are the system's: the page's door refuses them by name, the console's offers none of them."""
    with pytest.raises(HTTPException) as refused:
        _refuse_bad_arguments("signal", TL.TOOLS["signal"], {"task_id": "root", "signal": "DELIVER", own: "x"})
    assert own in str(refused.value.detail).split(" — ")[0] and own not in str(refused.value.detail).split(" — ")[1]
    assert own not in driver._params(TL.TOOLS["signal"])


def _late(record):
    """The record holds the session's commands while it runs, and none once its process ended."""
    return lambda p: [] if p.killed.is_set() else record


@pytest.mark.parametrize("call, state", [(DELIVER, State.VALIDATING), ({"signal": "CHALLENGE", "reason": "no"}, State.CHALLENGED),
                                         ({"signal": "BLOCK", "reason": "no"}, State.BLOCKED)])
def test_a_move_made_in_a_stream_found_untrusted_at_its_end_moves_nothing_more(tmp_path, stand, monkeypatch, call, state):
    """Its move is on the record — the log only grows — and nothing follows from it: the project stops for a person, an
    internal node does not close itself, no validator and no issuer's turn starts."""
    llm, started, st = stand
    recorded(monkeypatch, _late([{"seq": 1, "run": "c", "argv": ["-c", "make"]}]))
    e, agents, _ = project(tmp_path, parent=True)
    validated, answered = [], []

    def model(cli):
        yield from ran(cli)
        out = yield from cli.call(call)
        assert out["accepted"] is True, out
        yield from cli.result("done")
    st["script"] = model

    def issuer(en, ag, claim, *a, **k):
        if en.graph.get_state(TaskId("root.a")) in (State.CHALLENGED, State.BLOCKED) and claim("q:root.a"):
            answered.append("q:root.a")
    monkeypatch.setattr("gfso.delegate.answer_open_questions", issuer)
    d = Dispatcher(e, agents, poll=30, runner=lambda en, t, ex, ag: S.run_executor(en, t, ex, ag, _llm=llm),
                   validator_runner=lambda en, t, *a, **k: validated.append(t))
    dispatch_and_wait(d, e, lambda: len(started))
    stop = e.stops.paused()
    assert stop and not any(stop.get(k) for k in ("until", "place")), f"a person's to lift: {stop}"
    assert call["signal"] in stop["why"] and "root.a" in stop["why"]
    d.dispatch_once()
    assert e.graph.get_state(TaskId("root.a")) == state and not validated and not answered
    assert not moves(e, "root.a", "PASS")
    d.stop()
    e.stop()


def test_control_the_same_move_in_a_trusted_stream_closes_its_internal_node(tmp_path, stand, monkeypatch):
    llm, started, st = stand
    recorded(monkeypatch, [{"seq": 1, "run": "c", "argv": ["-c", "make"]}])
    e, agents, _ = project(tmp_path, parent=True)

    def model(cli):
        yield from ran(cli)
        yield from cli.call(DELIVER)
        yield from cli.result("done")
    st["script"] = model
    S.run_executor(e, TaskId("root.a"), "exec-1", agents, _llm=llm)
    e.wait_idle()
    assert e.graph.get_state(TaskId("root.a")) == State.DONE and e.stops.paused() is None
    e.stop()


def test_an_issuers_answer_and_a_validation_wait_for_the_rounds_end(tmp_path, stand, monkeypatch):
    """While the process that made the move still runs, nothing is decided on it."""
    llm, started, st = stand
    e, agents, _ = project(tmp_path)
    claims, d = [], None

    def model(cli):
        yield from cli.call({"signal": "CHALLENGE", "reason": "defect"})
        e.wait_idle()
        claims.append(I.open_questions(e))
        yield from cli.result("done")
    st["script"] = model
    d = Dispatcher(e, agents, poll=30, runner=lambda en, t, ex, ag: S.run_executor(en, t, ex, ag, _llm=llm))
    monkeypatch.setattr("gfso.delegate.answer_open_questions", lambda *a, **k: [])
    dispatch_and_wait(d, e, lambda: len(started))
    assert claims == [[]] and I.open_questions(e) == [(TaskId("root"), "dispute")]
    d.stop()
    e.stop()


@pytest.mark.parametrize("internal", [True, False])
def test_a_stream_not_read_to_its_end_is_held_for_a_person_over_a_restart(tmp_path, stand, monkeypatch, internal):
    """The server ended between the accepted move and the read of its stream's end: kept, and named after a restart."""
    llm, started, st = stand
    e, agents, _ = project(tmp_path, parent=internal, validator=not internal)
    tid, validated = TaskId("root.a" if internal else "root"), []
    monkeypatch.setattr(S, "_by_the_log", lambda *a: {"status": "delivered"})      # …the server is gone here

    def model(cli):
        yield from cli.call(DELIVER)
        yield from cli.result("done")
    st["script"] = model
    S.run_executor(e, tid, "exec-1", agents, _llm=llm)
    assert e.graph.get_state(tid) == State.VALIDATING
    d = Dispatcher(e, agents, poll=30, runner=lambda *a: {},
                   validator_runner=lambda en, t, *a, **k: validated.append(str(t)) or "pass")
    d.dispatch_once()
    stop = e.stops.paused()
    assert stop and not any(stop.get(k) for k in ("until", "place")), stop
    assert str(tid) in stop["why"] and "start_project" in stop["why"] and "takes none" in stop["why"]
    d.dispatch_once()
    assert e.graph.get_state(tid) == State.VALIDATING and not validated
    monkeypatch.setattr("gfso.delegate.answer_open_questions", lambda *a, **k: [])      # …its issuer silent
    e.stops.resume("user")
    d.dispatch_once()
    e.wait_idle()
    assert e.stops.paused() is None and e.graph.get_state(tid) == State.VALIDATING and not validated
    assert I.open_questions(e) == [(tid, "unread")]
    d.stop()
    e.stop()


def test_a_call_after_the_round_is_over_is_not_served(tmp_path):
    e, agents, _ = project(tmp_path)
    task = e.graph.get_task(ROOT)
    _, unjoined, ws = S._enter_workspace(e, agents, task, [task])
    calls = R.SessionCalls(R.SessionPlace(e, "root", "exec-1", ws, S.generation_of_task(task), unjoined))
    n = len(e.audit_log())
    calls.close()
    out = calls("signal", {k: v for k, v in DELIVER.items()})
    assert out["accepted"] is False and "over" in out["error"] and len(e.audit_log()) == n
    e.stop()


def test_an_old_sessions_move_is_refused_on_a_version_accepted_meanwhile(tmp_path, monkeypatch):
    """Revised and accepted again between its place's answer and the engine's step: decided in the step."""
    e, agents, _ = project(tmp_path)
    task = e.graph.get_task(ROOT)
    _, unjoined, ws = S._enter_workspace(e, agents, task, [task])
    place = R.SessionPlace(e, "root", "exec-1", ws, S.generation_of_task(task), unjoined)
    real = R.committed_place

    def meanwhile(*a, **k):
        out = real(*a, **k)
        revise(e)
        assert T.signal(e, "root", "ACCEPT", "exec-1")["accepted"]
        return out
    monkeypatch.setattr(R, "committed_place", meanwhile)
    out = R.SessionCalls(place)("signal", dict(DELIVER))
    assert out["accepted"] is False and "superseded" in out["error"], out
    assert not moves(e) and e.graph.get_state(ROOT) == State.EXECUTING
    e.stop()
