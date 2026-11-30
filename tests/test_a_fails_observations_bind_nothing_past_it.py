"""What a FAIL observed is that validator's claim on that delivery: its criterion's fail there (Inv-2, §12.8). It goes to
the executor with the FAIL (Inv-3: the failed criteria and what was observed) and binds nothing past it — no ledger of
findings kept across deliveries, none run by the system as a pin on the next delivery, none retired, none holding a
PASS. What must keep holding across deliveries is a criterion, which its issuer pins by a revision (§12.10). The next
validation's packet may name the last FAIL as one line on where to look, which binds nothing.

The ledger this replaces was a layer the canon does not have: four critic rounds in a row each found a new hole in it
(old unmarked findings retired over a still-broken run; an unrun slow finding holding a correct delivery ⊥; variable text
in a quote retiring a live divergence).

CONTROL: drop `_last_fail_line` from `validator_packet` and the where-to-look test goes red; the rest is red on the code
before this change (run on 680c345e: a FAIL filed its probe, the next validation owed it, ACCEPT_CHALLENGE took a ruling)."""
from __future__ import annotations

import inspect

import gfso.tools as T
from gfso.core.types import SignalData, TaskId
from gfso.packets import executor_packet, owed_probes, validator_packet
from tests.support import DENIAL_ENTRY, REGISTER, UNMODELLED_FAULT, criterion, make_engine

_RISK = [{"item": UNMODELLED_FAULT.item, "predictability": "EXTRAORDINARY", "justification": "no precedent",
          "invalidation_condition": "one occurs", "p": 0.01, "impact": "the run stops and is resumed"}, DENIAL_ENTRY]

OWN = "printf 'a\\n\\n' | ./wc2"


def _failed():
    """`kid` FAILed on `k` by a probe of the validator's own, then re-delivered."""
    e = make_engine()
    e.start()
    T.create_task(e, "root", {"description": "goal", "criteria": [criterion("g")], "accepted_risks": _RISK},
                  assignee="me")
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "part", "criteria": [criterion("k")]},
                             "assignee": "exec-1", "covers": ["g"]}], accepted_risks=REGISTER)
    T.signal(e, "root", "ACCEPT", "me")
    T.signal(e, "kid", "ACCEPT", "exec-1")
    T.signal(e, "kid", "DELIVER", "exec-1", result="built it")
    e.wait_idle()
    pins = [{"behaviour": p.behaviour, "command": p.command, "expect": p.expect}
            for p in e.graph.get_task(TaskId("kid")).spec.criteria[0].check]
    e.record_exec_verdict("kid", "FAIL", ["k"], "validator", per_criterion=[{
        "criterion": "k", "verdict": "fail", "evidence": "the empty line is not counted",
        "probe": [*pins, {"behaviour": "empty lines count", "command": OWN, "expect": "1"}]}])
    T.signal(e, "kid", "FAIL", "me", failed_criteria=["k"])
    e.wait_idle()
    return e


def test_the_fail_reaches_the_executor_with_what_it_observed():
    e = _failed()
    packet = executor_packet(e, e.graph.get_task(TaskId("kid")), "ws")
    assert OWN in packet and "the empty line is not counted" in packet, packet
    e.stop()


def test_the_next_validation_owes_only_the_criteria_and_their_pins():
    e = _failed()
    T.signal(e, "kid", "DELIVER", "exec-1", result="fixed it")
    e.wait_idle()
    t = e.graph.get_task(TaskId("kid"))
    owed = [x[1].command for _, items in owed_probes(e, t, t.spec.criteria) for _, x in items]
    assert OWN not in owed and owed == [p.command for p in t.spec.criteria[0].check], owed
    assert e.graph._storage.get_critique(TaskId("kid#regression-probes")) is None, "a FAIL filed a finding"
    pins = [{"behaviour": p.behaviour, "command": p.command, "expect": p.expect} for p in t.spec.criteria[0].check]
    rec = e.record_exec_verdict("kid", "PASS", [], "validator", per_criterion=[
        {"criterion": "k", "verdict": "pass", "evidence": "ran its pinned check", "probe": pins}])
    assert rec["verdict"] == "PASS", "a PASS was held by the last FAIL's probe"
    e.stop()


def test_the_next_packet_says_where_to_look_and_binds_nothing():
    e = _failed()
    T.signal(e, "kid", "DELIVER", "exec-1", result="fixed it")
    e.wait_idle()
    packet = validator_packet(e, e.graph.get_task(TaskId("kid")), "fixed it", None)
    assert "Where to look, binding nothing: an earlier delivery of this node FAILED k." in packet, packet
    assert OWN not in packet, "the last FAIL's probe was handed on as a check to run"
    e.stop()


def test_an_acceptance_of_a_challenge_carries_no_ruling_on_findings():
    assert "retire_findings" not in inspect.signature(T.signal).parameters
    assert "retire_findings" not in SignalData.__dataclass_fields__
    assert not {"return_finding", "rule_unrun_finding"} & set(T.TOOLS)
