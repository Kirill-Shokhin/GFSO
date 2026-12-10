"""One clock per project, and which one (docs/notes/PAUSE_CLOCKS_AND_RESUME.md §A). The author, 2026-12-02: «нельзя
ругать авто агента за простой если он был по вине системы … для человека время машинное не имеет смысла. Общие часы —
настенные». Where every wait is a machine's (AUTO, the person only its customer) the project runs on machine time: a stop,
a server down, a host asleep hold every clock, as before. Where a person owns any wait — SEMI, SOLO, no mode, AUTO after
he took a root's issuer role — the project runs on the wall: nothing holds a packet deadline or a wait he owns (§12.2,
never suspended). A switch between the two takes no held time back.

CONTROL: `time_holds` back to `carries_work()` → the wall-frame cases hold their person's wait and fail."""
from __future__ import annotations

import time
from datetime import datetime, timedelta

import pytest

import gfso.tools as T
from gfso.core.graph.model import CLOCK_BEAT_KEY, clock_off_s, project_now
from gfso.core.types import AgentId, Signal, SignalData, TaskId
from tests.engines import old_record
from tests.support import REGISTER, criterion, make_engine, until
from tests.support import TickedClock as _Gate

DAY = 86_400.0


@pytest.fixture(autouse=True)
def _a_roster_of_its_own(tmp_path, monkeypatch):
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "agents.json"))


def engine(storage=None, state_timeout=0):
    """An engine whose monitor ticks only when the test says (`tick`), two machine executors on its roster; its project's
    decision waits a day, so a gap of two would end it were it counted."""
    gate = _Gate()
    e = make_engine(storage=storage, validate_signals=True, state_timeout=state_timeout, clock=gate)
    e.gate, e.born = gate, time.time()
    e.start()
    e.project_name = "p"
    e.graph.store_setting("bounds", f'{{"ESCALATED": {DAY}}}')
    e.workforce.publish_executor_pool({"exec-1": "p", "exec-2": "p"})
    e.workforce.publish_roster({"exec-1": "llm-executor", "exec-2": "llm-executor"})
    return e


def held(e, seconds: float) -> bool:
    """The project's clocks hold `seconds`, and past them at most the wall seconds the test itself ran: the bracket is
    what the wall did, measured, never a tolerance a loaded machine can outlast."""
    return seconds <= clock_off_s(e.graph) <= seconds + time.time() - e.born


def done(e):
    e.stop()
    e.gate.ev.release()


def tick(e):
    """One tick of the engine's monitor — let go at its wait, back at the next —, and the signals it put landed."""
    until(lambda: e.gate.waits)
    n = e.gate.waits
    e.gate.ev.release()
    until(lambda: e.gate.waits > n)
    e.wait_idle()


def _shift(e, seconds):
    """The wall moves `seconds` on: every stamp a wait is measured from moves back by them."""
    back = timedelta(seconds=seconds)
    for t in e.all_tasks():
        t.created_at -= back
        t.state_entered_at = t.state_entered_at and t.state_entered_at - back
        t.deadline = t.deadline and t.deadline - back
        e._graph.save_task(t)


def nobody_ran(e, seconds, stopped=False):
    """`seconds` the system did not run the project — under a person's stop, else a host asleep — then a tick; a stop
    is started again after it, and ticked over."""
    if stopped:
        e.stops.pause("the-user", "")
    _shift(e, seconds)
    e.graph.store_setting(CLOCK_BEAT_KEY, str(time.time() - seconds))   # the last tick, `seconds` ago on the wall
    tick(e)
    if stopped:
        e.stops.resume("the-user")
        tick(e)


def ran(e, seconds):
    """`seconds` the system ran the project, its monitor ticking all along — then a tick."""
    _shift(e, seconds)
    e.graph.store_setting(CLOCK_BEAT_KEY, str(time.time()))
    tick(e)


def state(e, tid):
    return e.graph.get_state(TaskId(tid)).name


