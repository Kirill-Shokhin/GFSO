"""The page's two reads of a graph — `/api/graph?next=0` and `/api/tasks` — cost what the graph holds, not its square: on
the development graph (932 nodes) they took 1.15–2.96 s and 0.87–1.31 s, because every kept read asked the file its
version (`PRAGMA data_version`, 106k statements for one graph read), every node walked up to its scope's top a dozen
times, and every node filtered every Dep record for its own. Read here over a generated graph of that one's shape: a
person's root and streams, seams he issues to the names working in a chat, their ops and leaves, Dep along the leaves."""
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from gfso.adapters.storage.memory import MemoryStorage
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.api.server import create_app
from gfso.core.graph.model import CLOCK_BEAT_KEY, root_issuer_key
import gfso
from gfso import tools as T
from gfso.engine import Engine, closures as CL, validation as V
from gfso.core.types import (AgentId, CriterionMapping, Criteria, DepEdge, DoneReason, Probe, Signal, Spec, State, Task, TaskId)
from tests.support import make_engine

PERSON, CHATS = "user", ("engineering", "ui-draft")


def _nodes(dirs: int) -> tuple[list, list]:
    """(nodes, Dep edges) of a graph of `5 + 52·dirs` nodes: a root and four streams the person holds, `dirs` dirs a
    stream — one in three his, the rest seams to a name in a chat —, three ops a dir and three leaves an op."""
    nodes, edges, at = [], [], datetime(2026, 11, 20)

    def node(i, parent, held, state, kids=()):
        crit = tuple(Criteria(f"c{k}", f"what {i} must show, {k}", check=(Probe(f"shows {k}", f"test {i} {k}"),))
                     for k in range(2))
        nodes.append(Task(TaskId(i), Spec(f"the work of {i} " * 8, crit, name=f"name {i}"), state=state,
                          parent_id=TaskId(parent) if parent else None, assignee=AgentId(held),
                          done_reason=DoneReason.PASS if state is State.DONE else
                          DoneReason.CANCELLED if state is State.ABANDONED else None,
                          deadline=at + timedelta(days=len(nodes) % 9) if len(nodes) % 3 else None,
                          created_at=at, state_entered_at=at,
                          criterion_mappings=tuple(CriterionMapping(f"c{k}", TaskId(kids[0])) for k in range(2)
                                                   if kids)))

    states = (State.DONE, State.OFFERED, State.ABANDONED, State.EXECUTING, State.OFFERED)
    node("root", None, PERSON, State.EXECUTING, ["root.s0"])
    for s in range(4):
        sid = f"root.s{s}"
        node(sid, "root", PERSON, State.EXECUTING, [f"{sid}.d0"])
        for d in range(dirs):
            did, held = f"{sid}.d{d}", PERSON if d % 3 == 0 else CHATS[d % 2]
            node(did, sid, held, states[d % 5], [f"{did}.o0"])
            for o in range(3):
                oid = f"{did}.o{o}"
                node(oid, did, held, states[(d + o) % 5], [f"{oid}.l0"])
                for leaf in range(3):
                    node(f"{oid}.l{leaf}", oid, held, states[(d + o + leaf) % 5])
                    if leaf:
                        edges.append(DepEdge(TaskId(f"{oid}.l{leaf - 1}"), TaskId(f"{oid}.l{leaf}"), glue="reads it"))
    return nodes, edges


def _engine(store, dirs: int, mode=None, beat="fresh"):
    nodes, edges = _nodes(dirs)
    for t in nodes:
        store.save_task(t)
    for e in edges:
        store.add_dep_edge(e)
    store.store_setting(root_issuer_key(TaskId("root")), PERSON)
    store.store_setting("in_chat", json.dumps({n: {"since": "2026-11-21T14:26:46"} for n in CHATS}))
    if mode:
        store.store_setting("mode", json.dumps({"mode": mode, "by": PERSON}))
    # …and the clock's last beat: a stale one (a restart, a host asleep, the page opened after an idle) asks who
    # carries the work before it leaves the gap off (`time_holds`)
    store.store_setting(CLOCK_BEAT_KEY, str(time.time() - (1000 if beat == "stale" else 0)))
    return make_engine(storage=store), len(nodes)


def _sqlite(tmp_path, dirs: int, mode=None, beat="fresh"):
    return _engine(SqliteStorage(str(tmp_path / f"g{dirs}{mode}{beat}.db")), dirs, mode, beat)


#: the dev graph's own (names in a chat, no mode) and a project's mode over it, each read after a fresh and a stale beat
SHAPES = pytest.mark.parametrize("mode, beat", [(None, "fresh"), (None, "stale"), ("semi", "fresh"), ("semi", "stale")])


READS = ("/api/graph?next=0", "/api/tasks")


