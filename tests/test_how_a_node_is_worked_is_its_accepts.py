"""HOW A NODE IS WORKED IS ITS OWN (docs/notes/MODE_ON_THE_NODE.md, step 3; §10.4: autonomy is per task and role, not a
global mode). Its executor writes it with its ACCEPT — `perform="chat"`, or a registered executor whose clean session the
system starts in its name — and a new version is a new ACCEPT, the choice made again. Until it consents, its name gives
the default. Two nodes of one holder, one in its chat, the other by a session: the session's moves are signed by Del."""
from __future__ import annotations

import pytest

import gfso.tools as T
import gfso.tools_llm as TL
import gfso.workspaces as WS
from gfso import config
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.core.types import PlaceUnavailable, Signal, State, TaskId
from gfso.engine.validation import hands_at
from gfso.roster import default_agents, publish_the_workforce
from gfso.runtime import ProjectRegistry
from gfso.workspaces import choose_hands
from tests.support import REGISTER, a_repository, criterion, make_engine
from tests.test_a_holder_dispatches_its_work import _LLM, _dispatcher, _pass, _project, _state


def _two_parts(e):
    """The goal its holder takes in its chat, cut into two parts it holds itself: `root.a`, `root.b`."""
    assert TL.TOOLS["signal"](e, "root", "ACCEPT", "user", perform="chat").get("accepted")
    e.wait_idle()
    T.decompose(e, "root", [{"task_id": k, "covers": ["g"], "spec": {"description": f"part {k}",
                                                                     "criteria": [criterion(k[-1], f"{k} holds")]}}
                            for k in ("root.a", "root.b")], accepted_risks=REGISTER, agent="user")
    e.wait_idle()
    assert [_state(e, k) for k in ("root.a", "root.b")] == [State.OFFERED] * 2


def _hands(e, tid):
    return hands_at(e.graph, e.graph.get_task(TaskId(tid)))


def test_two_nodes_of_one_holder_one_in_its_chat_the_other_by_a_session_signed_by_del(tmp_path):
    e, agents = _project(tmp_path, hands=None)
    _two_parts(e)
    ran, llm = [], _LLM()
    d = _dispatcher(e, agents, ran, llm)
    assert TL.TOOLS["signal"](e, "root.a", "ACCEPT", "user", perform="chat").get("accepted")
    assert TL.TOOLS["signal"](e, "root.b", "ACCEPT", "user", perform="exec-1").get("accepted")
    _pass(e, d)
    assert ran == [("root.b", "user")], f"one session, for the node whose ACCEPT chose it: {ran}"
    assert _state(e, "root.a") == State.EXECUTING, "the node its holder works in its chat starts nothing"
    moves = [x for x in e._audit.get_entries() if x.task_id == TaskId("root.b") and not x.rejected
             and x.signal in (Signal.ACCEPT, Signal.DELIVER)]
    assert {str(x.source) for x in moves} == {"user"} and Signal.DELIVER in {x.signal for x in moves}, (
        "the session's delivery is signed by Del, the node's holder")
    steps = {s["task_id"]: s for s in TL.TOOLS["next_steps"](e)["steps"]}
    assert "PERFORMED BY" not in steps["root.a"]["directive"]




def test_a_new_version_is_a_new_accept_and_the_choice_is_made_again(tmp_path):
    e, _ = _project(tmp_path, hands=None)
    _two_parts(e)
    assert TL.TOOLS["signal"](e, "root.a", "ACCEPT", "user", perform="exec-1").get("accepted")
    assert _hands(e, "root.a") == "exec-1"
    out = TL.TOOLS["revise"](e, "root.a", spec={"description": "part root.a, clearer",
                                                "criteria": [criterion("a", "root.a holds")]}, reason="spec_defect")
    e.wait_idle()
    assert not out.get("error") and _state(e, "root.a") == State.OFFERED, out
    assert _hands(e, "root.a") is None, "the consent to the old version chooses nothing for the new one"
    assert TL.TOOLS["signal"](e, "root.a", "ACCEPT", "user", perform="chat").get("accepted")
    assert _hands(e, "root.a") is None


def test_a_choice_that_names_no_executor_is_refused_and_writes_nothing(tmp_path):
    e, _ = _project(tmp_path, hands=None)
    _two_parts(e)
    for bad in ("val-1", "nobody"):
        out = TL.TOOLS["signal"](e, "root.a", "ACCEPT", "user", perform=bad)
        assert out.get("refused") and "exec-1" in out["error"], out
    out = TL.TOOLS["signal"](e, "root.a", "BLOCK", "user", reason="x", perform="chat")
    assert out.get("refused") and "ACCEPT" in out["error"], out
    assert _state(e, "root.a") == State.OFFERED and _hands(e, "root.a") is None


def test_an_accept_that_does_not_land_leaves_the_choice_as_it_stood(tmp_path):
    e, _ = _project(tmp_path, hands=None)
    _two_parts(e)
    out = TL.TOOLS["signal"](e, "root.a", "ACCEPT", "someone-else", perform="exec-1")
    e.wait_idle()
    assert not out.get("accepted"), out
    assert _hands(e, "root.a") is None


def test_another_projects_executor_is_refused_and_not_offered(tmp_path):
    """The roster is the server's, the performer this project's. CONTROL: the pool unread — accepted, its session run in
    the other project's directory."""
    e, agents = _project(tmp_path, hands=None)
    agents.register("elsewhere", "llm-executor", workdir=str(tmp_path), project="another")
    publish_the_workforce(e, agents.list())
    _two_parts(e)
    out = TL.TOOLS["signal"](e, "root.a", "ACCEPT", "user", perform="elsewhere")
    assert out.get("refused") and "(exec-1)" in out["error"] and "`chat`" in out["error"], out
    assert _state(e, "root.a") == State.OFFERED and _hands(e, "root.a") is None