def lapse(e, tid):
    """The node's wait lapsed now, as the clock moves it (§12.2) — into its issuer's decision, ESCALATED."""
    t = e.graph.get_task(TaskId(tid))
    e.send_signal_sync(SignalData(signal=Signal.TIMEOUT, task_id=t.id, visit=(t.state, t.state_entered_at)))
    assert state(e, tid) == "ESCALATED", state(e, tid)


def spec(name):
    return {"description": name, "criteria": [criterion("a", "A holds")]}


def a_tree(e, deadline_s=None):
    """`r`, the root a machine performs — its issuer the person, or the system party under AUTO — consented to, and
    `gk` under it: issued by that machine (Del(r)), performed by another, `deadline_s` ahead where given."""
    e.record_root_issuer(TaskId("r"), AgentId("user"))     # …the person accepts it: the system only by his hand-over
    T.create_task(e, "r", spec("r"), "exec-1")
    e.wait_idle()
    assert T.signal(e, "r", "ACCEPT", "exec-1")["accepted"]
    due = (datetime.now() + timedelta(seconds=deadline_s)).isoformat(timespec="seconds") if deadline_s else None
    got = T.TOOLS["decompose"](e, "r", [{"task_id": "gk", "covers": ["a"], "spec": spec("gk"), "assignee": "exec-2",
                                         **({"deadline": due} if due else {})}], accepted_risks=REGISTER, agent="exec-1")
    assert isinstance(got, list), got
    e.wait_idle()


#: the frames a person shares the clock in
WALL = ["semi", "solo", "no mode", "auto, the root handed back"]


def framed(e, frame):
    """The project put in `frame`: a mode, none, or AUTO after the person took the root's issuer role back."""
    if frame in ("semi", "solo", "auto"):
        old_record(e, str(frame))
        if frame == "auto" and str(e.graph.issuer_of(TaskId("r"))) == "user":
            e.hand_the_goal(TaskId("r"), "system", "user")      # …his act, which no switch of mode makes for him
    elif frame == "auto, the root handed back":
        old_record(e, "auto")
        e._move_root_issuer(e.graph.get_task(TaskId("r")), AgentId("user"), "user", "he took the root by the hand-over")


def test_under_auto_a_stop_and_a_host_asleep_hold_every_clock():
    e = engine()
    try:
        a_tree(e, deadline_s=DAY)
        framed(e, "auto")
        lapse(e, "r")
        nobody_ran(e, 2 * DAY, stopped=True)
        nobody_ran(e, 2 * DAY)
        assert held(e, 4 * DAY), clock_off_s(e.graph)
        assert (state(e, "r"), state(e, "gk")) == ("ESCALATED", "OFFERED"), "a wait timed out on time nobody ran"
    finally:
        done(e)


@pytest.mark.parametrize("frame", WALL)
@pytest.mark.parametrize("stopped", [True, False], ids=["a stop", "a host asleep"])
def test_where_a_person_shares_the_clock_nothing_holds_a_packet_deadline(frame, stopped):
    """`gk`'s deadline is shared and compared (§2.7, §11.5 (6)): on the wall wherever a person shares the clock, it lapses
    into its issuer's decision — though the wait is a machine's."""
    e = engine()
    try:
        a_tree(e, deadline_s=DAY)
        framed(e, frame)
        nobody_ran(e, 2 * DAY, stopped)
        assert held(e, 0), f"{frame}: a gap was held where a person shares the clock"
        assert state(e, "gk") == "ESCALATED", f"{frame}: a packet deadline was held"
    finally:
        done(e)


