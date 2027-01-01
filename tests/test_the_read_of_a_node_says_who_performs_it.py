"""A node's read says who performs it (docs/notes/EXECUTION_IS_THE_PERFORMERS_DESIGN.md §E): `get_task` carries
`performed` once a consent to the version in force stands — by whom, where and from what commit as that ACCEPT's row says,
on which models as the usage ledger's executor rows since that consent say — and nothing before one. Read 2027-01-01: that a node was performed
by the system's executor stood in its ACCEPT's row alone, and no door served it."""
from __future__ import annotations

import time

import pytest

import gfso.mcp.text as X
import gfso.tools as T
import gfso.tools_llm as TL
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.core.graph.model import consent_in_force
from gfso.core.types import Stage, TaskId, consents_in
from gfso.roster import publish_the_workforce
from gfso.workspaces import choose_hands
from tests import test_a_holder_dispatches_its_work as H
from tests.support import REGISTER, criterion, make_engine
from tests.test_a_holder_dispatches_its_work import _project


@pytest.fixture(params=("memory", "sqlite"))
def e(tmp_path, request, monkeypatch):
    """A goal its holder was offered, in a project with two registered executors, over either store."""
    if request.param == "sqlite":
        monkeypatch.setattr(H, "make_engine", lambda **kw: make_engine(SqliteStorage(str(tmp_path / "g.db")), **kw))
    e, agents = _project(tmp_path, hands=None)
    agents.register("exec-2", "llm-executor", workdir=str(tmp_path), project="p")
    publish_the_workforce(e, agents.list())
    yield e
    e.stop()


def _ran(model, cost=1.0, **kw) -> dict:
    """A call's record as its provider keeps one that answered."""
    return {"model": model, "cost_usd": cost, "output_tokens": 1, **kw}


def _performed_once(e, model="opus"):
    """exec-1 accepted and one session of its ran on `model`, in a second of its own before the next act."""
    _accepted(e, perform="exec-1")
    e.record_llm_usage(Stage.EXECUTOR, [_ran(model)], TaskId("root"))
    assert _read(e)["performed"]["models"] == [model]
    time.sleep(1.1)                 # the ledger's stamp is a whole second


def _revise(e):
    out = TL.TOOLS["revise"](e, "root", spec={"description": "the goal, clearer", "accepted_risks": REGISTER,
                                              "criteria": [criterion("g", "G holds")]}, reason="spec_defect")
    e.wait_idle()
    assert not out.get("error"), out


def _row(e):
    return consent_in_force(e.graph, e.graph.get_task(TaskId("root")))[1]


def _accepted(e, **kw):
    out = TL.TOOLS["signal"](e, "root", "ACCEPT", "user", **kw)
    assert out.get("accepted"), out
    e.wait_idle()
    return _row(e)


def _read(e) -> dict:
    return TL.TOOLS["get_task"](e, "root")


def _said(e) -> str:
    """The same read as the agents' door words it."""
    return X.answer("get_task", _read(e), {"task_id": "root"}).text()


def test_a_consent_that_names_an_executor_reads_auto_with_its_name_place_and_models(e):
    """`perform=` an executor: its name, this host, and the models of its own sessions on this node alone, each once."""
    row = _accepted(e, perform="exec-1")
    assert _read(e)["performed"] == {"mode": "auto", "by": "exec-1", "execution": None, "models": [],
                                     **({"from": row.commit} if row.commit else {})}
    e.record_llm_usage(Stage.EXECUTOR, [_ran("opus"), _ran("haiku", 0.1), _ran("opus"), _ran("")], TaskId("root"))
    e.record_llm_usage(Stage.VALIDATOR, [_ran("a-validators")], TaskId("root"))
    e.record_llm_usage(Stage.CONSENT, [_ran("a-consents")], TaskId("root"))
    e.record_llm_usage(Stage.EXECUTOR, [_ran("another-nodes")], TaskId("other"))
    assert _read(e)["performed"]["models"] == ["opus", "haiku"], "what the ledger's executor rows of this node say"
    assert "performed auto by exec-1 on this host" in _said(e) and "models opus, haiku" in _said(e), _said(e)


