"""A consent naming an executor while that executor's place cannot be made is refused, the lifts its sender makes named
(§12.16 ii), and nothing is written nor anything stopped: the chat may take the node itself.

CONTROLS: the refusal left to the verbs' wrapper (`in_chat.at_a_chats_place`) → no lift named; `Engine.place_down`
stopping whoever holds the work → the stop; the consent landing with no start → the row."""
from __future__ import annotations

import pytest

import gfso.in_chat as IC
from gfso.core.types import PlaceUnavailable
from tests.chat_held_project import B, DOWN, EXEC, N, held, stand, state, step  # noqa: F401
from tests.two_machines import store, two_repositories, world  # noqa: F401


@pytest.fixture
def down(held):  # noqa: F811
    """A node offered, its executor's container not answering as the consent makes its place."""
    w = held()
    w.ok("reassign", N, "user")
    assert state(w, N) == "OFFERED"

    def starts(engine, agents, task):
        if w.down:
            raise PlaceUnavailable("default", DOWN)
        return {}
    w.mp.setattr(IC, "consent_start", starts)
    w.down = True
    return w


def _written(w) -> tuple:
    return [vars(e) for e in w.e.audit_log()], dict(w.e.graph._storage._settings), state(w, N)


def test_it_is_refused_with_its_lifts_and_nothing_written(down):
    w, before = down, _written(down)
    out = w.door("signal", N, "ACCEPT", "user", perform=EXEC)
    assert not out.get("accepted") and out["refused"] and DOWN in out["error"]
    assert 'perform="chat"' in out["error"] and "once that place answers" in out["error"], out["error"]
    assert _written(w) == before and w.e.stops.paused() is None, w.e.stops.paused()


@pytest.mark.parametrize("lift", ["his own chat", "the place answers"])
def test_each_named_lift_takes_the_node(down, lift):
    w = down
    assert w.door("signal", N, "ACCEPT", "user", perform=EXEC).get("refused")
    w.down = lift == "his own chat"
    w.accept(N, perform="chat" if w.down else EXEC)
    assert state(w, N) == "EXECUTING" and w.e.stops.paused() is None


def test_a_partys_own_verb_that_meets_the_place_down_stops_nothing(down):
    """Any verb of a chat's: its answer says the place, the project goes on."""
    w = down
    w.mp.setattr("gfso.tools_llm._tools.signal", lambda *a, **k: (_ for _ in ()).throw(PlaceUnavailable("default", DOWN)))
    out = w.door("signal", B, "ACCEPT", "user", perform="chat")
    assert DOWN in out["error"] and w.e.stops.paused() is None, (out, w.e.stops.paused())