@pytest.mark.parametrize("frame", WALL)
@pytest.mark.parametrize("stopped", [True, False], ids=["a stop", "a host asleep"])
def test_where_a_person_shares_the_clock_nothing_holds_his_waits_bound(frame, stopped):
    """The root's ESCALATED is his decision (§12.13: the issuer owns it): «для человека время машинное не имеет смысла»."""
    e = engine()
    try:
        a_tree(e)
        framed(e, frame)
        lapse(e, "r")
        nobody_ran(e, 2 * DAY, stopped)
        assert state(e, "r") != "ESCALATED", f"{frame}: the person's own decision was held by the system's idle time"
    finally:
        done(e)


def _a_strangers_cancel(e):
    """AUTO with one node a person outside the roster holds, cancelled: his handshake keeps the project on the wall."""
    T.TOOLS["decompose"](e, "gk", [{"task_id": "x", "covers": ["a"], "spec": spec("x"), "assignee": "stranger"}],
                         accepted_risks=REGISTER, agent="exec-2")
    e.wait_idle()
    framed(e, "auto")
    e.send_signal_sync(SignalData(signal=Signal.CANCEL, task_id=TaskId("x"), source=AgentId("exec-2")))


#: an act that turns the frame — (the project before it, the act, what of the sleep before it is held): each keeps the
#: beat first, under the frame that stood
TURNS = {
    "a hand-over": (lambda e: framed(e, "auto"), lambda e: framed(e, "auto, the root handed back"), 2 * DAY),
    "a mode set": (lambda e: framed(e, "auto"), lambda e: old_record(e, "semi"), 2 * DAY),
    "a roster that drops a machine": (lambda e: framed(e, "auto"),
                                      lambda e: e.workforce.publish_roster({"exec-1": "llm-executor"}), 2 * DAY),
    "a signal settling a person's last wait": (_a_strangers_cancel, lambda e: e.send_signal_sync(SignalData(
        signal=Signal.CONFIRM_CANCEL, task_id=TaskId("x"), source=AgentId("stranger"))), 0.0),
}


@pytest.mark.parametrize("turn", TURNS)
def test_a_sleep_belongs_to_the_frame_it_was_slept_in_whatever_turns_it_before_the_tick(turn):
    """A host sleeps two days; right after the wake, before the monitor's first tick, an act turns the project's frame.
    The sleep is the frame's it was slept in, as when the tick comes first (critic over 2e566f8f: AUTO handed over
    after a wake read off 0 and `gk` ESCALATED, off 2 days and `gk` OFFERED where the tick came first).
    CONTROL: no beat kept before the act (`Stops.before_the_frame_turns` a no-op) → each sleep goes to the new frame."""
    before, act, slept = TURNS[turn]
    e = engine()
    try:
        a_tree(e, deadline_s=DAY)
        before(e)
        _shift(e, 2 * DAY)
        e.graph.store_setting(CLOCK_BEAT_KEY, str(time.time() - 2 * DAY))   # …slept: no tick since
        act(e)
        tick(e)
        assert held(e, slept), f"{turn}: {clock_off_s(e.graph):.0f} s held, {slept:.0f} slept"
        assert not slept or state(e, "gk") == "OFFERED", f"{turn}: a packet deadline lapsed on time nobody ran"
    finally:
        done(e)


def test_a_switch_of_frame_takes_no_held_time_back():
    e = engine()
    try:
        a_tree(e)
        framed(e, "auto")
        nobody_ran(e, 3600, stopped=True)
        assert held(e, 3600)
        off = clock_off_s(e.graph)
        # …the root's issuer is the person again, by his act — no switch of a mode moves it: the wall
        e._move_root_issuer(e.graph.get_task(TaskId("r")), AgentId("user"), "user", "he took the root back")
        assert clock_off_s(e.graph) == off, "the switch took held time back"
        nobody_ran(e, 3600, stopped=True)
        assert clock_off_s(e.graph) == off, f"the wall frame held {clock_off_s(e.graph) - off:.0f} s more"
        before, now, after = datetime.now(), project_now(e.graph), datetime.now()
        assert before - timedelta(seconds=off) <= now <= after - timedelta(seconds=off), (before, now, after, off)
    finally:
        done(e)
