"""The reading that judges whether the parts secure the goal's criteria is given the contents of every file pinned beside
a check of the goal or of a part, each once, and is told of each one shown cut: what a check over a file decides is in the
file (§2.2, §9.6 CHECK-7 at its informal end), and by its name and hash alone a malformed one passes unread.

CONTROLS (each run, each red): the files left out of the checker's prompt; the goal's left out; the parts' left out; only
the mapped parts' given; the cut unsaid."""
import dataclasses

import pytest

import gfso.critic.runner as R
from gfso.core.graph.projection import INPUT_SHOWN
from gfso.core.types import AgentId, CriterionMapping, TaskId
from tests.support import REGISTER_SPLIT, make_engine, spec
from tests.test_l2_converges import Reader

LONG = "0123456789" * (INPUT_SHOWN // 10) + "PAST THE SHOWN LENGTH"
FILES = {"root": (("goal.json", '{"goal": 41,}'), ("shared.csv", "a,b\n1,77\n")),
         "kid": (("part.json", '{"part": 42'), ("shared.csv", "a,b\n1,77\n")),
         "aside": (("long.txt", LONG),)}


@pytest.fixture
def shown(monkeypatch):
    """The prompt of the checker's reading of a goal and its two parts, `FILES` pinned beside their checks."""
    e = make_engine(llm=None, check_interval=10_000)
    e.start()
    e.assign_task(TaskId("root"), spec("goal", "c1"), AgentId("user"))
    e.wait_idle()
    e.decompose_task(TaskId("root"), [(TaskId("kid"), spec("part", "k1"), AgentId("user")),
                                      (TaskId("aside"), spec("aside", "a1"), AgentId("user"))],
                     [CriterionMapping("c1", TaskId("kid")), CriterionMapping("c1", TaskId("aside"))],
                     register=REGISTER_SPLIT)
    e.wait_idle()
    for tid, files in FILES.items():
        t = e.graph.get_task(TaskId(tid))
        c = t.spec.criteria[0]
        c = dataclasses.replace(c, check=tuple(dataclasses.replace(p, inputs=files) for p in c.check))
        e._graph.save_task(dataclasses.replace(t, spec=dataclasses.replace(t.spec, criteria=(c,))))
    # …a part whose mapping a later remapping took away is a part of the plan still
    r = e.graph.get_task(TaskId("root"))
    e._graph.save_task(dataclasses.replace(r, criterion_mappings=r.criterion_mappings[:1]))
    monkeypatch.setattr(R, "CHECKER_READINGS", 1)
    monkeypatch.setattr(e, "get_checks", lambda *a, **k: [])
    R._split_reading(e, TaskId("root"), r := Reader())
    e.stop()
    asked = [p for p in r.prompts if "Assess EVERY parent criterion" in p]
    assert len(asked) == 1
    return asked[0]


@pytest.mark.parametrize("held", ['{"goal": 41,}', '{"part": 42', "1,77"], ids=["the goal's", "a part's", "both's"])
def test_what_only_a_pinned_file_holds_is_shown_once(shown, held):
    assert shown.count(held) == 1


def test_a_file_shown_cut_is_said_to_be(shown):
    head, _, rest = shown.partition("## long.txt@")
    assert LONG[:INPUT_SHOWN] in rest and "PAST THE SHOWN LENGTH" not in shown
    assert f"({len(LONG) - INPUT_SHOWN} more characters not shown)" in rest
    assert "more characters not shown" not in head, "a file shown whole was called cut"
