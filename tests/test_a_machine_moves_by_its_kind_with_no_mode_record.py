"""A MACHINE MOVES BY ITS KIND, NOT BY A MODE (docs/notes/MODE_ON_THE_NODE.md steps 8, 7, 6, one step): who checks a
seam is read off the seam and its sides, whose word a move needs off who issues it and who holds it, and the system's
moves — its answers, splits, reopens, signatures, clocks, its stop at a restart — off the kind of the party whose role
they are, with the project's old record standing or gone. So a goal the system accepts runs to its PASS with no record
and nobody asked; a node a machine holds is locked at the door to anyone else, its name signed or not; a graph only
people hold moves no machine of the system's, as before; and a finished project whose PASS was refuted, its reopen the
system's, stands until the person's Start."""
from __future__ import annotations

import pytest

import gfso.tools as T
import gfso.tools_llm as TL
from gfso.delegate import Dispatcher
from gfso.engine.validation import HELD_AT_START, project_mode
from gfso.roster import AgentRegistry
from gfso.config import SYSTEM
from gfso.core.types import Signal, State
from tests.support import REGISTER, criterion, make_engine
from tests.test_a_mode_holds_on_a_subtree import _as
from tests.test_a_refuted_pass_withholds_only_what_rests_on_it import _a_root, _passed, _refuted
from tests.test_a_refuted_pass_is_recovered_by_whoever_holds_its_reopen import _root_passes
from tests.test_the_auto_roots_issuer_is_the_system_party import ROOT, _new_auto, _runs_unattended
from gfso.config import Principal


@pytest.fixture(autouse=True)
def _no_l2(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "0")


def _no_record(e):
    e._storage.store_setting("mode", "")
    assert project_mode(e.graph) is None


def test_a_goal_the_system_accepts_runs_to_its_pass_with_no_record_and_nobody_asked(tmp_path):
    e = _new_auto()
    _no_record(e)
    assert str(e.graph.issuer_of(ROOT)) == SYSTEM
    _runs_unattended(e, tmp_path)
    e.stop()


def test_a_node_a_machine_holds_is_locked_at_the_door_with_no_record():
    e = make_engine()
    e.start()
    e.workforce.publish_roster({"exec-1": "llm-executor"})
    e.workforce.publish_executor_pool({"exec-1": "p"})
    T.create_task(e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds")],
                              "accepted_risks": REGISTER}, assignee="exec-1")
    e.wait_idle()
    with _as(Principal("exec-1", ("exec-1",), "tok", "token")):
        out = TL.TOOLS["signal"](e, "root", "ACCEPT", "exec-1")
    assert out.get("refused") and "machine's role" in out["error"], out
    assert e.graph.get_state(ROOT) == State.OFFERED
    e.stop()


def test_a_graph_only_people_hold_moves_no_machine_and_locks_nothing():
    e = make_engine()
    e.start()
    T.create_task(e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds")],
                              "accepted_risks": REGISTER}, assignee="engineering")
    e.wait_idle()
    assert e.mode_holder("root", "split") is None and not e.system_carries_work()
    assert TL.TOOLS["signal"](e, "root", "ACCEPT", "engineering").get("accepted")
    e.stop()


@pytest.fixture
def e():
    e = make_engine()
    e.start()
    yield e
    e.stop()


def test_a_finished_project_whose_pass_is_refuted_is_reopened_only_after_start_where_its_reopen_is_the_systems(e, tmp_path):
    """Every node finished, nothing live — but the refuted PASS's reopen is a machine's move, which the system would make
    at once: a server's start holds it as any project."""
    _a_root(e, ["a", "b"], {"root.c0": "a", "root.c1": "b"})
    _passed(e, "root.c0", "boss")
    _passed(e, "root.c1", "boss")
    _root_passes(e)
    _refuted(e, "root.c1")
    assert project_mode(e.graph) is None and not T.reassign(e, "root", issuer=SYSTEM).get("error")   # …the system accepts it
    reopened = lambda: Signal.ASSIGN in {x.signal for x in e.audit_log() if not x.rejected and x.old_state == State.DONE}  # noqa: E731
    d = Dispatcher(e, AgentRegistry(path=str(tmp_path / "agents.json")), poll=30)
    e.stops.pause("system", HELD_AT_START, hold=True)
    d.dispatch_once()
    assert not reopened(), "a machine's reopen of a refuted PASS ran without the person's Start"
    e.stops.resume("user")
    d.dispatch_once()
    e.wait_idle()
    assert reopened(), "after Start nobody reopened it: the round above showed nothing"
