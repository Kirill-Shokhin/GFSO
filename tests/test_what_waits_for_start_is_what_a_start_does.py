"""WHAT IS SAID TO WAIT FOR A SERVER'S START IS WHAT THAT START DOES: a passed goal whose result never reached the base —
its PASS sent with no server up, or the server gone before its join — is told so, never COMPLETE nor «being joined», and a
step is marked by what the dispatcher would begin on it, whoever reads it. Real git; every model runner a fake."""
from __future__ import annotations

import contextlib
import functools
import json
import subprocess

import pytest

import gfso.delegate as D
import gfso.tools as T
import gfso.tools_llm as TL
from gfso import config
from gfso.adapters import worktrees as W
from gfso.core.graph.model import LANDED
from gfso.core.types import State, TaskId
from gfso.delegate import Dispatcher
from gfso.engine.validation import HELD_AT_START, START
from gfso.inflight import flight
from gfso.mcp.text import answer_text
from gfso.roster import default_agents, publish_the_workforce
from tests.support import REGISTER, instrument_passes, until
from tests.test_a_performed_node_waits_for_its_holders_signature import _Says
from tests.test_a_read_does_not_wake_a_project import _all_closed
from tests.test_a_server_start_holds_every_project_that_stood import (SHAPES, _asked, _contract, _engine, _leaves,
                                                                      _left, _role, _sends, _serves, home)  # noqa: F401
from tests.test_one_session_carries_a_scope import _drive

ROOT = TaskId("root")


def _accepted(home) -> str:  # noqa: F811
    return subprocess.run(["git", "rev-parse", "--verify", "--quiet", "gfso/q/accepted"], cwd=home / "work",
                          capture_output=True, text=True).stdout.strip()


@pytest.fixture
def unjoined(home, monkeypatch):  # noqa: F811
    """`unjoined(wake, left)`: the engine of a project whose root, performed in a place of its own, passed as its process
    ended — no join begun —, over a server started since. `left(e)`: what else that process wrote."""
    regs = []

    def _unjoined(wake: bool, left=lambda e: None):
        _role(home, "q-ex", "llm-executor", "q")
        config.set_local_agents(True, "user")
        e = _engine(home, "q")
        publish_the_workforce(e, default_agents().list())
        T.create_task(e, "root", _contract("g"), assignee="ada", agent="user")
        e.wait_idle()
        assert TL.TOOLS["signal"](e, "root", "ACCEPT", "ada", perform="q-ex").get("accepted")
        e.wait_idle()
        on_bus = Dispatcher._on_bus
        monkeypatch.setattr(Dispatcher, "_on_bus",
                            lambda self, *a, **k: None if self._stop.is_set() else on_bus(self, *a, **k))
        idle = lambda *a, **k: None  # noqa: E731
        d = Dispatcher(e, default_agents(), poll=30, validator_runner=idle, consent_runner=idle,
                       runner=lambda en, t, ex, ag: D.run_executor(en, t, ex, ag, _llm=_Says("PASS")))
        _drive(e, d, rounds=40, wait=True)
        d.stop()
        instrument_passes(e, ROOT, validator="reviewer")
        _sends(e, "root", "PASS", "user")
        assert e.graph.get_state(ROOT) == State.DONE and e.accepted_delivery(ROOT)[1] and not _accepted(home)
        left(e)
        _leaves(e)
        regs.append(reg := _serves(monkeypatch))
        reg.clocks.kept()
        e = reg.engine("q", wake=wake)
        if wake:
            _asked(e)
        return e
    yield _unjoined
    for reg in regs:
        _all_closed(reg)


def _read(e, **kw) -> dict:
    return TL.TOOLS["next_steps"](e, actor="user", **kw)


