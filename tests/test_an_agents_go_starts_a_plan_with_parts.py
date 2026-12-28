"""An agent hands work to AUTO under its own name: its go on a plan with parts issues the goal and every part. It signs the
go alone; the split is the root's executor's to admit (§11.5), so the system, which drives him, admits it in his name and
says it did (`by_system`). Refused before, as the caller does not sign for that executor: no goal cut in parts could be
started by an agent. Findings the plan's review left open hold the go of whoever gives it, and the refusal names the move
that is the agent's own (§12.16 (ii)): `refine_plan` with them.

A plan handed in open is the system's to repair, so its executor's split is the system's to admit as well.

CONTROLS (each run, each red): admit every closed plan as its caller's act (`Engine.system_admits`) → the agent's go; read
an open plan as handed in whole (`_held_as_the_mode_says`) → the open plan's; let `_the_landings_readers` hold no one before the build → the held go's; drop the
held findings from `_answered` → the second round's; from `_after_the_plan` → what is said before the go."""
from __future__ import annotations

import copy
from functools import partial
from types import SimpleNamespace

import anyio
import pytest

from gfso import tools_llm as TL
from gfso.config import CALLER, STANDING, Principal
from gfso.core.types import Signal, State, TaskId
from gfso.decompose import artifact as A, planning as P
from tests.engines import _engine, _goal
from tests.test_a_connection_signs_as_its_principal import _call, door as mcp  # noqa: F401
from tests.test_every_authoring_lands_through_the_gate import Checker
from tests.support import REGISTER, criterion, splits_before_the_draft_gate, written

ROOT = TaskId("root")
AGENT = Principal("engineering", ("engineering",), "tok-eng", "token")
GOAL = "Make g hold, part a and part b."
SPLIT = {"name": "g", "root_criteria": [criterion("g", "G holds")],
         "subtasks": [{"id": i, "name": i, "description": f"part {i}", "volume": "~40 lines, 2 checks",
                       "fits_one_session": True, "criteria": [criterion(f"{i}_ok", f"{i} holds")]} for i in "ab"],
         "mappings": [{"criterion": "g", "child_id": i} for i in "ab"], "deps": [], "accepted_risks": REGISTER,
         "scope": [], "whole_volume": "~80 lines", "whole_fits_one_session": False}
CLEAN = {"by": "m", "gate_passed": True, "semantic_covered": True, "semantic_findings": "",
         "criteria_verdicts": [{"criterion": "g", "verdict": "sufficient", "why": "a and b"}]}
GAP = "nothing pins how a and b meet"
OPEN = {**CLEAN, "semantic_covered": False, "semantic_findings": f"[insufficient] g — {GAP}",
        "criteria_verdicts": [{"criterion": "g", "verdict": "insufficient", "why": GAP}]}


@pytest.fixture(autouse=True)
def gate_on(monkeypatch, tmp_path):
    """The Level-2 gate as a server has it, a state directory of its own, no model anywhere."""
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "agents.json"))
    monkeypatch.setattr(P, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(TL, "_PLANNING", {})
    monkeypatch.setattr(TL._decompose, "default_llm", lambda *a, **k: SimpleNamespace(calls=[]))


def the_file(review, spec=SPLIT, notes=()) -> str:
    """A plan file as the system's planner leaves it: its review run over exactly this text."""
    text = A.render(GOAL, copy.deepcopy(spec), review, list(notes))
    P.mark_reviewed(text)
    return text


def door(who, verb, e, *a, **kw) -> dict:
    """`verb` as `who` calls it at a door."""
    token = CALLER.set(who)
    try:
        return written(TL.TOOLS[verb], e, *a, **kw) if verb == "refine_plan" else TL.TOOLS[verb](e, *a, **kw)
    finally:
        CALLER.reset(token)
        e.wait_idle()


@pytest.fixture
def served(mcp):
    """(the engine, a call on it: name, verb, arguments → the text answered) over the server's own MCP door, a connection
    under `name`'s token, the person's for None."""
    e, url = mcp
    e.project_name = "p"
    e.workforce.publish_executor_pool({"exec-1": "p", "exec-2": "p"})
    e.workforce.publish_roster({a: "llm-executor" for a in ("exec-1", "exec-2")})
    return e, lambda name, verb, **kw: anyio.run(partial(_call, url, name, verb, kw))[1]


def parts(e, node=ROOT) -> list:
    return e.graph.get_active_children(TaskId(node))


@pytest.mark.parametrize("who,systems", [(AGENT, True), (STANDING, False)], ids=["agent", "person"])
def test_the_go_issues_the_goal_and_its_parts(who, systems):
    e = _engine()
    out = door(who, "auto_decompose", e, plan=the_file(CLEAN))
    assert not out.get("error") and [str(k.id) for k in parts(e)] == ["root.a", "root.b"], out
    root = e.graph.get_task(ROOT)
    assert str(root.assignee) == "exec-1" and str(e.graph.issuer_of(ROOT)) == "system"
    log = [x for x in e.audit_log() if x.signal == Signal.ASSIGN and x.task_id != ROOT]
    assert [(str(x.source), bool(x.by_system)) for x in log] == [("exec-1", systems)] * 2, "who admits, and who moved for him"
    assert all(k.state != State.IDLE for k in parts(e))
    assert not [x for x in e.audit_log() if str(x.source) == "engineering"], "the agent signs the go alone"
    e.stop()


def test_an_agents_open_plan_for_the_systems_executor_starts_at_the_door(served, monkeypatch):
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker(names=("g",)))
    e, call = served
    said = call("engineering", "auto_decompose", request=GOAL, spec=copy.deepcopy(SPLIT), open_plan=True, assignee="exec-1")
    assert [str(k.id) for k in parts(e)] == ["root.a", "root.b"], said
    assert {(str(x.source), bool(x.by_system)) for x in e.audit_log() if x.task_id != ROOT} == {("exec-1", True)}


