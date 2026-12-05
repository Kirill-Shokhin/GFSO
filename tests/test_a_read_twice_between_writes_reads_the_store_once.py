"""Whole-table reads are kept until the next write: one question about the frontier read the task table 690 times and
its edges 176 — 24 s on a 400-node graph, every verb's answer and the page waiting on it (measured 2026-11-13). Kept,
they must never be stale: a write is seen at once, and a caller's unsaved change to a task it was handed is not."""
from dataclasses import replace

import pytest

from gfso.adapters.storage import sqlite as sqlite_store
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.core.types import CheckResult, Criteria, Spec, State, Task, TaskId


def _task(i: str) -> Task:
    return Task(id=TaskId(i), spec=Spec(description=i, criteria=(Criteria(name="c", description="c holds"),)))


def test_reads_between_writes_ask_the_store_once_and_a_write_is_seen_at_once(tmp_path):
    s = SqliteStorage(str(tmp_path / "s.db"))
    s.save_task(_task("a"))
    asked = []
    real = s._conn
    s._conn = type("Counted", (), {"execute": lambda self, q, *a: (asked.append(q), real.execute(q, *a))[1],
                                   "__getattr__": lambda self, n: getattr(real, n)})()
    for _ in range(50):
        assert [str(t.id) for t in s.get_all_tasks()] == ["a"]
        s.get_task(TaskId("a"))
    assert sum(q == "SELECT * FROM tasks" for q in asked) == 1
    s.save_task(_task("b"))
    assert sorted(str(t.id) for t in s.get_all_tasks()) == ["a", "b"]
    s._conn = real


def test_a_change_not_saved_is_not_seen_and_a_saved_one_is(tmp_path):
    s = SqliteStorage(str(tmp_path / "s.db"))
    s.save_task(_task("a"))
    t = s.get_task(TaskId("a"))
    t.state = State.DONE                                         # …set and not saved
    assert s.get_task(TaskId("a")).state == State.IDLE
    s.save_task(replace(t))
    assert s.get_task(TaskId("a")).state == State.DONE


def test_a_write_by_another_connection_is_seen(tmp_path):
    """Kept by one store, a second store's write on the same file went unseen (critic): the file's version decides."""
    a, b = SqliteStorage(str(tmp_path / "s.db")), SqliteStorage(str(tmp_path / "s.db"))
    a.save_task(_task("r"))
    assert [str(t.id) for t in a.get_all_tasks()] == ["r"]
    b.save_task(replace(_task("x"), parent_id=TaskId("r")))
    assert a.get_task(TaskId("x")) is not None and [str(t.id) for t in a.get_children(TaskId("r"))] == ["x"]


def test_a_read_inside_a_write_that_rolls_back_is_not_kept(tmp_path):
    s = SqliteStorage(str(tmp_path / "s.db"))
    s.save_task(_task("a"))
    with pytest.raises(RuntimeError), s._write() as c:
        c.execute("UPDATE tasks SET state = 'DONE' WHERE id = 'a'")
        s.get_task(TaskId("a"))                                  # …a read kept inside the write
        raise RuntimeError("undone")
    assert s.get_task(TaskId("a")).state == State.IDLE


def test_a_store_read_after_its_close_says_so(tmp_path):
    s = SqliteStorage(str(tmp_path / "s.db"))
    s.save_task(_task("a"))
    s.get_task(TaskId("a"))
    s.close()
    with pytest.raises(Exception):
        s.get_task(TaskId("a"))


def _asked(s):
    """The statements the store runs from here on."""
    ran = []
    s._conn.set_trace_callback(ran.append)
    return ran


def test_a_kept_answer_takes_no_lock_in_one_reading(tmp_path):
    """Taken at each of the ten thousands of kept answers a graph read asks, the store's lock was handed from reader to
    reader: eight reads of 0.3 s each took 22."""
    s = SqliteStorage(str(tmp_path / "s.db"))
    s.save_task(_task("a"))
    taken, lock = [], s._kept._lock

    class Counted:
        def __enter__(self):
            taken.append(1)
            return lock.__enter__()

        def __exit__(self, *a):
            return lock.__exit__(*a)
    s._kept._lock = Counted()
    with s.one_read():
        s.get_task(TaskId("a"))
        s.get_critique(TaskId("a"))
        s.get_setting("k")
        s.get_exec_verdict(TaskId("a"))
        before = len(taken)
        for _ in range(100):
            s.get_task(TaskId("a"))
            s.get_critique(TaskId("a"))
            s.get_setting("k")
            s.get_exec_verdict(TaskId("a"))
    assert len(taken) == before


def test_a_write_leaves_the_tables_it_did_not_write_kept(tmp_path):
    """A beat of the clock — a setting — reads no node and no record again; each table's own write is seen at once."""
    s = SqliteStorage(str(tmp_path / "s.db"))
    s.save_task(_task("a"))
    s.store_critique("a", "c1")
    s.store_exec_verdict(TaskId("a"), "v1")
    s.get_task(TaskId("a")), s.get_critique("a"), s.get_exec_verdict(TaskId("a"))
    ran = _asked(s)
    s.store_setting("clock_beat", "1")
    assert s.get_task(TaskId("a")) and s.get_critique("a") == "c1" and s.get_exec_verdict(TaskId("a")) == "v1"
    assert not [q for q in ran if q.startswith("SELECT")], ran
    s.store_critique("a", "c2")
    s.store_exec_verdict(TaskId("a"), "v2")
    s.store_setting("clock_beat", "2")
    assert (s.get_critique("a"), s.get_exec_verdict(TaskId("a")), s.get_setting("clock_beat")) == ("c2", "v2", "2")


