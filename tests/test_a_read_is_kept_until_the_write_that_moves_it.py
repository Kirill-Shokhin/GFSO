"""What a page load asks at every node — a node's closure, its admissions, its held draft's key, a delivery's report — is
read once and kept until the store's next write, which reads it anew: the frontier, the graph and the verdict read asked
each again per node, and in parallel on one interpreter they held the page's deck past a second (measured 2026-12-08 on
the development graph). Each test counts the work, and reads the value a write changed."""
import json

import pytest

from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.core.graph.model import admission_key, coverage_history
from gfso.core.types import AgentId, TaskId
from gfso.engine import closures
from gfso.engine.audit import AuditLog
from tests.support import make_engine, spec


@pytest.fixture
def engine(tmp_path):
    e = make_engine(SqliteStorage(str(tmp_path / "g.db")), llm=None, check_interval=10_000)
    e.start()
    e.assign_task(TaskId("root"), spec("goal", "g"), AgentId("pm"))
    e.wait_idle()
    yield e
    e.stop()


def _written(e) -> None:
    e.graph.store_setting("a write", "1")


def test_a_nodes_closure_is_made_once_between_two_writes(engine, monkeypatch):
    e, made = engine, []
    monkeypatch.setattr(closures, "_closure_of", lambda engine, tid, _c=closures._closure_of: made.append(tid) or _c(engine, tid))
    closures.closure_of(e, TaskId("root")), closures.closures(e), closures.closure_of(e, TaskId("root"))
    assert made == [TaskId("root")]
    _written(e)
    closures.closure_of(e, TaskId("root"))
    assert len(made) == 2


def test_a_splits_admissions_are_decoded_once_between_two_writes(tmp_path, monkeypatch):
    store, log = SqliteStorage(str(tmp_path / "g.db")), AuditLog()
    store.store_critique(TaskId(admission_key("p")), json.dumps([{"log_at": 0, "mappings": [["c", "a"]]}]))
    read = []
    monkeypatch.setattr(store, "get_critique", lambda k, _g=store.get_critique: read.append(k) or _g(k))
    first = coverage_history(store, log, TaskId("p"))
    assert coverage_history(store, log, TaskId("p")) == first and len(read) == 1
    store.store_critique(TaskId(admission_key("p")), json.dumps([{"log_at": 0, "mappings": [["c", "b"]]}]))
    assert coverage_history(store, log, TaskId("p"))[-1][1] == frozenset({("c", "b")}) and len(read) == 2


def test_a_held_drafts_key_is_made_once_per_draft_between_two_writes(engine, monkeypatch):
    e, made, held = engine, [], {"root": "d1"}
    monkeypatch.setattr(e.drafts, "held", lambda node: held.get(str(node)))
    monkeypatch.setattr(type(e), "_draft_key", lambda self, node: made.append(node) or f"key{len(made)}")
    assert e.draft_key("root") == e.draft_key("root") == "key1" and e.draft_key("leaf") is None
    held["root"] = "d2"                       # …another draft held on it reads its own key
    assert e.draft_key("root") == "key2"
    _written(e)
    assert e.draft_key("root") == "key3"


def test_a_deliverys_report_is_read_from_the_table_kept_whole(tmp_path):
    store, said = SqliteStorage(str(tmp_path / "g.db")), []
    store.store_deliver_result(TaskId("a"), "built a")
    store.store_deliver_result(TaskId("b"), "built b")
    store._conn.set_trace_callback(lambda q: said.append(q) if "deliver_results" in q and q.startswith("SELECT") else None)
    assert [store.get_deliver_result(TaskId(i)) for i in "abc" * 3] == ["built a", "built b", None] * 3
    assert len(said) <= 1, said
    store.store_deliver_result(TaskId("a"), "rebuilt a")
    assert store.get_deliver_result(TaskId("a")) == "rebuilt a"
