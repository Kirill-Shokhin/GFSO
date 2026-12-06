""""The Level-2 obligations are frozen at first reading" — what two doors were actually seeing.

Wave 26 (2026-09-06), reported independently by the HTTP and fresh-install doors: *fixing the plan
does not close the findings, only `dispute_finding` does — which contradicts both the docs and the
text of the refusal itself.*

Probed here rather than believed: a fix discharges no finding. An edit to the parent's own criteria or a new
child (a re-admission) stales the review, `open_l2_findings` going from `['c1']` to `None`: "no current verdict", which is
fail-closed. A child's revision stales nothing (§12.10) and leaves the finding open. Either way execution stays shut
until `review_decomposition` speaks again, while a dispute discharges in place.

So this pins the mechanism (the asymmetry is deliberate: a lowered criterion and an added coverage
look alike until the checker reads them) and pins that the surfaces now SAY it.
"""
from __future__ import annotations

import json

import pytest

from tests.support import splits_before_the_draft_gate

from gfso import tools as T
from gfso.core.types import TaskId
from tests.support import criterion, make_engine, REGISTER

@pytest.fixture(autouse=True)
def _l2_gate_on(monkeypatch):
    """The suite default is the EXPLORE opt-out (`conftest`); this module is ABOUT the gate."""
    monkeypatch.setenv("GFSO_L2_GATE", "1")


_RISKS = REGISTER
_FINDING = {"semantic_covered": False, "gate_passed": True,
            "criteria_verdicts": [{"criterion": "c1", "verdict": "insufficient",
                                   "why": "the child does not carry c1"}],
            "conflicts": [], "model": "probe", "ts": "now"}


def _reviewed_plan():
    """A root with one mapped child and a CURRENT Level-2 verdict naming one open finding."""
    e = make_engine()
    e.start()
    T.create_task(e, "root", {"description": "r", "criteria": [criterion("c1", "C1")],
                              "accepted_risks": _RISKS}, assignee="user")
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "k", "criteria": [criterion("k1", "K1")]}, "assignee": "user", "covers": ["c1"]}], accepted_risks=REGISTER)
    e.wait_idle()
    e._graph._storage.store_critique(TaskId("root"), json.dumps(_FINDING))
    node = e.graph.get_task(TaskId("root"))
    node.verified = True
    e._graph.save_task(node)
    assert e.open_l2_findings(TaskId("root"), draft=True) == ["c1"]
    return e


def test_fixing_the_parents_own_criteria_retires_the_verdict():
    e = _reviewed_plan()

    assert not T.edit_criteria(e, "root",
                               [criterion("c1", "C1, narrowed to what kid delivers")]
                               ).get("error")
    e.wait_idle()

    assert e.graph.get_task(TaskId("root")).verified is False, "the fix staled the review"
    assert e.open_l2_findings(TaskId("root"), draft=True) is None, (
        "NOT `[]` — the finding is not discharged, the verdict is retired: no current verdict is "
        "fail-closed, which is the whole reason a fix cannot silently admit execution")
    e.stop()


def test_fixing_a_child_discharges_nothing_and_adding_one_retires_the_verdict():
    """The other two shapes of the same fix: a child's revision leaves its parent's review as it stands (§12.10)."""
    e = _reviewed_plan()
    assert not T.edit_criteria(e, "kid", [criterion("k1", "K1 and it carries C1")]
                               ).get("error")
    e.wait_idle()
    assert e.open_l2_findings(TaskId("root"), draft=True) == ["c1"], "the finding stands, answered by no revision"
    e.stop()

    e = _reviewed_plan()
    T.decompose(e, "root", [{"task_id": "kid2", "spec": {"description": "k2", "criteria": [criterion("k2", "K2")]}, "assignee": "user", "covers": ["c1"]}], accepted_risks=REGISTER)
    e.wait_idle()
    assert e.open_l2_findings(TaskId("root"), draft=True) is None
    e.stop()


def test_the_refusal_says_the_fix_takes_two_steps():
    """What the doors were owed: the exits are not equals, and the live refusal now says so."""
    e = _reviewed_plan()

    refused = T.signal(e, "kid", "ACCEPT", "user")

    assert refused["accepted"] is False
    said = refused["error"]
    assert "re-run" in said and "discharges no finding by itself" in said, said
    assert "dispute_finding" in said, "…and the exit that DOES discharge is still named"
    assert T.dispute_finding.__doc__ and "`review_decomposition` must speak again" in T.dispute_finding.__doc__, (
        "the verb that IS the other exit must say what the first one costs")
    e.stop()


@pytest.fixture(autouse=True)
def _splits_before_the_draft_gate(monkeypatch):
    """This file reads the hold over a split admitted before its draft's review gated the admission."""
    splits_before_the_draft_gate(monkeypatch)
