"""A node read for a caller says what his record will be there (`get_task`'s `my_record`): whether his `record_verdict`
and PASS decide it with no other record owed, whether he checks it himself (`validation.checks_it_himself`), and whose
record the PASS waits on, and whether the check of this delivery waits on him (`asks_him`) — read off the gates' own answers (`Engine.checker`, the issuer), so the page says «you check
it yourself» exactly where his PASS stands, and not at an internal node another holder self-verifies."""
from __future__ import annotations

import gfso.tools as T
from gfso.core.types import TaskId
from gfso.signin import BARE, PAGE
from tests.support import REGISTER, criterion
from tests.test_a_seam_he_issues_is_checked_by_the_validator import (CONSOLE, HOLDER, HUMAN, SEAM, _as, _call,
                                                                     _delivers, _home, _issued)  # noqa: F401

PART = f"{SEAM}.a"


def _read(e, p, tid=SEAM):
    with _as(p):
        return T.get_task(e, tid)["my_record"]


def _record_and_pass(e, p, who, tid=SEAM) -> bool:
    """`who`'s own record on `tid`'s delivery, then his PASS: did the node close?"""
    with _as(p):
        rec = T.record_verdict(e, tid, "PASS", reviewer=who, observed={
            c.name: {"note": f"checked `{c.name}` by hand against what was handed in: it holds",
                     "ran": [p.command for p in c.check]}
            for c in e.graph.get_task(TaskId(tid)).spec.criteria})
    assert rec.get("recorded") or "own executor" in rec["error"], rec
    # …confirmed where asked: the reminder an internal node's holder gets before his own PASS is a reminder, not a gate
    out = _call(p, "signal", e, tid, "PASS", who)
    return (_call(p, "signal", e, tid, "PASS", who, confirm=True) if out.get("confirm_needed") else out).get("state") == "DONE"


def _agrees(e, p, who, mine, tid=SEAM):
    """The field said `mine`; the actual record and PASS agree with it."""
    assert _read(e, p, tid) == mine
    assert _record_and_pass(e, p, who, tid) is mine["is_the_verdict"]


def test_a_seam_he_checks_himself(tmp_path):
    e, _ = _issued(tmp_path, checker=None, holder=HUMAN)
    _delivers(e, holder=HUMAN)
    _agrees(e, PAGE, "user", {"is_the_verdict": True, "asks_him": True, "checks_it_himself": True, "decided_by": "user"})


def test_a_seam_whose_check_he_gave_the_validator(tmp_path):
    e, _ = _issued(tmp_path)
    _delivers(e)
    _agrees(e, PAGE, "user", {"is_the_verdict": False, "asks_him": False, "checks_it_himself": False, "decided_by": "validator"})


def test_a_seam_with_a_named_party(tmp_path):
    e, _ = _issued(tmp_path, checker=HUMAN)
    _delivers(e)
    _agrees(e, PAGE, "user", {"is_the_verdict": False, "asks_him": False, "checks_it_himself": False, "decided_by": HUMAN})


def _internal(tmp_path):
    """A part of the seam its holder split under it to himself — an internal node nobody appointed a checker for."""
    e, _ = _issued(tmp_path, staffed=False, checker=None, holder=HUMAN)
    covers = [c.name for c in e.graph.get_task(TaskId(SEAM)).spec.criteria]
    _call(CONSOLE_H, "decompose", e, SEAM, [{"task_id": PART, "assignee": HUMAN, "covers": covers,
                                             "spec": {"description": "a part", "criteria": [criterion("p")]}}],
          accepted_risks=REGISTER)
    e.wait_idle()
    T.signal(e, PART, "ACCEPT", HUMAN)
    T.signal(e, PART, "DELIVER", HUMAN, result="it holds", self_validation="PASS")
    e.wait_idle()
    assert e.graph.get_state(TaskId(PART)).name == "VALIDATING"
    assert e.checker(TaskId(PART)) == "self", "the reported case: the checker read «self»"
    return e


CONSOLE_H = CONSOLE._replace(name=HUMAN, signs_as=(HUMAN,))


def test_an_internal_node_nobody_appointed_a_checker_for_is_not_his_to_decide(tmp_path):
    """The reported case: «self» there is its holder's self-check, not the person's."""
    e = _internal(tmp_path)
    _agrees(e, PAGE, "user", {"is_the_verdict": False, "asks_him": False, "checks_it_himself": False, "decided_by": HUMAN}, PART)


def test_an_internal_node_is_its_holders_to_decide(tmp_path):
    e = _internal(tmp_path)
    _agrees(e, CONSOLE_H, HUMAN, {"is_the_verdict": True, "asks_him": True, "checks_it_himself": False, "decided_by": HUMAN}, PART)


def test_a_node_he_does_not_issue(tmp_path):
    """Its executor reads the seam the person checks himself: «self» there is the issuer's, not his."""
    e, _ = _issued(tmp_path, checker="self")
    _delivers(e)
    _agrees(e, CONSOLE, HOLDER, {"is_the_verdict": False, "asks_him": False, "checks_it_himself": False, "decided_by": "user"})


def test_a_caller_who_signs_nothing_reads_no_record_of_his(tmp_path):
    e, _ = _issued(tmp_path)
    with _as(BARE):
        assert T.get_task(e, SEAM).get("my_record") is None
