"""Where no machine holds or issues a live node, a session's stream that nothing read at its end leaves its move to its
node's issuer and stops nobody, a server's hold standing or none; one found forged is an attack, and stops the project.

CONTROLS: `SessionCalls.held(stop=True)` for both (`sessions._by_the_log`) → the first case; the stop made where the stream
is noted (`sessions.unread_streams`) → the second; a hold read there as a person's stop → the hold's. A forged one is
stopped for twice, by its round and by the booking of its call (`Engine.record_llm_usage`, `unrecorded`): the last goes
red with both gone."""
from __future__ import annotations

import pytest

from gfso.core.types import TaskId
from gfso.engine import unread
from gfso.engine.validation import HELD_AT_START, is_a_hold
from tests.chat_held_project import B, EXEC, M, N, UNREAD, forged, held, stand, state, step, unread_again  # noqa: F401
from tests.two_machines import store, two_repositories, world  # noqa: F401


@pytest.mark.parametrize("hold", [False, True], ids=["running", "under a server's hold"])
@pytest.mark.parametrize("how", UNREAD)
def test_it_holds_its_node_alone(held, how, hold):  # noqa: F811
    w = held()
    if hold and how == "its server died":
        w.e.stops.pause("system", HELD_AT_START, hold=True)
    UNREAD[how](w)
    if hold and how != "its server died":
        w.e.stops.pause("system", HELD_AT_START, hold=True)
        w.rounds()
    assert is_a_hold(w.e.stops.paused()) if hold else w.e.stops.paused() is None, w.e.stops.paused()
    barred = unread.blocker(w.e.graph, TaskId(N))
    assert state(w, N) == "VALIDATING" and barred["ended"] and barred["noted"], barred
    assert "re-ASSIGN it as it stands" in str(w.door("next_steps", actor="user")) and step(w, N)["mine"]
    assert not w.door("signal", N, "PASS", "user", confirm=True).get("accepted"), "nothing is settled on it"
    w.accept(B, perform="chat")
    if not hold:
        w.accept(M, perform=EXEC)
        w.rounds(M)
        assert M in w.began
    w.ok("reassign", N, "user")
    assert unread.blocker(w.e.graph, TaskId(N)) is None and state(w, N) == "OFFERED", "its issuer's own move ends it"


@pytest.mark.parametrize("machine", [None, "holds", "issues"])
def test_one_unread_again_after_the_systems_own_re_issue(held, machine):  # noqa: F811
    """Held alone where people hold the project; a machine's stops, naming the move. CONTROL: the question dropped from
    `SessionCalls.round` → the first."""
    w = held(machine)
    unread_again(w)
    assert state(w, N) == "VALIDATING" and unread.blocker(w.e.graph, TaskId(N))["noted"]
    stop = w.e.stops.paused()
    assert f"{N}: DELIVER by user" in stop["why"] and w.e.stops.held_for_a_person() if machine else stop is None, stop


def test_a_forged_one_stops_the_project(held):  # noqa: F811
    w = held()
    forged(w)
    assert w.e.stops.held_for_a_person() and "did not come through the system's shell" in w.e.stops.paused()["why"]
    assert state(w, N) == "VALIDATING" and unread.blocker(w.e.graph, TaskId(N))["noted"]
