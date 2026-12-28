"""No project mode is set (§10.4: "autonomy is a per-task, per-role property, not a global mode"): who holds a goal is
a fact of the plan its go is given on — a plan the system's planner wrote is held by a system executor and accepted by
the system party for the person; one handed in by hand, by its caller — and who accepts a goal follows its holder's kind.
A goal told in words reaches its root's verdict under the system's own holding with no mode ever set."""
from __future__ import annotations
from gfso.engine.validation import project_mode

import contextlib
import copy
import json
import re

import anyio
import pytest
from mcp.shared.memory import create_connected_server_and_client_session

import gfso.tools as T
import gfso.tools_llm as TL
from gfso.config import PERSON, STANDING, SYSTEM
from gfso.core.types import State, TaskId
from gfso.decompose import artifact as A
from gfso.engine import frontier as F
from gfso.mcp import protocol as P
from gfso.mcp.server import create_server
from gfso.roster import AgentRegistry, publish_the_workforce
from tests.engines import _engine
from tests.support import REGISTER, a_repository, criterion, first_step, make_engine, written
from tests.test_a_mode_holds_on_a_subtree import _as
from tests.test_an_agent_works_under_its_own_name import AGENT
from tests.test_one_session_carries_a_scope import _LLM, _Validator, _delivered, _dispatcher, _drive


def test_a_goal_a_machine_holds_is_accepted_by_the_system_party_and_one_a_person_holds_by_him():
    e = _engine()
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds")]},
                           assignee="exec-1")
    assert str(e.graph.issuer_of(TaskId("root"))) == SYSTEM, "a machine holding the goal accepts it as its own"
    assert str(e.goal_issuer("engineering")) == PERSON and str(e.goal_issuer("exec-2")) == SYSTEM


GOAL = "Make g hold, part a then part b."
#: the split the system's planner writes, both parts and their whole within one session of its executor
_SPLIT = {"name": "g", "root_criteria": [criterion("g", "G holds")],
          "subtasks": [{"id": i, "name": i, "description": f"part {i}", "volume": "~40 lines, 2 checks",
                        "fits_one_session": True, "criteria": [criterion(f"{i}_ok", f"{i} holds")]} for i in "ab"],
          "mappings": [{"criterion": "g", "child_id": "a"}, {"criterion": "g", "child_id": "b"}],
          "deps": [{"from": "a", "to": "b", "glue": "b reads what a wrote"}],
          "accepted_risks": REGISTER, "scope": [], "whole_volume": "~80 lines, 5 checks", "whole_fits_one_session": True}


def test_a_goal_told_in_words_is_held_by_the_system_and_reaches_its_verdict_with_no_mode_set(tmp_path, monkeypatch):
    """The person's path as the server serves it: `act_as("user")`, `plan(request)`, `auto_decompose(plan=path)` naming
    no holder. The plan is the system planner's, so an executor holds the goal and the system party accepts it: a session
    is dispatched and the root reaches PASS. Read off a record, the goal was the person's own, self-assigned: no session,
    no verdict."""
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    e.project_name = "p"
    a_repository(tmp_path)
    agents = AgentRegistry(path=str(tmp_path / "agents.json"))
    for aid, kind in (("exec-1", "llm-executor"), ("exec-2", "llm-executor"), ("val-1", "llm-validator")):
        agents.register(aid, kind, workdir=str(tmp_path), project="p")
    publish_the_workforce(e, agents.list())
    monkeypatch.setattr(TL._planning, "author", lambda *a, **k: A.render(GOAL, copy.deepcopy(_SPLIT)))
    monkeypatch.setattr(TL, "checks_over_the_base", lambda *a, **k: {})
    with _as(STANDING):
        path = written(TL.plan, e, GOAL)["path"]
        out = TL.auto_decompose(e, plan=path)
    assert not out.get("error") and not out.get("refused"), out
    e.wait_idle()
    assert project_mode(e.graph) is None
    root = e.graph.get_task(TaskId("root"))
    assert str(root.assignee) in ("exec-1", "exec-2") and str(e.graph.issuer_of(root.id)) == SYSTEM, \
        (root.assignee, e.graph.issuer_of(root.id))
    executor = _LLM(_delivered("root.a", "root.b", "root"))
    _drive(e, _dispatcher(e, agents, executor, _Validator(e), []),
           lambda: e.graph.get_state(TaskId("root")) == State.DONE)
    assert executor.calls, "no session was dispatched"
    assert e.graph.get_state(TaskId("root")) == State.DONE and e.get_exec_verdict(TaskId("root"))["verdict"] == "PASS"
    e.stop()


