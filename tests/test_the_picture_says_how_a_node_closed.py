"""Every DONE node was drawn the same — the earned one and the one signed for. It is not.

Wave 26 (2026-09-06), the one open item three doors left behind: `/api/tasks/<id>` carried no
verdict provenance and `/api/graph` none either, so the page a person watches could not show that a
hand verdict had DISPLACED an instrument's opposite one — *"all DONE nodes are drawn identically"*.
The engine has known it by name since 2026-09-04 (`closures_by_hand`, `hand_overruled_closures`,
`refuted_passes`), but only as lists over a whole graph, which is a fact about a project and not
about the node under the cursor.

So: one per-node owner (`closures.closure_of`), the three lists derived from it, and both node reads
carrying it. The negative controls are the point — a node an instrument validated must not acquire a
qualifier it did not earn, and a node that has not settled has no closure at all.
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from gfso import tools as T
from gfso.api.server import create_app
from gfso.core.types import TaskId
from tests.support import criterion, make_engine, REGISTER
from gfso.engine.closures import closure_of, hand_overruled_closures, refuted_passes

_CRIT = [criterion("c", "C")]
_RISKS = REGISTER


def _leaf(e, tid, assignee="user"):
    T.create_task(e, tid, {"description": "a leaf", "criteria": _CRIT, "accepted_risks": _RISKS},
                  assignee=assignee)
    e.wait_idle()
    T.signal(e, tid, "ACCEPT", assignee)
    T.signal(e, tid, "DELIVER", assignee, result="claimed done")


def _instrument_verdict(e, tid, verdict="PASS", failed=()):
    e.record_exec_verdict(TaskId(tid), verdict, list(failed), "val-1",
                          per_criterion=[{"criterion": "c",
                                          "verdict": "pass" if verdict == "PASS" else "fail",
                                          "evidence": "ran the check, it printed OK",
                                          "behaviours": ["C holds"],
                                          "probe": [{"command": "check c", "expect": "OK",
                                                     "behaviour": "C holds"}]}])


def _client(e) -> TestClient:
    return TestClient(create_app(e))


def _graph_node(c, tid):
    """The node as the page draws it (`/api/graph`): a closure only where one is drawn, none on the rest."""
    return next(n for n in c.get("/api/graph").json()["nodes"] if n["id"] == tid)


def test_a_node_closed_by_hand_says_so_on_both_reads():
    e = make_engine()
    e.start()
    _leaf(e, "leaf")
    T.record_verdict(e, "leaf", "PASS", reviewer="inspector",
                     observed={"c": {"note": "I ran the check myself and read OK", "ran": ["check c"]}})
    T.signal(e, "leaf", "PASS", "user")
    e.wait_idle()
    c = _client(e)

    detail = c.get("/api/tasks/leaf").json()["closure"]
    drawn = _graph_node(c, "leaf").get("closure")

    assert detail["by_hand"] is True and detail["provenance"] == "by_hand", detail
    assert detail["validator"] == "inspector", detail
    # …the picture how it closed, the panel that and what it reached (`how_closed`)
    assert drawn == {k: detail[k] for k in drawn} and set(detail) - set(drawn) == {"checked_by"},         "the picture and the panel read ONE record, not two copies of a rule"
    e.stop()


def test_a_node_an_instrument_validated_carries_no_qualifier():
    """The negative control: an earned green must not be drawn like a signed one."""
    e = make_engine()
    e.start()
    _leaf(e, "ok")
    _instrument_verdict(e, "ok")
    T.signal(e, "ok", "PASS", "user")
    e.wait_idle()
    c = _client(e)

    cl = c.get("/api/tasks/ok").json()["closure"]

    assert cl["provenance"] == "instrument", cl
    assert cl["by_hand"] is False and cl["overruled"] is False and cl["refuted"] is False, cl
    e.stop()


def test_a_node_that_has_not_settled_has_no_closure():
    """⊥ is not a closure. An empty object here would read as `closed, nothing to weigh`."""
    e = make_engine()
    e.start()
    _leaf(e, "open")
    c = _client(e)

    assert c.get("/api/tasks/open").json()["closure"] is None
    assert _graph_node(c, "open").get("closure") is None
    e.stop()


def test_a_hand_verdict_cannot_displace_an_instruments_fail():
    """Wave 26 could not see a hand PASS that displaced an instrument's FAIL; since 2026-09-27 there is
    none to see — an observed divergence is the criterion's value (Inv-2), and the node does not close."""
    e = make_engine()
    e.start()
    _leaf(e, "over")
    _instrument_verdict(e, "over", "FAIL", failed=["c"])
    out = T.record_verdict(e, "over", "PASS", reviewer="me",
                           observed={"c": {"note": "I looked at it myself and it is fine", "ran": ["check c"]}})
    T.signal(e, "over", "PASS", "user")
    e.wait_idle()

    assert "Inv-2" in str(out), out
    assert _client(e).get("/api/tasks/over").json()["state"] != "DONE"
    assert hand_overruled_closures(e) == []
    e.stop()


def test_a_pass_its_own_record_contradicts_is_marked_on_the_node():
    """`refuted_passes` was readable only as a project-wide list; the node itself said nothing."""
    e = make_engine()
    e.start()
    _leaf(e, "green")
    _instrument_verdict(e, "green")
    T.signal(e, "green", "PASS", "user")
    e.wait_idle()
    _instrument_verdict(e, "green", "FAIL", failed=["c"])   # the instrument returns after the close

    cl = closure_of(e, TaskId("green"))

    assert cl["refuted"] is True, cl
    assert refuted_passes(e) == ["green"], "one predicate, both ways of asking it"
    e.stop()
