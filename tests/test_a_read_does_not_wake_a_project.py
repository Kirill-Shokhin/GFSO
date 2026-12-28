"""A read of a project is no signal and no act (§11.1: only signals and protocol acts are appended), and its reader is no
party the clock bounds a wait of (§12.2): reading a project opens its record and starts nothing of its run — no event loop,
no clock, no dispatcher — so a stopped project stays stopped through any page view, and the first act starts what it
needs. Measured: `GET …?project=<name>` on the server started that project's engine (the author's ask).

The clock is no reader's either (§12.2: a system mechanism bounds each wait; Inv-5: every one but IDLE ends): the server
starts it at its own start in every project whose bound can fire with nobody acting — any stop or none on the wall's
clock, a stop the system lifts by itself, its probes handed —, and not where a stop only a person's Start lifts holds
machine time, that Start being an act; where a crash left an ASSIGN unfinished, to finish it; and, on its own clock
after, wherever a process beside it wrote such a wait. Before, a page view happened to start it."""
import json
import os
import time
from datetime import datetime, timedelta

import anyio
import psutil
import pytest
from fastapi.testclient import TestClient

from gfso import delegate as D, roster, runtime as R
from gfso import tools as T
from gfso import tools_llm as TL
from gfso.api.server import create_app
from gfso.config import CALLER, SERVES_ENV, STANDING, SYSTEM, data_dir
from gfso.adapters.llm import credentials
from gfso.adapters.records import let_the_clock_go
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.api import server as S
from gfso.core.types import State, SystemClock, TaskId
from gfso.delegate import _DISPATCHERS
from gfso.engine import Engine
from gfso.mcp.server import _bind, create_server
from gfso.mcp import stdio
from mcp.shared.memory import create_connected_server_and_client_session
from gfso.roster import default_agents
from gfso.core.graph.model import time_holds
from gfso.engine.validation import pause_record
from gfso.signin import stamp
from gfso.runtime import HELD_AT_START, ProjectRegistry
from tests.support import TickedClock, carried_by_the_system, criterion, make_engine, reached, until

#: every read the page makes of a project, and the doors beside them (`gfso/web`)
READS = ["/api/graph", "/api/tasks", "/api/tasks/t1", "/api/tasks/t1/verdict", "/api/tasks/t1/verdicts",
         "/api/tasks/t1/actions", "/api/tasks/t1/projection", "/api/tasks/t1/critique", "/api/tasks/t1/solver",
         "/api/metrics", "/api/runtime", "/api/usage", "/api/pipeline", "/api/audit", "/api/check_map",
         "/api/records_say", "/api/plan", "/api/holes", "/api/steps", "/api/whoami", "/api/projects",
         "/api/agents"]
#: a person's own stop, which only his Start lifts
BY_HIM = {"by": "x", "why": "lunch"}
#: the projects whose run goes on by itself from the server's start (`server`)
SELF = ["ac", "o", "p", "pl", "q", "s"]
#: …and the reads the page asks of the verb door
READ_VERBS = ["next_steps", "tech_reports", "get_graph", "get_task"]


def _left(monkeypatch, tmp_path, name: str, stop: dict | None = None, overdue: bool = False, to: str | None = "x",
          mode: str | None = None, orphan: bool = False, checked: bool = False) -> None:
    """Project `name` with a node `t1` offered `to` (none where None), issued by the person, as an earlier server left
    it: stopped as `stop` says (`Stops.pause`'s arguments), its deadline passed where `overdue`, under `mode`; left IDLE
    where `orphan`, as a crash between its creation and its landing leaves it (`Engine._recover_orphans`); its issuer
    having appointed the validator to check `t1` where `checked`."""
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("GFSO_DB_PATH", str(tmp_path / "gfso_default.db"))
    monkeypatch.delenv("GFSO_STORAGE", raising=False)     # a project's record on disk, as the server keeps it
    monkeypatch.delenv("GFSO_PROJECT", raising=False)
    e = ProjectRegistry().engine(name)
    if mode:            # …an earlier build's record, which decides nothing
        e.graph.store_setting("mode", json.dumps({"mode": mode, **({"perform": "in_chat"} if mode == "solo" else {})}))
    if to:
        T.create_task(e, "t1", {"description": "t1", "criteria": [criterion("a", "A")]}, to)
        if mode == "auto":   # …the person hands its acceptance to the system party (machine time); no record does
            e.hand_the_goal(TaskId("t1"), SYSTEM, "user")
        assert e.graph.get_state(TaskId("t1")).name == "OFFERED"
        if checked:
            assert not TL.set_checker(e, "t1", "validator", agent="user").get("error")
    if overdue or orphan:
        t = e.graph.get_task(TaskId("t1"))
        t.deadline = datetime.now() - timedelta(hours=1) if overdue else t.deadline
        t.state = State.IDLE if orphan else t.state
        e.graph.save_task(t)
    if stop:
        e.stops.pause(**stop)
    _closed(e)
    e.graph._storage.close()


