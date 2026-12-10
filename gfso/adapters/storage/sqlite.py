"""SQLite StoragePort — persistent storage."""
from __future__ import annotations

import copy
import json
import logging
import os
import sqlite3
import threading
from contextlib import closing, contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional
from urllib.request import pathname2url

from gfso import __version__

from gfso.core.types import (
    TaskId, AgentId, Task, State, DoneReason, AutonomyLevel,
    Spec, Criteria, Probe, CriterionMapping, RiskMapping, AcceptedRiskItem, Register,
    CheckResult, Recommendation, DepEdge, seams_apart,
    StoragePort, TERMINAL_STATES, RETIRED_STATES, state_named,
)
from gfso.config import PERSONS_NAMES, PIPELINE_PAGE, USAGE_PAGE, Waited, agent_id
from gfso.core.graph.model import LANDED, PAUSE_KEY
from gfso.adapters.storage import person

log = logging.getLogger(__name__)


def _state_of(row: sqlite3.Row) -> "tuple[State, Optional[DoneReason]]":
    # Read-side migration: pre-v3.7 DBs stored cancellation as DONE(reason=CANCELLED); canon v3.7
    # gives it its own terminal state (§12.6). Map on read — no new writes produce the legacy form.
    state = state_named(row["state"])   # a retired name another process wrote still reads
    done_reason = DoneReason[row["done_reason"]] if row["done_reason"] else None
    if state == State.DONE and done_reason == DoneReason.CANCELLED:
        state, done_reason = State.ABANDONED, None
    return state, done_reason


def _epoch(ts) -> Optional[float]:
    try:
        return datetime.fromisoformat(ts).timestamp() if ts else None
    except ValueError:
        return None


def _all(c, sql: str) -> list:
    """The rows of `sql`, or none where an older file lacks the table: that fact is then absent, not the
    whole project."""
    try:
        return c.execute(sql).fetchall()
    except sqlite3.OperationalError:
        return []


def _one(c, sql: str):
    return (_all(c, sql) or [None])[0]


def _json_or_none(value: Optional[str]) -> Optional[dict]:
    try:
        return json.loads(value) if value else None
    except ValueError:
        return None


def _mode_named(value: str) -> Optional[str]:
    try:
        return json.loads(value).get("mode")
    except (ValueError, AttributeError):
        return value or None


#: the settings an earlier build's mode record is read into the nodes by, once (`Engine.read_the_old_mode_record`)
_OLD_RECORD_READ = ("system_party_read", "mode_record_read")


def _live_parties(c) -> list[str]:
    """Who holds or issues a live node of a project's file — its holders, its roots' recorded issuers — with the system
    party where its sessions perform one (the hands a consent named), or where an earlier build's mode record not read
    into the nodes yet will hand one to it as its reading does (`Engine.read_the_old_mode_record`): under AUTO a root the
    person issues to another, under a dispatched record a node the standing agent holds. What decides whether the system
    starts sessions there (`Engine.system_starts_sessions`), read without opening it."""
    ended = ", ".join(f"'{s.name}'" for s in TERMINAL_STATES)
    rows = _all(c, f"SELECT id, assignee, parent_id FROM tasks WHERE state NOT IN ({ended})")
    live, roots = {r[0]: r[1] for r in rows}, [r[0] for r in rows if r[2] is None]
    kept = dict(_all(c, "SELECT key, value FROM settings WHERE key LIKE 'issuer:%' OR key LIKE 'perform:%' OR key IN "
                        "('mode', " + ", ".join(f"'{k}'" for k in _OLD_RECORD_READ) + ")"))
    out = {*filter(None, live.values())}
    for k, v in kept.items():
        node = k.partition(":")[2]
        if k.startswith("issuer:") and node in live:
            out.add(v)
        elif k.startswith("perform:") and node in live:
            out.add((_json_or_none(v) or {}).get("hands") and "system")
    old = _json_or_none(kept.get("mode")) or {}
    if not all(kept.get(k) for k in _OLD_RECORD_READ):
        handed = old.get("mode") == "auto" and any(
            str(live[r]) not in PERSONS_NAMES and str(kept.get(f"issuer:{r}") or live[r]) in PERSONS_NAMES for r in roots)
        dispatched = old.get("perform") == "dispatch" and str(agent_id()) in map(str, live.values())
        out.add("system" if handed or dispatched else None)
    return sorted(filter(None, map(str, out)))


def _looked_at(db_path: str):
    """A file this process has not opened as a store, opened to be read alone (`peek_project` says why so)."""
    how = "mode=ro" if os.path.exists(db_path + "-wal") else "immutable=1"
    c = sqlite3.connect(f"file:{pathname2url(os.path.abspath(db_path))}?{how}", uri=True)
    c.row_factory = sqlite3.Row
    return closing(c)


def settings_of(db_path: str) -> Optional[dict]:
    """A project's own settings — the system's record of it that outlives the server — read from its file without
    opening it as a store; None where no file stands or none reads, {} where a file older than settings holds none."""
    if not os.path.exists(db_path):
        return None
    try:
        with _looked_at(db_path) as c:
            if not c.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'settings'").fetchone():
                return {}
            return dict(c.execute("SELECT key, value FROM settings").fetchall())
    except sqlite3.Error:
        return None


def live_nodes(db_path: str, idle: bool = False) -> list[str]:
    """A project's nodes issued and not terminal, as its file records them — the work a deletion would end with no
    cancel (§12.6); [] where no file stands or none reads. `idle`: an IDLE node too — one a crash left mid-ASSIGN."""
    if not os.path.exists(db_path):
        return []
    try:
        with _looked_at(db_path) as c:
            return [r[0] for r in _all(c, "SELECT id, state FROM tasks ORDER BY created_at")
                    if state_named(r[1]) not in TERMINAL_STATES | (set() if idle else {State.IDLE})]
    except sqlite3.Error:
        return []


def peek_work(db_path: str, keys: tuple = (), states: frozenset = frozenset()) -> Optional[dict]:
    """A project's work as its file records it, read without opening it as a store (`peek_project` says why):
    {"nodes": {node: (holder, state)} of every node, "log": [(node, signal, old state, new state,
    commit, repository, signer, ts)] of its accepted ACCEPTs, DELIVERs and moves into or out of a state named in
    `states`, oldest first, "landed": the commit its accepted result landed as, or None, "kept": {key: value} of its
    settings and readings named in `keys`}; None where no file stands or none reads."""
    if not os.path.exists(db_path):
        return None
    try:
        with _looked_at(db_path) as c:
            work = ", ".join(f"'{s}'" for s in states) or "NULL"
            named = lambda s: s and state_named(s).name                                       # noqa: E731
            landed = _one(c, f"SELECT value FROM settings WHERE key = '{LANDED}'")
            return {"nodes": {r[0]: (r[1], named(r[2])) for r in _all(
                        c, "SELECT id, assignee, state FROM tasks")},
                    "log": [(r[0], r[1], named(r[2]), named(r[3]), *r[4:]) for r in _all(
                        c, "SELECT task_id, signal, old_state, new_state, delivered_commit, delivered_repository, "
                           "source, ts FROM audit_log WHERE rejected = 0 AND (signal IN ('ACCEPT', 'DELIVER') OR "
                           f"old_state IN ({work}) OR new_state IN ({work})) ORDER BY id")],
                    "landed": landed and landed[0] and json.loads(landed[0]).get("sha"),
                    "kept": {r[0]: r[1] for t in ("settings", "readings") for r in _all(
                        c, f"SELECT key, value FROM {t} WHERE key IN (" + ", ".join(f"'{k}'" for k in keys) + ")")}
                    if keys else {}}
    except (sqlite3.Error, KeyError, ValueError, AttributeError):
        return None


def holds_a_live_node(db_path: str, name: str) -> Optional[bool]:
    """Does `name` hold a node not ended in a project's file — read without opening it as a store (`peek_project` says
    why)? None where the file does not read."""
    if not os.path.exists(db_path):
        return False
    try:
        with _looked_at(db_path) as c:
            ended = ", ".join(f"'{s.name}'" for s in TERMINAL_STATES)
            return c.execute(f"SELECT 1 FROM tasks WHERE assignee = ? AND state NOT IN ({ended}) LIMIT 1",
                             (name,)).fetchone() is not None
    except sqlite3.Error:
        return None


