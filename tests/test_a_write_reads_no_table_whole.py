"""A node written costs no read of the whole graph: each one decoded the 975-node task table 14-23 times and fetched the
4.35 MB settings table 9-28 times — O(nodes written × graph size), and a rewrite of 700 nodes took an hour (measured
2026-12-05). The store keeps its tables whole and writes each row through: the writer sees its own rows at once, every
other reader at the commit, and no one after a rollback. Held by COUNTS, never by a clock."""
import contextlib
import dataclasses
import sqlite3
import threading

import pytest

import gfso.adapters.storage.sqlite as SQ
from gfso import past
from gfso import tools as T
from gfso.adapters.storage.sqlite import SqliteStorage, peek_work, settings_of
from gfso.core.types import AgentId, CheckResult, Criteria, Spec, State, Task, TaskId
from tests.support import REGISTER, criterion, make_engine

WHOLE = ("SELECT * FROM tasks", "SELECT key, value FROM settings")


def _whole_reads(s, act) -> dict:
    """{statement: times run} of the reads of a whole task or settings table while `act()` runs."""
    ran = []
    s._conn.set_trace_callback(ran.append)
    try:
        act()
    finally:
        s._conn.set_trace_callback(None)
    return {w: sum(q.startswith(w) for q in ran) for w in WHOLE}


def _graph(path, parts: int):
    """A goal split into `parts` parts, each a leaf the person holds, read once whole."""
    e = make_engine(SqliteStorage(str(path)))
    e.start()
    T.create_task(e, "root", {"description": "goal", "criteria": [criterion(f"g{i}") for i in range(parts)],
                              "accepted_risks": REGISTER}, assignee="user")
    T.decompose(e, "root", [{"task_id": f"root.p{i}", "assignee": "user", "covers": [f"g{i}"],
                             "spec": {"description": f"part {i}", "criteria": [criterion("a")]}}
                            for i in range(parts)], accepted_risks=REGISTER)
    e.wait_idle()
    e.all_tasks(), e.graph.setting("mode")
    return e


def _split(e, n: int):
    T.decompose(e, "root.p0", [{"task_id": f"root.p0.k{i}", "assignee": "user", "covers": ["a"],
                                "spec": {"description": f"leaf {i}", "criteria": [criterion("c")]}}
                               for i in range(n)], accepted_risks=REGISTER)
    e.wait_idle()


def _revise(e, n: int):
    for i in range(n):
        t = e.graph.get_task(TaskId(f"root.p{i}"))
        e.revise(t.id, dataclasses.replace(t.spec, description=t.spec.description + " (rev)"), AgentId("user"))
    e.wait_idle()


@pytest.mark.parametrize("write", [_split, _revise])
def test_nodes_written_read_no_table_whole_however_many_and_however_large_the_graph(tmp_path, write):
    def reads(name, parts, n):
        e = _graph(tmp_path / name, parts)
        try:
            return _whole_reads(e._storage, lambda: write(e, n))
        finally:
            e.stop()
    few, many = reads("small.db", 4, 2), reads("large.db", 12, 8)
    assert many == few, f"whole reads writing 2 nodes of a 5-node graph: {few}; 8 nodes of a 13-node graph: {many}"


def _task(i: str, parent=None, state=State.IDLE) -> Task:
    return Task(id=TaskId(i), spec=Spec(description=i, criteria=(Criteria(name="c", description="c holds"),)),
                parent_id=parent and TaskId(parent), state=state)


def _store(path) -> SqliteStorage:
    s = SqliteStorage(str(path))
    for t in (_task("r"), _task("a", "r")):
        s.save_task(t)
    s.store_setting("mode", "auto")
    s.store_reading("carried-by:x", "{}")
    s.store_critique(TaskId("a"), "c0")
    s.store_exec_verdict(TaskId("a"), "v0")
    s.store_check_results(TaskId("a"), [CheckResult("CHECK-1", True, "ok")])
    return s


def _kept(s) -> tuple:
    """Every reading the store keeps written through, as it answers it."""
    return ({i: (t.state, t.spec, t.parent_id, t.state_entered_at) for i, t in s.task_view().items()},
            {str(t.id) for t in s.get_children(TaskId("r"))},
            s.get_setting("mode"), s.get_reading("carried-by:x"), s.get_critique(TaskId("a")),
            s.get_exec_verdict(TaskId("a")), s.get_check_results(TaskId("a")), s.get_check_results(TaskId("b")))


def _write_everything(s):
    s.save_task(_task("a", "r", State.DONE))
    s.save_task(_task("b", "r"))
    s.store_setting("mode", "solo")
    s.swap_readings(lambda get: {"carried-by:x": get("carried-by:x") + " more"})
    s.store_critique(TaskId("a"), "c1")
    s.store_exec_verdict(TaskId("a"), "v1")
    s.store_check_results(TaskId("b"), [CheckResult("CHECK-2", False, "no")])


@pytest.mark.parametrize("undone", [True, False])
def test_what_is_kept_is_what_the_file_holds_after_a_write_saved_or_undone(tmp_path, undone):
    s = _store(tmp_path / "s.db")
    before = _kept(s)
    with pytest.raises(RuntimeError) if undone else contextlib.nullcontext(), s.saved_together():
        _write_everything(s)
        assert _kept(s)[0]["b"][0] == State.IDLE and _kept(s)[2] == "solo"      # …the writer sees its own rows
        if undone:
            raise RuntimeError("undone")
    assert _kept(s) == _kept(SqliteStorage(str(tmp_path / "s.db")))
    assert (_kept(s) == before) == undone


