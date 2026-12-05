"""HOW A NODE IS WORKED IS ITS OWN (docs/notes/MODE_ON_THE_NODE.md, step 3; §10.4: autonomy is per task and role, not a
global mode). Its executor writes it with its ACCEPT — `perform="chat"`, or a registered executor whose clean session the
system starts in its name — and a new version is a new ACCEPT, the choice made again. Until it consents, its name gives
the default. Two nodes of one holder, one in its chat, the other by a session: the session's moves are signed by Del."""
from __future__ import annotations

import gfso.tools as T
import gfso.tools_llm as TL
from gfso.core.types import Signal, State, TaskId
from gfso.engine.validation import hands_at
from tests.support import REGISTER, criterion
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


def test_an_accept_overrides_the_names_default_and_its_absence_keeps_it(tmp_path):
    e, agents = _project(tmp_path, hands="exec-1")
    _two_parts(e)
    assert _hands(e, "root.a") == "exec-1", "before consent the name gives the default"
    TL.TOOLS["signal"](e, "root.a", "ACCEPT", "user", perform="chat")
    TL.TOOLS["signal"](e, "root.b", "ACCEPT", "user")
    e.wait_idle()
    assert (_hands(e, "root.a"), _hands(e, "root.b")) == (None, "exec-1")
    ran = []
    _pass(e, _dispatcher(e, agents, ran))
    assert set(ran) == {("root.b", "user")}, ran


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
