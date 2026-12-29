"""The StoragePort contract: the append-only signal log is MANDATORY CORE
(state = fold(log) is conditioned on log completeness — a silently-dropping adapter cannot
exist), and Criteria serialize in FULL (input/expected/n/timeout are contract content)."""
import sys
import threading

import pytest

from gfso.adapters.storage.memory import MemoryStorage
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.core.graph import Graph
from gfso.core.types import TaskId, AgentId, Task, Spec, Criteria, State, StoragePort


def test_port_refuses_an_adapter_without_the_signal_log():
    """append_audit/load_audit are abstract: an adapter that would silently lose the Thm 11 log
    fails at INSTANTIATION, not at the first lost entry."""

    class LossyStorage(StoragePort):
        def get_task(self, task_id): return None
        def save_task(self, task): ...
        def get_all_tasks(self): return []
        def get_children(self, task_id): return []
        def get_parent(self, task_id): return None
        def get_active_tasks(self): return []
        def get_check_results(self, task_id): return []
        def store_check_results(self, task_id, results): ...
        def get_recommendation(self, task_id): return None
        def store_recommendation(self, task_id, rec): ...
        def add_dep_edge(self, edge): ...
        def remove_dep_edge(self, edge): ...
        def get_dep_edges(self): return []
        # append_audit / load_audit MISSING — the declared-degraded adapter must implement
        # them consciously (even as a visible no-op in ITS code), never by omission

    with pytest.raises(TypeError):
        LossyStorage()


def test_memory_log_is_complete_for_its_lifetime():
    s = MemoryStorage()
    s.append_audit({"ts": "t1", "task_id": "n", "signal": "ASSIGN"})
    s.append_audit({"ts": "t2", "task_id": "n", "signal": "ACCEPT"})
    assert [r["signal"] for r in s.load_audit()] == ["ASSIGN", "ACCEPT"]


def test_criteria_serialize_in_full_over_sqlite(tmp_path):
    """input/expected/n/timeout survive the roundtrip — a verifier reads them; dropping them
    silently was a declared storage-contract leak (§3A audit)."""
    s = SqliteStorage(str(tmp_path / "c.db"))
    crit = Criteria("io", "echoes the input", input="ping", expected="pong", n=3, timeout=15)
    t = Task(id=TaskId("n"), spec=Spec("x", (crit,)), assignee=AgentId("w"), state=State.OFFERED)
    s.save_task(t)
    back = s.get_task(TaskId("n")).spec.criteria[0]
    assert (back.input, back.expected, back.n, back.timeout) == ("ping", "pong", 3, 15)


@pytest.fixture
def often():
    """Threads change places often, so what two of them may do to each other they do within a count of operations."""
    was = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    yield
    sys.setswitchinterval(was)


def _at_once(*acts) -> None:
    raised = []

    def kept(act):
        try:
            act()
        except Exception as e:          # noqa: BLE001 - raised in its thread, it would be said on no one's record
            raised.append(e)
    threads = [threading.Thread(target=kept, args=(a,)) for a in acts]
    [t.start() for t in threads], [t.join() for t in threads]
    assert not raised, raised


def _node(i: str) -> Task:
    return Task(id=TaskId(i), spec=Spec("x", ()), assignee=AgentId("w"), state=State.OFFERED)


@pytest.mark.parametrize("make, times", [(MemoryStorage, 3000), (lambda: SqliteStorage(":memory:"), 300)], ids=["memory", "sqlite"])
def test_two_writers_of_one_node_lose_nothing_of_each_others(often, make, times):
    """`StoragePort.one_write`: each writes a field of its own and reads it back. A store that hands out copies and has no such
    lock put the older copy of the one over what the other had written."""
    g, lost = Graph(make()), []
    g.save_task(_node("n"))

    def writes(field):
        for v in range(1, times + 1):
            g.update_task(TaskId("n"), **{field: v})
            if getattr(g.get_task(TaskId("n")), field) != v:
                lost.append((field, v))
    _at_once(lambda: writes("iteration"), lambda: writes("revisions"))
    assert not lost, f"{len(lost)} of {2 * times} writes lost"


@pytest.mark.parametrize("make, times", [(MemoryStorage, 1500), (lambda: SqliteStorage(":memory:"), 150)], ids=["memory", "sqlite"])
def test_the_nodes_are_read_whole_while_one_is_added(often, make, times):
    s = make()
    _at_once(lambda: [s.save_task(_node(f"n{i}")) for i in range(times)],
             lambda: [(s.get_all_tasks(), s.get_active_tasks(), s.task_view()) for _ in range(times // 10)])
    assert len(s.get_all_tasks()) == times
