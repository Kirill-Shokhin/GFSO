"""A PROJECT WHOSE LIVE NODES REGISTERED EXECUTORS HOLD STOPS ON ITS OWN TROUBLE, built as the server builds one: its engine
the registry's (`runtime.ProjectRegistry`), its roles registered at the door, its rounds its own dispatcher's. Nothing
answers for the roster, the question the stops ask or a stop; the place's refusal and the model's CLI alone are stand-ins.

CONTROL, each red: `Engine.a_machine_holds` answering False; the roster published by neither the door, the opening nor a
round."""
from __future__ import annotations

import pytest

import gfso.tools as T
import gfso.tools_llm as TL
from gfso import config
from gfso.adapters import execution as E
from gfso.adapters import worktrees as W
from gfso.core.types import PlaceUnavailable, TaskId
from gfso.delegate import ensure_dispatcher
from gfso.runtime import ProjectRegistry
from tests.chat_held_project import refused
from tests.cli_stand import stand  # noqa: F401 — a fixture
from tests.support import REGISTER, criterion, quiet, until
from tests.test_a_read_does_not_wake_a_project import _all_closed
from tests.test_a_server_start_holds_every_project_that_stood import home  # noqa: F401 — a fixture

pytestmark = pytest.mark.real_consent
DOWN = "docker daemon is not running"


@pytest.fixture
def server(home, stand, monkeypatch):  # noqa: F811
    """A server's registry whose host runs dispatched work on its person's word."""
    config.set_local_agents(True, "user")
    monkeypatch.setattr(E.LocalExecution, "which", lambda self, program: program)
    reg = ProjectRegistry()
    yield reg
    _all_closed(reg)


def _did(e, verb, *a, **kw):
    out = TL.TOOLS[verb](e, *a, **kw)
    e.wait_idle()
    first = out[0] if isinstance(out, list) else out
    assert not first.get("error") and not first.get("refused"), out


def _stands(server, home, split=False):  # noqa: F811
    """Project `p` under its person's stop, its goal `r` held by a registered executor — `split`: over one part, a
    person's, so the one round due is the consent to the whole."""
    e = server.engine("p")
    _did(e, "register_agent", "p-exec", "llm-executor", workdir=str(home / "work"))
    e.stops.pause("user", "")
    _did(e, "create_task", "r", {"description": "top", "criteria": [criterion("t")]}, assignee="p-exec")
    if split:
        # …its holder's move, which the system makes past the doors
        T.decompose(e, "r", [{"task_id": "g", "spec": {"description": "g", "criteria": [criterion("m")]},
                              "assignee": "user", "covers": ["t"]}], accepted_risks=REGISTER, agent="p-exec")
        e.wait_idle()
        assert e.graph.get_active_children(TaskId("r"))
    return e


def _stopped(e) -> dict:
    """The system's stop once the person started it and a pass of its dispatcher met the trouble."""
    e.stops.resume("user")
    d = ensure_dispatcher(e)
    d.dispatch_once()
    until(lambda: e.stops.paused() or quiet(d))
    assert (stop := e.stops.paused()), "its trouble stopped nothing"
    assert stop["by"] == "system", stop
    return stop


def test_the_question_reads_the_roster_the_server_gives(server, home):  # noqa: F811
    """A registered executor's goal is a machine's, a person's beside it on the same server is not — and so each reads to
    the next server, which opened the record and ran no round of it."""
    _stands(server, home)
    _did(server.engine("q"), "create_task", "r", {"description": "mine", "criteria": [criterion("c")]})
    asked = lambda reg: [reg.engine(n, create=False, wake=False).a_machine_holds() for n in "pq"]  # noqa: E731
    assert asked(server) == [True, False]
    _all_closed(server)
    again = ProjectRegistry()
    try:
        assert asked(again) == [True, False]
    finally:
        _all_closed(again)


@pytest.mark.parametrize("met_by", ["consent", "round"])
def test_its_place_down_stops_it(server, home, monkeypatch, met_by):  # noqa: F811
    """A whole's holder is asked its consent, a leaf's starts its round: each makes its node's place first."""
    met = []

    def down(base, place, *a, **k):
        met.append(place)
        raise PlaceUnavailable("box", DOWN)
    monkeypatch.setattr(W, "ensure", down)
    monkeypatch.setattr(E.LocalExecution, "unavailable", lambda self, storage=False: DOWN)
    stop = _stopped(_stands(server, home, split=met_by == "consent"))
    assert met and stop["place"] == "box" and DOWN in stop["why"], stop


def test_an_accounts_limit_met_by_a_round_stops_it(server, home, stand):  # noqa: F811
    _, began, cli = stand
    cli["script"] = refused("usage_limit_reached", "You've hit your session limit")
    stop = _stopped(_stands(server, home))
    assert began and "usage limit" in stop["why"] and stop["until"], stop