def test_an_agent_working_in_its_chat_writes_its_own_plan_and_the_persons_request_is_planned(monkeypatch):
    """Whether the system's planner writes a plan is read off who holds the work: an agent whose own connection took its
    name works in its chat and fills the plan with the person; the person's own request is the planner's."""
    asked = []
    monkeypatch.setattr(TL._planning, "author", lambda *a, **k: asked.append(a) or "")
    monkeypatch.setattr(TL, "_plan_written", lambda text, *_: {"path": "written"})
    monkeypatch.setattr(TL, "_PLANNING", {})
    e = _engine()
    e.performs_in_chat(AGENT.name)
    with _as(AGENT):
        out = TL.plan(e, GOAL)
    assert not asked and out.get("yours"), out
    with _as(STANDING):
        written(TL.plan, e, GOAL)
    assert asked, "the person's request is the system planner's to write"


def test_a_machines_part_estimated_past_one_session_owes_its_split_with_no_record():
    """What a project's mode once answered whole is read off the node: a part a machine holds, estimated larger than one
    session of its executor, owes its split (§3.7, §11.5) — the system splits it, so the refusal has its lift."""
    e = _engine()
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds")]},
                           assignee="exec-1")
    T.TOOLS["decompose"](e, "root", [{"task_id": "kid", "covers": ["g"], "spec": {
        "description": "a part", "criteria": [criterion("k", "K holds")]}}], accepted_risks=REGISTER)
    e.wait_idle()
    e.record_session_fit(TaskId("kid"), "four passes", False)
    assert project_mode(e.graph) is None and e.split_owed(TaskId("kid")) is not None


def test_the_empty_graphs_step_asks_for_no_mode():
    """The first thing a session is told on an empty project is the one act — plan, read, go — and no choice of a mode."""
    said = first_step(_engine())["directive"]
    assert "auto_decompose(plan=path)" in said and "mode" not in said.lower(), said


#: what asks a client for a project mode: naming one to set, recommending one, or saying none is set
ASKS_A_MODE = re.compile(r"""set_mode\(\s*["'](?:auto|semi|solo)|No mode set|`(?:auto|semi|solo)`|perform=["']in_chat|"""
                         r"""\b(?:solo|semi)\b|the three modes|under a mode|with no mode""", re.I)


def test_nothing_served_asks_for_a_project_mode():
    """Its instructions to every kind of client and its reference, each verb's description, and the empty graph's step
    ask no mode: who holds a node is read off the node (§10.4)."""
    async def listed():
        async with create_connected_server_and_client_session(create_server(_engine())._mcp_server) as session:
            return (await session.list_tools()).tools
    served = {f"instructions ({k})": P.instructions(k) for k in P.BY_KIND} | {"reference": P.TEXT}
    served |= {f"verb {t.name}": json.dumps([t.description, t.inputSchema], ensure_ascii=False) for t in anyio.run(listed)}
    served["the empty graph's step"] = first_step(_engine())["directive"]
    asked = {where: m.group(0) for where, text in served.items() if (m := ASKS_A_MODE.search(text))}
    assert not asked, asked


def _his_seam_to_his_agent():
    """The person's go hands his root to his agent working in its chat: a top he issues, his words its goal."""
    e = _engine()
    e.performs_in_chat(AGENT.name)
    with _as(STANDING):
        out = TL.auto_decompose(e, GOAL, spec=copy.deepcopy(_SPLIT), assignee=AGENT.name, user_said="his own words")
    assert not out.get("error") and not out.get("refused"), out
    e.wait_idle()
    return e


