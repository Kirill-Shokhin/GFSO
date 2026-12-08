"""The page's graph read (`/api/graph`) is the first frame's: on a cold server it was the last of the first reads to answer
(~0.75 s before the graph was drawn, the author: «ранее загрузка была сотни мс … для всей страницы»). Three quarters of
its work was two questions put to every node that the page never draws from it — who checks it (`Engine.checker`, an
appointment walked up the graph) and what its closure reached (`closure_of`'s digests and drift) — the first answered on
the panel by the node's own read, the second kept on 213 of 1069 nodes and read by nothing on the page. The read asks
neither; every field the page reads stays, at the value the agent's whole read (`get_graph`) gives it.

CONTROLS: have the page's route read `graph_read(e)` whole and the first test is red (n checkers, n closures asked); keep
`closure_of` in `closures` and the first and second are red."""
import json

from fastapi.testclient import TestClient

from gfso import tools as T
from gfso.api.server import create_app
from gfso.core.types import TaskId
from gfso.engine import Engine, closures as CL
from tests.test_the_page_reads_cost_no_more_with_the_graph import _sqlite, PERSON

#: what the page reads of a node (gfso/web/js), and of a closure where it draws one (vocab.js `closureNote`, `contested`)
NODE = ("id", "name", "state", "parent_id", "done_reason", "awaiting", "assignee", "scope", "mode_top")
CLOSURE = ("provenance", "by_hand", "refuted", "overruled", "overruled_verdict", "validator")
HAND = "root.s0.d0"


def _graph(tmp_path, monkeypatch):
    e, n = _sqlite(tmp_path, 3)
    e.graph._storage.store_exec_verdict(TaskId(HAND), json.dumps({"verdict": "PASS", "by_hand": True, "validator": PERSON,
                                                           "failed_criteria": []}))
    asked = {"checker": 0, "closure_of": 0}
    checker, closure_of = Engine.checker, CL.closure_of
    monkeypatch.setattr(Engine, "checker", lambda *a: asked.__setitem__("checker", asked["checker"] + 1) or checker(*a))
    counted = lambda *a: asked.__setitem__("closure_of", asked["closure_of"] + 1) or closure_of(*a)
    for module in (CL, T):
        monkeypatch.setattr(module, "closure_of", counted)
    return e, n, asked


def test_the_page_asks_no_node_who_checks_it_or_what_its_closure_reached(tmp_path, monkeypatch):
    e, n, asked = _graph(tmp_path, monkeypatch)
    nodes = TestClient(create_app(e)).get("/api/graph?next=0").json()["nodes"]
    assert len(nodes) == n and asked == {"checker": 0, "closure_of": 0}, asked


def test_every_field_the_page_reads_is_the_agents_whole_reads(tmp_path, monkeypatch):
    e, n, asked = _graph(tmp_path, monkeypatch)
    client = TestClient(create_app(e))
    page = client.get("/api/graph?next=0").json()
    whole = client.post("/api/run/get_graph", json={"root_id": "root", "whole": True}).json()
    agent = {x["id"]: x for x in whole["nodes"]}
    for x in page["nodes"]:
        a = agent[x["id"]]
        assert {k: x.get(k) for k in NODE} == {k: a.get(k) for k in NODE}, x["id"]
        told = T.closure_told(a["closure"])
        assert ("closure" in x) == bool(told), x["id"]
        if told:
            # …how it closed, as the panel's own read says it; what it reached is the node's own read's
            assert x["closure"] == {k: a["closure"][k] for k in x["closure"]} and set(CLOSURE) <= set(x["closure"])
            assert "checked_by" not in x["closure"]
    assert "closure" in {x["id"]: x for x in page["nodes"]}[HAND]
    assert {(d["source"], d["target"], d["type"]) for d in page["edges"]} == {
        (d["source"], d["target"], d["type"]) for d in whole["edges"]}
    assert {k: page[k] for k in ("mode", "heard", "landed", "parties")} == {
        k: whole[k] for k in ("mode", "heard", "landed", "parties")}
    # …and the agent's whole read still says who checks each node and what each closure reached
    assert asked["checker"] >= n and agent[HAND]["closure"]["checked_by"] is not None


def test_the_panel_says_who_checks_a_node_the_page_no_longer_reads_it_on(tmp_path):
    """The page's fallback to the graph's `checker` (panel.js `checkerOf`) is never reached: the node's own read says it."""
    e, _ = _sqlite(tmp_path, 3)
    client = TestClient(create_app(e))
    for x in client.get("/api/graph?next=0").json()["nodes"][:40]:
        assert client.get(f"/api/tasks/{x['id']}").json().get("checker"), x["id"]