class _ReadAt(threading.local):
    """The file's version a reading on this thread is made at (`KeptReads.one_read`); None outside one."""
    version = None


#: the tables no reading derived from the graph rests on (`KeptReads._since`): `readings`, what `past` kept of the
#: repositories' git — written by its reading off the request path, it staled every derivation of the graph, and the next
#: read of the metrics took the store as moved and started another reading: 2.2 s of git a page load, the frontier and
#: every kept walk made again beside it (measured on a 400-node graph, 12-09)
ASIDE = frozenset({"readings"})


class KeptReads:
    """Whole-table reads kept until the next write (`SqliteStorage._write` marks them stale), or across it where each row
    it writes is written through (`rows`): one question about the frontier read the whole task table 690 times and its
    edges 176 — 24 s on a 400-node graph, the page's and every verb's answer waiting on it (measured 2026-11-13). Read
    under the store's own lock, so no read lands inside a write."""

    def __init__(self, lock, version, writing):
        self._gen, self._whole, self._of, self._kept, self._lock, self._version = 0, 0, {}, {}, lock, version
        self._graph = 0             # the last write a derived reading rests on: any but to a table `ASIDE`
        self._writing = writing
        self._at = _ReadAt()
        self._over: dict = {}       # {table: {row key: row}} the open write wrote through (`put`), not yet committed
        self._dirty: set = set()    # …and the tables it staled: a read of one inside it is its own, kept by no one
        self._written: set = set()  # …every table the open write named, inside a larger one or not

    def stale(self, table: str | None = None) -> None:
        """Every read kept so far is out of date — of the tables read whole, only `table`'s where a write names it."""
        self._gen += 1
        if table not in ASIDE:
            self._graph = self._gen
        if table is None:
            self._whole = self._gen
        else:
            self._of[table] = self._gen
        self._written.add(table)
        if self._writing():
            self._dirty.add(table)

    def rows(self, table: str, read):
        """`read()`'s {row key: row} of `table`, kept across its writes, each of which writes its own row through (`put`):
        staled whole by each, one node written decoded the 975-node table 14-23 times, and a rewrite of 700 nodes took
        an hour (measured 2026-12-05)."""
        return self.get(table, read, table + ":rows")

    def put(self, table: str, key, row) -> None:
        """`row` written under `key` to `table` by the open write: seen by the writer at once, by the rest at its commit
        (`ended`), by no one after its rollback."""
        self._over.setdefault(table, {})[str(key)] = row

    def ended(self, saved: bool) -> None:
        """The open write committed (`saved`) or rolled back: what it wrote through joins the kept rows, or is dropped. A
        table it wrote with no row put through is read anew: kept across writes, its rows would stand stale for good."""
        over, written, self._over, self._dirty, self._written = self._over, self._written, {}, set(), set()
        for table in written - over.keys():
            self._kept.pop(table, None)
        for table, rows in over.items():
            if saved and (hit := self._kept.get(table)) is not None:
                self._kept[table] = (hit[0], {**hit[1], **rows})   # …a new map: a reading holds the old one with no lock

    def _since(self, table: str | None) -> int:
        """The last write that moved what a read rests on: `table` alone, or (None) anything of the graph's."""
        return self._graph if table is None else max(self._whole, self._of.get(table, 0))

    @contextmanager
    def one_read(self):
        """A reading that asks the file's version once: asked before each kept answer, `PRAGMA data_version` was a statement
        per kept read — 106k for one graph read of 932 nodes. A write of this process still moves `_gen` inside it."""
        if self._at.version is not None:
            yield
            return
        with self._lock:
            self._at.version = self._version()
        try:
            yield
        finally:
            self._at.version = None

    def get(self, key, read, table: str | None = None):
        """`read()`'s answer as kept since the last write (to `table`, where it reads that one alone), read anew after
        one — a clock's beat read 965 nodes and 1300 records again. In a reading (`one_read`)
        an answer kept is returned with no lock: taken at each of the ten thousands a graph read asks, the lock was handed
        from reader to reader, and eight reads of 0.3 s each took 22 (measured on 965 nodes)."""
        # …not while a write stands open: its writer is served its own rows under the lock, the rest wait for its end
        if (at := self._at.version) is not None and not self._over and (hit := self._kept.get(key)) is not None and (
                hit[0] == (self._since(table), at)):
            return hit[1]
        with self._lock:
            # …and the file's own version: a write by another connection (a second process on the file) moves it
            now = (self._since(table), v if (v := self._at.version) is not None else self._version())
            mine = self._over.get(key)          # …only the writer, holding the lock, reaches here while it stands
            if (hit := self._kept.get(key)) is None or hit[0] != now:
                if mine or (self._dirty - ASIDE if table is None else {None, table} & self._dirty):
                    return read()               # …the open write's own rows: kept, a reading would be served them with no lock
                self._kept[key] = hit = (now, read())
            return {**hit[1], **mine} if mine else hit[1]


def by_parent(tasks: dict) -> dict:
    """{parent id: [its children]} of `tasks`: a child read by scanning every node, per call, was the quadratic again."""
    by: dict = {}
    for t in tasks.values():
        if t.parent_id is not None:
            by.setdefault(str(t.parent_id), []).append(t)
    return by


def _by_task(rows) -> dict:
    """{task id: its rows} of a table's rows, in their order."""
    by: dict = {}
    for r in rows:
        by.setdefault(r["task_id"], []).append(r)
    return by


def _audit_row(r) -> dict:
    """One entry of the log as `load_audit` answers it."""
    return {
        "ts": r["ts"], "task_id": r["task_id"], "signal": r["signal"],
        "old_state": r["old_state"], "new_state": r["new_state"],
        "effects": json.loads(r["effects_json"] or "[]"), "rejected": bool(r["rejected"]),
        "error": r["error"], "source": r["source"], "reason": r["reason"],
        "justification": r["justification"], "result": r["result"],
        "failed_criteria": json.loads(r["failed_criteria_json"] or "[]"),
        "action": r["action"], "in_flight": r["in_flight"],
        "spec": (r["spec_json"] if "spec_json" in r.keys() else None),
        "revision_reason": r["revision_reason"],
        "artifact": r["artifact"] if "artifact" in r.keys() else None,
        "commit": r["delivered_commit"] if "delivered_commit" in r.keys() else None,
        "repository": r["delivered_repository"] if "delivered_repository" in r.keys() else None,
        "build": r["delivered_build"] if "delivered_build" in r.keys() else None,
        "serves": r["delivered_serves"] if "delivered_serves" in r.keys() else None,
        "by_system": bool(r["by_system"]),
        "via": r["via"] if "via" in r.keys() else None,
        "bound": r["bound"] if "bound" in r.keys() else None,
        "move": r["move"] if "move" in r.keys() else None,
        "self_validation": r["self_validation"] if "self_validation" in r.keys() else None}


