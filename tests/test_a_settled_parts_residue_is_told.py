"""What a part left to contact stays the person's to judge once the part is settled: its validation passed on its written
criteria, and no check decided this (§8.3). The split reviewed again dropped the settled part's reading, so its residue left
the record, and a finding open on it ended — «contact decides» — with nobody at contact told. Its reading stands, each such
finding beside its residue: told, holding nothing. Its part taken up again, the finding is open again: it was never decided.

One the person answered is not told him back: «not demanded» and «held decided» are his own word on it.

CONTROLS (each run, each red): a settled part's reading dropped (`runner._parts_undecided`) → the first two; its open findings
kept out of the residue → the second; what was open not taken up again (`_taken_up`) → the reopened; the answered told too → its test."""
from __future__ import annotations

import json

import pytest

import gfso.tools as T
from gfso.core.graph.review import at_contact
from gfso.core.types import State, TaskId
from gfso.critic import runner as R
from tests.support import REGISTER, criterion, make_engine, reviewer_passes
from tests.test_l2_converges import FIRST, GOAL, Reader, ROOT, still

K1, LOGS = TaskId("k1"), "[k1] it logs its errors"
FURTHER = still(("1", R.FURTHER), decided=["2"])


@pytest.fixture
def split():
    """The root split into k1 and k2, admitted; nothing gates its parts."""
    e = make_engine(llm=None, check_interval=10_000, state_timeout=0)
    e.start()
    T.create_task(e, "root", {"description": "the goal", "accepted_risks": REGISTER, "criteria": [criterion("g1"), criterion("g2")]}, "user")
    T.decompose(e, "root", [{"task_id": k, "assignee": "bob", "covers": ["g1", "g2"], "spec": {
        "description": f"part {k}", "accepted_risks": REGISTER, "criteria": [criterion(c)]}} for k, c in (("k1", "c1"), ("k2", "c2"))],
        accepted_risks=REGISTER, agent="user")
    e.wait_idle()
    yield e
    e.stop()


def _review(e, answer) -> dict:
    R.review_decomposition(e, ROOT, llm=Reader(GOAL, [answer]))
    rec = e.get_critique(ROOT)
    assert rec["measured"], rec.get("cause")
    return rec


def _settle(e):
    """k1 accepted, delivered and passed, each its own party's move."""
    for sig, who, kw in (("ACCEPT", "bob", {}), ("DELIVER", "bob", {"result": "part 1 is built"})):
        assert "error" not in T.signal(e, "k1", sig, who, **kw)
        e.wait_idle()
    reviewer_passes(e, K1)
    out = T.signal(e, "k1", "PASS", "user")
    e.wait_idle()
    assert e.graph.get_task(K1).state == State.DONE, out


def _names(gs):
    return [g["obligation"] for g in gs or ()]


def test_a_settled_parts_residue_stays_on_the_list_he_is_told(split):
    assert _names(_review(split, FURTHER)["residue"]) == [LOGS]
    _settle(split)
    for _ in range(2):
        rec = _review(split, still())
        assert _names(rec["residue"]) == [LOGS] and LOGS in at_contact(rec)["at_contact_note"], rec["residue"]
        assert rec["semantic_covered"] and not rec["undecided_obligations"]


def test_a_finding_that_ended_by_its_part_settling_is_told(split):
    assert _names(_review(split, FIRST)["undecided_obligations"]) == [LOGS]
    _settle(split)
    rec = _review(split, still())
    assert [(g["obligation"], g["why"]) for g in rec["ended"]] == [(LOGS, "its part is settled: contact decides")]
    assert at_contact(rec)["at_contact"] == [
        f"the review found no check that decides «{LOGS}»; what it says could pass: «no pin runs it»"], at_contact(rec)
    again = _review(split, still())
    assert _names(again["residue"]) == [LOGS] and not again["ended"] and again["semantic_covered"], "told once, or twice over"


def test_a_part_taken_up_again_owes_it_again(split):
    _review(split, FIRST)
    _settle(split)
    _review(split, still())
    out = T.reopen(split, "k1", "user")
    split.wait_idle()
    assert split.graph.get_task(K1).state != State.DONE, out
    rec = _review(split, still(("1", "unprobed_condition")))
    assert _names(rec["undecided_obligations"]) == [LOGS] and not rec["residue"], rec["residue"]


@pytest.mark.parametrize("kind, more, told", [("not_demanded", {"cites": "the goal"}, False), ("explore", {}, True)])
def test_what_he_answered_is_told_only_where_contact_decides(split, kind, more, told):
    _review(split, FIRST)
    T.dispute_finding(split, "root", f"undecided: {LOGS}", "the goal asks no log of this part", agent="user", kind=kind, **more)
    _settle(split)
    assert _names(_review(split, still())["residue"]) == [LOGS] * told
