"""WHILE A SERVER'S START HOLDS A PROJECT, IT HOLDS THE SYSTEM'S OWN STARTS AND NO PARTY: every move lands, a run a party
asks for runs, the holder's Stop hook still holds him, a wait on another person goes on — and wherever the system is said
to move by itself, the reader is told it waits for Start. A person's stop is another thing and stays one."""
from __future__ import annotations

import contextlib
import json
import os
import time

import psutil
import pytest

import gfso.mcp.server as M
import gfso.tools as T
import gfso.tools_llm as TL
import gfso.validate as VAL
from gfso import hold
from gfso.core.graph.model import consented_version, perform_key, time_holds
from gfso.core.types import TaskId
from gfso.engine.stops import Stops
from gfso.engine import unread
from gfso.engine.unread import STOPPED
from gfso.engine.validation import HELD_AT_START, is_a_hold, pause_record
from gfso.inflight import flight
from gfso.mcp.text import answer_text
from gfso.roster import publish_the_workforce
from gfso.signin import stamp
from tests.support import REGISTER, committed, make_engine
from tests.test_a_read_does_not_wake_a_project import _all_closed, _left
from tests.test_a_server_start_holds_every_project_that_stood import (DELIVERED, _asked, _contract, _delivered, _sends, _serves,
                                                                     _served_validator, _stood, home)  # noqa: F401
from tests.test_one_session_carries_a_scope import _Validator

WAITS = "WAITS FOR START"


@pytest.fixture
def held(home, monkeypatch):  # noqa: F811
    """`held(came, …)`: the engine of a project that stood, its server's first pass made, woken by an act."""
    regs = []

    def _held(came=lambda e: _sends(e, "root", "ACCEPT", "engineering"), validator=True, holder="engineering"):
        _stood(home, came=came, holder=holder)
        if not validator:
            TL.default_agents().unregister("old-val")
        regs.append(reg := _serves(monkeypatch))
        reg.clocks.kept()
        return reg.engine("old")
    yield _held
    for reg in regs:
        _all_closed(reg)


def _step(e, actor: str, node: str = "root") -> dict:
    return next(s for s in TL.TOOLS["next_steps"](e, actor=actor)["steps"] if s["task_id"] == node)


def test_every_move_of_a_party_lands_and_none_starts_a_session(held, monkeypatch):
    paid = _served_validator(monkeypatch)
    e = held(came=lambda e: None)
    why = "the check cannot be run as it is written here"
    licence = "the work needs a licence file that only the customer holds and nobody handed over"
    for sig, who, kw in (("ACCEPT", "engineering", {}), ("CHALLENGE", "engineering", {"reason": why}),
                         ("REJECT_CHALLENGE", "user", {"justification": "its command is in the packet and exits 0 where it holds"}),
                         ("BLOCK", "engineering", {"reason": licence, "external": True}), ("RESOLVE_BLOCK", "user", {"external": True}),
                         ("DELIVER", "engineering", DELIVERED), ("FAIL", "user", {"failed_criteria": ["cg"], "reason": "exit 1"}),
                         ("DELIVER", "engineering", DELIVERED)):
        _sends(e, "root", sig, who, **kw)
        _asked(e)
    assert paid == [] and e.stops.paused()["hold"]
    TL.start_project(e, by="user")
    _asked(e)
    assert paid == [("old", "root")]


def test_the_answer_of_every_move_that_lands_says_what_waits(held):
    """A consent, a revision; a refused one says why it was refused. CONTROL: the line dropped from the agents' text — it
    stands in no answer an agent reads."""
    e = held(came=lambda e: None)
    said = e.stops.held_until_start()
    for verb, kw in (("signal", {"task_id": "root", "signal": "ACCEPT", "source": "engineering"}),
                     ("revise", {"task_id": "root", "spec": {**_contract("g"), "description": "said anew"}, "agent": "user"})):
        out = TL.TOOLS[verb](e, **kw)
        e.wait_idle()
        assert out["waits_for_start"] == said and said in answer_text(verb, out), (verb, out)
    assert "waits_for_start" not in TL.TOOLS["signal"](e, "root", "DELIVER", "a stranger")
    assert TL.TOOLS["get_task"](e, "root")["waits_for_start"] == said
    TL.start_project(e, by="user")
    assert "waits_for_start" not in TL.TOOLS["get_task"](e, "root")