def _beside(path):
    """An engine over the record at `path` as a process beside this one runs it: ticked under the name of one that lives."""
    e = make_engine(storage=SqliteStorage(str(path)), clock=SystemClock())
    e.process = stamp(psutil.Process(os.getppid()))
    return e


def _counted(monkeypatch) -> tuple:
    """(the engines started, the dispatchers started), by project, from now — a dispatcher by whatever path attaches it
    (`ensure_dispatcher`, also reached through `roster.staffed`)."""
    started, dispatched = [], []
    start = Engine.start
    monkeypatch.setattr(Engine, "start", lambda self: (started.append(self.project_name), start(self))[1])
    ensure = D.ensure_dispatcher

    def counted(eng, *a, **kw):
        if id(eng) not in _DISPATCHERS:
            dispatched.append(eng.project_name)
        return ensure(eng, *a, **kw)
    monkeypatch.setattr(D, "ensure_dispatcher", counted)
    monkeypatch.setattr(R, "ensure_dispatcher", counted)
    monkeypatch.setattr(roster, "_ATTACH", [counted])
    return started, dispatched


@pytest.fixture
def stopped(monkeypatch, tmp_path):
    """(a client of a server just started, its registry, the engines and dispatchers it starts from now) over a
    project `p` its person stopped, left by an earlier server."""
    _left(monkeypatch, tmp_path, "p", stop=BY_HIM)
    reg = ProjectRegistry()
    client = TestClient(create_app(reg.engine(), registry=reg))
    yield (client, reg, *_counted(monkeypatch))
    for x in list(reg._engines.values()):
        _closed(x)


def _closed(e) -> None:
    """`e` stopped with its dispatcher, if one runs."""
    if d := _DISPATCHERS.pop(id(e), None):
        d.stop()
    e.stop()


def test_every_read_of_a_stopped_project_leaves_it_stopped_and_starts_nothing(stopped):
    client, reg, started, dispatched = stopped
    for path in READS:
        assert client.get(path, params={"project": "p"}).status_code < 500, path
    assert client.post("/api/verdicts", params={"project": "p"}, json=["t1"]).status_code == 200
    for verb in READ_VERBS:
        assert client.post(f"/api/run/{verb}", params={"project": "p"},
                           json={"task_id": "t1"} if verb == "get_task" else {}).status_code < 500, verb
    with client.websocket_connect("/ws/events?project=p"):
        pass
    assert client.get("/api/graph", params={"project": "p"}).json()["nodes"], "the read did not read the project"
    assert (started, dispatched) == ([], []), "a read started the project's run"
    assert not reg.engine("p", wake=False).running
    assert reg.engine("p", wake=False).stops.paused()["by"] == "x", "a read lifted the person's stop"


def test_the_first_act_starts_the_project_it_reads(stopped):
    client, reg, started, dispatched = stopped
    assert client.get("/api/graph", params={"project": "p"}).status_code == 200
    out = client.post("/api/run/signal", params={"project": "p"},
                      json={"task_id": "t1", "signal": "ACCEPT", "source": "x"}).json()
    assert out.get("accepted") is not False, out
    assert (started, dispatched) == (["p"], ["p"]), "the act did not start the project, once"
    e = reg.engine("p", wake=False)
    assert e.running and e.stops.paused()["by"] == "x", "the act lifted the person's stop"


def test_a_read_verb_through_the_agent_door_starts_nothing(stopped):
    _, reg, started, dispatched = stopped

    async def served(w, *a, **kw):
        token = CALLER.set(STANDING)
        try:
            return await w(*a, **kw)
        finally:
            CALLER.reset(token)
    assert anyio.run(lambda: served(_bind(reg, T.get_graph), project="p"))["nodes_total"]   # …the overview, read
    assert anyio.run(lambda: served(_bind(reg, T.get_task), "t1", project="p"))["id"] == "t1"

    async def logged_in():
        async with create_connected_server_and_client_session(create_server(reg)._mcp_server) as c:
            return (await c.call_tool("act_as", {"name": "user", "project": "p"})).isError
    assert not anyio.run(logged_in), "the log-in was refused"
    assert (started, dispatched) == ([], []), "a read or the log-in on the agent door started the project's run"