@pytest.mark.parametrize("wake", [False, True], ids=["read alone", "woken"])
@pytest.mark.parametrize("root_id", [None, "root"])
def test_a_passed_goal_with_no_join_made_says_its_start_joins_it_and_it_does(unjoined, home, wake, root_id):  # noqa: F811
    """CONTROL: the join owed asked of a dispatcher alone — COMPLETE, read alone; the wait's branch dropped — it hangs."""
    e = unjoined(wake)
    out = _read(e, root_id=root_id)
    assert out["complete"] is False and out["run"]["join_owed"] is True and out["run"]["hold"], out
    assert START in out["directive"] and "not in the base yet" in out["directive"] and "being joined" not in str(out)
    assert out["waits_for_start"] in answer_text("next_steps", out) and "not in the base yet" in out["waits_for_start"]
    assert START in TL.wait_for_the_customer(e, root_id, actor="user", seconds=0)["needs_you"]
    assert not _accepted(home) and not e.nothing_left(), "joined under the hold"
    TL.start_project(e, by="user")
    D.ensure_dispatcher(e, default_agents())
    _asked(e)
    assert until(lambda: _read(e)["complete"]), _read(e)
    assert _accepted(home) == e.accepted_delivery(ROOT)[1] and _read(e)["run"]["join_owed"] is False


def test_a_goal_refuted_with_its_join_owed_says_both(unjoined):
    """The reopen is the person's, and his wait ends on it; the join is said beside it. CONTROL: said by the answer of an
    unrefuted goal alone."""
    e = unjoined(True)
    e.record_exec_verdict(ROOT, "FAIL", ["cg"], "reviewer")
    out = _read(e)
    assert out["reopen_yours"] and out["run"]["join_owed"] is True and "not in the base yet" in out["waits_for_start"], out
    assert "omplete follows" not in str(out), "a join completes no refuted goal"
    assert "your reopen" in TL.needs_its_customer(out)
    TL.start_project(e, by="user")
    assert "waits_for_start" not in _read(e)


def test_a_result_that_landed_before_its_place_was_cleared_is_complete(unjoined, monkeypatch):
    """The server gone between the landing and the clearing: the base holds it, and its start only clears. CONTROL: a join
    owed wherever a place stands."""
    e = unjoined(False, left=lambda e: e.graph.store_setting(LANDED, json.dumps({"sha": e.accepted_delivery(ROOT)[1]})))
    out = _read(e)
    assert out["complete"] is True and out["run"]["join_owed"] is False, out
    joined, cleared = [], []
    monkeypatch.setattr(Dispatcher, "_join", lambda self, t: joined.append(t))
    monkeypatch.setattr(D, "clear_workspaces", lambda *a: cleared.append(1))
    TL.start_project(e, by="user")
    D.ensure_dispatcher(e, default_agents())
    _asked(e), _asked(e)
    assert until(lambda: cleared) and not joined


def test_a_join_running_under_the_hold_is_being_joined_and_no_wait_on_start(unjoined):
    """A PASS a party gives under the hold joins at once. CONTROL: every join owed under a hold said to wait."""
    e = unjoined(False)
    e.joins.mark_joining("root", True)
    out = _read(e)
    assert "being joined" in out["directive"] and "waits_for_start" not in out and out["run"]["join_owed"] is True, out
    assert TL.needs_its_customer(out) is None
    e.joins.mark_joining("root", False, unjoined="the branch is checked out")
    out = _read(e)
    assert f"tried again after {START}" in out["directive"] and out["stuck"] and "waits_for_start" not in out, out


def test_a_persons_stop_leaves_the_join_to_its_start_too(unjoined):
    e = unjoined(True)
    e.stops.pause("user", "lunch")
    out = _read(e)
    assert START in out["directive"] and out["run"]["join_owed"] is True and "waits_for_start" not in out, out


def test_a_base_no_longer_there_is_said_as_why_nothing_landed(unjoined, home, monkeypatch):  # noqa: F811
    """CONTROL: the start passing over a root whose base no git answers for — «being joined», for ever."""
    monkeypatch.setattr(W, "_TOPS", {})                     # …what a process asked git once, asked anew by the next one
    e = unjoined(True, left=lambda e: ((home / "work" / ".git").rename(home / "work" / "gone"), W._TOPS.clear()))
    TL.start_project(e, by="user")
    _asked(e)
    assert until(lambda: e.joins.unjoined_roots() and not e.joins.joining_nodes())
    said = _read(e)["directive"]
    assert "is not there as a git repository" in said and "deliver its work again" not in said, said


