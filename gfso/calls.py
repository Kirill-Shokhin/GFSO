"""Every call a door serves, timed where every call enters — `Timed`, the outermost layer of the HTTP app, whose `/mcp`
mount is the agents' door — and kept in one rolling table a reader reads (`gfso calls`).

A record says its door, its verb (or route), project, signer, the server's start time, and where its seconds went:
`wait` blocked on the engine (its storage lock, its act lock, its signal queue: `config.waited`), `work` inside the verb
less that wait (`timed`, the verb registry's own wrapper; on MCP the reply's own reads of the engine too, `worked`),
`answer` from there to the last byte sent — the reply serialised, compressed and sent. A route or an MCP verb that runs
no verb of the registry has no `work`/`answer`, only its total; whatever is left is the door's own (`report`). The
caller pays a dict and a queue put: one writer thread holds the file open and trims it to `KEEP` rows.
"""
from __future__ import annotations

import functools
import logging
import queue
import sqlite3
import statistics
import threading
import time
from urllib.parse import parse_qs

from gfso.config import TIMED, data_dir

log = logging.getLogger(__name__)
#: the rows the table keeps, the newest
KEEP = 20000
#: where a call's record rides its ASGI scope: the MCP SDK runs a verb in its session's task, out of the request's
#: context, and hands the verb the request — whose scope this is
KEY = "gfso.timed"
_COLS = ("ts", "door", "verb", "project", "signer", "status", "total", "wait", "work", "answer")
_Q: queue.Queue = queue.Queue()
_WRITER: list = []
_STARTING = threading.Lock()


def path():
    """The table's file: beside the projects, named so no registry reads it as one (`<name>.db`)."""
    return data_dir() / "calls.sqlite"


class Timed:
    """The ASGI layer every call to `/api` and `/mcp` passes: its record opened, carried (`TIMED`, `KEY`) and queued."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith(("/api", "/mcp")):
            return await self.app(scope, receive, send)
        rec = scope[KEY] = {"ts": time.time(), "t0": time.perf_counter(), "wait": 0.0, "verb": None, "project": None,
                            "signer": None, "status": None, "end": None}

        async def sent(message):
            """`message` sent, the call's status and end taken off it."""
            if message["type"] == "http.response.start":
                rec["status"] = message["status"]
            elif message["type"] == "http.response.body" and not message.get("more_body"):
                _queued(scope, rec)        # …before its last byte leaves: no client reads an answer its record lacks
            await send(message)
        token = TIMED.set(rec)
        try:
            await self.app(scope, receive, sent)
        finally:
            TIMED.reset(token)
            _queued(scope, rec)            # …one that ended with no answer sent


def signed(name: str) -> None:
    """The name the door call under way is signed by — its credential's, where the door resolves it (`signin`)."""
    if (rec := TIMED.get()) is not None:
        rec["signer"] = name


def of(request, verb: str):
    """The record of the call `request` carries, its verb named — for the MCP door, whose verb runs out of the request's
    context; None with no request (stdio) or none timed."""
    if (rec := request.scope.get(KEY) if request is not None else None) is not None:
        rec["verb"] = verb
    return rec


def timed(name: str, fn):
    """A verb of the registry, its work marked on the call it serves: its project and the seconds inside it. A verb
    called inside another is the outer one's work."""
    @functools.wraps(fn)
    def _call(*a, **kw):
        if (rec := TIMED.get()) is None or "v0" in rec:
            return fn(*a, **kw)
        rec.update(verb=rec["verb"] or name, w0=rec["wait"], v0=time.perf_counter())
        rec["project"] = a[0].project_name if a else rec["project"]
        try:
            return fn(*a, **kw)
        finally:
            rec.update(v1=time.perf_counter(), w1=rec["wait"])
    return _call


def worked(out):
    """`out`, the reply a door composed after its verb returned — its reads of the engine counted the verb's work, not
    its answer."""
    if (rec := TIMED.get()) is not None and "v1" in rec:
        rec.update(v1=time.perf_counter(), w1=rec["wait"])
    return out