def _fired(e) -> bool:
    """`e`'s overdue `t1` lapsed on a tick of its clock: a TIMEOUT on the log, ESCALATED."""
    return reached(e, "t1", "ESCALATED") and any(x.signal.name == "TIMEOUT" for x in e.audit_log("t1") if not x.rejected)


@pytest.fixture
def server(monkeypatch, tmp_path):
    """A server's start over what an earlier one left, by project: (its registry, the engines and dispatchers it started)
    — every engine's clock ticked by hand."""
    monkeypatch.setenv("GFSO_HOME", str(tmp_path / "home"))
    _left(monkeypatch, tmp_path, "q", overdue=True)                       # no stop
    _left(monkeypatch, tmp_path, "p", stop=BY_HIM, overdue=True)          # his stop, on the wall: a person shares it
    _left(monkeypatch, tmp_path, "s", stop={"by": "system", "why": "the account's limit", "until": 1.0})
    _left(monkeypatch, tmp_path, "m", to="bob", overdue=True, mode="auto")  # machine time, held at the start
    _left(monkeypatch, tmp_path, "i", to=None)                            # no wait: nothing to bound
    _left(monkeypatch, tmp_path, "o", orphan=True)                        # an ASSIGN a crash left unfinished
    _left(monkeypatch, tmp_path, "pl", stop={"by": "system", "why": "its model server is down", "place": "http://m"})
    _left(monkeypatch, tmp_path, "ac", stop={"by": "system", "why": "the account refused", "until": 4e9, "account": "old"})
    default_agents().register("bob", "llm-executor", workdir=str(tmp_path))
    monkeypatch.setattr(D, "answers", lambda place: None)                # …the model server answers again
    monkeypatch.setattr(credentials, "stamp", lambda: "new")             # …a credential was set
    monkeypatch.setattr("gfso.engine.SystemClock", TickedClock)
    monkeypatch.setenv(SERVES_ENV, "1")
    started, dispatched = _counted(monkeypatch)
    reg = ProjectRegistry()
    assert not reg._engines, "the registry opened a project before the server serves"
    reg.clocks.kept()                   # …the server's first pass, soon after it serves (`Clocks.keeping`)
    yield reg, started, dispatched
    _all_closed(reg)


def test_the_clock_of_every_wait_that_can_fire_runs_from_the_servers_start(server):
    """No page open, no call made: an overdue wait lapses on the clock — under a person's stop too where he shares the
    clock, the deadline never suspended (§12.2) —, a stop the system lifts runs the clock that lifts it, and none of it
    starts a dispatcher. Where the stop only his Start lifts holds machine time, nothing can fire before that act."""
    reg, started, dispatched = server
    assert sorted(reg.clocks.armed) == SELF, "the server's clock bounds a project it should not, or not one it should"
    assert (started, dispatched) == ([], []), "the server's clock started a run: a thread per project"
    assert reg._engines["m"].stops.held_for_a_person(), "machine time, held until the person's Start"
    assert "i" not in reg._engines, "a project with no wait opened at the start"
    assert _fired(reg._engines["q"]), "the overdue wait did not lapse on its clock"
    assert _fired(reg._engines["p"]), "his stop suspended a deadline he shares"
    assert reg._engines["p"].stops.paused()["by"] == "x", "the clock lifted his stop"


def test_a_stop_the_system_lifts_lifts_on_the_homes_clock_with_its_probes(server, monkeypatch, request):
    """The place answering again and a credential set lift their stops on the clock's tick, though no dispatcher runs
    there to hand the stop its probes (`probes_handed`) — at a server only until its start's hold takes them, so read
    here on the clock a process keeps with no server up."""
    _all_closed(server[0])
    for name in ("pl", "ac", "s"):
        e = make_engine(storage=SqliteStorage(str(data_dir() / f"{name}.db")))
        assert e.stops.paused()["hold"], f"{name}: the hold did not take the stop"
        e.stops.resume("user")
        e.stops.pause("system", "down", **{"pl": {"place": "http://m"}, "ac": {"until": 4e9, "account": "old"}, "s": {"until": 1.0}}[name])
        e.graph._storage.close()
    monkeypatch.delenv(SERVES_ENV)
    reg = ProjectRegistry()
    request.addfinalizer(lambda: (_all_closed(reg), let_the_clock_go(data_dir())))
    for name in ("pl", "ac", "s"):        # …each a second away (`Engine.bound_left`)
        assert until(lambda: (reg.clocks.kept(), reg._engines[name].stops.paused() is None)[1]), \
            f"{name}: the stop did not lift by itself"


