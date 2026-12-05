"""What a write costs on a live-sized graph: one signal (a node revised), and a rewrite of many nodes.

    python scripts/measure_store_writes.py <project.db> [--code <gfso checkout>] [--nodes 700] [--signals 10]

The .db alone is copied (never its -wal: the source is only read), into scratchpad/store_fast/ beside this checkout;
`--code` measures another build on the same copy (a worktree at an older commit). No agent and no server start. A
signal is a node's spec revised by its issuer — the engine's ASSIGN path, its parent's checks recomputed; the rewrite
is `--nodes` such revisions over the nodes a revision is open to (the live ones, in turn: an ended node refuses it).
Prints seconds and the reads of a whole task or settings table: those, not the clock, are what grows with the graph."""
import argparse
import dataclasses
import itertools
import os
import shutil
import statistics
import sys
import time

WHOLE = ("SELECT * FROM tasks", "SELECT key, value FROM settings")


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("source")
    a.add_argument("--code", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    a.add_argument("--nodes", type=int, default=700)
    a.add_argument("--signals", type=int, default=10)
    o = a.parse_args()
    sys.path.insert(0, os.path.abspath(o.code))
    home = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scratchpad", "store_fast")
    os.makedirs(home, exist_ok=True)
    os.environ.update(GFSO_AGENTS_PATH=os.path.join(home, "agents.json"), GFSO_DATA_DIR=os.path.join(home, "data"))
    db = os.path.join(home, f"copy-{os.getpid()}.db")
    shutil.copyfile(o.source, db)

    from gfso.adapters.llm.stub import StubLLM
    from gfso.adapters.storage.sqlite import SqliteStorage
    from tests.support import make_engine

    store = SqliteStorage(db)
    ran = []
    store._conn.set_trace_callback(ran.append)
    e = make_engine(store, llm=StubLLM(), validate_signals=False)
    e.start()
    tasks = store.get_all_tasks()
    live = [t.id for t in tasks if t.parent_id is not None and t.state.name in ("OFFERED", "CHALLENGED")]
    print(f"code {o.code}: {len(tasks)} nodes, {len(live)} open to a revision")

    def revise(i):
        """One signal: the node's spec revised by its issuer; its seconds and whole-table reads."""
        t = store.get_task(i)
        ran.clear()
        s = time.perf_counter()
        try:
            e.revise(i, dataclasses.replace(t.spec, description=t.spec.description + " ."), e.graph.issuer_of(i))
        except Exception as x:          # …the engine's own answer window passed (`SYSTEM_ANSWER_S`): counted, not hidden
            print(f"  {i}: {type(x).__name__} after {time.perf_counter() - s:.0f} s")
        return time.perf_counter() - s, sum(q.startswith(w) for q in ran for w in WHOLE)

    one = [revise(i) for i in live[:o.signals]]
    print(f"signal: median {statistics.median(s for s, _ in one):.3f} s, "
          f"whole-table reads median {statistics.median(r for _, r in one)}")
    s, took = time.perf_counter(), [revise(i) for i in itertools.islice(itertools.cycle(live), o.nodes)]
    print(f"rewrite of {o.nodes} nodes: {time.perf_counter() - s:.1f} s, whole-table reads "
          f"{sum(r for _, r in took)}, slowest signal {max(t for t, _ in took):.1f} s")
    e.stop()
    store.close()
    for f in (db, db + "-wal", db + "-shm"):
        if os.path.exists(f):
            os.remove(f)


if __name__ == "__main__":
    main()
