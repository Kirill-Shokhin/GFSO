"""One clock a home, one ticker a project (Inv-5, §12.2): a wait no read and no act touches is bounded whether a server
serves the home or only a stdio `gfso mcp` runs there — by exactly one process, whichever comes up or goes —, a project a
run in another process ticks is left to that run while it lives, and a project such a run ran stands again at the server
once it ends. The other processes are real ones: what decides is what the OS says of them."""
from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import psutil
import pytest

from gfso import delegate as D, runtime as R, tools_llm as TL
from gfso.engine import loop as L
from gfso.adapters.records import let_the_clock_go
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.config import SERVES_ENV, data_dir
from gfso.core.types import TaskId
from gfso import engine as E
from gfso.engine import Engine
from gfso.roster import default_agents
from gfso.runtime import HELD_AT_START, ProjectRegistry
from tests.support import TickedClock, until
from tests.test_a_read_does_not_wake_a_project import _all_closed, _counted, _fired, _left

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def home(monkeypatch, tmp_path):
    """The home the test's processes share — engines ticked by the clocks alone; the clock's lock let go after."""
    monkeypatch.setenv("GFSO_HOME", str(tmp_path / "home"))
    monkeypatch.setattr("gfso.engine.SystemClock", TickedClock)
    yield tmp_path
    let_the_clock_go(data_dir())


def _process(code: str) -> subprocess.Popen:
    """A process beside this one over the same home, running `code`, once it says it is up."""
    env = {k: v for k, v in os.environ.items() if k != SERVES_ENV}       # …no server of its home but where it says so
    p = subprocess.Popen([sys.executable, "-c", f"{code}\nprint('up', flush=True)\nimport time\ntime.sleep(300)"],
                         cwd=ROOT, stdout=subprocess.PIPE, text=True, env={**env, "PYTHONPATH": str(ROOT)})
    assert p.stdout.readline().strip() == "up", "the process beside did not come up"
    return p


def _ended(p: subprocess.Popen) -> None:
    """The process beside ended — the interpreter that ran `code` with it: under a venv on Windows `sys.executable` is a
    launcher whose child runs the code, and killing the launcher alone left that child holding the clock and ticking."""
    ran = psutil.Process(p.pid).children(recursive=True)
    for c in ran:
        c.kill()
    psutil.wait_procs(ran)
    p.kill()
    p.wait()
    p.stdout.close()


#: a server of the home: its lock held (`cli serve`)
SERVER = "from gfso.adapters.records import hold_the_home\nfrom gfso.config import data_dir\nassert hold_the_home(data_dir())"
#: a stdio `gfso mcp` keeping the home's clock
STDIO = "from gfso.runtime import ProjectRegistry\nProjectRegistry().clocks.kept()"


def _run(name: str) -> str:
    """A process that runs project `name` — its engine started there, its monitor ticking it; no dispatcher, so no session
    of a registered executor starts."""
    return f"from gfso.runtime import build_engine_from_env\nassert build_engine_from_env(project={name!r}).running"


def _later(tmp_path, name: str, by: timedelta = timedelta(hours=1)) -> None:
    """`name`'s `t1` given a deadline `by` away — an hour: a wait the clock arms, none that fires in the test."""
    s = SqliteStorage(str(tmp_path / f"{name}.db"))
    t = s.get_task(TaskId("t1"))
    t.deadline = datetime.now() + by
    s.save_task(t)
    s.close()


def test_a_home_no_server_serves_is_clocked_by_the_process_beside(home, monkeypatch):
    """No server up: a stdio process's clock lapses an overdue wait with no read and no act, starting no run."""
    _left(monkeypatch, home, "q", overdue=True)
    monkeypatch.delenv(SERVES_ENV, raising=False)
    started, dispatched = _counted(monkeypatch)
    reg = ProjectRegistry()
    try:
        reg.clocks.kept()
        assert _fired(reg._engines["q"]), "with no server up, nothing bounded the wait"
        assert (started, dispatched) == ([], []), "the clock started a run"
    finally:
        _all_closed(reg)