def test_at_the_top_he_issues_his_agents_words_are_never_his_goal():
    """§10.1: the goal's words are the issuer's, the person's own act — never his agent's, wherever the stream's top
    lies. His agent's go and its request at the root he issued to it are heard as no word of his."""
    e = _his_seam_to_his_agent()
    root = e.graph.get_task(TaskId("root"))
    with _as(AGENT), contextlib.suppress(ValueError):      # …a new cut of his goal is his alone: refused or not,
        TL.auto_decompose(e, root_id="root", spec=copy.deepcopy(_SPLIT), user_said="the agent wants this now")
    with _as(AGENT):                                     # …no word of it is his
        TL.plan(e, "the agent's own request", root_id="root")
    said = e.persons_words(e.graph.get_task(root.id))
    assert "his own words" in said, said
    assert not {"the agent wants this now", "the agent's own request"} & set(said), said


def test_a_plan_his_agent_hands_in_at_the_root_he_issued_maps_onto_his_contract():
    """The contract at a top is its issuer's: a plan his agent hands in there whose root criteria are other than his is
    refused by the go (`off_its_contract`) — the root a top like any other."""
    e = _his_seam_to_his_agent()
    other = copy.deepcopy(_SPLIT)
    other["root_criteria"] = [criterion("g", "G, as the agent would have it")]
    with _as(AGENT):
        out = TL.plan(e, plan=A.render(GOAL, other), root_id="root")
    assert out["refused_by_the_go"], out


def test_with_one_executor_the_go_on_a_plan_with_seamed_parts_is_refused_with_its_lift(monkeypatch):
    """§10.3: a goal the system holds splits into parts another of its executors holds — one executor alone would hold
    and issue every part, no seam between. The go is refused before anything is built, the lift named: a second
    executor, or the parts' holder."""
    monkeypatch.setattr(TL._planning, "author", lambda *a, **k: A.render(GOAL, _seamed()))
    monkeypatch.setattr(TL, "checks_over_the_base", lambda *a, **k: {})
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    e.project_name = "p"
    e.workforce.publish_executor_pool({"exec-1": "p"})
    e.workforce.publish_roster({"exec-1": "llm-executor"})
    with _as(STANDING):
        path = written(TL.plan, e, GOAL)["path"]
        with pytest.raises(ValueError, match="second executor.*executor="):
            TL.auto_decompose(e, plan=path)
    assert not e.all_tasks() and not e.graph.setting("issuer:root"), "nothing is built, no acceptor left behind"


def _seamed() -> dict:
    """`_SPLIT` estimated past one session: each part its own seam."""
    split = copy.deepcopy(_SPLIT)
    split["whole_fits_one_session"] = False
    return split


def test_a_refusal_says_its_rule_by_the_node_never_by_a_mode():
    """What a door refuses is said by the node and its sides (§10.4): the go another name may give, and a part inside a
    stream given to a third party."""
    e = _engine()
    e.performs_in_chat(AGENT.name)
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds")]},
                           assignee=AGENT.name)
    with pytest.raises(ValueError) as inside:
        e.del_by_mode("root", "exec-2")
    said = {"the go": T.not_the_persons_go("auto_decompose"), "a part inside a stream": str(inside.value)}
    assert not {k: v for k, v in said.items() if re.search(r"\bmode\b|\bsolo\b", v)}, said


def test_only_the_person_signing_it_records_a_word_as_his():
    """The probe: his agent working in its chat asks the go on a request in its own wording — nothing is heard, a file to
    fill is its answer; then his go hands the goal to it with his words. The goal reads his description and his words
    alone (§10.1: the goal's words are its issuer's act)."""
    e = _engine()
    e.performs_in_chat(AGENT.name)
    with _as(AGENT):
        assert TL.auto_decompose(e, request="the agent's own wording").get("yours")
    with _as(STANDING):
        out = TL.auto_decompose(e, GOAL, spec=copy.deepcopy(_SPLIT), assignee=AGENT.name, user_said="his words")
    assert not out.get("error") and not out.get("refused"), out
    assert e.persons_words(e.graph.get_task(TaskId("root"))) == [GOAL, "his words"]


