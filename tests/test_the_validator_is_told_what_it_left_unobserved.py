"""The most expensive loop in the product, and the one fact that could shorten it.

Measured across every run this installation has recorded (2026-09-05, 414 project databases):

    total recorded spend        $782.10 over 2,922 calls
    of it the VALIDATOR             $441.77  (56.5%)  904 calls
    reports that decided NOTHING            151
      of those, "behaviours named but never probed"   140

The rule that refuses those reports is load-bearing — an unobserved conjunct cannot carry a pass
(§2.3) — and the failure is not capability. The report was well-formed, its commands were real, and
it simply did not run one per behaviour it had listed. The retry then re-validated the whole node from
scratch at a HIGHER tier, paying twice for a bookkeeping gap, while the one thing that would close
it — the list of what went unobserved — sat in the record and reached nobody: the validator's packet
carried the contract, the seams, the risks and the delivery, and nothing about its own last attempt.

An ordinary user had all three nodes of an honest run refused on the first report, at a paid round
each, and named the validation loop the worst part of the honest path (wave 25).

Scoped to the delivery, because a refusal from before a rework is about work nobody did.
"""
from __future__ import annotations


from gfso import packets, tools as T
from gfso.core.types import TaskId
from tests.support import criterion, make_engine, REGISTER

_REFUSAL = "not a verdict on leaf: criterion 'c' - unobserved: the file exists, the file is readable"


def _delivered(e, tid="leaf"):
    T.create_task(e, tid, {"description": "a leaf",
                           "criteria": [criterion("c", "C")],
                           "accepted_risks": REGISTER},
                  assignee="user")
    e.wait_idle()
    T.signal(e, tid, "ACCEPT", "user")
    T.signal(e, tid, "DELIVER", tid and "user", result="built it")
    e.wait_idle()


def _packet(e, tid="leaf"):
    return packets.validator_packet(e, e.graph.get_task(TaskId(tid)), "built it", ".")


def test_a_first_attempt_carries_no_such_section():
    """The negative control: nothing is invented for a validator that has not failed yet."""
    e = make_engine()
    e.start()
    _delivered(e)

    assert "not admitted" not in _packet(e)
    e.stop()


def test_the_one_re_ask_is_handed_the_exact_gap_in_one_line():
    e = make_engine()
    e.start()
    _delivered(e)
    e.record_rejected_report(TaskId("leaf"), _REFUSAL, None)

    said = _packet(e)

    line = [x for x in said.splitlines() if x.startswith("The last report on this delivery was not admitted:")]
    assert len(line) == 1, said[:600]
    assert "unobserved: the file exists, the file is readable" in line[0], (
        "the re-ask is told it failed and not what was missing")
    e.stop()


def test_the_gap_does_not_survive_a_rework():
    """A refusal from before a rework describes a delivery nobody made."""
    e = make_engine()
    e.start()
    _delivered(e)
    e.record_rejected_report(TaskId("leaf"), _REFUSAL, None)
    T.record_verdict(e, "leaf", "FAIL", reviewer="validator", failed_criteria=["c"],
                     observed={"c": "ran the check, it printed NOT-OK"})
    T.signal(e, "leaf", "FAIL", "user", failed_criteria=["c"])
    T.signal(e, "leaf", "DELIVER", "user", result="fixed it")
    e.wait_idle()

    assert e.refused_report_for_this_delivery(TaskId("leaf")) is None
    assert "not admitted" not in _packet(e)
    e.stop()
