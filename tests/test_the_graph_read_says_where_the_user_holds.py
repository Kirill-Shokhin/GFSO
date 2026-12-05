"""The graph read carries the mode as recorded and no depth: who holds a node is its own Del, written by the go and, below
it, by each node's holder (docs/notes/MODE_ON_THE_NODE.md, step 2). The read once carried the depth above which the
user-agent held the plan, SEMI's default the middle of the plan's depth — a boundary that no longer decides anything,
served, would tell the page a holder the nodes do not have.

CONTROL: serve a `holds_above` in `tools._mode_read` and the first test goes red."""
from gfso import tools as T
from gfso.core.types import AgentId, Mode, TaskId
from tests.support import REGISTER, criterion, make_engine


def _two_levels(mode):
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    e.workforce.publish_executor_pool({"exec-1": None, "exec-2": None})
    e.set_mode(mode, None, AgentId("user"))
    T.create_task(e, "root", {"description": "goal", "criteria": [criterion("g")]})
    T.decompose(e, "root", [{"task_id": "root.a", "covers": ["g"], "spec": {"description": "a", "criteria": [criterion("a")]}}],
                accepted_risks=REGISTER)
    T.decompose(e, "root.a", [{"task_id": "root.a.x", "covers": ["a"], "spec": {"description": "x", "criteria": [criterion("x")]}}],
                accepted_risks=REGISTER, agent="exec-1")
    e.wait_idle()
    return e


def test_semi_says_no_depth_and_each_node_its_holder():
    e = _two_levels(Mode.SEMI)
    m = T.graph_read(e)["mode"]
    assert m["mode"] == "semi" and not {"boundary", "holds_above"} & set(m), m
    held = {n: str(e.graph.get_task(TaskId(n)).assignee) for n in ("root", "root.a", "root.a.x")}
    assert held == {"root": "user", "root.a": "exec-1", "root.a.x": "exec-2"}, held
    e.stop()


def test_no_mode_reads_none():
    e = make_engine()
    assert T.graph_read(e)["mode"] is None
