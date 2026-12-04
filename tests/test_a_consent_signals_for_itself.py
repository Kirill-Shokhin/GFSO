"""A consent session makes its move by the same `signal` — ACCEPT or CHALLENGE, read-only tools —, and an ACCEPT whose
session's stream is not read clean starts nothing: its issuer ends it, by a re-ASSIGN or a CANCEL (the author: «любой
исполнитель должен сам уметь понимать сдал он в систему или нет»; §11.2, Inv-1, §12.16).

CONTROLS: `_LEFT` without ACCEPT, or `_scope_ready` / `_rules` not asking it → the held node is worked; CONSENT holding
DELIVER → it delivers; `_spawn` setting `serves` for work alone → it calls nothing; its place made with no `start` → the
ACCEPT records none; `_after_unmoved` not asked → a consent that moved nothing is neither retried nor parked."""
from __future__ import annotations

import pytest

import gfso.delegate as D
import gfso.issuer as I
import gfso.reports as R
import gfso.sessions as S
import gfso.tools as T
import gfso.tools_llm as TL
from gfso.core.types import State, TaskId
from gfso.delegate import Dispatcher
from gfso.engine import unread as U
from tests.cli_stand import DELIVER, moves, project, ran, recorded, revise, stand  # noqa: F401 — a fixture
from tests.support import make_engine
from tests.test_one_session_carries_a_scope import _project as _scope
from tests.test_a_move_waits_for_its_sessions_end import COMMANDS, _late
from tests.test_a_provider_runs_every_role_through_its_wire import provider, wire_server, _no_waits  # noqa: F401

ROOT = TaskId("root")
ACCEPT = {"signal": "ACCEPT"}


def _offered(tmp_path, **kw):
    e, agents, base = project(tmp_path, **kw)
    revise(e)
    return e, agents


def _consents(e, agents, stand_, *calls, commands=False):
    llm, started, state = stand_
    said = []

    def model(cli):
        if commands:
            yield from ran(cli)
        for c in calls:
            said.append((yield from cli.call(c)))
        yield from cli.result("done")
    state["script"] = model
    out = S.run_consent(e, ROOT, "exec-1", agents, _llm=llm)
    return out, said, started


def test_it_accepts_in_its_turn_and_the_accept_records_where_the_work_starts(tmp_path, stand):
    e, agents = _offered(tmp_path)
    out, said, started = _consents(e, agents, stand, ACCEPT)
    assert out["status"] == "accepted" and said[0]["accepted"] is True
    assert e.graph.get_state(ROOT) == State.EXECUTING and not U.marks(e.graph) and moves(e, signal="ACCEPT")[-1].commit
    tools = started[0].argv[started[0].argv.index("--allowedTools") + 1]
    assert "mcp__gfso__signal" in tools and not any(x in tools for x in ("Write", "Edit", "Bash"))
    e.stop()


def test_it_has_no_move_but_its_consent_or_its_dispute(tmp_path, stand):
    e, agents = _offered(tmp_path)
    out, said, _ = _consents(e, agents, stand, DELIVER, {"signal": "BLOCK", "reason": "r"},
                             {"signal": "CHALLENGE", "reason": "g cannot hold"})
    assert [bool(s["accepted"]) for s in said] == [False, False, True], said
    assert out["status"] == "challenged" and e.graph.get_state(ROOT) == State.CHALLENGED
    tool = next(t for t in R.tools_of(R.CONSENT) if t["name"] == "signal")["inputSchema"]["properties"]
    assert set(tool) == {"signal", "reason"} and tool["signal"]["enum"] == ["ACCEPT", "CHALLENGE"]
    e.stop()


def test_a_contract_revised_while_it_read_is_not_consented_to(tmp_path, stand):
    e, agents = _offered(tmp_path)
    llm, _, state = stand

    def model(cli):
        revise(e)
        out = yield from cli.call(ACCEPT)
        assert out["accepted"] is False and "revised" in out["error"], out
        yield from cli.result("done")
    state["script"] = model
    assert S.run_consent(e, ROOT, "exec-1", agents, _llm=llm)["status"] == "superseded"
    assert e.graph.get_state(ROOT) == State.OFFERED
    e.stop()


def test_a_tool_loops_consent_signals_too(tmp_path, wire_server):
    url, script, _ = wire_server
    e, agents = _offered(tmp_path)
    script.append({"tools": [("signal", ACCEPT)]})
    assert S.run_consent(e, ROOT, "exec-1", agents, _llm=provider(url))["status"] == "accepted"
    e.stop()


