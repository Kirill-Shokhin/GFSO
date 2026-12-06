"""Registering an id and then signing with it closed any seam, with no verdict on the record.

The seam gate stepped aside for anyone on the validator roster: *"an authorized instrument signing
directly IS the independent verdict ... its signature is the verdict, not an impression about one,
so it opens the gate without a second record."* Wave 23 narrowed that to exclude the node's own
executor, which was right and left the class open.

A signature is a verdict only where it cannot be typed. `source` is CALLER-SUPPLIED on two of the
three doors -- HTTP passes the body straight through, so does the CLI; only MCP derives identity from
the transport. And `register_agent` is an ordinary documented verb. So two ordinary calls closed a
root that had delivered "nothing was actually written": DONE/PASS, no verdict record, provenance
`none`, and q_V reporting 1.0 over a seam nothing had validated.

An id on a roster is a CLAIM about who is signing. The record is the evidence that validation happened,
and ⊥ is not a pass (§2.3) whoever's name is on it.
"""
from __future__ import annotations

import pytest

import gfso.tools as T
from tests.support import criterion, make_engine, REGISTER

_RISK = REGISTER
#: the procedure the contract PINS — a report that skips it is demoted (A1, §2)
_PROBE = [{"behaviour": "b", "command": "check c", "expect": "it holds"}]


@pytest.fixture(autouse=True)
def _no_plan_gate(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "0")


def _a_delivered_seam():
    """A part `me` issues to `worker` under the goal the person set her — a seam whose issuer is no person, the one a
    validator's signature may close (a goal the person sets is his to sign, §10.2)."""
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    T.create_task(e, "goal", {"description": "a goal", "criteria": [criterion("g", "G")]}, assignee="me")
    T.signal(e, "goal", "ACCEPT", "me")
    T.decompose(e, "goal", [{"task_id": "seam", "spec": {"description": "a part", "criteria": [criterion("c", "C")]},
                             "assignee": "worker", "covers": ["g"]}], accepted_risks=_RISK, agent="me")
    T.signal(e, "seam", "ACCEPT", "worker")
    T.signal(e, "seam", "DELIVER", "worker", result="nothing was actually written")
    e._graph.authorized_validators = {"ghost-val"}      # what `register_agent` publishes
    return e


def test_a_registered_id_that_never_ran_cannot_close_a_seam():
    e = _a_delivered_seam()
    T.signal(e, "seam", "PASS", "ghost-val")
    assert e.graph.get_state("seam").name == "VALIDATING"
    assert e.get_exec_verdict("seam") is None, "closed on a signature with nothing behind it"
    e.stop()


def test_the_refusal_names_what_is_missing():
    e = _a_delivered_seam()
    out = T.signal(e, "seam", "PASS", "ghost-val")
    assert "independent verdict" in str(out.get("error") or out)
    e.stop()


def test_an_instrument_that_actually_validated_still_closes_it():
    """The control, and the reason this is a narrowing rather than a removal: every instrument path
    in the product records its verdict and then signs it, so the requirement is one it already met.
    Without this test the rule above would also be satisfied by a gate that admits nobody."""
    e = _a_delivered_seam()
    e.workforce.publish_roster({"me": "llm-executor", "ghost-val": "llm-validator"})   # where its issuer is a machine
    e.record_exec_verdict("seam", "PASS", [], "ghost-val",
                          per_criterion=[{"criterion": "c", "verdict": "pass",
                                          "evidence": "ran it", "behaviours": ["b"],
                                          "probe": list(_PROBE)}],
                          tools_used={"Bash": 1})
    T.signal(e, "seam", "PASS", "ghost-val")
    assert e.graph.get_state("seam").name == "DONE"
    e.stop()