def _read(e, route):
    """The route's answer and the statements its read ran, right after a write: every kept read stale, the cost a
    person's page pays after each move."""
    e.graph.store_setting("a-write", str(time.time()))
    ran = []
    e.graph._storage._conn.set_trace_callback(ran.append)
    try:
        r = TestClient(create_app(e)).get(route)
    finally:
        e.graph._storage._conn.set_trace_callback(None)
    assert r.status_code == 200, r.text
    return r.json(), len(ran)


@SHAPES
def test_a_read_runs_statements_in_the_graphs_size_not_its_square(tmp_path, mode, beat):
    for dirs in (4, 17):
        e, n = _sqlite(tmp_path, dirs, mode, beat)
        for route in READS:
            ran = _read(e, route)[1]
            # 6 a node on the development graph; a version asked at each kept read was ~140 a node there
            assert ran <= 10 * n, f"{route} over {n} nodes ran {ran} statements"


#: what a node of the ~900-node graph may cost a read past what one of the ~200-node graph cost: the work in the
#: graph's size measures ~1.0 (0.9–1.04); a walk over every pair of nodes, one step a pair, is ~1.4 here
LINEAR = 1.2
PRODUCT = os.path.dirname(gfso.__file__)
#: the product's calls a node of a read costs on this tree, over `_per_node`'s ~900-node graph, by mode and route:
#: measured 2026-12-04 by `_work` under this suite (Python 3.11; fresh and stale beats alike, runs alike; the same counts
#: on 3.12 Linux and 3.13 Windows). Calls, not steps: 3.11's comprehension frames uncounted, 3.12+ counts the same. The
#: ceiling leaves room for a node to cost a field more and catches a cost the size never shows: each node's walk to its
#: scope's top read anew is 1.4–1.9× here. A read a node repeats at a smaller cost has its own count (the chat names)
#: …the graph's measured again 2026-12-09 (3.11), 536 → 205 and 565 → 129: it no longer asks each node who checks it or what
#: its closure reached (test_the_graph_read_serves_the_first_frame_cold)
#: …and an earlier build's record decides nothing: the graph under one is read as the same graph with none (§10.4)
CALLS = {None: {"/api/graph?next=0": 205, "/api/tasks": 102}, "semi": {"/api/graph?next=0": 205, "/api/tasks": 102}}
CEILING = 1.3
_INLINED = {"<listcomp>", "<dictcomp>", "<setcomp>"}


def _work(e, route) -> tuple:
    """(steps, calls) the product's own code takes in one read of `route` right after a write — its lines, calls and
    returns in every thread of the read, the serving library's not counted. A count, not a time: the load beside a read
    changes how long it takes, never what it does (the processor time a sixteen-wide suite read was every thread's in
    the worker, leftovers of earlier tests too)."""
    n = [0, 0]

    def step(*_):
        n[0] += 1
        return step

    def enter(frame, *_):
        if frame.f_code.co_filename.startswith(PRODUCT):
            n[1] += frame.f_code.co_name not in _INLINED
            return step
    e.graph.store_setting("a-write", str(time.time()))
    client = TestClient(create_app(e))                 # …its portal and workers are new threads: `threading.settrace`
    threading.settrace(enter), sys.settrace(enter)
    try:
        r = client.get(route)
    finally:
        sys.settrace(None), threading.settrace(None)
    assert r.status_code == 200, r.text
    return tuple(n)


def _per_node(tmp_path, route, mode=None, beat="fresh") -> tuple:
    """((steps, calls) a node of the read cost) on the small graph and the large one."""
    return tuple(tuple(c / n for c in _work(e, route))
                 for e, n in (_sqlite(tmp_path / str(dirs), dirs, mode, beat) for dirs in (4, 17)))


@SHAPES
def test_a_read_costs_each_node_of_a_graph_of_900_what_it_costs_one_of_200(tmp_path, mode, beat):
    """It cost 1.15–2.96 s on the development graph before the store kept its reads; the same reads, linear, cost each
    node the same on a graph four times larger, and no more than they cost it here."""
    for route in READS:
        (small, _), (large, calls) = _per_node(tmp_path, route, mode, beat)
        assert large <= LINEAR * small, f"{route}: {large:.0f} steps a node over ~900 nodes, {small:.0f} over ~200"
        assert calls <= CEILING * CALLS[mode][route], f"{route}: {calls:.1f} calls a node, {CALLS[mode][route]} measured"


@pytest.mark.parametrize("route", READS)
def test_the_names_in_a_chat_are_read_as_often_on_a_graph_of_900_as_on_one_of_200(tmp_path, monkeypatch, route):
    """Asked at every node a read walks, the names that work in a chat are read once a read, kept until the next write
    (`in_chat_names`): read anew they cost each node a tenth more — under any ceiling of the whole read's cost."""
    read, asked = V._in_chat_names, []
    monkeypatch.setattr(V, "_in_chat_names", lambda g: asked.append(1) or read(g))
    counts = []
    for dirs in (4, 17):
        e, _ = _sqlite(tmp_path, dirs)
        asked.clear()
        _read(e, route)
        counts.append(len(asked))
    assert counts[0] == counts[1] <= 2, f"{route}: the names read {counts[0]} times over ~200 nodes, {counts[1]} over ~900"


