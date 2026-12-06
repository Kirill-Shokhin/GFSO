"""The issuer who let VALIDATING lapse gets the delivery back — not a pass, and not a dead node.

v4.1 §16.14: a timed-out VALIDATING used to close DONE(auto_pass) — an acceptance nobody made, which
AND read upward, and which a parent's executor could obtain over his own child by simply not
validating it. It now routes to ESCALATED, and the canon states what must then remain possible
(§12.3 Inv-1, and the Conformance clause: "no refusal may contradict a move the canon grants —
re-delivering the logged result as it is where the delivery is unvalidated"): the issuer re-presents
the contract, the executor re-delivers the identical artifact, and the issuer validates it.

This is the loop the removal of auto_pass creates, so it is the loop that has to work end to end.
"""
from __future__ import annotations


import gfso.tools as T
from gfso.core.types import State, TaskId
from tests.support import criterion, make_engine, REGISTER, reached

_RISK = REGISTER


_waits_for = reached


def test_the_unvalidated_delivery_comes_back_and_is_validated(monkeypatch):
    monkeypatch.setenv("GFSO_BOUND_VALIDATING", "0.05")   # the bound is a protocol parameter (§12.2)
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = make_engine(check_interval=0.05)
    e.start()
    try:
        # …a seam a machine issues: `boss`'s part of the goal the person set her — a goal the person sets is his to
        # accept, and his wait is no machine's bound (§10.1)
        T.create_task(e, "goal", {"description": "a goal", "criteria": [criterion("g", "G")]}, assignee="boss")
        T.signal(e, "goal", "ACCEPT", "boss")
        T.decompose(e, "goal", [{"task_id": "leaf", "spec": {"description": "a leaf", "criteria": [criterion("c", "C")]},
                                 "assignee": "worker", "covers": ["g"]}], accepted_risks=_RISK, agent="boss")
        e.wait_idle()
        T.signal(e, "leaf", "ACCEPT", "worker")
        T.signal(e, "leaf", "DELIVER", "worker", result="the artifact")
        assert _waits_for(e, "leaf", "ESCALATED"), "the clock accepted for the issuer"
        assert e.graph.get_task(TaskId("leaf")).done_reason is None

        # the delivery is still on the record — it is what the re-presentation is about
        assert any(a.signal.name == "DELIVER" and a.result == "the artifact"
                   for a in e.audit_log(TaskId("leaf")))

        # …the short bound did its part; the second visit is the one validated, so it gets the time a PASS takes —
        # at 50 ms a loaded machine's PASS arrived after the clock (red once under -n 16, 2026-11-12)
        monkeypatch.setenv("GFSO_BOUND_VALIDATING", "60")
        # the issuer's own move: a re-ASSIGN carrying no spec re-presents the same contract
        T.signal(e, "leaf", "ASSIGN", "boss")
        assert _waits_for(e, "leaf", "OFFERED")
        T.signal(e, "leaf", "ACCEPT", "worker")
        out = T.signal(e, "leaf", "DELIVER", "worker", result="the artifact")
        assert out.get("accepted") is True, out          # the IDENTICAL artifact, unvalidated before
        assert _waits_for(e, "leaf", "VALIDATING")
        e.record_exec_verdict("leaf", "PASS", [], "validator", per_criterion=[
            {"criterion": "c", "verdict": "pass", "evidence": "ran the pinned probe",
             "behaviours": ["c holds"],
             "probe": [{"behaviour": "c holds", "command": "check c", "expect": "it holds"}]}])
        assert T.signal(e, "leaf", "PASS", "boss").get("accepted") is True
        assert e.graph.get_state(TaskId("leaf")) == State.DONE
    finally:
        e.stop()