def _row(scope, rec) -> tuple:
    """The record as stored: seconds, its parts measured on the server's `perf_counter`."""
    end = rec["end"]
    route = scope.get("route")
    verb = rec["verb"] or (scope.get("path_params") or {}).get("tool") or \
        f"{scope['method']} {route.path if route is not None else scope['path']}"
    project = rec["project"] or (parse_qs(scope["query_string"].decode("latin-1")).get("project") or [None])[0]
    ran = "v1" in rec
    return (rec["ts"], "mcp" if scope["path"].startswith("/mcp") else "http", verb, project, rec["signer"],
            rec["status"], end - rec["t0"], rec["wait"],
            (rec["v1"] - rec["v0"]) - (rec["w1"] - rec["w0"]) if ran else None, end - rec["v1"] if ran else None)


def _queued(scope, rec) -> None:
    """The call's row to the writer, once; the writer started once per process."""
    if rec["end"] is not None:
        return
    rec["end"] = time.perf_counter()
    _Q.put(_row(scope, rec))
    with _STARTING:
        if not _WRITER or not _WRITER[0].is_alive():
            _WRITER[:] = [threading.Thread(target=_write, name="gfso-calls", daemon=True)]
            _WRITER[0].start()


def _write() -> None:
    """The one writer: what is queued, in batches, the table trimmed to `KEEP` after each — in the file `path()` names
    now, reopened where it moved (a test's own home). A batch the file refuses is lost and said, the writer goes on."""
    at = conn = None
    while True:
        rows = [_Q.get()]
        while not _Q.empty():
            rows.append(_Q.get_nowait())
        try:
            if at != path():
                if conn is not None:
                    conn.close()
                at, conn = path(), sqlite3.connect(path())
                conn.execute(f"CREATE TABLE IF NOT EXISTS calls (id INTEGER PRIMARY KEY, {', '.join(_COLS)})")
            with conn:
                conn.executemany(f"INSERT INTO calls ({', '.join(_COLS)}) VALUES ({', '.join('?' * len(_COLS))})", rows)
                conn.execute("DELETE FROM calls WHERE id <= (SELECT MAX(id) FROM calls) - ?", (KEEP,))
        except sqlite3.Error:
            at = None
            log.exception("%d call records lost", len(rows))
        finally:
            for _ in rows:
                _Q.task_done()


def flushed() -> None:
    """Every record queued so far is in the table."""
    _Q.join()


def rows(hours: float = 1.0) -> list[dict]:
    """The calls of the last `hours`, oldest first; none where nothing was recorded."""
    if not path().exists():
        return []
    with sqlite3.connect(f"file:{path().as_posix()}?mode=ro", uri=True) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(r) for r in conn.execute("SELECT * FROM calls WHERE ts >= ? ORDER BY id",
                                              (time.time() - hours * 3600,))]


def report(hours: float = 1.0, verb: str = "") -> str:
    """Per door and verb: n, median, p90, max of the total, and the medians of its wait, work, answer and the rest —
    `before`, the door's own time ahead of the verb: its credential, its parsing, its project, and its wait for a worker
    thread to run the verb on — seconds."""
    by: dict = {}
    for r in rows(hours):
        if not verb or r["verb"] == verb:
            r["before"] = None if r["work"] is None else r["total"] - r["wait"] - r["work"] - r["answer"]
            by.setdefault((r["door"], r["verb"]), []).append(r)
    if not by:
        return f"no calls recorded in the last {hours:g} h ({path()})"
    out = [f"{'door':5} {'verb':34} {'n':>5} {'median':>7} {'p90':>7} {'max':>7}   {'before':>6} {'wait':>6} {'work':>6} {'answer':>6}"]
    for (door, v), rs in sorted(by.items(), key=lambda kv: -max(r["total"] for r in kv[1])):
        total = sorted(r["total"] for r in rs)
        part = lambda k: (f"{statistics.median(xs):6.2f}" if (xs := [r[k] for r in rs if r[k] is not None]) else
                          f"{'-':>6}")
        out.append(f"{door:5} {v[:34]:34} {len(rs):5} {statistics.median(total):7.2f} "
                   f"{total[max(0, -(-9 * len(total) // 10) - 1)]:7.2f} {total[-1]:7.2f}   "
                   f"{part('before')} {part('wait')} {part('work')} {part('answer')}")
    return "\n".join(out)
