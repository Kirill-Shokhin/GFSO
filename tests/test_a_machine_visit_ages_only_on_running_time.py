"""On the wall, a visit a machine owns (§12.13) ages only on the time the system ran (docs/notes/PAUSE_CLOCKS_AND_RESUME.md
§A, v4). A machine moves only while the system runs it: a stop until his Start, a server down, a host asleep take no
move from it, so its state's own bound does not run there — and is not spent at the lift, which would close a machine
issuer's ESCALATED at zero length (critic r4). The packet deadline stays on the wall (shared, compared); a per-state
bound is compared with nothing and §12.2 fixes no number for it, and it stays finite on running time (Inv-5).

The carrier: one stamp per visit, D = H − clock_off at entry (H every second nobody ran the project, kept on every
graph); its age is the project age less what D grew since.
CONTROLS: drop the stamp; read the bare `waits_on_a_person`; gate H by `time_holds` → a test here fails."""
from __future__ import annotations

import itertools
import queue
import sqlite3
import threading
import time
import types

import pytest

import gfso.core.graph.model as M
import gfso.tools as T
from gfso.adapters.storage.memory import MemoryStorage
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.core.graph.model import CLOCK_BEAT_KEY, unrun_s
from gfso.engine import loop
from gfso.core.types import AgentId, Signal, SignalData, TaskId
from tests.engines import old_record
from gfso.workspaces import choose_hands
from tests.support import REGISTER
from tests.test_the_clock_holds_only_where_every_wait_is_a_machines import (
    DAY, _shift, a_tree, done, engine, framed, held, lapse, nobody_ran, ran, spec, state, tick)


@pytest.fixture(autouse=True)
def _a_roster_of_its_own(tmp_path, monkeypatch):
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "agents.json"))


def a_machine_issuers_escalated(frame="semi", storage=None):
    """`gk`'s lapse at its issuer's decision, the issuer a machine (Del(r) = exec-1) — in a project that did not run two
    days before, so its visit starts where the unrun time already stands."""
    e = engine(storage)
    nobody_ran(e, 2 * DAY)
    a_tree(e)
    framed(e, frame)
    lapse(e, "gk")
    return e


def cancelled(e, tid, by):
    e.send_signal_sync(SignalData(signal=Signal.CANCEL, task_id=TaskId(tid), source=AgentId(by)))
    assert state(e, tid) == "CANCELLING", state(e, tid)


def test_a_machine_issuers_escalated_outlives_a_stop_a_server_down_and_a_sleep_and_ends_on_running_time():
    kept = MemoryStorage()
    e = a_machine_issuers_escalated(storage=kept)
    try:
        e.stops.pause("the-user", "")                    # …a stop until his Start, two days: longer than the bound
        nobody_ran(e, 2 * DAY)
        assert state(e, "gk") == "ESCALATED", "the machine's decision timed out under a stop it could not move in"
        e.stops.resume("the-user")
        tick(e)
        assert state(e, "gk") == "ESCALATED", "closed at the lift"
        assert held(e, 0), "the premise: the project runs on the wall"
    finally:
        done(e)
    _shift(e, 2 * DAY)                                  # …a server down two days
    kept.store_setting(CLOCK_BEAT_KEY, str(time.time() - 2 * DAY))
    e = engine(kept)
    try:
        tick(e)
        assert state(e, "gk") == "ESCALATED", "a server down aged the machine's decision"
        nobody_ran(e, 2 * DAY)                           # …a host asleep two days
        assert state(e, "gk") == "ESCALATED", "a host asleep aged the machine's decision"
        ran(e, 0.6 * DAY)
        assert state(e, "gk") == "ESCALATED"
        ran(e, 0.5 * DAY)
        assert state(e, "gk") != "ESCALATED", "a bound that never ends on running time (Inv-5)"
    finally:
        done(e)


def test_repeated_stops_renew_nothing():
    e = a_machine_issuers_escalated()
    try:
        for _ in range(2):
            ran(e, 0.4 * DAY)
            nobody_ran(e, 2 * DAY, stopped=True)
            assert state(e, "gk") == "ESCALATED"
        ran(e, 0.4 * DAY)
        assert state(e, "gk") != "ESCALATED", "a stop renewed the bound"
    finally:
        done(e)


def _dispatched():
    """Performed by dispatch: `kid` is the person's, and the system's session answers its cancel in his name."""
    e = engine()
    e.workforce.publish_executor_pool({"exec-1": "p"})
    T.TOOLS["create_task"](e, "root", spec("root"))
    T.TOOLS["decompose"](e, "root", [{"task_id": "kid", "covers": ["a"], "spec": spec("kid")}], accepted_risks=REGISTER)
    e.wait_idle()
    assert choose_hands(e, "kid", "exec-1")[0] is None      # …its hands, as its ACCEPT chooses them
    assert str(e.graph.get_task(TaskId("kid")).assignee) == "user"
    cancelled(e, "kid", "user")
    return e, "kid"


def _a_machine_executors():
    e = engine()
    a_tree(e)
    framed(e, "semi")
    cancelled(e, "gk", "exec-1")
    return e, "gk"


@pytest.mark.parametrize("made", [_a_machine_executors, _dispatched], ids=["a machine executor", "in the holder's name"])
def test_a_cancel_handshake_a_machine_answers_waits_out_a_stop(made):
    e, tid = made()
    try:
        nobody_ran(e, 3600, stopped=True)
        assert state(e, tid) == "CANCELLING", "the handshake lapsed on time no session could answer in"
        ran(e, 200)
        assert state(e, tid) != "CANCELLING", "a handshake that never ends on running time (Inv-5)"
    finally:
        done(e)


