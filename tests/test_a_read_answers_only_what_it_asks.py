"""A read answers what its call names and no more: `get_graph(root_id)`, its Dep edges (`deps=true`) and
`metrics(root_id)` the subtree under the node named; with none named, the counts and how to ask — never every node. `get_task` of a split names each DONE part's pinned check by its id, its text the part's own `get_task`. The page
reads its own routes, whole and unchanged.

The author (12-05): «каждый запрос в систему отдает результат без мусора и только о том, о чем спросили». Measured on the
development graph's copy (992 nodes): get_graph() 678,308 characters, get_dependencies() 82,130, metrics() 59,775, every
one of them whatever was asked.

Each test is red on e65d4d20, where the three reads take no node and answer the whole graph, and `get_task` spells out
every part's check under the whole's criteria."""
from __future__ import annotations

import anyio
import pytest
from fastapi.testclient import TestClient
from mcp.shared.memory import create_connected_server_and_client_session

from gfso import tools as T, tools_llm as TL
from gfso.api.server import create_app
from gfso.core.protocol.procedure import probe_id
from gfso.core.types import TaskId
from gfso.mcp.server import create_server
from tests.support import REGISTER, criterion, declare, instrument_passes, make_engine


def _split(e, parent, kids, covers):
    T.decompose(e, parent, [{"task_id": f"{parent}.{k}", "assignee": "bob", "covers": [covers],
                             "spec": {"description": f"part {k}", "criteria": [criterion(k)]}} for k in kids],
                accepted_risks=REGISTER)
    e.wait_idle()


@pytest.fixture
def graph():
    """root → a, b; a → a.x, a.y, with `extra` more parts under b; Dep a.x → a.y inside a, a.x → b across it."""
    def build(extra: int = 0):
        e = make_engine()
        e.start()
        T.create_task(e, "root", {"description": "goal", "criteria": [criterion("g")]}, assignee="alice")
        e.wait_idle()
        _split(e, "root", ["a", "b"], "g")
        _split(e, "root.a", ["x", "y"], "a")
        if extra:
            _split(e, "root.b", [f"n{i}" for i in range(extra)], "b")
        declare(e, "root.a.x", "root.a.y")
        declare(e, "root.a.x", "root.b")
        e.wait_idle()
        built.append(e)
        return e
    built: list = []
    yield build
    for e in built:
        e.stop()


def test_the_graph_is_read_by_the_subtree_named_and_counted_where_none_is(graph):
    e = graph()
    sub = T.get_graph(e, "root.a")
    assert {n["id"] for n in sub["nodes"]} == {"root.a", "root.a.x", "root.a.y"}, sub["nodes"]
    pairs = {(x["source"], x["target"], x["type"]) for x in sub["edges"]}
    assert pairs == {("root.a", "root.a.x", "parent-child"), ("root.a", "root.a.y", "parent-child"),
                     ("root.a.x", "root.a.y", "dependency"), ("root.a.x", "root.b", "dependency")}, pairs

    assert all("ask" not in T.get_graph(e, "root.a", **kw) for kw in ({}, {"whole": True}))   # …nothing left below

    whole = T.get_graph(e)
    assert "nodes" not in whole and "edges" not in whole, "a read naming no subtree answered every node"
    assert whole["nodes_total"] == 5 and whole["dependency_edges"] == 2, whole
    assert {(t["id"], t["beneath"]) for t in whole["tops"]} == {("root", 4), ("root.a", 2), ("root.b", 0)}
    assert "get_graph(root_id=" in whole["ask"]
    assert "error" in T.get_graph(e, "nowhere")


def test_a_read_that_names_no_node_costs_the_same_on_a_larger_graph(graph):
    """The overview grows with the tops, never with the nodes beneath them: 40 parts more under b say only bigger
    counts."""
    small, large = TL.TOOLS["get_graph"](graph()), TL.TOOLS["get_graph"](graph(40))
    assert not any("root.b.n" in str(v) for v in large.values()), "a part beneath a top was said"
    assert large["nodes_total"] - small["nodes_total"] == 40
    for v, args in (("get_graph", {"deps": True}), ("metrics", {})):
        s, l = (str(TL.TOOLS[v](g, **args)) for g in (graph(), graph(40)))
        assert "root.b.n" not in l and abs(len(l) - len(s)) < 8, (v, s, l)


def test_the_dependencies_are_read_at_the_node_named(graph):
    e = graph()
    at = lambda n: {(d["source"], d["target"]) for d in T.get_graph(e, n, deps=True)["deps"]}
    assert at("root.a.y") == {("root.a.x", "root.a.y")}
    assert at("root.b") == {("root.a.x", "root.b")}
    assert at("root.a") == {("root.a.x", "root.a.y"), ("root.a.x", "root.b")}
    assert T.get_graph(e, "root.a", deps=True)["count"] == 2
    assert T.get_graph(e, deps=True)["count"] == 2, "every edge where no node is named"
    assert "error" in T.get_graph(e, "nowhere", deps=True)


