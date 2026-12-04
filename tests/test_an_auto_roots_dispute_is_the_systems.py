"""Under AUTO the system answers a root's dispute — the root's criteria are the user's goal, and the system moves on it on
the user's behalf: it rejects a dispute the goal answers, his agent answers it only with his words, and while the run runs
the customer is told to keep waiting; stopped, nothing moves but by the person.

What a FAIL observed is no ledger the dispute could rule on (§12.8): the CHALLENGE names a criterion, and its answer is
the contract — ACCEPT with criteria, or REJECT with why it stands (§11.2-11.3).

CONTROLS: bar the system from the dispute (`system_mover`) and the rejection test goes red; drop the AUTO branch of the
CHALLENGED directive in `Frontier` and the waiting test goes red.
"""
from __future__ import annotations

import pytest

import gfso.tools as T
from gfso import issuer as I
from gfso.config import CALLER, SYSTEM, Principal
from gfso.core.types import Mode, TaskId
from gfso.tools_llm import TOOLS as LOCKED
from tests.support import a_place, criterion
from tests.test_the_issuer_answers_a_dispute import _ContactLLM
from tests.test_the_mode_decides_who_holds_what import _Roster, _engine


@pytest.fixture(autouse=True)
def _no_l2(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "0")


def _challenged(e, tid: str, reason: str = "the criterion asks for what the goal does not") -> None:
    """`tid` challenged by its executor."""
    t = e.graph.get_task(TaskId(tid))
    if t.state.name == "OFFERED":
        assert T.signal(e, tid, "ACCEPT", str(t.assignee))["accepted"]
    assert T.signal(e, tid, "CHALLENGE", str(t.assignee), reason=reason)["accepted"]
    e.wait_idle()


def _auto_root(e):
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds")]})
    e.wait_idle()


def test_the_system_rejects_an_auto_roots_dispute_the_goal_answers(tmp_path):
    """G13's shape: "this cannot be fixed without JOIN support"; the goal asks for it, so the system's answer is the
    rejection, and the root goes back to work instead of waiting on a user who is not there."""
    e = _engine(Mode.AUTO)
    _auto_root(e)
    _challenged(e, "root", reason="g cannot be met without JOIN support")
    assert I.system_mover(e, _Roster(), TaskId("root"), "dispute") == SYSTEM, "the system left the dispute to no one"
    llm = _ContactLLM({"decision": "reject", "justification": "the goal asks for joins: implement them"}, ran={"Bash": 1})
    out = I.answer_the_challenge(e, TaskId("root"), "user", _llm=llm, where=a_place(tmp_path))
    e.wait_idle()
    assert out["status"] == "rejected" and e.graph.get_state("root").name == "EXECUTING", out
    e.stop()


def test_the_persons_agent_does_not_answer_the_systems_dispute_without_his_words():
    e = _engine(Mode.AUTO)
    _auto_root(e)
    _challenged(e, "root", reason="g cannot be decided as written")
    token = CALLER.set(Principal("user", ("user",), "tok", "token"))
    try:
        out = LOCKED["signal"](e, "root", "REJECT_CHALLENGE", "user", justification="it can")
    finally:
        CALLER.reset(token)
    assert not out.get("accepted"), "his agent answered for him a dispute the system answers"
    e.stop()


def test_a_customer_waits_on_the_systems_answer_only_while_the_run_runs():
    """Running, the system answers and the client goes on waiting (it stopped a run to ask, fresh install, 2026-11-04);
    stopped, nothing moves but by the person, and "keep waiting" beside `run: stopped` was untrue."""
    e = _engine(Mode.AUTO)
    _auto_root(e)
    _challenged(e, "root")
    (step,) = [s for s in T.next_steps(e)["steps"] if s["task_id"] == "root"]
    assert "keep waiting" in step["directive"] and not step["mine"], step
    e.stops.pause("system", "the plan the user gave cannot go on")
    (step,) = [s for s in T.next_steps(e)["steps"] if s["task_id"] == "root"]
    assert "keep waiting" not in step["directive"], step
    e.stop()