def _held(tmp_path, stand, monkeypatch):
    recorded(monkeypatch, _late(COMMANDS))
    e, agents = _offered(tmp_path)
    out, _, _ = _consents(e, agents, stand, ACCEPT, commands=True)
    assert "untrusted" in out and U.marks(e.graph)["root"]["move"] == "ACCEPT"
    return e, agents


@pytest.mark.parametrize("restarted", [False, True])
def test_nothing_starts_on_an_unread_accept_by_any_door(tmp_path, stand, monkeypatch, restarted):
    e, agents = _held(tmp_path, stand, monkeypatch)
    if restarted:
        e.stop()
        e = make_engine(e.graph._storage, validate_signals=True, state_timeout=0)
        e.start()
        e.project_name = "p"
    ran_ = []
    TL.start_project(e, by="user")
    d = Dispatcher(e, agents, poll=30, runner=lambda *a: ran_.append(a) or {})
    monkeypatch.setattr(D, "answer_open_questions", lambda *a, **k: [])
    d.dispatch_once()
    d.dispatch_once()
    assert not ran_ and e.graph.get_state(ROOT) == State.EXECUTING
    for sig, kw in (("DELIVER", {"result": "r"}), ("BLOCK", {"reason": "r"}), ("CHALLENGE", {"reason": "r"})):
        out = T.signal(e, "root", sig, "exec-1", **kw)
        assert out["accepted"] is False and "re-ASSIGN" in out["error"], out
    step = next(s for s in T.next_steps(e, actor="user")["steps"] if s["task_id"] == "root")["directive"]
    assert "ACCEPT" in step and "re-ASSIGN" in step and "CANCEL" in step and "or None" not in step
    d.stop()
    e.stop()


@pytest.mark.parametrize("lift", ["re-ASSIGN", "CANCEL", "the system's"])
def test_its_issuer_ends_it(tmp_path, stand, monkeypatch, lift):
    e, agents = _held(tmp_path, stand, monkeypatch)
    issuer = str(e.graph.issuer_of(ROOT))
    if lift == "CANCEL":
        assert T.signal(e, "root", "CANCEL", issuer, reason="no")["accepted"]
        assert not U.blocker(e.graph, ROOT)
        return e.stop()
    TL.start_project(e, by="user")
    if lift == "re-ASSIGN":
        T.reassign(e, "root", "exec-1")
    else:
        assert I.settle(e, agents, ROOT, "unread", issuer, None)["status"] == "applied"
    e.wait_idle()
    assert e.graph.get_state(ROOT) == State.OFFERED and not U.marks(e.graph)
    recorded(monkeypatch, COMMANDS)
    out, _, _ = _consents(e, agents, stand, ACCEPT, commands=True)
    assert out == {**out, "status": "accepted"} and "untrusted" not in out and not U.blocker(e.graph, ROOT)
    e.stop()


def test_a_scope_holding_it_gets_no_session(tmp_path):
    e, agents = _scope(tmp_path)
    for t in ("root", "root.a", "root.b"):
        assert T.signal(e, t, "ACCEPT", "exec-1")["accepted"]
    d = Dispatcher(e, agents, poll=30)
    members = e.scope_members(ROOT)
    assert d._scope_ready(members[0], members)
    U._changed(e.graph, lambda held: held.update({"root": {"executor": "exec-1", "move": "ACCEPT", "session": "x", "process": "y",
                                                           "cap": None, "blockers": [], "glue": "", "ended": "cut"}}))
    assert not d._scope_ready(members[0], members)
    d.stop()
    e.stop()


@pytest.mark.parametrize("refused", [False, True])
def test_one_that_moves_nothing_ends_as_any_session_does(tmp_path, stand, refused):
    e, agents = _offered(tmp_path)
    llm, started, state = stand

    def model(cli):
        if refused:
            yield from cli.call(DELIVER)
        yield from cli.result('{"decision": "accept", "reason": "its text moves nothing"}')
    state["script"] = model
    d = Dispatcher(e, agents, poll=30, consent_runner=lambda en, t, ex, ag: S.run_consent(en, t, ex, ag, _llm=llm))
    key = d._round_key(e.graph.get_task(ROOT), "consent")
    d._claim(key)
    d._consent_guarded(ROOT, "exec-1")
    parked = e.parking.is_execution_parked(e.graph.get_task(ROOT))
    assert parked is refused and (key in d._seen) is refused
    d._consent_guarded(ROOT, "exec-1")
    assert e.parking.is_execution_parked(e.graph.get_task(ROOT)) and e.graph.get_state(ROOT) == State.OFFERED
    d.stop()
    e.stop()