def test_an_assign_a_crash_left_unfinished_is_finished_at_the_servers_start(server):
    """A root IDLE with its packet has no parent whose clock surfaces it (Inv-5 exempts IDLE): the start finishes it."""
    assert reached(server[0]._engines["o"], "t1", "OFFERED"), "the crash orphan stayed IDLE"


def test_a_roster_changed_elsewhere_moves_no_held_project_off_machine_time(server, tmp_path):
    """The frame a project runs on is its own published workforce's (`time_holds` over `graph.roster`): a role
    registered or dropped for another project republishes no other, so a project held on machine time stays held,
    its clock unstarted, until an act in it."""
    reg, started, _ = server
    default_agents().register("carol", "llm-executor", workdir=str(tmp_path), project="q")
    default_agents().unregister("bob")
    client = TestClient(create_app(reg.engine(wake=False), registry=reg))
    reg.clocks.kept()
    assert time_holds(reg._engines["m"].graph) and "m" not in reg.clocks.armed, "another project's roster moved its frame"


def test_a_read_after_the_servers_start_starts_nothing_more(server):
    reg, started, dispatched = server
    client = TestClient(create_app(reg.engine(wake=False), registry=reg))
    for name in ("m", "q"):
        assert client.get("/api/graph", params={"project": name}).json()["nodes"], name
    assert client.get("/api/graph", params={"project": "i"}).status_code == 200
    assert (started, dispatched) == ([], []) and sorted(reg.clocks.armed) == SELF, "a read started a project's run"


def test_a_wait_written_beside_the_server_gets_its_clock_with_no_read(monkeypatch, tmp_path):
    """A stdio `gfso mcp` beside the server writes an overdue wait into a project the server opened only to read, and
    exits: the server's own clock picks it up (`Clocks.kept` on `Clocks.keeping`) — no read, no act."""
    _left(monkeypatch, tmp_path, "w", to=None)
    monkeypatch.setattr("gfso.engine.SystemClock", TickedClock)
    monkeypatch.setattr(R, "CLOCK_PASS_S", 0.05)
    monkeypatch.setattr(R, "CLOCK_FIRST_S", 0.0)
    monkeypatch.setenv(SERVES_ENV, "1")
    started, dispatched = _counted(monkeypatch)
    reg = ProjectRegistry()
    with TestClient(create_app(reg.engine(wake=False), registry=reg)) as client:
        assert client.get("/api/graph", params={"project": "w"}).status_code == 200
        beside = make_engine(storage=SqliteStorage(str(tmp_path / "w.db")), clock=SystemClock())
        beside.start()
        T.create_task(beside, "t1", {"description": "t1", "criteria": [criterion("a", "A")]}, "x")
        beside.wait_idle()
        t = beside.graph.get_task(TaskId("t1"))
        t.deadline = datetime.now() - timedelta(hours=1)
        beside.graph.save_task(t)
        beside.stop()
        beside.graph._storage.close()
        try:
            assert until(lambda: "w" in reg._engines and _fired(reg._engines["w"])), \
                "the wait written beside the server did not lapse on the server's clock"
            assert (started, dispatched) == ([None], []), "a run was started for it"
        finally:
            _all_closed(reg)