def test_the_one_sentence_says_what_the_clock_does(held, monkeypatch, tmp_path):
    """Where a person shares the clock it runs on, where every wait is a machine's the project's time is held."""
    e = held()
    said = TL.run_state(e)["why"]
    assert not time_holds(e.graph) and said.endswith("deadlines run as always"), said
    assert "`validate_result`" in said and "`start_project`" in said and TL.run_state(e)["hold"]
    _left(monkeypatch, tmp_path / "data", "m", to="old-ex", mode="auto")
    TL.default_agents().register("old-ex", "llm-executor", workdir=str(tmp_path / "work"))
    reg = _serves(monkeypatch)
    try:
        reg.clocks.kept()
        m = reg.engine("m", wake=False)
        assert time_holds(m.graph) and TL.run_state(m)["why"].endswith("the project's time is held meanwhile")
    finally:
        _all_closed(reg)


@pytest.mark.parametrize("state", ["running", "stopping", "stopped", "hold"])
def test_the_runs_state_says_whether_its_time_is_held(home, state):  # noqa: F811
    """By the clock's own answer, whoever holds the graph and whatever state its run is in. CONTROL: the field left out of a
    running one, or read off the mode."""
    for name in ("m-ex", "m-iss"):
        TL.default_agents().register(name, "llm-executor", workdir=str(home / "work"))
    for holder, issuer, holds in (("m-ex", "m-iss", True), ("user", "user", False), ("m-ex", "user", False)):
        e = make_engine()
        e.start()
        publish_the_workforce(e, TL.default_agents().list())
        T.create_task(e, "root", _contract("g"), assignee=holder, agent=issuer)
        e.wait_idle()
        if state != "running":
            e.stops.pause("system" if state == "hold" else "user", HELD_AT_START, hold=state == "hold")
        with flight("executor", e, "root") if state == "stopping" else contextlib.nullcontext():
            run = TL.next_steps(e, actor="user")["run"]
        assert (run["state"], run.get("hold", False)) == ("stopped" if state == "hold" else state, state == "hold")
        assert run["time_held"] is time_holds(e.graph) is holds, (holder, issuer, run)
        e.stop()


@pytest.mark.parametrize("lives", [False, True], ids=["its process died", "its process lives"])
def test_a_session_that_died_with_the_server_is_no_wait_and_its_node_the_issuers_step(home, monkeypatch, lives):  # noqa: F811
    """The server gone between a session's DELIVER and its stream's end, and nobody acting since: a read alone gives the
    issuer his step and ends his wait. `lives`: a session at work is still waited for. CONTROL: the end read only where a
    dispatcher noted it (`unread.ended`)."""
    beside = psutil.Process().parent() if lives else None

    def came(e):
        """Its DELIVER accepted in a session whose stream was not read to its end."""
        _delivered(e)
        e.graph.store_setting(unread.KEY, json.dumps({"root": {
            "executor": "engineering", "session": "s", "cap": 60, "move": "DELIVER", "blockers": [], "glue": "",
            "process": stamp(beside) if lives else [os.getpid(), 1.0]}}))
    _stood(home, came=came)
    reg = _serves(monkeypatch)
    try:
        reg.clocks.kept()
        out = TL.wait_for_the_customer(reg.engine("old", wake=False), actor="user", seconds=0)
        assert out["run"]["hold"] and ("needs_you" in out) is not lives, out
        said = json.dumps(out["waiting" if lives else "steps"])
        assert ("Wait for that session's end" in json.dumps(out)) is lives and "FAIL it" in said and "CANCEL it" in said, out
        assert lives or out["steps"][0]["mine"] and out["steps"][0]["call"]["verb"] == "reassign", out["steps"]
    finally:
        _all_closed(reg)


def test_a_refused_pass_names_the_start_and_the_validation_a_party_can_ask(held):
    """The seam's PASS needs the observation nothing makes before Start. CONTROL: the base's words — «wait for its verdict»."""
    e = held(came=_delivered)
    out = TL.TOOLS["signal"](e, "root", "PASS", "user")
    assert not out.get("accepted") and "until Start (`start_project`" in out["error"] and "`validate_result(task_id=root)`" in out["error"]
    assert "wait for its verdict" not in out["error"], out["error"]
    TL.start_project(e, by="user")
    assert "wait for its verdict" in TL.TOOLS["signal"](e, "root", "PASS", "user")["error"]