def test_the_chats_answers_lead_to_his_go_naming_his_agent_the_goals_holder():
    """§10.1: the go is the goal's issuer's act. His agent working in its chat is told, at every answer of its path,
    that the go is his — sent by him, the agent named as the goal's holder; the go the agent gives itself is refused with
    that same lift; followed as told, the goal is the agent's, the person its issuer."""
    e = _engine()
    e.performs_in_chat(AGENT.name)
    lift = f"auto_decompose(plan=<its path>, assignee='{AGENT.name}')"
    with _as(AGENT):
        assert lift in TL.plan(e, GOAL)["say"]
        handed = TL.plan(e, plan=A.render(GOAL, {**copy.deepcopy(_SPLIT), "name": "its own"}))   # …no planner read it
        assert lift in handed["say"] and 'act_as("user")' in handed["say"], handed["say"]
        with pytest.raises(ValueError, match=re.escape(lift)):
            TL.auto_decompose(e, plan=handed["path"])
    with _as(STANDING):
        out = TL.auto_decompose(e, plan=handed["path"], assignee=AGENT.name)
    assert not out.get("error") and not out.get("refused"), out
    root = e.graph.get_task(TaskId("root"))
    assert (str(root.assignee), str(e.graph.issuer_of(root.id))) == (AGENT.name, PERSON)


def test_a_go_its_build_refuses_leaves_no_acceptor_behind(monkeypatch):
    """The acceptor a go records lives only with the root it was written for: a go the build refuses leaves none, and
    the person's own goal for his agent made after it is his to accept (§10.1)."""
    hollow = copy.deepcopy(_SPLIT)
    hollow["root_criteria"] = [{"name": "g", "description": "G holds"}]          # …a criterion that pins no check
    monkeypatch.setattr(TL._planning, "author", lambda *a, **k: A.render(GOAL, hollow))
    monkeypatch.setattr(TL, "checks_over_the_base", lambda *a, **k: {})
    e = _engine()
    with _as(STANDING):
        path = written(TL.plan, e, GOAL)["path"]
        with contextlib.suppress(ValueError):
            out = TL.auto_decompose(e, plan=path)
            assert out.get("error") or out.get("refused"), out
        assert not e.all_tasks(), "the go was meant to be refused"
        T.TOOLS["create_task"](e, "root", {"description": "his goal", "criteria": [criterion("g", "G holds")]},
                               assignee=AGENT.name)
    assert str(e.graph.issuer_of(TaskId("root"))) == PERSON


def test_a_move_another_holds_is_said_by_who_holds_it_on_the_node():
    """A step held by the role the system makes it in says who holds that move on the node, no project mode."""
    said = str(F.said("HELD_BY_MODE", held="exec-1"))
    assert "exec-1" in said and not re.search(r"\bmode\b", said), said


def test_a_go_that_fails_anywhere_before_its_build_leaves_no_acceptor_behind(monkeypatch):
    """Not only the build: a go that raises on its way to it — here hearing its words — records no acceptor either."""
    monkeypatch.setattr(TL._planning, "author", lambda *a, **k: A.render(GOAL, copy.deepcopy(_SPLIT)))
    monkeypatch.setattr(TL, "checks_over_the_base", lambda *a, **k: {})
    monkeypatch.setattr(TL, "_heard_at_the_go", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("on its way")))
    e = _engine()
    with _as(STANDING):
        path = written(TL.plan, e, GOAL)["path"]
        with pytest.raises(RuntimeError, match="on its way"):
            TL.auto_decompose(e, plan=path)
    assert not e.all_tasks() and not e.graph.setting("issuer:root"), "an acceptor left with no root"