def test_a_nodes_checks_and_the_log_are_seen_as_they_are_written(tmp_path):
    """CONTROL: each write marked as another table's — the kept answer stood."""
    s = SqliteStorage(str(tmp_path / "s.db"))
    checks = lambda: [(c.check_name, c.passed) for c in s.get_check_results(TaskId("a"))]
    log = lambda: [r["signal"] for r in s.load_audit()]
    entry = lambda sig: {"ts": "2026-12-04T10:00:00", "task_id": "a", "signal": sig, "new_state": "OFFERED"}
    for k in range(1, 4):
        s.store_check_results(TaskId("a"), [CheckResult("CHECK-1", k % 2 == 0, "why")])
        assert checks() == [("CHECK-1", k % 2 == 0)]
        s.append_audit(entry("ASSIGN"))
        assert log() == ["ASSIGN"] * k
    with s.one_read():
        before = checks(), log()
        s.store_check_results(TaskId("a"), [])
        s.append_audit(entry("ACCEPT"))
        assert (checks(), log()) == ([], [*before[1], "ACCEPT"])


def test_what_is_derived_of_the_graph_goes_with_any_write(tmp_path):
    s = SqliteStorage(str(tmp_path / "s.db"))
    made = []
    read = lambda: s.kept("d", lambda: made.append(1) or len(made))
    assert (read(), read()) == (1, 1)
    for k, write in enumerate((lambda: s.store_setting("k", "v"), lambda: s.save_task(_task("a")),
                               lambda: s.store_critique("a", "c"), lambda: s.store_exec_verdict(TaskId("a"), "v"),
                               lambda: s.store_check_results(TaskId("a"), [])), 2):
        write()
        assert read() == k


def test_a_read_inside_a_write_not_saved_is_kept_by_no_one(tmp_path):
    """A row read inside an open write and kept would be served with no lock to a reading, and after a rollback, to all."""
    s = SqliteStorage(str(tmp_path / "s.db"))
    s.save_task(_task("a"))
    with pytest.raises(RuntimeError), s.saved_together():
        s.save_task(_task("b"))
        assert sorted(str(t.id) for t in s.get_all_tasks()) == ["a", "b"]
        raise RuntimeError("undone")
    with s.one_read():
        assert [str(t.id) for t in s.get_all_tasks()] == ["a"]


def test_the_log_read_after_an_entry_reads_that_entry_alone_and_stands_as_written(tmp_path, monkeypatch):
    """The log is only appended to: read whole after each entry, it was 0.19 s of the metrics read after every move on
    4470 entries (measured 2026-12-05). After an entry, its own row alone is read — and the log stands as written: an
    entry written inside a write undone is in no later read, another connection's entries are, and a log written over
    under it is read whole again."""
    s, other = SqliteStorage(str(tmp_path / "s.db")), SqliteStorage(str(tmp_path / "s.db"))
    entry = lambda sig: {"ts": "2026-12-05T10:00:00", "task_id": "a", "signal": sig, "new_state": "OFFERED"}
    log = lambda: [r["signal"] for r in s.load_audit()]
    for _ in range(20):
        s.append_audit(entry("ASSIGN"))
    assert log() == ["ASSIGN"] * 20
    read, row = [], sqlite_store._audit_row
    monkeypatch.setattr(sqlite_store, "_audit_row", lambda r: read.append(r["id"]) or row(r))
    s.append_audit(entry("ACCEPT"))
    assert log() == ["ASSIGN"] * 20 + ["ACCEPT"] and read == [21], read
    with pytest.raises(RuntimeError), s.saved_together():
        s.append_audit(entry("DELIVER"))
        assert log()[-1] == "DELIVER"
        raise RuntimeError("undone")
    other.append_audit(entry("BLOCK"))
    assert log() == ["ASSIGN"] * 20 + ["ACCEPT", "BLOCK"]
    other._conn.execute("DELETE FROM audit_log WHERE signal = 'ASSIGN'")
    other._conn.commit()
    assert log() == ["ACCEPT", "BLOCK"]


def test_the_log_read_stays_true_to_the_file_after_a_rollback_and_another_connections_rewrite(tmp_path):
    """Read on from its last kept entry, the log is still the file's: an entry undone with its write is in no read, an
    earlier entry another connection rewrote — as many entries as before — is read as rewritten, and its additions are
    read."""
    s, other = SqliteStorage(str(tmp_path / "s.db")), SqliteStorage(str(tmp_path / "s.db"))
    entry = lambda sig: {"ts": "2026-12-05T10:00:00", "task_id": "a", "signal": sig, "new_state": "OFFERED"}
    log = lambda: [r["signal"] for r in s.load_audit()]
    for sig in ("ASSIGN", "ACCEPT"):
        s.append_audit(entry(sig))
    assert log() == ["ASSIGN", "ACCEPT"]
    with pytest.raises(RuntimeError), s.saved_together():
        s.append_audit(entry("DELIVER"))
        assert log() == ["ASSIGN", "ACCEPT", "DELIVER"]
        raise RuntimeError("undone")
    s.append_audit(entry("PASS"))                           # …under the id the undone entry had
    assert log() == ["ASSIGN", "ACCEPT", "PASS"]
    other._conn.execute("UPDATE audit_log SET signal = 'CHALLENGE' WHERE id = 1")
    other._conn.commit()
    assert log() == ["CHALLENGE", "ACCEPT", "PASS"]
    other.append_audit(entry("BLOCK"))
    assert log() == ["CHALLENGE", "ACCEPT", "PASS", "BLOCK"]