def test_a_partys_own_validation_runs_under_the_hold_and_the_pass_over_it_lands(held, tmp_path):
    """What the refused PASS names before Start does it. CONTROL: a gate on what a party asks for — no verdict."""
    e = held(holder="user", came=lambda e: (_sends(e, "root", "ACCEPT", "user"), _sends(
        e, "root", "DELIVER", "user", **DELIVERED, _recorded=committed(tmp_path / "work"))))
    out = VAL.validate_result(e, "root", workdir=str(tmp_path / "work"), _llm=(llm := _Validator(e)))
    assert len(llm.calls) == 1 and (e.current_exec_verdict(TaskId("root")) or {}).get("verdict") == "PASS", out
    _sends(e, "root", "PASS", "user")
    assert e.graph.get_state(TaskId("root")).name == "DONE" and e.stops.paused()["hold"]


def test_what_a_party_runs_under_the_hold_is_not_called_stopping(held):
    """CONTROL: any work in flight read as a stop still letting it finish — «stopping»."""
    e = held(came=_delivered)
    with flight("validate_result", e, "root"):
        run = TL.run_state(e)
    assert (run["state"], run["hold"], len(run["working"])) == ("stopped", True, 1), run
    e.stops.pause("user", "lunch")
    with flight("validate_result", e, "root"):
        assert TL.run_state(e)["state"] == "stopping", "a person's own stop lets what runs finish, and says so"


# ── whom the hold lets go on ──────────────────────────────────────────────────────────────────────────────────────────

def test_the_holders_hook_and_his_leaving_still_name_the_move_he_owes(held):
    """CONTROL: the hold read as a stop, in either of the two — every restart releases every agent of a graph."""
    e = held()
    ask = lambda _: json.loads(json.dumps(TL.TOOLS["next_steps"](e, actor="engineering"), default=str))  # noqa: E731
    assert hold.decide({}, "old", ask=ask).get("decision") == "block"
    assert [s["task_id"] for _, _, s in M._owed_everywhere(e, "engineering")[0]] == ["root"]
    e.stops.pause("user", "lunch")
    assert hold.decide({}, "old", ask=ask) == {} and M._owed_everywhere(e, "engineering")[0] == []


class _Clock:
    """The wait's own seconds, spent by its sleep."""

    def __init__(self, monkeypatch, e):
        self.at = 0.0
        monkeypatch.setattr(e, "now", lambda: self.at)
        monkeypatch.setattr(TL.time, "sleep", lambda s: setattr(self, "at", self.at + max(s, 0.1)))


def _waits(monkeypatch, e, actor: str) -> dict:
    _Clock(monkeypatch, e)
    return TL.wait_for_the_customer(e, actor=actor, seconds=5)


def test_a_wait_on_a_person_goes_on_under_the_hold(held, monkeypatch):
    """The holder waits for the user's signature: nothing of the system's is owed. CONTROL: the hold read as a stop — the
    wait returns at once, and every wait of a development graph with it."""
    e = held(came=_delivered, validator=False)
    out = _waits(monkeypatch, e, "engineering")
    assert "needs_you" not in out and out["waited_seconds"] >= 5, out
    e.stops.pause("user", "lunch")
    assert _waits(monkeypatch, e, "engineering")["needs_you"] == "the run is stopped"


def _hands(e) -> None:
    agents = TL.default_agents()
    agents.register("ex", "llm-executor", workdir=agents.list()["old-val"]["workdir"], project="old")
    publish_the_workforce(e, agents.list())
    t = e.graph.get_task(TaskId("root"))
    e.graph.store_setting(perform_key(t.id), json.dumps({"hands": "ex", "on": consented_version(t)}))
    _sends(e, "root", "ACCEPT", "engineering")


def _executors(e) -> None:
    """A part a registered executor holds, under the holder's root."""
    agents = TL.default_agents()
    agents.register("old-ex", "llm-executor", workdir=agents.list()["old-val"]["workdir"], project="old")
    publish_the_workforce(e, agents.list())
    _sends(e, "root", "ACCEPT", "user")
    T.decompose(e, "root", [{"task_id": "root.b", "assignee": "old-ex", "covers": ["cg"], "spec": _contract("b")}],
                accepted_risks=REGISTER, agent="user")
    e.wait_idle()