def test_of_two_stdio_processes_one_keeps_the_clock_and_the_other_takes_it_at_its_end(home, monkeypatch):
    _left(monkeypatch, home, "q", overdue=True)
    monkeypatch.delenv(SERVES_ENV, raising=False)
    other = _process(STDIO)
    reg = ProjectRegistry()
    try:
        reg.clocks.kept()
        assert reg.clocks.armed == {} and "q" not in reg._engines, "two processes keep the home's clock"
        _ended(other)
        reg.clocks.kept()
        assert "q" in reg.clocks.armed, "the clock stopped with the process that kept it"
    finally:
        _ended(other) if other.poll() is None else None
        _all_closed(reg)


def test_a_server_coming_up_takes_the_clock_and_its_end_gives_it_back(home, monkeypatch):
    """A stdio process keeps the clock; a server comes up and the stdio lets it go at its next pass, before the server's
    first (`CLOCK_FIRST_S`); the server dies and the stdio takes it again at its next."""
    _left(monkeypatch, home, "q")
    _later(home, "q")
    monkeypatch.delenv(SERVES_ENV, raising=False)
    reg = ProjectRegistry()
    server = None
    try:
        reg.clocks.kept()
        assert "q" in reg.clocks.armed, "the stdio process did not keep the clock"
        server = _process(SERVER)
        reg.clocks.kept()
        assert reg.clocks.armed == {}, "the stdio process kept the clock a server keeps"
        assert R.CLOCK_PASS_S < R.CLOCK_FIRST_S, "the stdio's pass may come after the server's first: two clocks"
        _ended(server)
        reg.clocks.kept()
        assert "q" in reg.clocks.armed, "the server's end left the home with no clock"
    finally:
        _ended(server) if server is not None and server.poll() is None else None
        _all_closed(reg)


def test_a_wait_a_run_beside_ticks_is_left_to_it_until_it_ends(home, monkeypatch):
    """One ticker a project: the server's clock does not tick what a live run in another process ticks, and takes it the
    pass that process is gone."""
    _left(monkeypatch, home, "q")
    _later(home, "q")
    monkeypatch.setenv(SERVES_ENV, "1")
    reg = ProjectRegistry()
    run = _process(_run("q"))
    try:
        reg.clocks.kept()
        assert "q" not in reg.clocks.armed, "the server's clock ticks a project a run beside it ticks: two clocks"
        _ended(run)
        reg.clocks.kept()
        assert "q" in reg.clocks.armed, "the wait was left with no clock when the run beside it ended"
    finally:
        _ended(run) if run.poll() is None else None
        _all_closed(reg)


def _beside_ran(monkeypatch, home):
    """(a server's registry, the process running `b` beside it): AUTO, its node on a registered executor."""
    _left(monkeypatch, home, "b", to="bob", mode="auto")
    default_agents().register("bob", "llm-executor", workdir=str(home))
    monkeypatch.setenv(SERVES_ENV, "1")
    reg = ProjectRegistry()
    return reg, _process(_run("b"))


def test_a_project_a_run_beside_ran_stands_once_that_run_ends(home, monkeypatch):
    """A stdio process runs an AUTO project when the server starts: left running at the first pass; the process exits and
    the server's next pass stops it as one that stood — nothing runs it, as nothing ran one that stood at the start."""
    reg, run = _beside_ran(monkeypatch, home)
    try:
        reg.clocks.kept()
        assert reg.engine("b", wake=False).stops.paused() is None, "the server stopped a project a run beside it runs"
        _ended(run)
        reg.clocks.kept()
        assert (reg.engine("b", wake=False).stops.paused() or {}).get("why") == HELD_AT_START, \
            "the project the run beside ran stayed unstopped after it ended"
    finally:
        _ended(run) if run.poll() is None else None
        _all_closed(reg)


def test_a_host_asleep_ends_no_run_beside(home, monkeypatch):
    """A run beside whose last tick is older than a tick's gap only because the host slept is not ended: the gap counts
    from the clock's own watch, unbroken; a run that lives and has not ticked for that long on it has ended."""
    monkeypatch.setattr(R, "NO_TICK_S", 1.0)
    reg, run = _beside_ran(monkeypatch, home)
    try:
        reg.clocks.kept()
        time.sleep(1.2)          # …no pass and no tick of its monitor for longer than `NO_TICK_S`: a host asleep
        reg.clocks.kept()
        assert reg.engine("b", wake=False).stops.paused() is None, "a host's sleep ended a live run beside the server"
        assert until(lambda: (reg.clocks.kept(), (reg.engine("b", wake=False).stops.paused() or {}).get("why"))[1] == HELD_AT_START,
                     within=10), "a run silent past its gap on the clock's unbroken watch stood on"
    finally:
        _ended(run) if run.poll() is None else None
        _all_closed(reg)