def test_a_read_that_walks_every_pair_of_nodes_is_over_the_bound(tmp_path, monkeypatch):
    """The bound bites: a read whose list of the nodes walks the whole list again for each node is over it."""
    every = Engine.all_tasks
    monkeypatch.setattr(Engine, "all_tasks", lambda self, *a: [t for t in every(self, *a) if every(self, *a)])
    for route in READS:
        (small, _), (large, _) = _per_node(tmp_path, route)
        assert large > LINEAR * small, (route, small, large)


def test_what_is_kept_reads_as_a_store_that_keeps_nothing(tmp_path):
    """The reads off the kept store answer what the same graph answers read anew at every step (`MemoryStorage`)."""
    kept, _ = _sqlite(tmp_path, 4)
    anew, _ = _engine(MemoryStorage(), 4)
    for route in READS:
        assert _read(kept, route)[0] == TestClient(create_app(anew)).get(route).json(), route


def test_an_act_between_two_reads_is_read_by_the_second(tmp_path):
    """Nothing kept outlives a write: a seam handed to a name no longer in a chat is no scope's top after it."""
    e, _ = _sqlite(tmp_path, 4)
    seam = "root.s0.d1"
    before = {x["id"]: x for x in _read(e, READS[0])[0]["nodes"]}
    assert before[seam].get("scope") == "root.s0"
    e.graph._storage.update_task(TaskId(seam), assignee=AgentId("security"))
    after = {x["id"]: x for x in _read(e, READS[0])[0]["nodes"]}
    assert "scope" not in after[seam] and after[seam]["assignee"] == "security"
    assert {x["id"]: x["assignee"] for x in _read(e, READS[1])[0]}[seam] == "security"


SUMMARY = {"id", "name", "state", "assignee", "parent_id", "done_reason", "state_entered_at", "criteria"}


def test_the_summary_is_the_drawn_fields_of_each_node_as_the_whole_read_has_them(tmp_path):
    e, n = _sqlite(tmp_path, 4)
    e.graph._storage.save_task(Task(TaskId("root.s0.d0.o0.l0"), Spec("bare", (
        Criteria("own", "x", check=(Probe("p", "c"),)), Criteria("dep", "glue", depends_on=TaskId("root.s0"))),
        name="bare"), parent_id=TaskId("root.s0.d0.o0"), assignee=AgentId(PERSON)))
    whole = {x["id"]: x for x in _read(e, "/api/tasks")[0]}
    summary, ran = _read(e, "/api/tasks?summary=1")
    assert len(summary) == n
    for x in summary:
        w = whole[x["id"]]
        # the root carries its description; every node with a split carries its mappings (a part opened as its own view)
        assert set(x) == (SUMMARY | ({"description"} if w["parent_id"] is None else set())
                          | ({"criterion_mappings"} if w["parent_id"] is None or w.get("criterion_mappings") else set()))
        assert {k: v for k, v in x.items() if k != "criteria"} == {k: w[k] for k in x if k != "criteria"}
        # …its criteria by name, a bare Dep declaration not among them (the page's `conjunct`)
        assert x["criteria"] == [c["name"] for c in w["criteria"] if not c["depends_on"] or c["check"]]
    assert {x["id"]: x["criteria"] for x in summary}["root.s0.d0.o0.l0"] == ["own"]
    assert ran < 20                                       # …off the kept nodes and settings, nothing a node


def test_without_the_summary_the_list_is_the_whole_shaping(tmp_path):
    e, _ = _sqlite(tmp_path, 4)
    assert _read(e, "/api/tasks?summary=0")[0] == _read(e, "/api/tasks")[0]
    assert set(_read(e, "/api/tasks")[0][0]) > SUMMARY | {"description", "deps", "accepted_risks_recorded"}


