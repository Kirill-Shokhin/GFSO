"""A server's start holds every project that stood until its Start: the page says it is held where that keeps something from the system, never that someone
stopped it or that its clock stands, and says of deadlines only what the engine does (`time_held`)."""
import json

import pytest

import gfso.tools_llm as TL
from gfso.engine.validation import told
from tests.engines import _chat, _goal
from tests.test_the_pages_moves_as_the_canon_has_them import run

HOLD = told({"by": "system", "at": "2026-12-28T10:00:00", "why": "", "hold": True}, False)
ON_THE_WALL, KEPT_OFF = "run on as always", "no deadline or timeout runs out"


def switch(tmp_path, run_state, root="EXECUTING", frontier=None, inflight=()):
    state, _, reason = root.partition(" ")
    return run(tmp_path, f"""const {{S}} = await import(page('state.js')); const {{runSwitch, startAsks}} = await import(page('header.js'));
        S.tasks = [{{id: 'root', name: 'g', state: {json.dumps(state)}, done_reason: {json.dumps(reason or None)}, assignee: 'user', parent_id: null}}];
        S.graph = {{nodes: [], edges: [], parties: [{{name: 'exec-1', kind: 'machine'}}, {{name: 'user', kind: 'person'}}]}}; S.me = {{name: 'user'}}; S.frontier = {json.dumps(frontier or {}, default=str)}; S.inflight = {json.dumps([{**w, 'project': 'p'} for w in inflight])}; S.project = 'p';
        const r = {json.dumps({'system_carries_work': True, **run_state}, default=str)}; S.runState = r; say([...runSwitch(r), startAsks(r)]);""")


@pytest.mark.parametrize("working", [[], [{"task_id": "root", "verb": "validate_result", "since": 1798400000}]])
def test_a_held_project_waits_for_start_and_is_stopped_by_no_one(tmp_path, working):
    state, button, asks = switch(tmp_path, {"state": "stopped", **HOLD, "time_held": False, "working": working})
    assert "Held until Start" in state and "nothing here by itself until" in state and "topp" not in state and "By " not in state, state
    assert ("asked for by a party" in state) == bool(working), state
    assert "run-start" in button and "sessions" in button and "sessions" in asks and "clock" not in button, (button, asks)
    assert "ran on while it stood" in asks and "left off" not in asks, asks


@pytest.mark.parametrize("held, said, never", [(True, KEPT_OFF, ON_THE_WALL), (False, ON_THE_WALL, KEPT_OFF)])
def test_what_a_stop_does_to_deadlines_is_the_engines_word(tmp_path, held, said, never):
    state, button, asks = switch(tmp_path, {"state": "stopped", "by": "user", "at": "2026-12-28T10:00:00", "time_held": held, "working": []})
    assert "Stopped" in state and said in state and never not in state, state
    assert ("left off every deadline" in asks) == held and ("left off every deadline" in button) == held, (button, asks)
    _, stop, _ = switch(tmp_path, {"state": "running", "time_held": held})
    assert "run-stop" in stop and said in stop and never not in stop, stop


@pytest.mark.parametrize("stop", [HOLD, {"by": "user", "at": HOLD["at"], "why": ""}], ids=["held", "stopped by a person"])
@pytest.mark.parametrize("root, carries, owed, frontier, held, stopped", [
    ("EXECUTING", True, False, {}, True, True),
    ("EXECUTING", False, False, {}, False, True),                                       # people's: a hold keeps nothing from them
    ("EXECUTING", False, False, {"steps": [{"task_id": "root", "waits_for_start": True}]}, True, True),
    ("DONE PASS", False, False, {}, False, False),
    ("DONE PASS", False, True, {}, True, True),                                         # its result not yet in the base
    ("DONE PASS", False, False, {"reopen_by_system": ["root.c1"]}, True, True),
    ("DONE PASS", False, False, {"refuted_passes": ["root"]}, False, False),            # the person's own to reopen, or spent
    ("ABANDONED", False, False, {"complete": False, "stuck": True}, False, False)])