def test_an_executor_this_host_will_not_run_is_refused_at_the_consent(tmp_path, monkeypatch):
    """Accepted, its first round stopped the whole project. The lift is the holder's own: its chat. CONTROL: the
    execution unasked — EXECUTING with nobody to work it."""
    e, _ = _project(tmp_path, hands=None)
    _two_parts(e)
    monkeypatch.setattr(config, "local_agents", lambda: False)
    out = TL.TOOLS["signal"](e, "root.a", "ACCEPT", "user", perform="exec-1")
    assert out.get("refused") and "unattended" in out["error"] and 'perform="chat"' in out["error"], out
    assert _state(e, "root.a") == State.OFFERED and _hands(e, "root.a") is None
    assert TL.TOOLS["signal"](e, "root.a", "ACCEPT", "user", perform="chat").get("accepted")


def test_an_executor_whose_workdir_is_gone_is_refused_at_the_consent(tmp_path, monkeypatch):
    """Accepted, no round of it ever started, and its holder was told not to build it himself until the deadline. Put
    back, the same ACCEPT is taken. CONTROL: the workdir unasked — EXECUTING with nobody to work it."""
    e, _ = _project(tmp_path, hands=None)
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "agents.json"))
    _two_parts(e)
    there, gone = tmp_path / "work", tmp_path / "moved"
    a_repository(there)
    default_agents().register("exec-2", "llm-executor", workdir=str(there), project="p")
    publish_the_workforce(e, default_agents().list())
    there.rename(gone)
    out = TL.TOOLS["signal"](e, "root.a", "ACCEPT", "user", perform="exec-2")
    assert out.get("refused") and f"{there} is not a directory" in out["error"] and 'perform="chat"' in out["error"], out
    assert _state(e, "root.a") == State.OFFERED and _hands(e, "root.a") is None
    gone.rename(there)
    assert TL.TOOLS["signal"](e, "root.a", "ACCEPT", "user", perform="exec-2").get("accepted")


def test_a_consent_that_stands_is_answered_so_whatever_its_executor_became(tmp_path, monkeypatch):
    """A repeat sends nothing, so nothing of it is refused. CONTROL: the refusal returned before the log is asked —
    «nothing was sent», with a chat offered that a standing ACCEPT does not take."""
    e, _ = _project(tmp_path, hands=None)
    _two_parts(e)
    assert TL.TOOLS["signal"](e, "root.a", "ACCEPT", "user", perform="exec-1").get("accepted")
    e.wait_idle()
    monkeypatch.setattr(config, "local_agents", lambda: False)
    out = TL.TOOLS["signal"](e, "root.a", "ACCEPT", "user", perform="exec-1")
    assert out.get("accepted") and "ACCEPT stands" in out["already"], out
    assert _hands(e, "root.a") == "exec-1"


def test_right_after_a_server_start_the_projects_executor_is_taken(tmp_path, monkeypatch):
    """Before any dispatcher's round the opening itself publishes who works here. CONTROL: the roster unpublished at the
    opening (`runtime`) — refused, none registered."""
    monkeypatch.setenv("GFSO_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("GFSO_PROJECT", raising=False)
    e = make_engine(storage=SqliteStorage(str(tmp_path / "mine.db")))
    e.start()
    T.create_task(e, "root", {"description": "goal", "criteria": [criterion("g")]}, assignee="user", agent="user")
    e.wait_idle()
    e.stop()
    e.graph._storage.close()
    a_repository(tmp_path / "work")
    default_agents().register("mine-exec", "llm-executor", workdir=str(tmp_path / "work"), project="mine")
    again = ProjectRegistry().engine("mine", wake=False)
    try:
        assert choose_hands(again, "root", "mine-exec")[0] is None
    finally:
        again.stop()


def test_an_executor_of_no_project_is_taken_beside_the_projects_own(tmp_path):
    """Registered to none it is shared by design: the project's own are who a mode picks first, not the only ones its
    holder may name. CONTROL: the picking pool read as the whole — refused as «another project's»."""
    e, agents = _project(tmp_path, hands=None)
    agents.register("lib", "llm-executor", workdir=str(tmp_path))
    publish_the_workforce(e, agents.list())
    _two_parts(e)
    assert "(exec-1, lib)" in TL.TOOLS["signal"](e, "root.a", "ACCEPT", "user", perform="nobody")["error"]
    assert TL.TOOLS["signal"](e, "root.a", "ACCEPT", "user", perform="lib").get("accepted")
    assert _hands(e, "root.a") == "lib"


@pytest.mark.parametrize("ends, says", [
    (PlaceUnavailable("this host", "its volumes stand and no role declares them"), "no role declares them"),
    (KeyError("default"), "'default' this project's roles name is not declared in"), (ValueError("line 1: not JSON"), "does not read")])
def test_a_place_that_cannot_be_told_is_refused_with_its_lift(tmp_path, monkeypatch, ends, says):
    """CONTROL: any of the three let out of the consent — an ACCEPT answered by a fault, its chat not named."""
    e, _ = _project(tmp_path, hands=None)
    _two_parts(e)

    def _ends(engine, agents=None):
        raise ends
    monkeypatch.setattr(WS, "execution_of", _ends)
    out = TL.TOOLS["signal"](e, "root.a", "ACCEPT", "user", perform="exec-1")
    assert out.get("refused") and says in out["error"] and 'perform="chat"' in out["error"], out
    assert _state(e, "root.a") == State.OFFERED and _hands(e, "root.a") is None
