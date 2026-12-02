"""The page's two reads of a graph — `/api/graph?next=0` and `/api/tasks` — cost what the graph holds, not its square: on
the development graph (932 nodes) they took 1.15–2.96 s and 0.87–1.31 s, because every kept read asked the file its
version (`PRAGMA data_version`, 106k statements for one graph read), every node walked up to its scope's top a dozen
times, and every node filtered every Dep record for its own. Read here over a generated graph of that one's shape: a
person's root and streams, seams he issues to the names working in a chat, their ops and leaves, Dep along the leaves."""
import json
import time
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from gfso.adapters.storage.memory import MemoryStorage
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.api.server import create_app
from gfso.core.graph.model import CLOCK_BEAT_KEY, root_issuer_key
from gfso.core.types import (AgentId, CriterionMapping, Criteria, DepEdge, DoneReason, Probe, Spec, State, Task,
                             TaskId)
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


@SHAPES
def test_each_read_answers_a_graph_of_900_nodes_in_under_0_3_s(tmp_path, mode, beat):
    e, n = _sqlite(tmp_path, 17, mode, beat)
    client = TestClient(create_app(e))
    for route in READS:
        best = 9.0
        for i in range(3):
            e.graph.store_setting("a-write", str(i))
            t = time.perf_counter()
            assert client.get(route).status_code == 200
            if (best := min(best, time.perf_counter() - t)) > 3:
                break                                     # …a read of seconds says enough once
        assert best < 0.3, f"{route} over {n} nodes: {best:.3f} s"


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
        assert set(x) == SUMMARY | ({"description", "criterion_mappings"} if w["parent_id"] is None else set())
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
    """A closure signed by hand, or contested (refuted, overruled), whole; every other node without one — the agent's read
    (`get_graph`) keeps every closure."""
    e, _ = _sqlite(tmp_path, 4)
    hand, plain = "root.s0.d0", "root.s0.d0.o0.l0"
    assert {t.id: t.state for t in e.all_tasks()}[TaskId(hand)] is State.DONE
    e.graph._storage.store_exec_verdict(TaskId(hand), json.dumps({"verdict": "PASS", "by_hand": True,
                                                                   "validator": PERSON, "failed_criteria": []}))
    agents = {x["id"]: x for x in TestClient(create_app(e)).get("/api/graph").json()["nodes"]}
    page = {x["id"]: x for x in _read(e, "/api/graph?next=0")[0]["nodes"]}
    assert agents[hand]["closure"]["by_hand"] and page[hand]["closure"] == agents[hand]["closure"]
    assert agents[plain]["closure"] is not None and not agents[plain]["closure"]["by_hand"]
    assert "closure" not in page[plain]
    assert {k: v for k, v in page[plain].items()} == {k: v for k, v in agents[plain].items() if k != "closure"}
    assert all("closure" not in x or x["closure"]["by_hand"] or x["closure"]["refuted"] or x["closure"]["overruled"]
               for x in page.values())
