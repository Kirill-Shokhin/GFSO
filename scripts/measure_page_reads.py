"""What the page's reads of one project cost, alone and beside each other: seconds, git processes, SQL statements.

    python scripts/measure_page_reads.py <project.db>      the database is copied, never written; no agent is started"""
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time

ROUNDS = 3
METRICS, GRAPH = "/api/metrics", "/api/graph?next=0"
ran = {"git": 0, "sql": 0}


def counted_processes():
    made = subprocess.Popen.__init__

    def popen(self, args, *a, **k):
        argv = args if isinstance(args, (list, tuple)) else str(args).split()
        ran["git"] += os.path.basename(str(argv[0])).lower().startswith("git")
        return made(self, args, *a, **k)
    subprocess.Popen.__init__ = popen


def quiet(delegate):
    """A dispatcher whose pass reads the frontier and says its lines, and starts, answers and lands nothing."""
    d = delegate.Dispatcher
    d._claim = lambda self, key: False
    for name in ("confirm_system_cancellations", "reopen_refuted_passes", "answer_open_questions"):
        setattr(delegate, name, lambda *a, **k: None)
    for name in ("_rejoin", "_rest", "_landing_left", "_resolve_ready_blocks", "_dispatch_scopes"):
        setattr(d, name, lambda self, *a, **k: None)


def main(source: str) -> None:
    home = tempfile.mkdtemp()
    os.environ.update(GFSO_AGENTS_PATH=os.path.join(home, "agents.json"), GFSO_DATA_DIR=os.path.join(home, "data"),
                      GFSO_ALLOWED_HOSTS="testserver")
    db = os.path.join(home, "copy.db")
    src, dst = sqlite3.connect(f"file:{source}?mode=ro", uri=True), sqlite3.connect(db)
    src.backup(dst)
    src.close(), dst.close()

    from fastapi.testclient import TestClient
    from gfso import delegate
    from gfso.adapters.llm.stub import StubLLM
    from gfso.adapters.storage.sqlite import SqliteStorage
    from gfso.api.server import create_app
    from tests.support import make_engine

    counted_processes()
    store = SqliteStorage(db)
    store._conn.set_trace_callback(lambda s: ran.__setitem__("sql", ran["sql"] + 1))
    engine = make_engine(store, llm=StubLLM(), validate_signals=False)
    client = TestClient(create_app(engine))
    print("nodes, log rows:", [store._conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("tasks", "audit_log")])

    def read(url):
        ran.update(git=0, sql=0)
        t = time.time()
        client.get(url)
        return f"{time.time() - t:.2f}s git {ran['git']} sql {ran['sql']}"

    def written():
        written.n += 1
        store.store_setting("measured", str(written.n))
    written.n = 0

    def beside(url, other):
        th = threading.Thread(target=other)
        th.start()
        time.sleep(.05)
        t = time.time()
        client.get(url)
        s = f"{time.time() - t:.2f}s"
        th.join()
        return s

    print("metrics, first in a process:", read(METRICS))
    print("metrics, nothing written   :", [read(METRICS) for _ in range(ROUNDS)])
    print("metrics, after a write     :", [(written(), read(METRICS))[1] for _ in range(ROUNDS)])
    print("graph, nothing written     :", [read(GRAPH) for _ in range(ROUNDS)])
    print("graph, after a write       :", [(written(), read(GRAPH))[1] for _ in range(ROUNDS)])
    other = lambda: client.get(METRICS)
    print("graph beside metrics, nothing written:", [beside(GRAPH, other) for _ in range(ROUNDS)])
    print("graph beside metrics, after a write  :", [(written(), beside(GRAPH, other))[1] for _ in range(ROUNDS)])
    quiet(delegate)
    d = delegate.Dispatcher(engine, delegate.default_agents())
    t = time.time()
    th = threading.Thread(target=d.dispatch_once)
    th.start()
    time.sleep(.05)
    g = time.time()
    client.get(GRAPH)
    g = time.time() - g
    th.join()
    print(f"dispatcher's first pass {time.time() - t:.2f}s, a graph read begun in it {g:.2f}s")
    for _ in range(ROUNDS):
        t = time.time()
        d.dispatch_once()
        print(f"a later pass {time.time() - t:.2f}s")
    store._conn.close()
    shutil.rmtree(home, ignore_errors=True)


if __name__ == "__main__":
    main(sys.argv[1])