def peek_project(db_path: str) -> Optional[dict]:
    """What a project IS, read from a file this process has not opened as a store: its root (goal
    name, state, started), its last protocol event, its spend and its mode — None when there is no
    file or nothing readable (one bad file must not cost a picker the list). A list of projects is
    answered from here and never by building an engine: that starts its dispatcher, and an AUTO
    project's clock and machine issuer then act — paid calls woken by a look (2026-10-24).

    "Last" is the last act of a party or model call in the log, not the file's stamp: an engine
    merely loaded rewrites its file, so by mtime the projects someone LOOKED at today rose above the
    runs actually worked in.

    `immutable` when no WAL lies beside it: a read-only open of a closed WAL database still
    CREATES an empty `-wal` and `-shm` (measured 2026-09-24) — litter in the data dir, on every
    look. With a WAL present its frames are part of the data, so the read-only open reads them;
    it writes no WAL of its own."""
    if not os.path.exists(db_path):
        return None
    try:
        with _looked_at(db_path) as c:
            root = _one(c, "SELECT state, done_reason, spec_json, created_at FROM tasks "
                              "WHERE parent_id IS NULL ORDER BY created_at LIMIT 1")
            spent = _one(c, "SELECT MAX(ts), SUM(cost_usd) FROM llm_usage")
            # who ran it: the models of its sessions that did work — a refusal spends nothing — costliest first
            models = [r[0] for r in _all(c, "SELECT model FROM llm_usage WHERE model != '' AND (cost_usd > 0 "
                                              "OR input_tokens > 0 OR output_tokens > 0 OR cache_input_tokens > 0) "
                                              "GROUP BY model ORDER BY SUM(cost_usd) DESC")]
            # a party's act, not the clock's: lapses fire on a mere load of an old project's engine
            # (dozens within one minute on 2026-10-24), and a lapse is no one working in it
            acted = ((_one(c, "SELECT MAX(ts) FROM audit_log WHERE source IS NOT NULL") or (None,))[0]
                     or (_one(c, "SELECT MAX(ts) FROM audit_log") or (None,))[0])
            mode = _one(c, "SELECT value FROM settings WHERE key = 'mode'")
            parties = _live_parties(c)
            stop = _one(c, f"SELECT value FROM settings WHERE key = '{PAUSE_KEY}'")
            # …the moves its parties made beyond giving the work out: a graph people hold calls no model, and "never
            # ran" by spend alone offered a 400-node development graph for deletion (the author, 2026-11-13)
            moves = (_one(c, "SELECT COUNT(*) FROM audit_log WHERE rejected = 0 AND signal != 'ASSIGN' "
                             "AND source IS NOT NULL") or (0,))[0]          # …a party's, not the clock's lapse
    except sqlite3.Error:
        return None
    out = {"goal": None, "last": max(filter(None, (_epoch(spent and spent[0]), _epoch(acted))),
                                     default=None),
           "cost": round(spent[1] or 0.0, 2) if spent else 0.0,
           "mode": mode and _mode_named(mode[0]), "models": models, "moves": moves,
           "parties": parties,
           # the stop as set — {by, at, why} — the one record `Stops.paused` reads; None while it runs
           "stopped": _json_or_none(stop and stop[0])}
    if root is not None:
        try:
            state, reason = _state_of(root)
        except KeyError:
            return out
        out["goal"] = {"state": state.name, "done_reason": reason and reason.name,
                       "name": json.loads(root["spec_json"]).get("name") or None,
                       "started": _epoch(root["created_at"])}
    return out


class _KeptReading:
    """The store's doors onto its kept reads (`KeptReads`, at `_kept`): a reading derived from the whole graph, and a
    reading of the whole of it that asks the file's version once."""

    def kept(self, key, read):
        """`StoragePort.kept`."""
        return self._kept.get(("derived", key), read)

    def one_read(self):
        """`StoragePort.one_read`."""
        return self._kept.one_read()

    def _table(self, table: str, value: str, key: str = "task_id") -> dict:
        """{`key`: `value`} of a table, read whole once and kept, each write of it written through (`_keep`)."""
        return self._kept.rows(table, lambda: {r[key]: r[value] for r in self._conn.execute(
            f"SELECT {key}, {value} FROM {table}")})

    def _keep(self, table: str, rows, value: str, key: str = "task_id") -> None:
        """Write `rows` {`key`: `value`} into `table`, through to its kept reading. Rows given as `change(get)` are made
        from the file under its own write lock (`BEGIN IMMEDIATE`, `StoragePort.swap_settings`): a second process over
        the same .db — a stdio MCP beside the server — waits for it, so neither reads what the other is about to write."""
        with self._write(table) as c:
            if callable(rows):
                if not c.in_transaction:
                    c.execute("BEGIN IMMEDIATE")
                rows = rows(lambda k: (r := c.execute(f"SELECT {value} FROM {table} WHERE {key} = ?",
                                                      (k,)).fetchone()) and r[0])
            c.executemany(f"INSERT OR REPLACE INTO {table} ({key}, {value}) VALUES (?, ?)", rows.items())
            for k, v in rows.items():
                self._kept.put(table, k, v)


class _KeyedValues:
    """Two small tables of {key: value}, each its own concern beside the graph's: the project's settings (the mode), and
    the readings of its repositories `past` keeps — megabytes of git's content, re-read whole with every setting while
    they were kept among them (measured 2026-12-05)."""

    def store_setting(self, key: str, value: str) -> None:
        self._keep("settings", {key: value}, "value", "key")

    def get_setting(self, key: str) -> Optional[str]:
        # …the table whole, kept (3 ms of 3 MB): read key by key, a beat of the clock every ten seconds cost each reader
        # a thousand queries, each one waiting for the store's lock
        return self._table("settings", "value", "key").get(str(key))

    def swap_settings(self, change) -> None:
        self._keep("settings", change, "value", "key")

    def store_reading(self, key: str, value: str) -> None:
        self._keep("readings", {key: value}, "value", "key")

    def get_reading(self, key: str) -> Optional[str]:
        return self._table("readings", "value", "key").get(str(key))

    def swap_readings(self, change) -> None:
        self._keep("readings", change, "value", "key")


class _Critiques:
    """The records kept per key beside the graph (checks' critiques, admissions, replacements, choices) — one table,
    its own concern: read whole, by key, or every key under a prefix."""

    def store_critique(self, task_id: TaskId, critique_json: str) -> None:
        self._keep("critiques", {task_id: critique_json}, "critique_json")

    def get_critique(self, task_id: TaskId) -> Optional[str]:
        # …the table whole, kept until its next write: a graph read asked it key by key, 2500 queries
        return self._table("critiques", "critique_json").get(str(task_id))

    def critiques_under(self, prefix: str) -> dict:
        # …off the table kept whole (`get_critique`): a scan of the file under the store's lock at each ask, it was a
        # dispatcher pass's every question about a held act or a kept authoring (~170 ms of its passes after a move)
        return {k: v for k, v in self._table("critiques", "critique_json").items() if k.startswith(prefix)}


#: a Dep record's columns, in `DepEdge`'s field order
_EDGE_FIELDS = ("from_id", "to_id", "discovered", "glue", "provisional", "closed", "declared_first", "refuted", "removed")
_INSERT_EDGE = f"INSERT INTO dep_edges ({', '.join(_EDGE_FIELDS)}) VALUES ({', '.join('?' * len(_EDGE_FIELDS))})"


def _edge_row(edge: DepEdge) -> tuple:
    return tuple(v if isinstance(v, str) else int(v) for v in (getattr(edge, k) for k in _EDGE_FIELDS))


def _seams_to_edges(conn, spec_of, spec_json, maps_of, maps_json) -> None:
    """An older engine wrote a declared Dep edge as an entry of its consumer's criteria (`dep__<producer>`, its
    `depends_on` and the glue as its description) and derived E_Dep from those entries. Dep is a primitive beside T
    (§2.7, §7.5): each such entry that pins no check becomes the declared edge record it stood for and leaves the
    spec — with its node's mappings onto it — LOGGED AS A MIGRATION, not as a signal; V loses no conjunct (the
    entry was none, `seams_apart`). An entry that pins a check on the producer's result stays a criterion and gains
    its record. One pair is one edge (§2.7), however many entries named it. Idempotent: what it converts is gone, and
    a pair already stored is not stored again."""
    conn.execute("UPDATE dep_edges SET glue = '' WHERE glue IS NULL")
    live = {(r["from_id"], r["to_id"]) for r in
            conn.execute("SELECT from_id, to_id FROM dep_edges WHERE discovered = 0 AND removed = 0")}
    notes = []
    for row in conn.execute("SELECT id, spec_json, criterion_mappings_json FROM tasks").fetchall():
        spec = spec_of(row["id"], row["spec_json"])
        try:
            kept, edges = seams_apart(spec, row["id"])
        except ValueError:          # a malformed producer (a list) is the signal gate's to refuse, never the open's
            continue
        bare = [c for c in spec.criteria if c not in kept.criteria]
        # one pair one edge, the later entry's glue (`one_per_pair`); a pair already stored is not stored again
        edges = [e for e in {(e.from_id, e.to_id): e for e in edges}.values() if (e.from_id, e.to_id) not in live]
        if not (edges or bare):
            continue
        conn.executemany(_INSERT_EDGE, [_edge_row(e) for e in edges])
        live |= {(e.from_id, e.to_id) for e in edges}
        if bare:
            names = {c.name for c in bare} - {c.name for c in kept.criteria}
            maps = tuple(m for m in maps_of(row["criterion_mappings_json"] or "[]") if m.criterion_name not in names)
            conn.execute("UPDATE tasks SET spec_json = ?, criterion_mappings_json = ? WHERE id = ?",
                         (spec_json(kept), maps_json(maps), row["id"]))
            notes.append(f"{row['id']}: {', '.join(f'{c.name} ({c.depends_on})' for c in bare)} — a Dep edge's "
                         f"declaration an older engine kept among the criteria, now its declared edge record; "
                         f"no conjunct of V changes (a migration, not a signal)")
    conn.executemany("INSERT INTO pipeline_log (ts, source, message) VALUES (?, ?, ?)",
                     [(datetime.now().isoformat(sep=" ", timespec="seconds"), "migration", n) for n in notes])
    if notes:
        log.info("migrated %d node(s)' Dep declarations from criteria to edge records", len(notes))
    conn.commit()


