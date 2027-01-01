"""The held step of an agent's open plan is told to each reader by his own moves, none the door refuses him (§12.16 (ii)):
the split's findings are its executor's to answer, or his person's (§9.7), so the person's step is the answer; the agent's,
its go given again on the plan repaired or taken back (§12.13). Answered, its landing is the agent's.

CONTROLS (each run, each red): name every lift to every reader (`tools._lifts` without `who`) → the agent's step; the step
its poser's alone (`_whose_step`) → the person's; the digest's group by what it awaits alone (`mcp.text._held_groups`) → the
agents' door tells it to dispute."""
from __future__ import annotations

import copy
import re

import pytest

from gfso import tools as T, tools_llm as TL
from gfso.config import STANDING
from gfso.mcp import text as X
from tests.engines import _engine
from tests.support import criterion
from tests.test_an_agents_go_starts_a_plan_with_parts import AGENT, GOAL, ROOT, SPLIT, door, gate_on, parts  # noqa: F401
from tests.test_every_authoring_lands_through_the_gate import Checker

WHY = "the parts a and b carry exactly this behaviour between them"


class Away(Checker):
    """A checker no reading is had of."""
    def complete(self, *a, **k):
        raise RuntimeError("the checker is away")


def the_model_says(monkeypatch, verdict):
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker(verdict, names=("g",)))


@pytest.fixture
def held(monkeypatch):
    """The engine an agent's open plan for the system's executor is held in, its split read short."""
    the_model_says(monkeypatch, "insufficient")
    e = _engine()
    out = door(AGENT, "auto_decompose", e, request=GOAL, spec=copy.deepcopy(SPLIT), open_plan=True, assignee="exec-1")
    assert out.get("held") and out["open_findings"] == ["g"], out
    yield e
    e.stop()


def step_of(e, who) -> dict:
    step, = door(who, "next_steps", e)["steps"]
    return step


def verbs_said(step) -> set:
    """Every call the step's directive writes: its verb, with `land` and `withdraw` told apart."""
    return {(v, next((k for k in ("land", "withdraw") if f"{k}=true" in a), ""))
            for v, a in re.findall(r"`(\w+)\((.*?)\)`", step["directive"])}


def test_the_agents_step_names_its_withdrawal_and_its_go_on_a_repaired_plan(held):
    step = step_of(held, AGENT)
    assert step["mine"] and step["performed_by"] == "engineering" and step["awaits"] == "answers to 1", step
    assert set(step["lifts"]) == {"review", "again", "withdraw"} and step["call"] == step["lifts"]["again"], step["lifts"]
    assert verbs_said(step) == {("auto_decompose", ""), ("auto_decompose", "withdraw")}, step["directive"]
    assert "user's to answer: g" in step["directive"], step["directive"]
    assert (step["lifts"]["again"]["assignee"], step["lifts"]["again"]["issuer"]) == ("exec-1", "system"), "as he named them"


def test_the_answer_and_the_landing_it_is_not_told_are_what_the_door_refuses_it(held):
    assert door(AGENT, "dispute_finding", held, "root", "g", WHY, draft=True).get("refused")
    assert door(AGENT, "auto_decompose", held, root_id="root", land=True).get("refused")


def test_each_move_the_agents_step_names_is_taken_of_it(held, monkeypatch):
    lifts = step_of(held, AGENT)["lifts"]
    again, back, review = (dict(lifts[k]) for k in ("again", "withdraw", "review"))
    assert not door(AGENT, review.pop("verb"), held, **review).get("error")
    assert door(AGENT, back.pop("verb"), held, **back).get("withdrawn") and not held.drafts.ids()
    door(AGENT, "auto_decompose", held, request=GOAL, spec=copy.deepcopy(SPLIT), open_plan=True, assignee="exec-1")
    assert held.drafts.ids(), "held again"
    spec = copy.deepcopy(SPLIT)
    spec["subtasks"][0]["criteria"].append(criterion("a_meets_b"))
    the_model_says(monkeypatch, "sufficient")
    assert again.pop("request") == "<the goal>" and again.pop("spec") == "<the plan repaired>"
    out = door(AGENT, again.pop("verb"), held, request=GOAL, spec=spec, **again)
    assert not out.get("error") and len(parts(held)) == 2, out


