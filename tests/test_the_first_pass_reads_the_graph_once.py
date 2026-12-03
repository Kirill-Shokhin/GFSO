"""The dispatcher's first pass after a start says why each held node did not start, a line a node; each line dropped every
kept read, so the pass read the whole task table once a line — 273 times and 7.7 s on the development graph, the page
waiting on it. Held by a count of statements."""
from datetime import datetime

import pytest

from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.core.graph.model import root_issuer_key
from gfso.core.types import AgentId, CriterionMapping, Criteria, DoneReason, Probe, Spec, State, Task, TaskId
from gfso.delegate import Dispatcher
from gfso.roster import AgentRegistry
from tests.support import make_engine

PARTS, LEAVES = 30, 29


@pytest.fixture(autouse=True)
def _gate_on(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "1")


def _a_start(path, held: int, registered: bool):
    """The dispatcher of a fresh process over 901 nodes: parts in work, `held` leaves of each offered under a plan no
    review has passed, the rest settled; the leaves' holder on the roster (the gate holds the start) or a party off it
    (a step the dispatcher leaves to them, as on the development graph)."""
    s, at = SqliteStorage(str(path)), datetime(2026, 11, 20)

    def node(i, parent, held_by, state, kid=None):
        s.save_task(Task(TaskId(i), Spec(f"the work of {i}", (Criteria("c", f"{i} holds", check=(Probe("p", f"t {i}"),)),)),
                         state=state, parent_id=parent and TaskId(parent), assignee=AgentId(held_by), created_at=at,
                         done_reason=DoneReason.PASS if state is State.DONE else None, state_entered_at=at,
                         criterion_mappings=(CriterionMapping("c", TaskId(kid)),) if kid else ()))
    with s._lock:
        node("root", None, "user", State.EXECUTING, "root.p0")
        for p in range(PARTS):
            node(f"root.p{p}", "root", "user", State.EXECUTING, f"root.p{p}.l0")
            for k in range(LEAVES):
                node(f"root.p{p}.l{k}", f"root.p{p}", "exec", State.OFFERED if k < held else State.DONE)
    s.store_setting(root_issuer_key(TaskId("root")), "user")
    s.close()
    e = make_engine(SqliteStorage(str(path)))
    agents = AgentRegistry(path=str(path.with_suffix(".json")))
    if registered:
        agents.register("exec", "llm-executor", workdir=str(path.parent))
    return e, Dispatcher(e, agents, runner=lambda *a: None)


def _first_pass(path, held: int, registered: bool, said: str) -> tuple[int, int]:
    """(lines it wrote, whole reads of the task table) of the first pass."""
    e, d = _a_start(path, held, registered)
    ran = []
    e.graph._storage._conn.set_trace_callback(ran.append)
    try:
        assert d.dispatch_once() == []
    finally:
        e.graph._storage._conn.set_trace_callback(None)
        e.stop()
    return (len([r for r in e.pipeline_log(10000) if said in r["message"]]),
            sum(q == "SELECT * FROM tasks" for q in ran))


@pytest.mark.parametrize("registered, said", [(True, "is not admitted to execution yet"), (False, "not a registered executor")])
def test_the_whole_table_is_read_as_often_for_240_lines_as_for_30(tmp_path, registered, said):
    (few, reads), (many, reads_many) = (
        _first_pass(tmp_path / f"{held}.db", held, registered, said) for held in (1, 8))
    assert (few, many) == (PARTS, 8 * PARTS)
    assert reads_many == reads <= 3, f"{reads} whole reads for {few} lines, {reads_many} for {many}"
