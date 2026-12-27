"""ACCEPT_CHALLENGE "installs a packet exactly as an ASSIGN does" (§11.3): every packet field with it — the deadline, the
rework bound and Del beside the spec (§12.3) — written by the one act that writes a revision, held at the bar or not, and
the version it puts in force is on its row whole (Thm 11, Inv-7).

It was answered «accepted» with a deadline, a bound or an executor beside its `new_spec`, and installed none of them.

CONTROL: build the acceptance's version from `new_spec` alone in `fsm._transition` and the fields are dropped again; leave the
issuer of a root unrecorded where the acceptance moves its Del and the new executor becomes his own."""
from __future__ import annotations

import dataclasses
import json
from datetime import datetime

import pytest

import gfso.tools_llm as TL
from gfso.core.types import AgentId, RevisionReason, Signal, SignalData, State, TaskId
from gfso.engine.validation import DraftUnreviewed
from tests.engines import _engine
from tests.support import criterion
from tests.test_a_split_is_admitted_over_its_answered_review import Checker

ROOT, LATER = TaskId("root"), datetime(2099, 1, 1)
GOAL = {"description": "the goal", "criteria": [criterion("g", "G holds")]}
WORDS = "you are right"


@pytest.fixture
def e():
    """The person's own goal, held by him and challenged after consent."""
    e = _engine()
    TL.TOOLS["create_task"](e, "root", GOAL, assignee="user")
    for signal, reason in ((Signal.ACCEPT, None), (Signal.CHALLENGE, "it cannot be met as written")):
        assert not _sent(e, signal=signal, reason=reason).rejected
    yield e
    e.stop()


def _sent(e, signal=Signal.ACCEPT_CHALLENGE, **said):
    row = e.send_signal_sync(SignalData(signal=signal, task_id=ROOT, source=AgentId("user"), **said))
    e.wait_idle()
    return row


def _corrected(e, **change):
    return dataclasses.replace(e.graph.get_task(ROOT).spec, **{"description": "the goal, corrected", **change})


ALL = dict(deadline=LATER, max_iterations=3, assignee=AgentId("exec-1"))


def _stands_installed(e) -> None:
    t, row = e.graph.get_task(ROOT), next(x for x in reversed(e.audit_log(ROOT)) if not x.rejected)
    assert row.signal == Signal.ACCEPT_CHALLENGE and row.justification == WORDS and t.state == State.OFFERED, row
    assert (t.spec.description, t.deadline, t.max_iterations, str(t.assignee)) == (
        "the goal, corrected", LATER, 3, "exec-1"), t
    said = json.loads(row.spec)
    assert (said["description"], said["deadline"], said["max_iterations"], said["assignee"]) == (
        "the goal, corrected", LATER.isoformat(), 3, "exec-1"), said


def test_every_packet_field_the_acceptance_carries_is_installed_and_on_its_row(e):
    assert not _sent(e, new_spec=_corrected(e), justification=WORDS, **ALL).rejected
    _stands_installed(e)


def test_held_at_a_roots_bar_and_landed_it_installs_every_field_too(e, monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    with pytest.raises(DraftUnreviewed):
        _sent(e, new_spec=_corrected(e), justification=WORDS, **ALL)
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker())
    TL.review_decomposition(e, "root", draft=True)
    e.land_a_draft(ROOT)
    e.wait_idle()
    _stands_installed(e)


@pytest.mark.parametrize("field", list(ALL))
def test_a_field_alone_is_a_version_whose_row_carries_the_whole_packet(e, field):
    """With no `new_spec` the contract in force stands, and the row says it whole with what changed."""
    was = e.graph.get_task(ROOT)
    before = (was.spec, was.deadline, was.max_iterations, was.assignee)
    assert not _sent(e, justification=WORDS, **{field: ALL[field]}).rejected
    t, said = e.graph.get_task(ROOT), json.loads(e.audit_log(ROOT)[-1].spec)
    assert getattr(t, field) == ALL[field] and t.spec == before[0], t
    assert said["description"] == "the goal" and [c["name"] for c in said["criteria"]] == ["g"], said
    assert said[field] == (LATER.isoformat() if field == "deadline" else ALL[field]), said


def test_an_acceptance_hands_the_node_only_to_one_who_executes(e):
    """The holder's rules are the packet's (`packet_refusal`), whichever signal installs it."""
    for name in ("system", "agent"):
        row = _sent(e, new_spec=_corrected(e), assignee=AgentId(name))
        assert row.rejected and e.graph.get_state(ROOT) == State.CHALLENGED, (name, row)


def test_a_self_assigned_root_handed_on_by_an_acceptance_keeps_its_issuer(e):
    assert not _sent(e, new_spec=_corrected(e), assignee=AgentId("exec-1")).rejected
    assert str(e.graph.issuer_of(ROOT)) == "user", "the new executor became his own issuer"


def test_a_cause_typed_on_the_acceptance_is_counted_as_a_revisions_is(e):
    assert not _sent(e, assignee=AgentId("exec-1"), revision_reason=RevisionReason.CAPABILITY_MISMATCH).rejected
    assert e.graph.get_task(ROOT).reassign_capability_mismatch, "q_Del is blind to it (§15.4)"
    assert e.audit_log(ROOT)[-1].revision_reason == "CAPABILITY_MISMATCH"