def _risk_nodes_to_the_split(conn, spec_of, spec_json) -> None:
    """An older engine wrote which components a child is the risk node for on the child's packet (`covers_risks`
    in its spec). It is the split's claim (§9.4, §11.5): each such entry becomes its parent's `RiskMapping` and leaves
    the child's spec — LOGGED AS A MIGRATION, not as a signal; no packet is re-issued and no pair is lost. A claim whose
    parent row is not there stays on the spec, said so: moved, it would be lost. Idempotent: what it converts is gone
    from the spec. Runs before any other migration rewrites a spec, which would drop the key unread."""
    notes = []
    for r in conn.execute("SELECT id, parent_id, spec_json FROM tasks").fetchall():
        if (comps := json.loads(r["spec_json"]).get("covers_risks", None)) is None:
            continue
        parent = conn.execute("SELECT risk_mappings_json FROM tasks WHERE id = ?", (r["parent_id"] or "",)).fetchone()
        if comps and parent is None:
            notes.append(f"{r['id']}: its claim to be the risk node for {', '.join(comps)} stays on its spec — no "
                         f"parent row was found to hold it (a migration, not a signal)")
            continue
        conn.execute("UPDATE tasks SET spec_json = ? WHERE id = ?", (spec_json(spec_of(r["id"], r["spec_json"])), r["id"]))
        if comps:
            had = json.loads(parent[0] or "[]")
            new = [{"component": c, "child_id": r["id"]} for c in comps]
            conn.execute("UPDATE tasks SET risk_mappings_json = ? WHERE id = ?",
                         (json.dumps(had + [m for m in new if m not in had]), r["parent_id"]))
            notes.append(f"{r['parent_id']}: {r['id']} is the risk node for {', '.join(comps)} — a claim of the split "
                         f"an older engine kept on the child's packet, now the split's own; no packet changes "
                         f"(a migration, not a signal)")
    conn.executemany("INSERT INTO pipeline_log (ts, source, message) VALUES (?, ?, ?)",
                     [(datetime.now().isoformat(sep=" ", timespec="seconds"), "migration", n) for n in notes])
    conn.commit()


#: the readings of a repository `past` kept among the settings before they had a table (`_readings_apart`): its keys as
#: an older build wrote them — prefixes, then whole keys
_PAST_READINGS = (("carried-by:", "made-by-hand:", "walked-in:", "past-reading:"),
                  ("past-delivered", "past-read-in"))


def _readings_apart(conn) -> None:
    """Move the readings an older build kept among the settings into their own table, once: a setting written re-read
    them whole, megabytes, with the mode and the clock (measured 2026-12-05). Idempotent: what it moves is gone. A key
    the table holds already keeps its reading: what an older build on the same file wrote since never replaces it."""
    where = " OR ".join([*(f"substr(key, 1, {len(p)}) = '{p}'" for p in _PAST_READINGS[0]),
                         f"key IN ({', '.join(repr(k) for k in _PAST_READINGS[1])})"])
    conn.execute(f"INSERT OR IGNORE INTO readings (key, value) SELECT key, value FROM settings WHERE {where}")
    conn.execute(f"DELETE FROM settings WHERE {where}")
    conn.commit()


class _Writing:
    """The store's one way to write: under its lock, a whole mutation or several of one move, committed or undone at once."""

    def __init__(self):
        self._inside = False    # a write of several is open (`saved_together`), under the lock
        self._once: list = []   # …and what follows its commit (`once_saved`)

    @contextmanager
    def saved_together(self):
        """`StoragePort.saved_together`: one transaction, the lock held throughout; a write inside commits with it."""
        with self._lock:
            if self._inside:
                yield
                return
            with self._write(log_line=True):   # …each write inside marked its own table stale
                self._inside = True
                self._once = []
                try:
                    yield
                finally:
                    self._inside = False
            for follow in self._once:           # …the lock still held: no reader between the commit and what follows it
                try:
                    follow()
                except Exception:               # …saved already: one that raises takes nothing from the next
                    log.exception("what follows a saved write raised")

    def once_saved(self, follow) -> None:
        """`StoragePort.once_saved`: after the open write's commit, never after its rollback."""
        with self._lock:
            if self._inside:
                self._once.append(follow)
                return
        follow()

    @contextmanager
    def _write(self, table: str | None = None, log_line: bool = False):
        """A whole mutation — every statement of it and its commit — under one lock.

        Without this, `sqlite3` in serialized mode still let a neighbouring thread's `commit()`
        publish THIS thread's half-finished write: `store_check_results` is DELETE + INSERT, and a
        commit landing between them stored a task's checks as an empty set. An exception now rolls
        the partial write back instead of leaving it for whoever commits next.

        A `log_line` leaves the kept reads standing: none is read off `pipeline_log`, which `get_pipeline` asks for anew;
        273 lines of a dispatcher's first pass read the whole task table 273 times (7.7 s against 0.6 s)."""
        with self._lock:
            if self._inside:                    # …part of a larger write: saved or undone with it
                try:
                    yield self._conn
                finally:
                    if not log_line:
                        self._kept.stale(table)
                return
            saved = False
            try:
                yield self._conn
                self._conn.commit()
                saved = True
            except BaseException:
                self._conn.rollback()
                raise
            finally:
                if not log_line:
                    self._kept.stale(table)     # …after its commit or rollback: a read kept inside it is stale
                self._kept.ended(saved)


class _Serialization:
    """A node's spec, its mappings and its risk register as their JSON columns hold them, and back."""

    @staticmethod
    def _accepted_risks_to_json(items: tuple[AcceptedRiskItem, ...]) -> list[dict]:
        return [n.to_dict() for n in items]

    @staticmethod
    def _accepted_risks_from_json(raw) -> tuple[AcceptedRiskItem, ...]:
        return tuple(AcceptedRiskItem.of(n) for n in raw or ())   # a plain string is the legacy format

    @staticmethod
    def _spec_to_json(spec: Spec) -> str:
        return json.dumps({
            "description": spec.description,
            "name": spec.name,
            # FULL Criteria roundtrip — input/expected/n/timeout are contract content (a verifier
            # reads them); dropping them silently was a declared leak of the storage contract.
            "criteria": [{"name": c.name, "description": c.description, "depends_on": c.depends_on,
                          "input": c.input, "expected": c.expected, "n": c.n, "timeout": c.timeout,
                          # the pinned decision procedure travels WITH the criterion: a contract that
                          # loses its probes on the way to disk is back to a procedure invented at
                          # validation time, which is the defect the field exists against
                          "check": [p.to_dict() for p in (c.check or ())],
                          # …and so does the composition function CHECK-7 checks under (§9.6): a
                          # declaration lost on the way to disk puts the check back on its assumed sum
                          "composition": c.composition,
                          **({"asked": c.asked} if c.asked is not None else {})}
                         for c in spec.criteria],
            "accepted_risks": _Serialization._accepted_risks_to_json(spec.accepted_risks),
            "risk_components": list(spec.risk_components),
            "scope": list(spec.scope),
        })

    @staticmethod
    def _spec_from_json(raw: str) -> Spec:
        d = json.loads(raw)
        return Spec(
            description=d["description"],
            criteria=tuple(Criteria(c["name"], c["description"], depends_on=c.get("depends_on"),
                                    input=c.get("input"), expected=c.get("expected"),
                                    n=c.get("n"), timeout=c.get("timeout"),
                                    check=tuple(Probe.of(p) for p in (c.get("check") or ())),
                                    composition=c.get("composition", ""), asked=c.get("asked"))
                           for c in d["criteria"]),
            accepted_risks=_Serialization._accepted_risks_from_json(d.get("accepted_risks", ())),
            risk_components=tuple(d.get("risk_components", ())),
            scope=tuple(d.get("scope", ())),
            name=d.get("name", ""),
        )

    @staticmethod
    def _mappings_to_json(mappings: tuple[CriterionMapping, ...]) -> str:
        return json.dumps([{"criterion_name": m.criterion_name, "child_id": m.child_id} for m in mappings])

    @staticmethod
    def _mappings_from_json(raw: str) -> tuple[CriterionMapping, ...]:
        return tuple(CriterionMapping(m["criterion_name"], TaskId(m["child_id"])) for m in json.loads(raw))

    @staticmethod
    def _risk_mappings_from_json(raw) -> tuple[RiskMapping, ...]:
        return tuple(RiskMapping(m["component"], TaskId(m["child_id"])) for m in json.loads(raw or "[]"))


