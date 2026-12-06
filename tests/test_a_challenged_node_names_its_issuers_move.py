"""A CHALLENGED node is its issuer's to move (Inv-8, §12.13): the frontier names his closure of the dispute, never its
executor's repair of a plan read against the contract under dispute. With the Level-2 gate on and the split unreviewed,
the plan step took the node first and the dispute's step went unnamed — ten directions of the dev graph, 12-06: the
executor's console held on repairs it did not owe, the person's page short of the eight disputes waiting on him.
CONTROL: drop the CHALLENGED clause of `Steps.plan_gate_step` and the test goes red."""
from __future__ import annotations

import gfso.tools as T
from gfso.core.types import State, TaskId
import pytest

from tests.support import criterion, splits_before_the_draft_gate
from tests.test_known_gaps_from_live_use import REGISTER, _engine, _root


@pytest.fixture(autouse=True)
def _splits_admitted_at_once(monkeypatch):
    splits_before_the_draft_gate(monkeypatch)


def test_a_challenged_parent_is_named_for_its_dispute_not_its_plan(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    e = _engine()
    try:
        _root(e)
        T.signal(e, "root", "ACCEPT", "user")
        T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "child", "criteria": [criterion("k", "K")]},
                                 "assignee": "user", "covers": ["c1"]}], accepted_risks=REGISTER)
        before = [s for s in T.next_steps(e)["steps"] if s["task_id"] == "root"]
        assert before and "review_decomposition" in str(before[0].get("directive", ""))
        t = e._graph.get_task(TaskId("root"))
        t.state = State.CHALLENGED
        e._graph.save_task(t)
        steps = [s for s in T.next_steps(e)["steps"] if s["task_id"] == "root"]
        assert steps, "the dispute's step is named"
        said = " ".join(str(s.get("directive", "")) for s in steps)
        assert "is CHALLENGED" in said
        assert "review_decomposition" not in said and "CLOSE THE PLAN GAPS" not in said
    finally:
        e.stop()
