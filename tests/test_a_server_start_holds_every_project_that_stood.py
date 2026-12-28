"""A SERVER'S START HOLDS EVERY PROJECT THAT STOOD, WHATEVER IS IN IT, UNTIL ITS START (PROJECT_CLOCK.md case 16): the
system starts nothing there by itself. The author: «до Start старые проекты ничего не начинают». No question is asked of
its nodes, so every shape is dispatched under the hold here and none may start; the same dispatch after Start does.
Every model runner is a fake that counts."""
from __future__ import annotations

import functools
import itertools
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import psutil
import pytest
from fastapi.testclient import TestClient

import gfso.delegate as D
import gfso.issuer as I
import gfso.tools as T
import gfso.tools_llm as TL
from gfso import config, runtime
from gfso.adapters.storage.sqlite import SqliteStorage, peek_project
from gfso.api.server import create_app
from gfso.core.graph.model import CLOCK_BEAT_KEY, CLOCK_TICKER_KEY, consented_version, perform_key
from gfso.core.types import State, TaskId
from gfso.delegate import ROUNDS, _DISPATCHERS, Dispatcher
from gfso.engine.frontier import refuted_passes
from gfso.engine.stops import Stops
from gfso.engine.validation import HELD_AT_START, pause_record
from gfso.roster import default_agents, publish_the_workforce
from gfso.runtime import ProjectRegistry
from gfso.signin import stamp
from tests.support import REGISTER, a_repository, criterion, instrument_passes, make_engine, quiet, until
from tests.test_a_read_does_not_wake_a_project import _all_closed
from tests.test_one_clock_a_home import _ended, _process, _run

DELIVERED = {"result": "written, ran it: it holds", "self_validation": "PASS"}