@pytest.mark.parametrize("came, actor, node, then", [
    (_delivered, "user", "root", "OBSERVED BY ITSELF"), (_hands, "engineering", "root", "PERFORMED BY ex")],
    ids=["a validator's delivery", "work a session performs"])
def test_a_step_the_system_makes_by_itself_opens_with_the_start_it_waits_for_and_ends_the_wait(
        held, monkeypatch, came, actor, node, then):
    """CONTROL: the step unmarked — «`gfso wait` exits when its verdict is on the record», which no session writes."""
    e = held(came=came)
    s = _step(e, actor, node)
    assert s["waits_for_start"] and s["directive"].startswith(WAITS) and then in s["directive"], s["directive"]
    why = _waits(monkeypatch, e, actor)["needs_you"]
    assert "wait for Start" in why and "`start_project`" in why, why
    TL.start_project(e, by="user")
    s = _step(e, actor, node)
    assert "waits_for_start" not in s and s["directive"].startswith(then)


def test_a_party_the_system_moves_for_waits_too_and_its_offer_says_so(held, monkeypatch):
    """A part offered to a registered executor. CONTROL: only the reader's own steps marked — the customer of a graph
    machines hold waits for nobody."""
    e = held(came=_executors, holder="user")
    s = _step(e, "user", "root.b")
    assert s["state"] == "OFFERED" and not s["mine"] and s["waits_for_start"] and s["directive"].startswith(WAITS), s
    assert "wait for Start" in _waits(monkeypatch, e, "user")["needs_you"]
    TL.start_project(e, by="user")
    _sends(e, "root.b", "ACCEPT", "old-ex")
    assert not _step(e, "user", "root.b").get("waits_for_start")


def test_the_agents_text_of_the_frontier_carries_the_sentence(held):
    e = held()
    assert e.stops.held_until_start() in answer_text("next_steps", TL.TOOLS["next_steps"](e, actor="engineering"))


# ── the hold beside the other stops ───────────────────────────────────────────────────────────────────────────────────

def _stops(e=None) -> Stops:
    e = e or make_engine()
    e.stops.pause("system", HELD_AT_START, hold=True)
    return e.stops


@pytest.mark.parametrize("over, stands", [
    ({"by": "user", "why": "lunch"}, {"by": "user", "why": "lunch"}),
    ({"by": "system", "why": "its record cannot be read"}, {"by": "system", "why": "its record cannot be read"}),
    ({"by": "system", "why": "the account's limit", "until": 4e9}, {"why": HELD_AT_START, "hold": True}),
    ({"by": "system", "why": "Docker is down", "place": "p"}, {"why": HELD_AT_START, "hold": True})],
    ids=["a person's stop", "a stop only a person lifts", "the account's limit", "a place down"])
def test_a_stop_only_a_person_lifts_takes_the_hold_and_one_that_lifts_by_itself_does_not(over, stands):
    """CONTROL: the first stop kept whoever comes — the person's Stop swallowed; the limit taking it — lifted by itself."""
    s = _stops()
    s.pause(**over)
    rec = pause_record(s._graph)
    assert stands.items() <= rec.items() and not {"until", "place"} & set(rec), rec
    assert s.parties_rest() is not is_a_hold(rec)
    s.lift_the_system_stop(time.time() + 1e10)
    assert pause_record(s._graph) == rec


def test_moves_to_be_looked_at_take_the_hold_and_one_start_lifts_both(monkeypatch):
    s = _stops()
    monkeypatch.setattr("gfso.engine.stops.stop_said", lambda graph: STOPPED + "n1: DELIVER by ex: cut")
    s.stop_for_the_moves()
    rec = pause_record(s._graph)
    assert STOPPED in rec["why"] and not is_a_hold(rec) and s.parties_rest()
    assert s.resume("user") and s.paused() is None


def test_the_hold_is_told_once_on_the_feed():
    e = make_engine()
    said = []
    e.stops._emit = lambda kind, text: said.append(text)
    for _ in range(2):
        e.stops.pause("system", HELD_AT_START, hold=True)
    assert len(said) == 1 and "until Start" in said[0] and "STOPPED" not in said[0], said