def test_a_write_not_committed_is_seen_by_no_other_thread(tmp_path):
    """One connection serves every thread, and a reading takes a kept answer with no lock (`KeptReads.one_read`): the
    rows an open write wrote through must not be in it. Read while the write stands open, then undone, nothing of it
    was ever the file's."""
    s = _store(tmp_path / "s.db")
    before = _kept(s)
    wrote, read, seen = threading.Event(), threading.Event(), {}

    def reader():
        with s.one_read():
            wrote.wait(5)
            seen["during"] = _kept(s)
        read.set()
    t = threading.Thread(target=reader)
    t.start()
    with pytest.raises(RuntimeError), s.saved_together():
        _write_everything(s)
        wrote.set()
        read.wait(1)                 # …a reading that waits on the write's lock reads after it: not waited on here
        raise RuntimeError("undone")
    t.join(5)
    assert seen["during"] == before == _kept(s)


def test_a_writer_inside_a_reading_reads_its_own_rows(tmp_path):
    """A reading's kept answers are taken with no lock (`KeptReads.one_read`): the thread whose write stands open
    must still be served the rows it wrote, as a signal processed inside a reading reads its own node back."""
    s = _store(tmp_path / "s.db")
    with s.one_read():
        _kept(s)
        with pytest.raises(RuntimeError), s.saved_together():
            _write_everything(s)
            assert _kept(s)[0]["a"][0] == State.DONE and _kept(s)[2] == "solo"
            raise RuntimeError("undone")


def test_a_table_written_with_no_row_put_through_is_read_anew(tmp_path):
    """Kept across writes, a table written by a statement that puts no row through would stand stale for good: the
    write itself, not each writer's care, makes it read again."""
    s = _store(tmp_path / "s.db")
    _kept(s)
    with s._write("tasks") as c:
        c.execute("UPDATE tasks SET state = 'DONE' WHERE id = 'a'")
    assert s.get_task(TaskId("a")).state == State.DONE


def test_what_another_connection_writes_is_read_after_its_commit(tmp_path):
    """Kept across this store's own writes, a table is still read anew once a second process on the file wrote it — a
    stdio MCP beside the server: `PRAGMA data_version` moves for the reader, never for the writer."""
    s = _store(tmp_path / "s.db")
    s.save_task(_task("c", "r"))                     # …a write of its own after its tables were read: written through
    other = SqliteStorage(str(tmp_path / "s.db"))
    before = _kept(s)
    _write_everything(other)
    assert _kept(s) == _kept(other) != before


def test_a_graph_larger_than_any_cache_read_twice_decodes_each_node_once(tmp_path, monkeypatch):
    """`lru_cache(1024)` on the spec's text: a scan of 1,135 rows missed on every one, 7,538 decodes per node written."""
    path = str(tmp_path / "s.db")
    w = SqliteStorage(path)
    with w.saved_together():
        for i in range(1100):
            w.save_task(_task(f"n{i}"))
    decoded = []
    monkeypatch.setattr(SQ, "Spec", lambda *a, **kw: decoded.append(1) or Spec(*a, **kw))
    s = SqliteStorage(path)
    s.get_all_tasks()
    w.store_setting("beat", "1")              # …another connection's write: the whole table is read again
    assert len(s.get_all_tasks()) == 1100
    assert len(decoded) == 1100, f"{len(decoded)} decodes of 1100 nodes read twice"


def test_an_older_files_readings_move_to_their_own_table_and_still_read(tmp_path):
    path = str(tmp_path / "old.db")
    SqliteStorage(path).close()
    old = {past.CARRIED + "repo": '{"c": 1}', past.KEPT + "repo": '{"from": 1}', past.WALKED + "repo": "null",
           past.DELIVERED: '{"d": 1}', past.READ_IN: '{"r": "p"}'}
    with sqlite3.connect(path) as c:                  # …as a build before the table wrote them
        c.execute("DROP TABLE readings")
        c.executemany("INSERT INTO settings (key, value) VALUES (?, ?)", [*old.items(), ("mode", "auto")])
    assert peek_work(path, (past.DELIVERED,))["kept"] == {past.DELIVERED: '{"d": 1}'}      # …unopened, read where it is
    s = SqliteStorage(path)
    assert {k: s.get_reading(k) for k in old} == old
    assert settings_of(path) == {"mode": "auto"}
    assert peek_work(path, (past.DELIVERED, past.READ_IN))["kept"] == {k: old[k] for k in (past.DELIVERED, past.READ_IN)}
    s.close()
    assert {k: SqliteStorage(path).get_reading(k) for k in old} == old                     # …moved once, idempotent


def test_a_reading_written_by_an_older_build_since_never_replaces_the_newer(tmp_path):
    """An older build on the same file (an installed stdio MCP) still writes its readings among the settings: moved
    again at the next open, they must not replace what the table holds — a record of commits git has since forgotten."""
    path = str(tmp_path / "s.db")
    s = SqliteStorage(path)
    s.store_reading(past.KEPT + "repo", '{"made": ["c1", "c2"]}')
    s.close()
    with sqlite3.connect(path) as c:
        c.execute("INSERT INTO settings (key, value) VALUES (?, ?)", (past.KEPT + "repo", '{"made": ["c1"]}'))
    s = SqliteStorage(path)
    assert s.get_reading(past.KEPT + "repo") == '{"made": ["c1", "c2"]}' and s.get_setting(past.KEPT + "repo") is None
    s.close()


def test_the_migration_names_every_reading_past_keeps():
    prefixes, keys = SQ._PAST_READINGS
    assert {past.CARRIED, past.KEPT, past.WALKED, past.READING} == set(prefixes) and {past.DELIVERED, past.READ_IN} == set(keys)