class SqliteStorage(_Writing, _KeptReading, _KeyedValues, _Critiques, _Serialization, StoragePort):
    def __init__(self, db_path: str = "data/gfso.db"):
        super().__init__()
        self._db_path = db_path
        self._specs: dict = {}
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        # One connection is shared by every dispatcher thread (`check_same_thread=False`), so the
        # lock below — not the connection — is what makes a multi-statement write atomic. Reentrant
        # because a reader may call another reader (`get_parent` → `get_task`).
        self._lock = self._one_write = Waited(threading.RLock())
        self._kept = KeptReads(self._lock, lambda: self._conn.execute("PRAGMA data_version").fetchone()[0],
                               lambda: self._inside)
        self._log: tuple = ([], 0, None)     # the log's entries read so far, its last id, the file's version (`_audit_on`)
        with self._write() as c:
            c.executescript("PRAGMA journal_mode=WAL; PRAGMA busy_timeout=5000;")
        self._check_schema_version()
        self._init_tables()

    # === The only two ways to reach the connection ===

    @contextmanager
    def _read(self):
        """A read under the same lock, so a reader never lands between the statements of a write."""
        with self._lock:
            yield self._conn

    def close(self) -> None:
        """Release the file handle (Windows holds the .db locked until it closes; project deletion depends on it)."""
        with self._lock:
            self._conn.close()

    # The schema this build of gfso writes. Bumped only when a change is not additive — the
    # migrations below handle additive ones by inspecting `PRAGMA table_info`.
    SCHEMA_VERSION = 1

    # The v4.0 rename migration (2026-08-13) used `PRAGMA user_version = 40` as its "already
    # migrated" mark, before this field carried a schema version at all. Recognised, never written.
    _V4_MIGRATION_MARK = 40

    # The two schema methods below are the ONE exception to "_read/_write own the connection":
    # they run inside `__init__`, before the store exists as a value any other thread could hold,
    # and they are DDL, which sqlite3 does not wrap in an implicit transaction anyway.
    def _check_schema_version(self):
        """Stamp the schema version, and REFUSE a database written by a newer gfso.

        Forward migration is handled below; the other direction was the silent one. A user who
        installs 0.2.0, works, then pins back to an older release opens a database this code does
        not understand: a state name it has never heard of raises `KeyError` deep inside a read, and
        the user sees a blank UI or a 500 rather than "this database is newer than this gfso".
        The stamp costs one PRAGMA and cannot be retrofitted onto databases already written, which
        is why it goes in the first release rather than the first one that needs it.
        """
        found = self._conn.execute("PRAGMA user_version").fetchone()[0]
        if found == self._V4_MIGRATION_MARK:
            # NOT a newer schema — our own marker, in the field this stamp later claimed. The v4.0
            # rename migration wrote `user_version = 40` as its idempotence mark ("this file was
            # migrated") months before `user_version` meant "schema version" here; the refusal below
            # then read every migrated database — the default one and all 149 experiment DBs — as
            # "written by a newer gfso" and the server would not start on them at all. The rows are
            # this build's own schema, so the mark is normalised and the file opens.
            log.info("database %s carries the v4.0 migration mark (user_version=40) — normalising "
                     "it to schema %d; the schema itself is unchanged", self._db_path, self.SCHEMA_VERSION)
            self._conn.execute(f"PRAGMA user_version = {self.SCHEMA_VERSION}")
            found = self.SCHEMA_VERSION
        if found > self.SCHEMA_VERSION:
            raise RuntimeError(
                f"this database was written by a newer gfso (schema {found}; this build of "
                f"gfso {__version__} understands {self.SCHEMA_VERSION}). Upgrade with "
                f"`pip install -U gfso`, or point GFSO_HOME at a different directory.")
        if found != self.SCHEMA_VERSION:
            self._conn.execute(f"PRAGMA user_version = {self.SCHEMA_VERSION}")

    #: (table, column, declaration) — applied in order to a database that predates each column.
    #: The comments are the canon rows the columns exist for, kept where the columns are named.
    _ADDITIVE_MIGRATIONS = (
        # what a model session read from the cache and what it wrote to it — priced apart, summed in
        # `cache_input_tokens` — its fullest turn, its model's window, its turns; NULL where not recorded
        ("llm_usage", "cache_read_tokens", "INTEGER"),
        ("llm_usage", "cache_write_tokens", "INTEGER"),
        ("llm_usage", "peak_context", "INTEGER"),
        ("llm_usage", "context_window", "INTEGER"),
        ("llm_usage", "turns", "INTEGER"),
        ("llm_usage", "resumed", "INTEGER"),                            # 1: it continued a conversation (`--resume`)
        ("llm_usage", "ended", "TEXT"),                                 # answered / cut / limit / the CLI's reason
        ("llm_usage", "handover", "INTEGER"),                           # n: this round wrote the session's n-th note
        ("llm_usage", "credential", "TEXT"),                            # the provider's credential it ran on, by name
        ("llm_usage", "context_budget", "INTEGER"),                     # the budget its session ran under, tokens
        ("dep_edges", "glue", "TEXT DEFAULT ''"),
        ("dep_edges", "provisional", "INTEGER DEFAULT 0"),
        ("dep_edges", "closed", "INTEGER DEFAULT 0"),                   # a record nobody answered (§15.5)
        ("dep_edges", "declared_first", "INTEGER DEFAULT 0"),           # declared before its first BLOCK (§15.5)
        ("dep_edges", "refuted", "INTEGER DEFAULT 0"),                  # refuted, kept for the order (§15.5)
        ("dep_edges", "removed", "INTEGER DEFAULT 0"),                  # a declaration taken out, still counted (§15.5)
        ("tasks", "verified", "INTEGER DEFAULT 0"),
        ("tasks", "reopens", "INTEGER DEFAULT 0"),                      # R′ (§12.14)
        ("tasks", "max_reopens", "INTEGER DEFAULT 1"),
        ("tasks", "reopened_from_pass", "INTEGER DEFAULT 0"),
        ("tasks", "spec_defect_criteria_change", "INTEGER DEFAULT 0"),  # §15.4 revision-reason typing
        ("tasks", "reassign_reason_typed", "INTEGER DEFAULT 0"),
        ("tasks", "reassign_capability_mismatch", "INTEGER DEFAULT 0"),
        ("tasks", "revisions", "INTEGER DEFAULT 0"),                    # contract generation (Inv-1)
        ("tasks", "state_entered_at", "TEXT"),                          # Inv-5's per-state clock
        ("tasks", "entered_unrun_s", "REAL"),                           # …and D at its entry (`model.enter_state`)
        ("tasks", "deadline_supplied", "INTEGER DEFAULT 0"),             # §2.5: the default, logged as supplied
        ("tasks", "register_json", "TEXT"),                             # §9.2: the split's register, its decomposer's
        ("tasks", "risk_mappings_json", "TEXT DEFAULT '[]'"),           # §9.4: the split's risk nodes
        ("check_results", "vacuous", "INTEGER DEFAULT 0"),   # a green over an EMPTY subject differs
        ("audit_log", "spec_json", "TEXT"),                  # Inv-7: the contract each ASSIGN set
        ("audit_log", "revision_reason", "TEXT"),            # §11.3: a re-ASSIGN's reason is signal data
        ("audit_log", "retire_findings_json", "TEXT"),       # a ruling's ids, written before findings were removed: history
        ("audit_log", "artifact", "TEXT"),                   # §11.2: what a DELIVER handed over, by identity
        ("audit_log", "delivered_commit", "TEXT"),           # …and the commit that carried it
        ("audit_log", "delivered_repository", "TEXT"),       # …and the repository a chat's delivery was recorded in
        ("audit_log", "delivered_build", "TEXT"),            # …and how its validator builds it
        ("audit_log", "delivered_serves", "TEXT"),           # …and the criteria its sender names its change serving
        ("audit_log", "by_system", "INTEGER DEFAULT 0"),     # §11.6: the system made this issuer move
        ("audit_log", "via", "TEXT"),                        # the credential the signer came through
        ("audit_log", "bound", "TEXT"),                      # §12.2: the bound a TIMEOUT fired on
        ("audit_log", "self_validation", "TEXT"),            # §11.2: what a DELIVER's sender says of it
        ("audit_log", "move", "TEXT"),                       # which move it is: its repeat is known by it
    )

    def _init_tables(self):
        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY,
                spec_json TEXT NOT NULL,
                state TEXT NOT NULL DEFAULT 'IDLE',
                parent_id TEXT,
                assignee TEXT,
                iteration INTEGER DEFAULT 0,
                max_iterations INTEGER,   -- no DDL default: the rule has ONE spelling,
                                          -- core.types.DEFAULT_MAX_ITERATIONS, and every insert writes it
                deadline TEXT,
                created_at TEXT NOT NULL,
                state_entered_at TEXT,
                entered_unrun_s REAL,
                done_reason TEXT,
                autonomy TEXT DEFAULT 'MANUAL',
                was_challenged INTEGER DEFAULT 0,
                was_reassigned INTEGER DEFAULT 0,
                false_positive INTEGER DEFAULT 0,
                criterion_mappings_json TEXT DEFAULT '[]',
                risk_mappings_json TEXT DEFAULT '[]',
                verified INTEGER DEFAULT 0,
                reopens INTEGER DEFAULT 0,
                max_reopens INTEGER DEFAULT 1,
                reopened_from_pass INTEGER DEFAULT 0,
                spec_defect_criteria_change INTEGER DEFAULT 0,
                reassign_reason_typed INTEGER DEFAULT 0,
                reassign_capability_mismatch INTEGER DEFAULT 0,
                revisions INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS check_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id TEXT NOT NULL,
                check_name TEXT NOT NULL,
                passed INTEGER NOT NULL,
                details TEXT DEFAULT '',
                skipped INTEGER DEFAULT 0,
                vacuous INTEGER DEFAULT 0
            );
            -- one node's checks found without scanning every node's (each frontier step reads its own)
            CREATE INDEX IF NOT EXISTS check_results_by_task ON check_results (task_id);
            CREATE TABLE IF NOT EXISTS recommendations (
                task_id TEXT PRIMARY KEY,
                suggestions_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS dep_edges (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                from_id TEXT NOT NULL,
                to_id TEXT NOT NULL,
                discovered INTEGER DEFAULT 0,
                glue TEXT DEFAULT '',
                provisional INTEGER DEFAULT 0,
                closed INTEGER DEFAULT 0,
                declared_first INTEGER DEFAULT 0,
                refuted INTEGER DEFAULT 0,
                removed INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS readings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS critiques (
                task_id TEXT PRIMARY KEY,
                critique_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS exec_verdicts (
                task_id TEXT PRIMARY KEY,
                verdict_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS deliver_results (
                task_id TEXT PRIMARY KEY,
                result TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS llm_usage (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                stage TEXT NOT NULL,
                model TEXT DEFAULT '',
                node_id TEXT,
                input_tokens INTEGER DEFAULT 0,
                output_tokens INTEGER DEFAULT 0,
                cache_input_tokens INTEGER DEFAULT 0,
                cost_usd REAL DEFAULT 0.0,
                duration_ms INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS pipeline_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                source TEXT NOT NULL,
                message TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                task_id TEXT NOT NULL,
                signal TEXT NOT NULL,
                old_state TEXT,
                new_state TEXT,
                effects_json TEXT DEFAULT '[]',
                rejected INTEGER DEFAULT 0,
                error TEXT,
                source TEXT,
                reason TEXT,
                justification TEXT,
                result TEXT,
                failed_criteria_json TEXT DEFAULT '[]',
                action TEXT,
                in_flight TEXT,
                spec_json TEXT,
                revision_reason TEXT,
                retire_findings_json TEXT,
                artifact TEXT,
                delivered_commit TEXT,
                delivered_repository TEXT,
                delivered_build TEXT,
                delivered_serves TEXT,
                by_system INTEGER DEFAULT 0,
                via TEXT,
                bound TEXT
            );
        """)
        # Defensive migrations for DBs created before these columns existed. DATA, not twenty
        # near-identical statements: every one of them is the same act — "if this table lacks this
        # column, add it with this default" — and written out longhand the list is where a column
        # gets added to the CREATE above and forgotten here, which is a database that opens and then
        # fails on the first read of a field the code declares.
        for table, column, decl in self._ADDITIVE_MIGRATIONS:
            have = {r["name"] for r in self._conn.execute(f"PRAGMA table_info({table})")}
            if column not in have:
                try:
                    self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
                # another process opening the same file added it between the look and the ALTER — it is there
                except sqlite3.OperationalError as ex:
                    if "duplicate column" not in str(ex):
                        raise
                    continue
                if (table, column) == ("dep_edges", "closed"):
                    # a record an older build left open after its node left BLOCKED was never answered:
                    # closed now, or the node's NEXT block is blamed on it (critic, 2026-09-27)
                    left = ("provisional = 1 AND to_id NOT IN (SELECT id FROM tasks WHERE state = 'BLOCKED')")
                    pairs = self._conn.execute(f"SELECT from_id, to_id FROM dep_edges WHERE {left}").fetchall()
                    self._conn.execute(f"UPDATE dep_edges SET closed = 1, provisional = 0 WHERE {left}")
                    # …LOGGED AS A MIGRATION: the BLOCK on the signal log still names the record open (Thm 11)
                    self._conn.executemany(
                        "INSERT INTO pipeline_log (ts, source, message) VALUES (?, ?, ?)",
                        [(datetime.now().isoformat(sep=" ", timespec="seconds"), "migration",
                          f"{r['to_id']}: its provisional Dep record from {r['from_id']}, left open by an older build "
                          f"after it left BLOCKED, closed (a migration, not a signal)") for r in pairs])
        self._migrate_retired_states()
        _readings_apart(self._conn)
        person.rename(self._conn)           # …the person written `user` where a graph from before 0.4.0 says `agent`
        _risk_nodes_to_the_split(self._conn, self._spec_of, self._spec_to_json)
        _seams_to_edges(self._conn, self._spec_of, self._spec_to_json, self._mappings_from_json,
                        self._mappings_to_json)

    def _migrate_retired_states(self):
        """A node stored in a state this machine no longer has is moved to the state that replaced
        it, once, here — and the move is LOGGED AS A MIGRATION, not as a signal: nobody sent one,
        and an audit row would claim a transition the protocol never made. The node enters its new
        state now, so its bound counts from the migration (a node parked in OVERDUE under the old
        machine reaches ESCALATED with the issuer's whole window ahead of it) — on the project's clocks (`project_now`)."""
        kept = dict(self._conn.execute("SELECT key, value FROM settings WHERE key IN ('clock_off_s', 'held_s')").fetchall())
        off = float(kept.get("clock_off_s") or 0)
        now, unrun = (datetime.now() - timedelta(seconds=off)).isoformat(), float(kept.get("held_s") or off) - off
        for old, new in RETIRED_STATES.items():
            ids = [r["id"] for r in self._conn.execute("SELECT id FROM tasks WHERE state = ?", (old,))]
            if not ids:
                continue
            self._conn.execute("UPDATE tasks SET state = ?, state_entered_at = ?, entered_unrun_s = ? WHERE state = ?",
                               (new.name, now, unrun, old))
            self._conn.executemany(
                "INSERT INTO pipeline_log (ts, source, message) VALUES (?, ?, ?)",
                [(datetime.now().isoformat(sep=" ", timespec="seconds"), "migration",
                  f"{i}: stored in {old}, a state this machine no longer has — now {new.name} "
                  f"(a migration, not a signal)") for i in ids])
            log.info("migrated %d node(s) from retired state %s to %s: %s",
                     len(ids), old, new.name, ", ".join(ids))
        self._conn.commit()

    def _spec_of(self, task_id: str, raw: str) -> Spec:
        """`raw`'s Spec, kept per node while its text stands: one `next_steps` decoded 49 tasks' 7308 times. Kept per
        text in an LRU of 1024, a scan of more rows missed on every one (1,135 nodes: 7,538 decodes per node written,
        2026-12-05); per node, it is bounded by the table and a scan finds each unchanged one."""
        if (hit := self._specs.get(task_id)) is None or hit[0] != raw:
            self._specs[task_id] = hit = (raw, self._spec_from_json(raw))
        return hit[1]

    def _row_to_task(self, row: sqlite3.Row) -> Task:
        state, done_reason = _state_of(row)
        t = Task(
            id=TaskId(row["id"]),
            spec=self._spec_of(row["id"], row["spec_json"]),
            state=state,
            parent_id=TaskId(row["parent_id"]) if row["parent_id"] else None,
            assignee=AgentId(row["assignee"]) if row["assignee"] else None,
            iteration=row["iteration"],
            max_iterations=row["max_iterations"],
            deadline=datetime.fromisoformat(row["deadline"]) if row["deadline"] else None,
            created_at=datetime.fromisoformat(row["created_at"]),
            done_reason=done_reason,
            autonomy=AutonomyLevel[row["autonomy"]],
        )
        # Inv-5's per-state clock, RESTORED rather than restarted. It is set on every transition
        # (`core/graph/mutations.py`) and was stored nowhere, so `default_factory=datetime.now` gave
        # every node the moment of HYDRATION: after a restart the whole graph claimed to have just
        # entered its state. Two things ride on that and both were wrong. Inv-5's state age reset to
        # zero on every restart; and the rework gate compares `child.state_entered_at <=
        # task.state_entered_at` to decide whether a coverer was touched since the FAIL — with all
        # values equal that comparison decides by load order, and an agent watched a freshly added
        # child that had PASSED be called "untouched" (2026-08-20).
        # A row written before this column exists carries NULL: fall back to `created_at`, which is
        # wrong in magnitude but right in the property that matters — it is FIXED, so it neither
        # moves with the process nor collapses the ordering between nodes.
        _sea = row["state_entered_at"] if "state_entered_at" in row.keys() else None
        t.state_entered_at = datetime.fromisoformat(_sea) if _sea else t.created_at
        # …and D at that entry; a row from before it reads 0, the D a project starts at (`model.HELD_KEY`): its age neither
        # loses what its clock already left off nor gains the time the project held before
        t.entered_unrun_s = float(row["entered_unrun_s"] or 0) if "entered_unrun_s" in row.keys() else 0.0
        t.deadline_supplied = bool(row["deadline_supplied"]) if "deadline_supplied" in row.keys() else False
        _reg = json.loads(row["register_json"]) if "register_json" in row.keys() and row["register_json"] else None
        t.register = (Register(self._accepted_risks_from_json(_reg.get("items", ())), tuple(_reg.get("components", ())))
                      if _reg is not None else None)
        t.was_challenged = bool(row["was_challenged"])
        t.was_reassigned = bool(row["was_reassigned"])
        t.false_positive = bool(row["false_positive"])
        t.criterion_mappings = self._mappings_from_json(row["criterion_mappings_json"])
        t.risk_mappings = self._risk_mappings_from_json(row["risk_mappings_json"])
        t.verified = bool(row["verified"])
        t.reopens = row["reopens"]
        t.max_reopens = row["max_reopens"]
        t.reopened_from_pass = bool(row["reopened_from_pass"])
        t.spec_defect_criteria_change = bool(row["spec_defect_criteria_change"])
        t.reassign_reason_typed = bool(row["reassign_reason_typed"])
        t.reassign_capability_mismatch = bool(row["reassign_capability_mismatch"])
        t.revisions = row["revisions"] if "revisions" in row.keys() else 0
        return t

    # === StoragePort ===

    def get_task(self, task_id: TaskId) -> Optional[Task]:
        return copy.copy(t) if (t := self._tasks().get(str(task_id))) is not None else None

    def task_as_written(self, task_id: TaskId) -> Optional[Task]:
        """`StoragePort.task_as_written`: read in the open write under the file's write lock (`BEGIN IMMEDIATE`), so what
        another process wrote before it is read, and nothing it writes lands before this write's commit."""
        with self._write("tasks") as c:
            if not c.in_transaction:
                c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT * FROM tasks WHERE id = ?", (str(task_id),)).fetchone()
        return self._row_to_task(row) if row is not None else None

    def save_task(self, task: Task) -> None:
        row = {
            "id": str(task.id),
            "spec_json": self._spec_to_json(task.spec),
            "state": task.state.name,
            "parent_id": task.parent_id,
            "assignee": task.assignee,
            "iteration": task.iteration,
            "max_iterations": task.max_iterations,
            "deadline": task.deadline.isoformat() if task.deadline else None,
            "created_at": task.created_at.isoformat(),
            "state_entered_at": task.state_entered_at.isoformat() if task.state_entered_at else None,
            "entered_unrun_s": float(task.entered_unrun_s),
            "done_reason": task.done_reason.name if task.done_reason else None,
            "autonomy": task.autonomy.name,
            "was_challenged": int(task.was_challenged),
            "was_reassigned": int(task.was_reassigned),
            "false_positive": int(task.false_positive),
            "criterion_mappings_json": self._mappings_to_json(task.criterion_mappings),
            "verified": int(task.verified),
            "reopens": task.reopens,
            "max_reopens": task.max_reopens,
            "reopened_from_pass": int(task.reopened_from_pass),
            "spec_defect_criteria_change": int(task.spec_defect_criteria_change),
            "reassign_reason_typed": int(task.reassign_reason_typed),
            "reassign_capability_mismatch": int(task.reassign_capability_mismatch),
            "revisions": int(task.revisions),
            "deadline_supplied": int(task.deadline_supplied),
            "register_json": json.dumps({"items": self._accepted_risks_to_json(task.register.items),
                                         "components": list(task.register.components)})
            if task.register is not None else None,
            "risk_mappings_json": json.dumps([{"component": m.component, "child_id": m.child_id}
                                              for m in task.risk_mappings]),
        }
        with self._write("tasks") as c:
            c.execute(f"INSERT OR REPLACE INTO tasks ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
                      tuple(row.values()))
            # …the node as a read of the file gives it back, not the caller's object: what the file drops, it drops too
            self._kept.put("tasks", row["id"], self._row_to_task(row))

    def _tasks(self) -> dict:
        """{id: Task} parsed once, handed out as copies (a Task's values are immutable, so shallow is whole)."""
        return self._kept.rows("tasks", lambda: {r["id"]: self._row_to_task(r)
                                                 for r in self._conn.execute("SELECT * FROM tasks").fetchall()})

    def get_all_tasks(self) -> list[Task]:
        return [copy.copy(t) for t in self._tasks().values()]

    task_view = _tasks                          # …read-only: the store's own nodes (`StoragePort.task_view`)

    def get_children(self, task_id: TaskId) -> list[Task]:
        return [copy.copy(t) for t in self._kept.get("children", lambda: by_parent(self._tasks()), "tasks").get(str(task_id), ())]

    def get_parent(self, task_id: TaskId) -> Optional[Task]:
        # …off the nodes kept since the last write: a query per call, at every node a question walks up from
        return self.get_task(TaskId(t.parent_id)) if (t := self._tasks().get(str(task_id))) and t.parent_id else None

    def get_active_tasks(self) -> list[Task]:
        terminal = tuple(s.name for s in TERMINAL_STATES)
        placeholders = ",".join("?" * len(terminal))
        with self._read() as c:
            rows = c.execute(
                f"SELECT * FROM tasks WHERE state NOT IN ({placeholders})", terminal
            ).fetchall()
        return [self._row_to_task(r) for r in rows]

    def get_check_results(self, task_id: TaskId) -> list[CheckResult]:
        rows = self._kept.rows("check_results", lambda: _by_task(
            self._conn.execute("SELECT * FROM check_results ORDER BY id"))).get(str(task_id), ())
        # `vacuous` rides the round trip: dropping it here would have made the distinction true in
        # memory and false a moment later, which is the "one field, two doors" defect in miniature.
        return [CheckResult(r["check_name"], bool(r["passed"]), r["details"], bool(r["skipped"]),
                            bool(r["vacuous"])) for r in rows]

    def store_check_results(self, task_id: TaskId, results: list[CheckResult]) -> None:
        # DELETE + INSERT is ONE mutation: a reader landing between them sees a node whose checks
        # are an empty set, and a neighbouring thread's commit between them used to PUBLISH exactly
        # that. `_write` is what makes the pair atomic.
        with self._write("check_results") as c:
            c.execute("DELETE FROM check_results WHERE task_id = ?", (task_id,))
            rows = [{"check_name": r.check_name, "passed": int(r.passed), "details": r.details,
                     "skipped": int(r.skipped), "vacuous": int(r.vacuous)} for r in results]
            c.executemany("INSERT INTO check_results (task_id, check_name, passed, details, skipped, vacuous) "
                          "VALUES (?, ?, ?, ?, ?, ?)", [(task_id, *r.values()) for r in rows])
            self._kept.put("check_results", task_id, rows)

    def get_recommendation(self, task_id: TaskId) -> Optional[Recommendation]:
        with self._read() as c:
            row = c.execute("SELECT * FROM recommendations WHERE task_id = ?", (task_id,)).fetchone()
        if row:
            return Recommendation(suggestions=tuple(json.loads(row["suggestions_json"])))
        return None

    def store_recommendation(self, task_id: TaskId, rec: Recommendation) -> None:
        with self._write("recommendations") as c:
            c.execute(
                "INSERT OR REPLACE INTO recommendations (task_id, suggestions_json) VALUES (?, ?)",
                (task_id, json.dumps(list(rec.suggestions))),
            )

    def add_dep_edge(self, edge: DepEdge) -> None:
        with self._write("dep_edges") as c:
            c.execute(_INSERT_EDGE, _edge_row(edge))

    def remove_dep_edge(self, edge: DepEdge) -> None:
        with self._write("dep_edges") as c:
            c.execute(f"DELETE FROM dep_edges WHERE id = (SELECT id FROM dep_edges WHERE "
                      f"{' AND '.join(f'{k} = ?' for k in _EDGE_FIELDS)} LIMIT 1)", _edge_row(edge))

    def get_dep_edges(self) -> list[DepEdge]:
        rows = self._kept.get("edges", lambda: self._conn.execute("SELECT * FROM dep_edges ORDER BY id").fetchall(), "dep_edges")
        return [DepEdge(TaskId(r["from_id"]), TaskId(r["to_id"]), bool(r["discovered"]), r["glue"] or "",
                        *(bool(r[k]) for k in _EDGE_FIELDS[4:])) for r in rows]

    def store_deliver_result(self, task_id: TaskId, result: str) -> None:
        self._keep("deliver_results", {task_id: result}, "result")

    def get_deliver_result(self, task_id: TaskId) -> Optional[str]:
        """…read from the table kept whole (`_table`): a statement per node under the store's lock was a verdict read's
        436 waits on every other reader."""
        return self._table("deliver_results", "result").get(str(task_id))

    def store_exec_verdict(self, task_id: TaskId, verdict_json: str) -> None:
        self._keep("exec_verdicts", {task_id: verdict_json}, "verdict_json")

    def get_exec_verdict(self, task_id: TaskId) -> Optional[str]:
        return self._table("exec_verdicts", "verdict_json").get(str(task_id))

    def log_pipeline(self, ts: str, source: str, message: str) -> None:
        with self._write(log_line=True) as c:
            c.execute(
                "INSERT INTO pipeline_log (ts, source, message) VALUES (?, ?, ?)", (ts, source, message))
            # pragmatic cap (designs §6): keep the last 10k rows — one indexed delete, cheap per insert — save a
            # migration's: it is the only record of a state, criterion or mapping changed under the signal log (Thm 11)
            c.execute("DELETE FROM pipeline_log WHERE id <= (SELECT MAX(id) FROM pipeline_log) - 10000 "
                      "AND source != 'migration'")

    def get_pipeline(self, limit: int = PIPELINE_PAGE, about: str = "") -> list[dict]:
        with self._read() as c:
            rows = c.execute(
                "SELECT ts, source, message FROM (SELECT * FROM pipeline_log WHERE substr(message, 1, ?) = ? "
                "ORDER BY id DESC LIMIT ?) ORDER BY id ASC", (len(about), about, limit)).fetchall()
        return [{"ts": r["ts"], "source": r["source"], "message": r["message"]} for r in rows]

    _USAGE_COLS = ("ts", "stage", "model", "node_id", "input_tokens", "output_tokens",
                   "cache_input_tokens", "cost_usd", "duration_ms",
                   "cache_read_tokens", "cache_write_tokens", "peak_context", "context_window", "turns", "ended", "resumed",
                   "handover", "credential", "context_budget")
    # an absent reading stays absent — tokens and price too: a provider that does not report them spent an unknown
    # amount, and a 0 read as "spent nothing". Only the duration, which our own adapter measures, is always there.
    _USAGE_KEPT_NULL = ("ts", "stage", "model", "node_id", "input_tokens", "output_tokens", "cache_input_tokens", "cost_usd",
                        "cache_read_tokens", "cache_write_tokens", "peak_context", "context_window", "turns", "ended", "resumed",
                        "handover", "credential", "context_budget")

    def log_usage(self, row: dict) -> None:
        with self._write("llm_usage") as conn:
            conn.execute(
                f"INSERT INTO llm_usage ({', '.join(self._USAGE_COLS)}) "
                f"VALUES ({', '.join('?' * len(self._USAGE_COLS))})",
                tuple(row.get(c) if c in self._USAGE_KEPT_NULL else (row.get(c) or 0)
                      for c in self._USAGE_COLS))

    def get_usage(self, limit: int = USAGE_PAGE) -> list[dict]:
        # …kept until the ledger's next write: the deck's sum, the metrics and a node's panel each read it whole
        return [dict(r) for r in self._kept.get(("usage", limit), lambda: [
            {c: r[c] for c in self._USAGE_COLS} for r in self._conn.execute(
                f"SELECT {', '.join(self._USAGE_COLS)} FROM "
                f"(SELECT * FROM llm_usage ORDER BY id DESC LIMIT ?) ORDER BY id ASC", (limit,))], "llm_usage")]

    # === Audit log (Thm 11/Inv-7): APPEND-ONLY — insert + full ordered read, no update/delete path ===

    def append_audit(self, row: dict) -> None:
        with self._write("audit_log") as c:
            c.execute(
                "INSERT INTO audit_log (ts, task_id, signal, old_state, new_state, effects_json, "
                "rejected, error, source, reason, justification, result, failed_criteria_json, "
                "action, in_flight, spec_json, revision_reason, artifact, delivered_commit, "
                "delivered_repository, delivered_build, delivered_serves, by_system, via, bound, move, self_validation) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (row["ts"], row["task_id"], row["signal"], row.get("old_state"), row.get("new_state"),
                 json.dumps(row.get("effects") or []), int(bool(row.get("rejected"))), row.get("error"),
                 row.get("source"), row.get("reason"), row.get("justification"), row.get("result"),
                 json.dumps(row.get("failed_criteria") or []), row.get("action"), row.get("in_flight"),
                 row.get("spec"), row.get("revision_reason"),
                 row.get("artifact"), row.get("commit"), row.get("repository"), row.get("build"), row.get("serves"), int(bool(row.get("by_system"))),
                 row.get("via"), row.get("bound"), row.get("move"), row.get("self_validation")))

    def load_audit(self) -> list[dict]:
        # …kept until the next entry: each reading of the log a move sets off read it whole again
        return list(self._kept.get("audit", self._audit_on, "audit_log"))

    def _audit_on(self) -> list[dict]:
        """The log as kept, read on from its last entry kept: this store only appends to it, and read whole again after
        each entry it was 0.19 s of the metrics read after every move on 4470 entries (measured 2026-12-05). Read whole
        where another connection wrote the file since (its entries may be rewritten, not only added) or the entries up
        to the last kept are not as many as kept; kept only once saved, as an entry inside a write may be undone."""
        rows, last, at = self._log
        if (now := self._conn.execute("PRAGMA data_version").fetchone()[0]) != at or self._conn.execute(
                "SELECT COUNT(*) FROM audit_log WHERE id <= ?", (last,)).fetchone()[0] != len(rows):
            rows, last = [], 0
        tail = self._conn.execute("SELECT * FROM audit_log WHERE id > ? ORDER BY id", (last,)).fetchall()
        rows = rows + [_audit_row(r) for r in tail]
        if not self._inside:
            self._log = (rows, tail[-1]["id"] if tail else last, now)
        return rows