def test_a_visit_entered_under_auto_is_not_held_twice_after_the_hand_over():
    e = a_machine_issuers_escalated("auto")
    try:
        ran(e, 0.5 * DAY)
        nobody_ran(e, 2 * DAY, stopped=True)             # …held by AUTO's clock already
        old_record(e, "semi")
        ran(e, 0.4 * DAY)
        assert state(e, "gk") == "ESCALATED"
        ran(e, 0.2 * DAY)
        assert state(e, "gk") != "ESCALATED", "the time AUTO held was held again"
    finally:
        done(e)


class _OneTick:
    """A clock port that lets its monitor tick once, then stops it."""
    def __init__(self, stop):
        self.stop, self.n = stop, 0

    def now(self):
        return time.time()

    def wait(self, _s):
        self.n += 1
        if self.n > 1:
            self.stop.set()


@pytest.mark.parametrize("state_timeout", [None, 3600], ids=["own bounds", "and the opt-in age clock"])
def test_a_monitor_tick_decides_the_frame_once_however_many_nodes_it_bounds(monkeypatch, state_timeout):
    """The frame (`time_holds`) reads every live node; asked per node the monitor bounds — a machine's visit on the wall
    reading its D — one tick under a stop was quadratic (3.9 s on the dev db, 0.017 s before the frame). Decided once
    a tick and handed down, a tick loads the live nodes once whatever their number — on either age clock.
    CONTROL: `visit_age` reading `unrun_s(graph)` again, or the age clock passing it no D → the loads grow."""
    e = engine()
    try:
        a_tree(e)
        T.TOOLS["decompose"](e, "gk", [{"task_id": f"k{i}", "covers": ["a"], "spec": spec(f"k{i}"), "assignee": "exec-1"}
                                       for i in range(8)], accepted_risks=REGISTER, agent="exec-2")
        e.wait_idle()
        framed(e, "auto, the root handed back")
        e.stops.pause("the-user", "")
        e.graph.store_setting(CLOCK_BEAT_KEY, str(time.time() - 300))
        assert len(e.graph.active_tasks()) == 10, "the premise: many live nodes"
        holds, loads, ms = [], [], itertools.count()
        # …every reading of the wall later than the last, as on a slow store: Windows' clock steps by ~16 ms
        monkeypatch.setattr(M, "time", types.SimpleNamespace(time=lambda: time.time() + next(ms) / 1000))
        monkeypatch.setattr(M, "time_holds", lambda *a, _f=M.time_holds: holds.append(1) or _f(*a))
        monkeypatch.setattr(loop, "time_holds", M.time_holds)
        monkeypatch.setattr(e.graph, "active_tasks", lambda _f=e.graph.active_tasks: loads.append(1) or _f())
        stop = threading.Event()
        loop.timeout_monitor(e.graph, queue.Queue(), check_interval=0, stop_event=stop, state_timeout=state_timeout,
                             clock=_OneTick(stop))
        assert (len(holds), len(loads)) == (1, 1), (len(holds), len(loads))
    finally:
        done(e)


def test_the_opt_in_age_clock_reads_the_visits_one_age():
    """`GFSO_STATE_TIMEOUT` ages the same visit the state's own bound does (`visit_age`): a machine's wait on the wall
    outlives a stop longer than it, and ends on running time — its consent (OFFERED) and its work (EXECUTING, whose
    owner is the executor, §12.13, though its issuer is the person).
    CONTROL: its age back to `now − state_entered_at`, or EXECUTING read as the issuer's → the stop times it out."""
    e = engine(state_timeout=3600)
    try:
        e.graph.store_setting("deadline_s", str(30 * DAY))
        e.graph.store_setting("bounds", '{"OFFERED": %d}' % (30 * DAY))
        a_tree(e)
        framed(e, "semi")
        assert (state(e, "r"), state(e, "gk")) == ("EXECUTING", "OFFERED")
        nobody_ran(e, 2 * DAY, stopped=True)
        assert (state(e, "r"), state(e, "gk")) == ("EXECUTING", "OFFERED"), "the age clock aged a machine's wait"
        ran(e, 7200)
        assert "OFFERED" != state(e, "gk") and "EXECUTING" != state(e, "r"), "no end on running time"
    finally:
        done(e)


def test_the_stamp_survives_a_restart_and_a_row_from_before_it_reads_the_d_a_project_starts_at(tmp_path):
    db = str(tmp_path / "p.db")
    e = engine(SqliteStorage(db))
    try:
        nobody_ran(e, 3600)
        a_tree(e)
        d = e.graph.get_task(TaskId("gk")).entered_unrun_s
        assert 3600 <= d <= 3600 + time.time() - e.born, d
    finally:
        done(e)
    assert SqliteStorage(db).get_task(TaskId("gk")).entered_unrun_s == d
    with sqlite3.connect(db) as c:
        c.execute("UPDATE tasks SET entered_unrun_s = NULL")
        c.execute("DELETE FROM settings WHERE key = 'held_s'")
    old = SqliteStorage(db)
    assert old.get_task(TaskId("gk")).entered_unrun_s == 0.0
    g = engine(old)
    try:
        assert 0 <= unrun_s(g.graph) <= time.time() - e.born, "a project from before H starts at D = 0, so its old visits age from here"
    finally:
        done(g)