def test_start_stands_where_the_engine_says_the_system_has_something_here(tmp_path, stop, root, carries, owed, frontier, held, stopped):
    state, button, _ = switch(tmp_path, {"state": "stopped", **stop, "time_held": False, "working": [],
                                         "system_carries_work": carries, "join_owed": owed}, root, frontier)
    want = held if stop.get("hold") else stopped
    assert (bool(state), "run-start" in button) == (want, want), (state, button)


@pytest.mark.parametrize("hold", [True, False], ids=["held", "stopped by a person"])
def test_a_cancelled_goal_keeps_start_while_its_executors_part_is_not_closed(tmp_path, hold):
    """Cancelled under a hold, the goal lost its Start and the part stood CANCELLING for ever: only the system closes it."""
    e = _chat()
    _goal(e, kid_holder="exec-1", holder="user")
    for sig in ("ACCEPT", "CANCEL", "CONFIRM_CANCEL"):
        if sig == "CANCEL":
            e.stops.pause("system" if hold else "user", "", hold=hold)
        assert TL.TOOLS["signal"](e, "root", sig, "user", **({"in_flight": "none"} if sig == "CONFIRM_CANCEL" else {})).get("accepted"), sig
    assert (e.graph.get_state("root").name, e.graph.get_state("kid").name) == ("ABANDONED", "CANCELLING")
    front = TL.next_steps(e, actor="user")
    state, button, _ = switch(tmp_path, front["run"], "ABANDONED", front)
    assert state and "run-start" in button, (front, state, button)


@pytest.mark.parametrize("holder, stands", [("exec-1", True), ("user", False)])
def test_a_real_engines_hold_is_said_only_where_the_system_works(tmp_path, holder, stands):
    e = _chat()                                 # the agent works in its own chat: no session of the system's there
    _goal(e, kid_holder=holder, holder="user")
    e.stops.pause("system", "", hold=True)
    front = TL.next_steps(e, actor="user")
    assert front["run"]["hold"] and front["run"]["system_carries_work"] is stands
    state, button, _ = switch(tmp_path, front["run"], frontier=front)
    assert ("Held until Start" in state, "run-start" in button) == (stands, stands), (state, button)


def test_a_finished_goal_and_a_graph_people_hold_have_no_switch(tmp_path):
    assert switch(tmp_path, {"state": "stopped", "by": "user", "at": HOLD["at"], "working": []}, root="DONE PASS")[:2] == ["", ""]
    busy = [{"task_id": "root", "verb": "validate_result", "since": 1798400000}]
    assert "run-stop" in switch(tmp_path, {"state": "running"}, root="DONE PASS", inflight=busy)[1], "a session still at work there can be stopped"
    assert switch(tmp_path, {"state": "running", "system_carries_work": False})[:2] == ["", ""]


def test_a_stopping_run_names_who_is_still_at_work(tmp_path):
    state, _, _ = switch(tmp_path, {"state": "stopping", "by": "user", "at": HOLD["at"], "why": "", "time_held": True,
                                    "working": [{"task_id": "root", "verb": "validate_result", "since": 1798400000}]})
    assert "Stopping" in state and "still at work; each finishes" in state and "starts nothing meanwhile" not in state, state


def test_the_projects_row_says_where_a_held_project_stands_not_that_it_was_stopped(tmp_path):
    row = lambda stopped, busy: run(tmp_path, f"const {{where}} = await import(page('projects.js'));"
        f"say(where({{goal: {{state: 'EXECUTING'}}, stopped: {json.dumps(stopped)}}}, {busy}));")
    assert row(HOLD, 0) == row(None, 0) and row(HOLD, 2) == row(None, 2) and "stop" not in json.dumps(row(HOLD, 0))
    assert row({"by": "user", "why": ""}, 1)[1] == "stopping"
