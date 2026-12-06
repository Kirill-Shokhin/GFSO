"""The pass that reads the old mode record into the nodes of every project of this home nobody opens
(`Engine.read_the_old_mode_record`, which every start also runs): a copy of each file it changes is kept beside it, what
it moved is said on the project's log, and a scan after it finds none left (docs/notes/MODE_ON_THE_NODE.md step 4)."""
from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Optional

from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.adapters.agents.human import HumanAgent
from gfso.config import data_dir
from gfso.engine import MODE_RECORD_READ, SYSTEM_PARTY_READ, Engine

#: the suffix of the copy a pass keeps of a file before it changes it
BEFORE = ".before-mode-read"


def pending(db: Path) -> bool:
    """Does this graph carry an old mode record not yet read into its nodes? Read only; not a graph: no."""
    try:
        with closing(sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=10)) as g:
            keys = {k for (k,) in g.execute("SELECT key FROM settings WHERE key IN (?, ?, ?) AND value != ''",
                                            ("mode", SYSTEM_PARTY_READ, MODE_RECORD_READ))}
    except sqlite3.DatabaseError:
        return False
    return "mode" in keys and not {SYSTEM_PARTY_READ, MODE_RECORD_READ} <= keys


def read_them(data: Optional[Path] = None) -> dict:
    """{file name: what was said} for every pending graph under `data` (this home's by default), each copied whole first
    (`BEFORE`, sqlite's own backup: the write-ahead log with it) and read by an engine that is not started — nothing
    runs, no clock ticks —, and {file name: {"left": why}} for one still pending after it."""
    out = {}
    for f in sorted(Path(data or data_dir()).glob("*.db")):
        if not pending(f):
            continue
        with closing(sqlite3.connect(f, timeout=10)) as src, closing(sqlite3.connect(f"{f}{BEFORE}")) as dst:
            src.backup(dst)
        storage = SqliteStorage(str(f))
        try:
            out[f.name] = Engine(storage, HumanAgent(), llm=None).read_the_old_mode_record()
        finally:
            storage.close()
        if pending(f):
            out[f.name] = {"left": "its record is still unread after the pass"}
    return out