def test_the_place_and_the_start_are_the_accepts_row(e):
    """The execution and the commit are what the row says; a row with no commit leaves `from` out."""
    row = _accepted(e, perform="exec-1")
    row.ran["execution"] = "box"
    object.__setattr__(row, "commit", "a" * 40)
    assert {k: _read(e)["performed"].get(k) for k in ("execution", "from")} == {"execution": "box", "from": "a" * 40}
    assert "performed auto by exec-1 in box from aaaaaaaaaaaa" in _said(e), _said(e)
    object.__setattr__(row, "commit", None)
    assert "from" not in _read(e)["performed"], "a row that records no start names none"


def test_a_registered_role_performing_its_own_node_reads_auto(e):
    """Its own sessions perform it, whether the row says so or is from before it did."""
    T.reassign(e, "root", "exec-1", agent="user")
    e.wait_idle()
    with consents_in("root", choose_hands(e, "root", None, "session")[1]):      # …as its own session sends it
        assert T.signal(e, "root", "ACCEPT", "exec-1").get("accepted")
    e.wait_idle()
    row = _row(e)
    assert row.ran["hands"] == "exec-1"
    assert (_read(e)["performed"]["mode"], _read(e)["performed"]["by"]) == ("auto", "exec-1")
    object.__setattr__(row, "ran", None)        # …a consent from before the row said it
    assert (_read(e)["performed"]["mode"], _read(e)["performed"]["by"]) == ("auto", "exec-1")


def test_a_consent_that_names_no_executor_reads_chat(e):
    """Its holder performs it in its chat, and no model of an executor's is named."""
    _accepted(e)
    done = _read(e)["performed"]
    assert (done["mode"], done["by"]) == ("chat", "user") and "models" not in done, done
    assert "performed chat by user" in _said(e), _said(e)


def test_a_version_nobody_consented_to_says_nothing(e):
    """No field before the first consent, none again once a revision installs a new version."""
    assert "performed" not in _read(e) and "performed" not in _said(e), "an offer is performed by nobody yet"
    _accepted(e, perform="exec-1")
    assert "performed" in _read(e)
    _revise(e)
    assert "performed" not in _read(e), "the consent was to the version before"


def test_a_revised_versions_models_are_not_said_of_the_one_in_force(e):
    """exec-1's session ran on the version before; exec-2, consenting to the new one, has run nothing yet."""
    _performed_once(e)
    _revise(e)
    _accepted(e, perform="exec-2")
    done = _read(e)["performed"]
    assert (done["by"], done["models"]) == ("exec-2", []), done
    e.record_llm_usage(Stage.EXECUTOR, [_ran("sonnet")], TaskId("root"))
    assert _read(e)["performed"]["models"] == ["sonnet"]


def test_a_reopened_nodes_earlier_models_are_not_said_of_its_new_consent(e):
    """A REOPEN asks a new consent, and what ran before it is that consent's no more."""
    _performed_once(e)
    assert T.signal(e, "root", "CANCEL", "user").get("accepted")
    e.wait_idle()
    assert T.signal(e, "root", "CONFIRM_CANCEL", "user").get("accepted")
    e.wait_idle()
    out = T.reopen(e, "root", agent="user")
    e.wait_idle()
    assert not (out or {}).get("error"), out
    _accepted(e, perform="exec-2")
    done = _read(e)["performed"]
    assert (done["by"], done["models"]) == ("exec-2", []), done


@pytest.mark.parametrize("ended", ("unavailable", "unauthorized"))
def test_a_call_that_never_ran_names_no_model(e, ended):
    """A refused call is booked with the model asked for, and ran on none."""
    _accepted(e, perform="exec-1")
    e.record_llm_usage(Stage.EXECUTOR, [{"model": "opus", "ended": ended, "error": "refused"}], TaskId("root"))
    assert _read(e)["performed"]["models"] == []