def test_an_agents_go_starts_at_the_door(served):
    e, call = served
    said = call("engineering", "auto_decompose", plan=the_file(CLEAN))
    assert [str(k.id) for k in parts(e)] == ["root.a", "root.b"], said


def test_a_strangers_plan_on_a_standing_node_is_not_admitted_for_its_executor(monkeypatch):
    """The system admits for its executor the split of a goal this go starts — never one an agent hands a node that
    stands: that is the executor's own to cut, refused at the door."""
    e = _engine()
    with monkeypatch.context() as m:
        splits_before_the_draft_gate(m)
        _goal(e, holder="exec-1")
    out = door(AGENT, "auto_decompose", e, plan=the_file(CLEAN), root_id="kid")
    assert out["refused"] and "a machine's role the system moves itself" in out["error"] and not parts(e, "kid"), out
    e.stop()


def test_open_findings_hold_the_agents_go_and_its_refusal_names_its_own_move(monkeypatch):
    e, text = _engine(), the_file(OPEN)
    path = str(P.kept(text))
    out = door(AGENT, "auto_decompose", e, plan=path)
    assert out["refused"] and out["open_findings"] == ["g"] and GAP in out["error"], out
    assert out["lifts"] == {"refine": {"verb": "refine_plan", "plan": path, "note": f"g — {GAP}"}}
    assert f"refine_plan(plan={path}, note=" in out["error"] and "auto_decompose(plan=" in out["error"], out["error"]
    assert e.graph.get_task(ROOT) is None

    # …the move as it is named, made by the agent: the round repairs the part, its review finds nothing, and the go passes
    told = []
    monkeypatch.setattr(P._decompose, "refine_with",
                        lambda e, g, rid, a, llm, findings, **k: (told.append(findings), (True, None, []))[1])
    monkeypatch.setattr(P, "_review", lambda *a, **k: dict(CLEAN))
    lift = dict(out["lifts"]["refine"])
    new = door(AGENT, lift.pop("verb"), e, **lift)
    assert "path" in new and GAP in told[0], new
    again = door(AGENT, "auto_decompose", e, plan=new["path"])
    assert not again.get("error") and len(parts(e)) == 2, again
    e.stop()


def test_a_plan_still_open_after_an_answered_note_takes_another_round(monkeypatch):
    """`refine_plan` refused a second round as «the go takes it as it stands» while the go was held: no move was left."""
    monkeypatch.setattr(P._decompose, "refine_with", lambda *a, **k: (True, None, []))
    monkeypatch.setattr(P, "_review", lambda *a, **k: dict(CLEAN))
    e, notes = _engine(), [{"note": "n", "answer": "what changed"}]
    assert "path" in door(AGENT, "refine_plan", e, the_file(OPEN, notes=notes), "g again")
    assert door(AGENT, "refine_plan", e, the_file(CLEAN, notes=notes), "one more")["refused"], "nothing open: no round"
    e.stop()


@pytest.mark.parametrize("notes", [[], [{"note": "n", "answer": "what changed"}]], ids=["planned", "refined"])
def test_what_is_said_before_the_go_promises_no_run_the_go_will_hold(notes):
    said = lambda review: TL._plan_written(the_file(review, notes=notes))["say"]
    assert "runs unattended" in said(CLEAN) and "is held" not in said(CLEAN)
    held = said(OPEN)
    assert "could not be had" in said({k: v for k, v in CLEAN.items() if k != "semantic_covered"})
    assert "runs unattended" not in held and "the go is held" in held and "refine_plan(plan=path, note=" in held, held