def test_a_tick_that_raised_stays_armed(home, monkeypatch):
    """A tick that raised — its record would not open — stays armed a period on: dropped, it waited for a write to rearm
    it that may never come, and the wait was bounded by nothing."""
    _left(monkeypatch, home, "q", overdue=True)
    monkeypatch.setenv(SERVES_ENV, "1")
    monkeypatch.setattr(R, "TICK_S", 0.0)
    tick, failed = Engine.tick, []

    def raised_once(self):
        if not failed:
            failed.append(self.project_name)
            raise sqlite3.OperationalError("unable to open database file")
        tick(self)
    monkeypatch.setattr(Engine, "tick", raised_once)
    reg = ProjectRegistry()
    try:
        reg.clocks.kept()
        assert failed and "q" in reg.clocks.armed, "a tick that raised disarmed the wait"
        reg.clocks.kept()
        assert _fired(reg._engines["q"]), "the wait was not tried again"
    finally:
        _all_closed(reg)


def test_a_timeout_whose_write_met_another_writers_lock_fires_on_a_later_tick(home, monkeypatch):
    """Another connection holds the file's write lock (`BEGIN IMMEDIATE`) past the store's busy timeout just as the clock's
    TIMEOUT is stepped: the step raises inside the pump, which drops it — its visit must not count as fired, or the clock
    disarms a wait no write will rearm (critic: armed {}, the node OFFERED, no TIMEOUT, until a restart)."""
    _left(monkeypatch, home, "q", overdue=True)
    monkeypatch.setenv(SERVES_ENV, "1")
    monkeypatch.setattr(R, "TICK_S", 0.0)
    holder = sqlite3.connect(str(home / "q.db"), isolation_level=None, check_same_thread=False)
    ticked = E.monitor_tick

    def then_locked(*a, **kw):                # …the beat kept, the TIMEOUT queued: the step's write meets the lock
        out = ticked(*a, **kw)
        if not holder.in_transaction and not getattr(then_locked, "done", False):
            then_locked.done = True
            holder.execute("BEGIN IMMEDIATE")
            threading.Timer(6.5, lambda: holder.execute("ROLLBACK")).start()
        return out
    monkeypatch.setattr(E, "monitor_tick", then_locked)
    reg = ProjectRegistry()
    try:
        reg.clocks.kept()
        assert getattr(then_locked, "done", False), "the lock was not taken"
        assert until(lambda: (reg.clocks.kept(), reg._engines["q"].graph.get_state(TaskId("t1")).name)[1] == "ESCALATED",
                     within=20), f"the timeout was lost for good: armed {reg.clocks.armed}"
    finally:
        _all_closed(reg)
        holder.close()


def test_a_tick_of_the_homes_clock_is_no_run(home, monkeypatch):
    """The stdio's clock ticked a project after the server started — before it let the clock go —: the server's first pass
    still finds it stood, as no run touched it."""
    _left(monkeypatch, home, "x", overdue=True, mode="auto")
    monkeypatch.delenv(SERVES_ENV, raising=False)
    stdio = ProjectRegistry()
    monkeypatch.setenv(SERVES_ENV, "1")
    reg = ProjectRegistry()
    try:
        stdio.clocks.kept()
        assert _fired(stdio._engines["x"]), "the stdio's clock did not tick it"
        reg.clocks.kept()
        assert (reg._engines["x"].stops.paused() or {}).get("why") == HELD_AT_START, "a tick of the clock read as a run"
    finally:
        _all_closed(stdio)
        _all_closed(reg)


