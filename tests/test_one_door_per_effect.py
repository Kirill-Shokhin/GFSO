"""One door per effect: a read the registry serves is not served again by a second verb or a bespoke route, which
answered it by another bar — `next_step` without the run's state or the offers `next_steps` names, `/api/holes` and
`/solver` the same gap list twice, a node's verdict history apart from the page's one verdict read."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import gfso.tools as T
import gfso.tools_llm as TL
from gfso.api.server import create_app
from tests.support import criterion, dep_edges, make_engine, REGISTER


@pytest.fixture(autouse=True)
def _no_plan_gate(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "0")


def _split(e):
    T.create_task(e, "root", {"description": "parent", "criteria": [criterion("g", "G"), criterion("p", "P")],
                              "accepted_risks": REGISTER}, assignee="user")
    T.decompose(e, "root", [{"task_id": "prod", "spec": {"description": "producer", "criteria": [criterion("pp", "PP")]},
                             "assignee": "user", "covers": ["p"]},
                            {"task_id": "cons", "spec": {"description": "consumer", "criteria": [criterion("c", "C")]},
                             "assignee": "cons-x", "covers": ["g"]}], accepted_risks=REGISTER)
    e.wait_idle()


def test_the_frontier_and_the_dep_edges_have_one_verb_each():
    for gone in ("next_step", "get_dependencies"):
        assert gone not in TL.TOOLS and gone not in T.TOOLS, gone
    assert {"next_steps", "get_graph"} <= set(TL.TOOLS)


def test_the_graph_answers_its_dep_edges_alone_when_asked():
    """`get_graph(deps=true)` is the one read of the Dep edges, and answers only them: a discovery's direction in words,
    its glue and its provisional standing — none of it added to the whole graph the page reads."""
    e = make_engine()
    e.start()
    _split(e)
    T.signal(e, "cons", "ACCEPT", "cons-x")
    T.signal(e, "cons", "BLOCK", "cons-x", reason="C needs PP, which nobody declared", blocker_task_ids=["prod"])
    e.wait_idle()
    [edge] = dep_edges(e)
    with TestClient(create_app(e)) as c:
        page = [x for x in c.get("/api/graph").json()["edges"] if x["type"] == "dependency"]
    e.stop()
    assert T.get_graph(e, deps=True).keys() == {"deps", "count"}
    assert [set(x) for x in page] == [{"source", "target", "type", "discovered"}], page
    assert edge["means"].startswith("cons waits for prod"), edge
    assert (edge["source"], edge["target"]) == ("prod", "cons"), edge
    assert edge["discovered"] is True and edge["provisional"] is True, edge
    assert "nobody declared" in edge["glue"], edge


def test_the_removed_doors_are_not_served():
    e = make_engine()
    e.start()
    _split(e)
    with TestClient(create_app(e)) as c:
        for verb, door in (("next_step", "next_steps"), ("get_dependencies", "get_graph")):
            r = c.post(f"/api/run/{verb}", json={})
            assert r.status_code == 404 and door in r.json()["detail"], (verb, r.text)
        for route in ("/api/holes", "/api/tasks/root/projection", "/api/tasks/root/solver", "/api/tasks/cons/verdicts"):
            assert c.get(route).status_code == 404, route
        # …and the doors that stay answer what the removed ones did
        assert c.post("/api/run/list_holes", json={}).status_code == 200
        assert c.post("/api/run/project", json={"task_id": "root"}).json()["markdown"]
        assert c.post("/api/verdicts", json=["cons"]).json()["cons"]["history"] == []
    e.stop()


def test_a_moves_next_is_the_frontiers_own_first_step_for_its_caller():
    """The `next` a caller is told reads `next_steps`' answer — his first step, as the call that makes it, else whose
    the graph waits on — so the two cannot disagree; the whole graph carries no frontier of its own."""
    e = make_engine()
    e.start()
    _split(e)

    def agree(me):
        steps = T.next_steps(e, None, me).get("steps") or []
        mine = next((s for s in steps if s.get("mine") and s.get("call")), None)
        said = T.next_for(e, me)["next"]
        assert said == T.lift_call(mine["call"]) if mine else said.startswith("none of yours: waiting on"), (me, said,
                                                                                                           steps)

    for me in ("user", "cons-x", "stranger"):
        agree(me)
    T.signal(e, "cons", "ACCEPT", "cons-x")
    T.signal(e, "prod", "ACCEPT", "user")
    e.wait_idle()
    for me in ("user", "cons-x"):
        agree(me)
    assert "next" not in T.get_graph(e)
    e.stop()