def test_the_page_reads_a_closure_only_where_it_draws_one(tmp_path):
    """A closure signed by hand, or contested (refuted, overruled), how it closed; every other node without one — the
    agent's read (`get_graph`) keeps every closure, whole, and who checks each node."""
    e, _ = _sqlite(tmp_path, 4)
    hand, plain = "root.s0.d0", "root.s0.d0.o0.l0"
    assert {t.id: t.state for t in e.all_tasks()}[TaskId(hand)] is State.DONE
    e.graph._storage.store_exec_verdict(TaskId(hand), json.dumps({"verdict": "PASS", "by_hand": True,
                                                                   "validator": PERSON, "failed_criteria": []}))
    agents = {x["id"]: x for x in TestClient(create_app(e)).post("/api/run/get_graph",
                                                                  json={"root_id": "root", "whole": True}).json()["nodes"]}
    page = {x["id"]: x for x in _read(e, "/api/graph?next=0")[0]["nodes"]}
    assert agents[hand]["closure"]["by_hand"] and page[hand]["closure"] == {
        k: v for k, v in agents[hand]["closure"].items() if k != "checked_by"}
    assert agents[plain]["closure"] is not None and not agents[plain]["closure"]["by_hand"]
    assert "closure" not in page[plain]
    assert {k: v for k, v in page[plain].items()} == {k: v for k, v in agents[plain].items()
                                                      if k not in ("closure", "beneath", "checker")}
    assert all("closure" not in x or x["closure"]["by_hand"] or x["closure"]["refuted"] or x["closure"]["overruled"]
               for x in page.values())
    # …and the agent's read of a node and its children says a closure by the same rule (`closure_told`): a node closed
    # by hand never reads as a bare DONE where it is listed; `whole=true` keeps every closure
    rows = {x["id"]: x for x in T.get_graph(e, "root.s0")["nodes"]}
    assert rows[hand]["closure"] == agents[hand]["closure"], rows[hand]
    assert all(("closure" in x) == bool(page[i].get("closure")) for i, x in rows.items()), rows
    assert {x["id"]: x for x in T.get_graph(e, "root.s0", whole=True)["nodes"]}[plain]["closure"]         == agents[plain]["closure"]


def test_a_second_reader_of_the_graph_recomputes_no_nodes_closure_or_checker(tmp_path, monkeypatch):
    """Two readers between two writes: the second asks no node again who checks it or how it closed — and the first
    after a write does. The page's read asks how it closed; the agent's whole read who checks it too."""
    e, n = _sqlite(tmp_path, 3)
    asked, closed, checker, closure = [], [], Engine.checker, CL._how_closed
    monkeypatch.setattr(Engine, "checker", lambda self, *a: asked.append(a) or checker(self, *a))
    monkeypatch.setattr(CL, "_how_closed", lambda *a: closed.append(a) or closure(*a))
    client = TestClient(create_app(e))
    agents = lambda: client.post("/api/run/get_graph", json={"root_id": "root", "whole": True}).json()
    first, whole = client.get("/api/graph?next=0").json(), agents()
    assert (len(asked), len(closed)) == (n, n)
    assert client.get("/api/graph?next=0").json() == first and agents() == whole and (len(asked), len(closed)) == (n, n)
    e.graph.store_setting("a-write", "1")
    assert client.get("/api/graph?next=0").json() == first and (len(asked), len(closed)) == (n, 2 * n)
    assert agents() == whole and (len(asked), len(closed)) == (2 * n, 2 * n)


def test_a_signals_reply_asks_the_files_version_no_more_with_the_graph(tmp_path):
    """The reply to a move reads the graph once, at one version: it asked the file's version before each kept answer,
    38,000 times for one ACCEPT on 965 nodes."""
    ran = {}
    for dirs in (3, 12):
        e, _ = _sqlite(tmp_path, dirs)
        T.get_task(e, "root.s0.d1")
        asked = []
        e.graph._storage._conn.set_trace_callback(lambda s: asked.append(s) if "data_version" in s else None)
        out: dict = {}
        T._what_an_ACCEPTED_signal_owes_its_sender(e, "root.s0.d1.o0", Signal.ACCEPT, State.EXECUTING, CHATS[0], out)
        ran[dirs] = len(asked)
    assert ran[12] <= ran[3] + 5 and ran[3] < 50, ran


@pytest.mark.parametrize("roster", [None, {}, {"exec": "llm-executor"}])
def test_the_graph_is_read_whatever_the_roster_holds(tmp_path, roster):
    """A fresh install's roster is empty: its graph reads as one with a role."""
    e, n = _sqlite(tmp_path, 3)
    e.graph.roster = roster
    client = TestClient(create_app(e))
    r = client.get("/api/graph")
    assert r.status_code == 200 and len(r.json()["nodes"]) == n, r.text[:300]
    assert len(T.get_graph(e, "root", whole=True)["nodes"]) == n


def test_the_script_that_measures_the_page_reads_a_project_of_an_empty_roster(tmp_path):
    e, n = _sqlite(tmp_path, 3)
    e.graph._storage.close()
    root = Path(__file__).resolve().parents[1]
    got = subprocess.run([sys.executable, str(root / "scripts" / "measure_page_reads.py"), str(tmp_path / "g3Nonefresh.db")],
                         cwd=root, env={**os.environ, "PYTHONPATH": str(root)}, capture_output=True, text=True, timeout=280)
    assert got.returncode == 0 and f"[{n}, " in got.stdout, got.stdout + got.stderr[-1500:]