def test_a_project_the_server_and_a_run_beside_both_run_is_never_stood(home, monkeypatch):
    """Start pressed on the page while a stdio process runs the project: the server's own monitor ticking it last ends no
    run beside, and that run ending leaves it running here — it never stands while either runs it (critic, measured)."""
    _left(monkeypatch, home, "b", mode="auto")
    monkeypatch.setenv(SERVES_ENV, "1")
    reg = ProjectRegistry()
    run = _process(_run("b"))
    try:
        reg.clocks.kept()
        TL.start_project(reg.engine("b"), by="user")      # …its ticker, written after the run's
        assert reg.engine("b").running and not reg.engine("b").stops.undecided(), "the Start did not start it here"
        reg.clocks.kept()
        assert reg.engine("b", wake=False).stops.paused() is None, "a project both run was stopped as one that stood"
        _ended(run)
        reg.clocks.kept()
        assert reg.engine("b", wake=False).stops.paused() is None, "the run beside ending stopped a project the server runs"
    finally:
        _ended(run) if run.poll() is None else None
        _all_closed(reg)


def test_a_run_beside_whose_tick_slipped_before_the_start_is_not_stopped(home, monkeypatch):
    """A run beside last ticked just before the server started — its tick slipped past the first pass —: it lives and
    ticks within the gap, so nothing of its standing is decided while it runs (critic)."""
    _left(monkeypatch, home, "b", to="bob", mode="auto")
    default_agents().register("bob", "llm-executor", workdir=str(home))
    run = _process(_run("b"))
    monkeypatch.setenv(SERVES_ENV, "1")
    reg = ProjectRegistry()              # …its start after the run's last tick
    try:
        reg.clocks.kept()
        assert (reg.engine("b", wake=False).stops.paused() or {}).get("why") != HELD_AT_START, \
            "a live run beside was stopped as one that stood"
    finally:
        _ended(run)
        _all_closed(reg)


def test_two_runs_stepping_one_overdue_visit_fire_it_once(home, monkeypatch):
    """Two processes' monitors over one project both read the overdue visit before either writes: the second's write finds
    the visit left and lands nothing — one TIMEOUT per bound, whatever runs beside (critic: two accepted, 6 of 20)."""
    _left(monkeypatch, home, "q", overdue=True)
    one, other = (R.build_engine_from_env(project="q", start=False) for _ in range(2))
    saved, between = L._saved, []

    def the_other_fires_first(sd, state, new_state, effects, graph, *a):
        if graph is other.graph and not between:
            between.append(1)
            one.tick()                    # …the first run's whole step lands between this one's read and its write
        return saved(sd, state, new_state, effects, graph, *a)
    monkeypatch.setattr(L, "_saved", the_other_fires_first)
    try:
        other.tick()
        assert between, "the interleaving was not made"
        read = R.build_engine_from_env(project="q", start=False)      # …the log as the file holds it
        fired = [x for x in read.audit_log("t1") if x.signal.name == "TIMEOUT" and not x.rejected]
        read.stop()
        read.graph._storage.close()
        assert len(fired) == 1, f"one overdue visit fired {len(fired)} times"
    finally:
        for e in (one, other):
            e.stop()
            e.graph._storage.close()


def test_a_slow_probe_holds_no_other_projects_wait(home, monkeypatch):
    """A stop whose lift probes a place that takes seconds to answer is probed off the clock's pass: an overdue wait of
    another project fires on the same pass, not behind it (critic: 6 s behind three probes)."""
    _left(monkeypatch, home, "a", stop={"by": "system", "why": "its model server is down", "place": "http://m"})
    _left(monkeypatch, home, "q")
    _later(home, "q", timedelta(seconds=1.5))
    monkeypatch.setattr(D, "answers", lambda place: time.sleep(3))
    monkeypatch.setenv(SERVES_ENV, "1")
    reg, passes = ProjectRegistry(), []

    def kept():
        began = time.monotonic()
        reg.clocks.kept()
        passes.append(time.monotonic() - began)
    try:
        assert until(lambda: (kept(), "q" in reg._engines
                              and reg._engines["q"].graph.get_state(TaskId("t1")).name == "ESCALATED")[1], within=10), \
            "the wait did not fire"
        assert max(passes) < 1.5, f"the clock's pass waited on a probe: {max(passes):.1f} s"
    finally:
        _all_closed(reg)