def test_the_metrics_name_the_nodes_of_their_numerators_under_the_node_named(graph, monkeypatch):
    e = graph()
    # …the vector's numerator, computed once per write of the store (`metrics.vector`)
    monkeypatch.setattr("gfso.core.graph.metrics.q_T_numerator", lambda g: (["root.a.x"], ["root.b"]))
    counted = TL.TOOLS["metrics"](e)["q_T_from"]
    assert (counted["counted_against"], counted["disputed_by_an_executor"], counted["repaired_before_the_work"]) \
        == (2, 1, 1), counted
    assert "metrics(root_id=" in counted["nodes"]
    under = TL.TOOLS["metrics"](e, root_id="root.a")["q_T_from"]
    assert (under["disputed_by_an_executor"], under["repaired_before_the_work"]) == (["root.a.x"], []), under
    # …the page reads every node of them, as it did
    page = TestClient(create_app(e)).get("/api/metrics").json()["q_T_from"]
    assert page["counted_against"] == ["root.a.x", "root.b"] and page["repaired_before_the_work"] == ["root.b"], page


def test_a_whole_names_its_parts_checks_by_id_and_the_page_spells_them_out():
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    T.create_task(e, "root", {"description": "goal", "criteria": [criterion("g")]}, assignee="alice")
    T.decompose(e, "root", [{"task_id": "root.a", "assignee": "bob", "covers": ["g"],
                             "spec": {"description": "a", "criteria": [criterion("a")]}}], accepted_risks=REGISTER)
    e.wait_idle()
    T.signal(e, "root.a", "ACCEPT", "bob")
    T.signal(e, "root.a", "DELIVER", "bob", result="done")
    instrument_passes(e, TaskId("root.a"))
    T.signal(e, "root.a", "PASS", str(e.graph.issuer_of(TaskId("root.a"))))
    e.wait_idle()
    part = e.graph.get_task(TaskId("root.a")).spec.criteria[0]
    ids = [probe_id(f"root.a/{part.name}", p) for p in part.check]
    check = part.check[0].behaviour or part.check[0].command
    got = T.get_task(e, "root")["criteria"][0]
    assert got["part_probes"] == ids, got
    assert check in str(T.get_task(e, "root.a")) and check not in str(got["part_probes"])
    shown = TestClient(create_app(e)).get("/api/tasks/root").json()["criteria"][0]["part_probes"]
    assert [(p["id"], p["check"]) for p in shown] == [(i, check) for i in ids], shown
    e.stop()


def test_the_page_reads_the_whole_graph(graph):
    e = graph(3)
    page = TestClient(create_app(e)).get("/api/graph").json()
    assert {n["id"] for n in page["nodes"]} == {str(t.id) for t in e.all_tasks()}, page["nodes"]


def test_a_node_is_read_with_its_children_and_deeper_only_when_asked(graph):
    """`get_graph(root_id)` is the node and its children, each by the count beneath it — the overview's shape at any node;
    `depth` goes further, `whole=true` to the subtree's end. On the development graph's copy `root.engineering` read whole
    was 609,878 characters for an agent after its ~15 children."""
    e = graph(40)
    near = T.get_graph(e, "root")
    assert {(n["id"], n["beneath"]) for n in near["nodes"]} == {("root", 44), ("root.a", 2), ("root.b", 40)}, near
    assert {(x["source"], x["target"]) for x in near["edges"] if x["type"] == "parent-child"}         == {("root", "root.a"), ("root", "root.b")}
    assert "depth=<n>" in near["ask"] and not any("root.b.n" in str(v) for v in near.values())
    two = T.get_graph(e, "root", depth=2)
    assert len(two["nodes"]) == 45 and "ask" not in two
    assert len(T.get_graph(e, "root.a", depth=0)["nodes"]) == 1
    full = T.get_graph(e, "root", whole=True)
    assert {n["id"] for n in full["nodes"]} == {str(t.id) for t in e.all_tasks()} and "ask" not in full


def test_the_agents_door_passes_whole_to_the_graph_read(graph):
    """`whole` is the door's own word on a verb with parts named by size; on `get_graph` it is the verb's argument."""
    e = graph(3)

    async def read(args):
        async with create_connected_server_and_client_session(create_server(e)._mcp_server) as c:
            return "".join(x.text for x in (await c.call_tool("get_graph", args)).content)
    near, full = (anyio.run(read, a) for a in ({"root_id": "root"}, {"root_id": "root", "whole": True}))
    assert "root.b.n0" not in near and "root.b.n0" in full, (near, full)
