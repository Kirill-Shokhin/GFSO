"""The summary list (`tasks_read(..., summary=True)`) carries a split's criterion mappings on every node that has one."""
import gfso.tools as T
from gfso.core.types import AgentId, CriterionMapping, TaskId
from tests.support import REGISTER_SPLIT, make_engine, spec


def test_a_part_with_a_split_carries_its_mappings_on_the_summary_and_a_leaf_none():
    """A part opened as its own view is that view's top, and Progress's coverage reads ITS mappings: given on the summary
    for a root alone, a part's view lost its children's columns (ui, 12-08). Read fresh on every list."""
    e = make_engine(llm=None, check_interval=10_000)
    e.start()
    try:
        e.assign_task(TaskId("root"), spec("goal", "g"), AgentId("pm"))
        e.wait_idle()
        e.decompose_task(TaskId("root"), [(TaskId("root.a"), spec("part", "pa"), AgentId("w")),
                                          (TaskId("root.b"), spec("leaf", "pb"), AgentId("w"))],
                         criterion_mappings=[CriterionMapping("g", TaskId("root.a")), CriterionMapping("g", TaskId("root.b"))],
                         register=REGISTER_SPLIT)
        e.wait_idle()
        e.decompose_task(TaskId("root.a"), [(TaskId("root.a.x"), spec("sub", "px"), AgentId("w"))],
                         criterion_mappings=[CriterionMapping("pa", TaskId("root.a.x"))], register=REGISTER_SPLIT)
        e.wait_idle()
        got = {str(n["id"]): n for n in T.tasks_read(e, e.all_tasks(), True)}
    finally:
        e.stop()
    assert got["root.a"]["criterion_mappings"] == [{"criterion_name": "pa", "child_id": "root.a.x"}], got["root.a"]
    assert "criterion_mappings" not in got["root.b"] and "criterion_mappings" not in got["root.a.x"]
    assert len(got["root"]["criterion_mappings"]) == 2 and "description" not in got["root.a"]