@pytest.mark.parametrize("hands", [True, False], ids=["performed by a session", "worked with no session"])
def test_a_step_is_marked_by_what_a_start_begins_on_it_whoever_asks(home, monkeypatch, hands):  # noqa: F811
    """Every shape a delivery stands in. CONTROL: the mark read off the asker's own steps, or off `observed_by_itself`."""
    for i, shape in enumerate(SHAPES):
        _left(home, f"p{i}", shape, hands)
    ran, runs = [], lambda en, t, *a, **k: ran.append(str(t)) or {"status": "x"}
    monkeypatch.setattr(Dispatcher, "__init__", functools.partialmethod(
        Dispatcher.__init__, runner=runs, validator_runner=runs, consent_runner=runs, scope_runner=runs, scope_validator=runs))
    reg, wrong = _serves(monkeypatch), []
    try:
        reg.clocks.kept()
        for i, shape in enumerate(SHAPES):
            marked = {}
            for wake in (False, True):
                e = reg.engine(f"p{i}", wake=wake)
                for who in ("user", "eng", "other", "a stranger"):
                    marked[wake, who] = {s["task_id"] for s in TL.next_steps(e, actor=who)["steps"] if s.get("waits_for_start")}
            _asked(e)
            assert ran == []
            TL.start_project(e, by="user")
            _asked(e)
            wrong += [(shape, who, m, ran[:]) for who, m in marked.items() if m != set(ran)]
            ran.clear()
        assert wrong == []
    finally:
        _all_closed(reg)


def test_a_delivery_a_party_may_check_now_is_not_told_to_wait(home, monkeypatch):  # noqa: F811
    """The person holds the root, a validator registered: his check is open to him now, and after Start it is made."""
    _left(home, "p", ("user", "root", True, False, False), False)
    reg = _serves(monkeypatch)
    try:
        reg.clocks.kept()
        s = _read(reg.engine("p", wake=False))["steps"][0]
        assert s["mine"] and s["waits_for_start"] and s["call"] and "before it, the check is a party's own" in s["directive"], s
    finally:
        _all_closed(reg)


@pytest.mark.parametrize("state", ["running", "stopping", "stopped", "hold"])
def test_the_run_says_whether_the_systems_roles_have_work_in_every_state(home, state):  # noqa: F811
    """The engine's own answer, no session running. CONTROL: read off the holders' names, or off the sessions at work."""
    _role(home, "ex", "llm-executor", "gave")
    _role(home, "val", "llm-validator", "part")
    for name in ("gave", "part", "people"):
        e = _engine(home, name)
        publish_the_workforce(e, default_agents().list())
        T.create_task(e, "root", _contract("g"), assignee="user", agent="user")
        e.wait_idle()
        if name == "gave":
            assert TL.TOOLS["signal"](e, "root", "ACCEPT", "user", perform="ex").get("accepted")
        elif name == "part":
            _sends(e, "root", "ACCEPT", "user")
            T.decompose(e, "root", [{"task_id": "root.b", "assignee": "eng", "covers": ["cg"], "spec": _contract("b")}],
                        accepted_risks=REGISTER, agent="user")
        e.wait_idle()
        if state != "running":
            e.stops.pause("system" if state == "hold" else "user", HELD_AT_START, hold=state == "hold")
        with flight("executor", e, "root") if state == "stopping" else contextlib.nullcontext():
            run = _read(e)["run"]
        assert run["state"] == ("stopped" if state == "hold" else state), run
        assert run["system_carries_work"] is e.system_carries_work() is (name != "people"), (name, run)
        assert id(e) not in D._DISPATCHERS
        _leaves(e)
