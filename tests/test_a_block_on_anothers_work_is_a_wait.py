"""A node BLOCKED on another party's open node owes its holder no move: the engine refuses RESOLVE_BLOCK while the
blocker stands and the state's bound hands the decision back at ESCALATED (§12.5). The frontier named it the holder's own
(«It is YOURS to move»), and the hold turned a console back on it nine stops in a row while the question it waited on
was the person's (2026-11-29)."""
from __future__ import annotations

import pytest

import gfso.tools as T
from gfso import hold as H
from gfso.core.types import TaskId
from tests.support import criterion, instrument_passes
from tests.test_the_mode_decides_who_holds_what import _admit, _engine, _kid


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "agents.json"))
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("GFSO_L2_GATE", "0")


def _blocked_on(blocker_holder: str):
    """A root of `me`'s split into `w` (`me`'s) and `y` (`blocker_holder`'s), `w` taken and BLOCKED on `y`."""
    e = _engine()
    T.TOOLS["create_task"](e, "r", {"description": "the goal", "criteria": [criterion("g", "G holds")]}, assignee="me")
    e.wait_idle()
    assert T.signal(e, "r", "ACCEPT", "me")["accepted"]
    kids = [{**_kid(tid, ["g"], criterion(f"{tid}1", f"{tid} holds")), "assignee": who}
            for tid, who in (("w", "me"), ("y", blocker_holder))]
    _admit(e, "r", *kids)
    assert T.signal(e, "w", "ACCEPT", "me")["accepted"]
    assert T.signal(e, "w", "BLOCK", "me", blocker_task_ids=["y"], reason="waits on y")["accepted"]
    e.wait_idle()
    return e


def _step_of_w(e):
    return next(s for s in T._mark_mine(e, e.next_steps(), me="me")["steps"] if s.get("task_id") == "w")


def test_a_block_on_anothers_open_node_is_no_move_of_the_holder():
    e = _blocked_on("someone-else")
    s = _step_of_w(e)
    assert s.get("mine") and s.get("optional"), s
    assert H.own_moves({"steps": [s]}) == [], "the hold would turn the console back on a wait"


def test_a_block_on_ones_own_node_is_still_the_holders_to_answer():
    e = _blocked_on("me")
    s = _step_of_w(e)
    assert s.get("mine") and not s.get("optional"), s
    assert H.own_moves({"steps": [s]}) == [s]


def _split(e, *kids):
    T.TOOLS["create_task"](e, "r", {"description": "the goal", "criteria": [criterion("g", "G holds")]}, assignee="me")
    e.wait_idle()
    assert T.signal(e, "r", "ACCEPT", "me")["accepted"]
    _admit(e, "r", *kids)


def _child(tid, who, deps=()):
    return {**_kid(tid, ["g"], criterion(f"{tid}1", f"{tid} holds")), "assignee": who,
            **({"deps": [{"from": d, "glue": f"reads {d}"} for d in deps]} if deps else {})}


def test_a_block_no_wait_can_end_stays_the_holders_move():
    """y waits on w by the split's own order; w blocking on y is that order refuted: «no wait ends this one» (critic over
    8526a50c: marked a wait, the console was let stop on a move no one else makes)."""
    e = _engine()
    _split(e, _child("w", "me"), _child("y", "someone-else", deps=["w"]))
    assert T.signal(e, "w", "ACCEPT", "me")["accepted"]
    assert T.signal(e, "w", "BLOCK", "me", blocker_task_ids=["y"], reason="waits on y")["accepted"]
    e.wait_idle()
    assert e.order_refuted_by(TaskId("w"))
    s = _step_of_w(e)
    assert s.get("mine") and not s.get("optional"), s


def test_a_passed_input_beside_an_open_foreign_blocker_is_still_a_wait():
    """A declared input that passed made the whole block read as the holder's (critic over 8526a50c)."""
    e = _engine()
    _split(e, _child("x", "someone-else"), _child("w", "me", deps=["x"]), _child("y", "someone-else"))
    assert T.signal(e, "x", "ACCEPT", "someone-else")["accepted"]
    T.signal(e, "x", "DELIVER", "someone-else", result="x1 holds", self_validation="PASS")
    instrument_passes(e, TaskId("x"))
    out = T.signal(e, "x", "PASS", "me")
    assert out.get("accepted"), out
    e.wait_idle()
    assert T.signal(e, "w", "ACCEPT", "me")["accepted"]
    assert T.signal(e, "w", "BLOCK", "me", blocker_task_ids=["y"], reason="waits on y")["accepted"]
    e.wait_idle()
    s = _step_of_w(e)
    assert s.get("mine") and s.get("optional"), s
