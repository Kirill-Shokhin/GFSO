"""Every packet field an acceptance installs has its argument at the door (§11.3, §12.3): without one the lift of a refused
acceptance was another signal, `revise`, which leaves the dispute unanswered (§12.10, §12.16 (ii)). And who may hold a node
is one rule both doors that hand it on pass (`Engine.del_by_mode`, §10.3): `reassign`, and an acceptance.

CONTROL: drop the three arguments from the signal the door sends and the first tests are red; ask the holder rule in
`tools.reassign` alone and the last is."""
from __future__ import annotations

import pytest

import gfso.tools as T
from gfso.core.types import AgentId, Signal, SignalData, State, TaskId
from tests.engines import _engine, _goal
from tests.support import criterion
from tests.test_an_auto_roots_dispute_is_the_systems import _challenged

ROOT = TaskId("root")


@pytest.fixture
def e():
    e = _engine()
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds")]}, assignee="user")
    e.wait_idle()
    _challenged(e, "root")
    yield e
    e.stop()


def _accept(e, **said):
    out = T.signal(e, "root", "ACCEPT_CHALLENGE", "user", justification="you are right", **said)
    e.wait_idle()
    return out


def test_a_deadline_moved_by_the_acceptance_offers_the_node_under_it(e):
    out = _accept(e, deadline="2099-01-01T00:00:00")
    t, row = e.graph.get_task(ROOT), e.audit_log(ROOT)[-1]
    assert out["accepted"] and t.state == State.OFFERED and t.deadline.year == 2099, out
    assert (row.signal, row.justification) == (Signal.ACCEPT_CHALLENGE, "you are right"), row


def test_the_bound_and_the_executor_ride_it_with_the_cause_typed(e):
    assert _accept(e, max_iterations=3, assignee="exec-1", cause="capability_mismatch")["accepted"]
    t = e.graph.get_task(ROOT)
    assert (t.max_iterations, str(t.assignee), t.reassign_capability_mismatch) == (3, "exec-1", True), t
    assert e.metrics()["q_Del"] is not None and e.metrics()["q_Del"] < 1, "q_Del is blind to a mismatch accepted (§15.4)"


@pytest.mark.parametrize("field", [{"deadline": "2099-01-01T00:00:00"}, {"max_iterations": 3}, {"assignee": "exec-1"},
                                   {"cause": "other"}])
def test_no_other_signal_takes_a_packet_field(e, field):
    out = T.signal(e, "root", "REJECT_CHALLENGE", "user", justification="it stands", **field)
    assert out.get("refused") and next(iter(field)) in out["error"] and e.graph.get_state(ROOT) == State.CHALLENGED, out


def test_a_field_put_in_the_contract_is_refused_naming_this_calls_own_argument(e):
    spec = {"description": "the goal", "criteria": [criterion("g", "G holds")]}
    for field, value in (("deadline", "2099-01-01"), ("assignee", "exec-1")):
        out = _accept(e, new_spec={**spec, field: value})
        assert out.get("refused") and f"own `{field}`" in out["error"], out


def test_a_field_ill_written_is_refused_and_nothing_moves(e):
    for said in ({"deadline": "next week"}, {"cause": "because"}, {"assignee": 7}):
        assert _accept(e, **said).get("refused"), said
    assert e.graph.get_state(ROOT) == State.CHALLENGED


def test_who_may_hold_a_node_is_asked_of_reassign_and_of_an_acceptance_alike():
    """A part of a machine's split goes to another of its executors, never to its parent's own Del (§10.3)."""
    e = _engine()
    _goal(e, holder="exec-1")
    _challenged(e, "kid")
    with pytest.raises(ValueError) as no:
        T.TOOLS["reassign"](e, "kid", "exec-1")
    out = T.signal(e, "kid", "ACCEPT_CHALLENGE", "exec-1", assignee="exec-1")
    assert out["accepted"] is False and out["error"] == str(no.value) and "§10.3" in out["error"], out
    with pytest.raises(ValueError):
        e.send_signal(SignalData(signal=Signal.ACCEPT_CHALLENGE, task_id=TaskId("kid"), source=AgentId("exec-1"),
                                 assignee=AgentId("exec-1")))
    assert e.graph.get_state(TaskId("kid")) == State.CHALLENGED
    e.stop()