def test_the_persons_step_is_his_answer_and_the_landing_then_the_agents(held):
    step = step_of(held, STANDING)
    assert step["mine"] and step["persons"] and step["performed_by"] == "user", step
    assert set(step["lifts"]) == {"review", "answer"} and step["call"] == step["lifts"]["answer"], step["lifts"]
    assert verbs_said(step) == {("dispute_finding", "")} and "engineering, whose act it is, lands it" in step["directive"], step

    answer = dict(step["call"])
    assert not door(STANDING, answer.pop("verb"), held, why=WHY, **answer).get("error")
    his, its = step_of(held, STANDING), step_of(held, AGENT)
    assert not his["mine"] and his["performed_by"] == "engineering" and his["awaits"] == "answered", his
    land = dict(its["call"])
    assert its["mine"] and land.get("land") is True, its
    out = door(AGENT, land.pop("verb"), held, **land)
    assert not out.get("error") and len(parts(held)) == 2, out


def test_the_held_acts_own_answer_names_the_agent_the_same_lifts(held):
    out = door(AGENT, "auto_decompose", held, request=GOAL, spec=copy.deepcopy(SPLIT), open_plan=True, assignee="exec-1")
    assert out.get("held") and set(out["lifts"]) == {"review", "again", "withdraw"}, out["lifts"]
    assert "dispute_finding" not in str(X.held(out)), str(X.held(out))


def test_the_digest_says_a_held_group_by_the_move_its_reader_has(held):
    """A goal posed by hand is a held act of its own kind (`held`): grouped by its advance, one that is its reader's."""
    step = {**step_of(held, AGENT), "held": "a root's creation"}
    d = X.Digest({"steps": [step]}, "root", "engineering")
    said = str(X._held_groups(d))
    assert "auto_decompose(root_id=<id>" in said and "dispute_finding" not in said, said


def test_a_goal_a_machine_posed_by_hand_names_it_no_explore(monkeypatch):
    """Posed by hand there is no go to give again: its poser lands it once the person has answered, or takes it back."""
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Away())
    e = _engine()
    e.workforce.publish_roster({"engineering": "llm-executor", "exec-1": "llm-executor"})
    e.workforce.is_system_executor = lambda a, _was=e.workforce.is_system_executor: str(a) != "engineering" and _was(a)
    out = door(AGENT, "create_task", e, task_id="root", assignee="exec-1", spec={"description": GOAL, "criteria": [criterion("g")]})
    assert out.get("held"), out
    door(AGENT, "review_decomposition", e, "root", draft=True)
    assert door(AGENT, "dispute_finding", e, "root", "no verdict", WHY, draft=True).get("refused")
    step = step_of(e, AGENT)
    assert step["mine"] and set(step["lifts"]) == {"review", "withdraw"}, step
    assert "dispute_finding" not in step["directive"] and "withdraw=true" in step["directive"], step["directive"]
    e.stop()


def test_a_review_that_could_not_be_had_is_the_persons_to_explore(monkeypatch):
    """A machine holding its own goal answers no «no verdict» (§9.9): its step says whose it is, the person's that it is his."""
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Away())
    e = _engine()
    out = door(AGENT, "auto_decompose", e, request=GOAL, spec=copy.deepcopy(SPLIT), open_plan=True, assignee="exec-1")
    assert not parts(e), out
    while e.lands_kept("root") is not None:         # …read again by the system, as its dispatcher does, until it is his
        out = door(AGENT, "auto_decompose", e, root_id="root", land=True)
        assert out.get("refused") or out.get("kept"), out
    its, his = step_of(e, AGENT), step_of(e, STANDING)
    assert "answer" not in its["lifts"] and "land" not in its["lifts"] and "again" in its["lifts"], its
    assert his["mine"] and his["lifts"]["answer"]["criterion"] == ["no verdict"] and "could not be had" in his["directive"], his
    assert not door(STANDING, "dispute_finding", e, "root", "no verdict", WHY, draft=True).get("error")
    assert step_of(e, AGENT)["call"].get("land") is True
    e.stop()
