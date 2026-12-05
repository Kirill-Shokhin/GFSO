"""A line of the explanatory log (`pipeline_log`) drops no kept read: the table, the edges, the settings, the critiques and
every reading derived from them are answered without a statement after it, the log itself with the new line — in this
process and in a second one. Any other write is seen at once — written through to what is kept, or read anew — and
drops every derived reading; a second store on the file answers the same."""
from dataclasses import replace

import pytest

from gfso import tools as T
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.core.types import Criteria, DepEdge, Spec, State, Task, TaskId
from gfso.issuer import refined
from tests.support import make_engine

TS = "2026-12-03 10:00:00"


def _task(i: str, parent=None) -> Task:
    return Task(id=TaskId(i), spec=Spec(description=i, criteria=(Criteria(name="c", description="c holds"),)),
                parent_id=parent and TaskId(parent))


def _store(tmp_path) -> SqliteStorage:
    s = SqliteStorage(str(tmp_path / "s.db"))
    s.save_task(_task("r"))
    s.save_task(_task("a", "r"))
    s.add_dep_edge(DepEdge(TaskId("r"), TaskId("a"), glue="reads it"))
    s.store_setting("k", "v")
    s.store_critique(TaskId("a"), "{}")
    return s


def _reads(s):
    """Each kept read, its derived one an object of its own making."""
    return ({i: t.state for i, t in s.task_view().items()}, [str(t.id) for t in s.get_children(TaskId("r"))],
            s.get_dep_edges(), s.get_setting("k"), s.get_critique(TaskId("a")), s.kept(("derived",), object))


def _statements(s, read) -> tuple:
    ran = []
    s._conn.set_trace_callback(ran.append)
    try:
        out = read()
    finally:
        s._conn.set_trace_callback(None)
    return out, [q for q in ran if "data_version" not in q]


def test_no_kept_read_is_made_again_after_a_line_and_the_log_answers_it(tmp_path):
    s = _store(tmp_path)
    before = _reads(s)
    for i in range(20):
        s.log_pipeline(TS, "delegate", f"a: line {i}")
        assert _statements(s, lambda: _reads(s)) == (before, [])
        assert s.get_pipeline(about="a: ")[-1]["message"] == f"a: line {i}"


@pytest.mark.parametrize("write, at", [
    (lambda s: s.update_task(TaskId("a"), state=State.DONE), 0),
    (lambda s: s.save_task(_task("b", "r")), 1),
    (lambda s: s.add_dep_edge(DepEdge(TaskId("a"), TaskId("r"), glue="x")), 2),
    (lambda s: s.store_setting("k", "w"), 3),
    (lambda s: s.store_critique(TaskId("a"), '{"x": 1}'), 4)])
def test_any_other_write_is_seen_and_drops_every_derived_reading_a_line_beside_it_or_not(tmp_path, write, at):
    s = _store(tmp_path)
    before = _reads(s)
    s.log_pipeline(TS, "delegate", "before")
    write(s)
    s.log_pipeline(TS, "delegate", "after")
    after = _reads(s)
    assert after[at] != before[at] and after[5] is not before[5]
    assert after[:5] == _reads(SqliteStorage(str(tmp_path / "s.db")))[:5]      # …nothing kept is behind the file


def test_a_second_process_reads_the_line_and_its_own_write_is_read_past_a_line_here(tmp_path):
    """`PRAGMA data_version` moves for another connection's write alone; a line committed here after it hides none."""
    s = _store(tmp_path)
    other = SqliteStorage(str(tmp_path / "s.db"))
    _reads(s)
    s.log_pipeline(TS, "delegate", "a: here")
    assert other.get_pipeline()[-1]["message"] == "a: here"
    other.save_task(replace(_task("a", "r"), state=State.DONE))
    s.log_pipeline(TS, "delegate", "a: again")
    assert _reads(s)[0]["a"] is State.DONE
    other.log_pipeline(TS, "delegate", "a: there")
    assert s.get_pipeline()[-1]["message"] == "a: there"


def test_a_line_inside_a_write_leaves_that_write_to_drop_what_was_read_in_it(tmp_path):
    s = _store(tmp_path)
    with s._write() as c:
        s.log_pipeline(TS, "delegate", "a: inside")
        s.task_view()
        c.execute("UPDATE tasks SET state = 'DONE' WHERE id = 'a'")
    assert s.get_task(TaskId("a")).state is State.DONE


def test_what_the_system_reads_off_the_log_answers_a_new_line(tmp_path):
    e = make_engine(_store(tmp_path))
    assert not refined(e, "a")
    T.get_graph(e)
    e.emit_info("issuer", "a: issuer, on plan — refine")
    assert refined(e, "a") and e.pipeline_log()[-1]["message"].endswith("refine")
