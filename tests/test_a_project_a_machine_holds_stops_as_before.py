"""THE CONTROL of the one node's trouble: where a machine holds or issues a live node, nobody can make its moves while the
account, the place or the system itself fails, so each event that is the one node's in a project people hold
(`tests/chat_held_project.py`) stops this one.

CONTROL: `Engine.a_machine_holds` answering False → every case but the forged stream's; asked of holders alone → every
"issues" but that one's."""
from __future__ import annotations

import pytest

import gfso.in_chat as IC
from gfso.core.types import PlaceUnavailable
from tests.chat_held_project import (DOWN, EXEC, N, TROUBLES, UNREAD, X, forged, held, stand, state,  # noqa: F401
                                     unreadable_record)  # noqa: F401
from tests.two_machines import store, two_repositories, world  # noqa: F401

pytestmark = pytest.mark.parametrize("machine", ["holds", "issues"])

#: what of each stop says its kind: what the system lifts it by, or None — a person's Start alone
LIFTED_BY = {"the account's limit": "until", "the account refused": "account", "its place down at the start": "place",
             "its place dead at the move": "place", "its place dead under the call": "place", "the system's fault twice": None}


@pytest.mark.parametrize("trouble", TROUBLES)
def test_its_trouble_stops_the_project(held, machine, trouble):  # noqa: F811
    w = held(machine)
    assert machine == "issues" or state(w, X) == "OFFERED" and X not in w.began
    TROUBLES[trouble](w)
    stop = w.e.stops.paused()
    assert stop and stop["by"] == "system" and w.e.stops.parties_rest(), stop
    assert LIFTED_BY[trouble] in stop if LIFTED_BY[trouble] else w.e.stops.held_for_a_person(), stop
    n = len(w.began)
    w.rounds()
    assert len(w.began) == n, "nothing starts under the stop"


@pytest.mark.parametrize("how", UNREAD)
def test_a_stream_not_read_stops_it_for_a_person(held, machine, how):  # noqa: F811
    w = held(machine)
    UNREAD[how](w)
    why = w.e.stops.paused()["why"]
    assert w.e.stops.held_for_a_person() and any(x in why for x in ("before that session's stream", "was not read at its end")), why


def test_a_forged_one_stops_it(held, machine):  # noqa: F811
    w = held(machine)
    forged(w)
    assert w.e.stops.held_for_a_person(), w.e.stops.paused()


def test_a_consent_with_the_place_down_stops_it_and_is_refused(held, machine):  # noqa: F811
    w = held(machine)
    w.ok("reassign", N, "user")
    w.mp.setattr(IC, "consent_start", lambda *a: (_ for _ in ()).throw(PlaceUnavailable("default", DOWN)))
    out = w.door("signal", N, "ACCEPT", "user", perform=EXEC)
    assert DOWN in out["error"] and state(w, N) == "OFFERED" and w.e.stops.paused()["place"] == "default"


def test_a_fault_met_over_the_dead_place_is_said_in_its_stop(held, machine):  # noqa: F811
    """It files no report of its own: what was met stands in the place's stop. CONTROL: the fault's text dropped there."""
    w = held(machine)
    unreadable_record(w)
    stop = w.e.stops.paused()
    assert stop["place"] == "default" and DOWN in stop["why"] and "RecordUnread: the record of its commands" in stop["why"], stop
