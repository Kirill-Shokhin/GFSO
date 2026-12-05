"""Who accepts a goal is recorded by its go or moved by the person's own act, and nothing but his act moves it again
(docs/notes/MODE_ON_THE_NODE.md, step 2): an engine stopped and opened again on the same storage reads the same
acceptor. The legacy reading of a stored AUTO project (`Engine._the_system_party_where_auto_created`, correction 4)
stays for a database no build of this kind has opened — and only there.

Every root is made by a started engine, so the first start of a database by this build marks the reading done whatever
its record: a database whose first start under this build found no AUTO record holds no root an earlier build left to it.

CONTROL (run, red): mark the reading done only under the AUTO record (as a1cf6712 did) → both tests."""
from __future__ import annotations

import pytest

import gfso.tools as T
import gfso.tools_llm as TL
from gfso.config import PERSON, STANDING
from gfso.core.graph.model import issuer_moves_key
from gfso.core.types import AgentId, Mode, TaskId
from tests.support import make_engine
from tests.test_a_mode_holds_on_a_subtree import _call as _signed
from tests.test_the_go_only_adds_to_the_plan import GOAL, _plan

ROOT = TaskId("root")


@pytest.fixture(autouse=True)
def no_model(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("the system's planner was asked")
    monkeypatch.setattr(TL._planning, "author", refuse)
    monkeypatch.setattr(TL._decompose, "default_llm", lambda *a, **k: type("NoModel", (), {"calls": []})())


def _opened(storage):
    e = make_engine(storage, validate_signals=True, state_timeout=0)
    e.start()
    e.project_name = "p"
    e.workforce.publish_executor_pool({"exec-1": "p", "exec-2": "p"})
    return e


def _reopened(e):
    e.stop()
    return _opened(e._storage)


def test_the_acceptor_a_go_names_under_auto_survives_a_reopen():
    e = _opened(make_engine()._storage)
    e.set_mode(Mode.AUTO, None, AgentId(PERSON))
    out = _signed(STANDING, "auto_decompose", e, GOAL, spec=_plan(), assignee="exec-1", executor="exec-2", issuer=PERSON)
    assert not out.get("error") and str(e.graph.issuer_of(ROOT)) == PERSON, out
    e = _reopened(e)
    assert str(e.graph.issuer_of(ROOT)) == PERSON, "the reopen moved the acceptor the go named"
    assert not e._storage.get_setting(issuer_moves_key(ROOT))
    e.stop()


def test_the_persons_own_move_of_the_acceptor_survives_a_reopen():
    e = _opened(make_engine()._storage)
    e.set_mode(Mode.AUTO, None, AgentId(PERSON))
    _signed(STANDING, "auto_decompose", e, GOAL, spec=_plan(), assignee="exec-1", executor="exec-2")
    T.reassign(e, "root", issuer=PERSON)
    assert str(e.graph.issuer_of(ROOT)) == PERSON
    e = _reopened(e)
    assert str(e.graph.issuer_of(ROOT)) == PERSON, "the reopen reversed the person's own act"
    e.stop()