@pytest.fixture
def home(monkeypatch, tmp_path):
    """The home of a server: its state, a repository its roles work in."""
    monkeypatch.setenv("GFSO_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("GFSO_PROJECT", raising=False)
    monkeypatch.delenv("GFSO_STORAGE", raising=False)
    (tmp_path / "data").mkdir()
    a_repository(tmp_path / "work")
    return tmp_path


def _engine(home, name: str):
    e = make_engine(storage=SqliteStorage(str(home / "data" / f"{name}.db")))
    e.project_name = name
    e.start()
    return e


def _role(home, name: str, kind: str, project: str) -> None:
    default_agents().register(name, kind, workdir=str(home / "work"), project=project)


def _contract(n: str) -> dict:
    return {"description": n, "criteria": [criterion("c" + n[-1], f"{n} holds")]}


def _sends(e, node: str, sig: str, who: str, **kw) -> None:
    out = T.signal(e, node, sig, who, **kw)
    e.wait_idle()
    assert out.get("accepted"), (e.project_name, node, sig, out)


def _leaves(e) -> None:
    """The process that ran `e` gone, its record left as it stood."""
    e.stop()
    e.graph._storage.close()


def _serves(monkeypatch) -> ProjectRegistry:
    """A server started over the home, its first clock pass not made yet."""
    monkeypatch.setenv(config.SERVES_ENV, "1")
    return ProjectRegistry()


#: (who holds the root, which node was delivered, a validator registered, one its issuer chose, worked in a chat), each
#: combination the engine takes: a root and a seam of another's have no choice of checker, a holder's own chat no seam in it
SHAPES = [(holder, shape, val, chosen, chat) for holder, shape, val, chosen, chat in itertools.product(
    ("user", "eng"), ("root", "part", "seam"), (False, True), (False, True), (False, True))
    if not (holder == "user" and (chat and shape != "seam" or chosen and shape == "root"))
    and not (holder == "eng" and shape == "seam" and (chat or chosen))]


def _left(home, name: str, shape: tuple, hands: bool) -> None:
    """Project `name` left with one delivered node of `shape`, performed by a session its holder's consent named (`hands`)
    or not."""
    holder, at, val, chosen, chat = shape
    _role(home, f"{name}-ex", "llm-executor", name)
    if val:
        _role(home, f"{name}-val", "llm-validator", name)
    e = _engine(home, name)
    publish_the_workforce(e, default_agents().list())
    for who in [holder] * (chat and holder != "user") + ["other"] * (chat and at == "seam"):
        e.performs_in_chat(who)
    T.create_task(e, "root", _contract("g"), assignee=holder, agent="user")
    e.wait_idle()
    node, who = "root", holder
    if at != "root":
        _sends(e, "root", "ACCEPT", holder)
        node, who = "root.b", holder if at == "part" else "other"
        T.decompose(e, "root", [{"task_id": node, "assignee": who, "covers": ["cg"], "spec": _contract("b")}],
                    accepted_risks=REGISTER, agent=holder)
        e.wait_idle()
    if chosen:
        e.set_checker(TaskId(node), "validator", e.graph.issuer_of(TaskId(node)), "")
    if hands:
        t = e.graph.get_task(TaskId(node))
        e.graph.store_setting(perform_key(t.id), json.dumps({"hands": f"{name}-ex", "on": consented_version(t)}))
    _sends(e, node, "ACCEPT", who)
    _sends(e, node, "DELIVER", who, **DELIVERED)
    _leaves(e)


def _dispatched(e, ran: list) -> None:
    """The dispatcher asked over `e` three times, every runner a fake: what it started, in `ran`."""
    runs = lambda kind: lambda en, t, *a, **k: ran.append((kind, str(t))) or {"status": "x"}  # noqa: E731
    d = Dispatcher(e, default_agents(), poll=30, runner=runs("exec"), validator_runner=runs("validate"),
                   consent_runner=runs("consent"), scope_runner=runs("scope"), scope_validator=runs("validate scope"))
    for _ in range(3):
        d.dispatch_once()
        assert until(lambda: quiet(d))
    d.stop()


@pytest.mark.parametrize("hands", [True, False], ids=["performed by a session", "worked with no session"])
def test_no_shape_a_project_stood_in_starts_a_session_before_its_start(home, monkeypatch, hands):
    """CONTROL, each red: the hold asked of who holds the nodes (the base's own predicate); the dispatcher's gates open, at
    its round and at a session's slot."""
    assert len(SHAPES) == 32
    for i, shape in enumerate(SHAPES):
        _left(home, f"p{i}", shape, hands)
    reg = _serves(monkeypatch)
    try:
        assert all(p["stopped"]["hold"] for p in reg.about([f"p{i}" for i in range(32)]).values()), "listed, none opened"
        reg.clocks.kept()
        held, started = [], []
        for i, shape in enumerate(SHAPES):
            e, ran = reg.engine(f"p{i}", create=False, wake=False), []
            _dispatched(e, ran)
            held += [shape] if not e.stops.paused() or ran else []
            e.start()
            e.stops.resume("user")
            _dispatched(e, ran)
            started += [shape] if ran else []
        assert held == [], f"not held, or started something under the hold: {held}"
        assert started, "after Start none of them starts anything: the dispatch above showed nothing"
    finally:
        _all_closed(reg)


def _served_validator(monkeypatch) -> list:
    """The deliveries the server's own dispatchers validate from now, no model called."""
    paid = []
    monkeypatch.setattr(D, "auto_validate", lambda en, t, *a, **k: (paid.append((en.project_name, str(t))), "recorded")[1])
    return paid


def _asked(e) -> None:
    """The dispatcher the server itself attached to `e`, asked once, what it began over."""
    d = _DISPATCHERS[id(e)]
    d.dispatch_once()
    assert until(lambda: quiet(d))


@pytest.mark.parametrize("at", ["root", "seam"])
@pytest.mark.parametrize("perform", ["p-ex", "chat"])
def test_the_servers_own_first_pass_and_the_first_act_after_it_pay_for_nothing(home, monkeypatch, at, perform):
    """A delivery its registered validator would read, its executor's ACCEPT a real one. CONTROL: the pass waking what it
    finds running, as the base's does — the chat shapes paid."""
    _role(home, "p-ex", "llm-executor", "p")
    _role(home, "p-val", "llm-validator", "p")
    e = _engine(home, "p")
    publish_the_workforce(e, default_agents().list())
    e.performs_in_chat("engineering")
    node = "root"
    T.create_task(e, "root", _contract("g"), assignee="engineering" if at == "root" else "user", agent="user")
    e.wait_idle()
    if at == "seam":
        _sends(e, "root", "ACCEPT", "user")
        node = "root.b"
        T.decompose(e, "root", [{"task_id": node, "assignee": "engineering", "covers": ["cg"], "spec": _contract("b")}],
                    accepted_risks=REGISTER, agent="user")
        e.wait_idle()
    assert TL.TOOLS["signal"](e, node, "ACCEPT", "engineering", perform=perform).get("accepted")
    e.wait_idle()
    _sends(e, node, "DELIVER", "engineering", **DELIVERED)
    _leaves(e)
    paid = _served_validator(monkeypatch)
    reg = _serves(monkeypatch)
    try:
        reg.clocks.kept()
        assert not reg.engine("p", wake=False).running, "the server's pass started a run"
        woken = reg.engine("p")                    # …a party's act
        _asked(woken)
        assert woken.running and paid == [], "a validation was paid for before Start"
        TL.start_project(woken, by="user")
        _asked(woken)
        assert paid == [("p", node)], "Start left the delivery unread"
    finally:
        _all_closed(reg)


@pytest.mark.parametrize("starts", [False, True])
def test_a_machine_issuers_open_question_waits_for_start(home, monkeypatch, starts):
    """A BLOCK put to a machine issuer. CONTROL: `starts` — the same dispatch after Start asks it."""
    for name, kind in (("m-ex", "llm-executor"), ("m-iss", "llm-executor"), ("m-val", "llm-validator")):
        _role(home, name, kind, "m")
    e = _engine(home, "m")
    publish_the_workforce(e, default_agents().list())
    T.create_task(e, "root", _contract("g"), assignee="m-ex", agent="m-iss")
    e.wait_idle()
    _sends(e, "root", "ACCEPT", "m-ex")
    _sends(e, "root", "BLOCK", "m-ex", external=True,
           reason="the work needs a licence file that only the customer holds and nobody handed over")
    _leaves(e)
    asked = []
    monkeypatch.setattr(I, "settle", lambda *a, **k: (asked.append(str(a[2])), {"status": "error"})[1])
    reg = _serves(monkeypatch)
    try:
        reg.clocks.kept()
        e = reg.engine("m")
        if starts:
            TL.start_project(e, by="user")
        _asked(e)
        assert bool(asked) is starts, asked
    finally:
        _all_closed(reg)


# ── the lifecycle: each case a server's start can meet, and what lifts its hold ───────────────────────────────────────

def _delivered(e) -> None:
    _sends(e, "root", "ACCEPT", "engineering")
    _sends(e, "root", "DELIVER", "engineering", **DELIVERED)


def _in_validation(e) -> None:
    """…its validation running when the server dies: what it had claimed is in memory alone."""
    _delivered(e)
    assert e.claims.begin_validation(TaskId("root"))


#: case → (what its node came to, what stopped it before, what of a stop stands after the server's start)
LIFECYCLE = {
    "the server died mid-validation": (_in_validation, None, {"by": "system", "hold": True}),
    "a clean stop, nothing delivered": (lambda e: _sends(e, "root", "ACCEPT", "engineering"), None, {"by": "system", "hold": True}),
    "a delivery waiting for its validator": (_delivered, None, {"by": "system", "hold": True}),
    "never started: issued, nothing worked": (lambda e: None, None, {"by": "system", "hold": True}),
    "the person stopped it": (_delivered, {"by": "user", "why": "lunch"}, {"by": "user", "why": "lunch"}),
    "the account's limit stopped it": (_delivered, {"by": "system", "why": "the account's limit", "until": 1.0},
                                       {"by": "system", "hold": True}),
    "its execution place was down": (_delivered, {"by": "system", "why": "Docker is down", "place": "http://m"},
                                     {"by": "system", "hold": True}),
    "the hold an earlier build wrote": (_delivered, {"by": "system", "why": HELD_AT_START}, {"by": "system", "why": HELD_AT_START}),
}


def _stood(home, name: str = "old", came=_delivered, stop: dict | None = None, holder: str = "engineering") -> None:
    """Project `name` left by the server before: its root held by `holder` — an agent in its chat, or the person —, its
    validator registered."""
    _role(home, f"{name}-val", "llm-validator", name)
    e = _engine(home, name)
    if holder != "user":
        e.performs_in_chat(holder)
    T.create_task(e, "root", _contract("g"), assignee=holder, agent="user")
    e.wait_idle()
    came(e)
    if stop:
        e.stops.pause(**stop)
    _leaves(e)


@pytest.mark.parametrize("case", LIFECYCLE)
def test_what_a_servers_start_leaves_and_what_lifts_it(home, monkeypatch, case):
    """What stood is held whatever it came to; a person's own stop stays his; a stop the system would lift by itself is
    taken by the hold and lifts no more by itself. A clock pass, a probe, a second start lift nothing; one Start does."""
    came, stop, stands = LIFECYCLE[case]
    _stood(home, "old", came, stop)
    monkeypatch.setattr(D, "answers", lambda place: None)          # …the place answers again
    paid = _served_validator(monkeypatch)
    reg = _serves(monkeypatch)
    try:
        assert reg.about(["old"])["old"]["stopped"]["by"] == stands["by"], "as listed before it is opened"
        reg.clocks.kept()
        e = reg.engine("old")
        first = pause_record(e.graph)
        assert stands.items() <= first.items() and not {"until", "place"} & set(first), first
        assert e.stops.parties_rest() is (stands["by"] != "system"), "his stop releases the parties, the hold none"
        e.stops.lift_the_system_stop(time.time())                  # …as each tick of its clock asks
        _asked(e)
        assert pause_record(e.graph) == first and paid == [], (pause_record(e.graph), paid)
        _all_closed(reg)
        e.graph._storage.close()
        reg = _serves(monkeypatch)                                 # …the server started again, new code or not
        reg.clocks.kept()
        e = reg.engine("old")
        _asked(e)
        assert pause_record(e.graph) == first and paid == [], "a second start made another stop, or started the work"
        TL.start_project(e, by="engineering")
        assert e.stops.paused() is None
        _asked(e)
        assert paid == [("old", "root")] * (e.graph.get_state(TaskId("root")) == State.VALIDATING), "the round did not start anew"
    finally:
        _all_closed(reg)


def _refuted(home, project: str = "old") -> None:
    """`project` left with every node ended and work the system owes in it: its goal passed by a machine issuer, then
    refuted by a later FAIL on the record, so its reopen is the system's (`frontier.reopen_is_the_systems`)."""
    ex, iss, val = (f"{project}-{r}" for r in ("ex", "iss", "val"))
    for name, kind in ((ex, "llm-executor"), (iss, "llm-executor"), (val, "llm-validator")):
        _role(home, name, kind, project)
    e = _engine(home, project)
    publish_the_workforce(e, default_agents().list())
    T.create_task(e, "root", _contract("g"), assignee=ex, agent=iss)
    e.wait_idle()
    _sends(e, "root", "ACCEPT", ex)
    _sends(e, "root", "DELIVER", ex, **DELIVERED)
    instrument_passes(e, TaskId("root"), validator=val)
    _sends(e, "root", "PASS", iss)
    e.record_exec_verdict(TaskId("root"), "FAIL", ["cg"], "reviewer")
    assert e.graph.get_state(TaskId("root")) == State.DONE and refuted_passes(e) == ["root"]
    _leaves(e)


@pytest.mark.parametrize("opens", ["the server", "a process beside it"])
def test_an_ended_project_whose_goal_is_refuted_is_reopened_only_after_its_start(home, monkeypatch, opens):
    """Its hold is on its file from the server's first pass, nobody opening it, so whoever opens it next reads it — a stdio
    `gfso mcp` too. CONTROL, each red: the hold written only where a node has not ended; the dispatcher's round asking no
    stop — the refuted PASS reopened."""
    _refuted(home)
    runs = lambda *a, **k: {"status": "x"}  # noqa: E731
    monkeypatch.setattr(Dispatcher, "__init__", functools.partialmethod(
        Dispatcher.__init__, runner=runs, validator_runner=runs, consent_runner=runs))
    regs = [_serves(monkeypatch)]
    try:
        regs[0].clocks.kept()
        assert peek_project(str(home / "data" / "old.db"))["stopped"]["hold"] and not regs[0]._engines
        if opens != "the server":
            monkeypatch.delenv(config.SERVES_ENV)
            regs.append(ProjectRegistry())
        e = regs[-1].engine("old")
        _asked(e)
        assert e.graph.get_state(TaskId("root")) == State.DONE, "the system reopened it before Start"
        assert TL.next_steps(e, actor="user")["reopen_by_system"] == ["root"], "what waits for Start is not named"
        TL.start_project(e, by="user")
        _asked(e)
        assert e.graph.get_state(TaskId("root")) != State.DONE, "Start left its reopen unmade: nothing was shown above"
    finally:
        for reg in regs:
            _all_closed(reg)


def test_a_server_that_answers_has_every_hold_on_file(home, monkeypatch):
    """A process beside opening a project the moment the server is up reads its hold there: written before the port
    answers, no pass of its clock made. A second start over holds already there leaves nothing undecided. CONTROL: the
    holds left to the clock's first pass — the process beside pays."""
    _stood(home)
    _refuted(home, "ended")
    paid = _served_validator(monkeypatch)
    for _ in range(2):
        reg = _serves(monkeypatch)
        monkeypatch.setattr(reg.clocks, "keeping", threading.Event)
        with TestClient(create_app(reg.engine(wake=False), registry=reg)):
            monkeypatch.delenv(config.SERVES_ENV)
            beside = ProjectRegistry()
            try:
                assert not {"old", "ended"} & set(reg.held.names), "undecided at a server that is up"
                for name in ("old", "ended"):
                    e = beside.engine(name)
                    assert (pause_record(e.graph) or {}).get("hold"), f"{name}: no hold on file"
                    _asked(e)
                assert paid == [] and e.graph.get_state(TaskId("root")) == State.DONE
            finally:
                _all_closed(beside)
                _all_closed(reg)
        for e in (*beside._engines.values(), *reg._engines.values()):
            e.graph._storage.close()
        for e in beside._engines.values():        # …its process gone, its ticks with it
            peek = SqliteStorage(str(home / "data" / f"{e.project_name}.db"))
            peek.store_setting(CLOCK_TICKER_KEY, "")
            peek.close()


def test_a_start_over_holds_already_on_file_opens_none_of_them(home, monkeypatch):
    """One started since is held anew. CONTROL: every file opened again to write what it holds — a start's wait grows with
    the home's old projects."""
    for name in ("old", "worked"):
        _stood(home, name)
    opened, build = [], runtime.build_engine_from_env
    monkeypatch.setattr(runtime, "build_engine_from_env", lambda **k: opened.append(k["project"]) or build(**k))
    for expected in ({"old", "worked"}, {"worked"}):
        opened.clear()
        reg = _serves(monkeypatch)
        try:
            reg.hold_what_stood()
            assert set(opened) == expected and not {"old", "worked"} & set(reg.held.names)
            assert all(p["stopped"]["hold"] for p in reg.about(["old", "worked"]).values())
            TL.start_project(reg.engine("worked"), by="user")
        finally:
            _all_closed(reg)


def test_a_start_is_asked_for_after_each_restart_and_never_of_a_project_made_since(home, monkeypatch):
    _stood(home)
    reg = _serves(monkeypatch)
    try:
        TL.start_project(reg.engine("old"), by="user")             # …before the server's first pass
        reg.clocks.kept()
        assert reg.engine("old").stops.paused() is None, "the pass held what a person had started"
        assert reg.engine("made").stops.paused() is None
        _all_closed(reg)
        reg = _serves(monkeypatch)
        reg.clocks.kept()
        assert all(reg.engine(n, wake=False).stops.paused()["hold"] for n in ("old", "made")), "a new start, a new hold"
    finally:
        _all_closed(reg)


# ── a process beside the server ───────────────────────────────────────────────────────────────────────────────────────

#: a process that opens the project, makes no move and is gone: `gfso run` typed while the server boots
PASSED_BY = "from gfso.runtime import build_engine_from_env\nbuild_engine_from_env(project='old').stop()"


def test_a_process_that_opened_it_since_the_start_and_is_gone_proves_no_run(home, monkeypatch):
    """CONTROL: its tick after the server's start read as somebody running the project — not held, and the next act pays."""
    _stood(home)
    paid = _served_validator(monkeypatch)
    reg = _serves(monkeypatch)
    try:
        subprocess.run([sys.executable, "-c", f"import os\nos.environ.pop({config.SERVES_ENV!r}, None)\n{PASSED_BY}"],
                       cwd=Path(__file__).parent.parent, check=True, timeout=120)
        reg.clocks.kept()
        e = reg.engine("old")
        assert e.stops.paused()["hold"]
        _asked(e)
        assert paid == []
    finally:
        _all_closed(reg)


def test_a_project_a_live_process_ticks_is_not_held_until_that_run_ends(home, monkeypatch):
    """A page's read while it runs decides nothing either. CONTROL: the read deciding — the run gone unseen by a pass, the
    project is never held."""
    _stood(home)
    reg = _serves(monkeypatch)
    run = _process(_run("old"))
    try:
        e = reg.engine("old", wake=False)
        assert pause_record(e.graph) is None, "a live run beside was stopped through the shared file"
        reg.clocks.kept()
        assert e.stops.paused() is None
        _ended(run)
        reg.clocks.kept()
        assert e.stops.paused()["hold"], "the run beside ended and nobody runs it"
    finally:
        _ended(run) if run.poll() is None else None
        _all_closed(reg)


@pytest.mark.parametrize("seen", [False, True], ids=["before the first pass", "after a pass saw the run"])
@pytest.mark.parametrize("starts", [False, True], ids=["no Start", "Start given meanwhile"])
def test_an_act_beside_a_live_run_starts_nothing_of_the_systems_and_it_is_held_once_that_run_ends(home, monkeypatch, seen, starts):
    """The act lands and its run is not stopped through the shared file; the server's own dispatcher waits. CONTROL, each
    red: an act beside a live run read as the project's decision — a validation paid for, and no hold ever after; the
    project's standing dropped while that run lasts; `starts` — a Start given meanwhile is one, and no hold comes over it."""
    _stood(home)
    paid = _served_validator(monkeypatch)
    reg = _serves(monkeypatch)
    run = _process(_run("old"))
    try:
        if seen:
            reg.clocks.kept()
        e = reg.engine("old")
        _asked(e)
        assert e.running and pause_record(e.graph) is None and paid == []
        assert not _DISPATCHERS[id(e)]._rested, "the containers of the live run were ended as a stopped project's"
        if starts:
            TL.start_project(e, by="user")
        _ended(run)
        _asked(reg.engine("old"))                    # …an act before the pass that finds the run gone
        reg.clocks.kept()
        _asked(e)
        assert bool(e.stops.paused()) is not starts and paid == [("old", "root")] * starts
        TL.start_project(e, by="user")
        _asked(e)
        assert e.stops.paused() is None and paid == [("old", "root")]
    finally:
        _ended(run) if run.poll() is None else None
        _all_closed(reg)


def test_a_project_run_beside_the_server_reads_as_that_run_leaves_it_from_the_servers_first_answer(home, monkeypatch):
    """«Held, nobody running it» is said of no project somebody runs, no pass of the clock made. CONTROL: the time it stands
    since left on its name — read held till the first pass."""
    _stood(home)
    run = _process(_run("old"))
    reg = _serves(monkeypatch)
    try:
        reg.hold_what_stood()
        assert reg.about(["old"])["old"]["stopped"] is None
        assert TL.run_state(reg.engine("old", wake=False))["state"] == "running"
        _asked(reg.engine("old"))
        _ended(run)
        reg.clocks.kept()
        assert TL.run_state(reg.engine("old"))["hold"], "it stood no more once that run ended"
    finally:
        _ended(run) if run.poll() is None else None
        _all_closed(reg)


def _performed(e) -> None:
    _role(config.data_dir().parent, "old-ex", "llm-executor", "old")
    config.set_local_agents(True, "user")          # …the process beside works on this host
    publish_the_workforce(e, default_agents().list())
    assert TL.TOOLS["signal"](e, "root", "ACCEPT", "engineering", perform="old-ex").get("accepted")
    e.wait_idle()


#: a process beside whose own dispatcher has a round of `old` under way
AT_WORK = """
import threading, time
from gfso.delegate import Dispatcher
from gfso.roster import default_agents
from gfso.runtime import build_engine_from_env
began = threading.Event()
works = lambda *a, **k: (began.set(), time.sleep(300))
d = Dispatcher(build_engine_from_env(project="old"), default_agents(), runner=works, validator_runner=works)
d.dispatch_once()
assert began.wait(60)"""


@pytest.mark.parametrize("came, round_", [(_performed, "exec"), (_delivered, "validate")], ids=["a session", "a validation"])
def test_a_start_beside_a_live_run_puts_no_second_session_on_the_node_that_run_works(home, monkeypatch, came, round_):
    """The Start counts: nothing is held, and once that run is gone the server works the node. CONTROL, each red: the
    round claimed whoever has it (`_claim`, `_slot`); a dead process's round standing — never started again."""
    _stood(home, came=came)
    ran = []
    runs = lambda kind: lambda en, t, *a, **k: ran.append((kind, str(t))) or {"status": "x"}  # noqa: E731
    run = _process(AT_WORK)
    monkeypatch.setattr(Dispatcher, "__init__", functools.partialmethod(
        Dispatcher.__init__, runner=runs("exec"), validator_runner=runs("validate")))
    reg = _serves(monkeypatch)
    try:
        e = reg.engine("old")
        TL.start_project(e, by="user")
        _asked(e)
        assert ran == [] and e.stops.paused() is None, "a second session on the node a live run works"
        _ended(run)
        _asked(e)
        assert set(ran) == {(round_, "root")} and e.stops.paused() is None      # …unmoved, a session has its one retry
    finally:
        _ended(run) if run.poll() is None else None
        _all_closed(reg)


def test_a_round_a_live_run_took_while_ours_waited_for_its_slot_does_not_start(home):
    """Claimed before the run beside put it on the record: its slot refuses it and the claim is freed, not taken again while
    that run lives, on no version of the node. CONTROL, each red: the slot's own question dropped; the claim's — asked
    again at once, a loop."""
    e = _engine(home, "old")
    d = Dispatcher(e, default_agents(), poll=30)
    try:
        assert d._claim("root#0#0#0")
        e.graph.store_setting(ROUNDS, json.dumps({"root#0#0#1": stamp(psutil.Process().parent())}))
        with d._slot(d._cap.opening, "root#0#0#0") as starts:
            assert not starts
        assert not d._claim("root#0#0#0") and d._claim("root.a#0#0#0"), "asked of its own node alone"
    finally:
        d.stop()
        _leaves(e)


def test_a_beat_of_the_servers_own_on_a_record_that_names_no_ticker_starts_nothing(home, monkeypatch):
    """A record from before tickers were named, its hold's write failing after its beat was kept: a beat nobody is named on
    is no run beside, so the next pass holds it. CONTROL: the beat read as a ticker nobody is named on (`runtime._tickers`) —
    not held while it was fresh."""
    _stood(home)
    s = SqliteStorage(str(home / "data" / "old.db"))
    s.store_setting(CLOCK_TICKER_KEY, "")
    s.close()
    paid = _served_validator(monkeypatch)
    reg, pause = _serves(monkeypatch), Stops.pause
    monkeypatch.setattr(Stops, "pause", lambda *a, **k: (_ for _ in ()).throw(OSError("locked")))
    try:
        reg.clocks.kept()
        monkeypatch.setattr(Stops, "pause", pause)
        e = reg.engine("old", wake=False)
        assert e.graph.setting(CLOCK_BEAT_KEY) and reg.tickers("old") == [], "no nameless beat on the record: nothing shown"
        reg.clocks.kept()
        assert (pause_record(e.graph) or {}).get("hold"), "a beat nobody is named on read as a run beside"
        _asked(reg.engine("old"))
        assert paid == []
    finally:
        _all_closed(reg)


def test_a_run_seen_by_a_read_alone_and_gone_before_the_pass_leaves_it_held(home, monkeypatch):
    _stood(home)
    reg = _serves(monkeypatch)
    run = _process(_run("old"))
    try:
        reg.engine("old", wake=False)
        _ended(run)
        reg.clocks.kept()
        assert reg.engine("old", wake=False).stops.paused()["hold"]
    finally:
        _ended(run) if run.poll() is None else None
        _all_closed(reg)


# ── a hold that cannot be written ─────────────────────────────────────────────────────────────────────────────────────

def test_a_hold_that_cannot_be_written_starts_nothing_and_is_written_once_it_can(home, monkeypatch):
    """A read is answered, held; an act is refused with the cause; the next pass that can writes it. CONTROL, each red: the
    failure swallowed at the act — it runs; a later pass deciding nothing — never written; the read raising."""
    _stood(home)
    paid = _served_validator(monkeypatch)
    reg, pause = _serves(monkeypatch), Stops.pause

    def locked(*a, **k):
        raise OSError("database is locked")
    monkeypatch.setattr(Stops, "pause", locked)
    try:
        for _ in range(2):
            reg.clocks.kept()
        e = reg.engine("old", wake=False)
        assert pause_record(e.graph) is None and TL.run_state(e)["hold"], "a read says it is held"
        assert reg.about(["old"])["old"]["stopped"]["hold"]
        for _ in range(2):
            with pytest.raises(OSError, match="locked"):
                reg.engine("old")
            assert not e.running
        monkeypatch.setattr(Stops, "pause", pause)
        reg.clocks.kept()
        assert pause_record(e.graph)["hold"], "the write possible again, no pass made it"
        _asked(reg.engine("old"))
        assert paid == []
    finally:
        _all_closed(reg)


def test_one_record_that_cannot_be_written_leaves_the_others_held(home, monkeypatch):
    for name in ("a", "b", "c"):
        _stood(home, name)
    reg, pause = _serves(monkeypatch), Stops.pause
    monkeypatch.setattr(Stops, "pause", lambda self, *a, **k: (
        pause(self, *a, **k) if self is not getattr(reg._engines.get("b"), "stops", None) else (_ for _ in ()).throw(OSError("locked"))))
    try:
        reg.engine("b", wake=False)
        reg.clocks.kept()
        assert all(pause_record(reg.engine(n, wake=False).graph) for n in ("a", "c"))
        assert pause_record(reg.engine("b", wake=False).graph) is None
    finally:
        _all_closed(reg)


def test_a_pass_never_holds_over_the_start_an_act_makes_meanwhile(home, monkeypatch):
    """The clock's pass writing a project's hold just as a party's Start is taken: one decision at a time, and the Start
    stands. CONTROL: the two unserialised — the pass's hold lands after the Start."""
    _stood(home)
    reg, pause = _serves(monkeypatch), Stops.pause
    e, inside, waits = reg.engine("old", wake=False), threading.Event(), threading.Event()

    class Deciding:
        """The registry's own lock, saying when the act waits at it."""

        def __init__(self, lock):
            self.lock = lock

        def __enter__(self):
            if threading.current_thread() is act:
                waits.set()
            return self.lock.__enter__()

        def __exit__(self, *a):
            return self.lock.__exit__(*a)

    def slow(self, *a, **k):
        if threading.current_thread() is a_pass:
            inside.set()
            assert until(lambda: waits.is_set() or act.ident and not act.is_alive())       # …at the lock, or past its Start
        return pause(self, *a, **k)
    monkeypatch.setattr(reg.held, "_deciding", Deciding(reg.held._deciding))
    monkeypatch.setattr(Stops, "pause", slow)
    a_pass = threading.Thread(target=reg.held.decided, args=("old", e))
    act = threading.Thread(target=lambda: TL.start_project(reg.engine("old"), by="user"))
    try:
        a_pass.start()
        assert inside.wait(60)
        act.start()
        a_pass.join()
        act.join()
        assert e.running and e.stops.paused() is None, "held again over the person's Start"
    finally:
        _all_closed(reg)