def test_a_machine_time_wait_a_process_gone_wrote_beside_the_server_is_held_and_not_clocked(monkeypatch, tmp_path):
    """A stdio `gfso mcp` beside the server runs an AUTO project the server holds no engine of, its node on a registered
    executor — machine time, which only a run spends — and exits: the server's clock does not spend it with nobody
    running the work, and holds the project as one that stood: nobody runs it now."""
    monkeypatch.setenv("GFSO_HOME", str(tmp_path / "home"))
    _left(monkeypatch, tmp_path, "a", to=None)
    default_agents().register("bob", "llm-executor", workdir=str(tmp_path))
    monkeypatch.setattr("gfso.engine.SystemClock", TickedClock)
    monkeypatch.setenv(SERVES_ENV, "1")
    reg = ProjectRegistry()
    assert "a" not in reg._engines
    beside = make_engine(storage=SqliteStorage(str(tmp_path / "a.db")), clock=SystemClock())
    beside.start()
    # …the system accepts it for the person, every wait a machine's
    T.create_task(beside, "t1", {"description": "t1", "criteria": [criterion("a", "A")]}, "bob")
    beside.hand_the_goal(TaskId("t1"), SYSTEM, "user")
    beside.wait_idle()
    t = beside.graph.get_task(TaskId("t1"))
    t.deadline = datetime.now() - timedelta(hours=1)
    beside.graph.save_task(t)
    carried_by_the_system(beside)
    beside.stop()
    beside.graph._storage.close()
    started, dispatched = _counted(monkeypatch)
    try:
        a = reg.engine("a", wake=False)         # …the page reads it before the clock's next pass
        reg.clocks.kept()
        assert time_holds(a.graph), "the probe's project is not on machine time"
        assert (started, dispatched, reg.clocks.armed) == ([], [], {}), "the clock ran a machine-time project nobody runs"
        assert a.stops.paused()["hold"], "a process that is gone read as one running the project"
    finally:
        _all_closed(reg)


def test_a_process_start_wakes_nothing_of_its_active_project(monkeypatch, tmp_path):
    """`gfso serve` and a stdio `gfso mcp` open their active project up front, to be read: a stopped one stays stopped
    through a process start, its run started by the first act."""
    _left(monkeypatch, tmp_path, "p", stop=BY_HIM)
    monkeypatch.setenv("GFSO_PROJECT", "p")
    monkeypatch.setenv("GFSO_STORAGE", "sqlite")
    started, dispatched = _counted(monkeypatch)
    regs = [S.served().state.registry, stdio.opened()]
    try:
        assert all("p" in r._engines for r in regs), "the active project was not opened up front"
        assert (started, dispatched) == ([], []), "a process start woke its active project"
        assert all(r._engines["p"].stops.paused()["by"] == "x" for r in regs)
    finally:
        for r in regs:
            for x in list(r._engines.values()):
                _closed(x)


def _served(monkeypatch) -> tuple:
    """(a server's registry over the records left in the data dir, the engines and dispatchers it starts) — its clocks
    ticked by hand; its first pass the test's to make."""
    monkeypatch.setattr("gfso.engine.SystemClock", TickedClock)
    monkeypatch.setenv(SERVES_ENV, "1")
    return ProjectRegistry(), *_counted(monkeypatch)


def _all_closed(reg) -> None:
    """Every engine `reg` opened stopped, a monitor an act started let out of its wait."""
    for x in list(reg._engines.values()):
        _closed(x)
        if isinstance(x._clock, TickedClock):
            x._clock.ev.release()


def test_a_project_a_process_beside_runs_quietly_is_not_stopped_as_one_that_stood(monkeypatch, tmp_path):
    """A stdio `gfso mcp` runs an AUTO project when the server starts and makes no act since — a session mid-way —: its
    clock's beat says it runs, so the server's first pass does not stop it through the shared file, nor runs it."""
    monkeypatch.setenv("GFSO_HOME", str(tmp_path / "home"))
    _left(monkeypatch, tmp_path, "b", to="bob", mode="auto")
    default_agents().register("bob", "llm-executor", workdir=str(tmp_path))
    reg, started, dispatched = _served(monkeypatch)
    beside = _beside(tmp_path / "b.db")
    beside.start()                       # …its clock beats at once (`keep_the_beat`), no act made
    try:
        reg.clocks.kept()
        assert reg.engine("b", wake=False).stops.paused() is None, "the server stopped a project a process beside it runs"
        assert (started, dispatched) == ([None], []), "the server ran a project a process beside it runs"
    finally:
        beside.stop()
        beside.graph._storage.close()
        _all_closed(reg)


