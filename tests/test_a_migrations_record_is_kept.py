"""A storage migration changes a node's state, criteria or mappings under a signal log that says otherwise — logged as a
migration, never as a signal (nobody sent one). That entry is the only record of the change (Thm 11: every decision
has a record; §11.1), so the pipeline log's cap trims everything but it.

CONTROLS: drop `AND source != 'migration'` from `SqliteStorage.log_pipeline`'s trim and the first test
goes red; drop the closing's migration rows and the second does.
"""
from __future__ import annotations

from gfso.adapters.storage.sqlite import SqliteStorage


def test_a_migrations_entry_outlives_the_pipeline_logs_cap(tmp_path):
    s = SqliteStorage(str(tmp_path / "g.db"))
    s.log_pipeline("2026-12-02 00:00:00", "migration", "root.a: stored in OVERDUE — now ESCALATED (a migration)")
    for i in range(10_050):
        s.log_pipeline("2026-12-02 00:00:01", "engine", f"note {i}")
    rows = [r[0] for r in s._conn.execute("SELECT source FROM pipeline_log")]
    assert "migration" in rows, "the only record of a migration was trimmed with the notes"
    assert rows.count("engine") <= 10_000, "the cap still bounds everything else"


def test_the_closing_of_an_older_builds_open_dep_record_is_recorded(tmp_path):
    """An older build left a provisional Dep record open after its node left BLOCKED; adding `closed` closes it while the
    BLOCK on the signal log still names it open — so the closing is recorded, as a migration (Thm 11)."""
    db = str(tmp_path / "g.db")
    s = SqliteStorage(db)
    s._conn.execute("INSERT INTO dep_edges (from_id, to_id, discovered, glue, provisional) VALUES ('a', 'b', 1, '', 1)")
    s._conn.execute("ALTER TABLE dep_edges DROP COLUMN closed")
    s._conn.commit()
    s._conn.close()
    s = SqliteStorage(db)
    assert s._conn.execute("SELECT closed, provisional FROM dep_edges WHERE from_id = 'a'").fetchone()[:] == (1, 0)
    notes = [r[0] for r in s._conn.execute("SELECT message FROM pipeline_log WHERE source = 'migration'")]
    assert any("b:" in n and "from a" in n for n in notes), notes
