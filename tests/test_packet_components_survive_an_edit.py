"""A packet's own STD-3 components are a field of the contract like its criteria, its pre-filled register and its scope
(§9.4, Inv-1): a reader is served them, a whole-contract revision that omits them is refused by name with nothing applied,
and the register's own verb edits them, since they group that register's entries — before, the node read served only the
split's components, the page could not send the packet's back, and any edit of the criteria removed a record the person
never touched (found by ui, 2026-12-01)."""
from __future__ import annotations

import gfso.tools as T
from gfso.core.types import TaskId
from tests.support import criterion
from tests.test_the_mode_decides_who_holds_what import _engine

SPEC = {"description": "the goal", "criteria": [criterion("g", "G holds")], "risk_components": ["comp-A"]}
SHARPER = {"description": "the goal", "criteria": [criterion("g", "G holds, sharper")]}


def _node():
    e = _engine()
    T.TOOLS["create_task"](e, "root", SPEC)
    e.wait_idle()
    return e


def _read(e):
    return T.task_out(e.graph.get_task(TaskId("root")), e)


def _comps(e):
    return tuple(e.graph.get_task(TaskId("root")).spec.risk_components)


def test_the_packets_own_components_are_served_apart_from_the_splits():
    e = _node()
    out = _read(e)
    assert out["packet_risk_components"] == ["comp-A"] and out["risk_components"] == [], out
    e.stop()


def test_an_edit_omitting_them_is_refused_by_name_and_points_at_the_key_to_send_back():
    e = _node()
    out = T.revise(e, "root", spec=SHARPER)
    assert out.get("refused") and "STD-3 risk_components" in out["would_delete"], out
    assert "packet_risk_components" in out["error"], "the read's `risk_components` is the split's: the refusal names the packet's"
    t = e.graph.get_task(TaskId("root"))
    assert _comps(e) == ("comp-A",) and t.spec.criteria[0].description == "G holds", t.spec
    e.stop()


def test_an_edit_sending_back_what_it_read_keeps_them():
    e = _node()
    out = T.revise(e, "root", spec={**SHARPER, "risk_components": _read(e)["packet_risk_components"]})
    e.wait_idle()
    t = e.graph.get_task(TaskId("root"))
    assert not (out or {}).get("refused"), out
    assert _comps(e) == ("comp-A",) and t.spec.criteria[0].description == "G holds, sharper"
    e.stop()


def test_the_registers_verb_removes_the_last_one_and_keeps_them_when_not_named():
    """A whole contract sent empty stays refused, as for the register and the scope; the lift to none is the register's
    own verb, which every one of the three now has (§12.16 (ii): the sender's own truthful, work-keeping move)."""
    e = _node()
    T.edit_accepted_risks(e, "root", [], agent="user")
    e.wait_idle()
    assert _comps(e) == ("comp-A",), "not named: kept"
    T.edit_accepted_risks(e, "root", [], agent="user", risk_components=[])
    e.wait_idle()
    assert _comps(e) == ()
    e.stop()
