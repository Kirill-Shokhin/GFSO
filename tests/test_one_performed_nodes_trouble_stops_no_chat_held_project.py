"""In a project whose live nodes people's chats hold and issue, what stops a session of the one node a named executor
performs is that node's trouble: it waits for its next try or is parked with its report, and everybody else goes on.

CONTROLS: `Engine.a_machine_holds` counting hands → every case; a DELIVER's answer that its place is down dropped
(`sessions._by_the_log`) → «dead at the move» is parked."""
from __future__ import annotations

import pytest

from gfso.core.types import TaskId
from tests.chat_held_project import B, EXEC, M, N, TROUBLES, held, parked, state, step, stand, unreadable_record  # noqa: F401
from tests.two_machines import store, two_repositories, world  # noqa: F401


@pytest.mark.parametrize("trouble", TROUBLES)
def test_its_trouble_is_its_own(held, trouble):  # noqa: F811
    w = held()
    TROUBLES[trouble](w)
    assert w.e.stops.paused() is None, w.e.stops.paused()
    assert state(w, N) == "EXECUTING"
    waits = w.e.parking.retry_of(w.e.graph.get_task(TaskId(N)))
    if trouble == "the system's fault twice":
        assert parked(w) and not waits and "STOPPED WITHOUT A SIGNAL" in step(w, N)["directive"]
        assert [r["node"] for r in w.e.tech_reports()] == [N, N]
    else:
        assert waits and not parked(w), (waits, parked(w))
    # …another's holder takes his node and hands it in
    assert step(w, B)["mine"] and not w.e.stops.parties_rest()
    w.accept(B, perform="chat")
    w.deliver(B)
    # …and the second performed node starts, the first's round not made again meanwhile
    n = w.began.count(N)
    w.accept(M, perform=EXEC)
    w.rounds(M)
    assert M in w.began and state(w, M) == "VALIDATING" and w.began.count(N) == n, w.began


def test_a_record_unread_because_its_place_is_down_is_the_places_trouble(held):  # noqa: F811
    """No fault of the system's: no report, no park — the round waits for the place."""
    w = held()
    unreadable_record(w)
    assert w.e.stops.paused() is None and not parked(w) and not w.e.tech_reports()
    assert w.e.parking.retry_of(w.e.graph.get_task(TaskId(N)))


def test_a_round_refused_where_it_runs_keeps_its_key_until_its_next_try(held):  # noqa: F811
    w = held()
    said, emit = [], w.e.emit_info
    w.e.emit_info = lambda src, msg, *a: (said.append(msg), emit(src, msg, *a))[1]
    w.refuses = "no unattended work here"
    w.rounds(N)
    for _ in range(3):
        w.rounds()
    assert w.began == [] and w.e.stops.paused() is None, w.e.stops.paused()
    assert sum(m.startswith(f"{N}: the round's call was refused") for m in said) == 1, said