def test_a_read_before_the_first_pass_decides_no_stop(monkeypatch, tmp_path):
    """A page read in the seconds before the server's first pass opens a project but decides nothing of the start's
    stop: a process beside the server may run it quietly, its beat not yet after the start. The pass decides: the one a
    beat then says runs beside is left running, the one that stood is stopped."""
    monkeypatch.setenv("GFSO_HOME", str(tmp_path / "home"))
    for name in ("b", "h"):
        _left(monkeypatch, tmp_path, name, to="bob", mode="auto")
    default_agents().register("bob", "llm-executor", workdir=str(tmp_path))
    reg, started, dispatched = _served(monkeypatch)
    beside = _beside(tmp_path / "b.db")
    try:
        assert all(pause_record(reg.engine(n, wake=False).graph) is None for n in ("b", "h")), "a read decided the stop"
        beside.start()                   # …its beat, after the start
        reg.clocks.kept()
        assert reg._engines["b"].stops.paused() is None, "the server stopped a project a process beside it runs"
        assert reg._engines["h"].stops.paused()["why"] == HELD_AT_START, "a project that stood was not stopped"
    finally:
        beside.stop()
        beside.graph._storage.close()
        _all_closed(reg)


def test_a_project_left_running_that_the_system_carries_is_held_and_not_run_at_the_servers_start(monkeypatch, tmp_path):
    """A seam worked in a chat whose issuer appointed the validator: that validation is the system's own start, so the
    server's first pass runs nothing of it — it paid for it before anybody pressed Start; a project its person stopped
    keeps his stop."""
    _left(monkeypatch, tmp_path, "v", mode="solo", checked=True)
    _left(monkeypatch, tmp_path, "vx", mode="solo", stop=BY_HIM, checked=True)
    reg, started, dispatched = _served(monkeypatch)
    try:
        reg.clocks.kept()
        assert dispatched == [] and reg._engines["v"].stops.paused()["hold"], "the server's start ran a project that stood"
        assert reg._engines["vx"].stops.paused()["by"] == "x"
    finally:
        _all_closed(reg)


def test_a_tick_that_moves_nothing_does_not_come_again_at_once(monkeypatch, tmp_path):
    """The clock's due time moves forward after every tick, whatever it did: a crash's ASSIGN refused — its deadline
    spent while the server was down — is tried once, as a start tries it, its refusals not logged pass after pass; and a
    project deleted while armed leaves the clock (critic: 1086 refusals in 3 s; a pass loop on a gone project). On the
    clock a process keeps with no server up: a server's start holds the project whose place is down."""
    _left(monkeypatch, tmp_path, "o", orphan=True, overdue=True)
    _left(monkeypatch, tmp_path, "q", overdue=True)
    _left(monkeypatch, tmp_path, "pd", stop={"by": "system", "why": "its model server is down", "place": "http://m"})
    probed = []
    monkeypatch.setattr(D, "answers", lambda place: probed.append(place) or "still down")
    monkeypatch.setattr("gfso.engine.SystemClock", TickedClock)
    monkeypatch.delenv(SERVES_ENV, raising=False)
    reg = ProjectRegistry()
    try:
        reg.clocks.kept()
        o = reg._engines["o"]
        refused = sum(x.rejected for x in o.audit_log("t1"))
        assert o.graph.get_state(TaskId("t1")).name == "IDLE" and refused, "the probe's orphan was not refused"
        for _ in range(3):
            reg.clocks.kept()
            o.tick()                        # …as its clock ticks it, past the period too
        assert sum(x.rejected for x in o.audit_log("t1")) == refused, "the clock tried the refused move again at once"
        assert reg.clocks.next_in() > 0, "a tick came due again at once"
        assert until(lambda: (reg.clocks.kept(), probed)[1]), "the place was never probed"
        assert reg.clocks.armed["pd"] - time.time() > 5, "a place still down is probed again within the monitor's period"
        reg.unmake("q")
        reg.clocks.kept()
        assert "q" not in reg.clocks.armed, "a deleted project stayed armed"
    finally:
        _all_closed(reg)
        let_the_clock_go(data_dir())


def test_only_the_server_starts_a_clock(monkeypatch, tmp_path):
    """A process that does not serve its data dir — a stdio MCP beside the server, the CLI — starts nothing at its
    registry's making: the server's clock is the one."""
    _left(monkeypatch, tmp_path, "q", overdue=True)
    monkeypatch.delenv(SERVES_ENV, raising=False)
    started, dispatched = _counted(monkeypatch)
    reg = ProjectRegistry()
    assert reg.engine("q", wake=False).graph.get_state(TaskId("t1")).name == "OFFERED"
    assert (started, dispatched) == ([], [])
    _closed(reg._engines["q"])
